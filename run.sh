#!/usr/bin/env bash
# One command: parts/ + avatar.png -> rigged animations in output/.
#
#   ./run.sh           build everything (installs dependencies on first run)
#   ./run.sh --open    ...and open the previews in the browser
#
# Steps
#   1. register parts on avatar.png (positions + layer order)   -> build/layout.json
#   2. compose part SVGs, refine sub-pixel positions             -> build/scene.json
#   3. auto-rig, export every motion to Lottie + SVG, verify     -> output/
set -euo pipefail
cd "$(dirname "$0")"

OPEN=0
[[ "${1:-}" == "--open" ]] && OPEN=1

PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then
  echo "[setup] creating .venv"
  python3 -m venv .venv
fi
if ! "$PY" -c "import numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools, pathops, anthropic" 2>/dev/null; then
  echo "[setup] installing Python packages"
  .venv/bin/pip install -q -r requirements.txt
fi

VERIFY_FLAG=""
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [[ ! -x "$CHROME" ]] || ! command -v node >/dev/null; then
  echo "[setup] Chrome or node not found: browser verification will be skipped"
  VERIFY_FLAG="--no-browser-verify"
elif [[ ! -d tools/node_modules/lottie-web || ! -d tools/node_modules/puppeteer-core ]]; then
  echo "[setup] installing node packages"
  (cd tools && npm install --silent)
fi

echo "[1/3] registering parts"
"$PY" pipeline/register.py > /dev/null
echo "[2/3] composing SVG scene"
"$PY" pipeline/compose_svg.py > /dev/null
echo "[3/3] rigging + exporting"
"$PY" pipeline/build.py $VERIFY_FLAG

echo
echo "outputs:"
ls -1 output/
if [[ $OPEN == 1 ]]; then
  open output/*_preview.html
fi
