#!/usr/bin/env python3
"""Scan the full git history and the worktree for secrets and private dumps.

Exits 1 on a hit. The patterns look for credential material, not for the
word "secret" in a test name.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS = (
    ("private-key", re.compile(r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("xai-live-key", re.compile(r"xai-[A-Za-z0-9]{24,}")),
    ("openai-style-key", re.compile(r"sk-[A-Za-z0-9]{24,}")),
    ("slack-token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}")),
    ("bearer-token", re.compile(r"Bearer\s+[A-Za-z0-9_\-\.]{20,}")),
)


def scan(label: str, text: str) -> list[str]:
    hits = []
    for name, pattern in PATTERNS:
        if pattern.search(text):
            hits.append(f"{label}: {name}")
    return hits


def main() -> int:
    hits: list[str] = []
    history = subprocess.run(
        ["git", "log", "-p", "--all"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if history.returncode != 0:
        print(history.stderr, file=sys.stderr)
        return history.returncode
    hits.extend(scan("git-history", history.stdout))
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in {".git", "__pycache__", ".venv"} for part in path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        hits.extend(scan(str(path.relative_to(ROOT)), text))
    if hits:
        print("privacy scan failed:")
        for hit in hits:
            print(" -", hit)
        return 1
    print("privacy scan: no secrets or private-key material in history or worktree")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
