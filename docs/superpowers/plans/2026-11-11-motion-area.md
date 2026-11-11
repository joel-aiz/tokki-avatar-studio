# 모션 만들기 「사용자 설정」 범위 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 고칠 범위 칩의 「새 그림」을 「사용자 설정」으로 바꾸고, 프리뷰에 그린 박스 하나가 고칠 부위(박스가 절반 이상 덮는 부위)와 새 그림의 자리(박스 안)를 함께 정하게 한다.

**Architecture:** 박스는 `area = {"anchor", "box": [x0, y0, x1, y1]}`(기준점에서 r, y 아래 +)로 지시서 효과 영역과 같은 형식이다. `motion_brief`에 박스 검사·지시서 채우기·새 그림 맞추기를, 서버에 부위 자리 엔드포인트와 `area` 연결을, 화면에 칩과 프리뷰 박스를 더한다.

**Tech Stack:** Python 3, 표준 HTTP 서버, 바닐라 JS, pytest, node.

**Spec:** `docs/superpowers/specs/2026-11-11-motion-brief-and-comments-design.md` 의 「고칠 범위의 「사용자 설정」」 절(그리고 같은 문서의 「프리뷰에서 영역 지정」, 「서버가 맞추는 것」).

## Global Constraints

- main에서 바로 커밋, 푸시하지 않는다. 시험: `.venv/bin/python -m pytest tests/<file> -q`.
- 사용자에게 보이는 글은 한국어. AI 글은 `esc`로만 화면에. 요청·지시서·박스 값은 작업 표시·로그·타이밍에 넣지 않는다.
- 박스: `area = {"anchor": <motion_graphics.ANCHORS 중 하나>, "box": [x0, y0, x1, y1]}`, r 단위, `x0 < x1`, `y0 < y1`, 네 값 `|v| ≤ COORD + MOVE`(20r) — 지시서 효과 `box`와 같은 규칙. 화면이 보낸 값이 틀리면 400(디자이너 입력), AI가 준 값은 맞추고 적는다(돈이 든 답).
- 「덮는다」: 박스와 부위 상자의 겹친 넓이가 부위 상자 넓이의 50% 이상(`COVER_PART = 0.5`).
- 기호를 박스에 놓을 때: 자리 = 박스 가운데, 크기 = `mark`, 박스의 대각선이 `size_target("mark")`보다 작으면 `half`.
- 「사용자 설정」이 켜지면 범위에 `graphic`이 들어간다. 지시서·범위 없는 만들기, 그림 없는 모션은 예전과 바이트까지 같다.

## Review Focus

1. 박스가 어느 부위도 절반 넘게 덮지 않으면 → 부위는 하나도 더해지지 않고 범위는 `graphic`만(새 그림의 자리만 정함). (Task 2·3 시험)
2. 박스를 그린 뒤 편집 탭에서 아바타를 바꾸면 → 저장된 박스(r 단위)는 그대로이고, 화면은 새 아바타의 부위 자리를 다시 받아 켜진 칩을 다시 계산한다. (Task 3 시험)
3. AI가 지시서에서 박스를 무시하고 다른 영역을 준 새 효과 → 서버가 박스로 바꾸고 고친 곳에 적는다. (Task 1 시험)
4. 「바로 만들기」에서 AI가 그린 새 그림이 박스보다 크거나 박스 밖 → 박스 안에 맞추고 적는다; 베이스에 있던 그림은 건드리지 않는다. (Task 1 시험)
5. 이 계획 전 시안(`area` 없음)의 이력·이어서 고치기·되돌리기 → 예전처럼 동작. (Task 2 시험)

---

### Task 1: 박스 검사와 새 그림 맞추기 (`motion_brief`, `motion_ai`)

**Files:** Modify `pipeline/motion_brief.py`, `pipeline/motion_ai.py`; Test `tests/test_motion_brief.py`, `tests/test_motion_ai.py`

**Interfaces — Produces:**
- `motion_brief.COVER_PART = 0.5`
- `clean_area(area) -> dict | None` — 화면이 보낸 박스 검사(None은 None). 형식·범위가 틀리면 `ValueError`(한국어). 숫자는 소수 셋째 자리로.
- `seat_in_area(brief, area, fresh) -> tuple[dict, list[str]]` — 정리된 지시서의 `fresh` 그림을 박스에 놓는다: 효과는 `anchor`·`box` = 박스, 기호는 `anchor` = 박스 기준점, `at` = 박스 가운데, `size` = 위 규칙. 바꾼 것마다 고친 곳 한 줄.
- `area_brief(answer_graphics, area, frames) -> dict` — 「바로 만들기」용: 답의 새 그림마다 효과로 보고 `box` = 박스인 지시서 그림(`default_graphic`의 다른 값)으로 된 지시서; `apply_brief`에 그대로 넣어 맞춘다.
- `motion_ai.ask_brief(..., area=None)`, `motion_ai.generate(..., area=None)`: 박스가 있으면 요청에 「New graphics go inside this area: anchor <a>, box [..] in r (y down). The parts it covers are the ones to change.」 한 단락. 없으면 요청 글은 지금과 바이트까지 같다.

- [ ] **Step 1: failing tests** — `clean_area`: 좋은 박스 그대로; 기준점 모름·거꾸로·20r 밖·숫자 아님 → `ValueError`("영역"). `seat_in_area`: 효과 하나·기호 하나인 지시서(GOOD 꼴)에 박스 `{"anchor": "top", "box": [-1, -3, 1, 0]}` → 효과의 box/anchor가 박스, 기호의 at이 `[0, -1.5]`, size `mark`; 박스를 `[-0.5,-0.5,0.5,0.5]`로 줄이면 기호 size `half`; `fresh`에 없는 그림은 그대로. `area_brief` + `apply_brief`: 불꽃 샘플을 박스로 맞추면 `graphic_extent`가 박스 안. `ask_brief`/`generate`에 area가 있으면 그 단락이 요청에, 없으면 이전과 같은 글(기존 바이트 시험 유지).
- [ ] **Step 2: run, see them fail** — `.venv/bin/python -m pytest tests/test_motion_brief.py tests/test_motion_ai.py -q -k "area"`
- [ ] **Step 3: implement** (지시서 효과 `box` 검사 코드를 재사용)
- [ ] **Step 4: run to pass**, plus the two files whole.
- [ ] **Step 5: commit** — `"Motion maker: an area the designer draws seats the new graphics, and Claude is told of it"`

### Task 2: 서버 — 부위 자리와 `area` 연결

**Files:** Modify `tools/studio_server.py`; Test `tests/test_motion_create_server.py`

**Interfaces — Consumes:** Task 1. **Produces (HTTP):**
- `POST /api/motion-create/face {selection}` → `{"face": face_of(...), "parts": {부위 id: [x0, y0, x1, y1] px}}` — 쉬는 자세에서 그 아바타의 부위 상자: 보고 있는 조합의 리그들(미리보기와 같은 머리 상자·리그 캐시)의 파트마다 그려진 상자(파트 svg의 경계 + 위치, `tools/motion_graphics_reference.py`가 `eye`·`mouth`를 읽는 방식)를 `motion_parts.part_of_track(파트 이름)`(없으면 붙은 뼈 이름)으로 묶어 합친 것. `motion_parts.FIXED`의 부위만(기호·그림 없음). `MOTION_POSTS`에 더한다.
- `/api/motion-brief`·`/api/motion-create` 본문에 `area?`(`clean_area`, 틀리면 400). 지시서 작업: `ask_brief(..., area)` 뒤 `seat_in_area(brief, area, fresh)`(고친 곳은 결과 `fixes`에). 만들기: 지시서가 있으면 지시서대로(이미 박스에 놓임), 없으면 `generate(..., area)` 뒤 새 그림을 `area_brief` + `apply_brief`로 박스에 맞춤(베이스·이전 시안에 있던 그림은 제외). 시안·결과에 `area`(없으면 null).
- [ ] **Step 1: failing tests** — face 엔드포인트: 대표 얼굴 조합에서 `eyes`·`mouth` 상자가 기준 기록의 눈·입 상자와 2px 안에서 겹친다; 모든 값이 캔버스 안. 틀린 area → 400, AI 안 부름. 지시서 작업에 area → 불꽃의 box가 박스. 바로 만들기에 area → 새 그림이 박스 안(`graphic_extent`), 고친 곳에 적힘. area 없는 시안(예전 시안)의 이어서 고치기·되돌리기 그대로.
- [ ] **Step 2–4:** run fail / implement / run pass (`tests/test_motion_create_server.py tests/test_studio_server.py`).
- [ ] **Step 5: commit** — `"Studio server: the parts' places on the avatar shown, and an area seats a make's new graphics"`

### Task 3: 화면 — 「사용자 설정」 칩과 프리뷰 박스

**Files:** Modify `catalog/studio/create.js`, `catalog/studio/brief.js`, `catalog/viewer.html`; Test `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`

**Interfaces — Consumes:** Task 2 HTTP. **Produces:** `areaParts(pxBox, partBoxes) -> [부위 id]`(덮는 비율 ≥ `COVER_PART`, `FIXED` 순), `createArea()`(r 단위 박스 또는 null).
- 칩: `FIXED` 8개 + `기호` + `사용자 설정`(「새 그림」 칩 없음). 베이스·이어서 고치기가 없으면 「사용자 설정」만.
- 「사용자 설정」을 켜면 `/api/motion-create/face`로 부위 자리를 받고(아바타가 바뀌면 다시), 프리뷰를 쉬는 자세로 멈추고 겹침 SVG에 박스 하나를 그리게 한다(지시서 카드의 효과 상자와 같은 끌기·당기기·다시 그리기, `briefPointer` 재사용). 박스가 덮는 부위 칩이 「켜짐(박스)」으로 보이고(직접 켠 칩과 구별되는 표시), 끄면 박스·표시가 사라지고 재생이 돌아온다.
- 보내기: `createScope()`의 parts = 직접 켠 칩 ∪ 박스가 덮는 부위 ∪ `graphic`; 본문 `area` = `toBrief`와 같은 변환(가장 가까운 기준점, r). 지시서 카드가 열리면 박스 표시는 카드의 상자로 넘어간다(같은 겹침).
- 이력 줄: 시안에 `area`가 있으면 「사용자 설정」 태그.
- [ ] **Step 1: failing tests** — `areaParts`: 눈 상자를 60% 덮는 박스 → `["eyes"]`, 머리 상자를 20%만 덮으면 `head` 없음, 아무것도 안 덮으면 `[]`. 칩 HTML에 「새 그림」이 없고 「사용자 설정」이 있음; 베이스 없으면 「사용자 설정」만. 박스를 그리고 「바로 만들기」 → 본문 `scope.parts`에 덮인 부위와 `graphic`, `area`가 r 단위. 아바타를 바꾸면 face를 다시 묻고 켜짐 표시를 다시 계산. 끄면 `area` 없음.
- [ ] **Step 2–4:** fail / implement / pass (`tests/test_motion_create_page.py`, `tests/test_viewer.py -k "create or motion or every_tab"`).
- [ ] **Step 5: commit** — `"Motion maker page: 사용자 설정 draws one area on the preview that picks the parts it covers and seats the new graphics"`

### Task 4: 문서와 전체 시험

**Files:** `docs/motion-creator.md`(지시서 절에 「사용자 설정」, 엔드포인트 표에 face, 시험 목록), `CLAUDE.md`(모션 만들기 규칙에 한 줄: 「사용자 설정」 박스는 고칠 부위(절반 이상 덮음)와 새 그림의 자리를 함께 정한다, `motion_brief.seat_in_area`·`area_brief`).
- [ ] 문서 쓰기(각 문장이 혼자 읽히게, 위치 참조 없이) → 전체 시험 `.venv/bin/python -m pytest tests/ -q` 한 번 → commit `"Docs: the motion maker's 사용자 설정 area"`
