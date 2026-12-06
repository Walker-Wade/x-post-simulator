"""Spend guard for live model calls.

Estimates use the higher published grok-4.7 long-context rates ($4 / 1M input
tokens and $12 / 1M output tokens) so a short prompt is not under-counted.
The $0.25 probe cap and $3 cumulative stop cannot be raised from the environment.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal, ROUND_UP
from pathlib import Path

from x_post_simulator import PROBE_CAP_USD, STOP_USD
from x_post_simulator.errors import UserError

PROBE_CAP = Decimal(PROBE_CAP_USD)
STOP = Decimal(STOP_USD)
# Conservative rates: grok-4.7 at the >=200k-prompt tier, applied to every estimate.
ESTIMATE_INPUT_PER_MILLION = Decimal("4")
ESTIMATE_OUTPUT_PER_MILLION = Decimal("12")
ACTUAL_INPUT_PER_MILLION = Decimal("2")
ACTUAL_OUTPUT_PER_MILLION = Decimal("6")
LONG_CONTEXT_TOKENS = 200_000
MIN_OUTPUT_TOKENS = 256
DEFAULT_OUTPUT_TOKENS = 900
SIX = Decimal("0.000001")


def _q(amount: Decimal) -> Decimal:
    return amount.quantize(SIX, rounding=ROUND_UP)


def _read_cap(name: str, default: Decimal, ceiling: Decimal) -> tuple[Decimal, bool]:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default, False
    try:
        value = Decimal(raw)
    except Exception as exc:
        raise UserError(f"{name} is not a decimal amount.") from exc
    if value <= 0:
        raise UserError(f"{name} must be positive.")
    if value > ceiling:
        return ceiling, True
    return value, False


@dataclass(frozen=True)
class Caps:
    probe: Decimal
    stop: Decimal
    raise_ignored: bool


def caps_from_env() -> Caps:
    probe, probe_ignored = _read_cap("XPOST_PROBE_CAP_USD", PROBE_CAP, PROBE_CAP)
    stop, stop_ignored = _read_cap("XPOST_STOP_USD", STOP, STOP)
    return Caps(probe=probe, stop=stop, raise_ignored=probe_ignored or stop_ignored)


def estimate_tokens(chars: int) -> int:
    if chars < 0:
        raise UserError("Character count cannot be negative.")
    return max(1, (chars + 3) // 4)


def estimate_usd(input_chars: int, output_tokens: int, *, multiplier: Decimal = Decimal("1")) -> Decimal:
    if output_tokens < 0:
        raise UserError("Output token count cannot be negative.")
    input_tokens = estimate_tokens(input_chars)
    cost = (
        Decimal(input_tokens) * ESTIMATE_INPUT_PER_MILLION
        + Decimal(output_tokens) * ESTIMATE_OUTPUT_PER_MILLION
    ) / Decimal("1000000")
    return _q(cost * multiplier)


def actual_usd(prompt_tokens: int, completion_tokens: int) -> Decimal:
    if prompt_tokens < 0 or completion_tokens < 0:
        raise UserError("Token counts cannot be negative.")
    if prompt_tokens >= LONG_CONTEXT_TOKENS:
        in_rate, out_rate = ESTIMATE_INPUT_PER_MILLION, ESTIMATE_OUTPUT_PER_MILLION
    else:
        in_rate, out_rate = ACTUAL_INPUT_PER_MILLION, ACTUAL_OUTPUT_PER_MILLION
    cost = (Decimal(prompt_tokens) * in_rate + Decimal(completion_tokens) * out_rate) / Decimal(
        "1000000"
    )
    return _q(cost)


@dataclass(frozen=True)
class Decision:
    allow: bool
    reason: str
    estimated_usd: Decimal
    output_tokens: int
    cumulative_usd: Decimal
    probe_cap: Decimal
    stop: Decimal


def decide(
    input_chars: int,
    cumulative: Decimal,
    *,
    caps: Caps | None = None,
    multiplier: Decimal = Decimal("1"),
    output_tokens: int = DEFAULT_OUTPUT_TOKENS,
) -> Decision:
    caps = caps or caps_from_env()
    if cumulative < 0:
        raise UserError("Cumulative spend cannot be negative.")
    if cumulative >= caps.stop:
        return Decision(
            False,
            f"Cumulative stop reached (${_q(cumulative)} of ${caps.stop}). No further live calls.",
            Decimal("0"),
            0,
            cumulative,
            caps.probe,
            caps.stop,
        )
    remaining = caps.stop - cumulative
    budget = min(caps.probe, remaining)
    tokens = output_tokens
    estimated = estimate_usd(input_chars, tokens, multiplier=multiplier)
    if estimated > budget:
        # Shrink the completion until the conservative estimate fits, down to a floor.
        lo = MIN_OUTPUT_TOKENS
        if estimate_usd(input_chars, lo, multiplier=multiplier) > budget:
            return Decision(
                False,
                (
                    f"This probe estimates ${estimate_usd(input_chars, lo, multiplier=multiplier)} "
                    f"which is over the ${budget} room left "
                    f"(probe cap ${caps.probe}, cumulative stop ${caps.stop}). Not sent."
                ),
                estimate_usd(input_chars, lo, multiplier=multiplier),
                lo,
                cumulative,
                caps.probe,
                caps.stop,
            )
        hi = tokens
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if estimate_usd(input_chars, mid, multiplier=multiplier) <= budget:
                lo = mid
            else:
                hi = mid - 1
        tokens = lo
        estimated = estimate_usd(input_chars, tokens, multiplier=multiplier)
    return Decision(
        True,
        "Within the probe cap and the cumulative stop.",
        estimated,
        tokens,
        cumulative,
        caps.probe,
        caps.stop,
    )


@dataclass
class Ledger:
    path: Path
    cumulative_usd: Decimal = Decimal("0")
    events: list[dict[str, str]] = field(default_factory=list)
    unreadable: bool = False

    @property
    def probes(self) -> int:
        return len(self.events)


def spend_path() -> Path:
    raw = os.environ.get("XPOST_SPEND_PATH")
    if raw:
        return Path(raw)
    return Path.cwd() / ".xpost" / "spend.json"


def read_ledger(path: Path, *, strict: bool) -> Ledger:
    if not path.exists():
        return Ledger(path=path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        cumulative = Decimal(str(data["cumulative_usd"]))
        events = list(data.get("events") or [])
        if cumulative < 0 or not isinstance(events, list):
            raise ValueError("bad ledger")
    except Exception as exc:
        if strict:
            raise UserError(
                f"Spend ledger is unreadable ({path}). Refusing to call so the $3 stop cannot be skipped.",
                code=3,
            ) from exc
        return Ledger(path=path, unreadable=True)
    return Ledger(path=path, cumulative_usd=cumulative, events=events)


def _write(ledger: Ledger) -> None:
    ledger.path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 1,
        "cumulative_usd": f"{_q(ledger.cumulative_usd):.6f}",
        "events": ledger.events,
    }
    temporary = ledger.path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    temporary.replace(ledger.path)


def record(path: Path, usd: Decimal, reason: str, adapter: str) -> Ledger:
    if usd < 0:
        raise UserError("Refusing to record a negative charge.")
    ledger = read_ledger(path, strict=True)
    amount = _q(usd)
    ledger.events.append(
        {
            "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "adapter": adapter,
            "usd": f"{amount:.6f}",
            "reason": reason,
        }
    )
    ledger.cumulative_usd = _q(ledger.cumulative_usd + amount)
    _write(ledger)
    return ledger


def cost_block(
    *,
    estimated: Decimal,
    recorded: Decimal,
    cumulative: Decimal,
    caps: Caps,
    charged: bool,
) -> dict[str, str | bool]:
    return {
        "estimated_usd": f"{_q(estimated):.6f}",
        "recorded_usd": f"{_q(recorded):.6f}",
        "cumulative_usd": f"{_q(cumulative):.6f}",
        "probe_cap_usd": f"{caps.probe:.2f}" if caps.probe == caps.probe.quantize(Decimal("0.01")) else f"{caps.probe}",
        "stop_usd": f"{caps.stop:.2f}",
        "charged": charged,
    }
