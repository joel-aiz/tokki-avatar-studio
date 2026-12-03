# Lottie 릴리즈 얼굴: 인상 × 모션 하나 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 릴리즈의 얼굴 항목을 카탈로그 표정 24개 대신 인상 그룹 4개로 만들고, 모션마다 id `faceexpression00N-<모션>`을 발급하며, 보기 페이지는 인상 4개만 나열한다.

**Architecture:** `pipeline/lottie_release.py`의 대상 목록에서 `faceexpression` 슬롯을 그룹 단위로 바꾼다. 그룹 항목은 그룹의 `defaultItemId` 조각으로 파츠를 만들고, 파일 경로와 보기 데이터 키는 모션별 id를 쓴다. 보기 페이지(`catalog/release/viewer.js`)는 선택은 카탈로그 아이템(그룹의 기본 아이템)으로 두고, 얼굴 기록을 그룹으로 찾는다.

**Tech Stack:** Python 3 (pytest), 브라우저 JS(lottie-web), Node + puppeteer-core 페이지 시험.

**Spec:** `docs/superpowers/specs/2026-12-03-lottie-release-face-per-motion-design.md`

## Global Constraints

- 얼굴 id: `f"{group}-{motion}"`, 그룹은 카탈로그 `slots.faceexpression.itemGroups`의 키(`faceexpression001`…).
- 그룹의 원본 아이템: 그룹의 `defaultItemId`가 슬롯 아이템에 있으면 그것, 아니면 `group`이 같은 첫 아이템.
- `release.json` `format`은 1 유지. 얼굴 항목: `"item": <group>`, `"group": <group>`, `"source": <원본 아이템 id>`, `"ids": {motion: id}`. 다른 필드는 지금과 같다.
- 파일: `lottie/<motion>/faceexpression/<id>/<layerKey>.lottie`(변형은 `@<type>` 그대로). 보기 데이터 키: `faceexpression/<id>/<stem>`.
- 모션 이름에 `-`가 있으면 `build_release`가 아무것도 쓰기 전에 ValueError(한국어).
- 카탈로그 `-01`~`-06` 아이템은 목록에 넣지 않는다. 그룹이 없는 얼굴 아이템(그룹 밖)은 지금처럼 아이템 하나로 둔다.
- 저장소의 기존 스타일(영어 주석·독스트링, 한국어 사용자 문구)을 따른다.

## Review Focus

- `items=`로 카탈로그 얼굴 아이템(`faceexpression001-03`)을 넘긴 호출: 그 그룹의 항목 하나로 바뀌어야 한다(같은 그룹 둘이면 하나).
- 주소의 선택이 `faceexpression001-03`인 채로 페이지를 열 때: 인상 1 버튼이 선택돼 보이고 얼굴이 그려져야 한다.
- 타입 조합(`@tub` 변형)에서 얼굴 파츠 키가 모션별 id로 찾아져야 한다.
- 썸네일: 그룹 버튼은 원본 아이템의 썸네일을 보인다.
- 마크(「신규」 등): 그룹 구성원 중 하나라도 있으면 그룹 항목에 붙는다(합집합).

---

### Task 1: 릴리즈 목록과 파일을 인상 그룹 단위로

**Files:**
- Modify: `pipeline/lottie_release.py` (`_targets`, `build_release`, `_write_parts`/`_write_variant` 호출의 경로 아이템, 독스트링)
- Test: `tests/test_lottie_release.py`

**Interfaces:**
- Produces: `face_groups(catalog) -> [(group, source_item)]`, `face_id(group, motion) -> str`, 목록 얼굴 항목의 `group`·`source`·`ids`.

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_lottie_release.py`, 기존 fixture로 작은 릴리즈를 만드는 시험 옆에)
  - `test_a_face_is_one_item_a_group_with_an_id_a_motion`: 릴리즈의 `faceexpression` 항목이 카탈로그 그룹 수와 같고, 각 항목 `item == group`, `ids[m] == f"{group}-{m}"`, 파츠 `file`이 `lottie/<m>/faceexpression/<group>-<m>/`로 시작, 디스크에 있음, 카탈로그 아이템 id(`…-01`)인 얼굴 항목이 없음.
  - `test_the_group_is_made_of_its_default_item`: 그룹 항목의 파츠 Lottie가 `item_parts(..., "faceexpression", source, m)`와 같다.
  - `test_a_motion_name_with_a_dash_is_refused`: `-`가 든 모션 이름이면 ValueError, 폴더에 아무것도 없음(`check_motions`를 우회해야 하면 monkeypatch).
  - `test_face_items_passed_are_their_groups`: `items=[("faceexpression","<그룹>-01"),("faceexpression","<그룹>-03")]`이면 그 그룹 항목 하나.
  - 페이지 데이터 키(`data/parts-<m>.js`)에 `faceexpression/<group>-<m>/faceexpression`이 있다.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_lottie_release.py -k "face or dash" -q` → 실패 확인.
- [ ] **Step 3: 구현.** `_targets`는 얼굴 슬롯을 그룹마다 `(FACE, group)` 하나로 낸다(그룹 밖 아이템은 그대로). 기록에 `group`·`source`·`ids`를 넣고, `item_supported`·`item_type`·`item_parts`·마크·썸네일은 `source`(마크는 구성원 합집합)로 부른다. `_write_parts`/`_write_variant`의 경로·키 아이템 인자에 `ids[motion]`을 넘긴다. 모션 이름 검사는 다른 ValueError들과 같은 자리에서.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/test_lottie_release.py -q` 통과. 기존 시험 중 얼굴 아이템 개수·id를 가정한 것은 새 규칙에 맞게 고치되, 어떤 시험을 왜 고쳤는지 보고에 적는다.
- [ ] **Step 5: 커밋** `Lottie release: a face is one item for each impression, named <group>-<motion>`

### Task 2: 보기 페이지는 인상 4개만

**Files:**
- Modify: `catalog/release/viewer.js`
- Modify: `tests/viewer_release_page.js` (필요하면 얼굴 버튼 정보 출력), `tests/test_viewer_release.py`

**Interfaces:**
- Consumes: 목록 얼굴 항목의 `group`·`source`·`ids`(Task 1).

- [ ] **Step 1: 실패하는 시험**(`tests/test_viewer_release.py`): 릴리즈 페이지의 얼굴 칸 버튼이 그룹 수만큼이고 각 버튼의 `data-item`은 그룹의 원본 아이템, 이름은 그룹 이름(`인상 1`); 다른 그룹 버튼을 누르면 얼굴 파츠 키가 `faceexpression/<그 그룹>-<모션>/`로 바뀜; 주소 선택이 `<그룹>-03`이어도 그 그룹 버튼이 선택됨.
- [ ] **Step 2:** 시험 실행 → 실패 확인.
- [ ] **Step 3: 구현.** 얼굴 기록 찾기: 카탈로그 얼굴 아이템의 `group`으로 목록 항목을 찾는 함수 하나(`recordFor(slot, itemId)`)를 두고 `recordOf.get` 쓰는 곳(`undrawable`, `cell`, `refreshItems`, `listed`)이 이것을 쓴다. `listed(FACE)`는 각 그룹의 `source` 아이템만. `visibleParts`의 비교·`keyOf`는 얼굴이면 그룹과 `ids[name]`을 쓴다. 버튼 이름은 그룹 이름, title에 `ids[motion]`. 선택 표시는 그룹이 같으면 선택.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/test_viewer_release.py -q` 통과.
- [ ] **Step 5: 커밋** `Lottie release page: the face picker lists the four impressions`

### Task 3: 문서와 실제 폴더 확인

**Files:**
- Modify: `docs/lottie-release.md`(목록 형식 절, 보기 페이지 절, 서비스 절: id 규칙, 그룹 하나에 파츠 하나, 모션 중 `-0N` `.lottie`를 쓰지 않음)

- [ ] **Step 1:** 문서 고침.
- [ ] **Step 2:** 전체 시험 `.venv/bin/python -m pytest tests/test_lottie_release.py tests/test_viewer_release.py tests/test_lab.py -q` 통과.
- [ ] **Step 3:** 실제 카탈로그로 `wave` 릴리즈를 스크래치 폴더에 만들어 얼굴 항목 4개·파일 4개(+변형)·실패 0을 확인하고, 페이지에서 인상 1~4를 눌러 오류 없음을 확인.
- [ ] **Step 4: 커밋** `Lottie release docs: a face is named by its impression and the motion`
