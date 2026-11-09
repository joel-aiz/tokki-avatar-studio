# 모션 만들기 1단계 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모션 탭의 '+' 카드로 들어가는 제작 모드에서, 디자이너가 글(과 레퍼런스 이미지)로 부탁하면 AI가 기존 재료(얼굴 채널·시선·고개·기호·효과·팔·몸짓)로 모션 데이터를 만들고, 스튜디오가 검사·미리보기·저장한다.

**Architecture:** AI는 "편집 층" JSON만 만든다(`pipeline/motion_edit.py`가 형식·검사·모션 조립). 베이스 모션은 원본 트랙 JSON(`pipeline/motion_data.py`)으로 보존하고 편집 층을 그 위에 합친다. AI 호출은 설정에 따라 Claude API 또는 `claude -p`(`pipeline/motion_ai.py`). 저장한 모션은 git에서 빠지는 `user_motions/`에 두고 `catalog_rig.all_motions()`에만 더해 스튜디오에는 보이고 시험·점검·엔진(`motions.ALL`을 직접 씀)에는 들어가지 않는다.

**Tech Stack:** Python 3(스튜디오 서버·파이프라인), `anthropic` Python SDK, Claude Code CLI(`claude -p`), 바닐라 JS(`catalog/studio/*.js`), pytest.

**Spec:** `docs/superpowers/specs/2026-11-09-motion-creator-design.md`

## Global Constraints

- 모든 모션은 `joint_rules.conform`을 거친다. 0프레임과 마지막 프레임은 쉬는 얼굴, `face_span`을 적는다.
- AI가 쓴 코드를 실행하지 않는다. AI 응답은 `EDIT_SCHEMA` JSON으로만 받고 `clean_edit`를 통과해야 쓴다.
- API 키는 환경 변수 `ANTHROPIC_API_KEY`로만 쓴다. 설정 화면에서 받은 키는 `.env.local`(git 제외)의 그 한 줄로만 저장한다. 키를 로그·오류 문구·`build/studio_timing.jsonl`·응답 JSON에 남기지 않는다(화면에는 끝 네 자리만).
- `claude -p`는 `--tools ""`(도구 없음), `--json-schema`, `--output-format json`으로만 부른다. 인자는 리스트로 넘기고 셸을 거치지 않는다.
- 기본 모델 `claude-opus-5-5`(입력 $4.00, 출력 $20.00 / 100만 토큰), `output_config.effort` 기본 `"high"`. 모델·effort·하루 상한은 `.env.local`의 `MOTION_AI_MODEL`, `MOTION_AI_EFFORT`, `MOTION_AI_DAILY_USD`로 바꾼다.
- API 호출에는 `client.beta.messages.create(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default")`를 넣는다(거절 시 서버가 다른 모델로 이어 줌). `stop_reason == "refusal"`이면 오류로 보인다.
- 저장한 모션 이름은 `u_` + `[a-z0-9_]{1,40}`. 기존 모션 이름과 겹치면 안 된다.
- 디자이너 모션은 액팅·채팅 표정(`expressions.py`)과 엔진 묶음에 들어가지 않는다.
- 네트워크 없는 시험: `MOTION_AI=fake`는 `catalog/motion_create_examples.json`의 예시를 돌려준다.
- 화면 글과 오류 문구는 한국어.

## Review Focus

1. **베이스 길이와 다른 편집 층**: 베이스 모션의 프레임 수와 AI가 준 `frames`가 다르면 베이스 길이로 맞추고 고친 내역에 적는다(Task 2 `test_a_base_keeps_its_length`).
2. **첫·마지막 키가 쉬는 얼굴이 아닌 응답**: 빈 포즈로 바꾸고 고친 내역에 적는다(Task 2 `test_the_ends_are_forced_to_rest`).
3. **모르는 채널·기호 이름**: 조용히 버리지 않고 어떤 이름이 틀렸는지 한국어로 알린다(Task 2 `test_unknown_names_are_named`).
4. **키가 없거나 틀린 상태에서 만들기**: 키 값이 들어가지 않은 한국어 오류가 나오고 다른 탭은 그대로 돈다(Task 5 `test_an_auth_error_never_carries_the_key`).
5. **하루 상한에 닿은 뒤의 요청**: API를 부르지 않고 상한에 닿았다고 알린다(Task 5 `test_the_daily_limit_stops_before_calling`).

---

### Task 1: 모션을 JSON으로 왕복

**Files:**
- Create: `pipeline/motion_data.py`
- Test: `tests/test_motion_data.py`

**Interfaces:**
- Produces: `motion_to_data(m: Motion) -> dict`, `motion_from_data(d: dict) -> Motion`, `same_frames(a: Motion, b: Motion, tol=1e-6) -> bool`(모든 트랙을 0..frames 프레임마다 비교).

- [ ] **Step 1: Write the failing test**

```python
def test_every_motion_survives_a_round_trip():
    for name, m in catalog_rig.all_motions().items():
        d = motion_data.motion_to_data(m)
        json.dumps(d)  # plain JSON
        back = motion_data.motion_from_data(json.loads(json.dumps(d)))
        assert back.name == m.name and back.fps == m.fps and back.frames == m.frames and back.face_span == m.face_span
        assert motion_data.same_frames(m, back), name
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_motion_data.py -v` → FAIL(모듈 없음)
- [ ] **Step 3:** 구현. `Track`은 `{"keys": [[frame, value]], "eases": [[x1,y1,x2,y2]]}`, `BoneMotion`은 `translate/rotate/scale` 중 있는 것만, `tints`는 `{role: [color, track]}`. numpy 값은 float/list로.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion data: every motion goes to JSON and back with the same frames`

### Task 2: 편집 층 형식·검사·조립

**Files:**
- Create: `pipeline/motion_edit.py`, `catalog/motion_create_examples.json`
- Test: `tests/test_motion_edit.py`

**Interfaces:**
- Consumes: Task 1의 `motion_to_data`/`motion_from_data`/`same_frames`.
- Produces:
  - `EDIT_SCHEMA: dict` — JSON Schema(`additionalProperties: false`, 숫자 범위 제약 없음). 필드: `frames`(int), `face_span`([on, off]), `keys`([{`frame`, `pose`: {채널|`expr:<이름>`: 값}, `ease`: `"linear"|"in"|"out"|"inout"`}]), `arms`([{`frame`, `upper_L`, `fore_L`, `upper_R`, `fore_R`}]), `marks`([{`name`, `frame`}]), `effects`([{`name`, `from`, `to`}]), `gestures`([{`name`, `frame`}]), `drop`([베이스의 부품·뼈 이름]), `note`(디자이너에게 보일 한 줄).
  - `vocabulary() -> dict` — AI에게 보낼 재료 목록: 채널(`fc.CHANNELS`의 이름·lo·hi·라벨), 표정(`expressions.EXPRESSIONS` 이름·라벨), 기호(`rig_pose.MARK_LABELS`), 효과(`rig_pose.EFFECT_LABELS`), 몸짓(`rig_pose.GESTURES`), 팔 범위(`joint_rules.options()`).
  - `clean_edit(edit: dict, base: Motion | None) -> tuple[dict, list[str]]` — 고친 편집 층과 고친 내역(한국어). 이름이 틀리면 `ValueError`(틀린 이름을 문구에 담음). 값은 채널 lo..hi로, 팔은 `joint_rules` 범위로 자르고 내역에 적는다. `frames` 30..240(베이스가 있으면 베이스 프레임 수). 첫·마지막 키는 빈 포즈로.
  - `build(edit: dict, base: Motion | None, name: str, motion_type: str = "human") -> Motion` — 깨끗한 편집 층을 모션으로.

조립 규칙(구현자가 바꾸지 않는다):
- 포즈: 키 사이를 프레임마다 `rig_model.cubic_bezier_ease`로 보간(`linear` = `LINEAR`, `inout` = `EASE_IN_OUT`, `in` = `(0.42,0,1,1)`, `out` = `(0,0,0.58,1)`)해 프레임별 포즈를 만들고 `fc.pose_motion(poses, bodies=...)`로 모션을 만든다.
- 팔: 프레임별 각도를 `bodies`의 `upperarm_*`/`forearm_*` 회전으로(엔진 `controls.rs`와 같은 부호: `upperarm_L` +, `upperarm_R` −).
- 기호·효과·몸짓: 리깅 탭과 같은 재생 — 기호는 `rig_pose._clip`의 구간을 지정 프레임부터 한 번, 효과는 `rig_pose._fullest` 구간을 `from..to` 동안 반복하고 앞뒤 8프레임에 들어오고 빠짐, 몸짓은 그 모션의 뼈 중 `rig_pose.FACE_BONES`가 아닌 것을 지정 프레임부터 더함.
- 베이스와 합치기: 베이스 트랙에서 `drop`에 든 부품·뼈를 빼고, 편집 모션을 더한다. 뼈: 이동·회전 더하기, 크기 곱하기. 모양 가중치: 더하고 0..1로 자르기. 투명도: 큰 쪽. 색: 양 더하기.
- 끝으로 `joint_rules.conform`, `face_span` = 편집 층의 값.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_examples_build_clean():  # catalog/motion_create_examples.json: 처음부터 2개(배고픔, 끄덕이며 반가움), 베이스 1개(cry + 웃는 입)
    for ex in json.loads(EXAMPLES.read_text())["examples"]:
        base = catalog_rig.all_motions()[ex["base"]] if ex.get("base") else None
        edit, fixes = motion_edit.clean_edit(ex["edit"], base)
        assert fixes == [], ex["id"]
        m = motion_edit.build(edit, base, "u_" + ex["id"])
        assert m.frames == edit["frames"] and m.face_span == tuple(edit["face_span"])

def test_the_ends_are_forced_to_rest():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "keys": [{"frame": 0, "pose": {"smile": 1}}, {"frame": 60, "pose": {"smile": 1}}]}, None)
    assert edit["keys"][0]["pose"] == {} and edit["keys"][-1]["pose"] == {} and len(fixes) == 2

def test_unknown_names_are_named():
    with pytest.raises(ValueError, match="smiel"):
        motion_edit.clean_edit({"frames": 60, "face_span": [8, 50], "keys": [{"frame": 30, "pose": {"smiel": 1}}]}, None)

def test_a_base_keeps_its_length():
    cry = catalog_rig.all_motions()["cry"]
    edit, fixes = motion_edit.clean_edit({"frames": 30, "face_span": [5, 25], "keys": []}, cry)
    assert edit["frames"] == cry.frames and fixes

def test_a_base_keeps_what_is_not_dropped():
    cry = catalog_rig.all_motions()["cry"]
    tears = [p for p in cry.opacity if p.startswith("tear")]
    edit, _ = motion_edit.clean_edit({"frames": cry.frames, "face_span": list(cry.face_span), "drop": ["mouth"],
                                      "keys": [{"frame": 20, "pose": {"smile": 0.8}}]}, cry)
    m = motion_edit.build(edit, cry, "u_sad_smile")
    assert tears and all(p in m.opacity for p in tears)
    assert "smile" in m.morphs["mouth"] and not any(t in m.morphs["mouth"] for t in cry.morphs.get("mouth", {}) if t != "smile")

def test_arms_out_of_range_are_cut_and_said():
    edit, fixes = motion_edit.clean_edit({"frames": 60, "face_span": [8, 50],
                                          "arms": [{"frame": 30, "upper_L": 0, "fore_L": 0, "upper_R": 0, "fore_R": 999}]}, None)
    assert edit["arms"][0]["fore_R"] < 999 and fixes
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_motion_edit.py -v` → FAIL
- [ ] **Step 3:** `motion_edit.py`와 예시 3개를 위 규칙대로 구현. 예시의 값은 기존 모션 크기(Task 3의 범위) 안에서 정한다.
- [ ] **Step 4:** 같은 명령 → PASS. 그리고 `.venv/bin/python -m pytest tests/ -q -k "rig_pose or joint"` → PASS(리깅 탭 회귀 없음)
- [ ] **Step 5:** 커밋 `Motion edit: an edit layer of channels, arms, marks, effects and gestures builds a motion over a base or from rest`

### Task 3: 스타일 범위 검사

**Files:**
- Create: `pipeline/motion_style.py`
- Test: `tests/test_motion_style.py`

**Interfaces:**
- Produces: `style_ranges() -> dict`(`motions.ALL`에서 한 번 계산해 캐시: 뼈별 이동·회전 최대, 프레임 사이 변화 최대, 들어감 `face_span[0]`·돌아옴 `frames - face_span[1]`의 최소), `style_warnings(m: Motion, ranges: dict | None = None) -> list[str]`(한국어 경고).
- 경고 기준: 뼈 이동·회전이 기존 최대의 1.25배 초과, 한 프레임 사이 모양 가중치 변화 > 0.35 또는 투명도 변화 > 50(새로 나타나는 기호 부품 제외: `rig_pose.MARK_CLIPS`의 부품), 들어감·돌아옴이 기존 최소보다 짧음.

- [ ] **Step 1: Write the failing tests**

```python
def test_the_existing_motions_raise_no_warning():
    ranges = motion_style.style_ranges()
    for make in motions.ALL:
        assert motion_style.style_warnings(make(), ranges) == [], make.__name__

def test_a_jump_and_an_oversized_turn_are_warned():
    m = Motion("u_jumpy", 30, 60, face_span=(1, 59))
    m.morphs["mouth"] = {"smile": Track([(0, 0), (30, 0), (31, 1), (60, 0)], [LINEAR] * 3)}
    m.bones["head"] = BoneMotion(rotate=Track([(0, 0), (30, 80), (60, 0)]))
    w = " ".join(motion_style.style_warnings(m))
    assert "급변" in w and "head" in w and "들어감" in w
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_motion_style.py -v` → FAIL
- [ ] **Step 3:** 구현. 기존 모션이 첫 시험을 통과하도록 범위를 기존 모션에서 계산한다(기준값을 손으로 맞추지 않는다).
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion style: a made motion is warned when it moves bigger, faster or quicker in and out than the motions there are`

### Task 4: 저장소 `user_motions/`와 모션 목록

**Files:**
- Create: `pipeline/user_motions.py`
- Modify: `pipeline/catalog_rig.py:120-130`(`all_motions`, `motion_labels`), `tools/studio_server.py`(`get_store_info`의 캐시 기준), `.gitignore`
- Test: `tests/test_user_motions.py`, `tests/test_studio_server.py`

**Interfaces:**
- Consumes: Task 1 `motion_to_data`/`motion_from_data`.
- Produces: `USER_MOTIONS_DIR`(`AVATAR_USER_MOTIONS_DIR` 또는 `ROOT/"user_motions"`), `save(name, label, kind, motion, edit, request, base) -> dict`, `load_all() -> dict[str, Motion]`, `labels() -> dict[str, tuple[str, str]]`, `delete(name) -> None`, `export(name) -> dict`, `import_(data: dict) -> str`(같은 이름이면 `_2`, `_3`… 붙여 새 이름), `dir_mtime() -> float`. 파일은 모션 하나당 `<name>.json`: `{"name","label","kind","motion","edit","request","base","created"}`. `kind`는 `"동작"|"감정"`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_saved_motion_is_listed_in_the_studio_but_not_in_motions_all(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    m = motion_edit.build(*example_edit("hungry"), "u_hungry")
    user_motions.save("u_hungry", "배고픔", "감정", m, {}, "허기져서…", None)
    assert "u_hungry" in catalog_rig.all_motions() and catalog_rig.motion_labels()["u_hungry"] == ("감정", "배고픔")
    assert "u_hungry" not in {make().name for make in motions.ALL}

def test_names_are_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    for bad in ("cry", "u_", "u_Bad", "../x", "u_" + "a" * 41):
        with pytest.raises(ValueError):
            user_motions.save(bad, "x", "동작", motion_edit.build(*example_edit("hungry"), "x"), {}, "", None)

def test_an_import_never_overwrites(tmp_path, monkeypatch):
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path)
    user_motions.save("u_hungry", "배고픔", "감정", motion_edit.build(*example_edit("hungry"), "u_hungry"), {}, "", None)
    assert user_motions.import_(user_motions.export("u_hungry")) == "u_hungry_2"
```

`tests/test_studio_server.py`에 더함: `test_store_info_is_made_again_after_a_user_motion_is_saved` — `dir_mtime`이 바뀌면 `get_store_info`가 다시 계산한다(기존 `test_get_store_info_caches_until_pipeline_mtime_changes`와 같은 방식으로 `run`·`mtime_fn`을 가짜로).

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_user_motions.py tests/test_studio_server.py -v` → FAIL
- [ ] **Step 3:** 구현. `all_motions()` = 코드 모션 + `user_motions.load_all()`. 캐시 기준은 `(pipeline_mtime(), user_motions.dir_mtime())`. `.gitignore`에 `user_motions/`.
- [ ] **Step 4:** 같은 명령 → PASS, 그리고 `.venv/bin/python -m pytest tests/ -q` 전체 → PASS(디자이너 모션이 없는 상태에서 아무것도 바뀌지 않음)
- [ ] **Step 5:** 커밋 `User motions: a motion made in the studio is kept on this Mac only and listed in the motion tab`

### Task 5: 설정과 AI 호출

**Files:**
- Create: `pipeline/local_settings.py`, `pipeline/motion_ai.py`
- Modify: `requirements.txt`(`anthropic`)
- Test: `tests/test_local_settings.py`, `tests/test_motion_ai.py`

**Interfaces:**
- Consumes: Task 2 `EDIT_SCHEMA`, `vocabulary()`, 예시 파일.
- Produces:
  - `local_settings.ENV_FILE`(`ROOT/".env.local"`, 시험에서 바꿈), `read_env(path) -> dict`, `write_env_value(path, key, value) -> None`(그 키의 줄만 바꾸거나 끝에 더함, 다른 줄·주석·순서 유지), `ai_settings() -> dict`: `{"mode": "api"|"claude-code"|"fake", "keySet": bool, "keyTail": str|None, "claudeFound": bool, "model": str, "effort": str, "dailyUsd": float, "spentTodayUsd": float}`.
  - `motion_ai.build_messages(request: str, base: Motion | None, image: dict | None) -> tuple[str, list]`(시스템 글, 사용자 내용 블록). 시스템 글에 넣을 것: 스타일 유지 원칙과 확장 원칙(설계 문서 「핵심은 스타일 유지다」 문단의 뜻), 모션 규칙(시작·끝 쉬는 얼굴, 들어감·유지·돌아옴, 한 프레임에 튀지 않음, 팔은 팔꿈치로, 그래픽은 기존 기호만), `vocabulary()`, 기존 모션 목록(이름·라벨·길이·`face_span`), 예시 3개. 베이스가 있으면 사용자 내용에 베이스의 이름·길이·`face_span`·움직이는 부품·뼈 목록(트랙별 최소·최대값)을 20 KB 안에서.
  - `motion_ai.generate(request: str, base: Motion | None, image: dict | None) -> dict`: `{"edit": dict, "usage": {"inputTokens", "outputTokens", "costUsd"}, "mode": str}`. 실패는 `MotionAIError(한국어 문구)`.
  - 사용 기록: `build/motion_ai_usage.jsonl`(날짜·모드·토큰·비용). `spent_today() -> float`.
- 이미지: `{"mediaType": "image/png"|"image/jpeg"|"image/webp"|"image/gif", "data": base64}`, 5 MB 이하. API 방식은 이미지 블록으로. Claude Code 방식은 Step 3에서 먼저 확인하고, 안 되면 `MotionAIError("Claude Code 연결에서는 레퍼런스 이미지를 아직 쓸 수 없습니다")`.

- [ ] **Step 1: Write the failing tests**

```python
def test_writing_the_key_keeps_the_other_lines(tmp_path):
    env = tmp_path / ".env.local"
    env.write_text("# mine\nACTING_MODEL=a.gguf\nANTHROPIC_API_KEY=old\n")
    local_settings.write_env_value(env, "ANTHROPIC_API_KEY", "sk-ant-new-1234")
    assert env.read_text() == "# mine\nACTING_MODEL=a.gguf\nANTHROPIC_API_KEY=sk-ant-new-1234\n"

def test_the_settings_show_only_the_keys_tail(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    s = local_settings.ai_settings()
    assert s["keySet"] and s["keyTail"] == "abcd" and "secret" not in json.dumps(s)

def test_the_api_request(monkeypatch):  # 가짜 client: 받은 인자를 기록하고 예시 edit를 담은 응답을 돌려준다
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    out = motion_ai.generate("배고파하는 모션", None, {"mediaType": "image/png", "data": PNG_B64})
    kw = calls[0]
    assert kw["model"] == "claude-opus-5-5" and kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["effort"] == "high" and kw["fallbacks"] == "default"
    assert any(b["type"] == "image" for b in kw["messages"][0]["content"])
    u = out["usage"]
    assert u["costUsd"] == pytest.approx(u["inputTokens"] * 4e-6 + u["outputTokens"] * 20e-6)

def test_the_claude_code_call(monkeypatch):  # subprocess.run 가짜: argv 기록
    argv = fake_claude(monkeypatch, edit=example("hungry"))
    motion_ai.generate("배고파하는 모션", None, None)
    assert argv[0][:2] == ["claude", "-p"] and "--json-schema" in argv[0] and "--output-format" in argv[0]
    assert argv[0][argv[0].index("--tools") + 1] == ""

def test_an_auth_error_never_carries_the_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-abcd")
    fake_anthropic(monkeypatch, raise_auth=True)
    with pytest.raises(motion_ai.MotionAIError) as e:
        motion_ai.generate("x", None, None)
    assert "sk-ant" not in str(e.value) and "abcd" not in str(e.value)

def test_the_daily_limit_stops_before_calling(monkeypatch, tmp_path):
    calls = fake_anthropic(monkeypatch, edit=example("hungry"))
    monkeypatch.setenv("MOTION_AI_DAILY_USD", "1")
    usage_log(tmp_path, today_usd=1.2, monkeypatch=monkeypatch)
    with pytest.raises(motion_ai.MotionAIError, match="상한"):
        motion_ai.generate("x", None, None)
    assert calls == []
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_local_settings.py tests/test_motion_ai.py -v` → FAIL
- [ ] **Step 3:** `claude -p`의 실제 JSON 출력 모양을 먼저 확인한다: `claude -p "say ok" --output-format json --json-schema '{"type":"object","properties":{"ok":{"type":"boolean"}},"required":["ok"],"additionalProperties":false}' --tools ""` 를 한 번 돌려 구조화 결과·사용량이 담기는 필드 이름을 적고, 이미지 전달(`--input-format stream-json`)을 같은 방식으로 한 번 확인한다. 그 결과대로 구현한다. API 방식은 `anthropic.Anthropic()`(키는 환경 변수), 오류는 `AuthenticationError` → "API 키가 맞지 않습니다", `RateLimitError` → "요청이 많아 잠시 뒤에 다시", `APIStatusError`/`APIConnectionError` → 상태만 담은 문구.
- [ ] **Step 4:** 같은 명령 → PASS
- [ ] **Step 5:** 커밋 `Motion AI: the studio asks Claude for a motion through the API or the Claude Code on this Mac, with the key kept in .env.local`

### Task 6: 서버 — 설정, 만들기 작업, 미리보기, 저장

**Files:**
- Modify: `tools/studio_server.py`
- Test: `tests/test_studio_server.py`

**Interfaces:**
- Consumes: Task 2·3·4·5 전부.
- Produces(엔드포인트):
  - `GET /api/motion-ai/settings` → `ai_settings()`. `POST /api/motion-ai/settings` `{mode, apiKey?, model?, effort?, dailyUsd?}` → `.env.local`에 쓰고 `os.environ`에도 반영, 새 `ai_settings()`.
  - `POST /api/motion-create` `{request, base?, image?}` → 작업(`action: "create"`)을 만들어 `summary(job)`(202). 작업은 `generate` → `clean_edit` → `build` → `style_warnings` 후 `job["result"] = {"draftId", "edit", "fixes", "warnings", "usage", "note"}`. 시안은 `build/motion_drafts/<draftId>.json`(최근 50개만 남김).
  - `POST /api/motion-create/preview` `{draftId, selection}` → `rig_pose_play`와 같은 방식(`ensure_items`, `ensure_arm_fragments`, `catalog_rig.live_compose`)으로 `{"lottie", "frames"}`.
  - `POST /api/user-motions` `{action: "save", draftId, name, label, kind}` | `{action: "delete", name}` | `{action: "import", data}`, `GET /api/user-motions/<name>/export`.
  - 작업 로그·타이밍 기록에는 요청 글을 80자까지만 남기고 키는 넣지 않는다.

- [ ] **Step 1: Write the failing tests** (`MOTION_AI=fake`, `AVATAR_USER_MOTIONS_DIR`=tmp)

```python
def test_a_motion_is_made_saved_and_listed(server):   # server: 기존 시험 방식의 임시 서버 픽스처
    job = server.post("/api/motion-create", {"request": "배고파하는 모션"})
    done = server.wait(job["id"])
    assert done["state"] == "done" and done["result"]["warnings"] == []
    server.post("/api/user-motions", {"action": "save", "draftId": done["result"]["draftId"],
                                      "name": "u_hungry", "label": "배고픔", "kind": "감정"})
    assert "u_hungry" in server.get("/api/manifest")["motions"]

def test_the_settings_never_send_the_key_back(server, tmp_path):
    out = server.post("/api/motion-ai/settings", {"mode": "api", "apiKey": "sk-ant-secret-wxyz"})
    assert out["keyTail"] == "wxyz" and "secret" not in json.dumps(out)
    assert "sk-ant-secret-wxyz" not in (ROOT / "build" / "studio_timing.jsonl").read_text(errors="ignore")

def test_a_bad_request_is_refused(server):
    for body in ({"request": ""}, {"request": "x", "base": "nope"}, {"request": "x", "image": {"mediaType": "image/bmp", "data": ""}}):
        assert server.post("/api/motion-create", body, expect=400)
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_studio_server.py -v -k "motion or settings"` → FAIL
- [ ] **Step 3:** 구현. 작업은 기존 `worker`의 분기에 `create`를 더한다.
- [ ] **Step 4:** 같은 명령 → PASS, `.venv/bin/python -m pytest tests/ -q` 전체 → PASS
- [ ] **Step 5:** 커밋 `Studio server: a motion is made as a job, previewed on the avatar and saved, and the AI connection is set from the studio`

### Task 7: 화면 — '+' 카드, 제작 모드, 설정 메뉴

**Files:**
- Create: `catalog/studio/create.js`(제작 모드), `catalog/studio/settings.js`(설정 메뉴)
- Modify: `catalog/studio/motion.js`(`renderMotionCards`: 맨 앞에 '+' 카드, 필터와 상관없이), `catalog/viewer.html`(제작 모드 패널, 설정 버튼·대화상자, 스크립트), `catalog/studio/main.js`(필요하면 연결)
- Test: `tests/test_viewer.py`(정적 검사)

화면 규칙:
- 제작 모드: 위 「← 모션 목록」·「새 모션 만들기」. 왼쪽: 베이스(「선택 안 함(처음부터)」 + 모션 목록), 요청 글, 「＋ 이미지」(Claude Code 연결이고 이미지를 못 쓰면 막고 이유를 마우스 올림 글로), 「만들기」, "요청 글과 이미지는 Anthropic으로 보내집니다" 한 줄. 가운데: 큰 미리보기(재생·반복·속도, 모션 탭 플레이어와 같은 조작). 오른쪽: 이력 v1, v2…(시안마다 고친 내역·경고·사용량·`note`), 「이 모션으로 저장」(이름·라벨·종류를 묻는 `askText` 대화상자), 「v1로 되돌리기」.
- 만드는 동안 「만들기」를 막고 진행을 보인다(작업 목록과 같은 표시). 다른 탭은 그대로 쓸 수 있다.
- 설정 메뉴: 연결 방식(API 키 / Claude Code), API 키 입력(저장 후 `…abcd`만 보임), 모델, 하루 상한과 오늘 쓴 금액. Claude Code는 `claudeFound`가 거짓이면 고를 수 없다.
- 모션 목록에서 디자이너 모션 카드에는 「내보내기」·「삭제」를 「관리」 모드에서 보이고, 필터 줄에 「가져오기」 버튼.

- [ ] **Step 1: Write the failing test**

```python
def test_the_motion_tab_has_the_create_card_and_the_settings():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    js = (ROOT / "catalog" / "studio" / "motion.js").read_text()
    assert 'id="panel-create"' in html and 'id="btn-settings"' in html and "studio/create.js" in html
    assert "new-motion" in js  # '+' 카드의 클래스
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_viewer.py -v -k create_card` → FAIL
- [ ] **Step 3:** 구현.
- [ ] **Step 4:** 같은 명령 → PASS. 그리고 `./studio.sh --open`으로 켜서 사용자가 확인: '+' 카드가 기본 대기 앞에 있음, 설정에서 Claude Code 고르기, 처음부터 "허기져서 배고파하는 모션…"과 베이스 「슬픔」 + "눈은 울고 입은 웃는…"을 만들어 미리보기·이력·저장·목록에 카드 생김, 모션 탭 「점검」 통과, 내보내기·가져오기.
- [ ] **Step 5:** 커밋 `Studio: a + card before the idle opens the motion maker, and a settings menu picks the API key or the Claude Code on this Mac`

### Task 8: 문서

**Files:**
- Create: `docs/motion-creator.md`
- Modify: `CLAUDE.md`(「모션 만들기」 절: 이 문서를 먼저 읽을 것, 디자이너 모션은 `motions.ALL`이 아니라 `user_motions/`, 키 규칙)

- [ ] **Step 1:** 문서: 디자이너 사용법(설정, 만들기, 저장, 내보내기·가져오기), 편집 층 형식과 조립 규칙, 스타일 검사 기준, 연결 방식 두 가지와 차이, 키 보관, 하루 상한, 알려진 한계(새 그래픽은 2단계).
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/ -q` → PASS
- [ ] **Step 3:** 커밋 `Docs: making a motion in the studio, for designers and for whoever changes it`
