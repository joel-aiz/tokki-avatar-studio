#!/usr/bin/env bash
# Start the Avatar Studio server (tools/studio_server.py).
#
#   ./studio.sh                 serve on http://127.0.0.1:8765/viewer.html
#   ./studio.sh --port 9000     ...on another port
#   ./studio.sh --open          ...and open the viewer in the browser
#   ./studio.sh --models        ...with the on-device models (llama-server) for the 채팅 and 액팅 새 대사:
#                               the classifier on 8090 (CHAT_LLM_URL), the writer on 8091 (CHAT_GEN_URL);
#                               a model already answering on its port is used as it is, the ones started here
#                               stop with the studio
#   ./studio.sh --v2            ...--models, and the acting classifier's format (chat_classify v2) on 8092: the model
#                               trained here (training/, docs/acting-model-training.md: CHAT_ACTING_GGUF, default
#                               models/qwen-acting-v5-Q4_K_M.gguf (in the repository, Git LFS) answering in format v4, else
#                               build/models/qwen-acting-v2-2b-Q4_K_M.gguf in v2), or without it its stand-in
#                               (tools/acting_model_standin.py: asks the classifier on 8090 sentence by sentence)
#
# The models come from the ondevice-model-test project (ONDEVICE_DIR, default ~/Worksapce/Python/ondevice-model-test):
#   LLAMA_SERVER          $ONDEVICE_DIR/llama.cpp/build/bin/llama-server
#   CHAT_CLASSIFIER_GGUF  $ONDEVICE_DIR/lora/models/qwen-unified-motion-2b-Q4_K_M.gguf
#   CHAT_WRITER_GGUF      $ONDEVICE_DIR/lora/models/qwen35-2b-base-Q4_K_M.gguf
# Their logs: build/llama-<port>.log.
#
# Ctrl+C stops the server.
set -euo pipefail
cd "$(dirname "$0")"

PORT=8765
OPEN=0
MODELS=0
V2=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --open) OPEN=1; shift ;;
    --models) MODELS=1; shift ;;
    --v2) MODELS=1; V2=1; shift ;;
    *) echo "usage: $0 [--port N] [--open] [--models] [--v2]" >&2; exit 2 ;;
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

answers() {  # whether a llama-server on port $1 is up and loaded
  "$PY" -c "import sys, urllib.request; urllib.request.urlopen('http://127.0.0.1:$1/health', timeout=1)" 2>/dev/null
}

STARTED=()
stop_models() {
  for pid in "${STARTED[@]+"${STARTED[@]}"}"; do kill "$pid" 2>/dev/null || true; done
}

start_model() {  # port, GGUF, env var for its URL, name
  local port=$1 gguf=$2 var=$3 name=$4
  export "$var=${!var:-http://127.0.0.1:$port}"
  if answers "$port"; then
    echo "[models] $name: already on $port"
    return
  fi
  if [[ ! -f "$gguf" ]]; then
    echo "[models] $name: no model at $gguf (set CHAT_CLASSIFIER_GGUF / CHAT_WRITER_GGUF or ONDEVICE_DIR); left out" >&2
    return
  fi
  mkdir -p build
  # -c 4096: without it a server takes its model's whole context in GPU memory, and two run out ("Compute error")
  "$LLAMA" -m "$gguf" --reasoning off -c 4096 -np 1 -ngl 99 --host 127.0.0.1 --port "$port" \
    > "build/llama-$port.log" 2>&1 &
  STARTED+=($!)
  echo "[models] $name: starting on $port (build/llama-$port.log)"
}

if [[ $MODELS == 1 ]]; then
  ONDEVICE_DIR="${ONDEVICE_DIR:-$HOME/Worksapce/Python/ondevice-model-test}"
  LLAMA="${LLAMA_SERVER:-$ONDEVICE_DIR/llama.cpp/build/bin/llama-server}"
  if [[ ! -x "$LLAMA" ]]; then
    echo "[models] no llama-server at $LLAMA (set LLAMA_SERVER or ONDEVICE_DIR)" >&2
    exit 1
  fi
  trap stop_models EXIT
  start_model 8090 "${CHAT_CLASSIFIER_GGUF:-$ONDEVICE_DIR/lora/models/qwen-unified-motion-2b-Q4_K_M.gguf}" \
    CHAT_LLM_URL "classifier"
  start_model 8091 "${CHAT_WRITER_GGUF:-$ONDEVICE_DIR/lora/models/qwen35-2b-base-Q4_K_M.gguf}" \
    CHAT_GEN_URL "writer"
  for port in 8090 8091; do  # loaded before the studio asks them (a model loads in a few seconds)
    for _ in $(seq 120); do answers "$port" && break; sleep 0.5; done
    answers "$port" || echo "[models] port $port is not answering yet: see build/llama-$port.log" >&2
  done
  ACTING_GGUF="${CHAT_ACTING_GGUF:-models/qwen-acting-v5-Q4_K_M.gguf}"  # (v5: the face, the act, hold; Git LFS)
  if [[ -f "$ACTING_GGUF" && $(wc -c < "$ACTING_GGUF") -lt 1000000 ]]; then  # (an LFS pointer, not the model)
    echo "[models] $ACTING_GGUF is a Git LFS pointer: run 'git lfs pull'" >&2
    ACTING_GGUF=build/models/none
  fi
  ACTING_FORMAT="${CHAT_ACTING_FORMAT:-v4}"
  if [[ -z "${CHAT_ACTING_GGUF:-}" && ! -f "$ACTING_GGUF" ]]; then  # (the v5 model not built here: the v2 one)
    ACTING_GGUF=build/models/qwen-acting-v2-2b-Q4_K_M.gguf
    ACTING_FORMAT="${CHAT_ACTING_FORMAT:-v2}"
  fi
  if [[ $V2 == 1 && -f "$ACTING_GGUF" ]]; then  # the acting model trained here (training/build_gguf.sh)
    CHAT_LLM_URL=  # (start_model sets its URL: 8092's)
    start_model 8092 "$ACTING_GGUF" CHAT_LLM_URL "acting classifier"
    for _ in $(seq 120); do answers 8092 && break; sleep 0.5; done
    # its answer format: v4 face and act lines, v3 lines or v2 JSON (CHAT_ACTING_FORMAT; docs/acting-model-training.md)
    export CHAT_LLM_URL=http://127.0.0.1:8092 CHAT_LLM_FORMAT="$ACTING_FORMAT"
  elif [[ $V2 == 1 ]]; then  # the acting classifier's format, from its stand-in in front of the classifier
    if answers 8092; then
      echo "[models] acting classifier stand-in: already on 8092"
    else
      "$PY" tools/acting_model_standin.py --port 8092 --upstream "$CHAT_LLM_URL" > build/standin-8092.log 2>&1 &
      STARTED+=($!)
      echo "[models] acting classifier stand-in: starting on 8092 (build/standin-8092.log)"
      for _ in $(seq 40); do answers 8092 && break; sleep 0.25; done
    fi
    export CHAT_LLM_URL=http://127.0.0.1:8092 CHAT_LLM_FORMAT=v2
  fi
fi

URL="http://127.0.0.1:$PORT/viewer.html"
if [[ $OPEN == 1 ]]; then
  # open the browser once the server answers
  (for _ in $(seq 50); do
     curl -fs -o /dev/null "$URL" && { open "$URL"; exit; }
     sleep 0.2
   done) &
fi

if [[ $MODELS == 1 ]]; then  # (not exec: the models started here stop when the studio does)
  "$PY" tools/studio_server.py --port "$PORT"
else
  exec "$PY" tools/studio_server.py --port "$PORT"
fi
