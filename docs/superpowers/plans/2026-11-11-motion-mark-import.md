# 모션 만들기 「기호 가져와서 고치기」 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 베이스 아래 「기호」 칸에서 기존 기호 하나를 고르면, 그 모양이 새 그림으로 들어가 프리뷰에 보이고 고칠 범위에 칩으로 붙으며, AI가 요청대로 고친다.

**Architecture:** 기준 얼굴 기록의 `marks`(r 단위 모양)를 가져와 새 그림으로 만드는 함수를 `motion_brief`에 두고, `motion_ai`가 AI에게 알리며, 서버가 `mark` 본문을 검사·주입·보장하고 베이스의 같은 기호를 빼며, 화면이 선택 칸·프리뷰 표시·칩을 맡는다.

**Tech Stack:** Python 3, 표준 HTTP 서버, 바닐라 JS, pytest, node(+ 브라우저 시험).

**Spec:** `docs/superpowers/specs/2026-11-11-motion-brief-and-comments-design.md` 의 「기호 가져와서 고치기」 절.

## Global Constraints

- main에서 바로 커밋, 푸시하지 않는다. 시험: `.venv/bin/python -m pytest tests/<file> -q`.
- 가져올 수 있는 기호 = `motion_graphics.REFERENCE_MARKS`(10개). 그림 이름: `anger, exclaim, question, sorrydrop, thought, bulb, twinkle, swirl, zzz, star`(순서대로). 화면 이름: 그 모양 파트를 재생하는 `rig_pose.MARK_CLIPS`의 클립 → `rig_pose.MARK_LABELS`.
- 화면이 보낸 `mark`가 목록에 없으면 400(디자이너 입력). AI가 그 그림을 빼거나 이름을 바꾸면 맞추고 고친 곳에 적는다(돈이 든 답).
- `mark`도 `area`도 없는 만들기는 바이트까지 예전과 같다. 박스가 있을 때 가져온 그림만 키울 수 있고, 다른 새 그림은 줄이기만 한다.
- 요청·지시서·기호 값은 작업 표시·로그·타이밍에 넣지 않는다. AI 글은 화면에 `esc`로만.

## Review Focus

1. 베이스 「화남」 + 기호 「빠직」 → 베이스의 빠직은 빠지고(같은 기호가 두 번 보이지 않음) 고친 곳에 적힌다. (Task 2 시험)
2. AI 답에 가져온 그림이 없거나 다른 이름이면 → 가져온 모양으로 더해지고 고친 곳에 적힌다. (Task 2 시험)
3. 기호를 고른 뒤 「선택 안 함」으로 되돌리면 → 칩·프리뷰 표시·본문의 `mark`가 모두 사라진다. (Task 3 시험)
4. 기호 + 「사용자 설정」 박스 → 프리뷰의 기호가 박스 안 가운데에 박스 크기로 보이고, 만든 결과도 박스에 맞춰 커진다. (Task 2·3 시험)
5. 이 계획 전 시안(`mark` 없음)의 이력·이어서 고치기·되돌리기 → 예전처럼. (Task 2 시험)

---

### Task 1: 가져온 기호를 그림으로 (`motion_brief`, `motion_ai`)

**Files:** Modify `pipeline/motion_brief.py`, `pipeline/motion_ai.py`; Test `tests/test_motion_brief.py`, `tests/test_motion_ai.py`

**Produces:**
- `motion_brief.IMPORTABLE: dict[str, str]` — 기준 기호 이름 → 그림 이름(위 목록).
- `mark_label(mark) -> str` — 화면 이름(클립 라벨).
- `clean_mark(mark) -> str | None` — 화면 입력 검사(None은 None, 모르면 `ValueError` 「기호」).
- `imported_graphic(mark, frames, face_span) -> dict` — 정리된 그림 형식: `{"name": IMPORTABLE[mark], "anchor": 기준 기록의 anchor, "pieces": [{"pivot": [0, 0], "shapes": 기준 기록의 shapes, "keys": [...]}]}`, 키는 얼굴 구간(`face_span`) 동안 `show` 100, 양 끝 숨김 규칙을 지킨 것(`motion_graphics.clean_piece_keys`로 정리).
- `ensure_mark_in_brief(brief, mark, area) -> (brief, fixes)` — 지시서에 그 그림이 없으면 `default_graphic(name, label, "mark", frames)`으로 더하고(기준점 = 그 기호의 것), 박스가 있으면 `anchor`/`at` = 박스 가운데, `size` = 박스 대각선에 맞는 가장 큰 `SIZES`(최소 `half`). 바꾼 것마다 고친 곳 한 줄.
- `motion_ai.ask_brief(..., mark=None)`, `generate(..., mark=None)`: 있으면 요청에 한 단락 — 「The designer brought the existing mark <label> in as the new graphic "<name>" (anchor <a>), shapes: <JSON>. Change it as the request asks (colour, shape, move, when it shows); keep its name.」 없으면 요청 글은 지금과 바이트까지 같다.

- [ ] **Step 1: failing tests** — `IMPORTABLE`가 `REFERENCE_MARKS`와 같은 키 10개, 값이 `motion_graphics.NAME`에 맞음; `mark_label("twinkle_a") == "반짝반짝"`, `mark_label("star_a") == "도는 별"`, `mark_label("anger") == "빠직"`; `clean_mark("nope")` → `ValueError`; `imported_graphic("anger", 60, [4, 54])`가 `motion_graphics.clean_graphics([...], 60, fixes)`를 고친 곳 없이 통과하고 키 4~54에서 보이고 0·60에서 숨음; `ensure_mark_in_brief`가 빠진 그림을 더하고 박스로 자리·크기를 정함(큰 박스 → `double` 이상, 작은 박스 → `half`), 이미 있으면 그대로; `ask_brief`/`generate`에 mark가 있으면 단락이 들어가고 없으면 이전 글과 같음.
- [ ] **Step 2–4:** fail / implement / pass (`tests/test_motion_brief.py tests/test_motion_ai.py`).
- [ ] **Step 5: commit** — `"Motion maker: an existing mark is brought in as a new graphic to change, and Claude is told of it"`

### Task 2: 서버 — `mark` 검사·주입·보장, 베이스의 같은 기호 빼기

**Files:** Modify `tools/studio_server.py`; Test `tests/test_motion_create_server.py`

**Consumes:** Task 1. **Produces (HTTP):**
- `/api/motion-brief`·`/api/motion-create` 본문에 `mark?`(`clean_mark`, 모르면 400).
- `/api/motion-create/face` 응답에 `marks: {기호: {"label", "name", "anchor", "shapes"}}`(기준 기록에서, r 단위) — 화면이 프리뷰에 그린다.
- 지시서 작업: `ask_brief(..., mark)` 뒤 `ensure_mark_in_brief`; 그 그림은 `fresh`에 든다.
- 만들기: `generate(..., mark)` 뒤(지시서가 있어도 넘긴다: 지시서에도 그 그림이 있으므로 모순 없음) 정리된 편집 층에 그 그림이 없으면 `imported_graphic`을 더하고 고친 곳에 적음; 베이스가 그 기호 모양의 파트(`motion_parts.part_of_track` == `mark:<클립>`)를 움직이면 그 파트들을 `drop`에 더하고 고친 곳에 적음; 「바로 만들기」에 박스가 있으면 가져온 그림만 `grow=True`로 박스에 맞춤(다른 새 그림은 지금처럼 줄이기만); `sized`에 가져온 그림 이름을 더함; 시안·결과에 `mark`.
- [ ] **Step 1: failing tests** — 모르는 mark → 400(AI 안 부름); face 응답의 `marks`에 10개, `anger`의 label 「빠직」; 지시서 작업에 mark → 지시서에 `anger`(kind mark)가 있고 `fresh`에 듦; 만들기(베이스 angry + anger) → 결과 그림에 `anger`, 베이스의 빠직 파트가 `drop`에 있고 고친 곳에 적힘, 만들어진 모션에서 빠직이 한 번만 보임(베이스 빠직 트랙이 빠짐); 가짜 답이 그림을 빼면 더해지고 적힘; 박스 + 바로 만들기 → `anger`는 박스 75% 이상으로 커지고 다른 새 그림은 커지지 않음; mark 없는 만들기·예전 시안 그대로.
- [ ] **Step 2–4:** fail / implement / pass (`tests/test_motion_create_server.py tests/test_studio_server.py`).
- [ ] **Step 5: commit** — `"Studio server: a mark brought in is kept in the make, sized by the area, and the base's own copy of it is left out"`

### Task 3: 화면 — 기호 선택 칸, 프리뷰 표시, 칩

**Files:** Modify `catalog/studio/create.js`, `catalog/studio/brief.js`, `catalog/viewer.html`; Test `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`, `tests/viewer_area.js` 또는 새 브라우저 시험 + `tests/test_viewer.py`

- 베이스 칸 아래 `<select id="create-mark">`: 「선택 안 함」 + 10개(라벨은 서버의 `marks`; 처음 열 때 face를 묻는다).
- 고르면 face(이미 있으면 그것)를 받아 프리뷰 겹침에 그 기호를 그린다: 모양(r 단위)을 그 아바타의 기준점·r로 옮겨 SVG로(색은 모양의 fill/stroke 그대로, 선 굵기도 r 배). 박스가 있으면 박스 안 가운데에 박스에 맞춘 배율로. 쉬는 자세의 아바타 위에(시안이 재생 중이면 그 위에) 보이고, 마우스는 받지 않는다(박스 끌기를 막지 않음).
- 고칠 범위에 「기호: <라벨>」 칩(부위 id `graphic:<그림 이름>`)이 켜진 채; 범위가 있는 만들기에 이 부위가 든다. 베이스가 없을 때도 칩 줄에 보인다.
- 본문: `mark`(지시서 만들기·바로 만들기·이대로 만들기). 「선택 안 함」이면 키 없음. 이력 줄에 「기호: <라벨>」 태그.
- [ ] **Step 1: failing tests** — 선택 칸 옵션 11개; 고르면 칩이 생기고 본문에 `mark`, 범위 parts에 `graphic:anger`; 되돌리면 모두 사라짐; 박스가 있으면 기호의 겹침 위치가 박스 가운데; 브라우저 시험: 기호를 고르면 겹침 SVG에 그 기호가 그려지고 그 위에서도 박스를 그릴 수 있음.
- [ ] **Step 2–4:** fail / implement / pass (`tests/test_motion_create_page.py`, `tests/test_viewer.py -k "create or motion or area or every_tab"`).
- [ ] **Step 5: commit** — `"Motion maker page: a mark picked under the base shows on the preview and joins the parts to change"`

### Task 4: 문서와 전체 시험

**Files:** `docs/motion-creator.md`(지시서 절에 「기호 가져와서 고치기」, 엔드포인트 표, 시험 목록, 알려진 한계), `CLAUDE.md`(모션 만들기 규칙 한 줄: 가져온 기호는 `imported_graphic`으로 새 그림이 되고 베이스의 같은 기호는 빠진다).
- [ ] 문서(각 문장이 혼자 읽히게) → 전체 시험 `.venv/bin/python -m pytest tests/ -q` → commit `"Docs: the motion maker's mark brought in to change"`
