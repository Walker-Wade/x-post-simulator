import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from x_post_simulator.adapters.grok_cli import (  # noqa: E402
    build_command,
    build_env,
    assert_cwd_isolated,
    load_grok_flags,
)
from x_post_simulator.errors import UserError  # noqa: E402


class GrokFlagTests(unittest.TestCase):
    def test_default_command_is_offline_and_never_approves(self) -> None:
        command = build_command("grok", "draft text", "/tmp/xpost-empty")
        self.assertEqual(command[:3], ["grok", "-p", "draft text"])
        self.assertEqual(command[command.index("--output-format") + 1], "json")
        self.assertEqual(command[command.index("--model") + 1], "grok-4.7")
        self.assertIn("--disable-web-search", command)
        self.assertEqual(command[command.index("--max-turns") + 1], "1")
        self.assertNotIn("--tools", command)
        self.assertNotIn("--yolo", command)
        self.assertNotIn("--always-approve", command)
        denied = command[command.index("--disallowed-tools") + 1].split(",")
        for name in ("search_tool", "use_tool", "web_search", "web_fetch", "x_search"):
            self.assertIn(name, denied)

    def test_config_can_add_a_tool_and_cannot_approve_all(self) -> None:
        command = build_command(
            "grok",
            "draft",
            "/tmp/xpost-empty",
            extra_disallowed=["run_terminal_cmd"],
            extra_args=["--no-subagents"],
        )
        denied = command[command.index("--disallowed-tools") + 1].split(",")
        self.assertIn("run_terminal_cmd", denied)
        self.assertIn("search_tool", denied)
        self.assertIn("--no-subagents", command)
        with self.assertRaises(UserError):
            build_command("grok", "draft", "/tmp/x", extra_args=["--always-approve"])
        with self.assertRaises(UserError):
            build_command("grok", "draft", "/tmp/x", extra_args=["--yolo"])
        with self.assertRaises(UserError):
            build_command("grok", "draft", "/tmp/x", extra_args=["--tools"])

    def test_flag_file_refuses_always_approve(self) -> None:
        path = ROOT / ".xpost-grok-flags.json"
        path.write_text('{"always_approve": true, "model": "grok-4.7"}\n', encoding="utf-8")
        try:
            with self.assertRaises(UserError):
                load_grok_flags(path)
        finally:
            path.unlink(missing_ok=True)

    def test_env_isolates_home_and_memory(self) -> None:
        env = build_env({"XAI_API_KEY": "secret-value", "PATH": "/usr/bin"}, "/tmp/xpost-home")
        self.assertEqual(env["GROK_HOME"], "/tmp/xpost-home")
        self.assertEqual(env["GROK_MEMORY"], "0")
        self.assertEqual(env["GROK_DISABLE_AUTOUPDATER"], "1")
        self.assertEqual(env["XAI_API_KEY"], "secret-value")

    def test_cwd_inside_a_checkout_is_refused(self) -> None:
        with self.assertRaises(UserError):
            assert_cwd_isolated(ROOT)


if __name__ == "__main__":
    unittest.main()
