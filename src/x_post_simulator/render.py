"""Plain-text reports. JSON is available with --json. Both include the disclaimer."""

from __future__ import annotations

import json
from typing import Any


def dump_json(payload: dict[str, Any]) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def render_review(payload: dict[str, Any]) -> str:
    lines = [
        "x-post-simulator",
        payload.get("banner") or "simulated review, not a traffic forecast",
        payload["disclaimer"],
        "",
        f"Adapter: {payload['adapter']}"
        + (" — nothing is sent off this machine." if not payload["sent_off_machine"] else " — a live call was made."),
        "",
        "Draft",
        "-----",
        payload["draft"],
        "",
    ]
    for persona in payload["personas"]:
        lines.append(persona["display_name"])
        lines.append("-" * len(persona["display_name"]))
        lines.append(persona["critique"])
        if persona["notes"]:
            lines.append("notes: " + ", ".join(persona["notes"]))
        lines.append("")
    if payload.get("audiences"):
        lines.append("Audience notes (public style samples)")
        lines.append("------------------------------------")
        for card in payload["audiences"]:
            lines.append(card["display_name"])
            lines.append(card["critique"])
            lines.append("")
    lines.append("Strategy rewrites")
    lines.append("-----------------")
    for index, rewrite in enumerate(payload["rewrites"], start=1):
        strategy = rewrite.get("strategy_label") or rewrite["label"]
        lines.append(f"{index}. {rewrite['label']} — {strategy}")
        lines.append(rewrite["text"])
        lines.append("why: " + rewrite["why"])
        lines.append("")
    if payload.get("fact_checks"):
        lines.append("Fact checks for a human")
        lines.append("-----------------------")
        for item in payload["fact_checks"]:
            lines.append(f"- [{item['status']}] {item['text']} ({item['reason']})")
        lines.append("")
    if payload.get("posting_time"):
        lines.append("Posting time")
        lines.append("------------")
        lines.append(payload["posting_time"]["note"])
        lines.append("")
    circle = payload.get("same_circle_stats") or {}
    if circle:
        lines.append("Same-circle stats")
        lines.append("-----------------")
        lines.append(circle.get("note") or circle.get("reason") or "")
        lines.append("")
    if payload.get("warnings"):
        lines.append("Warnings")
        lines.append("--------")
        lines.extend(f"- {warning}" for warning in payload["warnings"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def render_backtest(payload: dict[str, Any]) -> str:
    lines = [
        payload["label"],
        payload["disclaimer"],
        "Same-circle public-account backtest. Offline tag overlap only.",
        "Posts were not fetched from X and were not sent to a model.",
        f"Mean tag overlap (Jaccard): {payload['mean_jaccard']} across {payload['posts']} posts.",
        "This number is agreement with the notes in the file. It is not reach.",
        "",
    ]
    if payload.get("notice"):
        lines.append(payload["notice"])
        lines.append("")
    for item in payload["items"]:
        lines.append(f"{item['id']}  @{item['handle']}  jaccard {item['jaccard']}")
        lines.append(item["text"])
        lines.append("reviewer: " + (", ".join(item["reviewer_tags"]) or "(none)"))
        lines.append("notes in file: " + (", ".join(item["human_tags"]) or "(none)"))
        lines.append("overlap: " + (", ".join(item["overlap"]) or "(none)"))
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
