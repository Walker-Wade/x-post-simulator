"""Offline tag-overlap experiment.

The shipped fixture is fictional. A file outside the repository may hold up to
25 public posts after the data-terms flag. Posts are not fetched and are not
sent to a model. The score compares the offline tagger with notes already in
the file. It is not an engagement prediction.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

from x_post_simulator import DISCLAIMER
from x_post_simulator.errors import UserError
from x_post_simulator.offline_review import collect_notes, problem_tags
from x_post_simulator.schema import assert_no_prediction_keys
from x_post_simulator.terms import terms_sha256

MAX_POSTS = 25
MAX_POST_CHARS = 4_000
MAX_FILE_BYTES = 200_000
HANDLE_IN_REPO = re.compile(r"^[a-z0-9_]+_example$")


def _jaccard(left: set[str], right: set[str]) -> Decimal:
    if not left and not right:
        return Decimal("1.000000")
    score = Decimal(len(left & right)) / Decimal(len(left | right))
    return score.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def load_fixture(path: Path, *, cwd: Path) -> dict[str, Any]:
    if not path.is_file():
        raise UserError(f"Fixture not found: {path}")
    size = path.stat().st_size
    if size > MAX_FILE_BYTES:
        raise UserError(
            f"Fixture is {size} bytes. This scaffold stops at {MAX_FILE_BYTES} so it is not a bulk archive."
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise UserError(f"Fixture is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise UserError("Fixture must be a JSON object.")
    if data.get("fetched_from_x") is True:
        raise UserError("This program does not fetch posts from X. Remove fetched_from_x or set it false.")

    resolved = path.resolve()
    inside_repo = resolved.is_relative_to(cwd.resolve())
    if inside_repo:
        if data.get("synthetic") is not True:
            raise UserError(
                "A fixture inside this checkout must set synthetic to true. "
                "Do not commit other people's posts. Put a local file outside the repo if you have terms to use it."
            )
    posts = data.get("posts")
    if not isinstance(posts, list) or not posts:
        raise UserError("Fixture needs a non-empty posts array.")
    if len(posts) > MAX_POSTS:
        raise UserError(f"This scaffold reads at most {MAX_POSTS} posts.")

    normalized: list[dict[str, Any]] = []
    for index, post in enumerate(posts):
        if not isinstance(post, dict):
            raise UserError(f"Post {index} is not an object.")
        text = post.get("text")
        handle = post.get("handle")
        post_id = post.get("id")
        human = post.get("human_tags")
        if not isinstance(text, str) or not text.strip():
            raise UserError(f"Post {index} needs text.")
        if len(text) > MAX_POST_CHARS:
            raise UserError(f"Post {post_id or index} is longer than {MAX_POST_CHARS} characters.")
        if not isinstance(handle, str) or not handle.strip():
            raise UserError(f"Post {index} needs a handle.")
        if not isinstance(post_id, str) or not post_id.strip():
            raise UserError(f"Post {index} needs an id.")
        if not isinstance(human, list) or not all(isinstance(tag, str) for tag in human):
            raise UserError(f"Post {post_id} needs human_tags as a list of strings.")
        if inside_repo and not HANDLE_IN_REPO.fullmatch(handle):
            raise UserError(
                f"Shipped fixture handles must end in _example (got {handle}). "
                "Real handles do not belong in the repository."
            )
        normalized.append(
            {
                "id": post_id,
                "handle": handle,
                "text": text.strip(),
                "human_tags": human,
            }
        )
    return {
        "posts": normalized,
        "synthetic": data.get("synthetic") is True,
        "inside_repo": inside_repo,
        "notice": data.get("notice") if isinstance(data.get("notice"), str) else "",
    }


def run_backtest(path: Path, *, cwd: Path | None = None) -> dict[str, Any]:
    cwd = cwd or Path.cwd()
    loaded = load_fixture(path, cwd=cwd)
    items = []
    scores: list[Decimal] = []
    for post in loaded["posts"]:
        notes = collect_notes(post["text"])
        reviewer = problem_tags(notes)
        human = list(dict.fromkeys(post["human_tags"]))
        overlap = [tag for tag in reviewer if tag in human]
        score = _jaccard(set(reviewer), set(human))
        scores.append(score)
        items.append(
            {
                "id": post["id"],
                "handle": post["handle"],
                "text": post["text"],
                "reviewer_tags": reviewer,
                "human_tags": human,
                "overlap": overlap,
                "jaccard": f"{score:.6f}",
            }
        )
    mean = sum(scores, start=Decimal("0")) / Decimal(len(scores))
    mean_q = mean.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
    report = {
        "product": "x-post-simulator",
        "kind": "backtest_experiment",
        "label": "EXPERIMENT — not an engagement prediction",
        "disclaimer": DISCLAIMER,
        "engagement_prediction": False,
        "method": "offline_tag_overlap",
        "sent_off_machine": False,
        "fetched_from_x": False,
        "data_terms_sha256": terms_sha256(),
        "fixture": str(path),
        "synthetic_fixture": loaded["synthetic"],
        "fixture_inside_checkout": loaded["inside_repo"],
        "notice": loaded["notice"],
        "posts": len(items),
        "mean_jaccard": f"{mean_q:.6f}",
        "items": items,
    }
    assert_no_prediction_keys(report)
    return report
