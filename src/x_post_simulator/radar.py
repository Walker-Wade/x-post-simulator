"""Read reviewed facts in the xpost.v1 contract.

grok-radar's own example-w01 was not in this environment. The fixture
`fixtures/grok-radar/example-w01.json` is the contract that sibling should
match. Facts are public observations. They are not private posts and they
are not an engagement score.

Optional stdio MCP: one JSON-RPC request, method `facts/list`, then exit.
Nothing is sent to xAI.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from x_post_simulator.errors import UserError
from x_post_simulator.schema import FORBIDDEN_KEYS, assert_no_prediction_keys

SCHEMA = "xpost.v1"
FACT_STATUSES = {"reviewed", "needs_human_check"}


def default_fixture() -> Path | None:
    candidates = (
        Path.cwd() / "fixtures" / "grok-radar" / "example-w01.json",
        Path(__file__).resolve().parents[2] / "fixtures" / "grok-radar" / "example-w01.json",
    )
    for path in candidates:
        if path.is_file():
            return path
    return None


def validate_bundle(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise UserError("xpost.v1 bundle must be a JSON object.")
    if data.get("schema") != SCHEMA:
        raise UserError(f"xpost.v1 schema field must be {SCHEMA!r}.")
    if data.get("engagement_prediction") is not False:
        raise UserError("xpost.v1 engagement_prediction must be false.")
    if data.get("kind") != "reviewed_facts":
        raise UserError("xpost.v1 kind must be reviewed_facts.")
    facts = data.get("facts")
    if not isinstance(facts, list) or not facts:
        raise UserError("xpost.v1 needs a non-empty facts array.")
    assert_no_prediction_keys(data)
    cleaned: list[dict[str, Any]] = []
    for index, fact in enumerate(facts):
        if not isinstance(fact, dict):
            raise UserError(f"Fact {index} is not an object.")
        for key in fact:
            if str(key).lower() in FORBIDDEN_KEYS or str(key).lower() in {"likes", "reposts", "impressions"}:
                raise UserError(f"Fact {fact.get('id', index)} carries a forbidden field {key}.")
        for required in ("id", "topic", "statement", "status", "needs_human_check", "evidence"):
            if required not in fact:
                raise UserError(f"Fact {index} is missing {required}.")
        if fact["status"] not in FACT_STATUSES:
            raise UserError(f"Fact {fact['id']} has status {fact['status']!r}.")
        if not isinstance(fact["needs_human_check"], bool):
            raise UserError(f"Fact {fact['id']} needs_human_check must be a boolean.")
        if not isinstance(fact["statement"], str) or not fact["statement"].strip():
            raise UserError(f"Fact {fact['id']} needs a statement.")
        cleaned.append(
            {
                "id": str(fact["id"]),
                "topic": str(fact["topic"]),
                "statement": fact["statement"].strip(),
                "status": fact["status"],
                "needs_human_check": fact["needs_human_check"],
                "evidence": str(fact["evidence"]),
            }
        )
    return {
        "schema": SCHEMA,
        "kind": "reviewed_facts",
        "id": str(data.get("id") or ""),
        "week": str(data.get("week") or ""),
        "producer": str(data.get("producer") or ""),
        "engagement_prediction": False,
        "same_circle_stats": False,
        "facts": cleaned,
    }


def load_bundle(path: Path | None = None) -> dict[str, Any]:
    target = path or default_fixture()
    if target is None:
        raise UserError("xpost.v1 fixture was not found. Expected fixtures/grok-radar/example-w01.json.")
    try:
        data = json.loads(Path(target).read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UserError(f"xpost.v1 fixture is not JSON: {exc}") from exc
    return validate_bundle(data)


def read_mcp(command: list[str], *, bundle_id: str = "example-w01", timeout: int = 5) -> dict[str, Any]:
    """One stdio JSON-RPC call. `command` is a local process, not an xAI URL."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "facts/list",
        "params": {"schema": SCHEMA, "id": bundle_id},
    }
    try:
        completed = subprocess.run(
            command,
            input=json.dumps(request) + "\n",
            text=True,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise UserError(f"Radar MCP command was not found: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise UserError("Radar MCP timed out. No xAI call was made.") from exc
    if completed.returncode != 0:
        raise UserError(f"Radar MCP exited {completed.returncode}: {completed.stderr.strip()[:400]}")
    try:
        message = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise UserError("Radar MCP did not return JSON.") from exc
    if not isinstance(message, dict) or "result" not in message:
        raise UserError("Radar MCP response has no result.")
    return validate_bundle(message["result"])


def matching_facts(draft: str, bundle: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    try:
        loaded = bundle if bundle is not None else load_bundle()
    except UserError:
        return []
    lowered = draft.lower()
    matched = []
    for fact in loaded["facts"]:
        topic = fact["topic"].lower()
        if topic and topic in lowered:
            matched.append(fact)
    return matched
