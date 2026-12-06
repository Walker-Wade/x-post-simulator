#!/usr/bin/env bash
# Offline example. Same checks as scripts/verify.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
exec ./scripts/verify.sh
