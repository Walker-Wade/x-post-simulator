import json
import os
import socket
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.adapters import xai_api  # noqa: E402
from x_post_simulator.cli import main  # noqa: E402
from x_post_simulator.schema import personas_and_rewrites  # noqa: E402

SHIP = ROOT / "examples" / "drafts" / "ship-note.txt"
FIXTURE = ROOT / "fixtures" / "synthetic_circle.json"

MODEL_REVIEW = {
    "personas": [
        {"id": "skeptical_peer", "display_name": "Skeptical peer", "critique": "Name the thing.", "notes": ["vague_claim"]},
        {"id": "busy_scanner", "display_name": "Busy scanner", "critique": "The first line is vague.", "notes": ["vague_claim"]},
        {"id": "careful_editor", "display_name": "Careful editor", "critique": "Delete the reaction line.", "notes": ["engagement_promise"]},
    ],
    "rewrites": [
        {"id": "tighter", "label": "Tighter", "text": "Shipped the notes export.", "why": "Shorter."},
        {"id": "more_specific", "label": "More specific", "text": "Shipped [name].", "why": "Blank left for you."},
        {"id": "lower_claim", "label": "Lower claim", "text": "I shipped an update.", "why": "Reaction line removed."},
    ],
}


def _boom(*_args, **_kwargs):
    raise AssertionError("network was used")


def run_main(argv: list[str]) -> tuple[int, str, str]:
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class XaiBodyTests(unittest.TestCase):
    def test_body_requests_no_tools_or_search(self) -> None:
        body = xai_api.build_body("hello", "grok-4.7", 400)
        self.assertNotIn("tools", body)
        self.assertNotIn("search_parameters", body)
        self.assertNotIn("tool_choice", body)
        encoded = json.dumps(body)
        self.assertNotIn('"web_search"', encoded)
        self.assertNotIn('"x_search"', encoded)
        self.assertEqual(body["stream"], False)
        self.assertEqual(xai_api.XAI_CHAT_URL, "https://api.x.ai/v1/chat/completions")
        personas, rewrites = personas_and_rewrites(MODEL_REVIEW)
        self.assertEqual(len(personas), 3)
        self.assertEqual(len(rewrites), 3)

    def test_prediction_field_is_rejected(self) -> None:
        bad = json.loads(json.dumps(MODEL_REVIEW))
        bad["predicted_likes"] = 10
        from x_post_simulator.schema import parse_model_json
        from x_post_simulator.errors import UserError

        with self.assertRaises(UserError):
            parse_model_json(json.dumps(bad))


class CliTests(unittest.TestCase):
    def test_mock_review_makes_no_network_call(self) -> None:
        with mock.patch.object(socket.socket, "connect", _boom), mock.patch("socket.create_connection", _boom):
            code, _out, _err = run_main(["review", "--adapter", "mock", "--json", str(SHIP)])
        self.assertEqual(code, 0)

    def test_offline_example_text(self) -> None:
        code, text, _err = run_main(["review", "--adapter", "mock", str(SHIP)])
        self.assertEqual(code, 0)
        self.assertIn("does not predict", text)
        self.assertIn("Skeptical peer", text)
        self.assertIn("Tighter", text)
        self.assertIn("More specific", text)
        self.assertIn("Lower claim", text)
        self.assertIn("nothing is sent off this machine", text)

    def test_live_adapter_previews_and_does_not_send_without_yes(self) -> None:
        with mock.patch("x_post_simulator.adapters.xai_api.transport", _boom):
            code, _out, err = run_main(["review", "--adapter", "xai_api", "--text", "Hello from the draft."])
        self.assertEqual(code, 2)
        self.assertIn("Outbound preview", err)
        self.assertIn("Not sent", err)

    def test_xai_yes_sends_the_previewed_body_and_records_spend(self) -> None:
        seen = {}

        def fake_transport(url, headers, body, timeout):
            seen["url"] = url
            seen["headers"] = headers
            seen["body"] = body
            seen["timeout"] = timeout
            return {
                "choices": [{"message": {"content": json.dumps(MODEL_REVIEW)}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 50},
            }

        ledger = ROOT / ".xpost-xai-test.json"
        if ledger.exists():
            ledger.unlink()
        env = {
            "XAI_API_KEY": "xai-test-secret",
            "XPOST_SPEND_PATH": str(ledger),
            "XPOST_MODEL": "grok-4.7",
        }
        try:
            with mock.patch.dict(os.environ, env, clear=False), mock.patch(
                "x_post_simulator.adapters.xai_api.transport", fake_transport
            ):
                code, _out, err = run_main(
                    ["review", "--adapter", "xai_api", "--yes", "--json", "--text", "Hello from the draft."]
                )
            self.assertNotIn("xai-test-secret", err)
            self.assertEqual(code, 0)
            self.assertEqual(seen["url"], "https://api.x.ai/v1/chat/completions")
            self.assertNotIn("tools", seen["body"])
            self.assertEqual(seen["headers"]["Authorization"], "Bearer xai-test-secret")
            self.assertIn("Hello from the draft.", seen["body"]["messages"][1]["content"])
            saved = json.loads(ledger.read_text(encoding="utf-8"))
            self.assertEqual(saved["events"][0]["adapter"], "xai_api")
            self.assertGreater(Decimal(saved["cumulative_usd"]), Decimal("0"))
        finally:
            if ledger.exists():
                ledger.unlink()

    def test_grok_yes_uses_evaluation_flags_and_stops_at_the_cap(self) -> None:
        calls = []

        def fake_run(command, env, cwd, timeout):
            calls.append({"command": command, "env": env, "cwd": cwd})
            from x_post_simulator.adapters.grok_cli import GrokRun

            outer = {"text": json.dumps(MODEL_REVIEW), "total_cost_usd": 0.02, "stopReason": "end_turn"}
            return GrokRun(0, json.dumps(outer), "")

        ledger = ROOT / ".xpost-grok-test.json"
        if ledger.exists():
            ledger.unlink()
        env = {"XAI_API_KEY": "xai-test-secret", "XPOST_SPEND_PATH": str(ledger), "XPOST_GROK_BIN": "grok"}
        try:
            with mock.patch.dict(os.environ, env, clear=False), mock.patch(
                "x_post_simulator.adapters.grok_cli.run_subprocess", fake_run
            ):
                code, _out, err = run_main(
                    ["review", "--adapter", "grok_cli", "--yes", "--json", "--text", "Hello from the draft."]
                )
            self.assertNotIn("xai-test-secret", err)
            self.assertEqual(code, 0, "grok review failed")
            self.assertEqual(len(calls), 1)
            command = calls[0]["command"]
            self.assertEqual(command[1], "-p")
            self.assertIn("--disable-web-search", command)
            denied = command[command.index("--disallowed-tools") + 1]
            self.assertIn("x_search", denied)
            self.assertIn("web_search", denied)
            self.assertEqual(calls[0]["env"]["GROK_MEMORY"], "0")
            self.assertNotIn("xai-test-secret", json.dumps(command))
            saved = json.loads(ledger.read_text(encoding="utf-8"))
            self.assertEqual(saved["cumulative_usd"], "0.020000")

            calls.clear()
            # Fill the ledger up to the stop and prove the next call is not made.
            saved["cumulative_usd"] = "3.000000"
            ledger.write_text(json.dumps(saved), encoding="utf-8")
            with mock.patch.dict(os.environ, env, clear=False), mock.patch(
                "x_post_simulator.adapters.grok_cli.run_subprocess", fake_run
            ):
                blocked, _out, _err = run_main(
                    ["review", "--adapter", "grok_cli", "--yes", "--text", "Hello again."]
                )
            self.assertEqual(blocked, 3)
            self.assertEqual(calls, [])
        finally:
            if ledger.exists():
                ledger.unlink()

    def test_backtest_is_off_without_terms_and_labels_the_experiment(self) -> None:
        code, text, _err = run_main(["backtest", "--fixture", str(FIXTURE)])
        self.assertEqual(code, 2)
        self.assertIn("does not predict", text)
        self.assertNotIn("syn-hype", text)

        with mock.patch.object(socket.socket, "connect", _boom), mock.patch("socket.create_connection", _boom):
            code, text, _err = run_main(["backtest", "--fixture", str(FIXTURE), "--accept-data-terms"])
        self.assertEqual(code, 0)
        self.assertIn("EXPERIMENT — not an engagement prediction", text)
        self.assertIn("not fetched from X", text)
        self.assertIn("syn-hype", text)
        self.assertIn("syn-unmeasured", text)

    def test_backtest_refuses_a_live_adapter(self) -> None:
        code, _out, _err = run_main(
            ["backtest", "--adapter", "xai_api", "--accept-data-terms", "--fixture", str(FIXTURE)]
        )
        self.assertEqual(code, 4)

    def test_missing_grok_binary_does_not_charge(self) -> None:
        ledger = ROOT / ".xpost-missing-grok.json"
        if ledger.exists():
            ledger.unlink()
        env = {
            "XAI_API_KEY": "xai-test-secret",
            "XPOST_SPEND_PATH": str(ledger),
            "XPOST_GROK_BIN": "/nonexistent/grok-binary",
        }
        try:
            with mock.patch.dict(os.environ, env, clear=False):
                code, _out, err = run_main(
                    ["review", "--adapter", "grok_cli", "--yes", "--text", "Hello from the draft."]
                )
            self.assertNotIn("xai-test-secret", err)
            self.assertEqual(code, 4)
            self.assertFalse(ledger.exists())
        finally:
            if ledger.exists():
                ledger.unlink()


if __name__ == "__main__":
    unittest.main()
