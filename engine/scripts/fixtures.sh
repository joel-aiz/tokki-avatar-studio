#!/usr/bin/env bash
# engine/scripts/fixtures.sh: the engine's bundle and references (engine/fixtures/out, not committed).
set -euo pipefail
cd "$(dirname "$0")/../.."
# the catalog the references are made from: the tests' (0.52.5), whichever one this Mac has loaded
export AVATAR_CATALOG_DIR="${AVATAR_CATALOG_DIR:-$PWD/tests/fixtures/catalog}"
PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
if [[ ! -d tools/node_modules/puppeteer-core ]]; then npm --prefix tools ci; fi
"$PY" pipeline/engine_bundle.py --out engine/fixtures/out
node engine/fixtures/render_reference.js engine/fixtures/out
"$PY" engine/fixtures/worn_reference.py engine/fixtures/out  # (an outfit of parts v2 worn)
echo "fixtures: $(ls engine/fixtures/out/refs/*.png | wc -l | tr -d ' ') pictures"
