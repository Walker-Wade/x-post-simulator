"""Day-4 review sections that stay on this machine.

Audience notes come from the draft plus public style samples. Same-circle
stats stay off unless the caller passes the data-terms flag. Nothing here
ranks reach.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from x_post_simulator.offline_review import Note, problem_tags

MIN_POSTING_SAMPLES = 8
AUDIENCES = (
    (
        "skimming_builders",
        "Skimming builders",
        "People who decide from the first sentence. Drawn from public style samples, not from a private circle.",
    ),
    (
        "claim_checkers",
        "Claim checkers",
        "People who stop on numbers, “everyone”, and hype. Drawn from public style samples.",
    ),
    (
        "concrete_readers",
        "Concrete readers",
        "People who want one named behavior. Drawn from public style samples.",
    ),
)


def _repo_file(*parts: str) -> Path | None:
    cwd = Path.cwd().joinpath(*parts)
    packaged = Path(__file__).resolve().parents[2].joinpath(*parts)
    for path in (cwd, packaged):
        if path.is_file():
            return path
    return None


def audience_cards(draft: str, notes: list[Note]) -> list[dict[str, Any]]:
    problems = problem_tags(notes)
    first = draft.strip().split("\n", 1)[0]
    if len(first) > 140:
        first = first[:137].rstrip() + "..."
    skimming = (
        f'First line: "{first}" Name the work in that line.'
        if "vague_claim" in problems or "zh_hype" in problems or "missing_concrete" in problems
        else f'First line: "{first}" A skimming reader can tell what this is about.'
    )
    if problems:
        checking = (
            "Hold these for a human check before posting: " + ", ".join(problems) + ". This is not a traffic forecast."
        )
    else:
        checking = "No hype or unmeasured comparison was flagged. Still read the draft yourself. This is not a traffic forecast."
    if "vague_claim" in problems or "missing_concrete" in problems or "zh_hype" in problems:
        concrete = "Say the name of the thing and one behavior. Do not invent either."
    else:
        concrete = "The draft already names something concrete. Do not add a result you did not measure."
    texts = {
        "skimming_builders": skimming,
        "claim_checkers": checking,
        "concrete_readers": concrete,
    }
    cards = []
    for audience_id, display_name, basis in AUDIENCES:
        cards.append(
            {
                "id": audience_id,
                "display_name": display_name,
                "basis": "public_style_samples",
                "basis_note": basis,
                "same_circle_stats": False,
                "critique": texts[audience_id],
            }
        )
    return cards


def fact_checks(draft: str, notes: list[Note]) -> list[dict[str, str]]:
    """A list for a person to check. Status is never a truth verdict."""
    items: list[dict[str, str]] = []
    seen: set[str] = set()

    def add(text: str, reason: str) -> None:
        key = text.strip()
        if not key or key in seen:
            return
        seen.add(key)
        items.append({"text": key, "reason": reason, "status": "needs_human_review"})

    for note in notes:
        if note.kind != "problem":
            continue
        if note.tag in {"unmeasured_comparison", "outcome_boast", "engagement_promise", "zh_hype", "zh_needs_verification"}:
            add(note.evidence, note.tag)
    for match in re.finditer(r"\d+(?:\.\d+)?%|\d+(?:\.\d+)?\s*倍|[一二三四五六七八九十百千万]+\s*倍", draft):
        add(match.group(0), "quantity")
    return items


def load_style_samples(path: Path | None = None) -> list[dict[str, Any]]:
    target = path or _repo_file("fixtures", "style_samples.json")
    if target is None or not target.is_file():
        return []
    data = json.loads(target.read_text(encoding="utf-8"))
    samples = data.get("samples") if isinstance(data, dict) else None
    if not isinstance(samples, list):
        return []
    clean = []
    for sample in samples:
        if isinstance(sample, dict) and isinstance(sample.get("hour_utc"), int):
            clean.append({"id": str(sample.get("id", "")), "hour_utc": sample["hour_utc"]})
    return clean


def posting_note(samples: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    rows = load_style_samples() if samples is None else samples
    count = len(rows)
    if count < MIN_POSTING_SAMPLES:
        return {
            "ranked": False,
            "reason": "too_few_samples",
            "sample_count": count,
            "minimum_samples": MIN_POSTING_SAMPLES,
            "note": (
                f"{count} public style samples are below {MIN_POSTING_SAMPLES}. "
                "Refusing to rank a posting time. This is not a traffic forecast."
            ),
            "engagement_prediction": False,
        }
    counts: dict[int, int] = {}
    for row in rows:
        hour = int(row["hour_utc"])
        counts[hour] = counts.get(hour, 0) + 1
    hour, seen = max(counts.items(), key=lambda item: (item[1], -item[0]))
    return {
        "ranked": False,
        "reason": "habit_count_only",
        "sample_count": count,
        "minimum_samples": MIN_POSTING_SAMPLES,
        "habit_hour_utc": hour,
        "habit_count": seen,
        "note": (
            f"In {count} public style samples, {hour:02d}:00 UTC appears {seen} times. "
            "That is a habit count, not a ranking of reach."
        ),
        "engagement_prediction": False,
    }


def same_circle_block(accept_data_terms: bool) -> dict[str, Any]:
    if not accept_data_terms:
        return {
            "enabled": False,
            "reason": "Off unless you pass --accept-data-terms. This review uses public style samples only.",
            "engagement_prediction": False,
        }
    path = _repo_file("fixtures", "synthetic_circle.json")
    posts = 0
    if path is not None:
        data = json.loads(path.read_text(encoding="utf-8"))
        posts = len(data.get("posts") or [])
    return {
        "enabled": True,
        "label": "EXPERIMENT — not an engagement prediction",
        "source": "synthetic_fixture" if path else "missing",
        "posts": posts,
        "fetched_from_x": False,
        "sent_off_machine": False,
        "note": "Counts of the local synthetic fixture only. No reaction counts and no reach.",
        "engagement_prediction": False,
    }


def attach_local(payload: dict[str, Any], draft: str, *, accept_data_terms: bool = False) -> dict[str, Any]:
    from x_post_simulator.offline_review import collect_notes
    from x_post_simulator.radar import matching_facts
    from x_post_simulator.schema import assert_no_prediction_keys

    notes = collect_notes(draft)
    payload["audiences"] = audience_cards(draft, notes)
    payload["fact_checks"] = fact_checks(draft, notes)
    payload["posting_time"] = posting_note()
    payload["reviewed_facts"] = matching_facts(draft)
    payload["same_circle_stats"] = same_circle_block(accept_data_terms)
    payload["engagement_prediction"] = False
    assert_no_prediction_keys(payload)
    return payload
