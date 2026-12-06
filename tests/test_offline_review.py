import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.offline_review import (  # noqa: E402
    LOWER_FALLBACK,
    PLACEHOLDER,
    collect_notes,
    problem_tags,
    review_parts,
)
from x_post_simulator.schema import envelope  # noqa: E402
from x_post_simulator.cost import Caps, cost_block  # noqa: E402
from decimal import Decimal  # noqa: E402


SHIP = (
    "Just shipped a thing and it's going to change how everyone posts. "
    "You won't believe the engagement. Huge thanks to the community!!! "
    "#buildinpublic #AI #viral"
)


class OfflineReviewTests(unittest.TestCase):
    def test_example_draft_tags_and_rewrites(self) -> None:
        notes = collect_notes(SHIP)
        self.assertEqual(
            problem_tags(notes),
            [
                "vague_claim",
                "engagement_promise",
                "outcome_boast",
                "hashtag_pile",
                "shouty",
                "missing_concrete",
            ],
        )
        personas, rewrites, _notes = review_parts(SHIP)
        self.assertEqual([item["id"] for item in personas], ["skeptical_peer", "busy_scanner", "careful_editor"])
        self.assertEqual([item["id"] for item in rewrites], ["tighter", "more_specific", "lower_claim"])
        by_id = {item["id"]: item for item in rewrites}
        self.assertEqual(by_id["tighter"]["text"], "Shipped a thing and it's going to change how everyone posts.")
        self.assertEqual(by_id["more_specific"]["text"], PLACEHOLDER)
        self.assertEqual(by_id["lower_claim"]["text"], LOWER_FALLBACK)
        self.assertNotIn("#viral", by_id["tighter"]["text"])
        self.assertNotIn("engagement", by_id["lower_claim"]["text"].lower())

    def test_concrete_draft_keeps_names_and_invents_nothing(self) -> None:
        draft = "Released pond-skip 0.3. It exports a CSV of your local notes."
        self.assertEqual(problem_tags(collect_notes(draft)), [])
        _personas, rewrites, _notes = review_parts(draft)
        for rewrite in rewrites:
            self.assertIn("pond-skip", rewrite["text"])
            self.assertIn("0.3", rewrite["text"])
            self.assertNotIn("[name]", rewrite["text"])

    def test_unmeasured_comparison_without_a_number(self) -> None:
        draft = "We cut deploy time by rewriting the queue worker. The notes are in the project readme."
        self.assertEqual(problem_tags(collect_notes(draft)), ["unmeasured_comparison"])

    def test_envelope_is_not_a_forecast(self) -> None:
        personas, rewrites, _notes = review_parts(SHIP)
        payload = envelope(
            draft=SHIP,
            adapter="mock",
            model=None,
            personas=personas,
            rewrites=rewrites,
            sent_off_machine=False,
            cost=cost_block(
                estimated=Decimal("0"),
                recorded=Decimal("0"),
                cumulative=Decimal("0"),
                caps=Caps(Decimal("0.25"), Decimal("3.00"), False),
                charged=False,
            ),
        )
        self.assertFalse(payload["engagement_prediction"])
        self.assertIn("does not predict", payload["disclaimer"])
        self.assertEqual(len(payload["personas"]), 3)
        self.assertEqual(len(payload["rewrites"]), 3)


if __name__ == "__main__":
    unittest.main()
