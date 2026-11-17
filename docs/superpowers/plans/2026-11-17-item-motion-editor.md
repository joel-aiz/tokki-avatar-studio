# 아이템 모션 편집 화면 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 악세사리 · 바디템 탭을 「목록 → 하단 메뉴바 → 아이템 편집 화면」으로 바꾸고, 편집 화면에 아이템만 보는 프리뷰 · 이력 · 내보내기를, 히스토리 탭에 아이템 작업을 더한다.

**Architecture:** 서버는 아이템만 담아 영역으로 잘라 낸 프리뷰 Lottie와 아이템 버전 저장소(`build/item_drafts`, GET 두 개)를 더한다. 화면은 목록(`items.js`, 넓은 배치 + 하단 바)과 새 편집 화면(`itemedit.js`, 모드 `itemedit`, 아바타 편집 화면과 같은 3단)으로 나누고, 연출안 카드 코드(`itemPlanHtml` · `itemsAct`)는 `items.js`에 그대로 둔다. 히스토리 탭(`history.js`)은 두 저장소를 합쳐 보인다.

**Tech Stack:** Python 3.12 (`tools/studio_server.py`, `pipeline/catalog_rig.py`), plain JS (스튜디오 스크립트 한 범위), pytest, node 흉내 DOM(`tests/viewer_create_logic.js`), puppeteer-core + Chrome.

**Spec:** `docs/superpowers/specs/2026-11-17-item-motion-editor-design.md`

## Global Constraints

- 아바타 탭 · 아바타 모션 편집 화면(`create.js` · `plan.js`) · 히스토리의 아바타 작업 동작을 바꾸지 않는다. 기존 시험이 그대로 통과해야 한다.
- AI의 글과 디자이너의 글은 `esc`로만 HTML에 넣는다. 요소 id를 화면에 보이지 않는다.
- 새 GET(`/api/item-drafts`, `/api/item-drafts/<id>`)은 `/api/motion-drafts`처럼 다른 Origin을 403으로 막는다. 새 POST는 없다.
- 시험은 `AVATAR_ITEM_DRAFTS_DIR`(임시 폴더)를 쓰고 `build/item_drafts`를 읽거나 쓰지 않는다.
- 화면의 글(한국어)은 스펙의 문구를 그대로: 「생성」 · 「수정」 · 「← 목록」 · 「아이템만」 · 「아바타에 입혀 보기」 · 「모션 재생」 · 「이력」 · 「저장된 움직임」 · 「연출안」 · 「저장」 · 「되돌리기」 · 「Lottie 내보내기」 · 「GIF로 내보내기」 · 「모션 있음」 · 「모션 없음」 · 「아이템」.
- 커밋은 기능 하나에 하나, 제목은 바뀐 동작을 영어 문장으로(`CLAUDE.md`), 끝에 저장소의 Co-Authored-By · Claude-Session 두 줄. 푸시는 하지 않는다.
- 시험 명령: `.venv/bin/python -m pytest <files> -q -p no:cacheprovider`. 전체는 `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider`(약 17분).

## Review Focus

- 「아이템만」 프리뷰의 아이템이 영역 밖으로 움직임(흔들기 · 둥실)으로 잘리지 않는가: 여백 규칙(긴 변 25% · 40px)과 캔버스 경계에서 자르기 — Task 1 시험 `test_the_box_is_padded_and_kept_in_the_canvas`.
- 잘라 낸 Lottie가 내보내기 검사를 통과하는가(`lottie_compat.problems == []`) — Task 1 시험 `test_a_cropped_lottie_still_plays_on_the_phones`.
- 다른 아이템의 버전이 `from`으로 섞이지 않는가(아이템이 다른 `from`은 null로) — Task 2 시험 `test_a_version_goes_on_only_from_the_same_items`.
- 편집 화면에서 탭 단추로 나갈 때 바꾼 카드가 묻지 않고 사라지지 않는가 — Task 4 node 장면 `itemedit-leave`.
- 히스토리 한쪽 목록을 읽지 못해도 다른 쪽이 보이는가 — Task 6 node 장면 `history-items`.

---

### Task 1: 「아이템만」 프리뷰 (서버)

**Files:**
- Modify: `pipeline/catalog_rig.py` (`item_preview`)
- Modify: `tools/studio_server.py` (`item_motion_preview`, 새 `item_box`, `crop_lottie`, API 설명)
- Test: `tests/test_item_motion_server.py`

**Interfaces:**
- Produces: `catalog_rig.item_preview(catalog, selection, slot, item, rules, head_box, work, manifest=None, frames=ITEM_PREVIEW_FRAMES, alone=False) -> (lottie | None, missing)` — `alone`이면 `fragments(at, entry)`가 `at != src`에 None을 주고 `missing`은 `[]`.
- Produces: `studio_server.item_box(layers) -> [x0, y0, x1, y1]` (캔버스 px, `item_layers`의 요소 상자들을 감싼 상자 + 사방 여백 `max(0.25 * 긴 변, 40)`, `[0, 0, 545, 763]` 안으로 자름, 반올림 정수).
- Produces: `studio_server.crop_lottie(lottie, box) -> lottie` (새 dict: `w = x1-x0`, `h = y1-y0`, 부모 없는 레이어의 `ks.p`를 `(-x0, -y0)`만큼: 고정 `k`, 키프레임 `k[i].s`·`k[i].e`, `{"s": true, "x", "y"}` 나뉜 값 모두; 부모 있는 레이어는 그대로).
- Produces: `POST /api/item-motion/preview` 본문 `"alone": bool`(없으면 false; 참·거짓이 아니면 400 「alone은 true 또는 false여야 합니다」), 답에 `"box"`(alone: `item_box`, 아니면 `[0, 0, 545, 763]`). alone이면 `ensure_items`를 부르지 않고 `crop_lottie(lottie, box)`를 돌려준다.

- [ ] **Step 1: Write the failing tests** in `tests/test_item_motion_server.py`:
  - `test_the_preview_of_the_item_alone_is_cropped_to_it(server, monkeypatch)`: `ensure_items`를 기록하는 가짜, `catalog_rig.item_preview`를 `alone` 인자와 함께 기록하고 부모 없는 뼈 하나(키프레임 `s: [300, 200, 0]`, `e` 있음)와 그 자식 모양 하나를 가진 Lottie(`w` 545, `h` 763)를 돌려주는 가짜. `{"item": "backitem004", "plan": <저장된 연출안>, "selection": {...}, "alone": true}` → `ensure_items` 호출 없음, `alone is True`로 불림, `got["box"] == studio_server.item_box(<backitem004 layers>)`, `got["lottie"]["w"] == box[2]-box[0]`, 뼈 위치 `s == [300-box[0], 200-box[1], 0]`, 자식 위치는 그대로. `alone` 없음 → `box == [0, 0, 545, 763]`, `ensure_items` 불림. `alone: "yes"` → 400.
  - `test_the_box_is_padded_and_kept_in_the_canvas()`: `item_box([{"layer": "x", "elements": [{"id": "a", "box": [100, 100, 140, 300], ...}]}])` → 긴 변 200 → 여백 50 → `[50, 50, 190, 350]`; 작은 상자(10×10 at 260,380) → 여백 40; 캔버스 가장자리(`[0, 0, 30, 30]`) → `x0, y0 == 0`; 그룹 요소(`"group": true`)는 상자 계산에 넣지 않는다.
  - `test_a_cropped_lottie_still_plays_on_the_phones()`: `output/`이 아니라 시험 안에서 만든 뼈 + 모양 Lottie(정적 `k`, 키프레임, 나뉜 x/y 세 가지 위치)를 `crop_lottie` → `lottie_compat.problems(cropped) == []`, 세 형태 모두 옮겨짐, 원본은 바뀌지 않음.

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_item_motion_server.py -q -p no:cacheprovider -k "alone or box or cropped"`
Expected: FAIL (`item_box` / `crop_lottie` 없음, `alone` 무시)

- [ ] **Step 3: Implement** `item_preview(..., alone=False)`, `item_box`, `crop_lottie`, `item_motion_preview`의 `alone` · `box` (위 Interfaces 그대로). 서버 맨 위 API 설명의 `POST /api/item-motion/preview` 줄에 `"alone"`과 `"box"`를 적는다.

- [ ] **Step 4: Run** the three new tests and `tests/test_item_motion_server.py` 전체 → PASS.

- [ ] **Step 5: Commit** — `git commit -m "Item preview: the item alone, cropped to its area with a margin, as the item editor shows it" ...`

---

### Task 2: 아이템 버전 저장소 (서버)

**Files:**
- Modify: `tools/studio_server.py`
- Test: `tests/test_item_motion_server.py`

**Interfaces:**
- Consumes: `item_plan.clean_plan`, `run_item_plan`, `item_motion_save`, `DRAFT_ID`, `foreign_origin`.
- Produces: `ITEM_DRAFTS_DIR = Path(os.environ.get("AVATAR_ITEM_DRAFTS_DIR") or ROOT / "build" / "item_drafts")`, `ITEM_DRAFTS_KEPT = 50`.
- Produces: `keep_item_draft(item, slot, plan, *, request, kind, from_id) -> str | None` — 파일 `{"id", "item", "slot", "created", "request", "plan", "from", "kind"}` 쓰기(임시 파일 후 교체), 최근 50개만 남김, `from_id`가 남아 있는 **같은 아이템의** 버전이 아니면 `from: null`, 쓰지 못하면 None(예외 없음).
- Produces: `list_item_drafts() -> {"works": [{"drafts": [{"id", "created", "request", "item", "slot", "slotLabel", "from", "kind"}]}], "kept": 50}` (작업 묶기 · 정렬 규칙은 `list_drafts`와 같음; `slotLabel`은 카탈로그 탭 이름: bditem 「백아이템」, bddeco 「아이템」, headwear 「헤드웨어」, headitem 「헤드템」, faceitem 「페이스템」; 요청은 `DRAFT_LIST_REQUEST`자까지).
- Produces: `read_item_draft(draft_id) -> dict` (전체 기록; id가 아니면 ValueError 「버전 id가 올바르지 않습니다」 → 400, 없으면 404 「버전을 찾지 못했습니다 (최근 50개만 남습니다)」).
- Produces: `run_item_plan` 결과에 `"draftId"`, 요청 본문 `"from"`(선택, 문자열) → `clean_item_plan_request`가 받아 `inputs["from"]`. 버전 종류는 `"plan"`.
- Produces: `item_motion_save` — 본문이 `plan`이면 `keep_item_draft(..., kind="save", request=body.get("request") or "", from_id=body.get("from"))`, 답에 `"draftId"`; `rules` 저장은 `"draftId": None`. `request`가 글이 아니거나 `CREATE_REQUEST_MAX`보다 길면 400.
- Produces: `GET /api/item-drafts`, `GET /api/item-drafts/<id>` (Origin 403: `/api/motion-drafts`와 같은 줄에서).

- [ ] **Step 1: Write the failing tests** (`tests/test_item_motion_server.py`, `server` 픽스처에 `monkeypatch.setattr(studio_server, "ITEM_DRAFTS_DIR", tmp_path / "item_drafts")`를 더하는 픽스처 `drafts`):
  - `test_each_plan_and_save_is_kept_as_a_version_of_its_work(server, parts, drafts)`: 연출안 작업(fake) → 결과 `draftId`; 그 id를 `from`으로 다듬기 → 두 번째 `draftId`; `plan`으로 저장(`request` 「날개를 크게」, `from` 두 번째) → `draftId`. `GET /api/item-drafts` → 작업 하나, 버전 셋이 만든 순, `kind == ["plan", "plan", "save"]`, `slotLabel == "백아이템"`, 저장 버전의 `request == "날개를 크게"`. `GET /api/item-drafts/<저장 id>` → `plan`이 저장한 연출안(정리된 것). `rules` 저장은 `draftId is None`이고 목록이 늘지 않음.
  - `test_a_version_goes_on_only_from_the_same_items(server, parts, drafts)`: backitem004 버전 id를 `from`으로 headwear029 연출안 → 그 버전의 `from is None`, 목록에서 작업 둘.
  - `test_the_versions_are_read_from_this_server_only(server, drafts)`: 두 GET에 `Origin: http://evil.example` → 403; 없는 id 404, 모양이 틀린 id(`"../x"`) 400; 읽지 못하는 파일(JSON 아님)은 목록에서 빠짐; 51번째 버전을 쓰면 가장 오래된 것이 지워짐(시각을 `os.utime`으로 다르게).

- [ ] **Step 2: Run them to see them fail** (`-k "version"`) → FAIL.

- [ ] **Step 3: Implement** 위 Interfaces. GET 처리는 `do_GET`의 `/api/motion-drafts` 분기 옆에, 같은 `foreign_origin` 검사로. 서버 맨 위 API 설명에 두 GET과 plan · save의 `from` · `request` · `draftId`를 적는다.

- [ ] **Step 4: Run** the new tests + `tests/test_item_motion_server.py` + `tests/test_motion_create_server.py -k "another_site"` → PASS.

- [ ] **Step 5: Commit** — `"Item versions: each plan, refine and save of an item is kept and listed by work"`.

---

### Task 3: 목록 화면과 하단 메뉴바 (화면)

**Files:**
- Modify: `catalog/studio/items.js` (목록 부분), `catalog/studio/main.js` (`setMode`), `catalog/studio/avatar.js` (`renderPreview`), `catalog/viewer.html` (`#panel-items`, `#items-actions`, CSS)
- Test: `tests/viewer_create_logic.js` (장면 `item-card` 고침), `tests/test_motion_create_page.py`, `tests/test_viewer.py` (`every_tab`)

**Interfaces:**
- Produces: `#items-actions` (`.motion-actions` 모양): `#items-actions-name`(「백아이템 · backitem004」), `#items-actions-state`(「모션 있음 · <accessoryMotionText>」 또는 「모션 없음」), `#btn-items-edit`(모션이 없으면 「생성」, 있으면 「수정」, `.primary`), `#btn-items-actions-close`(✕).
- Produces: `itemsPicked` (목록에서 고른 아이템 id 또는 null), `pickListItem(id)`(고르고 바를 연다), `renderItemsActions()`.
- Produces: 목록 화면에서는 `main.layout.wide`, `#player` · `#toolbar` 숨김, `renderPreview()`가 그리지 않음(`itemsMode()`이면 바로 return).
- Consumes (Task 4): `openItemEditor(id)` — 「생성」 · 「수정」이 부른다. Task 3에서는 `openItemEditor`가 아직 없으므로 `typeof openItemEditor === "function"`일 때만 부른다.

- [ ] **Step 1: Change the node scenario `item-card`** to: 탭마다 슬롯(그대로) → `pickListItem("backitem004")` → `out.bar = {hidden, name, state, button}` (`element("items-actions").hidden === false`, 「백아이템 · backitem004」, 「모션 없음」(가짜 manifest), 「생성」); manifest에 `accessories: {backitem004: ["flap_L"]}`를 넣고 다시 그리면 「모션 있음 · …」 · 「수정」; ✕ → `hidden`; 다른 탭으로 가면 고른 것이 풀림. 파이썬 시험 `test_the_item_tabs_show_their_slots_and_an_items_saved_motion_as_a_plan`을 `test_the_item_tabs_list_their_items_and_a_bar_opens_on_the_one_picked`로 바꾼다(카드 HTML 확인은 Task 4의 장면으로 옮긴다).
- [ ] **Step 2: Run** `tests/test_motion_create_page.py -k item` → FAIL.
- [ ] **Step 3: Implement** 목록 화면: `#panel-items`에서 편집기 마크업(`#items-editor`)을 빼고(Task 4가 새 패널로 옮긴다) `#items-actions`를 넣는다; `setMode`는 `itemsMode()`이면 `wide`, `#player` 숨김; `renderPreview`는 `itemsMode()`이면 return. 목록 칸을 누르면 `pickListItem`(지금의 `pickItem` 서버 호출은 Task 4의 편집기 열기로 옮긴다).
- [ ] **Step 4: Run** `tests/test_motion_create_page.py` 전체, `tests/test_viewer.py -k every_tab` → PASS. (Chrome 시험 `items_plan_card`는 Task 4에서 고친다: 이 단계에서 실패해도 된다 — 그 시험만 `-k "not items_plan_card"`로 뺀다.)
- [ ] **Step 5: Commit** — `"Accessory and body item tabs: a wide list with no preview, and a bar with 생성 or 수정 for the item picked"`.

---

### Task 4: 아이템 편집 화면 (화면)

**Files:**
- Create: `catalog/studio/itemedit.js` (viewer.html에서 `items.js` 다음, `main.js` 앞)
- Modify: `catalog/studio/items.js` (카드: 「저장」 · 「되돌리기」를 카드에서 빼고 오른쪽 칸으로; `itemsAct`의 `save` · `revert`는 그대로 쓰되 단추는 `#btn-itemedit-save` · `#btn-itemedit-revert`), `catalog/studio/main.js`, `catalog/viewer.html` (`#panel-itemedit`, CSS), `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`, `tests/viewer_items.js`, `tests/test_viewer.py`
- Docs: `docs/item-motion.md` 1절(사용법)을 새 흐름으로

**Interfaces:**
- Consumes: Task 1의 `alone` · `box`, Task 3의 `itemsPicked`.
- Produces: 모드 `itemedit`; `itemEditTab`(돌아갈 탭: 아이템 슬롯이 `ITEM_TABS[t]`에 든 탭); `setMode`의 탭 눌림은 `mode === "itemedit" ? itemEditTab : ...`.
- Produces: `openItemEditor(id)` (지금의 `pickItem` 서버 호출 + `setMode("itemedit")` + 이력 초기화), `itemEditLeaveOk() -> bool` (카드가 `card.ai`와 다르면 `confirm("<item>의 저장하지 않은 연출안을 버릴까요?")`), `leaveItemEditor()`(← 목록: 묻고 `setMode(itemEditTab)`).
- Produces: `main.js`의 탭 단추: `if (mode === "itemedit" && b.dataset.mode !== "itemedit" && !itemEditLeaveOk()) return;`.
- Produces: 프리뷰 자리 옮기기 `itemEditPlaceStage(inEditor)` (`createPlaceStage`와 같은 방식, `#itemedit-stage`), 전환 `itemsAlone`(기본 true) + 단추 `#btn-itemedit-alone`/`#btn-itemedit-avatar`, 「모션 재생」 `#btn-itemedit-play`(현재 애니메이션 0프레임부터 재생).
- Produces: 프리뷰 요청에 `alone: itemsAlone`; 답의 `box`를 `itemsBox`로 기억하고 `#item-overlay`의 `viewBox`로 쓴다(겹침의 좌표 = 캔버스 px, 그대로).
- Produces: 얼굴이 인상 1~4가 아니면(`FACE_PREFIXES`) 「아바타에 입혀 보기」 단추만 막고(`title`에 이유) 「아이템만」으로 그린다. node 장면 `itemedit-open`에서 얼굴을 `faceexpression003-01`로 두고 확인한다.
- Produces: 저장 후 카드 유지: 뺀 부분 삭제, 남은 부분 `base: true`, `card.ai = clone(card.plan)`, `itemsInfo`는 서버에서 다시 읽음(카드는 바꾸지 않음).
- Produces: `itemsChangedSince() -> bool` = `!planSame(card.plan, card.ai)` (Task 5의 버전 누르기도 이것으로 묻는다).

- [ ] **Step 1: Write the node scenarios** in `tests/viewer_create_logic.js` (`itemedit.js`를 스크립트 목록에 더한다):
  - `itemedit-open`: 목록에서 `pickListItem` → `#btn-items-edit` 클릭(=`openItemEditor`) → `mode == "itemedit"`, 탭 눌림 `bodyitems`, 카드가 `#items-card`에(저장된 움직임: 「지금 있는 움직임」), 카드 안에 `data-act="save"` 없음, 프리뷰 POST 본문 `alone === true`, 답 `box`가 `#item-overlay`의 `viewBox`. 전환 「아바타에 입혀 보기」 → 다음 프리뷰 `alone === false`. (지금의 `item-card` 카드 확인들 — 「지금 그대로」, 쪽 동그라미, AI 카드의 `esc` · 핵심 — 을 이 장면으로 옮긴다.)
  - `itemedit-leave`: 카드에서 ✕ 하나 → 탭 단추 클릭 흉내(`main.js` 핸들러와 같은 조건 함수 `itemEditLeaveOk`)에 `confirmAnswer=false` → `mode`가 그대로 `itemedit`, 카드 유지; `true` → 목록 탭; 바꾼 것 없이 나가면 묻지 않음(`confirms` 0).
  - `itemedit-save`: 받은 연출안(fake) 카드에서 p2 ✕ → 「저장」(`#btn-itemedit-save`) → 저장 POST 본문 `plan` · `request`(카드의 요청), 저장 뒤 카드 부분이 `["p1"]`, `base` 참, `itemsChangedSince() === false`, 카드는 여전히 `fromAi`.
  - 기존 `item-acts` · `item-ask` 장면은 `openItemEditor`로 연 뒤 같은 확인을 하도록 앞부분만 고친다(카드의 `save` 행동은 `#btn-itemedit-save`로).
- [ ] **Step 2: Run** `tests/test_motion_create_page.py -k item` → FAIL.
- [ ] **Step 3: Implement** `#panel-itemedit` 마크업(왼쪽 `#itemedit-stage`: 전환 단추 두 개 · 프리뷰 · 재생 막대 · 「모션 재생」 · `#items-status`; 가운데: `#items-request` · `#btn-items-plan` · 연결 줄 · `#items-card`; 오른쪽: 아이템 칸 `#itemedit-item`(썸네일 · 이름 · `accessoryMotionText` 요약), `#itemedit-block`(저장을 막는 이유), `#btn-itemedit-save`(주) · `#btn-itemedit-revert`, 내보내기 단추 자리(Task 5), `#itemedit-history`(Task 5)), 맨 위 「← 목록」 링크 `#itemedit-back`. 기존 `#items-request` 등 id는 그대로 옮긴다(이름을 바꾸지 않는다). `itemedit.js`에 Interfaces의 함수들. `setMode`: `itemedit`이면 `wide` 아님(3단 자체 배치), `#player` 보임, 툴바 숨김, `itemEditPlaceStage(mode === "itemedit")`.
- [ ] **Step 4: Update the Chrome test** `tests/viewer_items.js`: 목록 → 칸 클릭 → `#items-actions` 보임 → 「생성」/「수정」 → 편집 화면에서 지금의 확인(접기 · 코멘트 Tab · 쪽 초점 · 박스 고르기 · 저장 막기 · 연출안 받기 · 다시 생성 묻기) + 「← 목록」에서 바꾼 카드면 `confirm`(puppeteer `page.on('dialog')`로 dismiss → 편집 화면에 남음). `tests/test_viewer.py`의 `items_plan_card` 기대값을 맞춘다. `every_tab`의 패널 맵에 `itemedit`은 탭 단추가 없으므로 그대로.
- [ ] **Step 5: Run** `tests/test_motion_create_page.py`, `tests/test_viewer.py -k "items_plan_card or every_tab"` → PASS.
- [ ] **Step 6: Docs** — `docs/item-motion.md` 1절을 「목록 → 하단 바 → 편집 화면」 흐름, 프리뷰 전환, 저장 뒤 카드 유지, 나갈 때 묻기로 고친다.
- [ ] **Step 7: Commit** — `"Item editor: 생성 or 수정 opens the item in a three-column editor with the item alone on the preview"`.

---

### Task 5: 편집 화면의 이력 · 내보내기 · 재생 (화면)

**Files:**
- Modify: `catalog/studio/itemedit.js`, `catalog/studio/items.js` (`pollItemPlan`이 `draftId`를 이력에 더함; 연출안 요청 본문에 `from`), `catalog/viewer.html`, `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`

**Interfaces:**
- Consumes: Task 2의 `draftId` · `from` · `GET /api/item-drafts/<id>`, Task 4의 `itemsChangedSince`.
- Produces: `itemVersions` = `[{v, id, kind: "plan"|"save", request, created, plan}]` (열 때 `[]`), `itemVersionShown` (v 또는 0 = 「저장된 움직임」).
- Produces: `renderItemVersions()` → `#itemedit-history`: 맨 위 「저장된 움직임」 줄(`data-v="0"`), 그 아래 최근 것부터 「v2 · 14:05 · 연출안 · 날개를 크게」(저장 버전은 「저장」 표시), 지금 버전 `.selected`, 글은 `esc`.
- Produces: `showItemVersion(v)` — `itemsChangedSince()`면 묻고, 카드 := 그 버전의 연출안(`fromAi: kind === "plan"`, `request`), 0이면 저장된 움직임 카드; 프리뷰 다시.
- Produces: 연출안 · 다듬기 POST 본문에 `from: <지금 버전의 id>`(0이면 없음); 저장 POST 본문에 `request` · `from`; 받은 `draftId`로 버전 추가 · 그 버전이 지금 버전.
- Produces: `#btn-itemedit-export` 「Lottie 내보내기」 · `#btn-itemedit-gif` 「GIF로 내보내기」: 지금 프리뷰의 Lottie(`itemsLottie`, 프리뷰 답을 기억)를 `api/export/lottie` `{motion: "<item>_item", lottie}` · `api/motion-create/export-gif` `{motion: "<item>_item", lottie}`, 끝나면 `noteSaved("Lottie를 저장했습니다", saved.path)` · `noteSaved("GIF를 저장했습니다", saved.path)`, 실패는 `toast("내보내지 못했습니다: " + e.message)`, 프리뷰가 없거나 하나가 도는 동안 둘 다 막힘. 「모션 재생」은 `itemsLottie`가 없으면 막힘.

- [ ] **Step 1: Write the node scenarios**:
  - `itemedit-versions`: 편집 화면 열기 → 이력에 「저장된 움직임」만 → 연출안 받기(fake, `draftId` "i1") → 버전 v1 `.selected`, 본문에 `from` 없음 → 다듬기 → 본문 `from: "i1"`, v2(`draftId` "i2") → v1 누르기(카드 바꾼 것 없음: 묻지 않음) → 카드가 v1의 연출안 · `fromAi` → 카드에서 ✕ 후 v2 누르기에 `confirmAnswer=false` → v1 그대로 → 「저장된 움직임」 누르기(`confirmAnswer=true`) → 저장된 카드. 저장 → 본문 `from` = 지금 버전 id, v3 「저장」 표시. 이력 HTML에 AI 요청 글이 `esc`(요청에 `<b>` 넣어 확인).
  - `itemedit-export`: 프리뷰 전 단추 막힘 → 프리뷰 뒤 「Lottie 내보내기」 → `api/export/lottie` 본문 `{motion: "backitem004_item", lottie: <프리뷰 Lottie>}`, `seen.notes`에 `{text: "Lottie를 저장했습니다", path: ...}`; GIF 같음; 내보내는 동안 둘 다 막힘; 실패는 토스트.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** 위 Interfaces (fake `fetchJson`에 `api/item-drafts/…`가 필요 없게: 버전의 연출안은 받을 때의 답을 기억한다; 히스토리에서 열 때만 GET).
- [ ] **Step 4: Run** `tests/test_motion_create_page.py` → PASS.
- [ ] **Step 5: Commit** — `"Item editor: its versions listed as 이력 to go back to, and the preview exported as a Lottie or a GIF"`.

---

### Task 6: 히스토리 탭에 아이템 작업 (화면) + 문서 · 전체 시험

**Files:**
- Modify: `catalog/studio/history.js`, `catalog/studio/itemedit.js` (`openItemWork(work, v)`), `tests/viewer_create_logic.js` (`history-items` 장면, 가짜 `api/item-drafts` · `api/item-drafts/<id>`), `tests/test_motion_create_page.py`
- Docs: `docs/item-motion.md`(구조 표 · 시험 목록 · 이력), `docs/motion-creator.md`의 히스토리 절, `CLAUDE.md`의 「모션 만들기」 히스토리 줄과 「액세서리 모션」의 아이템 탭 문단

**Interfaces:**
- Consumes: Task 2의 GET 두 개, Task 5의 `itemVersions` · `showItemVersion`.
- Produces: `renderHistoryTab`이 두 목록을 함께 받음(`Promise.allSettled`); 작업마다 `kind: "motion" | "item"`; 최근 것부터 합침(마지막 버전 `created`). 한쪽 실패: 다른 쪽을 보이고 `#history-status`에 「아이템 히스토리를 불러오지 못했습니다: <이유>」 또는 「모션 히스토리를 불러오지 못했습니다: <이유>」. 둘 다 404면 지금의 서버 다시 켜기 문구, 둘 다 비면 `HISTORY_EMPTY`.
- Produces: 아이템 줄: 베이스 자리에 「<slotLabel> · <item>」, 첫 요청, v1~vN, `<span class="create-tag">아이템</span>`, 저장 버전이 있으면 「저장됨」(이름 없이). 버전 줄 「vK · HH:MM · <request>」.
- Produces: `openItemWork(work, v)` — 각 버전을 `GET api/item-drafts/<id>`로 읽고(읽지 못한 것은 빼고 토스트, 아바타 쪽과 같은 문구 규칙), 편집 화면을 그 아이템으로 열고 `itemVersions` = 읽은 것, 누른 버전(없으면 마지막)을 보인다. 지금 편집 화면에 바꾼 카드가 있으면 먼저 묻는다.

- [ ] **Step 1: Write the node scenario** `history-items`: 가짜 목록 둘(아바타 작업 하나, 아이템 작업 하나: 아이템 쪽이 더 최근) → 줄 순서 아이템 · 아바타, 아이템 줄에 「백아이템 · backitem004」 · 「아이템」 · 「저장됨」, 글 `esc`; 아이템 쪽 실패(500) → 아바타 줄만 + 상태 줄 문구; 아이템 줄 누르기 → `mode == "itemedit"`, `itemVersions.length` = 버전 수, 마지막 버전 보임; 버전 하나가 404면 빼고 토스트. 기존 `history-list` · `history-open` 장면의 확인은 그대로 통과(가짜 `api/item-drafts`가 빈 목록을 준다).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** 위 Interfaces.
- [ ] **Step 4: Run** `tests/test_motion_create_page.py` → PASS.
- [ ] **Step 5: Docs** (Files의 문서들).
- [ ] **Step 6: Run the full suite** `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider` → 모두 PASS.
- [ ] **Step 7: Commit** — `"History tab: an item's versions are listed as a work beside the avatar motions and open in the item editor"`.
