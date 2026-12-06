"""Command line for the pre-post reviewer.

Offline by default. A live adapter prints every outbound field, then waits
for --yes. The cost guard runs before that call.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from x_post_simulator import DISCLAIMER, MAX_DRAFT_CHARS, __version__
from x_post_simulator.adapters import grok_cli, xai_api
from x_post_simulator.adapters.mock import review as mock_review
from x_post_simulator.backtest import run_backtest
from x_post_simulator.cost import (
    Caps,
    Decision,
    actual_usd,
    caps_from_env,
    cost_block,
    decide,
    read_ledger,
    record,
    spend_path,
)
from x_post_simulator.errors import UserError
from x_post_simulator.prompt import outbound_chars
from x_post_simulator.render import dump_json, render_backtest, render_review
from x_post_simulator.schema import envelope, parse_model_json, personas_and_rewrites
from x_post_simulator.terms import DATA_TERMS

# grok -p can spend on more than the single completion we asked for.
GROK_ESTIMATE_MULTIPLIER = Decimal("2")
LIVE_TIMEOUT_SECONDS = 90


def normalize_draft(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text.startswith("\ufeff"):
        text = text[1:]
    if "\x00" in text:
        raise UserError("Draft contains a null byte.")
    text = text.strip("\n")
    if not text.strip():
        raise UserError("Draft is empty.")
    if len(text) > MAX_DRAFT_CHARS:
        raise UserError(f"Draft is longer than {MAX_DRAFT_CHARS} characters.")
    return text


def load_draft(args: argparse.Namespace) -> str:
    if args.text is not None and args.draft_file:
        raise UserError("Pass a file or --text, not both.")
    if args.text is not None:
        return normalize_draft(args.text)
    if not args.draft_file:
        raise UserError("Pass a draft file or --text.")
    path = Path(args.draft_file)
    if not path.is_file():
        raise UserError(f"Draft file not found: {path}")
    return normalize_draft(path.read_text(encoding="utf-8"))


def resolve_adapter(args: argparse.Namespace) -> str:
    name = args.adapter or os.environ.get("XPOST_ADAPTER") or "mock"
    if name not in {"mock", "grok_cli", "xai_api"}:
        raise UserError("Adapter must be mock, grok_cli, or xai_api.")
    return name


def api_key() -> str:
    return os.environ.get("XAI_API_KEY", "").strip()


def redact(text: str, secret: str) -> str:
    if secret and secret in text:
        return text.replace(secret, "[redacted]")
    return text


def refuse_if_key_leaks(secret: str, outbound: str) -> None:
    if secret and secret in outbound:
        raise UserError("Refusing to send: the API key appears in the outbound text.")


def emit(payload: dict[str, Any], *, as_json: bool, renderer) -> None:  # type: ignore[no-untyped-def]
    sys.stdout.write(dump_json(payload) if as_json else renderer(payload))


def preview_common(adapter: str, decision: Decision, caps: Caps) -> dict[str, Any]:
    return {
        "adapter": adapter,
        "disclaimer": DISCLAIMER,
        "engagement_prediction": False,
        "estimated_usd": f"{decision.estimated_usd:.6f}",
        "estimate_allows_call": decision.allow,
        "estimate_reason": decision.reason,
        "cumulative_usd": f"{decision.cumulative_usd:.6f}",
        "probe_cap_usd": f"{caps.probe}",
        "stop_usd": f"{caps.stop}",
        "cap_raise_ignored": caps.raise_ignored,
        "output_tokens_budget": decision.output_tokens,
    }


def show_preview(preview: dict[str, Any]) -> None:
    sys.stderr.write("Outbound preview. Nothing has been sent yet.\n")
    sys.stderr.write(dump_json(preview))


def finish_live(
    *,
    draft: str,
    adapter: str,
    model: str,
    raw_text: str,
    decision: Decision,
    caps: Caps,
    recorded: Decimal,
    reason: str,
    warnings: list[str],
) -> dict[str, Any]:
    ledger = record(spend_path(), recorded, reason, adapter)
    try:
        parsed = parse_model_json(raw_text)
        personas, rewrites = personas_and_rewrites(parsed)
    except UserError as exc:
        raise UserError(
            f"{exc} The probe was still counted (${recorded:.6f}, now ${ledger.cumulative_usd:.6f} cumulative).",
            code=4,
        ) from exc
    return envelope(
        draft=draft,
        adapter=adapter,
        model=model,
        personas=personas,
        rewrites=rewrites,
        sent_off_machine=True,
        warnings=warnings,
        cost=cost_block(
            estimated=decision.estimated_usd,
            recorded=recorded,
            cumulative=ledger.cumulative_usd,
            caps=caps,
            charged=True,
        ),
    )


def attach_review(payload: dict[str, Any], draft: str, *, accept_data_terms: bool = False) -> dict[str, Any]:
    from x_post_simulator.review_mvp import attach_local

    return attach_local(payload, draft, accept_data_terms=accept_data_terms)


def grok_preview(draft: str, decision: Decision, caps: Caps, cwd: Path, grok_home: Path) -> dict[str, Any]:
    prompt = grok_cli.evaluation_prompt(draft)
    flags = grok_cli.load_grok_flags()
    command = grok_cli.build_command(
        str(flags["binary"]),
        prompt,
        str(cwd),
        model=str(flags["model"]),
        extra_disallowed=list(flags["extra_disallowed_tools"]),  # type: ignore[arg-type]
        extra_args=list(flags["extra_args"]),  # type: ignore[arg-type]
    )
    secret = api_key()
    refuse_if_key_leaks(secret, prompt)
    preview = preview_common("grok_cli", decision, caps)
    preview.update(
        {
            "binary": command[0],
            "argv": command,
            "flag_reasons": grok_cli.FLAG_REASONS,
            "cwd": str(cwd),
            "git_root_above_cwd": grok_cli.git_root_above(cwd),
            "grok_home": str(grok_home),
            "env": {
                "GROK_HOME": str(grok_home),
                "GROK_MEMORY": "0",
                "GROK_DISABLE_AUTOUPDATER": "1",
                "XAI_API_KEY_present": bool(secret),
                "XAI_API_KEY_value": "[redacted]" if secret else None,
            },
            "note": (
                "GROK_HOME is empty for this probe, so MCP servers, skills, and memory "
                "from ~/.grok are not loaded. Sign-in is XAI_API_KEY only. "
                "--always-approve is never passed."
            ),
            "model": str(flags["model"]),
        }
    )
    return preview


def run_grok(
    draft: str,
    decision: Decision,
    caps: Caps,
    *,
    confirmed: bool,
    as_json: bool,
    accept_data_terms: bool = False,
) -> int:
    secret = api_key()
    with tempfile.TemporaryDirectory(prefix="xpost-grok-cwd-") as cwd_name, tempfile.TemporaryDirectory(
        prefix="xpost-grok-home-"
    ) as home_name:
        cwd = Path(cwd_name)
        grok_home = Path(home_name)
        grok_cli.assert_cwd_isolated(cwd)
        preview = grok_preview(draft, decision, caps, cwd, grok_home)
        show_preview(preview)
        if not confirmed:
            sys.stderr.write("Not sent. Re-run with --yes to make this call.\n")
            return 2
        if not decision.allow:
            raise UserError(decision.reason, code=3)
        if not secret:
            raise UserError(
                "grok_cli evaluation uses XAI_API_KEY and an empty GROK_HOME. "
                "The key is missing, so nothing was sent."
            )
        command = preview["argv"]
        env = grok_cli.build_env(os.environ.copy(), str(grok_home))
        # The preview listed the key as present. Do not put the key into argv.
        refuse_if_key_leaks(secret, "\n".join(command))
        try:
            result = grok_cli.run_subprocess(command, env, str(cwd), LIVE_TIMEOUT_SECONDS)
        except UserError:
            raise
        recorded, reason = _grok_charge(result.stdout, decision)
        warnings = []
        if result.returncode != 0:
            detail = redact(result.stderr.strip(), secret)[-800:]
            warnings.append(f"grok exited {result.returncode}. {detail}".strip())
        if not result.stdout.strip():
            record(spend_path(), recorded, reason, "grok_cli")
            raise UserError(
                "grok returned no stdout. "
                + (warnings[0] if warnings else "No error text.")
                + f" Counted ${recorded:.6f} toward the stop.",
                code=4,
            )
        payload = attach_review(
            finish_live(
                draft=draft,
                adapter="grok_cli",
                model=str(preview["model"]),
                raw_text=result.stdout,
                decision=decision,
                caps=caps,
                recorded=recorded,
                reason=reason,
                warnings=warnings,
            ),
            draft,
            accept_data_terms=accept_data_terms,
        )
    emit(payload, as_json=as_json, renderer=render_review)
    return 0


def _grok_charge(stdout: str, decision: Decision) -> tuple[Decimal, str]:
    """Prefer a positive reported cost. A missing or zero cost is unreported, not free."""
    import json

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return decision.estimated_usd, "estimate_unparsed_stdout"
    if not isinstance(data, dict) or data.get("cost_is_partial") is True:
        return decision.estimated_usd, "estimate_partial_or_wrapped"
    reported = data.get("total_cost_usd")
    if isinstance(reported, (int, float)) and not isinstance(reported, bool) and reported > 0:
        return Decimal(str(reported)), "grok_total_cost_usd"
    return decision.estimated_usd, "estimate_cost_unreported"


def xai_preview(draft: str, decision: Decision, caps: Caps, model: str) -> dict[str, Any]:
    secret = api_key()
    body = xai_api.build_body(draft, model, decision.output_tokens or 1)
    refuse_if_key_leaks(secret, json_dumps(body))
    if "tools" in body or "search_parameters" in body:
        raise UserError("Internal error: the xAI body must not request tools.")
    preview = preview_common("xai_api", decision, caps)
    preview.update(
        {
            "method": "POST",
            "url": xai_api.XAI_CHAT_URL,
            "headers": {
                "Authorization": "Bearer [redacted]" if secret else None,
                "Content-Type": "application/json",
                "User-Agent": "x-post-simulator/0.1",
                "XAI_API_KEY_present": bool(secret),
            },
            "body": body,
            "tools_requested": False,
            "web_search_requested": False,
            "x_search_requested": False,
            "redirects": "refused",
        }
    )
    return preview


def json_dumps(body: dict[str, Any]) -> str:
    import json

    return json.dumps(body)


def run_xai(
    draft: str,
    decision: Decision,
    caps: Caps,
    *,
    confirmed: bool,
    as_json: bool,
    accept_data_terms: bool = False,
) -> int:
    model = xai_api.default_model()
    if decision.output_tokens < 1 and decision.allow:
        raise UserError("Refusing a live call with no output budget.", code=3)
    preview = xai_preview(draft, decision, caps, model)
    show_preview(preview)
    if not confirmed:
        sys.stderr.write("Not sent. Re-run with --yes to make this call.\n")
        return 2
    if not decision.allow:
        raise UserError(decision.reason, code=3)
    secret = api_key()
    if not secret:
        raise UserError("XAI_API_KEY is missing, so nothing was sent.")
    body = preview["body"]
    headers = xai_api.build_headers(secret)
    try:
        payload = xai_api.transport(xai_api.XAI_CHAT_URL, headers, body, LIVE_TIMEOUT_SECONDS)
    except UserError as exc:
        record(spend_path(), decision.estimated_usd, "estimate_request_failed", "xai_api")
        raise UserError(f"{exc} Counted ${decision.estimated_usd:.6f} toward the stop.", code=4) from exc
    text = xai_api.message_text(payload)
    tokens_used = xai_api.usage_tokens(payload)
    if tokens_used is None:
        recorded, reason = decision.estimated_usd, "estimate_usage_missing"
    else:
        recorded, reason = actual_usd(*tokens_used), "xai_usage"
    review = attach_review(
        finish_live(
            draft=draft,
            adapter="xai_api",
            model=model,
            raw_text=text,
            decision=decision,
            caps=caps,
            recorded=recorded,
            reason=reason,
            warnings=[],
        ),
        draft,
        accept_data_terms=accept_data_terms,
    )
    emit(review, as_json=as_json, renderer=render_review)
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    draft = load_draft(args)
    adapter = resolve_adapter(args)
    caps = caps_from_env()
    path = spend_path()
    if adapter == "mock":
        ledger = read_ledger(path, strict=False)
        warnings: list[str] = []
        cumulative = Decimal("0") if ledger.unreadable else ledger.cumulative_usd
        payload = mock_review(
            draft,
            caps=caps,
            cumulative=cumulative,
            accept_data_terms=args.accept_data_terms,
        )
        if ledger.unreadable:
            warnings.append(f"Spend ledger is unreadable ({path}). Mock mode did not charge anything.")
        if args.model:
            warnings.append("Mock mode ignores --model. Nothing was sent.")
        payload["warnings"] = warnings
        if args.yes:
            warnings.append("--yes has no effect on the mock adapter.")
            payload["warnings"] = warnings
        emit(payload, as_json=args.json, renderer=render_review)
        return 0

    ledger = read_ledger(path, strict=True)
    multiplier = GROK_ESTIMATE_MULTIPLIER if adapter == "grok_cli" else Decimal("1")
    decision = decide(
        outbound_chars(draft),
        ledger.cumulative_usd,
        caps=caps,
        multiplier=multiplier,
    )
    if adapter == "grok_cli":
        return run_grok(
            draft,
            decision,
            caps,
            confirmed=args.yes,
            as_json=args.json,
            accept_data_terms=args.accept_data_terms,
        )
    return run_xai(
        draft,
        decision,
        caps,
        confirmed=args.yes,
        as_json=args.json,
        accept_data_terms=args.accept_data_terms,
    )


def cmd_backtest(args: argparse.Namespace) -> int:
    sys.stdout.write(DATA_TERMS)
    if args.adapter and args.adapter != "mock":
        raise UserError(
            "The backtest does not call grok_cli or xai_api. Posts stay on this machine."
        )
    if not args.accept_data_terms:
        sys.stderr.write("Backtest did not run. Re-run with --accept-data-terms if the statements above are true.\n")
        return 2
    path = Path(args.fixture) if args.fixture else Path.cwd() / "fixtures" / "synthetic_circle.json"
    report = run_backtest(path, cwd=Path.cwd())
    emit(report, as_json=args.json, renderer=render_backtest)
    return 0


def cmd_spend(_args: argparse.Namespace) -> int:
    caps = caps_from_env()
    path = spend_path()
    ledger = read_ledger(path, strict=True)
    sys.stdout.write(
        "\n".join(
            [
                f"cumulative_usd: {ledger.cumulative_usd:.6f}",
                f"probes: {ledger.probes}",
                f"probe_cap_usd: {caps.probe}",
                f"stop_usd: {caps.stop}",
                f"cap_raise_ignored: {str(caps.raise_ignored).lower()}",
                f"ledger: {path}",
                "",
            ]
        )
    )
    return 0


def cmd_terms(_args: argparse.Namespace) -> int:
    sys.stdout.write(DATA_TERMS)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    from x_post_simulator.web import serve

    if args.yes:
        sys.stderr.write("Live calls from the page are allowed only after the in-page confirmation. Caps still apply.\n")
    else:
        sys.stderr.write("Web UI is mock-only. Live adapters are refused until you start serve with --yes.\n")
    serve(args.host, args.port, allow_live=args.yes)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xpost",
        description=(
            "Review a draft X post before you publish it. "
            "Three personas, three rewrites. Does not predict engagement."
        ),
    )
    parser.add_argument("--version", action="version", version=f"x-post-simulator {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="Critique a draft and write three rewrites.")
    review.add_argument("draft_file", nargs="?", help="UTF-8 text file. Use --text to pass the draft inline.")
    review.add_argument("--text", help="Draft text. Do not combine with a file.")
    review.add_argument("--adapter", choices=["mock", "grok_cli", "xai_api"], help="Default: mock.")
    review.add_argument("--model", help="Model id for a live adapter. Mock ignores this.")
    review.add_argument("--json", action="store_true", help="Print the review as JSON.")
    review.add_argument(
        "--yes",
        action="store_true",
        help="After printing the outbound preview, perform one live call. Required for grok_cli and xai_api.",
    )
    review.add_argument(
        "--accept-data-terms",
        action="store_true",
        help="Turn on the labeled same-circle count. Off by default. Still not a traffic forecast.",
    )
    review.set_defaults(func=cmd_review)

    serve = sub.add_parser("serve", help="Local web UI. Mock only unless you also pass --yes.")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=47231)
    serve.add_argument(
        "--yes",
        action="store_true",
        help="Allow the page to request one live call. Still previews, still capped, still needs a key.",
    )
    serve.set_defaults(func=cmd_serve)

    backtest = sub.add_parser(
        "backtest",
        help="Optional offline experiment. Off unless you pass --accept-data-terms.",
    )
    backtest.add_argument("--fixture", help="Local JSON file. Default: fixtures/synthetic_circle.json")
    backtest.add_argument("--accept-data-terms", action="store_true")
    backtest.add_argument("--adapter", choices=["mock", "grok_cli", "xai_api"])
    backtest.add_argument("--json", action="store_true")
    backtest.set_defaults(func=cmd_backtest)

    spend = sub.add_parser("spend", help="Show the local live-call ledger and the caps.")
    spend.set_defaults(func=cmd_spend)

    terms = sub.add_parser("terms", help="Print the backtest data terms.")
    terms.set_defaults(func=cmd_terms)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except UserError as exc:
        sys.stderr.write(f"error: {exc}\n")
        return exc.code
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
