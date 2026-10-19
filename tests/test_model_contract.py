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
VECTORS_V6 = [json.loads(line) for line in (HERE / "vectors_v6.jsonl").read_text(encoding="utf-8").splitlines()
              if line.strip()]
KINDS = {"split", "request", "grammar", "label", "answer", "parse"}
KINDS_V6 = {"prompt_v6", "label_v6", "answer_v6", "parse_v6", "grammar_v6", "probs_v6", "cue_kept_v6"}


def misses(kind, got, want, vectors=VECTORS):
    cases = [v for v in vectors if v["kind"] == kind]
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


def test_every_kind_of_case_is_checked():
    # 규약에 새 kind 가 생기면 여기서 실패한다: 아무도 확인하지 않는 사례가 조용히 지나가지 않게
    assert {v["kind"] for v in VECTORS} == KINDS and {v["kind"] for v in VECTORS_V6} == KINDS_V6


def test_the_v6_prompt_and_the_cue_gate_are_the_contracts():
    assert cc.PROMPT_V6 == SPEC["prompts"]["v6"]
    assert (cc.CUE_ALLOW, cc.CUE_SKIP_FACES, cc.CUE_MIN_P_V6) == (SPEC["cue_allow"], SPEC["cue_skip_faces"],
                                                                  SPEC["cue_min_p"])
    (p,) = [v for v in VECTORS_V6 if v["kind"] == "prompt_v6"]
    assert p["prompt"] == cc.PROMPT_V6 and p["cues"] == cc.CUES[1:]


def rounded(probs):
    return [{k: (round(x[k], 6) if isinstance(x[k], float) else x[k]) for k in x} for x in probs]


def test_v6_is_asked_written_and_read_as_the_model_was_trained():
    assert not misses("grammar_v6", lambda v: cc.v6_grammar(v["count"]), lambda v: v["grammar"], VECTORS_V6)
    assert not misses("label_v6", lambda v: cc.v6_label(*v["args"]), lambda v: v["label"], VECTORS_V6)
    assert not misses("answer_v6", lambda v: cc.v6_text(v["answer"]), lambda v: v["text"], VECTORS_V6)
    assert not misses("parse_v6", lambda v: json.loads(json.dumps(cc.v6_parse(v["text"], v["count"], v["first"]))),
                      lambda v: v["parsed"], VECTORS_V6)
    assert not misses("probs_v6", lambda v: rounded(cc.v6_probs(v["tokens"])), lambda v: v["probs"], VECTORS_V6)


def test_the_gestures_the_actor_takes_are_the_contracts():
    assert not misses("cue_kept_v6", lambda v: cc.kept_cue(v["face"], v["cue"], v["cue_p"]), lambda v: v["kept"],
                      VECTORS_V6)


def test_the_sync_brings_the_three_files(tmp_path):
    src = tmp_path / "models" / "acting" / "contract"
    src.mkdir(parents=True)
    names = ("spec.json", "vectors.jsonl", "vectors_v6.jsonl")
    for name in names:
        (src / name).write_text(f"{name}\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SYNC), "--from", str(tmp_path / "models"), "--to", str(tmp_path / "copy")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert [(tmp_path / "copy" / n).read_text(encoding="utf-8") for n in names] == [f"{n}\n" for n in names]


def test_the_sync_leaves_the_copy_alone_when_the_model_project_is_not_there(tmp_path):
    copy = tmp_path / "copy"
    copy.mkdir()
    (copy / "spec.json").write_text("kept\n", encoding="utf-8")
    r = subprocess.run([sys.executable, str(SYNC), "--from", str(tmp_path / "nowhere"), "--to", str(copy)],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "spec.json" in r.stderr
    assert (copy / "spec.json").read_text(encoding="utf-8") == "kept\n"
