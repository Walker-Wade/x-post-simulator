import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.backtest import run_backtest  # noqa: E402
from x_post_simulator.errors import UserError  # noqa: E402

FIXTURE = ROOT / "fixtures" / "synthetic_circle.json"
FORBIDDEN_SNIPPETS = (
    "api.twitter.com",
    "api.x.com",
    "upload.twitter.com",
    "statuses/update",
    "create_tweet",
    "stripe.com",
    "oauth/token",
)


class BacktestFixtureTests(unittest.TestCase):
    def test_shipped_fixture_is_synthetic_and_the_score_is_not_perfect(self) -> None:
        report = run_backtest(FIXTURE, cwd=ROOT)
        self.assertTrue(report["synthetic_fixture"])
        self.assertFalse(report["engagement_prediction"])
        self.assertFalse(report["sent_off_machine"])
        self.assertFalse(report["fetched_from_x"])
        self.assertEqual(report["method"], "offline_tag_overlap")
        scores = [item["jaccard"] for item in report["items"]]
        self.assertTrue(any(score == "1.000000" for score in scores))
        self.assertTrue(any(score != "1.000000" for score in scores))
        handles = [item["handle"] for item in report["items"]]
        self.assertTrue(all(handle.endswith("_example") for handle in handles))

    def test_a_file_outside_the_checkout_may_name_a_public_handle(self) -> None:
        path = Path("/tmp/xpost-external-fixture.json")
        path.write_text(
            json.dumps(
                {
                    "posts": [
                        {
                            "id": "local-1",
                            "handle": "public_builder",
                            "text": "Released pond-skip 0.3 today.",
                            "human_tags": [],
                        }
                    ]
                }
            ),
            encoding="utf-8",
        )
        try:
            report = run_backtest(path, cwd=ROOT)
        finally:
            path.unlink(missing_ok=True)
        self.assertFalse(report["fixture_inside_checkout"])
        self.assertFalse(report["sent_off_machine"])
        self.assertFalse(report["fetched_from_x"])
        self.assertEqual(report["items"][0]["handle"], "public_builder")

    def test_repo_fixture_without_the_synthetic_flag_is_refused(self) -> None:
        path = ROOT / "fixtures" / "not-synthetic.json"
        path.write_text(
            json.dumps(
                {
                    "synthetic": False,
                    "posts": [
                        {"id": "a", "handle": "ada_example", "text": "Hello.", "human_tags": []}
                    ],
                }
            ),
            encoding="utf-8",
        )
        try:
            with self.assertRaises(UserError):
                run_backtest(path, cwd=ROOT)
        finally:
            path.unlink()


class ReadmeTests(unittest.TestCase):
    def test_both_readmes_name_the_guardrails(self) -> None:
        for name in ("README.md", "README.zh-CN.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            for snippet in (
                "--disable-web-search",
                "x_search",
                "--adapter mock",
                "0.25",
                "does not predict",
                "--accept-data-terms",
                "synthetic",
            ):
                self.assertIn(snippet, text, f"{name} missing {snippet}")


class SourceGuardTests(unittest.TestCase):
    def test_source_has_no_post_pay_or_account_client(self) -> None:
        offenders = []
        for path in (ROOT / "src").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            for snippet in FORBIDDEN_SNIPPETS:
                if snippet in text:
                    offenders.append(f"{path}: {snippet}")
            if "api.x.ai" in text and path.name != "xai_api.py" and path.name != "__init__.py":
                offenders.append(f"{path}: unexpected xAI host")
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
