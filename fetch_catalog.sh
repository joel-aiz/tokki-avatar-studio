#!/usr/bin/env bash
# Load an avatar master catalog into a folder of its own and make it the one in use.
#
#   ./fetch_catalog.sh <master-catalog.json>                  base URL from .env.local
#   ./fetch_catalog.sh <master-catalog.json> --base-url URL   ...or given here
#
# One step (pipeline/catalog_store.py load --use)
#   download every asset of the master catalog, bundle SVGs + Lottie for the viewer, copy the item motion settings
#   of the version in use (else the ones in git)    -> catalogs/<version>/
#   then catalogs/current names it, so the studio starts on it. The folder is made aside and put in when whole: a
#   download that fails leaves nothing, and the other versions are not touched. The same master is not loaded twice.
# The studio's catalog menu loads, switches and deletes versions as well (./studio.sh --open).
set -euo pipefail
cd "$(dirname "$0")"

usage() { echo "usage: $0 <master-catalog.json> [--base-url URL]" >&2; exit 2; }
[[ $# -ge 1 && "$1" != -* ]] || usage
MASTER="$1"; shift
BASE_URL=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --base-url) [[ $# -ge 2 ]] || usage; BASE_URL="$2"; shift 2 ;;
    *) usage ;;
  esac
done
[[ -f "$MASTER" ]] || { echo "not found: $MASTER" >&2; exit 1; }

if [[ -z "$BASE_URL" ]] && ! grep -qsE '^AVATAR_ASSET_BASE_URL=.+' .env.local; then
  echo "[warn] AVATAR_ASSET_BASE_URL not set in .env.local (template: .env.sample):"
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

# a variable already set wins over .env.local (fetch_catalog.load_env), so --base-url is passed as one
if [[ -n "$BASE_URL" ]]; then export AVATAR_ASSET_BASE_URL="$BASE_URL"; fi
echo "loading the catalog"
"$PY" pipeline/catalog_store.py load "$MASTER" --use

echo
echo "done. start the studio: ./studio.sh --open"
