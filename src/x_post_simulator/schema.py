"""Review envelope and checks that model output stays a critique."""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from typing import Any

from x_post_simulator import BANNER, DISCLAIMER, PERSONAS, REWRITES
from x_post_simulator.errors import UserError

# Keys a model must not add. Values may still quote a draft that used these words.
FORBIDDEN_KEYS = {
    "predicted_likes",
    "predicted_reposts",
    "predicted_impressions",
    "virality",
    "virality_score",
    "engagement_score",
    "reach_score",
    "viral_score",
    "performance_score",
    "impressions",
    "expected_likes",
    "expected_reposts",
}

# Phrases that state a forecast. Warning a draft about its own claim is allowed.
PREDICTION_PHRASES = (
    "i predict",
    "predicted likes",
    "predicted reposts",
    "predicted impressions",
    "engagement score",
    "virality score",
    "reach score",
    "this will get",
    "you'll get more",
    "you will get more",
    "expect more likes",
    "expect more reposts",
    "will go viral",
    "going viral",
)


def draft_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _walk_keys(value: Any, found: list[str]) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            if str(key).lower() in FORBIDDEN_KEYS:
                found.append(str(key))
            _walk_keys(child, found)
    elif isinstance(value, list):
        for child in value:
            _walk_keys(child, found)


def assert_no_prediction_keys(value: Any) -> None:
    """Reject fields that would turn a critique into an engagement score."""
    found: list[str] = []
    _walk_keys(value, found)
    if found:
        raise UserError(
            "Refusing output that contains engagement-prediction fields: " + ", ".join(found)
        )


def prediction_hits(text: str) -> list[str]:
    lowered = text.lower()
    return [phrase for phrase in PREDICTION_PHRASES if phrase in lowered]


def assert_rewrites_do_not_forecast(rewrites: list[dict[str, Any]]) -> None:
    blob = json.dumps(
        [{"text": item.get("text", ""), "why": item.get("why", "")} for item in rewrites],
        ensure_ascii=False,
    )
    hit = prediction_hits(blob)
    if hit:
        raise UserError("Refusing a rewrite that forecasts engagement (" + ", ".join(hit) + ").")


def strip_fences(text: str) -> str:
    stripped = text.strip()
    match = re.fullmatch(r"```(?:json)?\s*([\s\S]*?)\s*```", stripped, re.I)
    if match:
        return match.group(1).strip()
    return stripped


def parse_model_json(raw: str) -> dict[str, Any]:
    """Parse a model reply, including a grok `--output-format json` wrapper."""
    try:
        data = json.loads(strip_fences(raw))
    except json.JSONDecodeError as exc:
        raise UserError(f"Model output was not JSON: {exc}") from exc
    if isinstance(data, dict) and "personas" not in data and isinstance(data.get("text"), str):
        try:
            data = json.loads(strip_fences(data["text"]))
        except json.JSONDecodeError as exc:
            raise UserError(f"Model text was not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise UserError("Model output was not a JSON object.")
    assert_no_prediction_keys(data)
    return data


def _as_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UserError(f"Model output is missing text for {field}.")
    text = value.strip()
    if len(text) > 4000:
        text = text[:3997].rstrip() + "..."
    return text


def personas_and_rewrites(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Keep the three canonical personas and rewrites. Drop extra model keys."""
    raw_personas = payload.get("personas")
    raw_rewrites = payload.get("rewrites")
    if not isinstance(raw_personas, list) or not isinstance(raw_rewrites, list):
        raise UserError("Model output needs personas and rewrites arrays.")
    by_persona = {}
    for item in raw_personas:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_persona[item["id"]] = item
    by_rewrite = {}
    for item in raw_rewrites:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            by_rewrite[item["id"]] = item

    personas: list[dict[str, Any]] = []
    for persona_id, display_name in PERSONAS:
        item = by_persona.get(persona_id)
        if item is None:
            raise UserError(f"Model output is missing persona {persona_id}.")
        notes = item.get("notes") or []
        if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
            raise UserError(f"Persona {persona_id} notes must be a list of strings.")
        personas.append(
            {
                "id": persona_id,
                "display_name": display_name,
                "critique": _as_text(item.get("critique"), persona_id),
                "notes": [note.strip() for note in notes if note.strip()],
            }
        )

    rewrites: list[dict[str, Any]] = []
    for rewrite_id, label in REWRITES:
        item = by_rewrite.get(rewrite_id)
        if item is None:
            raise UserError(f"Model output is missing rewrite {rewrite_id}.")
        rewrites.append(
            {
                "id": rewrite_id,
                "label": label,
                "text": _as_text(item.get("text"), rewrite_id),
                "why": _as_text(item.get("why"), f"{rewrite_id} why"),
            }
        )
    critique_hits = prediction_hits("\n".join(item["critique"] for item in personas))
    if critique_hits:
        raise UserError(
            "Refusing a critique that forecasts engagement (" + ", ".join(critique_hits) + ")."
        )
    assert_rewrites_do_not_forecast(rewrites)
    assert_no_prediction_keys({"personas": personas, "rewrites": rewrites})
    return personas, rewrites


def money(value: Decimal | str | int) -> str:
    amount = value if isinstance(value, Decimal) else Decimal(str(value))
    return f"{amount.quantize(Decimal('0.000001')):.6f}"


def envelope(
    *,
    draft: str,
    adapter: str,
    model: str | None,
    personas: list[dict[str, Any]],
    rewrites: list[dict[str, Any]],
    cost: dict[str, Any],
    sent_off_machine: bool,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    body = {
        "product": "x-post-simulator",
        "kind": "pre_post_review",
        "disclaimer": DISCLAIMER,
        "engagement_prediction": False,
        "adapter": adapter,
        "model": model,
        "sent_off_machine": sent_off_machine,
        "draft_sha256": draft_sha256(draft),
        "draft": draft,
        "personas": personas,
        "rewrites": rewrites,
        "banner": BANNER,
        "warnings": list(warnings or []),
        "cost": cost,
    }
    assert_no_prediction_keys(body)
    assert_rewrites_do_not_forecast(body["rewrites"])
    if len(body["personas"]) != 3 or len(body["rewrites"]) != 3:
        raise UserError("A review needs exactly three personas and three rewrites.")
    return body
