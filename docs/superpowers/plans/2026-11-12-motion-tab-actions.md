# 모션 탭 모션별 메뉴 · 휴지통 · 만들기의 Lottie 가져오기/내보내기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모션 탭에서 고른 모션을 하단 메뉴바로 편집 · 삭제(휴지통) · 생성하고, 만들기 화면에서 시안을 Lottie로 바로 내보내고 Lottie를 베이스(표식 있음)나 참고 이미지(표식 없음)로 가져온다.

**Architecture:** 서버(`tools/studio_server.py`)가 내보내는 모든 Lottie의 `meta.avatarStudio`에 원래 모션 데이터를 넣고, `POST /api/motion-create/import`가 그것을 읽어 임시 베이스(`import:<id>`, `build/motion_imports/`)로 보관한다. 베이스 이름을 읽는 곳은 모두 `base_motion(name)` 하나를 거친다. 디자이너 모션 삭제는 `user_motions.trash`로 `.trash/`에 옮기고 복구 · 영구 삭제한다. 화면은 `motion.js`(카드 선택 · 하단 메뉴바 · 휴지통), `jobs.js`(관리의 초기화), `create.js`(가져오기 · 내보내기 · `editMotion`)를 고친다.

**Tech Stack:** Python 3(서버 · 파이프라인, pytest), 브라우저 JS(전역 스크립트, lottie-web), node 시나리오(`tests/viewer_create_logic.js`), puppeteer 브라우저 시험(`tests/test_viewer.py`).

**Spec:** `docs/superpowers/specs/2026-11-12-motion-tab-actions-design.md`

## Global Constraints

- 작업은 main에서 한다(브랜치 · 작업 폴더를 만들지 않는다). 푸시하지 않는다.
- 파일 읽기 · 수정 · 생성은 Read/Edit/Write 도구로 한다(셸의 cat · sed · 리다이렉트로 파일을 고치지 않는다).
- 화면 글은 한국어. 코드 · 식별자 · 주석은 영어(이 저장소의 주석 문체를 따른다).
- 커밋 제목은 바뀐 동작을 영어 문장으로(예: `Motion tab: a picked motion has a bar to edit, trash or make it`). 커밋 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` 줄.
- 새 POST 엔드포인트는 `MOTION_POSTS`에 넣는다(이 서버가 아닌 `Origin`은 403, JSON이 아닌 POST는 415).
- 시험은 `user_motions/`를 보지 않는다(`AVATAR_USER_MOTIONS_DIR`은 `tests/conftest.py`가 빈 폴더로 둔다. 시험이 자기 폴더를 쓸 때도 임시 폴더).
- 가져온 데이터는 밖에서 온 값이다: 맞추지 않고 검사해서 거절한다(400, 한국어 이유). 값을 오류 문구에 그대로 인용하지 않는다(길이를 자른 이름 정도만).
- 표식: Lottie의 `meta`에 `"g": "avatar-studio"`와 `"avatarStudio": {"format": 1, "name", "label", "kind", "motion"}`. `motion`은 `motion_data.motion_to_data` 형식. 화면이 보낸 모션 데이터를 표식에 넣지 않는다(서버가 이름이나 시안 id로 찾는다).
- 가져온 베이스: `build/motion_imports/<id>.json`(환경 변수 `AVATAR_MOTION_IMPORTS_DIR`로 바꿀 수 있다, `DRAFTS_DIR`처럼), 이름 `import:<16자리 소문자 16진수>`, 최근 20개만 남긴다.
- 휴지통: `user_motions/.trash/`(`USER_MOTIONS_DIR`을 따른다). `catalog_rig.all_motions()`는 휴지통을 읽지 않는다.
- 가져오기 본문 상한: `CREATE_BODY_MAX`(24MB).

## Review Focus

1. 표식의 모션에 그림이 없는 조각 트랙이 있다(손으로 고친 파일) → 400, 베이스로 보관하지 않는다. (Task 4 시험)
2. 보관한 가져온 베이스가 20개를 넘어 지워진 뒤 그 베이스로 만들기 → 「베이스 모션을 찾지 못했습니다」로 400. (Task 4 시험)
3. 휴지통의 모션을 복구할 때 그 이름을 새 모션이 이미 쓰고 있다 → `name_2`로 복구되고 덮어쓰지 않는다. (Task 1 시험)
4. 지금 고른(재생 중 · 이어 보기 목록에 든) 모션을 지운다 → 고른 모션이 기본대기(`idle`)로 돌아가고 이어 보기 목록에서 빠진다. (Task 6 시험)
5. 표식 없는 Lottie가 장면을 그릴 수 없을 만큼 깨졌거나 첨부 이미지가 이미 3장이다 → 붙일 수 있는 만큼만 붙이고 이유를 알린다, 오류로 멈추지 않는다. (Task 5 시험)

---

### Task 1: 디자이너 모션 휴지통 (`pipeline/user_motions.py`)

**Files:**
- Modify: `pipeline/user_motions.py`
- Test: `tests/test_user_motions.py`

**Interfaces:**
- Produces:
  - `TRASH_DIR: Path` = `USER_MOTIONS_DIR / ".trash"`
  - `TRASH_ID: re.Pattern` = `u_[a-z0-9_]{1,40}-\d{8}T\d{12}` (이름 + `-` + UTC `%Y%m%dT%H%M%S%f`)
  - `trash(name: str) -> str`: `<name>.json`을 `.trash/<id>.json`으로 옮기고(기록에 `"trashed"`: ISO 시각을 더해서) id를 준다. 없는 이름은 ValueError(「그런 모션이 없습니다」).
  - `trashed() -> list[dict]`: `[{"id", "name", "label", "kind", "trashed"}]`, 지운 때가 늦은 것부터. 읽을 수 없는 파일은 빼고 stderr에 한 줄.
  - `restore(trash_id: str) -> str`: 그 기록을 모션으로 다시 저장하고(이름이 쓰이고 있으면 `_free_name`) 휴지통 파일을 지운 뒤 이름을 준다. 모르는 id는 ValueError(「휴지통에 그런 모션이 없습니다」).
  - `purge(trash_id: str) -> None`: 휴지통 파일을 지운다. 모르는 id는 같은 ValueError.

- [ ] **Step 1: 실패하는 시험 쓰기** (`tests/test_user_motions.py`, 기존 시험의 임시 폴더 방식을 따른다)
  - `test_a_trashed_motion_leaves_the_list_and_comes_back_on_restore`: save → `trash` → `load_all()`에 없음, `trashed()[0]`의 name · label · kind가 같고 `TRASH_ID.fullmatch(id)`; `restore(id)` → 같은 이름, `load_all()`에 다시 있고 `trashed() == []`.
  - `test_a_restore_onto_a_name_taken_since_keeps_both`: `u_a` 저장 → trash → `u_a`를 새로 저장 → `restore` → `"u_a_2"`, 두 파일 모두 있음(새 `u_a`의 모션 그대로).
  - `test_purge_removes_it_for_good_and_unknown_ids_are_refused`: purge 뒤 `trashed() == []`; `restore("u_x-20260101T000000000000")`과 `purge("../x")`는 ValueError(한국어).
  - `test_the_trash_is_not_a_motion_of_the_list`: `.trash/`에 파일이 있어도 `load_all()` · `labels()`에 없음.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_user_motions.py -q` → 새 시험 4개 FAIL(`trash` 없음)
- [ ] **Step 3: 구현** — id는 `TRASH_ID`로 검사한 뒤에만 경로를 만든다(경로 탐색 방지). 옮기기는 `save`처럼 임시 파일 → `os.replace`. 모듈 독스트링에 휴지통 한 단락.
- [ ] **Step 4: 통과 확인** — 같은 명령, 모두 PASS
- [ ] **Step 5: 커밋** — `User motions: a deleted motion goes to a trash it can be restored from`

### Task 2: 서버의 휴지통 동작 (`POST /api/user-motions`)

**Files:**
- Modify: `tools/studio_server.py` (`user_motion_action`)
- Test: `tests/test_motion_create_server.py` (기존 user-motions 시험 근처)
- Docs: `docs/motion-creator.md`의 엔드포인트 표 `POST /api/user-motions` 줄

**Interfaces:**
- Consumes: Task 1의 `trash`, `trashed`, `restore`, `purge`
- Produces (`POST /api/user-motions`):
  - `{"action": "delete", "name"}` → `{"deleted": name, "trashId", "job"}`: 파일은 휴지통으로(지금처럼 아이템 조각을 지우는 작업은 그대로)
  - `{"action": "trashed"}` → `{"items": [...]}` (`trashed()` 그대로)
  - `{"action": "restore", "id"}` → `{"name"}`
  - `{"action": "purge", "id"}` → `{"purged": id}`
  - 모르는 action의 오류 문구에 새 action들을 더한다.

- [ ] **Step 1: 실패하는 시험** — `test_deleting_a_user_motion_trashes_it_and_restore_brings_it_back`: delete 응답에 `trashId`, 목록(`/api/manifest`의 motions)에서 빠짐, `trashed`에 있음, restore → manifest에 다시 있음; purge 뒤 `trashed`가 빔; 기본 모션 이름(`idle`)의 delete는 지금처럼 400.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_motion_create_server.py -q -k trash` → FAIL
- [ ] **Step 3: 구현** — `user_motions_lock` 안에서 부른다.
- [ ] **Step 4: 통과 확인** — 같은 명령 PASS, 그리고 `-k user_motion` 전체 PASS
- [ ] **Step 5: 문서 · 커밋** — 엔드포인트 표 줄 고침. `Studio server: deleting a user motion trashes it, and the trash can be listed, restored and purged`

### Task 3: 내보내는 Lottie의 표식 (`export_lottie`)

**Files:**
- Modify: `tools/studio_server.py` (`export_lottie`, 새 `studio_marker`)
- Test: `tests/test_motion_create_server.py` 또는 `export_lottie`의 기존 시험이 있는 파일(`grep -rn export_lottie tests/`)
- Docs: `docs/motion-creator.md`의 `POST /api/export/lottie` 줄(표가 없으면 엔드포인트 표에 더한다)

**Interfaces:**
- Produces:
  - `MARKER_KEY = "avatarStudio"`, `MARKER_FORMAT = 1`
  - `studio_marker(motion, name: str | None, label: str, kind: str) -> dict` → `{"format": 1, "name", "label", "kind", "motion": motion_to_data(motion)}`
  - `export_lottie(body)`: body에 `"draftId"`(글)가 있으면 그 시안(`read_draft`)의 모션으로 표식(name None, label은 시안 요청의 앞 16자, kind는 베이스의 종류 또는 「동작」), 없으면 `body["motion"]` 이름의 모션(`catalog_rig.all_motions()`, label · kind는 `catalog_rig.motion_labels()`)으로. 그 이름의 모션이 없으면(지금처럼 아무 이름이나 받던 경우) 표식 없이 쓴다. 쓰는 JSON은 `{**data, "nm": motion, "meta": {**data.get("meta", {}), "g": "avatar-studio", MARKER_KEY: marker}}`.

- [ ] **Step 1: 실패하는 시험**
  - `test_an_exported_lottie_carries_its_motion_as_a_marker`: `idle`로 내보낸 파일의 `meta.avatarStudio`의 format 1 · name `idle` · `motion_from_data(motion)`가 `all_motions()["idle"]`과 `motion_to_data`로 같음, `lottie_compat.problems(파일) == []`.
  - `test_a_draft_exported_carries_the_drafts_motion`: 가짜 AI로 만든 시안을 `draftId`와 함께 내보내면 표식의 모션이 그 시안의 모션.
  - `test_a_draft_id_that_is_none_is_refused`: 없는 draftId → ValueError(한국어).
- [ ] **Step 2: 실패 확인** — 해당 시험 FAIL
- [ ] **Step 3: 구현** — `motion_labels()`의 반환 형식을 읽고 쓴다.
- [ ] **Step 4: 통과 확인** — 해당 시험과 기존 export 시험(`tests/test_viewer.py -k export` 포함) PASS
- [ ] **Step 5: 문서 · 커밋** — `Studio server: an exported Lottie carries the motion it was made of`

### Task 4: Lottie 가져오기와 임시 베이스 (`POST /api/motion-create/import`, `base_motion`)

**Files:**
- Modify: `tools/studio_server.py`
- Test: `tests/test_motion_create_server.py`
- Docs: `docs/motion-creator.md` 엔드포인트 표에 새 줄, 「베이스」 설명에 가져온 베이스

**Interfaces:**
- Consumes: Task 3의 `MARKER_KEY`, `MARKER_FORMAT`
- Produces:
  - `IMPORTS_DIR = Path(os.environ.get("AVATAR_MOTION_IMPORTS_DIR") or ROOT / "build" / "motion_imports")`, `IMPORTS_KEEP = 20`, `IMPORT_BASE = re.compile(r"import:[0-9a-f]{16}")`
  - `import_lottie(body) -> dict`: `{"lottie": {...}}`를 읽어
    - 표식 없음 → `{"reference": True, "label": <nm 앞 40자 또는 "">}`
    - 표식 있음 → 검사(format == 1, label은 공백이 아닌 40자 이하 글이고 줄바꿈 · 제어 문자 없음, kind는 `user_motions.KINDS` 중 하나 아니면 「동작」, name은 None 또는 `MOTION_NAME`, motion은 `motion_from_data`로 읽히고 `user_motions._check_graphics(motion, data["motion"].get("graphics"))` 통과). 이름의 모션이 `all_motions()`에 있고 `motion_to_data`가 같으면 `{"base": name, "label", "known": True}`. 아니면 id = sha256(정렬한 JSON)[:16], `IMPORTS_DIR/<id>.json`에 `{"label", "kind", "motion"}`를 쓰고 가장 오래된 것부터 20개만 남긴 뒤 `{"base": "import:<id>", "label", "known": False, "frames": motion.frames}`.
    - 읽을 수 없는 표식 → ValueError(한국어, 「가져온 Lottie의 모션 데이터를 읽을 수 없습니다」로 시작)
  - `base_motion(name: str) -> Motion | None`: `IMPORT_BASE`에 맞으면 그 파일의 모션(없으면 None), 아니면 `all_motions().get(name)`.
  - `_clean_ask`, `compared`, `revert_draft`의 베이스 찾기를 `base_motion`으로 바꾼다(없으면 지금과 같은 오류 문구).
  - `user_motion_action` save: 시안의 base가 `import:`이면 저장하는 기록의 base는 None.
  - `MOTION_POSTS`에 `"/api/motion-create/import"`, 본문 상한 `CREATE_BODY_MAX`, 라우팅 표에 `import_lottie`.

- [ ] **Step 1: 실패하는 시험**
  - `test_a_marked_lottie_becomes_an_imported_base_that_makes_a_draft`: Task 3처럼 내보낸 Lottie의 표식에서 name을 None으로 바꿔 import → `base`가 `import:`로 시작, 가짜 AI 만들기(`POST /api/motion-create` base=그것)가 시안을 만들고 미리보기가 됨, 그 시안 저장 기록의 base는 None.
  - `test_a_lottie_of_a_motion_here_picks_that_motion`: `idle`로 내보낸 Lottie → `{"base": "idle", "known": True}`, 파일을 쓰지 않음.
  - `test_a_lottie_without_a_marker_is_for_reference`: 표식 없는 Lottie → `reference` True.
  - `test_a_marker_with_a_stray_graphic_track_is_refused`: 표식 모션의 bones에 `g_none_1` 같은 그림 조각 트랙 → 400, 파일 없음. (Review Focus 1)
  - `test_only_the_last_twenty_imports_are_kept_and_a_gone_one_is_said`: 서로 다른 모션 21개 import → 파일 20개, 첫 것으로 만들기 → 400 「베이스 모션을 찾지 못했습니다」. (Review Focus 2)
  - `test_the_import_takes_only_this_servers_json`: 다른 Origin 403, JSON 아님 415.
- [ ] **Step 2: 실패 확인** — `-k import` FAIL
- [ ] **Step 3: 구현** — 시험이 쓰는 폴더는 `AVATAR_MOTION_IMPORTS_DIR`(conftest가 drafts처럼 임시로 두는지 보고, 없으면 conftest에 더한다).
- [ ] **Step 4: 통과 확인** — `tests/test_motion_create_server.py` 전체 PASS
- [ ] **Step 5: 문서 · 커밋** — CLAUDE.md 「모션 만들기」에 한 줄(가져온 베이스는 `import:<id>`, 베이스 찾기는 `base_motion` 한 곳). `Studio server: a Lottie handed in is the base of a make when it carries its motion, else a reference`

### Task 5: 만들기 화면의 Lottie 가져오기 · 내보내기, `editMotion`, 저장은 늘 새 이름

**Files:**
- Modify: `catalog/studio/create.js`, `catalog/viewer.html`
- Test: `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`, 새 `tests/viewer_lottie_frames.js` + `tests/test_viewer.py`의 시험 하나
- Docs: `docs/motion-creator.md` 만들기 화면 절차(가져오기 · 내보내기), 시험 목록

**Interfaces:**
- Consumes: Task 3(`api/export/lottie`의 `draftId`), Task 4(`api/motion-create/import`)
- Produces (create.js 전역):
  - `editMotion(name: string) -> void`: 만들기 화면을 열고(`setMode("create")`) 이어서 고치기 · 카드를 닫고, 베이스 칸을 그 모션으로, 기호는 「선택 안 함」, 요청 칸에 포커스. Task 6이 부른다.
  - `createImports: Map<string, string>` (베이스 값 `import:<id>` → 표시 이름). `renderCreateBase`가 목록 끝에 「가져옴」 묶음으로 「가져옴: <이름>」을 더한다. 페이지 상태라 새로고침하면 사라진다.
  - `lottieFrames(data: object, at: number[]) -> Promise<{mediaType, data, name, url}[]>`: lottie-web(svg)로 각 비율의 장면을 그려 PNG(긴 변 1024px 이하)로. 그릴 수 없는 장면은 뺀다.
  - `importLottie(file: File) -> Promise<void>`: 24MB 넘으면 거절, JSON이 아니면 「Lottie(JSON)를 읽지 못했습니다」. `POST api/motion-create/import`. `base` → (known이 아니면 `createImports`에 더하고) 베이스 칸에서 고른다, 「<이름>을 베이스로 가져왔습니다」. `reference` → `lottieFrames(data, [0.25, 0.5, 0.75])`를 남은 첨부 자리만큼 `createImages`에 더하고 「베이스로 쓸 수 없는 Lottie라 장면 N장을 참고 이미지로 붙였습니다」(자리가 없으면 「이미지는 3장까지…」, 장면을 못 그리면 「장면을 그리지 못했습니다」). (Review Focus 5)
  - 버튼: 베이스 칸 아래 `#btn-create-import`(「Lottie 가져오기」) + 숨은 `#create-import-file`(accept `application/json,.json`). 요청 칸에 끌어다 놓은 `.json` 파일은 `importLottie`로(이미지는 지금처럼).
  - `#btn-create-export`(「Lottie 내보내기」, 「이 모션으로 저장」 옆): 보이는 시안의 미리보기 Lottie(`createPreviews`에 있으면 그것, 없으면 받아서)를 `POST api/export/lottie {motion: "draft_v<v>", lottie, draftId}`. 보이는 시안이 없거나 미리보기가 없으면 막힘. 끝나면 저장 경로를 토스트.
  - `saveDraft`: 이름이 이미 있으면 덮어쓰기를 묻지 않고 다른 이름을 묻는다(`replace`를 보내지 않는다).

- [ ] **Step 1: 실패하는 시험** (node 시나리오, `sandbox.fetchJson`에 `api/motion-create/import` · `api/export/lottie` 답을 더하고 `lottieFrames`는 시나리오에서 바꿔 끼운다)
  - `import-base`: 가져오기 → 베이스 칸에 `import:abc` 옵션과 「가져옴: 불꽃」, 골라짐; 바로 만들기 본문의 base가 `import:abc`; `known` 답이면 옵션을 더하지 않고 그 이름을 고름.
  - `import-reference`: 첨부 1장일 때 장면 3장 중 2장만 붙고 그 이유 토스트; 장면 0장이면 「장면을 그리지 못했습니다」.
  - `export-draft`: 내보내기 본문 `{motion: "draft_v1", lottie, draftId: "d1"}`, 시안이 없으면 버튼이 막힘.
  - `save-new-name`: 이름이 겹치는 400 뒤 `replace` 없이 다른 이름으로 다시 보냄.
  - `edit-motion`: `editMotion("wave")` → 모드 create, 베이스 칸 `wave`, 이어서 고치기 없음, 기호 "".
  - 브라우저: `tests/viewer_lottie_frames.js`가 실제 Chrome에서 작은 Lottie(시험이 만든 사각형 하나)로 `lottieFrames`를 불러 PNG 3장(`data:image/png` 아님: base64 `data`, mediaType `image/png`)이 나오는지.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_motion_create_page.py -q` 새 시험 FAIL
- [ ] **Step 3: 구현**
- [ ] **Step 4: 통과 확인** — `tests/test_motion_create_page.py` 전체, `tests/test_viewer.py -k "makers or lottie_frames"` PASS
- [ ] **Step 5: 문서 · 커밋** — `Motion maker: a draft is exported as a Lottie, and a Lottie is taken in as the base or as reference frames`

### Task 6: 모션 탭의 하단 메뉴바 · 휴지통 · 상단 정리

**Files:**
- Modify: `catalog/studio/motion.js`, `catalog/studio/jobs.js`, `catalog/studio/create.js`(모션 파일 내보내기 · 삭제 · 가져오기 함수와 핸들러를 뺀다), `catalog/viewer.html`
- Test: 새 `tests/viewer_motion_actions.js` + `tests/test_viewer.py`의 시험(임시 `AVATAR_USER_MOTIONS_DIR`에 `user_motions.save`로 만든 디자이너 모션 하나를 두고 `run_server(store, extra_env=...)`)
- Docs: `docs/motion-creator.md`의 저장 · 목록 절(모션 탭에서 하는 일), CLAUDE.md 「모션 만들기」 한 줄

**Interfaces:**
- Consumes: Task 2의 user-motions 동작, Task 5의 `editMotion`
- Produces:
  - 카드 클릭은 생성되지 않은 카드도 고른다(`rigMotion = name`; 재생할 수 없으면 프리뷰는 쉬는 자세). 관리 · 내보내기 · 이어 보기 중에는 지금처럼.
  - `#motion-actions`(카드 목록 아래, 패널 아래쪽에 붙는 바): 고른 모션의 이름 · 표시 이름, `#btn-motion-edit`(「편집」 → `editMotion(name)`), `#btn-motion-trash`(「삭제」, 기본 모션이면 막히고 title 「기본 모션은 지울 수 없습니다」), `#btn-motion-gen`(재생할 수 없으면 「생성」, 있으면 「다시 생성」 → `startJob({motions: [name], force: true})`; 얼굴이 지원되지 않거나 작업 중이면 막힘). 관리 · 내보내기 · 이어 보기 중에는 숨김.
  - 삭제: 확인(「휴지통으로 옮깁니다. 휴지통에서 복구할 수 있고, 아이템마다 만든 조각은 지워집니다」) → `delete` → 고른 모션이면 `idle`로, 이어 보기 목록 · 체크에서 빠짐(Review Focus 4), 휴지통 수 갱신, 조각 삭제 작업을 지금처럼 따라감.
  - `#btn-trash`(「휴지통 (n)」, 상단 줄의 「가져오기」 자리) → `#motion-trash` 목록(표시 이름 · 이름 · 지운 때, 「복구」, 「영구 삭제」(확인)). 비면 「휴지통이 비어 있습니다」. 복구하면 목록 · 수 갱신과 「복구했습니다: <이름>. 생성하면 재생됩니다」.
  - 없애는 것: `#btn-import-motion`, `#import-motion-file`, 카드의 `.user-acts`(내보내기 · 삭제), `exportUserMotion`, `deleteUserMotion`, 가져오기 핸들러.
  - 관리의 `#btn-del-picked` 글을 「초기화」(개수 붙으면 「초기화 (n)」), title 「선택한 모션의 생성된 조각을 지웁니다(모션은 목록에 남습니다)」, `deleteMotions`의 확인 문구를 「…모션을 초기화할까요?」로.

- [ ] **Step 1: 실패하는 브라우저 시험** `test_the_motion_tab_bar_edits_trashes_and_makes_a_motion`:
  - 생성되지 않은 카드를 누르면 고른 표시와 메뉴바, 버튼 「생성」; 기본 모션(`idle`)에서 「삭제」가 막힘.
  - 「편집」 → 만들기 화면, 베이스 칸이 그 모션.
  - 디자이너 모션을 고르고 이어 보기에 넣은 뒤 「삭제」(confirm은 시험이 받아들임) → 카드 없음, 고른 모션 `idle`, `#btn-trash`가 「휴지통 (1)」, 휴지통 목록에 한 줄; 「복구」 → 카드가 다시 있음, 「휴지통 (0)」.
  - `#btn-import-motion`과 `.user-acts`가 없음, 관리 바의 버튼이 「초기화」.
  - 페이지 오류 없음.
- [ ] **Step 2: 실패 확인** — `.venv/bin/python -m pytest tests/test_viewer.py -q -k motion_tab_bar` FAIL
- [ ] **Step 3: 구현** — 기존 시험이 「가져오기」 · 「삭제」 글을 읽으면 함께 고친다(`grep -rn "btn-import-motion\|btn-del-picked\|user-acts" tests/`).
- [ ] **Step 4: 통과 확인** — `tests/test_viewer.py` 전체 PASS
- [ ] **Step 5: 문서 · 커밋** — `Motion tab: a picked motion has a bar to edit, trash or make it, and trashed motions can be restored`

### Task 7: 전체 확인

- [ ] **Step 1:** `.venv/bin/python -m pytest tests/ -q` 전체 PASS(약 15분)
- [ ] **Step 2:** 문서의 시험 목록(`docs/motion-creator.md`의 시험 절)에 이번 시험들을 더하고, 알려진 한계에 「표식은 이번 작업 이후에 내보낸 Lottie부터 있다」 · 「가져온 베이스는 서버에 최근 20개만 남는다」를 적는다. 커밋 `Docs: the motion tab's bar, the trash and the maker's Lottie in and out`.
