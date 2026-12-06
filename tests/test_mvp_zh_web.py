import json
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.offline_review import collect_notes, problem_tags  # noqa: E402
from x_post_simulator.radar import load_bundle, matching_facts, read_mcp, validate_bundle  # noqa: E402
from x_post_simulator.review_mvp import posting_note, same_circle_block  # noqa: E402
from x_post_simulator.errors import UserError  # noqa: E402
from x_post_simulator.web import Handler  # noqa: E402
from x_post_simulator.cli import main  # noqa: E402
from contextlib import redirect_stderr, redirect_stdout  # noqa: E402
from io import StringIO  # noqa: E402


ZH_HYPE = "这个开源模型绝对颠覆所有人，速度快了十倍。"
ZH_PLAIN = "发布了 pond-skip 0.3，它导出本地笔记的 CSV。"


class ChineseLexiconTests(unittest.TestCase):
    def test_hype_and_unverified_claim(self) -> None:
        tags = problem_tags(collect_notes(ZH_HYPE))
        self.assertIn("zh_hype", tags)
        self.assertIn("zh_needs_verification", tags)
        self.assertIn("zh_topic", [note.tag for note in collect_notes(ZH_HYPE)])

    def test_plain_chinese_release_is_not_hype(self) -> None:
        tags = problem_tags(collect_notes(ZH_PLAIN))
        self.assertNotIn("zh_hype", tags)
        self.assertNotIn("zh_needs_verification", tags)


class ReviewMvpTests(unittest.TestCase):
    def test_default_posting_note_refuses_to_rank(self) -> None:
        note = posting_note()
        self.assertFalse(note["ranked"])
        self.assertEqual(note["reason"], "too_few_samples")
        self.assertLess(note["sample_count"], note["minimum_samples"])
        self.assertFalse(note["engagement_prediction"])

    def test_enough_samples_still_do_not_rank_reach(self) -> None:
        samples = [{"hour_utc": 9 if index < 5 else 15} for index in range(8)]
        note = posting_note(samples)
        self.assertFalse(note["ranked"])
        self.assertEqual(note["habit_hour_utc"], 9)
        self.assertNotIn("likes", note["note"].lower())

    def test_same_circle_stays_off(self) -> None:
        off = same_circle_block(False)
        self.assertFalse(off["enabled"])
        on = same_circle_block(True)
        self.assertTrue(on["enabled"])
        self.assertFalse(on["engagement_prediction"])
        self.assertNotIn("likes", json.dumps(on).lower())
        self.assertNotIn("reposts", json.dumps(on).lower())

    def test_mock_review_carries_the_banner_and_fact_list(self) -> None:
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main(["review", "--adapter", "mock", "--json", str(ROOT / "examples" / "drafts" / "ship-note.txt")])
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["banner"], "simulated review, not a traffic forecast")
        self.assertFalse(payload["engagement_prediction"])
        self.assertEqual(len(payload["audiences"]), 3)
        self.assertTrue(all(card["same_circle_stats"] is False for card in payload["audiences"]))
        self.assertEqual(len(payload["rewrites"]), 3)
        self.assertEqual(
            [item["strategy"] for item in payload["rewrites"]],
            ["cut_noise", "name_the_work", "drop_the_boast"],
        )
        self.assertTrue(payload["fact_checks"])
        self.assertTrue(all(item["status"] == "needs_human_review" for item in payload["fact_checks"]))
        self.assertFalse(payload["posting_time"]["ranked"])
        self.assertFalse(payload["same_circle_stats"]["enabled"])


class RadarContractTests(unittest.TestCase):
    def test_example_w01_is_valid_and_matches_a_topic(self) -> None:
        bundle = load_bundle(ROOT / "fixtures" / "grok-radar" / "example-w01.json")
        self.assertEqual(bundle["schema"], "xpost.v1")
        self.assertEqual(bundle["id"], "example-w01")
        self.assertFalse(bundle["engagement_prediction"])
        matched = matching_facts("Check grok-cli before you post.", bundle)
        self.assertEqual([fact["id"] for fact in matched], ["w01-cli-flags"])

    def test_prediction_bundle_is_rejected(self) -> None:
        bad = load_bundle(ROOT / "fixtures" / "grok-radar" / "example-w01.json")
        bad["engagement_prediction"] = True
        with self.assertRaises(UserError):
            validate_bundle(bad)

    def test_stdio_mcp_returns_the_same_contract(self) -> None:
        script = (
            "import json,sys; raw=sys.stdin.read(); msg=json.loads(raw);"
            "assert msg['method']=='facts/list';"
            f"bundle=json.load(open({str(ROOT / 'fixtures' / 'grok-radar' / 'example-w01.json')!r}));"
            "sys.stdout.write(json.dumps({'jsonrpc':'2.0','id':msg['id'],'result':bundle}))"
        )
        bundle = read_mcp([sys.executable, "-c", script])
        self.assertEqual(bundle["id"], "example-w01")
        self.assertFalse(bundle["engagement_prediction"])


class WebUiTests(unittest.TestCase):
    def _start(self, allow_live: bool) -> tuple[ThreadingHTTPServer, int]:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        httpd.allow_live = allow_live  # type: ignore[attr-defined]
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        return httpd, httpd.server_address[1]

    def test_page_reviews_a_draft_and_refuses_a_live_call(self) -> None:
        httpd, port = self._start(False)
        try:
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode("utf-8")
            self.assertIn("simulated review, not a traffic forecast", page)
            body = "draft=" + urllib.parse.quote("Just shipped a thing.")
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/review",
                data=body.encode("utf-8"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            reviewed = urllib.request.urlopen(request).read().decode("utf-8")
            self.assertIn("simulated review, not a traffic forecast", reviewed)
            self.assertIn("does not predict", reviewed)
            live = urllib.request.Request(
                f"http://127.0.0.1:{port}/review",
                data=b"draft=Hello&live=yes&confirm=yes",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            try:
                urllib.request.urlopen(live)
                self.fail("live call should be refused")
            except urllib.error.HTTPError as exc:
                self.assertEqual(exc.code, 403)
                self.assertIn(b"Nothing was sent", exc.read())
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
