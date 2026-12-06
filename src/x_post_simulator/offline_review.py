"""Deterministic reviewer used by mock mode and the offline backtest.

Phrase lists are English. A draft that already names a concrete thing and
does not promise a reaction comes back with little to change. Nothing here
forecasts likes, reposts, or reach.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from x_post_simulator import PERSONAS, REWRITES

VAGUE_RE = re.compile(r"\b(a thing|something|some stuff|stuff)\b", re.I)
ENGAGEMENT_RE = re.compile(
    r"you won'?t believe|the engagement|\bviral\b|\blikes\b|\breposts?\b|\bimpressions\b|go(?:ing)? viral|this will get",
    re.I,
)
OUTCOME_RE = re.compile(r"change how everyone|everyone will|guaranteed|guarantee", re.I)
THANKS_RE = re.compile(r"thanks to the community", re.I)
HASHTAG_RE = re.compile(r"#\w+")
SHOUTY_RE = re.compile(r"!{3,}")
UNMEASURED_RE = re.compile(
    r"\b(cut|faster|slower|improved|reduced|increased|decreased)\b",
    re.I,
)
CONCRETE_RE = re.compile(
    r"https?://\S+|`[^`]+`|\b\d+(?:\.\d+)+\b|\b\w*\d\w*\b|\b[A-Za-z]{2,}(?:-[A-Za-z0-9]{2,})+\b"
)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

PLACEHOLDER = "I shipped [name]. It [does this concrete thing] for [who it is for]."
LOWER_FALLBACK = (
    "I shipped an update. Lines about reactions and about changing how everyone posts are gone. "
    "Name the update before you publish it."
)


@dataclass(frozen=True)
class Note:
    tag: str
    evidence: str
    kind: str = "problem"

    def as_dict(self) -> dict[str, str]:
        return {"tag": self.tag, "evidence": self.evidence, "kind": self.kind}


def concrete_tokens(draft: str) -> list[str]:
    without_tags = HASHTAG_RE.sub(" ", draft)
    found: list[str] = []
    for match in CONCRETE_RE.finditer(without_tags):
        token = match.group(0).strip()
        if token and token not in found:
            found.append(token)
        if len(found) == 8:
            break
    return found


def _sentence_spans(draft: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+", draft.strip())
    return [part.strip() for part in parts if part.strip()]


def _snippet(draft: str, match: re.Match[str]) -> str:
    start = draft.rfind(".", 0, match.start())
    start = 0 if start < 0 else start + 1
    end = draft.find(".", match.end())
    end = len(draft) if end < 0 else end + 1
    text = " ".join(draft[start:end].split())
    if len(text) > 140:
        text = text[:137].rstrip() + "..."
    return text


def collect_notes(draft: str) -> list[Note]:
    notes: list[Note] = []
    if CJK_RE.search(draft):
        notes.append(
            Note(
                "english_lists_skipped",
                "English phrase lists do not cover Chinese wording. The Chinese lexicon still checks topics, hype, and claims that need a human check.",
                "info",
            )
        )
        from x_post_simulator.lexicon_zh import chinese_notes

        notes.extend(chinese_notes(draft))
    vague = VAGUE_RE.search(draft)
    if vague:
        notes.append(Note("vague_claim", _snippet(draft, vague)))
    engagement = ENGAGEMENT_RE.search(draft)
    if engagement:
        notes.append(Note("engagement_promise", _snippet(draft, engagement)))
    outcome = OUTCOME_RE.search(draft)
    if outcome:
        notes.append(Note("outcome_boast", _snippet(draft, outcome)))
    hashtags = HASHTAG_RE.findall(draft)
    if len(hashtags) >= 3:
        notes.append(Note("hashtag_pile", " ".join(hashtags)))
    shouty = SHOUTY_RE.search(draft)
    if shouty:
        notes.append(Note("shouty", shouty.group(0)))
    if not concrete_tokens(draft) and any(note.tag == "vague_claim" for note in notes):
        notes.append(
            Note(
                "missing_concrete",
                "No name, version, URL, or quoted title is in the draft.",
            )
        )
    unmeasured = UNMEASURED_RE.search(draft)
    if unmeasured and not re.search(r"\d", draft):
        notes.append(Note("unmeasured_comparison", _snippet(draft, unmeasured)))
    if len(draft) > 500:
        notes.append(Note("long_for_a_quick_read", f"{len(draft)} characters."))
    return notes


def problem_tags(notes: list[Note]) -> list[str]:
    tags: list[str] = []
    for note in notes:
        if note.kind == "problem" and note.tag not in tags:
            tags.append(note.tag)
    return tags


def _has_zh_hype(sentence: str) -> bool:
    from x_post_simulator.lexicon_zh import HYPE

    lowered = sentence.lower()
    return any(word.lower() in lowered for word in HYPE)


def _clean_sentence(sentence: str, *, drop_outcome: bool) -> str | None:
    if THANKS_RE.search(sentence) or ENGAGEMENT_RE.search(sentence) or _has_zh_hype(sentence):
        return None
    if drop_outcome and OUTCOME_RE.search(sentence):
        return None
    cleaned = HASHTAG_RE.sub("", sentence)
    cleaned = re.sub(r"^just\s+", "", cleaned, flags=re.I)
    cleaned = re.sub(r"!+", ".", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .。")
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    if not cleaned:
        return None
    return cleaned[0].upper() + cleaned[1:] + "."


def edited_text(draft: str, *, drop_outcome: bool) -> str | None:
    kept = [
        cleaned
        for sentence in _sentence_spans(draft)
        if (cleaned := _clean_sentence(sentence, drop_outcome=drop_outcome))
    ]
    if not kept:
        return None
    return " ".join(kept)


def _critique_skeptical(notes: list[Note]) -> str:
    problems = [note for note in notes if note.kind == "problem"]
    if not problems:
        return (
            "The draft names something concrete and does not promise a reaction. "
            "Read the first sentence alone and check that a stranger can say what you made. "
            "I am not scoring a reaction."
        )
    by = {note.tag: note.evidence for note in problems}
    lines: list[str] = []
    if "vague_claim" in by:
        lines.append(f"The draft never names the work ({by['vague_claim']}).")
    if "engagement_promise" in by:
        lines.append(f"Delete the reaction claim ({by['engagement_promise']}). I am not scoring one.")
    if "outcome_boast" in by:
        lines.append(f"This boasts about an outcome ({by['outcome_boast']}). Say what the work does instead.")
    if "hashtag_pile" in by:
        lines.append(f"The hashtags are standing in for a sentence ({by['hashtag_pile']}).")
    if "shouty" in by:
        lines.append("The extra exclamation marks are not a fact.")
    if "missing_concrete" in by:
        lines.append(by["missing_concrete"])
    if "unmeasured_comparison" in by:
        lines.append(f"The comparison has no number ({by['unmeasured_comparison']}).")
    if "zh_hype" in by:
        lines.append(f"Hype words need to come out ({by['zh_hype']}).")
    if "zh_needs_verification" in by:
        lines.append(f"A person still has to check this ({by['zh_needs_verification']}).")
    if "long_for_a_quick_read" in by:
        lines.append(by["long_for_a_quick_read"] + " Consider one idea.")
    if not lines:
        lines.append("I do not buy the claim as written.")
    if not any("not scoring" in line for line in lines):
        lines.append("I am not scoring a reaction.")
    return " ".join(lines)


def _critique_scanner(draft: str, notes: list[Note]) -> str:
    first = _sentence_spans(draft)[0]
    vague = any(note.tag in {"vague_claim", "zh_hype"} for note in notes)
    if vague:
        return (
            f'First sentence: "{first}" A skimming reader never learns what you made. '
            "Lead with the name of the thing and one thing it does."
        )
    return (
        f'First sentence: "{first}" A skimming reader can tell what this is about. '
        "Keep that name in the first line."
    )


def _critique_editor(notes: list[Note]) -> str:
    problems = [note.tag for note in notes if note.kind == "problem"]
    if not problems:
        return (
            "I would not ask you to soften a claim, because the draft does not make one "
            "about other people's reactions. I did not check facts you did not write."
        )
    return (
        "Delete or rewrite the lines tagged "
        + ", ".join(problems)
        + ". Do not replace them with a softer promise about reach. "
        "If a fact is missing, leave a blank you will fill, and do not invent it."
    )


def build_rewrites(draft: str, notes: list[Note]) -> list[dict[str, str]]:
    tighter = edited_text(draft, drop_outcome=False) or "I shipped an update."
    tokens = concrete_tokens(draft)
    vague = any(note.tag == "vague_claim" for note in notes)
    if vague or not tokens:
        specific = PLACEHOLDER
        specific_why = "The draft never names the work, so the blanks are for you. Nothing was invented."
    else:
        specific = tighter
        missing = [token for token in tokens if token not in specific]
        if missing:
            specific = specific + " Kept from the draft: " + ", ".join(missing) + "."
        specific_why = "Kept the concrete names already in the draft and did not add any."
    lowered = edited_text(draft, drop_outcome=True)
    if lowered is None:
        lowered = LOWER_FALLBACK
        lower_why = "The reaction lines and the outcome boast were the whole draft, so this is the calm remainder."
    elif lowered == tighter:
        lower_why = "Nothing in the draft promises a reaction or an outcome, so this matches the tighter edit."
    else:
        lower_why = "Drops lines that boast about an outcome or a reaction, and keeps the rest."
    text_by_id = {
        "tighter": (
            "cut_noise",
            "Cut noise",
            tighter,
            "Cuts hashtags, the thanks shout, and lines that promise engagement. The outcome boast, if any, is still here on purpose.",
        ),
        "more_specific": ("name_the_work", "Name the work", specific, specific_why),
        "lower_claim": ("drop_the_boast", "Drop the boast", lowered, lower_why),
    }
    rewrites = []
    for rewrite_id, label in REWRITES:
        strategy, strategy_label, text, why = text_by_id[rewrite_id]
        rewrites.append(
            {
                "id": rewrite_id,
                "label": label,
                "strategy": strategy,
                "strategy_label": strategy_label,
                "text": text,
                "why": why,
            }
        )
    return rewrites


def review_parts(draft: str) -> tuple[list[dict[str, object]], list[dict[str, str]], list[Note]]:
    notes = collect_notes(draft)
    problem_ids = problem_tags(notes)
    critiques = {
        "skeptical_peer": _critique_skeptical(notes),
        "busy_scanner": _critique_scanner(draft, notes),
        "careful_editor": _critique_editor(notes),
    }
    personas: list[dict[str, object]] = []
    for persona_id, display_name in PERSONAS:
        personas.append(
            {
                "id": persona_id,
                "display_name": display_name,
                "critique": critiques[persona_id],
                "notes": list(problem_ids),
            }
        )
    return personas, build_rewrites(draft, notes), notes
