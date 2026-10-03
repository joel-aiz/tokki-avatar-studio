#!/usr/bin/env bash
# engine/scripts/fixtures.sh: the engine's bundle and references (engine/fixtures/out, not committed).
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
if [[ ! -d tools/node_modules/puppeteer-core ]]; then npm --prefix tools ci; fi
"$PY" pipeline/engine_bundle.py --out engine/fixtures/out
node engine/fixtures/render_reference.js engine/fixtures/out
echo "fixtures: $(ls engine/fixtures/out/refs/*.png | wc -l | tr -d ' ') pictures"
