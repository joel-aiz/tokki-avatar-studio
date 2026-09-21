#!/usr/bin/env bash
# Download the avatar catalog and bundle it for the Studio viewer.
#
#   ./fetch_catalog.sh <master-catalog.json>                  base URL from .env.local
#   ./fetch_catalog.sh <master-catalog.json> --base-url URL   ...or given here
#
# Steps
#   1. download every asset of the master catalog   -> catalog/assets/, catalog/catalog.json
#   2. bundle SVGs + Lottie for the viewer           -> catalog/viewer-data.js
# Files already downloaded are skipped, so it can be run again after a failure.
set -euo pipefail
cd "$(dirname "$0")"

usage() { echo "usage: $0 <master-catalog.json> [--base-url URL]" >&2; exit 2; }
[[ $# -ge 1 && "$1" != -* ]] || usage
MASTER="$1"; shift
BASE_ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --base-url) [[ $# -ge 2 ]] || usage; BASE_ARGS=(--base-url "$2"); shift 2 ;;
    *) usage ;;
  esac
done
[[ -f "$MASTER" ]] || { echo "not found: $MASTER" >&2; exit 1; }

if [[ ${#BASE_ARGS[@]} -eq 0 ]] && ! grep -qsE '^AVATAR_ASSET_BASE_URL=.+' .env.local; then
  echo "[warn] AVATAR_ASSET_BASE_URL not set in .env.local (template: .env.example):"
  echo "       downloading from the URLs in the catalog"
fi

PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then
  echo "[setup] creating .venv"
  python3 -m venv .venv
fi
if ! "$PY" -c "import numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools" 2>/dev/null; then
  echo "[setup] installing Python packages"
  .venv/bin/pip install -q -r requirements.txt
fi

echo "[1/2] downloading catalog assets"
"$PY" tools/fetch_catalog.py "$MASTER" "${BASE_ARGS[@]+"${BASE_ARGS[@]}"}"
echo "[2/2] bundling viewer data"
"$PY" tools/build_catalog_viewer.py

echo
echo "done. start the studio: ./studio.sh --open"
