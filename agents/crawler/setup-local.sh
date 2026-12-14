#!/usr/bin/env bash
# First-run setup. The workflow synthesizes content deterministically (NLP
# filtering + assembly), so no model or API key is needed.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 is required." >&2
  exit 1
fi

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
fi

echo "Installing crawler dependencies..."
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/playwright install chromium

# Punkt improves sentence splitting; the pipeline works offline without it.
.venv/bin/python - <<'PY' || true
import nltk
nltk.download("punkt", quiet=True)
nltk.download("punkt_tab", quiet=True)
PY

# Keep existing user settings and secrets, but align fast crawl defaults.
# Values are written as dotenv data, never sourced as shell code.
.venv/bin/python - <<'PY'
import re
from pathlib import Path

path = Path(".env")
if not path.exists():
    path.write_text(Path(".env.example").read_text(encoding="utf-8"), encoding="utf-8")

updates = {
    "DEFAULT_MAX_DEPTH": "2",
    "DEFAULT_MAX_PAGES": "400",
    "DEFAULT_CONCURRENCY": "12",
    "DEFAULT_BATCH_SIZE": "50",
    "DISCOVER_SITEMAPS": "false",
    "DEFAULT_DYNAMIC_CONTENT": "false",
    "SCAN_FULL_PAGE": "false",
    "TEXT_MODE": "true",
    "BYPASS_CACHE": "false",
    "RENDER_SETTLE_SECONDS": "0.1",
    "CRAWL_DELAY_SECONDS": "0.1",
}
lines = path.read_text(encoding="utf-8").splitlines()
written = set()
result = []
for line in lines:
    match = re.match(r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", line)
    key = match.group(1) if match else None
    if key in updates:
        if key not in written:
            result.append(f"{key}={updates[key]}")
            written.add(key)
    else:
        result.append(line)
for key, value in updates.items():
    if key not in written:
        result.append(f"{key}={value}")
path.write_text("\n".join(result).rstrip() + "\n", encoding="utf-8")
PY

cat <<'EOF'

Setup is ready. Start Sitewright with:
  .venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000

No API key or model download is needed; content synthesis is deterministic.
EOF
