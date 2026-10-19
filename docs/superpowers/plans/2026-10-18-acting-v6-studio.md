# 연기 모델 v6(몸짓) — 스튜디오 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 스튜디오가 tokki-models 의 v6 연기 모델(`gemma4-e2b-acting-c2-Q6_K-p4.gguf`, 문장마다 몸짓도 낸다)에 v6 로 묻고, 사람 평가로 정한 거르기(`kept_cue`)를 거친 몸짓을 연기에 넣고, 채팅·액팅 라벨에 보인다.

**Architecture:** 파이썬 클라이언트(`pipeline/chat_classify.py`)에 tokki-models 규약(`acting/contract/contract.py`)의 v6 함수를 옮긴다: 줄 쓰기·읽기(`parse_lines(cues=)`), 문법(`answer_grammar(cues=)`), 확률(`v6_probs`), 요청(`ask_v6`), 거르기(`kept_cue`). 규약 사본(`catalog/model_contract/`)에 `vectors_v6.jsonl` 을 받아 `tests/test_model_contract.py` 가 모든 사례를 확인한다. v6 줄의 몸짓은 v2 의 cue 처럼 문장의 태그로 들어간다(연기자는 고치지 않는다). 스튜디오는 Gemma 파일을 `$MODEL_PATH/shared/models/` 에서 찾고 이름(`acting-c<숫자>`)으로 v6 를 고른다.

**Tech Stack:** Python 3.12(pytest), bash(`studio.sh`), 스튜디오 화면은 `catalog/viewer.html` 의 바닐라 JS(화면 시험은 puppeteer), llama-server(Homebrew, `5266f24`).

**Spec:** `../tokki-models/docs/superpowers/specs/2026-10-17-acting-cue-design.md` 의 5절(avatar-studio 연결). 결과와 거르기 규칙의 근거는 `../tokki-models/docs/acting-model.md` 의 "v6 몸짓".

이 계획은 셋 중 첫째다. 둘째(엔진 v6: Rust 해석기, 비인간 아바타에서 모델 몸짓 빼기, 실제 Gemma 답 기록)와 셋째(아이폰 Gemma 실행기, 패키지)는 이 계획이 끝난 뒤 따로 쓴다.

## Global Constraints

- 브랜치는 `feature/acting-v6`, `main` 에서 만든다. 저장소 작업 트리에서 바로 만든다(새 작업 트리는 `.venv`·LFS 모델·`build/` 캐시를 다시 만들어야 해서 쓰지 않는다).
- 커밋 제목은 바뀐 동작을 영어 문장으로 쓴다(이 저장소의 방식). 커밋 메시지 끝에 두 줄:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, `Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU`.
- 파일 읽기·수정은 Read/Edit/Write 도구로 한다. Bash 는 git, 시험, 빌드, 서버 실행에만 쓴다.
- `.env.local`, `.env.sample` 은 열지도 고치지도 않는다(사용자 승인이 필요한 파일). 기본 모델을 바꾸는 한 줄은 Task 7 에서 사용자에게 맡긴다.
- 규약 값은 tokki-models `acting/contract/spec.json` 과 글자까지 같다: `PROMPT_V6 = "채팅 메시지의 문장마다 아바타의 표정과 말의 의도, 몸짓을 한 줄씩, 숨긴 감정과 유해 표현을 분류한다."`,
  `cue_allow` = `["wave", "nod", "tilt", "look_down", "look_away", "chin", "fist", "cower", "arms_up", "cheer", "stagger", "chest"]`,
  `cue_skip_faces` = `{"chest": ["love", "firm"], "fist": ["angry"]}`, `cue_min_p` = `null`.
- v6 요청은 tokki-models `ask_v6` 와 같다: `temperature 0`, `max_tokens 12 + 11 × 문장 수`, `grammar v6_grammar(n)`, `logprobs true`, `top_logprobs 20`. 합친 파일이라 `lora`·`cache_prompt` 는 싣지 않는다.
- v4 경로의 동작은 바꾸지 않는다. v4 사례(`vectors.jsonl`)와 엔진 기준 파일이 그대로 통과해야 한다.
- 모델 몸짓은 지금의 cue 처럼 태그로 연기에 들어간다. 15초 쉬기·감정 일치·누름 문장 제외를 더하지 않는다(사용자 결정, 2026-10-18).
- 이 계획에서는 연기자(`pipeline/acting.py`)와 Rust 엔진(`engine/`)을 고치지 않는다. 비인간 아바타에서 모델 몸짓을 빼는 것은 둘째 계획이다
  (그때까지 스튜디오는 모든 아바타에 모델 몸짓을 한다).
- 시험: `.venv/bin/python -m pytest tests/<파일> -q`. 엔진: `engine/scripts/fixtures.sh` → `cd engine && cargo test`.

## Review Focus

- 확신(logprobs)이 없는 v6 답: 기준값이 없으므로 허용된 몸짓은 그대로 한다(`cue_p` 가 없어도). Task 3 에서 시험한다.
- 누른(`hold`) 문장의 몸짓: `sad,1,look_down,hold` 는 몸짓과 누름을 함께 읽고 둘 다 연기에 넣는다. Task 3 에서 시험한다.
- 표정 확신이 낮고 이모지가 있는 v6 문장: v4 처럼 이모지의 표정으로 바꾸고 몸짓은 뺀다. Task 3 에서 시험한다.
- 깨진 몸짓 줄(`joy,2,dance`, `joy,thank,2,hold,chest`, 몸짓이 둘인 줄): 그 줄만 버리고 나머지를 읽는다. Task 2 의 `parse_v6` 사례(tokki-models 의 깨진 줄 포함)로 확인한다.
- 8092 에 이미 떠 있는 다른 모델 서버: `studio.sh` 는 그 서버를 그대로 쓰고 형식만 파일 이름으로 정한다. v5 서버에 v6 로 물으면 답이 어긋난다. Task 4 확인 전에 8092 가 비었는지 보고, 문서에 적는다(Task 5).

---

### Task 1: 규약 사본에 v6 사례를 받는다

**Files:**
- Modify: `tools/sync_model_contract.py:1-8,18`
- Modify: `tests/test_model_contract.py:52-61`
- Modify: `catalog/model_contract/spec.json` (동기화로), Create: `catalog/model_contract/vectors_v6.jsonl` (동기화로)
- Create(커밋): `docs/superpowers/plans/2026-10-18-acting-v6-studio.md` (이 계획)

**Interfaces:**
- Produces: `catalog/model_contract/vectors_v6.jsonl`(사례 kind: `prompt_v6`, `label_v6`, `answer_v6`, `parse_v6`, `grammar_v6`, `probs_v6`, `cue_kept_v6`), `spec.json` 의 `prompts.v6`, `cue_allow`, `cue_skip_faces`, `cue_min_p`

- [ ] **Step 1: 브랜치를 만들고 계획을 넣는다**

```bash
cd /Users/joel/Worksapce/avatar-studio
git status --short   # 이 계획 파일 하나만 보여야 한다
git checkout -b feature/acting-v6
git add docs/superpowers/plans/2026-10-18-acting-v6-studio.md
git commit -m "Docs: the plan for the studio to ask the acting model v6 and act its gestures

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

- [ ] **Step 2: 실패하는 시험** — `tests/test_model_contract.py` 의 `test_the_sync_brings_both_files` 를 바꾼다

```python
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
```

- [ ] **Step 3: 실패를 본다**

Run: `.venv/bin/python -m pytest tests/test_model_contract.py -q -k sync`
Expected: FAIL — `FileNotFoundError: ... copy/vectors_v6.jsonl`

- [ ] **Step 4: 동기화 대상에 더한다** — `tools/sync_model_contract.py`

```python
FILES = ("spec.json", "vectors.jsonl", "vectors_v6.jsonl")
```

docstring 첫 줄을 고친다:

```python
"""Bring the acting model's contract from the model project: tokki-models' acting/contract/{spec.json, vectors.jsonl,
vectors_v6.jsonl} (the prompts, the words, the cue gate, and cases of a message split, asked and read in v4 and v6) to
catalog/model_contract/, the copy tests/test_model_contract.py checks the actor and the model's client against. The
model project is where the contract is made and the model trained: change it there, then bring it here.
```

- [ ] **Step 5: 통과를 본다**

Run: `.venv/bin/python -m pytest tests/test_model_contract.py -q -k sync`
Expected: 2 passed

- [ ] **Step 6: 사본을 받는다** (tokki-models 는 `feature/shared-base` 45aa2c6 이상이어야 한다)

```bash
git -C ../tokki-models log --oneline -1    # 45aa2c6 또는 그 뒤
.venv/bin/python tools/sync_model_contract.py
git diff --stat catalog/model_contract/
```

Expected: `vectors.jsonl` 은 바뀌지 않고(sha256 이 전과 같다), `spec.json` 에 `format_v6`, `prompts.v6`, `cue_min_p`, `cue_allow`, `cue_skip_faces` 가 생기고, `vectors_v6.jsonl` 이 새로 생긴다(약 959KB, 3,738줄).

- [ ] **Step 7: 지금 시험이 새 사본으로도 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_model_contract.py -q`
Expected: 모두 PASS (지금 시험은 새 키를 읽지 않는다)

- [ ] **Step 8: 커밋**

```bash
git add tools/sync_model_contract.py tests/test_model_contract.py catalog/model_contract/
git commit -m "Model contract: the copy brings the v6 cases (vectors_v6.jsonl) and the cue gate in spec.json from tokki-models

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 2: v6 줄을 쓰고 읽고, 문법·확률·거르기를 규약과 같게

**Files:**
- Modify: `pipeline/chat_classify.py:202-296` (v4 블록 정리와 v6 블록 추가)
- Test: `tests/test_model_contract.py`

**Interfaces:**
- Consumes: Task 1 의 `catalog/model_contract/vectors_v6.jsonl`, `spec.json`
- Produces (모두 `chat_classify`):
  - 상수 `PROMPT_V6: str`, `CUE_ALLOW: list[str]`, `CUE_SKIP_FACES: dict[str, list[str]]`, `CUE_MIN_P_V6: float | None` (`CUE_MIN_P` 는 v2 의 것이라 이름을 달리한다)
  - `kept_cue(face: str, cue: str, cue_p: float | None = None) -> str`
  - `tail_lines(answer) -> list[str]`, `v6_label(feel, lv, act=None, hold=False, cue="none") -> str`, `beat_label_v6(b) -> str`, `v6_text(answer) -> str`
  - `parse_lines(text, count, first=1, cues=False) -> dict | None`, `v6_parse(text, count, first=1)`, `answer_grammar(count, cues=False) -> str`, `v6_grammar(count) -> str`
  - `level_mean(spans, pos, chosen) -> float`, `v6_probs(tokens) -> list[dict]` (줄마다 `{"fp", "face_p", "cue_p" (없으면 None), "lv_mean"}`)
  - `v4_text`, `v4_parse`, `v4_grammar` 는 같은 결과를 낸다(새 함수 위에 다시 만든다)

- [ ] **Step 1: 실패하는 시험** — `tests/test_model_contract.py`

`VECTORS` 아래에 v6 사례를 읽고, `misses` 가 사례 묶음을 받게 한다:

```python
VECTORS_V6 = [json.loads(line) for line in (HERE / "vectors_v6.jsonl").read_text(encoding="utf-8").splitlines()
              if line.strip()]
KINDS = {"split", "request", "grammar", "label", "answer", "parse"}
KINDS_V6 = {"prompt_v6", "label_v6", "answer_v6", "parse_v6", "grammar_v6", "probs_v6", "cue_kept_v6"}


def misses(kind, got, want, vectors=VECTORS):
    cases = [v for v in vectors if v["kind"] == kind]
    assert cases, kind
    return [(v, got(v)) for v in cases if got(v) != want(v)][:5]
```

파일 끝에 더한다:

```python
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
```

- [ ] **Step 2: 실패를 본다**

Run: `.venv/bin/python -m pytest tests/test_model_contract.py -q`
Expected: 3 failed (`AttributeError: module 'chat_classify' has no attribute 'PROMPT_V6'` / `'v6_grammar'` / `'kept_cue'`), `test_every_kind_of_case_is_checked` 는 PASS

- [ ] **Step 3: v4 블록을 정리한다** — `pipeline/chat_classify.py`

`v4_text` 를 꼬리 줄 함수 위로 다시 쓴다(결과는 같다):

```python
def tail_lines(answer):
    """The lines after the beats, only those that say something: the hidden face "h,<face>,<n>", the filter
    "c,<category>,<severity>"."""
    lines = []
    hidden = answer.get("hidden") or {}
    if hidden.get("feel", "none") != "none":
        lines.append(f"h,{SPLIT.get(hidden['feel'], (hidden['feel'],))[0]},{hidden['n']}")
    if answer.get("category", "none") != "none":
        lines.append(f"c,{answer['category']},{answer.get('severity', 0)}")
    return lines


def v4_text(answer):
    """The v4 lines of a v2 answer (training/build_data.py)."""
    return "\n".join([beat_label(b) for b in answer["beats"]] + tail_lines(answer))
```

`v4_parse` 를 `parse_lines` 로 넓힌다(`cues` 가 거짓이면 지금과 같다):

```python
def parse_lines(text, count, first=1, cues=False):
    """The v2 answer of v4 lines, or with cues v6 lines (a gesture may follow the level), for `count` sentences
    numbered from `first`, or None. Each beat: "face", "act", the feel that is both ("feel"; a pair with no name of its
    own: the act's, for the scores), its "cue" ("none" in v4)."""
    out = {"beats": [], "hidden": {"feel": "none", "n": 0}, "reaction": "none", "rlv": 0, "category": "none",
           "severity": 0}
    for line in text.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) == 3 and parts[0] == "h" and parts[1] in FACES and parts[2].isdigit():
            out["hidden"] = {"feel": JOIN[parts[1], "none"], "n": int(parts[2])}
        elif len(parts) == 3 and parts[0] == "c" and parts[1] in CATEGORIES and parts[2].isdigit():
            out["category"], out["severity"] = parts[1], int(parts[2])
        elif len(parts) >= 2 and parts[0] in FACES and len(out["beats"]) < count:
            hold = parts[-1] == HOLD
            parts = parts[:-1] if hold else parts
            cue = parts.pop() if cues and len(parts) >= 3 and parts[-1] in CUES[1:] else "none"
            if len(parts) not in (2, 3) or not parts[-1].isdigit() or int(parts[-1]) not in V2_LEVELS or \
                    (len(parts) == 3 and parts[1] not in ACTS[1:]):
                continue
            face, act = parts[0], parts[1] if len(parts) == 3 else "none"
            out["beats"].append({"n": first + len(out["beats"]), "feel": JOIN.get((face, act)) or ACT_FEEL.get(act) or JOIN[face, "none"],
                                 "lv": int(parts[-1]), "cue": cue, "face": face, "act": act, "hold": hold})
    return out if out["beats"] else None


def v4_parse(text, count, first=1):
    """The v2 answer of v4 lines (parse_lines): no cue."""
    return parse_lines(text, count, first)
```

`v4_grammar` 를 `answer_grammar` 로 넓힌다:

```python
def answer_grammar(count, cues=False):
    """The GBNF grammar of a v4 answer for `count` sentences, or with cues a v6 one (a gesture may follow the level):
    exactly that many lines, the labels from the lists."""
    alt = lambda words: " | ".join(f'"{w}"' for w in words)  # noqa: E731
    return "\n".join([
        "root ::= " + ' "\\n" '.join(["beat"] * count) + " tail",
        f'beat ::= face act? "," [1-3]{" cue?" if cues else ""} (",{HOLD}")?',
        f'act ::= "," ({alt(ACTS[1:])})',
        *([f'cue ::= "," ({alt(CUES[1:])})'] if cues else []),
        f"face ::= {alt(FACES)}",
        f'tail ::= ("\\n" "h," face "," [1-{min(count, MAX_BEATS)}])? '
        f'("\\n" "c," ({alt(CATEGORIES[:-1])}) "," [1-3])?'])


def v4_grammar(count):
    return answer_grammar(count)
```

- [ ] **Step 4: v6 블록을 더한다** — `ask_v4` 바로 뒤, `ask_labels` 앞에

```python
# format v6 (tokki-models acting/contract; the model gemma4-e2b-acting-c2-Q6_K-p4): the v4 line with the model's own
# gesture after the level, "<face>[,<act>],<lv>[,<cue>][,hold]" (a line without one is the v4 line), the cue one of
# CUES. Whether the actor takes it is kept_cue's: people rated the model's gestures sentence by sentence, and the ones
# that read wrong are left out by the gesture (CUE_ALLOW: no wink, no hop) or by the face it comes with
# (CUE_SKIP_FACES: a hand on the chest with a loving or firm face, a fist with an angry one). How sure the model is
# did not part the wrong ones from the right: no threshold (CUE_MIN_P_V6)
PROMPT_V6 = "채팅 메시지의 문장마다 아바타의 표정과 말의 의도, 몸짓을 한 줄씩, 숨긴 감정과 유해 표현을 분류한다."
CUE_ALLOW = ["wave", "nod", "tilt", "look_down", "look_away", "chin", "fist", "cower", "arms_up", "cheer", "stagger",
             "chest"]
CUE_SKIP_FACES = {"chest": ["love", "firm"], "fist": ["angry"]}
CUE_MIN_P_V6 = None  # (spec.json "cue_min_p"; CUE_MIN_P is v2's)


def kept_cue(face, cue, cue_p=None):
    """The gesture the actor takes of a v6 beat: "none" if the cue is not in CUE_ALLOW, is one the face does not take
    (CUE_SKIP_FACES), or, with a threshold, the model is less sure of it than that or it is not known how sure."""
    if not cue or cue == "none" or (CUE_ALLOW is not None and cue not in CUE_ALLOW):
        return "none"
    if face in CUE_SKIP_FACES.get(cue, ()):
        return "none"
    if CUE_MIN_P_V6 is not None and (cue_p is None or cue_p < CUE_MIN_P_V6):
        return "none"
    return cue


def v6_label(feel, lv, act=None, hold=False, cue="none"):
    """A beat's label in v6 words: the v4 label, its cue after the level, then ",hold"."""
    return v4_label(feel, lv, act) + (f",{cue}" if cue and cue != "none" else "") + (f",{HOLD}" if hold else "")


def beat_label_v6(b):
    """v6_label of a labeled beat ({"feel", "lv"} or {"face", "act", "lv", "hold", "cue"})."""
    return v6_label(b.get("face") or b["feel"], b["lv"], b.get("act"), bool(b.get("hold")), b.get("cue", "none"))


def v6_text(answer):
    """The v6 lines of an answer."""
    return "\n".join([beat_label_v6(b) for b in answer["beats"]] + tail_lines(answer))


def v6_parse(text, count, first=1):
    """The v2 answer of v6 lines (parse_lines): each beat's "cue" the gesture after its level, else "none"."""
    return parse_lines(text, count, first, cues=True)


def v6_grammar(count):
    return answer_grammar(count, cues=True)


def level_mean(spans, pos, chosen):
    """The level the model leans to: of the alternatives at the token that wrote the level digit (at pos of the
    answer), those sharing the chosen token's head and putting 1, 2 or 3 there, the mean of the digits by their
    probability. The chosen level when there are none."""
    for s, e, t in spans:
        if s <= pos < e:
            i, head, p = pos - s, t["token"][:pos - s], {}
            for alt in t.get("top_logprobs") or []:
                a = alt["token"]
                if len(a) > i and a[:i] == head and a[i] in "123":
                    p[int(a[i])] = p.get(int(a[i]), 0.0) + math.exp(alt["logprob"])
            total = sum(p.values())
            return round(sum(k * v for k, v in p.items()) / total, 3) if total else float(chosen)
    return float(chosen)


def v6_probs(tokens):
    """Each beat line's {"fp": its face and act (as v4_probs), "face_p": its face alone, "cue_p": ",<cue>" after the
    level (None without one), "lv_mean": level_mean}, in order. tokens: the answer's logprobs content
    ([{"token", "logprob", "top_logprobs"}])."""
    text, spans = "", []
    for t in tokens or []:
        spans.append((len(text), len(text) + len(t["token"]), t))
        text += t["token"]
    prob = lambda a, b: math.exp(sum(t["logprob"] for s, e, t in spans if s < b and e > a))  # noqa: E731
    out, at = [], 0
    for line in text.split("\n"):
        parts = line.split(",")
        if parts[0] in FACES and len(parts) >= 2:
            level = next((i for i, x in enumerate(parts) if x.isdigit()), len(parts) - 1)
            label_end = at + len(",".join(parts[:level]))
            cue = parts[level + 1] if level + 1 < len(parts) and parts[level + 1] in CUES[1:] else None
            cue_at = at + len(",".join(parts[:level + 1]))  # (the comma before the cue)
            out.append({"fp": prob(at, label_end), "face_p": prob(at, at + len(parts[0])),
                        "cue_p": prob(cue_at, cue_at + 1 + len(cue)) if cue else None,
                        "lv_mean": level_mean(spans, label_end + 1, int(parts[level]) if parts[level].isdigit() else 1)})
        at += len(line) + 1
    return out
```

- [ ] **Step 5: 통과를 본다**

Run: `.venv/bin/python -m pytest tests/test_model_contract.py tests/test_chat_classify.py -q`
Expected: 모두 PASS (v4 사례·v4 시험도 그대로)

- [ ] **Step 6: 커밋**

```bash
git add pipeline/chat_classify.py tests/test_model_contract.py
git commit -m "Acting model: v6 lines are written, read, held to a grammar and weighed as the contract has them, and the gestures the actor takes are the contract's (kept_cue)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 3: v6 로 묻고, 거른 몸짓을 연기에 넣는다

**Files:**
- Modify: `pipeline/chat_classify.py` (모듈 docstring, `V2_FORMATS` :121, `ask_labels` :315, `classify_message` docstring :329, `classify_sentence` :352-369, `to_line_v2` :383-403, 새 `ask_v6`)
- Modify: `tests/fake_llm.py` (v6 답)
- Test: `tests/test_chat_classify.py`

**Interfaces:**
- Consumes: Task 2 의 `v6_grammar`, `v6_parse`, `v6_probs`, `v6_text`, `kept_cue`, `beat_label_v6`, `PROMPT_V6`
- Produces:
  - `ask_v6(url, content, count, first=1) -> dict | None`. 문장마다 `fp`, `face_p`, `lv_mean`, 몸짓이 있으면 `cue_p`, 그리고 화면에 보일 `cue_kept`(= `kept_cue(face, cue, cue_p)`)
  - `V2_FORMATS = ("v2", "v3", "v4", "v6")`, `ask_labels(..., fmt="v6")`, `classify_message(..., fmt="v6")` 의 `"format": "v6"`
  - `to_line_v2`: 표정이 있는 문장(v4·v6)의 `cue` 는 `kept_cue(face, cue, cue_p)`. v2·v3 는 지금처럼 `CUE_MIN_P`
  - `fake_llm`: 문법에 `cue ::=` 가 있으면 v6 답 — 문장 1 `joy,2,wave`(몸짓 확률 `UNSURE` 0.3), 문장 2 `love,2,chest`(그 표정에서 쓰지 않음), 그 뒤 `joy,2,wink`(허용 목록 밖)

- [ ] **Step 1: 가짜 서버에 v6 답** — `tests/fake_llm.py`

docstring 첫 줄의 "v3 and v4 a grammar" 를 "v3, v4 and v6 a grammar" 로 고치고, `logprobs_of` 아래에 더한다:

```python
V6_CUES = {1: ("joy", "wave"), 2: ("love", "chest")}  # then ("joy", "wink")


def v6_answer(content):
    """v6: a line a sentence of acting_label()'s: the first glad and waving (its cue written with probability UNSURE:
    no threshold in v6, it is done), the second loving with a hand on the chest (a gesture that face does not take:
    chat_classify.CUE_SKIP_FACES), the others glad and winking (not a gesture the actor takes: CUE_ALLOW); the hidden
    feeling as v4 says it. A token per character."""
    import chat_classify
    label = acting_label(content)
    beats = [{"face": V6_CUES.get(b["n"], ("joy", "wink"))[0], "act": "none", "lv": 2, "hold": False,
              "cue": V6_CUES.get(b["n"], ("joy", "wink"))[1]} for b in label["beats"]]
    text = chat_classify.v6_text({**label, "beats": beats})
    tokens = [{"token": ch, "logprob": 0.0} for ch in text]
    at = text.find(",wave")
    if at >= 0:
        for i in range(at, at + len(",wave")):
            tokens[i]["logprob"] = math.log(UNSURE) / len(",wave")
    return text, {"content": tokens}
```

`do_POST` 에서 v4 판정 앞에 v6 를 먼저 본다(v6 문법에도 `act ::=` 가 있다):

```python
            if "cue ::=" in body.get("grammar", ""):  # v6: v4 lines with the model's gestures
                content, logprobs = v6_answer(body["messages"][-1]["content"])
                choice = {"message": {"content": content}, "logprobs": logprobs}
            elif "act ::=" in body.get("grammar", ""):  # v4: a face and an act a line, the second line's unsure
```

(기존 `if "act ::=" in ...:` 줄을 위의 `elif` 로 바꾼다. 그 아래 v4·v3 내용은 그대로)

- [ ] **Step 2: 실패하는 시험** — `tests/test_chat_classify.py` 끝에

```python
def test_v6_is_asked_with_the_gestures_and_the_actor_takes_the_kept_ones(v2):
    """Asked with PROMPT_V6, the message's v6 grammar and the alternatives' probabilities (lv_mean); each sentence's
    gesture with how sure the model is ("cue_p") and whether the actor takes it ("cue_kept": no threshold, so the
    unsure wave is done; the hand on the chest with a loving face and the wink are not)."""
    url, seen = v2
    text = "안녕! 나 생일 까먹었어… 괜찮아 ㅋㅋ"
    got = cc.classify_message(text, url=url, fmt="v6")
    ask = seen[0]
    assert ask["messages"][0]["content"] == cc.PROMPT_V6 and ask["grammar"] == cc.v6_grammar(3)
    assert ask["top_logprobs"] == 20 and ask["max_tokens"] == 12 + 11 * 3 and "lora" not in ask
    assert got["format"] == "v6" and "v6" in cc.V2_FORMATS
    assert [(b["face"], b["cue"]) for b in got["beats"]] == [("joy", "wave"), ("love", "chest"), ("joy", "wink")]
    assert got["beats"][0]["cue_p"] == pytest.approx(0.3, abs=0.01) and [b["fp"] for b in got["beats"]] == [1.0] * 3
    assert [b["cue_kept"] for b in got["beats"]] == ["wave", "none", "none"]
    line = cc.to_line("other", text, got)
    assert [b["cue"] for b in line["beats"]] == ["wave", "none", "none"] and line["hidden"]["emotion"] == "sad"
    beat = cc.classify_sentence([("안녕!", {"face": "joy", "act": "none", "lv": 2, "cue": "wave"})], "근데 좀 슬퍼.",
                                url=url, fmt="v6")
    assert seen[-1]["messages"][-1]["content"] == "앞: 1: 안녕! → joy,2,wave\n이번: 2: 근데 좀 슬퍼."
    assert seen[-1]["grammar"] == cc.v6_grammar(1) and beat["n"] == 2 and beat["cue"] == "chest"


def test_a_v6_gesture_with_no_probability_a_held_feeling_or_an_unsure_face():
    """No threshold: a gesture with no probability (a server without logprobs) is done. A held feeling keeps its
    gesture (the look down is how it is held). A face the model is unsure of, with an emoji, takes the emoji's face and
    no gesture, as v4."""
    nod = {"n": 1, "feel": "neutral", "lv": 1, "cue": "nod", "face": "calm", "act": "none", "hold": False}
    assert cc.to_line_v2({"who": "me", "text": "응."}, {"beats": [nod]})["beats"][0]["cue"] == "nod"
    held, = cc.v6_parse("sad,1,look_down,hold", 1)["beats"]
    assert (held["cue"], held["hold"]) == ("look_down", True)
    beat = cc.to_line_v2({"who": "me", "text": "됐어."}, {"beats": [held]})["beats"][0]
    assert (beat["cue"], beat["hold"]) == ("look_down", True)
    unsure = {**nod, "feel": "joy", "face": "joy", "cue": "wave", "fp": 0.3, "cue_p": 0.9}
    beat = cc.to_line_v2({"who": "me", "text": "괜찮아 😢"}, {"beats": [unsure]})["beats"][0]
    assert beat["emotion"] == "sad" and beat["cue"] == "none"
```

- [ ] **Step 3: 실패를 본다**

Run: `.venv/bin/python -m pytest tests/test_chat_classify.py -q -k v6`
Expected: 1 failed, 1 passed.
- 첫 시험이 이 Task 의 RED 다: `"v6"` 를 모르는 `ask_labels` 가 v2 경로로 물어 `ask["messages"][0]["content"] == cc.PROMPT_V6` 에서 AssertionError.
- 둘째 시험은 지금도 통과한다. 지금 `to_line_v2` 는 `p` 가 없는 cue 를 그대로 둔다. 이 시험은 Step 4 에서 표정이 있는 문장의 몸짓을 `kept_cue` 로
  정하게 바꾼 뒤에도 세 경우(확신 없음, 누름, 이모지)의 결과를 지키는 고정용이다.

- [ ] **Step 4: `ask_v6` 와 형식 연결** — `pipeline/chat_classify.py`

Task 2 의 `v6_probs` 뒤에:

```python
def ask_v6(url, content, count, first=1):
    """The v2 answer of a llama-server asked for v6 lines (tokki-models contract.ask_v6, no adapter: the merged model):
    each beat's "fp", "face_p", "lv_mean" and, with a gesture, "cue_p"; "cue_kept": the gesture the actor takes
    (kept_cue, shown under the bubble); None if it says nothing."""
    body = json.dumps({"temperature": 0, "max_tokens": 12 + 11 * count, "grammar": v6_grammar(count), "logprobs": True,
                       "top_logprobs": 20,
                       "messages": [{"role": "system", "content": PROMPT_V6}, {"role": "user", "content": content}]})
    req = urllib.request.Request(f"{url.rstrip('/')}/v1/chat/completions", data=body.encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        choice = json.loads(r.read())["choices"][0]
    got = v6_parse(choice["message"]["content"] or "", count, first)
    if got:
        probs = v6_probs((choice.get("logprobs") or {}).get("content"))
        if len(probs) >= len(got["beats"]):
            got["beats"] = [{**b, "fp": round(p["fp"], 3), "face_p": round(p["face_p"], 3), "lv_mean": p["lv_mean"],
                             **({"cue_p": round(p["cue_p"], 3)} if p["cue_p"] is not None else {})}
                            for b, p in zip(got["beats"], probs)]
        got["beats"] = [{**b, "cue_kept": kept_cue(b["face"], b["cue"], b.get("cue_p"))} for b in got["beats"]]
    return got
```

`V2_FORMATS` (:121):

```python
V2_FORMATS = ("v2", "v3", "v4", "v6")  # the formats answering in the actor's words, sentence by sentence
```

`ask_labels`:

```python
def ask_labels(url, content, count, fmt, first=1):
    """The v2 answer of a v2, v3, v4 or v6 model for `count` sentences (cues' probabilities as "p", a v4 or v6 label's
    as "fp", a v6 gesture's as "cue_p"), or None."""
    if fmt == "v6":
        return ask_v6(url, content, count, first)
    if fmt == "v4":
        return ask_v4(url, content, count, first)
```

(그 아래 v3·v2 줄은 그대로)

`classify_message` docstring 의 `"format": "v2" | "v3" | "v4"` 를 `"format": "v2" | "v3" | "v4" | "v6"` 로.

`classify_sentence` 의 두 줄:

```python
    said_as = beat_label_v6 if fmt == "v6" else beat_label if fmt == "v4" else (lambda b: f"{b['feel']} {b['lv']}")
```

```python
        got = ask_labels(url, content.strip(), 1, fmt, first=n) if fmt in ("v3", "v4", "v6") else \
```

`to_line_v2` 의 cue 를 정하는 두 줄(:396, :398)을 바꾼다:

```python
            if "face" in b:  # v4, v6: the gesture the actor takes of the model's (kept_cue; a v4 line has none)
                cue = kept_cue(b["face"], b["cue"], b.get("cue_p"))
            else:  # v2, v3: a cue the model is unsure of is none
                cue = b["cue"] if b.get("p") is None or b["p"] >= CUE_MIN_P else "none"
            level = V2_LEVELS[b["lv"]] if b.get("fp") is None or b["fp"] >= FACE_MIN_P else PLAIN_LEVEL
            beats[b["n"] - 1] = {"emotion": b["feel"], "intensity": level, "cue": cue}
```

`to_line_v2` docstring 의 "(a cue the model is unsure of: none, CUE_MIN_P; ..." 를
"(a v2 cue the model is unsure of: none, CUE_MIN_P; a v6 gesture: as kept_cue; a v4 face it is unsure of: worn mildly, FACE_MIN_P)" 로.

모듈 docstring 의 8번째 줄 "v3 says the same in lines, v4 (the default, ACTING_FORMAT) a face and an act a sentence." 를
"v3 says the same in lines, v4 (the default, ACTING_FORMAT) a face and an act a sentence, v6 the v4 line with the model's own gesture (kept_cue: the ones the actor takes)." 로.

- [ ] **Step 5: 통과를 본다**

Run: `.venv/bin/python -m pytest tests/test_chat_classify.py tests/test_model_contract.py tests/test_dialogue_writer.py -q`
Expected: 모두 PASS

- [ ] **Step 6: 커밋**

```bash
git add pipeline/chat_classify.py tests/fake_llm.py tests/test_chat_classify.py
git commit -m "Acting model: a v6 model is asked for its gestures and the actor does the ones kept_cue keeps, with or without how sure it is

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 4: 스튜디오가 Gemma 파일을 찾아 v6 로 켜고, 라벨에 몸짓을 보인다

**Files:**
- Modify: `studio.sh:7-10,19,110-118,143-146`
- Modify: `catalog/viewer.html:3515-3528` (`modelBeat`, `chatLabel`)
- Test: `tests/test_viewer.py` (v6 채팅 라벨)

**Interfaces:**
- Consumes: Task 3 의 `"format": "v6"`, 문장마다 `cue_kept`, `cue_p`, `fp`
- Produces: `./studio.sh --model=gemma4-e2b-acting-c2-Q6_K-p4` 가 `$MODEL_PATH/shared/models/` 에서 파일을 찾고 `ACTING_FORMAT=v6` 로 켠다.
  말풍선 라벨: 쓴 몸짓은 `손흔들기 (0.30)`, 거른 몸짓은 `(가슴에손: 안 씀)`

- [ ] **Step 1: 실패하는 시험** — `tests/test_viewer.py` 의 `test_the_chat_room_acts_the_acting_classifier_sentence_by_sentence` 뒤에

```python
@pytest.fixture(scope="module")
def v6_server(store):  # noqa: F811
    """The studio with the acting model in format v6 (a stand-in: tests/fake_llm.py; one gesture kept, one not)."""
    import fake_llm
    url, _, stop = fake_llm.start()
    yield from run_server(store, {"ACTING_URL": url, "ACTING_FORMAT": "v6"})
    stop()


def test_the_chat_room_acts_the_v6_gestures_it_keeps(v6_server, tmp_path):
    """v6: the first sentence's wave (how sure: 0.30, no threshold) is played; the second's hand on the chest with a
    loving face is left out (CUE_SKIP_FACES), and the bubble says both."""
    base = v6_server.rsplit("/", 1)[0]
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face2"],
            "messages": [{"who": "me", "text": "안녕! 나 생일 까먹었어."}]}
    req = urllib.request.Request(f"{base}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as res:
        line = json.loads(res.read())["lines"][0]
    assert line["label"]["format"] == "v6" and [b["cue_kept"] for b in line["label"]["beats"]] == ["wave", "none"]
    gestures = [a["gesture"] for a in line["acted"]]
    assert "wave" in gestures and "chest" not in gestures, gestures
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat.js"), v6_server, json.dumps(SELECTIONS["face2"]),
                          str(tmp_path / "chat_v6.png")], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    labels = json.loads(out)["bubbles"][1][2]
    assert labels[0].startswith("모델 · ①"), labels
    assert "손흔들기 (0.30)" in labels[0] and "(가슴에손: 안 씀)" in labels[0], labels
```

- [ ] **Step 2: 실패를 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k v6`
Expected: FAIL — `chatLabel` 이 v6 를 모르는 형식으로 보아 첫 줄이 `모델 · ①` 로 시작하지 않는다(앞의 API 단언은 Task 3 덕분에 통과)

- [ ] **Step 3: 화면** — `catalog/viewer.html`

```js
  // a sentence as the model said it: the feeling and the level, its cue (v2, v3) or its face and act with how sure
  // (v4), and the model's own gesture with how sure and whether the actor takes it (v6: cue_kept)
  function modelBeat(b, words) {
    const named = (c) => words.cues[c] || c;
    const cue = b.cue === "none" || !b.cue ? "" : b.cue_kept !== undefined
      ? (b.cue_kept === b.cue ? ` ${named(b.cue)}${b.cue_p !== undefined ? ` (${b.cue_p.toFixed(2)})` : ""}`
        : ` (${named(b.cue)}: 안 씀)`)
      : b.p !== undefined && b.p < 0.5 ? ` (${named(b.cue)}? ${b.p.toFixed(2)}: 안 함)` : ` ${named(b.cue)}`;
    const sure = b.fp === undefined ? "" : b.fp < 0.5 ? ` (${b.fp.toFixed(2)}: 약하게)` : ` (${b.fp.toFixed(2)})`;
    return `${b.face ? pairName(b.face, b.act, words) : words.emotions[b.feel] || b.feel} ${b.lv}` +
      `${b.hold ? " 누름" : ""}${sure}${cue}`;
  }
```

`chatLabel` 의 형식 조건:

```js
    else if (["v2", "v3", "v4", "v6"].includes(x.format)) {
```

- [ ] **Step 4: 통과를 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "v6 or classifier"`
Expected: 2 passed (v2 라벨 시험도 그대로)

- [ ] **Step 5: `studio.sh`** — 모델 찾는 곳과 형식

찾는 자리(:111)를 바꾼다:

```bash
  for at in "$MODEL" "$MODEL.gguf" "models/$MODEL" "models/$MODEL.gguf" "build/models/$MODEL" "build/models/$MODEL.gguf" \
            "$MODEL_PATH/shared/models/$MODEL" "$MODEL_PATH/shared/models/$MODEL.gguf"; do
```

못 찾았을 때의 두 줄(:115-116):

```bash
    echo "[models] no model $MODEL in models/, build/models/ or $MODEL_PATH/shared/models/; there:" >&2
    ls models build/models "$MODEL_PATH/shared/models" 2>/dev/null | grep '\.gguf$' >&2 || true
```

형식(:143-146):

```bash
  # its answer format: v6 v4 lines with the model's gestures, v4 face and act lines, v3 lines or v2 JSON
  # (tokki-models docs/acting-model.md)
  case "$ACTING_GGUF" in
    *acting-v2*) export ACTING_FORMAT="${ACTING_FORMAT:-v2}" ;;
    *acting-c[0-9]*) export ACTING_FORMAT="${ACTING_FORMAT:-v6}" ;;  # (tokki-models gemma-c*: gemma4-e2b-acting-c2-...)
    *) export ACTING_FORMAT="${ACTING_FORMAT:-v4}" ;;
  esac
```

머리 주석(:7-10)을 바꾼다:

```bash
#   ./studio.sh --model=NAME    ...with that acting model on 8092 (ACTING_URL), the 채팅's and the 액팅's: a file in
#                               models/ (in the repository, Git LFS: qwen-acting-v5-Q4_K_M.gguf), else in build/models/,
#                               else in $MODEL_PATH/shared/models/ (tokki-models' Gemma models, not in this repository:
#                               gemma4-e2b-acting-c2-Q6_K-p4.gguf), or a path; ".gguf" may be left out. Without --model:
#                               ACTING_MODEL, if set
```

:18-19 의 형식 설명:

```bash
# of your own (ACTING_URL, WRITER_URL: asked, not started); one of the two, never both. The acting model's answer
# format: ACTING_FORMAT, else from the file's name (v2 for ...acting-v2..., v6 for ...acting-c<n>..., else v4).
```

- [ ] **Step 6: 실제 모델로 확인** (8092 가 비어 있어야 한다. 다른 모델 서버가 떠 있으면 그 서버를 그대로 쓴다)

```bash
lsof -nP -iTCP:8092 -sTCP:LISTEN || echo "8092 비어 있음"
bash -n studio.sh
./studio.sh --port 8799 --model=gemma4-e2b-acting-c2-Q6_K-p4 --no-writer > build/studio-v6-check.log 2>&1 &
s=$!
# (studio.sh 는 모델 서버가 /health 에 답할 때까지 기다린 뒤 스튜디오를 켠다: 여기서도 8092 가 답할 때까지 기다린다)
for _ in $(seq 180); do .venv/bin/python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8092/health', timeout=1)" 2>/dev/null && break; sleep 1; done
grep "\[models\]" build/studio-v6-check.log
ACTING_URL=http://127.0.0.1:8092 .venv/bin/python -c "
import sys; sys.path.insert(0, 'pipeline')
import chat_classify as cc
for text in ('안녕! 오늘 진짜 고마웠어.', '미안, 완전 까먹었어.', '야호! 합격했어!!'):
    got = cc.classify_message(text, fmt='v6')
    print(got['source'], got.get('format'), [(b['face'], b['act'], b['lv'], b['cue'], b.get('cue_p'), b['cue_kept']) for b in got.get('beats', [])])
"
kill $s; wait $s 2>/dev/null || true
```

Expected: `[models] acting model (.../tokki-models/shared/models/gemma4-e2b-acting-c2-Q6_K-p4.gguf, format v6): starting on 8092 ...`,
세 메시지 모두 `model v6` 와 문장별 라벨. 몸짓이 하나 이상 나오고(예: 고마워 → chest, 미안 → look_down), `cue_kept` 가 거르기 규칙대로다.
몸짓이 하나도 없으면 여기서 멈추고 서버 로그(`build/llama-8092.log`)의 요청을 본다.

- [ ] **Step 7: 커밋**

```bash
git add studio.sh catalog/viewer.html tests/test_viewer.py
git commit -m "Studio: a Gemma acting model is found in tokki-models and asked in v6, and under the bubble each gesture shows how sure it is or that it is not done

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 5: 문서

**Files:**
- Modify: `docs/face-acting.md:919-920,934,1001-1006,1013-1014,1036-1037` 과 "액팅 형식 v2" 절 뒤에 새 절
- Modify: `README.md:38-46`

- [ ] **Step 1: `docs/face-acting.md` "연기 모델" 절 첫 문단(:919-920)**

```markdown
메시지를 연기자와 같은 규칙으로 문장마다 나눠 연기 모델에 묻고, 문장마다 받은 표정·의도·세기로 연기한다(형식은 아래 "액팅 형식 v2", v4, "액팅 형식 v6").
스튜디오의 모델은 v6(`gemma4-e2b-acting-c2-Q6_K-p4.gguf`, Gemma 4 E2B: v4 줄에 모델이 고른 몸짓)이고, v5(`models/qwen-acting-v5-Q4_K_M.gguf`, v4 형식)도 고를 수 있다.
학습은 tokki-models 저장소의 `acting/`에서 한다(문서 `docs/acting-model.md`).
```

- [ ] **Step 2: 변수 표의 `ACTING_FORMAT` 줄(:934)**

```markdown
  | `ACTING_FORMAT` | 답 형식 v2·v3·v4·v6. 비우면 파일 이름에서(`acting-v2`가 든 파일은 v2, `acting-c<숫자>`가 든 파일은 v6, 아니면 v4), 주소만 주면 v4 |
```

- [ ] **Step 3: "액팅 형식 v2" 절이 끝나고 "### 보면서 확인하기" 앞에 새 절**

```markdown
### 액팅 형식 v6 (모델이 고른 몸짓)

v4 줄의 세기 뒤에 모델이 고른 몸짓을 하나 붙인다. 몸짓이 없는 줄은 v4 줄과 글자까지 같다. 학습·판정은 tokki-models 의
`docs/acting-model.md` "v6 몸짓"에 있다(모델 `gemma-c2`, 2026-10-18).

- **줄:** `<표정>[,<의도>],<세기>[,<몸짓>][,hold]`(`joy,thank,2,chest`, `sad,1,look_down,hold`). 몸짓은 v2의 cue와 같은 14개다.
- **묻기:** 시스템 프롬프트 `PROMPT_V6`, 문법 `v6_grammar`(문장 수만큼의 줄, 몸짓은 목록 안에서만), `max_tokens` 12 + 11 × 문장 수,
  `top_logprobs` 20(`chat_classify.ask_v6`). 답에서 문장마다 표정+의도의 확신(`fp`), 표정만의 확신(`face_p`), 몸짓의 확신(`cue_p`),
  세기 기대값(`lv_mean`)을 읽는다. 연기에는 지금처럼 `fp`만 쓴다(`FACE_MIN_P`).
- **거르기(`kept_cue`):** 모델 몸짓을 사람이 문장마다 보고 어울림·무난·어색으로 매겨 정했다(한국어 어색 1.2%, 규칙을 만든 평가로 잰 값).
  - 쓰는 몸짓 12개(`CUE_ALLOW`): 윙크·깡충은 쓰지 않는다. 어색이 몰렸다.
  - 그 표정에서 쓰지 않는 몸짓(`CUE_SKIP_FACES`): 가슴에손은 애정·단호 표정에서, 주먹은 화남 표정에서 뺀다. 감사·감동의 가슴에손,
    다짐의 주먹은 어울렸다.
  - 확신 기준값은 없다(`CUE_MIN_P_V6` = null). 확신은 어색한 몸짓을 가르지 못했다.
  - 값의 원본은 tokki-models `acting/contract/spec.json`(`cue_allow`, `cue_skip_faces`, `cue_min_p`)이고 `tests/test_model_contract.py`가
    사본과 같은지, `vectors_v6.jsonl`의 사례를 모두 재현하는지 본다.
- **연기:** 거른 몸짓은 v2의 cue처럼 그 문장의 태그가 된다(`acting.CUE_TAGS`). 태그로 쓴 몸짓이라 15초 쉬기·감정 일치·누름 문장 제외를
  따르지 않는다(2026-10-18 정함: 모델이 문장을 보고 고른 것을 그대로 한다). 대사당 몸 동작 하나는 그대로다.
- **아직:** 사람형이 아닌 아바타(통형·동물형·고양이·동물 옷·다리 고정 옷)에서 모델 몸짓을 빼는 것, 엔진(Rust)과 아이폰의 v6는
  다음 작업이다. 그때까지 스튜디오는 모든 아바타에 모델 몸짓을 하고, 엔진·아이폰은 v5(v4 형식)다.
```

- [ ] **Step 4: "학습한 모델" 항목(:1001-1006)**

```markdown
- **학습한 모델:** `./studio.sh --open --model=gemma4-e2b-acting-c2-Q6_K-p4`처럼 모델 파일 이름을 주면 그 모델을 8092에 켠다.
  - v6 Gemma 파일(3.2 GB)은 이 저장소에 없다. tokki-models 의 `shared/models/`에 있고, 없으면 그쪽에서
    `ADAPTER=acting/adapters/gemma-c2 shared/scripts/merged_gguf.sh`로 만든다. v5(`models/qwen-acting-v5-Q4_K_M.gguf`)는 Git LFS로 들어 있다.
  - 이름은 `models/`, `build/models/`, `$MODEL_PATH/shared/models/` 순서로 찾고(`.gguf`는 빼도 된다), 경로를 그대로 줘도 된다. 없으면 있는 모델을 보이고 멈춘다.
  - **기본 모델:** `--model`이 없으면 `ACTING_MODEL`이 가리키는 모델을 켠다(비어 있으면 켜지 않는다). 모델 없이 실행하려면 `--no-model`.
  - 8092에 이미 떠 있는 서버가 있으면 그 서버를 그대로 쓰고 형식만 파일 이름으로 정한다. 모델을 바꿀 때는 그 서버를 먼저 끈다.
  - 액팅의 새 대사는 대사 모델이 있어야 한다(`--writer`).
  - 전에는 `--v2`가 v5 모델, v2 모델, 흉내 서버 중 있는 것을 골라 켰다. 옵션 이름(v2)·형식(v4)·모델(v5)의 번호가 달라 헷갈려서 모델을 이름으로 고르게 바꿨다.
```

- [ ] **Step 5: 채팅 라벨의 "모델" 항목(:1013-1014)**

```markdown
  - **모델:** 문장별 감정·세기·cue. 확신이 낮아 안 한 cue도 표시한다. v4는 표정+의도·세기·확신(`①기쁨+감사 2 (0.83)`,
    확신이 0.5보다 낮으면 `약하게`, 누른 감정은 `누름`). v6는 거기에 모델의 몸짓과 그 확신(`손흔들기 (0.83)`), 거른 몸짓은 `(윙크: 안 씀)`.
```

- [ ] **Step 6: 비교표 예시(:1036-1037)**

```markdown
  - 모델은 스튜디오와 같이 `ACTING_URL`·`ACTING_FORMAT`을 쓴다. 예: `./studio.sh --model=gemma4-e2b-acting-c2-Q6_K-p4`를 켠 뒤
    `.venv/bin/python tools/chat_compare.py --url http://127.0.0.1:8092 --format v6 --samples`(`--samples`: 샘플 대화의 메시지도).
```

- [ ] **Step 7: `README.md` "3. 연기 모델 받기"(:38-46)**

```markdown
### 3. 연기 모델 받기

스튜디오의 연기 모델은 v6(`gemma4-e2b-acting-c2-Q6_K-p4.gguf`, 3.2 GB: 문장마다 몸짓도 고른다)다. 이 저장소에는 없고
tokki-models 의 `shared/models/`에 있다(없으면 그 저장소에서 `ADAPTER=acting/adapters/gemma-c2 shared/scripts/merged_gguf.sh`).

```sh
./studio.sh --open --model=gemma4-e2b-acting-c2-Q6_K-p4
```

매번 켜려면 `.env.local`에 `ACTING_MODEL=gemma4-e2b-acting-c2-Q6_K-p4`를 적는다. 예전 모델 v5(`models/qwen-acting-v5-Q4_K_M.gguf`,
1.3 GB, Git LFS: `git lfs install && git lfs pull`)는 `--model=qwen-acting-v5-Q4_K_M`으로 켠다. 엔진·아이폰은 아직 v5다.
모델 변수 전체는 `docs/face-acting.md`의 "모델 켜기"에 있다.
```

- [ ] **Step 8: 커밋**

```bash
git add docs/face-acting.md README.md
git commit -m "Docs: the studio's acting model is v6, its gestures go through the gate people rated, and where the Gemma file is

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 6: 엔진 기준 파일과 전체 시험

`pipeline/chat_classify.py` 가 바뀌어 엔진의 "기준이 소스보다 낡았다" 시험(`engine/core/tests/sources.rs`)이 실패한다.
엔진의 판정은 아직 v4 이고 v4 함수의 결과는 같으므로, 기준 파일을 다시 만들면 내용은 소스 해시만 바뀐다.

**Files:**
- Modify: `engine/fixtures/out/` (다시 만든 것)

- [ ] **Step 1: 실패를 본다**

Run: `cd engine && cargo test 2>&1 | tail -15`
Expected: `the_references_are_not_older_than_their_sources` 가 `pipeline/chat_classify.py` 를 들며 FAIL

- [ ] **Step 2: 기준 파일을 다시 만든다**

```bash
cd /Users/joel/Worksapce/avatar-studio
engine/scripts/fixtures.sh > build/fixtures-v6.log 2>&1; tail -3 build/fixtures-v6.log
git status --short engine/fixtures/
```

Expected: `engine/fixtures/out/sources.json` 의 `pipeline/chat_classify.py` 해시가 바뀐다. 판정 기준 `engine/fixtures/out/judge/*.json` 은 바뀌지 않는다.
판정 기준이 바뀌었으면 v4 결과가 달라진 것이니 멈추고 `git diff engine/fixtures/out/judge/` 를 본다. 그 밖에 바뀐 파일이 있으면 이 계획이 건드린 소스
(`catalog/viewer.html` 등)를 읽는 기준인지 확인하고 커밋에 넣는다.

- [ ] **Step 3: 엔진과 전체 시험**

```bash
(cd engine && cargo test 2>&1 | tail -5)
.venv/bin/python -m pytest tests/ -q > build/pytest-v6.log 2>&1; tail -5 build/pytest-v6.log
```

Expected: 둘 다 모두 PASS. 실패가 있으면 이름을 적고, 이 계획이 바꾼 것 때문인지 본다.

- [ ] **Step 4: 커밋**

```bash
git add engine/fixtures/out
git commit -m "Engine fixtures: made again from the classifier that also speaks v6 (the engine's judge is v4's as before)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01J1Gfs9p1FzazGWAXvkEspU"
```

---

### Task 7: 사용자가 스튜디오에서 본다

- [ ] **Step 1: 기본 모델 한 줄** — 사용자에게 `.env.local` 의 `ACTING_MODEL` 을 `gemma4-e2b-acting-c2-Q6_K-p4` 로 바꿔 달라고 하거나,
  고쳐도 되는지 승인을 받고 고친다(이 파일은 승인 없이 열지 않는다).
- [ ] **Step 2: 보기** — `./studio.sh --open` 으로 켜고(8092 의 다른 서버는 먼저 끈다) 채팅 탭에서 샘플 대화 몇 개와 한국어·영어·일본어 메시지를
  보낸다. 말풍선 라벨의 몸짓과 실제 연기가 어울리는지, 거른 몸짓(`안 씀`)이 맞게 빠졌는지 사용자가 본다. 어색하다는 것이 나오면 그 메시지와 라벨을
  적어 둔다(둘째 계획의 기준 기록과 tokki-models 의 다음 평가에 쓴다).
