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
#   ./studio.sh --model=NAME    ...with that acting classifier (sentence by sentence) on 8092, the 채팅's and the
#                               액팅's: a file in models/ (in the repository, Git LFS: qwen-acting-v5-Q4_K_M.gguf),
#                               else in build/models/ (made here: training/, docs/acting-model-training.md), or a
#                               path; ".gguf" may be left out. Its answer format: CHAT_ACTING_FORMAT, default v4
#                               (the face and the act), v2 for a file named ...acting-v2...
#                               Without --model: the one .env.local names (ACTING_MODEL), if it names one
#   ./studio.sh --no-model      ...with no acting classifier, whatever .env.local names (the word rules act)
#
# .env.local (not committed; template: .env.example) sets this machine's own: ACTING_MODEL, ONDEVICE_DIR,
# LLAMA_SERVER, ... A variable already set in the environment wins over it.
#
# llama-server: LLAMA_SERVER, else the one on the PATH, else $ONDEVICE_DIR/llama.cpp/build/bin/llama-server.
# The --models models come from the ondevice-model-test project (ONDEVICE_DIR, default
# ~/Worksapce/Python/ondevice-model-test):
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
MODEL=
MODEL_SAID=0  # (--model or --no-model given: .env.local's ACTING_MODEL is not asked)
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --open) OPEN=1; shift ;;
    --models) MODELS=1; shift ;;
    --model=*) MODEL="${1#--model=}"; MODEL_SAID=1; shift ;;
    --model) MODEL="${2:-}"; MODEL_SAID=1; shift 2 ;;
    --no-model) MODEL=; MODEL_SAID=1; shift ;;
    *) echo "usage: $0 [--port N] [--open] [--models] [--model=NAME | --no-model]" >&2; exit 2 ;;
  esac
done

if [[ -f .env.local ]]; then  # this machine's own settings (KEY=value lines): the environment's own win
  while IFS='=' read -r key value || [[ -n "$key" ]]; do
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ && -n "$value" ]] || continue
    value="${value/#\~/$HOME}"
    [[ -n "${!key:-}" ]] || export "$key=$value"
  done < .env.local
fi
if [[ $MODEL_SAID == 0 ]]; then MODEL="${ACTING_MODEL:-}"; fi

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

if [[ $MODELS == 1 || -n "$MODEL" ]]; then
  ONDEVICE_DIR="${ONDEVICE_DIR:-$HOME/Worksapce/Python/ondevice-model-test}"
  LLAMA="${LLAMA_SERVER:-$(command -v llama-server || echo "$ONDEVICE_DIR/llama.cpp/build/bin/llama-server")}"
  if [[ ! -x "$LLAMA" ]]; then
    echo "[models] no llama-server at $LLAMA (set LLAMA_SERVER or ONDEVICE_DIR in .env.local, or put it on the PATH; --no-model: without the acting model)" >&2
    exit 1
  fi
  trap stop_models EXIT
fi

if [[ $MODELS == 1 ]]; then
  # the v1 classifier on 8090: not with an acting model (it reads the lines in the classifier's place; the classifier
  # was loaded all the same, 1.5 GB of memory nothing asked)
  PORTS=(8091)
  if [[ -z "$MODEL" ]]; then
    start_model 8090 "${CHAT_CLASSIFIER_GGUF:-$ONDEVICE_DIR/lora/models/qwen-unified-motion-2b-Q4_K_M.gguf}" \
      CHAT_LLM_URL "classifier"
    PORTS=(8090 8091)
  fi
  start_model 8091 "${CHAT_WRITER_GGUF:-$ONDEVICE_DIR/lora/models/qwen35-2b-base-Q4_K_M.gguf}" \
    CHAT_GEN_URL "writer"
  for port in "${PORTS[@]}"; do  # loaded before the studio asks them (a model loads in a few seconds)
    for _ in $(seq 120); do answers "$port" && break; sleep 0.5; done
    answers "$port" || echo "[models] port $port is not answering yet: see build/llama-$port.log" >&2
  done
fi

if [[ -n "$MODEL" ]]; then  # the acting model named (--model): the 채팅 and the 액팅 ask it, not the classifier on 8090
  ACTING_GGUF=
  for at in "$MODEL" "$MODEL.gguf" "models/$MODEL" "models/$MODEL.gguf" "build/models/$MODEL" "build/models/$MODEL.gguf"; do
    if [[ -f "$at" ]]; then ACTING_GGUF="$at"; break; fi
  done
  if [[ -z "$ACTING_GGUF" ]]; then
    echo "[models] no model $MODEL in models/ or build/models/; there:" >&2
    ls models build/models 2>/dev/null | grep '\.gguf$' >&2 || true
    exit 1
  fi
  if [[ $(wc -c < "$ACTING_GGUF") -lt 1000000 ]]; then  # (an LFS pointer, not the model)
    echo "[models] $ACTING_GGUF is a Git LFS pointer: run 'git lfs pull'" >&2
    exit 1
  fi
  # its answer format: v4 face and act lines, v3 lines or v2 JSON (docs/acting-model-training.md)
  case "$ACTING_GGUF" in
    *acting-v2*) ACTING_FORMAT="${CHAT_ACTING_FORMAT:-v2}" ;;
    *) ACTING_FORMAT="${CHAT_ACTING_FORMAT:-v4}" ;;
  esac
  CHAT_LLM_URL=  # (start_model sets its URL: 8092's)
  start_model 8092 "$ACTING_GGUF" CHAT_LLM_URL "acting classifier ($ACTING_GGUF, format $ACTING_FORMAT)"
  for _ in $(seq 120); do answers 8092 && break; sleep 0.5; done
  answers 8092 || echo "[models] port 8092 is not answering yet: see build/llama-8092.log" >&2
  export CHAT_LLM_URL=http://127.0.0.1:8092 CHAT_LLM_FORMAT="$ACTING_FORMAT"
fi

URL="http://127.0.0.1:$PORT/viewer.html"
if [[ $OPEN == 1 ]]; then
  # open the browser once the server answers
  (for _ in $(seq 50); do
     curl -fs -o /dev/null "$URL" && { open "$URL"; exit; }
     sleep 0.2
   done) &
fi

if [[ $MODELS == 1 || -n "$MODEL" ]]; then  # (not exec: the models started here stop when the studio does)
  "$PY" tools/studio_server.py --port "$PORT"
else
  exec "$PY" tools/studio_server.py --port "$PORT"
fi
