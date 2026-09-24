#!/usr/bin/env bash
# Start the Avatar Studio server (tools/studio_server.py).
#
#   ./studio.sh                 serve on http://127.0.0.1:8765/viewer.html
#   ./studio.sh --port 9000     ...on another port
#   ./studio.sh --open          ...and open the viewer in the browser
#
# Ctrl+C stops the server.
set -euo pipefail
cd "$(dirname "$0")"

PORT=8765
OPEN=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --open) OPEN=1; shift ;;
    *) echo "usage: $0 [--port N] [--open]" >&2; exit 2 ;;
  esac
done

PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then
  echo "[setup] creating .venv"
  python3 -m venv .venv
fi
if ! "$PY" -c "import numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools, pathops" 2>/dev/null; then
  echo "[setup] installing Python packages"
  .venv/bin/pip install -q -r requirements.txt
fi

URL="http://127.0.0.1:$PORT/viewer.html"
if [[ $OPEN == 1 ]]; then
  # open the browser once the server answers
  (for _ in $(seq 50); do
     curl -fs -o /dev/null "$URL" && { open "$URL"; exit; }
     sleep 0.2
   done) &
fi

exec "$PY" tools/studio_server.py --port "$PORT"
