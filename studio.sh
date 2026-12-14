#!/usr/bin/env bash
# Start the Avatar Studio server (tools/studio_server.py).
#
#   ./studio.sh                 serve on http://127.0.0.1:8765/viewer.html
#   ./studio.sh --port 9000     ...on another port
#   ./studio.sh --open          ...and open the viewer in the browser
#   ./studio.sh --model=NAME    ...with that acting model on 8092 (ACTING_URL), the 채팅's and the 액팅's: a file in
#                               $MODEL_PATH/output/ (tokki-models' models the app and the studio use, Git LFS there:
#                               the Gemma base gemma4-e2b-Q6_K-p4-v82k.gguf, the adapters, the old v5
#                               qwen-acting-v5-Q4_K_M.gguf), else in build/models/, else in $MODEL_PATH/base/models/
#                               (tokki-models' work, e.g. gemma4-e2b-acting-c3-Q6_K-p4-v66k.gguf, the adapter merged),
#                               or a path (a value with a "/": that file only, from this repository if relative);
#                               ".gguf" may be left out. Without --model: ACTING_MODEL, if set
#   ./studio.sh --model=NAME --adapter=NAME
#                               ...with a LoRA adapter put on it (llama-server --lora), looked for as the model is: the
#                               third acting model is gemma4-e2b-Q6_K-p4-v82k with acting-gemma-c3e2-f16, as the app
#                               runs it. Without --adapter: ACTING_ADAPTER, if set (with --model given, none)
#   ./studio.sh --no-model      ...with no acting model, whatever ACTING_MODEL or ACTING_URL say (the word rules act)
#   ./studio.sh --writer        ...with the model writing the 액팅's 새 대사 on 8091 (WRITER_URL): WRITER_MODEL (a path;
#                               without it the studio says so and runs without the writer). Started by itself when
#                               WRITER_MODEL is set
#   ./studio.sh --no-writer     ...without it, whatever WRITER_MODEL or WRITER_URL say
#   ./studio.sh --engine-build  ...with the 릴리즈 tab's 엔진 빌드 shown (AVATAR_ENGINE_BUILD=1; also from .env.local);
#                               without it the 릴리즈 tab has the motions' release only
#
# A model is a file (ACTING_MODEL, WRITER_MODEL: started here, stopped with the studio) or the address of a server
# of your own (ACTING_URL, WRITER_URL: asked, not started); one of the two, never both. The acting model's answer
# format: ACTING_FORMAT, else from the file's name (v2 for ...acting-v2..., v6 for ...acting-c<n>..., else v4).
# A server already answering on the port is used as it is, unless it says it has another model (or adapter) loaded:
# then the studio stops and says so. Their logs: build/llama-<port>.log.
#
# .env.local (not committed; template: .env.sample) sets this machine's own: ACTING_MODEL, MODEL_PATH,
# LLAMA_SERVER, ... A variable already set in the environment wins over it.
#
# llama-server: LLAMA_SERVER, else the one on the PATH, else $MODEL_PATH/llama.cpp/build/bin/llama-server.
# MODEL_PATH: the on-device model project (tokki-models, once ondevice-model-test), default ../tokki-models.
#
# Ctrl+C stops the server.
set -euo pipefail
cd "$(dirname "$0")"

PORT=8765
OPEN=0
MODEL=
MODEL_SAID=0   # (--model or --no-model given: ACTING_MODEL is not asked)
ADAPTER=
ADAPTER_SAID=0  # (--adapter given: ACTING_ADAPTER is not asked)
WRITER=0
WRITER_SAID=0  # (--writer or --no-writer given: WRITER_MODEL does not start it)
usage="usage: $0 [--port N] [--open] [--model=NAME [--adapter=NAME] | --no-model] [--writer | --no-writer] [--engine-build]"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --port) PORT="$2"; shift 2 ;;
    --open) OPEN=1; shift ;;
    --model=*) MODEL="${1#--model=}"; MODEL_SAID=1; shift ;;
    --model) MODEL="${2:-}"; MODEL_SAID=1; shift 2 ;;
    --no-model) MODEL=; MODEL_SAID=1; shift ;;
    --adapter=*) ADAPTER="${1#--adapter=}"; ADAPTER_SAID=1; shift ;;
    --adapter) ADAPTER="${2:-}"; ADAPTER_SAID=1; shift 2 ;;
    --writer) WRITER=1; WRITER_SAID=1; shift ;;
    --no-writer) WRITER=0; WRITER_SAID=1; shift ;;
    --engine-build) export AVATAR_ENGINE_BUILD=1; shift ;;
    --models) echo "--models is gone: --writer starts the writer, --model=NAME the acting model (the v1 classifier is no more)" >&2
              echo "$usage" >&2; exit 2 ;;
    *) echo "$usage" >&2; exit 2 ;;
  esac
done

if [[ -f .env.local ]]; then  # this machine's own settings (KEY=value lines): the environment's own win
  while IFS='=' read -r key value || [[ -n "$key" ]]; do
    [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || continue
    value="${value%$'\r'}"  # (spaces around it, a CR, quotes around it: not part of the value)
    value="${value#"${value%%[![:space:]]*}"}"
    value="${value%"${value##*[![:space:]]}"}"
    if [[ $value =~ ^\"(.*)\"$ || $value =~ ^\'(.*)\'$ ]]; then value="${BASH_REMATCH[1]}"; fi
    [[ -n "$value" ]] || continue
    value="${value/#\~/$HOME}"
    [[ -n "${!key:-}" ]] || export "$key=$value"
  done < .env.local
fi
if [[ $MODEL_SAID == 0 ]]; then MODEL="${ACTING_MODEL:-}"; elif [[ -z "$MODEL" ]]; then unset ACTING_URL; fi
# (an adapter goes with its model: --model without --adapter puts none on, ACTING_ADAPTER goes with ACTING_MODEL)
if [[ $ADAPTER_SAID == 0 && $MODEL_SAID == 0 ]]; then ADAPTER="${ACTING_ADAPTER:-}"; fi
if [[ -z "$MODEL" ]]; then ADAPTER=; fi
if [[ $WRITER_SAID == 0 ]]; then [[ -z "${WRITER_MODEL:-}" ]] || WRITER=1; elif [[ $WRITER == 0 ]]; then unset WRITER_URL; fi
MODEL_PATH="${MODEL_PATH:-$(cd .. && pwd)/tokki-models}"
if [[ -n "$MODEL" && -n "${ACTING_URL:-}" ]]; then
  echo "[models] an acting model to start ($MODEL) and one to ask (ACTING_URL=$ACTING_URL): set one of the two" >&2
  exit 1
fi
if [[ $WRITER == 1 && -n "${WRITER_URL:-}" ]]; then
  echo "[models] a writer to start (--writer / WRITER_MODEL) and one to ask (WRITER_URL=$WRITER_URL): set one of the two" >&2
  exit 1
fi

PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then
  echo "[setup] creating .venv"
  python3 -m venv .venv
fi
if ! "$PY" -c "import numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools, pathops, anthropic" 2>/dev/null; then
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

other_model() {  # port, GGUF[, adapter GGUF]: what the llama-server there has loaded, if not these (else nothing)
  "$PY" - "$@" <<'EOF' 2>/dev/null || true
import json, os, sys, urllib.request
port, gguf, lora = sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else ""
get = lambda path: json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=2))
same = lambda a, b: os.path.realpath(a) == os.path.realpath(b)
try:
    model = get("/props").get("model_path") or ""
except Exception:
    sys.exit()  # (not saying: taken as it is)
try:
    loras = [a.get("path", "") for a in get("/lora-adapters") if a.get("scale", 1)]
except Exception:
    loras = []
if (model and not same(model, gguf)) or sorted(map(os.path.realpath, loras)) != sorted(map(os.path.realpath, [lora] if lora else [])):
    print(model + "".join(f" + {a}" for a in loras))
EOF
}

start_model() {  # port, GGUF, env var for its URL, name[, adapter GGUF]: started (or already there) and loaded
  local port=$1 gguf=$2 var=$3 name=$4 lora=${5:-} other
  if answers "$port"; then
    other=$(other_model "$port" "$gguf" "$lora")
    if [[ -n "$other" ]]; then  # (another model left there: not used in place of the one asked for)
      echo "[models] port $port already serves another model: $other" >&2
      echo "[models] asked for: $gguf${lora:+ + $lora}. Stop that server (lsof -ti :$port | xargs kill) and run again" >&2
      exit 1
    fi
    echo "[models] $name: already on $port"
  else
    mkdir -p build
    # -c 4096: without it a server takes its model's whole context in GPU memory, and two run out ("Compute error")
    "$LLAMA" -m "$gguf" ${lora:+--lora "$lora"} --reasoning off -c 4096 -np 1 -ngl 99 --host 127.0.0.1 --port "$port" \
      > "build/llama-$port.log" 2>&1 &
    STARTED+=($!)
    echo "[models] $name: starting on $port (build/llama-$port.log)"
    for _ in $(seq 120); do answers "$port" && break; sleep 0.5; done  # (loaded before the studio asks it)
    answers "$port" || echo "[models] port $port is not answering yet: see build/llama-$port.log" >&2
  fi
  export "$var=http://127.0.0.1:$port"
}

find_gguf() {  # a model or adapter by its name or path -> its file ($MODEL_PATH/output/ and output/lora/, build/models/, $MODEL_PATH/base/models/)
  local name=$1 at places
  if [[ "$name" == */* ]]; then  # a path (absolute, or from this repository): that file only, not looked for elsewhere
    places=("$name" "$name.gguf")
  else
    places=("$name" "$name.gguf" "$MODEL_PATH/output/$name" "$MODEL_PATH/output/$name.gguf" "$MODEL_PATH/output/lora/$name" "$MODEL_PATH/output/lora/$name.gguf"
            "build/models/$name" "build/models/$name.gguf"
            "$MODEL_PATH/base/models/$name" "$MODEL_PATH/base/models/$name.gguf")
  fi
  for at in "${places[@]}"; do
    if [[ -f "$at" ]]; then
      if [[ $(wc -c < "$at") -lt 1000000 ]]; then  # (an LFS pointer, not the model)
        echo "[models] $at is a Git LFS pointer: run 'git lfs pull' in $MODEL_PATH" >&2
        exit 1
      fi
      echo "$at"
      return
    fi
  done
  if [[ "$name" == */* ]]; then
    echo "[models] no file at $name (ACTING_MODEL / ACTING_ADAPTER in .env.local, or --model / --adapter)" >&2
    exit 1
  fi
  echo "[models] no model $name in $MODEL_PATH/output/, output/lora/, build/models/ or $MODEL_PATH/base/models/; there:" >&2
  ls "$MODEL_PATH/output" "$MODEL_PATH/output/lora" build/models "$MODEL_PATH/base/models" 2>/dev/null | grep '\.gguf$' >&2 || true
  exit 1
}

ACTING_GGUF=
ADAPTER_GGUF=
if [[ -n "$MODEL" ]]; then
  ACTING_GGUF=$(find_gguf "$MODEL")
  if [[ -n "$ADAPTER" ]]; then ADAPTER_GGUF=$(find_gguf "$ADAPTER"); fi
fi
WRITER_GGUF=
if [[ $WRITER == 1 && -z "${WRITER_MODEL:-}" ]]; then
  echo "[models] --writer needs WRITER_MODEL=<a GGUF path> (.env.local); the studio runs without the writer" >&2
elif [[ $WRITER == 1 ]]; then
  WRITER_GGUF="$WRITER_MODEL"
  if [[ ! -f "$WRITER_GGUF" ]]; then
    echo "[models] no writer model at $WRITER_GGUF (set WRITER_MODEL; --no-writer: without it)" >&2
    exit 1
  fi
fi

if [[ -n "$ACTING_GGUF$WRITER_GGUF" ]]; then
  LLAMA="${LLAMA_SERVER:-$(command -v llama-server || echo "$MODEL_PATH/llama.cpp/build/bin/llama-server")}"
  if [[ ! -x "$LLAMA" ]]; then
    echo "[models] no llama-server at $LLAMA (set LLAMA_SERVER or MODEL_PATH in .env.local, or put it on the PATH; --no-model: without the acting model)" >&2
    exit 1
  fi
  trap stop_models EXIT
fi
if [[ -n "$ACTING_GGUF" ]]; then
  # its answer format: v6 v4 lines with the model's gestures, v4 face and act lines, v3 lines or v2 JSON
  # (tokki-models docs/acting-model.md)
  case "$ACTING_GGUF $ADAPTER_GGUF" in
    *acting-v2*) export ACTING_FORMAT="${ACTING_FORMAT:-v2}" ;;
    # (tokki-models gemma-c*: gemma4-e2b-acting-c3-..., the adapter acting-gemma-c3e2-...)
    *acting-c[0-9]*|*acting-gemma-c[0-9]*) export ACTING_FORMAT="${ACTING_FORMAT:-v6}" ;;
    *) export ACTING_FORMAT="${ACTING_FORMAT:-v4}" ;;
  esac
  start_model 8092 "$ACTING_GGUF" ACTING_URL "acting model ($ACTING_GGUF${ADAPTER_GGUF:+ + $ADAPTER_GGUF}, format $ACTING_FORMAT)" "$ADAPTER_GGUF"
fi
if [[ -n "$WRITER_GGUF" ]]; then
  start_model 8091 "$WRITER_GGUF" WRITER_URL "writer ($WRITER_GGUF)"
fi

URL="http://127.0.0.1:$PORT/viewer.html"
if [[ $OPEN == 1 ]]; then
  # open the browser once the server answers
  (for _ in $(seq 50); do
     curl -fs -o /dev/null "$URL" && { open "$URL"; exit; }
     sleep 0.2
   done) &
fi

if [[ -n "$ACTING_GGUF$WRITER_GGUF" ]]; then  # (not exec: the models started here stop when the studio does)
  "$PY" tools/studio_server.py --port "$PORT"
else
  exec "$PY" tools/studio_server.py --port "$PORT"
fi
