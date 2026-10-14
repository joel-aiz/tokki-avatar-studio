#!/usr/bin/env bash
# The trained acting model as the llama-server runs it: the LoRA merged into the base, converted to GGUF (f16) and
# quantized (Q4_K_M), with the tools of ondevice-model-test (its trainenv, its llama.cpp at the pinned commit).
#
#   training/build_gguf.sh      build/training/adapter -> build/models/qwen-acting-v2-2b-Q4_K_M.gguf
#
#   ONDEVICE_DIR   where the on-device model project is (tokki_models, once ondevice-model-test; default ../tokki_models)
#   ADAPTER        the LoRA (default build/training/adapter)
#   OUT_GGUF       the result (default build/models/qwen-acting-v2-2b-Q4_K_M.gguf)
#
# --no-mtp is needed: Qwen3.5's config counts a multi-token-prediction block the merged model does not have
# (blk.24.attn_norm.weight not found as it loads).
set -euo pipefail
cd "$(dirname "$0")/.."

ONDEVICE_DIR="${ONDEVICE_DIR:-$(cd .. && pwd)/tokki_models}"
PYTHON="$ONDEVICE_DIR/trainenv/bin/python"
LLAMA="$ONDEVICE_DIR/llama.cpp"
ADAPTER="${ADAPTER:-build/training/adapter}"
OUT_GGUF="${OUT_GGUF:-build/models/qwen-acting-v2-2b-Q4_K_M.gguf}"
MERGED=build/training/merged
F16=build/training/merged-f16.gguf

[[ -x "$PYTHON" ]] || { echo "no training environment: $PYTHON" >&2; exit 1; }
[[ -d "$ADAPTER" ]] || { echo "no adapter: $ADAPTER (training/train.py)" >&2; exit 1; }
mkdir -p "$(dirname "$OUT_GGUF")"

echo "==> merge $ADAPTER"
HF_HUB_OFFLINE=1 "$PYTHON" - "$ADAPTER" "$MERGED" <<'PY'
import sys
import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer
BASE, REV = "Qwen/Qwen3.5-2B", "15852e8c16360a2fea060d615a32b45270f8a8fc"
adapter, out = sys.argv[1:3]
model = AutoModelForCausalLM.from_pretrained(BASE, revision=REV, dtype=torch.bfloat16)
PeftModel.from_pretrained(model, adapter).merge_and_unload().save_pretrained(out)
AutoTokenizer.from_pretrained(BASE, revision=REV).save_pretrained(out)
PY

echo "==> GGUF f16"
"$PYTHON" "$LLAMA/convert_hf_to_gguf.py" "$MERGED" --outfile "$F16" --outtype f16 --no-mtp

echo "==> Q4_K_M"
"$LLAMA/build/bin/llama-quantize" "$F16" "$OUT_GGUF" Q4_K_M
rm -f "$F16"
echo "done: $OUT_GGUF"
