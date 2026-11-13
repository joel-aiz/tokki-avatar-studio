# 지시서: 부위별 줄 · 단계표 · 만들 수 없는 항목 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지시서가 요청 · 베이스 · 기호 · 고칠 범위에 맞는 항목만(개요 · 부위별 줄의 선택지 칩 · 새 그림 · 단계표 · 길이 · 반복 · 추가 지시) 보이고, 만들 수 없는 요구는 아래에 목록과 체크박스로 보인다.

**Architecture:** 서버의 `pipeline/motion_brief.py`가 선택지 표(`ROWS`, `CHOICES`)와 새 지시서 모양을 한 곳에 둔다. `clean_brief`가 줄 · 단계를 정리하고 고칠 부위(`parts`) · 새 그림의 보이는 때(`from`/`to`) · 부위의 움직이는 때(`brief_bars`)를 계산한다. 단계표가 타이밍 막대(`timeline`)를 대신한다. AI(`pipeline/motion_ai.py`)는 새 스키마로 지시서를 채우고, 만들기는 `brief_text`로 그것을 듣는다. 화면(`catalog/studio/brief.js`)은 서버가 준 선택지 표로 카드를 그린다.

**Tech Stack:** Python 3(pytest), 브라우저 JS(전역 스크립트), node 시나리오(`tests/viewer_create_logic.js` → `tests/test_motion_create_page.py`), puppeteer(`tests/test_viewer.py`).

**Spec:** `docs/superpowers/specs/2026-11-13-brief-sections-design.md`

## Global Constraints

- 작업은 main에서 한다(브랜치 · 작업 폴더를 만들지 않는다). 푸시하지 않는다.
- 파일 읽기 · 수정 · 생성은 Read/Edit/Write 도구로 한다(셸의 cat · sed · 리다이렉트로 파일을 고치지 않는다).
- 화면 글은 한국어. 코드 · 식별자 · 주석은 영어(이 저장소의 주석 문체).
- 커밋 제목은 바뀐 동작을 영어 문장으로. 커밋 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` 줄.
- AI가 쓴 글(동작 · 단계 글 · 만들 수 없는 항목 · 메모)은 화면에서 `esc`로만 들어간다. 만들기의 AI 글에는 `json.dumps`로 따옴표 안에만 넣는다(`brief_text`의 지금 규칙).
- `clean_brief`의 규칙은 지금과 같다: 형식이 틀린 값과 모르는 이름(줄 · 선택지 · 대상 · 감정)은 거절(ValueError, 한국어), 나머지는 맞추고 「고친 곳」에 적는다.
- 시험은 `user_motions/`를 보지 않는다(`tests/conftest.py`가 빈 폴더로 둔다).
- 지시서 상한: 단계 `MAX_STEPS = 8`, 단계 이름 `STEP_NAME_MAX = 20`자, 단계 칸 글 `DOES_MAX = 80`자, 동작 `ACTION_MAX = 80`자, 추가 지시 `EXTRA_MAX = 300`자, 만들 수 없는 항목 `IMPOSSIBLE_MAX = 6`개(각 글 `ASK_MAX = 80`자), 반복 `REPEAT_MAX = 8`.
- 화면 문구(그대로 쓴다):
  - 체크박스: `이 항목은 빼고 만들기`
  - 막힘(만들 수 없는 항목, 체크 꺼짐): `만들 수 없는 항목을 빼고 만들려면 위의 체크를 켜 주세요`
  - 막힘(만들 항목 없음): `만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요`
  - 막힘(그림의 보이는 단계 없음): `새 그림 {이름}: 보이는 단계가 없습니다`
  - 서버 400(체크 없이 보냄): `만들 수 없는 항목이 있습니다. 「이 항목은 빼고 만들기」를 켜 주세요`
  - 서버 400(만들 항목 없음): 위 「만들 항목 없음」과 같은 글
  - 서버 400(옛 지시서): `지시서 형식이 바뀌었습니다. 지시서를 다시 만들어 주세요`

## 정한 것 (계획 단계의 판단)

- **옛 지시서는 변환하지 않는다.** 설계는 옛 `timeline` 지시서를 단계로 바꾸라고 했지만 빌더가 단순하게 해도 된다고 열어 두었다. 화면의 시안 이력은 페이지 메모리에만 있어서 새 서버 뒤로 옛 지시서가 화면에서 올 일은 낡은 페이지뿐이다. `clean_brief`는 `steps` 없이 `timeline`이 있으면 위 「옛 지시서」 문구로 거절한다. 이어서 고치기의 AI 질문(`build_brief_messages`의 `previous_brief`)은 시안의 옛 지시서를 참고 글로 그대로 넘긴다(정리하지 않음).
- **선택지 경고는 베이스가 없을 때만 낸다.** 베이스가 원래 하던 것(화남의 찌푸림)을 칩으로 고르면 AI가 다시 키를 넣지 않아 편집 층만 보면 거짓 경고가 난다. 베이스가 있으면 선택지 경고를 내지 않는다(문서에 한계로 적는다).
- **선택지 표는 서버가 화면에 준다.** `POST /api/motion-create/face`의 응답에 `"choices"`를 더한다(이미 기호 목록을 여기서 준다).

## Review Focus

1. 고칠 범위가 일부(예: 몸만)인데 AI가 범위 밖 줄(눈)을 냄 → 그 줄은 빠지고 「고친 곳」에 적힘, 카드에 눈 줄 없음. (Task 1 시험)
2. 단계 경계가 뒤엉킨 지시서(겹침 · 빈틈 · 0이 아닌 시작 · 길이보다 긴 끝 · 길이 0인 단계) → 0부터 끝까지 이어진 단계로 정리, 길이 0은 빠짐. (Task 1 시험)
3. 칩이 모두 꺼지고 새 그림도 없는 지시서를 화면을 거치지 않고 보냄 → 400(돈이 들기 전). (Task 3 시험)
4. 디자이너가 그림의 단계 칸을 모두 지움 → 카드가 「이대로 만들기」를 막고, 서버에 가도 모든 단계 「보임」으로 채워짐. (Task 1 · Task 4 시험)
5. 만들 수 없는 항목의 글에 HTML(`<img onerror>`)이 들어 있음 → 카드는 글자로만 보임. (Task 4 시험)

---

### Task 1: 지시서의 새 모양과 정리 (`motion_brief`)

**Files:**
- Modify: `pipeline/motion_brief.py` (모듈 문서, `KEYS`, `_schema`, `clean_brief`, `_timeline` 제거, `ensure_mark_in_brief`, `area_brief`, 새 함수들)
- Test: `tests/test_motion_brief.py`

**Interfaces:**
- Produces:
  - `ROWS: tuple[str, ...] = ("head", "body", "arm_L", "arm_R", "eyes", "brows", "mouth", "cheeks", "accents")` — 줄 id. `accents`는 「곁들임」.
  - `ROW_LABELS: dict[str, str]` — `{"head": "고개", "body": "몸", "arm_L": "왼팔", "arm_R": "오른팔", "eyes": "눈", "brows": "눈썹", "mouth": "입", "cheeks": "볼", "accents": "곁들임"}`
  - `CHOICES: dict[str, dict[str, dict]]` — `{row: {choice_id: {"label": str, "uses": tuple}}}`. `uses`의 원소: `("channel", name, sign)`(sign 1 · −1 · 0=어느 쪽이든), `("gesture", name)`, `("effect", name)`, `("arm", key, sign)`(`key`는 `fore_L`/`fore_R`), `("mark", clip)`. 값은 아래 표.
  - `gesture_parts(name: str) -> tuple[str, ...]` — 몸짓 클립(`motion_edit._gesture(name)`)의 트랙이 가는 부위(`motion_parts.part_of_track`, None 빼고), `motion_parts.FIXED` 순서. `functools.cache`.
  - `choice_parts(row: str, choice: str) -> tuple[str, ...]` — 칩 하나가 움직이는 부위: 몸짓이면 `gesture_parts`, `("mark", clip)`이면 `mark:<clip>`, 그 밖은 `(row,)`.
  - `page_choices() -> dict` — `{"rows": [{"id", "label", "choices": [{"id", "label", "also": [부위 이름표, ...]}]}], "feelings": [{"id", "label"}]}`. `also`는 `choice_parts`에서 줄 자신을 뺀 부위의 `motion_parts.label`. 감정은 `motion_edit.FEELINGS`.
  - `clean_brief(brief, base, scope=None) -> (brief, fixes)` — 새 모양(아래). `scope`: 디자이너가 고른 부위 목록(없거나 `[]`면 제한 없음).
  - `brief_bars(brief) -> list[{"target", "from", "to"}]` — 칩이 있는 줄 가운데 `motion_parts.FIXED`인 것마다, 그 줄의 칸 글이 있는 단계들의 처음~끝. 칸 글이 없으면 막대 없음.
  - `makeable(brief) -> bool` — 칩이 하나라도 있는 줄이 있거나 새 그림이 있음.
  - `OLD_BRIEF = "지시서 형식이 바뀌었습니다. 지시서를 다시 만들어 주세요"`
- 정리된 지시서 모양:
  ```
  {"parts": [...],            # 계산값: 칩이 있는 줄의 choice_parts 합 + "graphic:<이름>" 각각, FIXED · mark: · graphic: 순서, 중복 없음
   "frames": int,
   "action": str, "feeling": str | None,
   "rows": {row: [choice_id, ...]},     # 나온 줄만, ROWS 순서. [] 줄 = 「안 바꿈」(parts에 안 들어감)
   "graphics": [... 지금 모양, "from"/"to"는 단계에서 계산 ...],
   "steps": [{"name": str, "from": int, "to": int, "ease": "smooth" | "snap", "does": {target: str}}],
   "repeat": int | None, "extra": str, "impossible": [{"asked": str, "why": str}], "note": str}
  ```
  `does`의 대상은 나온 줄 id와 `graphic:<이름>`. 빈 글은 `does`에 두지 않는다.

선택지 표(`CHOICES`, 이 id와 이름표를 그대로):

| 줄 | id: 이름표 → uses |
|---|---|
| head | `nod`: 끄덕 → channel head_nod 0 · `tilt`: 갸웃 → channel head_tilt 0 · `turn`: 돌림 → channel head_turn 0 · `lift`: 들기 → channel head_pitch −1 · `lower`: 숙이기 → channel head_pitch 1 · `look_side`: 시선 옆 → channel gaze_x 0 · `look_vertical`: 시선 위아래 → channel gaze_y 0 · `g_nod`: 몸짓 끄덕 → gesture nod · `g_shake`: 도리도리 → gesture shake · `g_look_around`: 두리번 → gesture look_around |
| body | `g_hop`: 깡충 → gesture hop · `g_celebrate`: 축하 → gesture celebrate · `g_sway`: 살랑살랑 → gesture sway |
| arm_L | `raise`: 바깥으로 들기 → arm fore_L 1 · `fold`: 몸 앞으로 접기 → arm fore_L −1 |
| arm_R | `raise`: 바깥으로 들기 → arm fore_R −1 · `fold`: 몸 앞으로 접기 → arm fore_R 1 · `g_wave`: 손 흔들기 → gesture wave |
| eyes | `wide`: 크게 뜸 → eyes_wide · `smile`: 웃는 눈 → eye_smile · `blink`: 깜빡임 → blink · `wink`: 윙크 → wink · `squint`: 가늘게 → squint_L, squint_R · `heavy`: 졸린 눈 → lid_heavy · `angry`: 화난 눈 → lid_angry · `sad`: 슬픈 눈 → lid_sad · `teary`: 그렁그렁 → teary · `e_heart_eyes`: 하트 눈 · `e_spiral_eyes`: 나선 눈 · `e_welling`: 눈물 고임 · `e_tears`: 눈물 흘림 · `e_dark_circles`: 다크서클 · `e_fear_shade`: 무서움 그림자 · `e_fear_lines`: 무서움 선 (e_*는 effect, 이름은 `e_` 뒤) |
| brows | `raise`: 올림 → brow_raise · `low`: 내림 → brow_low · `angry`: 화남 → brow_angry · `sad`: 슬픔 → brow_sad · `quirk`: 한쪽 올림 → brow_quirk |
| mouth | `smile`: 웃음 → smile · `open`: 크게 벌림 → mouth_open · `oh`: 오 → mouth_oh · `pout`: 삐죽 → pout · `tongue`: 혀 → tongue_out · `press`: 꾹 다묾 → press_lips · `sad`: 시무룩 → mouth_sad, frown · `smirk`: 히죽 → smirk · `grimace`: 이 악묾 → grimace · `e_drool`: 침 → effect drool |
| cheeks | `blush`: 홍조 → blush · `flush`: 붉어짐 → flush_red · `raise`: 볼 올림 → cheek_raise |
| accents | `sweat`: 관자놀이 땀 · `sigh`: 입김 · `heartbeat`: 가슴 두근 · `wink_star`: 윙크 별 (각각 mark 그 클립) |

(채널의 sign을 적지 않은 것은 1. 모듈을 불러올 때 모든 채널 · 몸짓 · 효과 · 클립 이름이 `motion_edit.CHANNELS` · `rig_pose.GESTURES` · `rig_pose.EFFECTS` · `rig_pose.MARK_CLIPS`에 있는지 assert한다.)

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_motion_brief.py`. 지금 `timeline`을 쓰는 시험은 새 모양으로 고치고, 아래를 더한다)

```python
def test_choices_name_the_materials_there_are_and_gestures_move_their_parts():
    assert motion_brief.ROWS[-1] == "accents" and set(motion_brief.CHOICES) == set(motion_brief.ROWS)
    assert motion_brief.choice_parts("body", "g_hop") == motion_brief.gesture_parts("hop")
    assert "body" in motion_brief.gesture_parts("hop") and len(motion_brief.gesture_parts("hop")) > 1
    assert motion_brief.choice_parts("mouth", "smile") == ("mouth",)
    assert motion_brief.choice_parts("accents", "sweat") == ("mark:sweat",)
    page = motion_brief.page_choices()
    hop = next(c for r in page["rows"] if r["id"] == "body" for c in r["choices"] if c["id"] == "g_hop")
    assert hop["label"] == "깡충" and "몸" not in hop["also"] and hop["also"], hop
    assert {f["id"] for f in page["feelings"]} == set(motion_edit.FEELINGS)

def test_a_brief_s_parts_are_its_rows_with_chips_and_its_graphics():
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "eyes": [], "mouth": ["smile"]}), None)
    assert "mouth" in b["parts"] and "eyes" not in b["parts"] and b["parts"][-1] == "graphic:flame"
    assert set(motion_brief.gesture_parts("hop")) <= set(b["parts"])
    assert list(b["rows"]) == ["body", "eyes", "mouth"]  # (ROWS order, the empty row kept: 「안 바꿈」)

def test_rows_outside_the_designer_s_scope_are_left_out_and_said():
    b, fixes = motion_brief.clean_brief(brief_of(rows={"body": ["g_hop"], "eyes": ["wide"]}), None, scope=["body"])
    assert list(b["rows"]) == ["body"] and any("눈" in f and "고칠 범위" in f for f in fixes), fixes

def test_steps_run_from_zero_to_the_end_without_gaps_or_overlaps():
    steps = [{"name": "b", "from": 40, "to": 70, "ease": "snap", "does": {}},
             {"name": "a", "from": 5, "to": 45, "ease": "smooth", "does": {}},
             {"name": "z", "from": 70, "to": 70, "ease": "smooth", "does": {}}]
    b, fixes = motion_brief.clean_brief(brief_of(steps=steps, frames=60), None)
    assert [(s["name"], s["from"], s["to"]) for s in b["steps"]] == [("a", 0, 45), ("b", 45, 60)], b["steps"]
    assert fixes  # (said)

def test_a_graphic_is_shown_in_the_steps_its_cell_has_words_in():
    steps = [{"name": "a", "from": 0, "to": 20, "ease": "smooth", "does": {}},
             {"name": "b", "from": 20, "to": 50, "ease": "snap", "does": {"graphic:flame": "솟음"}},
             {"name": "c", "from": 50, "to": 60, "ease": "smooth", "does": {}}]
    b, _ = motion_brief.clean_brief(brief_of(steps=steps, frames=60), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (20, 50)

def test_a_graphic_with_no_step_is_shown_through_all_of_them_and_said():
    b, fixes = motion_brief.clean_brief(brief_of(steps=[{"name": "a", "from": 0, "to": 60, "ease": "smooth", "does": {}}]), None)
    assert (b["graphics"][0]["from"], b["graphics"][0]["to"]) == (0, 60)
    assert b["steps"][0]["does"]["graphic:flame"] == "보임" and any("보이는 단계" in f for f in fixes)

def test_the_bars_of_a_brief_are_its_rows_steps():
    steps = [{"name": "a", "from": 0, "to": 10, "ease": "smooth", "does": {"mouth": "웃음 들어옴"}},
             {"name": "b", "from": 10, "to": 60, "ease": "smooth", "does": {"graphic:flame": "보임"}}]
    b, _ = motion_brief.clean_brief(brief_of(rows={"mouth": ["smile"]}, steps=steps, frames=60), None)
    assert motion_brief.brief_bars(b) == [{"target": "mouth", "from": 0, "to": 10}]

def test_unknown_rows_choices_targets_and_feelings_are_refused():
    for bad in ({"rows": {"legs": ["kick"]}}, {"rows": {"mouth": ["laugh_hard"]}}, {"feeling": "sleepyish"},
                {"steps": [{"name": "a", "from": 0, "to": 60, "ease": "fast", "does": {}}]}):
        with pytest.raises(ValueError):
            motion_brief.clean_brief({**brief_of(), **bad}, None)

def test_an_old_brief_with_a_timeline_is_refused():
    with pytest.raises(ValueError, match="지시서 형식이 바뀌었습니다"):
        motion_brief.clean_brief({"parts": [], "frames": 60, "graphics": [], "timeline": [], "note": ""}, None)

def test_the_ai_s_list_form_and_the_screen_s_dict_form_are_one_brief():
    as_lists = {**brief_of(), "rows": [{"row": "mouth", "choices": ["smile"]}], "feeling": "", "repeat": 0,
                "steps": [{"name": "a", "from": 0, "to": 60, "ease": "smooth",
                           "does": [{"target": "mouth", "text": "웃음"}, {"target": "graphic:flame", "text": "보임"}]}]}
    a, _ = motion_brief.clean_brief(as_lists, None)
    assert a["rows"] == {"mouth": ["smile"]} and a["feeling"] is None and a["repeat"] is None
    assert a["steps"][0]["does"] == {"mouth": "웃음", "graphic:flame": "보임"}
    assert motion_brief.clean_brief(a, None)[0] == a  # (cleaned again: the same)

def test_a_brief_is_makeable_with_a_chip_or_a_graphic():
    assert motion_brief.makeable(motion_brief.clean_brief(brief_of(), None)[0])  # (its flame)
    none = motion_brief.clean_brief({**brief_of(graphics=[]), "rows": {"mouth": []}}, None)[0]
    assert not motion_brief.makeable(none)

def test_the_texts_and_lists_of_a_brief_are_cut_to_their_limits():
    long = {**brief_of(), "action": "가" * 200, "extra": "나" * 400, "repeat": 30,
            "impossible": [{"asked": "다" * 100, "why": "라"}] * 9}
    b, fixes = motion_brief.clean_brief(long, None)
    assert len(b["action"]) == 80 and len(b["extra"]) == 300 and b["repeat"] == 8 and len(b["impossible"]) == 6
    assert len(b["impossible"][0]["asked"]) == 80 and fixes
```

`brief_of(**over)`는 이 시험 파일에 새로 두는 도우미다: 베이스 없음 60프레임, `action` "불꽃", `feeling` None, `rows` `{}`, 그림 `flame` 하나(지금 시험의 효과 그림, `from`/`to` 없이), 단계 하나 `{"name": "전체", "from": 0, "to": 60, "ease": "smooth", "does": {"graphic:flame": "보임"}}`, `repeat` None, `extra` "", `impossible` [], `note` ""에 `over`를 덮은 dict.

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_brief.py -q`
Expected: FAIL (`ROWS` 없음, 옛 키)

- [ ] **Step 3: 구현한다** (`pipeline/motion_brief.py`)

`_schema()`는 AI가 채우는 목록 모양으로 바꾼다: `frames`, `action`, `feeling`(`""`=없음, enum은 `""` + 감정 id), `rows`(`[{"row": enum ROWS, "choices": [string]}]`), `graphics`(지금 그림에서 `from`/`to`를 뺀 것), `steps`(`[{"name", "from", "to", "ease": enum, "does": [{"target", "text"}]}]`), `repeat`(정수, 0=없음), `extra`, `impossible`(`[{"asked", "why"}]`), `note`. `parts`는 스키마에 없다(계산값). `clean_brief`는 목록 모양과 dict 모양을 둘 다 받고, 들어온 `parts`와 그림의 `from`/`to`는 읽지 않는다. 감정은 얼굴 줄(eyes · brows · mouth · cheeks 가운데 칩이 있는 줄)이 없으면 `None`으로 두고 적는다. `ensure_mark_in_brief`는 그림을 더할 때 모든 단계의 칸에 「보임」을 채우고, 그림을 빼서 자리를 낼 때 그 그림의 칸도 지운다. `parts`는 다시 계산한다. `area_brief`는 `apply_brief`가 읽는 `frames`와 `graphics`만 의미가 있다: 새 키는 빈 값으로 둔다(`rows: {}`, `steps: []`…). `_timeline`과 `LINE_KEYS` · `MAX_BARS`는 지운다. 모듈 문서의 지시서 설명을 새 모양으로 고친다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_brief.py -q`
Expected: PASS (이 Task의 함수를 쓰지 않는 `brief_text` · `brief_warnings` 시험은 Task 2에서 고친다: 지금 실패하면 그 시험만 `xfail` 하지 말고 Task 2 범위로 남겨 보고서에 적는다)

- [ ] **Step 5: 커밋**

```bash
git add pipeline/motion_brief.py tests/test_motion_brief.py
git commit -m "Motion maker: a brief is rows of the parts with chips, a table of steps and the asks it cannot make"
```

### Task 2: 만들기가 듣는 글, 경고, AI의 지시서 질문

**Files:**
- Modify: `pipeline/motion_brief.py` (`brief_text`, `brief_warnings`, `_bar_warning`)
- Modify: `pipeline/motion_ai.py` (`BRIEF_SYSTEM_TEMPLATE`, `brief_system_text`, `FOLLOW_BRIEF`)
- Modify: `catalog/motion_create_examples.json` (예시 4개의 `brief`를 새 모양으로: AI 목록 모양)
- Test: `tests/test_motion_brief.py`, `tests/test_motion_ai.py`

**Interfaces:**
- Consumes: Task 1의 `ROWS` · `ROW_LABELS` · `CHOICES` · `brief_bars` · 새 모양.
- Produces: `brief_text(brief) -> str`, `brief_warnings(motion, edit, brief, base=None) -> list[str]` (`base`가 있으면 선택지 경고를 내지 않는다), `CHOICE_USED = 0.05`(채널 값이 이만큼 이상이면 씀), `ARM_USED = 5`(팔꿈치 각도 °).

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_the_make_hears_the_rows_steps_repeat_extra_and_what_to_leave_out():
    b, _ = motion_brief.clean_brief({**brief_of(rows={"mouth": ["smile", "open"]}), "repeat": 3, "extra": "끝은 천천히",
                                      "impossible": [{"asked": "다리로 점프", "why": "다리는 움직일 수 없음"}],
                                      "steps": [{"name": "준비", "from": 0, "to": 60, "ease": "snap",
                                                 "does": {"mouth": "웃음 \"크게\"", "graphic:flame": "보임"}}]}, None)
    text = motion_brief.brief_text(b)
    assert "mouth: smile (smile), open (mouth_open)" in text and "Repeat: 3" in text
    assert json.dumps("끝은 천천히", ensure_ascii=False) in text and json.dumps("웃음 \"크게\"", ensure_ascii=False) in text
    assert "frames 0-60" in text and "snap" in text
    assert "Leave out" in text and json.dumps("다리로 점프", ensure_ascii=False) in text

def test_a_chip_the_made_motion_never_uses_is_warned_of_without_a_base():
    b, _ = motion_brief.clean_brief(brief_of(rows={"mouth": ["open"], "body": ["g_hop"]}), None)
    edit = {"frames": 60, "keys": [{"frame": 10, "pose": {"smile": 1.0}}], "gestures": [], "marks": [], "effects": [],
            "arms": [], "graphics": []}
    said = motion_brief.brief_warnings(made(edit), edit, b)
    assert "입: 크게 벌림 없음 (만든 모션에서 쓰지 않음)" in said and "몸: 깡충 없음 (만든 모션에서 쓰지 않음)" in said
    assert not [w for w in motion_brief.brief_warnings(made(edit), edit, b, base=object()) if "만든 모션에서 쓰지 않음" in w]
```

(`made(edit)`은 이 파일에 이미 있는 「편집 층을 지어 모션으로」 도우미를 쓰거나, 없으면 `motion_edit.build(edit, None, "draft")`로 둔다. 타이밍 경고 시험은 `timeline` 대신 `brief_bars`가 낸 막대로 고친다.)

`tests/test_motion_ai.py`에: 지시서 시스템 글에 모든 줄 id와 선택지 id가 들어 있고(`for row, cs in CHOICES.items(): assert row in text and all(c in text for c in cs)`), 「impossible」 · 「steps」 · 「only the rows the request and the chosen parts need」 문구가 있는지, 예시 4개의 `brief`가 `clean_brief`를 통과하는지(베이스는 예시의 `base`).

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_brief.py tests/test_motion_ai.py -q`
Expected: FAIL

- [ ] **Step 3: 구현한다**

`brief_text`: 기존 줄(길이 · 새 그림) 다음에 `- Action: <json>`, 감정이 있으면 `- Feeling: expr:<id>`, 줄마다 `- <row>: <choice> (<재료 이름들>), ...`(빈 줄은 `- <row>: leave as it is`), 단계마다 `- Step <n> <json 이름>, frames <from>-<to>, <ease>: <대상>: <json 글>; ...`, `- Repeat: <n>`, `- Extra: <json>`, 만들 수 없는 항목이 있으면 `- Leave out (they cannot be made): <json>, ...`. 그림의 「Shown from frame」은 계산된 `from`/`to` 그대로. 새 그림 줄에는 이제 부위 막대가 없다.
`FOLLOW_BRIEF`: 「각 줄의 칩은 꼭 쓴다. 같은 부위의 자잘한 채널은 자연스럽게 더해도 된다. 줄이 없는 부위는 그대로 둔다. 단계는 각 부위가 움직이는 때이고(몇 프레임 안으로 지킨다) ease는 그 단계 안 키가 들어가는 방식이다. 반복은 그 횟수만큼 한다」를 영어로, 새 그림 문장은 지금 것을 둔다.
`BRIEF_SYSTEM_TEMPLATE`의 「# The brief」 절을 새 필드로 다시 쓴다. 꼭 들어갈 것: 「요청과 고른 부위(Parts to change 줄)에 필요한 줄만 낸다. 고른 부위가 있으면 그 부위의 줄만」, 줄마다 선택지 목록(이 Task가 `CHOICES`에서 만든다: `- mouth: smile (웃음), open (크게 벌림), ...`), 「지금 재료로 만들 수 없는 요구(다리, 몸 기울이기 · 돌리기, 옆모습 · 뒷모습, 그림에 없는 손 모양, 화면을 가로지르기)는 impossible에 asked · why로(한국어 짧게). 만들 수 있는 부분은 줄로」, 「고른 부위 밖을 쓰는 요구는 impossible이 아니다: note에 그대로 둔다고 적는다」, 「단계는 0에서 시작해 끝에서 끝나고 사이가 비지 않는다. 첫 단계는 쉬는 자세에서 시작하고 마지막 단계는 쉬는 자세로 돌아온다. 1~8개」, 「새 그림은 보이는 단계의 칸에 글을 쓴다」. 지금의 `timeline` 문장(`in_min`/`out_min`)은 단계 설명으로 옮긴다.
`brief_warnings(motion, edit, brief, base=None)`: 지금 그림 경고 + `brief_bars`로 `_bar_warning` + `base is None`이면 칩마다: 채널은 편집 층 키의 pose에 그 채널이 sign 쪽으로 `CHOICE_USED` 이상(sign 0은 절댓값), 몸짓 · 효과 · 클립은 편집 층 `gestures` · `effects` · `marks`에 이름이 있음, 팔은 `arms` 키의 `key` 값 × sign ≥ `ARM_USED`. 한 재료라도 쓰였으면 쓴 것으로 친다. 경고 글: `f"{ROW_LABELS[row]}: {label} 없음 (만든 모션에서 쓰지 않음)"`.
`catalog/motion_create_examples.json`의 지시서 4개를 새 모양으로 고친다(요청에 맞게: 배고픔은 고개 숙이기 · 졸린 눈, 끄덕임은 몸짓 끄덕 · 웃음, 울며 웃기는 눈 그렁그렁 · 입 웃음, 화남 불꽃은 줄 없이 새 그림만).

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_brief.py tests/test_motion_ai.py -q`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add pipeline/motion_brief.py pipeline/motion_ai.py catalog/motion_create_examples.json tests/test_motion_brief.py tests/test_motion_ai.py
git commit -m "Motion maker: the AI fills the brief's rows and steps and names what it cannot make; the make follows them"
```

### Task 3: 서버의 지시서 경로

**Files:**
- Modify: `tools/studio_server.py` (`run_brief`, `clean_create`, `run_create`의 `brief_warnings` 호출(=`keep_draft`), `motion_create_face`의 응답)
- Test: `tests/test_motion_create_server.py`

**Interfaces:**
- Consumes: `motion_brief.clean_brief(brief, base, scope)`, `makeable`, `page_choices`, `brief_warnings(..., base=)`.
- Produces: `POST /api/motion-create/face` → `{"face", "parts", "marks", "choices": motion_brief.page_choices()}`. `POST /api/motion-create` 본문에 `"ignoreImpossible": true`(그 밖의 값은 없음으로 본다).

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_motion_create_server.py`. `timeline`을 쓰는 `GOOD_BRIEF` 등은 새 모양으로 고친다)

```python
def test_a_brief_with_asks_it_cannot_make_is_made_only_when_told_to_leave_them_out(server, monkeypatch):
    asked = []
    monkeypatch.setattr(motion_ai, "generate", lambda *a, **k: asked.append(1))
    bad = {**GOOD_BRIEF, "impossible": [{"asked": "다리로 점프", "why": "다리는 움직일 수 없음"}]}
    out = server.post("/api/motion-create", {"request": FLAME_REQUEST, "base": "angry", "brief": bad}, expect=400)
    assert "이 항목은 빼고 만들기" in out["error"] and asked == []
    monkeypatch.undo()
    r = make(server, {"request": FLAME_REQUEST, "base": "angry", "brief": bad, "ignoreImpossible": True})
    assert r["brief"]["impossible"] == bad["impossible"]

def test_a_brief_with_nothing_to_make_is_refused_before_asking(server, monkeypatch):
    asked = []
    monkeypatch.setattr(motion_ai, "generate", lambda *a, **k: asked.append(1))
    empty = {**GOOD_BRIEF, "graphics": [], "rows": {"mouth": []},
             "steps": [{"name": "a", "from": 0, "to": 60, "ease": "smooth", "does": {}}]}
    out = server.post("/api/motion-create", {"request": "몸을 뒤로 돌려줘", "base": "angry", "brief": empty,
                                             "ignoreImpossible": True}, expect=400)
    assert out["error"] == "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요" and asked == []

def test_a_brief_with_a_mark_picked_has_its_graphic_and_so_something_to_make(server):
    empty = {**GOOD_BRIEF, "graphics": [], "rows": {}, "steps": [{"name": "a", "from": 0, "to": 60, "ease": "smooth", "does": {}}]}
    r = make(server, {"request": "빠직을 크게", "base": "angry", "brief": empty, "mark": "anger"})
    assert any(g["name"] == "anger" for g in r["brief"]["graphics"]) and r["brief"]["steps"][0]["does"]["graphic:anger"] == "보임"

def test_the_brief_job_keeps_the_rows_to_the_scope_chosen(server):
    done = server.wait(server.post("/api/motion-brief", {"request": "불꽃", "base": "angry", "selection": SELECTION,
                                                         "scope": {"mode": "parts", "parts": ["graphic"]}}, expect=202)["id"])
    assert done["state"] == "done" and done["result"]["brief"]["rows"] == {}, done["result"]["brief"]

def test_the_face_gives_the_brief_s_choices(server):
    out = server.post("/api/motion-create/face", {"selection": SELECTION}, expect=200)
    assert out["choices"] == motion_brief.page_choices()

def test_an_old_brief_is_refused(server):
    old = {"parts": [], "frames": 60, "graphics": [], "timeline": [], "note": ""}
    out = server.post("/api/motion-create", {"request": "x", "base": "angry", "brief": old}, expect=400)
    assert "지시서 형식이 바뀌었습니다" in out["error"]
```

(`test_the_face_gives_the_marks_that_can_be_brought_in`의 `set(out) == {"face", "parts", "marks"}` 단언은 `"choices"`를 더해 고친다.)

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_create_server.py -q`
Expected: FAIL

- [ ] **Step 3: 구현한다**

`run_brief`: `clean_brief(got["brief"], inputs["base"], inputs["scope"] or None)`. `clean_create`: `clean_brief(body["brief"], ask["base"])` → `own_only_imported` → `ensure_mark_in_brief`(지금 순서) 다음에, `not makeable(brief)`면 ValueError(만들 항목 없음 글), `brief["impossible"] and body.get("ignoreImpossible") is not True`면 ValueError(체크 글). 둘 다 AI를 부르기 전 400이다(지금의 `clean_create` ValueError 경로). `keep_draft`의 `brief_warnings` 호출에 `base=base`. `motion_create_face`가 `"choices"`를 더한다. 문서 문자열(엔드포인트 설명, `clean_create`)도 고친다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_create_server.py tests/test_motion_brief.py tests/test_motion_ai.py -q`
Expected: PASS

- [ ] **Step 5: 커밋**

```bash
git add tools/studio_server.py tests/test_motion_create_server.py
git commit -m "Motion maker: a brief with asks it cannot make waits for the designer's leave, one with nothing to make is refused"
```

### Task 4: 지시서 카드

**Files:**
- Modify: `catalog/studio/brief.js` (`briefCardHtml`, `briefAct`, 단계 경계 끌기 · 키, 타이밍 막대 코드 제거: `briefAlignBars` · `BRIEF_SLACK` · `BRIEF_EDGE` · `briefSpan*` · `setStretchEnd`의 막대 부분)
- Modify: `catalog/studio/create.js` (`makeMotion`의 본문에 `ignoreImpossible`, face 응답의 `choices`를 `createChoices`에 보관, `renderCreateForm`이 카드의 막힘 이유를 씀)
- Modify: `catalog/viewer.html` (카드 CSS: 묶음 접기, 칩 줄, 단계표, 만들 수 없는 항목)
- Test: `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`

**Interfaces:**
- Consumes: Task 3의 face 응답 `choices`(`page_choices` 모양), 정리된 지시서 모양(Task 1).
- Produces (brief.js 전역):
  - `createChoices` (create.js: face 응답의 `choices`, 없으면 null. 칩 이름은 이것에서, 없으면 id를 그대로 보인다)
  - `briefBlock(b) -> string` — 「이대로 만들기」를 막는 이유(Global Constraints 문구), 없으면 `""`. 순서: 만들 항목 없음 → 그림의 보이는 단계 없음 → 체크 꺼짐.
  - `briefSpans(brief)` — 단계 칸에서 그림마다 `from`/`to`를 다시 계산해 넣는다(서버 규칙과 같게, 칸이 모두 비면 그대로 둔다). 단계 · 칸이 바뀔 때마다 부른다(프리뷰 그림이 같은 구간을 쓴다).
  - `briefAct` 새 동작(`data-act`): `chip`(data-row, data-choice: 켜고 끄기), `row-add`(data-row: 범위가 전체일 때만 단추가 보임), `row-remove`(data-row: 줄과 그 단계 칸을 지움), `feeling`(select 값, `""`은 없음), `action` · `extra`(input), `step-name` · `step-does`(data-step, data-target), `step-ease`(data-step), `step-split`(data-step: 반으로 나눔, 칸 글 복사, 8개면 막힘), `step-merge`(data-step: 앞 단계와 합침, 첫 단계는 다음과), `repeat`(정수, 빈칸이면 없음), `impossible-ok`(체크박스: `b.ignoreImpossible`). 그림 묶음의 지금 동작은 그대로 둔다(보이는 때 막대는 없앤다).
  - 단계 경계: 두 단계 사이의 손잡이(`.brief-step-edge`, data-step = 뒤 단계 index)를 끌거나 초점을 두고 ←/→로 1프레임씩. 앞 단계 끝 = 뒤 단계 시작, 각 단계 최소 1프레임.

카드 순서와 나오는 조건(설계 문서 표 그대로): 머리(제목 · 메모 · 「나머지는 … 그대로」), 개요(동작 input · 표정 바탕 select: 얼굴 줄이 있을 때만), 움직임(head · body · arm_L · arm_R 가운데 `brief.rows`에 있는 줄, 칩 아래 `also`가 있으면 「팔 · 고개도 함께 움직입니다」), 얼굴(eyes · brows · mouth · cheeks · accents), 「+ 부위」(범위 전체일 때, 없는 줄 고르기), 새 그림(지금 칸, 보이는 때 막대 없음) · 「+ 새 그림」(늘), 순서(열: 나온 줄 + 그림. 행: 단계), 길이(지금 칩, 베이스면 잠김) · 반복(있을 때, ✕로 지움), 추가 지시, 만들 수 없는 항목(있을 때: 목록 · 체크박스. 만들 항목이 없으면 체크박스 대신 막힘 글). 바꾼 칸은 지금처럼 `changed`. 「+ 새 그림」은 새 그림을 모든 단계 칸 「보임」으로 더한다.

- [ ] **Step 1: 실패하는 시나리오와 시험을 쓴다**

`tests/viewer_create_logic.js`의 `BRIEF()` 시험 지시서를 새 모양으로 바꾼다: `rows: {mouth: ["smile"]}`, 단계 둘(`{name: "준비", from: 0, to: 20, ease: "smooth", does: {mouth: "웃음 들어옴"}}`, `{name: "불꽃", from: 20, to: 60, ease: "snap", does: {"graphic:flame": "솟음", "graphic:note": "보임"}}`), 그림 둘(지금 것, `from`/`to`는 단계 계산값), `impossible: []`. 시나리오 `brief-sections`를 더한다: (a) 지금 지시서 카드 HTML, (b) `rows: {}`이고 그림만 있는 지시서의 카드 HTML, (c) `impossible` 하나와 `<img src=x onerror=1>` 글이 든 카드와 `briefBlock`, 체크 뒤 `briefBlock`, (d) 칩을 모두 끄고 그림을 모두 뺀 뒤 `briefBlock`, (e) 첫 경계에 →키 뒤의 단계와 그림 구간, (f) `step-split` · `step-merge` 뒤 단계, (g) 체크를 켜고 `briefAct({act: "make"})`로 보낸 본문.

`tests/test_motion_create_page.py`:

```python
def test_the_brief_card_shows_only_the_sections_the_brief_has():
    out = run("brief-sections")
    full, graphics_only = out["card"], out["graphicsOnly"]
    assert "웃음" in full and "표정 바탕" in full and "준비" in full and "0.67초" in full, full
    assert "표정 바탕" not in graphics_only and 'data-row="mouth"' not in graphics_only and "새 그림 1" in graphics_only
    assert "만들 수 없는 항목" not in full and "반복" not in full  # (none in this brief)

def test_asks_it_cannot_make_block_the_make_till_the_box_is_ticked_and_go_with_it():
    out = run("brief-sections")
    assert "이 항목은 빼고 만들기" in out["impossible"]["html"] and "&lt;img" in out["impossible"]["html"]
    assert "<img src=x" not in out["impossible"]["html"]
    assert out["impossible"]["block"] == "만들 수 없는 항목을 빼고 만들려면 위의 체크를 켜 주세요"
    assert out["impossible"]["ticked"] == "" and out["sent"]["ignoreImpossible"] is True
    assert out["nothing"] == "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 해석」을 눌러 주세요"

def test_a_step_edge_moves_both_steps_and_the_graphics_with_them():
    out = run("brief-sections")
    assert [(s["from"], s["to"]) for s in out["moved"]["steps"]] == [(0, 21), (21, 60)]
    assert out["moved"]["flame"] == [21, 60]
    assert len(out["split"]) == 3 and len(out["merged"]) == 2
```

기존 `brief-card` · `brief-make` 시나리오와 그 시험(`timeline` · 타이밍 막대 · 「고칠 부위」 칩을 보던 것)은 새 카드에 맞게 고친다. 지난번에 더한 `test_the_brief_cards_timing_says_what_each_bar_is_and_what_moving_it_does`는 지운다(막대가 없어짐).

- [ ] **Step 2: 시험이 실패하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_create_page.py -q`
Expected: FAIL

- [ ] **Step 3: 구현한다** (위 Interfaces와 카드 순서대로. 단계의 초는 `(f / BRIEF_FPS).toFixed(2)`초로 보인다. 칸 글 · 동작 · 추가 지시 input은 `change`에서 반영하고, 길이 상한은 `maxlength`로도 막는다)

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_motion_create_page.py -q && .venv/bin/python -m pytest tests/test_viewer.py -q -k "create or brief or maker"`
Expected: PASS (브라우저 시험이 옛 카드를 보던 곳이 있으면 새 카드에 맞게 고친다)

- [ ] **Step 5: 커밋**

```bash
git add catalog/studio/brief.js catalog/studio/create.js catalog/viewer.html tests/viewer_create_logic.js tests/test_motion_create_page.py tests/test_viewer.py
git commit -m "Motion maker: the brief card shows the rows, the steps and the asks it cannot make, and only those the brief has"
```

### Task 5: 문서와 전체 확인

**Files:**
- Modify: `docs/motion-creator.md` (지시서 절: 카드 묶음 · 나오는 조건 · 선택지 표 · 단계표 · 만들 수 없는 항목 · 서버 400 · 한계(베이스가 있으면 선택지 경고 없음, 옛 지시서 거절), 엔드포인트 표의 face 응답, 지난번 타이밍 막대 설명은 지움)
- Modify: `CLAUDE.md` (모션 만들기의 지시서 줄: 「지시서에 맞추는 것(길이 · 기준점 · 크기 · 타이밍)」 문장을 단계표 기준으로, 선택지 표는 `motion_brief.CHOICES` 한 곳이라는 줄)

- [ ] **Step 1: 문서를 고친다** (설계 문서의 표와 이 계획의 Global Constraints 문구를 그대로 옮긴다. 다른 문서를 가리키는 참조식 문장을 쓰지 않는다)

- [ ] **Step 2: 전체 시험**

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: 모두 PASS

- [ ] **Step 3: 커밋**

```bash
git add docs/motion-creator.md CLAUDE.md
git commit -m "Docs: the brief's rows, steps and the asks it cannot make"
```
