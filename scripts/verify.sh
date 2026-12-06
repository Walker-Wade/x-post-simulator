#!/usr/bin/env bash
# Clean-checkout check: offline review, unit tests, privacy scan.
# No API key and no call to api.x.ai.
set -euo pipefail
cd "$(dirname "$0")/.."
unset XAI_API_KEY || true
unset XPOST_ADAPTER || true
unset XPOST_RADAR_MCP || true
unset XPOST_GROK_CONFIG || true
export PYTHONPATH=src
python3 -m x_post_simulator review --adapter mock examples/drafts/ship-note.txt | tee /tmp/xpost-verify-review.txt
python3 - <<'PY'
from pathlib import Path
text = Path("/tmp/xpost-verify-review.txt").read_text(encoding="utf-8")
need = (
    "simulated review, not a traffic forecast",
    "does not predict",
    "Fact checks for a human",
    "Refusing to rank a posting time",
)
missing = [line for line in need if line not in text]
if missing:
    raise SystemExit("offline review missing: " + ", ".join(missing))
PY
python3 -m unittest discover -s tests -q
python3 scripts/privacy_scan.py
echo "verify: ok"
