"""The acting model's contract (catalog/model_contract: a copy of tokki-models' acting/contract, where the model is
trained and the contract is made): the studio splits a message, asks the model and reads its answer as the model was
trained to. tools/sync_model_contract.py brings a new copy; a case that fails then says what the actor (acting.py) or
the model's client (chat_classify.py), and the engine after them, are to change."""
import json
import subprocess
import sys
from pathlib import Path

import acting
import chat_classify as cc

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "catalog" / "model_contract"
SYNC = ROOT / "tools" / "sync_model_contract.py"
SPEC = json.loads((HERE / "spec.json").read_text(encoding="utf-8"))
VECTORS = [json.loads(line) for line in (HERE / "vectors.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]


def misses(kind, got, want):
    cases = [v for v in VECTORS if v["kind"] == kind]
    assert cases, kind
    return [(v, got(v)) for v in cases if got(v) != want(v)][:5]


def test_the_prompt_and_the_words_are_the_contracts():
    assert cc.PROMPT_V4 == SPEC["prompts"]["v4"] and cc.PROMPT_V2 == SPEC["prompts"]["v2"]
    assert (cc.FEELS, cc.CUES, cc.EMOTIONS, cc.CATEGORIES, cc.FACES, cc.ACTS) == (
        SPEC["feels"], SPEC["cues"], SPEC["emotions"], SPEC["categories"], SPEC["faces"], SPEC["acts"])
    assert list(cc.SPLIT) == list(SPEC["split"]) and {f: list(p) for f, p in cc.SPLIT.items()} == SPEC["split"]
    assert (cc.MAX_BEATS, cc.CONTEXT_MAX, cc.ME, cc.OTHER, cc.HOLD, sorted(cc.V2_LEVELS)) == (
        SPEC["max_beats"], SPEC["context_max"], SPEC["me"], SPEC["other"], SPEC["hold"], SPEC["levels"])
    assert acting.LADDER == SPEC["ladder"] and sorted(sorted(p) for p in acting.CLOSE) == SPEC["close"]


def test_a_message_is_split_as_the_model_was_trained():
    assert not misses("split", lambda v: acting.sentences_of(v["text"]), lambda v: v["sentences"])


def test_the_model_is_asked_as_it_was_trained():
    assert not misses("request", lambda v: cc.v2_content(v["sentences"], v["context"]), lambda v: v["content"])
    assert not misses("grammar", lambda v: cc.v4_grammar(v["count"]), lambda v: v["grammar"])


def test_the_answers_are_written_and_read_as_the_model_writes_them():
    assert not misses("label", lambda v: cc.v4_label(*v["args"]), lambda v: v["label"])
    assert not misses("answer", lambda v: cc.v4_text(v["answer"]), lambda v: v["text"])
    assert not misses("parse", lambda v: json.loads(json.dumps(cc.v4_parse(v["text"], v["count"], v["first"]))),
                      lambda v: v["parsed"])


def test_the_sync_brings_both_files(tmp_path):
    src = tmp_path / "models" / "acting" / "contract"
    src.mkdir(parents=True)
    for name in ("spec.json", "vectors.jsonl"):
        (src / name).write_text(f"{name}\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SYNC), "--from", str(tmp_path / "models"), "--to", str(tmp_path / "copy")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert [(tmp_path / "copy" / n).read_text(encoding="utf-8") for n in ("spec.json", "vectors.jsonl")] == \
        ["spec.json\n", "vectors.jsonl\n"]


def test_the_sync_leaves_the_copy_alone_when_the_model_project_is_not_there(tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "spec.json").write_text("kept\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SYNC), "--from", str(tmp_path / "nowhere"), "--to", str(copy)],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "spec.json" in r.stderr
    assert (copy / "spec.json").read_text(encoding="utf-8") == "kept\n"
