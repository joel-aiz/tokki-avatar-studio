"""Train the acting model: a LoRA on Qwen3.5-2B (HF transformers + peft, on the Mac's GPU through MPS) over
build/training/train.jsonl, kept at the epoch whose loss over build/training/eval.jsonl (the held-out
conversations) is lowest. As the v1 classifier was trained (ondevice-model-test lora/scripts/train_unified_lora.py):
the loss on the answer's tokens only; both attention kinds of the hybrid model and its MLP as targets. The system
prompt must be the one the server is asked with, character for character (chat_classify.PROMPT_V2: in the data).

usage (the training environment of ondevice-model-test: torch, transformers >= 5.5, peft, datasets):
  HF_HUB_OFFLINE=1 $ONDEVICE_DIR/trainenv/bin/python -u training/train.py > build/training/train.log 2>&1
  -> build/training/adapter/
  TRAIN_EPOCHS=4 TRAIN_BASE=Qwen/Qwen3.5-2B ... (the defaults below)
"""
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("TRAIN_DATA", ROOT / "build/training"))  # (training/build_data.py --out)
OUT = Path(os.environ.get("TRAIN_OUT", DATA / "adapter"))
BASE = os.environ.get("TRAIN_BASE", "Qwen/Qwen3.5-2B")
REV = os.environ.get("TRAIN_BASE_REV", "15852e8c16360a2fea060d615a32b45270f8a8fc")  # (the v1's base, pinned)
EPOCHS = int(os.environ.get("TRAIN_EPOCHS", 4))
MAXLEN = 1024  # tokens: the context and up to 8 beats fit well under it (longer ones are left out, said so)
TARGETS = ["gate_proj", "up_proj", "down_proj", "q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "out_proj"]


def encode(tok, row):
    """input_ids, labels (the prompt's -100: the loss on the answer only), attention_mask; None if too long."""
    system, user, answer = (m["content"] for m in row["messages"])
    prompt = tok.apply_chat_template([{"role": "system", "content": system}, {"role": "user", "content": user}],
                                     add_generation_prompt=True, tokenize=False, enable_thinking=False)
    p_ids = tok(prompt, add_special_tokens=False)["input_ids"]
    t_ids = tok(answer + tok.eos_token, add_special_tokens=False)["input_ids"]
    if len(p_ids) + len(t_ids) > MAXLEN:
        return None
    return {"input_ids": p_ids + t_ids, "labels": [-100] * len(p_ids) + t_ids, "attention_mask": [1] * (len(p_ids) + len(t_ids))}


def load(tok, name):
    rows = [json.loads(line) for line in (DATA / f"{name}.jsonl").read_text().splitlines() if line.strip()]
    enc = [encode(tok, r) for r in rows]
    kept = [e for e in enc if e]
    lengths = sorted(len(e["input_ids"]) for e in kept)
    print(f"{name}: {len(kept)}/{len(rows)} examples (tokens: median {lengths[len(lengths) // 2]}, max {lengths[-1]})")
    return kept


def main():
    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, DataCollatorForSeq2Seq, Trainer, TrainingArguments

    tok = AutoTokenizer.from_pretrained(BASE, revision=REV)
    train, evals = Dataset.from_list(load(tok, "train")), Dataset.from_list(load(tok, "eval"))
    model = AutoModelForCausalLM.from_pretrained(BASE, revision=REV, dtype=torch.bfloat16)
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05, bias="none",
                                             task_type="CAUSAL_LM", target_modules=TARGETS))
    model.print_trainable_parameters()
    # 2 at a time, 8 of them a step (16, as the v1): 8 at a time took ~30 GB of the Mac's 36 (the logits of a
    # vocabulary of 248k, in float32 for the loss) and swapped, a minute a step. Activations recomputed (checkpointing)
    model.enable_input_require_grads()
    args = TrainingArguments(output_dir=str(OUT), num_train_epochs=EPOCHS, per_device_train_batch_size=2,
                             gradient_accumulation_steps=8, learning_rate=2e-4, lr_scheduler_type="cosine",
                             warmup_steps=10, logging_steps=10, eval_strategy="epoch", save_strategy="epoch",
                             save_total_limit=1, report_to=[], remove_unused_columns=False,
                             load_best_model_at_end=True, metric_for_best_model="eval_loss",
                             per_device_eval_batch_size=2, gradient_checkpointing=True,
                             gradient_checkpointing_kwargs={"use_reentrant": False})
    trainer = Trainer(model=model, args=args, train_dataset=train, eval_dataset=evals,
                      data_collator=DataCollatorForSeq2Seq(tok, padding=True, label_pad_token_id=-100))
    start = time.time()
    trainer.train()
    model.save_pretrained(str(OUT))
    tok.save_pretrained(str(OUT))
    losses = [(e["epoch"], round(e["eval_loss"], 4)) for e in trainer.state.log_history if "eval_loss" in e]
    print(f"{(time.time() - start) / 60:.1f} min; eval loss by epoch {losses}; best kept -> {OUT}")


if __name__ == "__main__":
    main()
