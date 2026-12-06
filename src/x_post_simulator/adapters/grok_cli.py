"""Headless `grok -p` for one evaluation probe.

Default command, before any local extras:

    grok -p "<prompt>" --output-format json --model grok-4.7
        --disable-web-search
        --disallowed-tools search_tool,use_tool,web_search,web_fetch,x_search
        --max-turns 1 --cwd <empty dir>

`--disable-web-search` does not remove hosted X search in current grok-build,
so `x_search` stays on the denylist with `web_search` and `web_fetch`. The
floor also always includes `search_tool` and `use_tool`. A config file may
add tool names. It cannot pass `--always-approve`, `--yolo`, or `--tools`.

`GROK_HOME` is an empty directory. `--cwd` is outside any git checkout.
Auth is `XAI_API_KEY` only.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from x_post_simulator import DEFAULT_MODEL
from x_post_simulator.errors import UserError
from x_post_simulator.prompt import SYSTEM_PROMPT, user_prompt

GROK_CLI = "grok_cli"

# Never removed. x_search stays because --disable-web-search leaves it on.
SAFETY_DENY = ("search_tool", "use_tool", "web_search", "web_fetch", "x_search")
FORBIDDEN_FLAGS = {"--always-approve", "--yolo", "--tools"}
OPTIONAL_FLAGS = {"--verbatim", "--no-subagents", "--no-plan", "--no-auto-update"}

FLAG_REASONS = {
    "-p": "Headless single prompt. The draft is an argument, so it is visible in the process list and in this preview.",
    "--output-format": "One JSON object on stdout.",
    "--model": "Model id. Default grok-4.7. Configurable. Not a traffic model.",
    "--disable-web-search": "Disable web search and web fetch. This flag alone leaves X search available.",
    "--disallowed-tools": "At least search_tool, use_tool, web_search, web_fetch, and x_search.",
    "--max-turns": "One model turn, so a leftover tool cannot loop.",
    "--cwd": "Empty directory with no .git above it, so this repository is not attached.",
}


def evaluation_prompt(draft: str) -> str:
    return SYSTEM_PROMPT.strip() + "\n\n" + user_prompt(draft)


def load_grok_flags(path: Path | None = None) -> dict[str, object]:
    """Read optional `.xpost/grok.json`. Refuses approve-all and a tool allowlist."""
    if path is None:
        raw = os.environ.get("XPOST_GROK_CONFIG", "").strip()
        path = Path(raw) if raw else Path.cwd() / ".xpost" / "grok.json"
    data: dict[str, object] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise UserError(f"Grok flag config is not JSON: {path}") from exc
        if not isinstance(loaded, dict):
            raise UserError("Grok flag config must be a JSON object.")
        data = loaded
    if data.get("always_approve") or data.get("yolo"):
        raise UserError("always_approve and yolo are not configurable. This tool never passes them.")
    extra_args = data.get("extra_args") or []
    extra_tools = data.get("extra_disallowed_tools") or []
    if not isinstance(extra_args, list) or not isinstance(extra_tools, list):
        raise UserError("extra_args and extra_disallowed_tools must be arrays.")
    for flag in extra_args:
        if not isinstance(flag, str) or flag in FORBIDDEN_FLAGS:
            raise UserError(f"Refusing grok flag {flag!r}. --always-approve, --yolo, and --tools are never passed.")
        if flag not in OPTIONAL_FLAGS:
            raise UserError(f"Flag {flag!r} is not in the configurable allowlist: {', '.join(sorted(OPTIONAL_FLAGS))}.")
    for name in extra_tools:
        if not isinstance(name, str) or not name or name.startswith("-"):
            raise UserError(f"Bad extra disallowed tool {name!r}.")
    model = os.environ.get("XPOST_MODEL") or str(data.get("model") or DEFAULT_MODEL)
    binary = os.environ.get("XPOST_GROK_BIN") or str(data.get("binary") or "grok")
    return {
        "binary": binary,
        "model": model,
        "extra_disallowed_tools": [str(name) for name in extra_tools],
        "extra_args": [str(flag) for flag in extra_args],
    }


def build_command(
    binary: str,
    prompt: str,
    cwd: str,
    *,
    model: str = DEFAULT_MODEL,
    extra_disallowed: tuple[str, ...] | list[str] = (),
    extra_args: tuple[str, ...] | list[str] = (),
) -> list[str]:
    for flag in extra_args:
        if flag in FORBIDDEN_FLAGS:
            raise UserError("Refusing --always-approve, --yolo, and --tools.")
        if flag not in OPTIONAL_FLAGS:
            raise UserError(f"Flag {flag!r} is not configurable.")
    denied: list[str] = list(SAFETY_DENY)
    for name in extra_disallowed:
        if name not in denied:
            denied.append(name)
    command = [
        binary,
        "-p",
        prompt,
        "--output-format",
        "json",
        "--model",
        model,
        "--disable-web-search",
        "--max-turns",
        "1",
        "--cwd",
        cwd,
        "--disallowed-tools",
        ",".join(denied),
    ]
    command.extend(extra_args)
    if "--always-approve" in command or "--yolo" in command or "--tools" in command:
        raise UserError("Refusing --always-approve, --yolo, and --tools.")
    return command


def build_env(base: dict[str, str], grok_home: str) -> dict[str, str]:
    env = dict(base)
    env["GROK_HOME"] = grok_home
    env["GROK_MEMORY"] = "0"
    env["GROK_DISABLE_AUTOUPDATER"] = "1"
    return env


def assert_cwd_isolated(cwd: Path) -> None:
    resolved = cwd.resolve()
    for candidate in [resolved, *resolved.parents]:
        if (candidate / ".git").exists():
            raise UserError(
                f"Refusing to run grok with cwd {resolved}: a .git directory at {candidate} "
                "would let the CLI attach that project. Evaluation uses an empty directory outside any checkout."
            )


def git_root_above(cwd: Path) -> str | None:
    resolved = cwd.resolve()
    for candidate in [resolved, *resolved.parents]:
        if (candidate / ".git").exists():
            return str(candidate)
    return None


@dataclass
class GrokRun:
    returncode: int
    stdout: str
    stderr: str


def run_subprocess(command: list[str], env: dict[str, str], cwd: str, timeout: int) -> GrokRun:
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise UserError(
            f"Could not run {command[0]!r}. Install Grok Build or set XPOST_GROK_BIN. Nothing was sent."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        return GrokRun(returncode=124, stdout=stdout, stderr=stderr or "grok timed out")
    return GrokRun(returncode=completed.returncode, stdout=completed.stdout, stderr=completed.stderr)


def grok_binary() -> str:
    return os.environ.get("XPOST_GROK_BIN", "grok")
