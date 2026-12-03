# Lottie 릴리즈 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모션 탭에서 고른 모션을 모든 아이템의 파츠(카탈로그 레이어)별 `.lottie`와 서비스용 목록(`release.json`)과 조합 보기 페이지가 든 폴더로 내보내는 「Lottie 릴리즈」를 만든다. 몸 앞으로 오는 팔(`think`, `thanks`)과 디자이너가 만든 모션은 시작하지 않고 안내한다.

**Architecture:** 파이썬 모듈 `pipeline/lottie_release.py`가 저장소(`rigged/`)의 조각에서 파츠 Lottie를 만든다(`fragments.compose_layers`를 아이템 하나씩 부르고 카탈로그 레이어 · `band`로 묶는다). 서버는 확인 엔드포인트와 작업(`release`: 생성 → 조립)을 더한다. 화면은 선택 바에 「Lottie 릴리즈」를 더하고, 보기 페이지는 스튜디오의 선택 · 규칙 계산(`avatar.js`의 순수 구간을 `avatar-core.js`로 빼서 같은 파일)으로 파츠 플레이어를 `band` 순서로 겹친다.

**Tech Stack:** Python(`pytest`, `rlottie_python`, `numpy`, `zipfile`), 스튜디오 서버(`tools/studio_server.py`), 브라우저 JS(classic script, lottie-web 로컬 복사), `puppeteer-core` + Chrome 시험(`tests/viewer_*.js`).

**Spec:** `docs/superpowers/specs/2026-12-02-lottie-release-design.md`

## Global Constraints

- 커밋 · 푸시는 하지 않는다(사용자가 요청할 때만). 작업별 검토 자료는 작업 전 파일 복사와의 diff로 만든다.
- 두 기능의 이름을 섞지 않는다: **Lottie 내보내기**(지금 편집 중인 조합) / **Lottie 릴리즈**(모든 아이템의 파츠). 단추 · 알림 · 폴더 · 문서 모두.
- 서비스 코드는 이 저장소에 없다. 서비스 카탈로그를 바꾸지 않는다. 지금의 Lottie 내보내기 · 조각 저장소 · 리깅 · 엔진 묶음의 결과를 바꾸지 않는다.
- 막는 모션: 정의(`motions.ALL`의 `Motion.opacity`)에 `motions.ARM_FRONT_TRACKS`의 트랙 이름이 있으면 「몸 앞으로 오는 팔」. 이 맥의 코드 모션 37개 중 `think` · `thanks`뿐이다. `user_motions/`의 모션(`u_*`)은 「미지원」. 판정은 조각 저장소를 읽지 않는다.
- 파츠 단위는 `catalog/fixes.json`을 적용한 뒤의 아이템 레이어의 (`layerKey`, `band`). 효과(`layerKey == "effect"`)는 (표정 아이템, `band`)마다 한 파츠이고, 표정 레이어와 같은 `band`의 효과는 그 파츠에 묶는다. 모든 `band`(−1 · 451 · 452 · 541 · 720 · 811 · 1000, 손에 든 아이템 628.5 · 629)는 조각에 적힌 그대로 목록에 준다.
- 한 아이템에 같은 `layerKey`의 카탈로그 레이어가 둘이면(fixes 적용 후) 그 아이템은 「미지원(레이어 중복)」. 모션 타입이 `human`이 아닌 아이템(`motion_types.type_of_selection`)도 「미지원(모션 타입)」. 이모지 · 팔레트 슬롯은 대상이 아니다.
- 파일은 dotLottie v1 `.lottie`: zip 안에 `manifest.json`(`{"version":"1","generator":...,"author":...,"animations":[{"id":"<id>","playMode":"normal"}]}`)과 `animations/<id>.json` 둘뿐. Lottie 캔버스는 545×763, 모션의 fps · 프레임. 색 그룹 이름 `<이름>#c:<id>`는 `<id>`로 고친다. 기본 팔레트 색은 구워서 낸다.
- 목록은 파츠마다 `band`(소수 가능)와 `z`(= `band` × 10을 반올림한 정수)와 보이는 조건(`visibleWhen`: 파츠의 선언값, 없으면 `catalog.visibility_defaults[layerKey]`)을 준다.
- 「생성됨」 판정은 `catalog_rig.is_current`(스튜디오와 같은 기준). 낡은 조각이나 없는 조각을 새것처럼 내지 않는다.
- 한 아이템의 실패(생성 못 함, 낡음)는 기록하고 계속한다. 폴더를 쓸 수 없는 오류와 「판정과 조각이 어긋남」(`ReleaseMismatch`)은 전체를 멈춘다.
- 시험의 겹침 기준: 파츠를 목록의 `band` 순서로 겹친 그림과 `catalog_rig.compose`의 합친 Lottie를 `rlottie`로 그려 비교해 **최대 차이 20/255 이하, 8을 넘는 픽셀 3% 이하**(측정한 최악 19.4/255, 2.5%: `rlottie`의 반올림).
- 시험은 `tests/fixtures/catalog`(0.52.5)와 `tests/test_equivalence.py`의 `store` · `SELECTIONS`(모든 모션을 생성한 조각 저장소)를 쓴다. 시험이 `user_motions/`나 이 맥의 `catalogs/`를 보지 않는다(`tests/conftest.py`가 이미 막는다).
- 사용자에게 보이는 글은 한국어. 코드 식별자는 영어. 새 npm · pip 패키지를 더하지 않는다.

## Review Focus

1. 한 아이템이 같은 `layerKey`의 카탈로그 레이어를 둘 갖는 경우(고치기 전 `hair028`의 `front_hair` 둘) → 하나로 묶여 두 그림이 동시에 그려지지 않게 「미지원(레이어 중복)」이거나 fixes로 갈린 키로 나뉘어야 한다.
2. 모션이 정의로는 가능인데 조각에 팔 사본(카탈로그에 없는 `band`의 `top` · `setup` · `body`)이 있는 경우 → 조용히 나가지 않고 `ReleaseMismatch`로 멈춘다.
3. 동물 옷 · 통형 · 다리 고정 아이템(모션 타입이 `human`이 아님)과 스페셜템 → 목록에 「미지원」으로 있고 보기 페이지에서 고를 수 없다.
4. 보기 페이지가 `file://`로 열리고 외부 주소(CDN 포함)를 부르지 않는다. 데이터는 스크립트 파일에 있다.
5. 출력 폴더를 쓸 수 없음(권한 · 없음) → 한국어 오류, 반쯤 쓴 `release.json`이 남지 않는다.

---

### Task 1: 모션 판정 (`pipeline/lottie_release.py`의 앞부분)

**Files:**
- Create: `pipeline/lottie_release.py`
- Test: `tests/test_lottie_release.py`

**Interfaces:**
- Produces:
  - `motion_status(name: str, motions: dict | None = None) -> dict` → `{"motion": name, "status": "ok" | "blocked" | "unsupported", "reason": str | None}`. `motions`는 `{name: Motion}`(기본 `catalog_rig.all_motions()`). 코드 모션(`motions.ALL`이 만드는 이름)은 `Motion.opacity`에 `ARM_FRONT_TRACKS`의 트랙이 있으면 `blocked`(`reason = BLOCKED_ARM_FRONT`), 아니면 `ok`. 이름이 `u_`로 시작하거나 코드 모션이 아니면 `unsupported`(`reason = UNSUPPORTED_USER_MOTION`). 모르는 이름은 `ValueError`.
  - `check_motions(names: list[str]) -> dict` → `{"ok": [...], "blocked": [{"motion", "reason"}], "unsupported": [{"motion", "reason"}]}`(입력 순서 유지).
  - 상수 `BLOCKED_ARM_FRONT = "몸 앞으로 오는 팔"`, `UNSUPPORTED_USER_MOTION = "디자이너가 만든 모션은 아직 릴리즈할 수 없습니다"`, `RELEASE_FORMAT = 1`.

- [ ] **Step 1: 시험을 쓴다.** `tests/test_lottie_release.py`에 `test_the_code_motions_that_bring_an_arm_in_front_are_blocked`(`think` · `thanks`는 `blocked`, `reason == BLOCKED_ARM_FRONT`), `test_every_other_code_motion_is_ok`(`motions.ALL`의 나머지 35개 전부 `ok`: 이름 목록은 `{make().name for make in motions.ALL}`에서 뽑고 하드코딩하지 않는다), `test_a_designers_motion_is_unsupported`(`motion_status("u_x", {"u_x": <Motion>})` → `unsupported`), `test_an_unknown_motion_is_a_value_error`, `test_check_motions_keeps_the_order_and_groups`(`["smile", "think", "u_x", "wave"]`).
- [ ] **Step 2: 실패하는 것을 본다.** Run: `.venv/bin/python -m pytest tests/test_lottie_release.py -v` → ImportError.
- [ ] **Step 3: 구현한다.** 판정은 `motion_defs.ALL`(`import motions as motion_defs`)이 만드는 `Motion`의 `opacity` 키와 `{n for t in motion_defs.ARM_FRONT_TRACKS.values() for n in t}`의 교집합이다. 조각 저장소와 카탈로그를 읽지 않는다.
- [ ] **Step 4: 통과를 본다.** 같은 명령 → 전부 PASS.

### Task 2: 파츠 만들기 (`item_parts`)

**Files:**
- Modify: `pipeline/lottie_release.py`
- Test: `tests/test_lottie_release.py`

**Interfaces:**
- Consumes: `catalog_rig.load_manifest`, `is_current`, `type_fragment`, `static_path`, `fragment_path`, `rig_source`, `shared_rigs`, `with_accessory_tracks`, `variant_tracks_path`, `recolor_shapes`, `CANVAS`, `FACE_SLOT`, `EYE_COVER_SLOT`; `fragments.compose_layers`, `eye_cover_opacity`, `EYE_COVER_FADE`, `FACE_ITEM_FADE`; `Catalog.item`, `catalog.visibility_defaults`, `catalog.colors`; `motion_types.type_of_selection`.
- Produces:
  - `@dataclass Part`: `slot, item, layer_key, band: float, z: int, kind: "layer" | "effect", visible_when: dict | None, lottie: dict`.
  - `item_supported(catalog, slot: str, item: str) -> tuple[bool, str | None]` → (지원, 미지원 이유). 이모지 · 팔레트 슬롯, 모션 타입이 `human`이 아닌 아이템(선택 `{slot: item}`을 기본 선택 위에 얹어 `type_of_selection(...)[0]`로 판정), `layerKey`가 같은 카탈로그 레이어가 둘인 아이템은 거짓.
  - `item_parts(catalog, manifest, slot: str, item: str, motion: str) -> list[Part]`. 조각이 낡았거나 없으면 `StalePieces(slot, item, motion)`. 반환은 `band` 오름차순(같은 `band`는 `compose_layers`가 그리는 순서의 반대: 아래에서 위).
  - `class StalePieces(Exception)`, `class ReleaseMismatch(Exception)`(Task 3에서 쓴다).

- [ ] **Step 1: 시험을 쓴다.** `test_item_parts_stack_like_the_merged_lottie`: `store`(test_equivalence) 위에서 `SELECTIONS`의 `outfit` · `face2` × 모션 `["smile", "wave", "angry", "sulky", "scared", "celebrate"]`에 대해, 선택의 `catalog.selected_items`마다 `item_parts`를 불러 `catalog.layers(selection)`가 보이는 (slot, item, layerKey)의 파츠와 표정 아이템의 효과 파츠만 고른 뒤 `band` 순서로 겹친 그림(프레임 0 · 중간, `rlottie_python`의 `render_pillow_frame`, 미리 곱한 알파 "over")이 `catalog_rig.compose`를 같은 프레임에 그린 것과 **최대 20/255 이하, 8을 넘는 픽셀 3% 이하**.
  나머지: `test_hair028_is_three_parts_front_core_back`(`hair028`의 파츠 `layer_key` 집합 == `{"front_hair", "core_hair", "back_hair"}`, `core_hair`의 `visible_when`이 `{"anySelectedHasTag": ["covers:front_hair"]}`), `test_effects_at_the_face_band_join_the_face_part_and_the_others_stay_separate`(`celebrate`의 표정 아이템: `kind == "effect"`인 파츠의 `band`가 `{-1, 452, 1000}`와 같고 720 효과는 `layer_key == "faceexpression"` 파츠에 들어 있다), `test_a_held_item_keeps_the_band_of_its_pieces`(`outfit`의 `bddeco/item002`, `celebrate`: 파츠의 `band`가 628.5 또는 629이고 `z == round(band * 10)`), `test_color_groups_are_named_by_part_id_and_the_default_colors_are_baked`(모든 파츠의 모든 그룹 `nm`에 `#c:`가 없고, `catalog.colorBindings`의 id 하나(`earL` 등)가 그룹 이름으로 있다), `test_a_part_carries_only_the_bones_it_hangs_from`(파츠 Lottie의 `ty == 3` 레이어는 부모 사슬 전부이고 그 밖의 뼈는 없다), `test_stale_pieces_raise`(`store`의 매니페스트에서 해시를 바꾼 사본으로 `StalePieces`), `test_item_supported_refuses_special_suit_and_duplicate_layers`(스페셜템 · `motion_types.suits()`의 옷 · 이모지 슬롯 · 같은 `layerKey`가 둘인 합성 아이템(카탈로그 딕셔너리 사본에서 만든다)은 `(False, 이유)`, `hair001` · `top002`는 `(True, None)`).
- [ ] **Step 2: 실패를 본다.** `.venv/bin/python -m pytest tests/test_lottie_release.py -v -k "parts or supported or stale"` → FAIL.
- [ ] **Step 3: `item_parts`를 구현한다.** 방식: `catalog_rig.compose`의 `_stack` 앞부분(트랙 · 모션 타입 · 조각 읽기 · 눈 가림 흐림)을 그대로 따라 아이템 하나의 `compose_layers`를 부른다(`visible`은 아이템의 모든 `layerKey`, `effects=True`). 결과 레이어를 `(layerKey, band)`로 묶는다(효과는 같은 `band`에 효과가 아닌 묶음이 정확히 하나면 거기로). 묶음마다 레이어와 그 부모 뼈 사슬만 가진 Lottie(`{"v","fr","ip","op","w","h","ddd","nm","assets","layers"}`)를 만들고 `recolor_shapes`로 기본색을 굽는다. 마지막에 그룹 이름의 `#c:`를 떼고, 파츠의 `visible_when`은 `catalog.item(slot, item)["layers"]`에서 같은 `layerKey`의 레이어(`fixes` 적용 후)의 선언값 또는 `catalog.visibility_defaults`.
- [ ] **Step 4: 통과를 본다.** 같은 명령 → PASS.

### Task 3: 조립 (`build_release`, `.lottie`, `release.json`)

**Files:**
- Modify: `pipeline/lottie_release.py`
- Test: `tests/test_lottie_release.py`

**Interfaces:**
- Consumes: Task 1 · 2의 모든 것, `catalog_model.Catalog`.
- Produces:
  - `write_dotlottie(path: Path, lottie: dict) -> int`(쓴 바이트). zip에 `manifest.json`과 `animations/<id>.json`(id는 `lottie["nm"]`에서 만든 안전한 이름)만 넣고, 임시 파일에 쓴 뒤 옮긴다.
  - `release_items(catalog) -> list[tuple[str, str]]`: 대상 아이템(`("base", "-")` 포함, 이모지 · 팔레트 슬롯 제외, `item_supported`가 참인 것). 미지원 아이템은 `unsupported_items(catalog) -> list[{"slot","item","reason"}]`.
  - `build_release(catalog, motions: list[str], out_dir: Path, *, items=None, marks: dict[str, list[str]] | None = None, progress=None, manifest=None) -> dict`(`marks`: `{"slot/id": ["신규" | "다시 맞춰야 함"]}`, 호출하는 서버가 만든다. 파이프라인은 서버 코드를 읽지 않는다) → 요약 `{"motions": [...], "items": n, "parts": n, "bytes": n, "unsupported": [...], "failed": [{"slot","item","motion","error"}]}`. 먼저 `check_motions`가 `blocked`/`unsupported`를 내면 `ValueError`(한국어, 모션마다 이유)이고 아무것도 쓰지 않는다. 파일 배치는 `<out_dir>/lottie/<모션>/<슬롯>/<아이템>/<layerKey>[.<band가 정수가 아니거나 같은 layerKey가 또 있을 때>].lottie`, 목록은 `<out_dir>/release.json`.
  - `release.json`: `{"format": RELEASE_FORMAT, "catalogVersion", "builtAt", "motions": [{"name","frames","fps","hash","hairVersion","hairSettings"}], "items": [{"slot","item","status": "ok"|"unsupported"|"failed"|"stale","reason","marks": [...신규/다시 맞춰야 함], "parts": {"<모션>": [{"layerKey","band","z","kind","visibleWhen","file"}]}}]}`.
  - 조립 중 파츠에 카탈로그의 `band`와 다른 위치의 팔 사본 계열(`layerKey`가 `top`/`setup`/`body`/`bottom`이면서 `band`가 `catalog.bands[layerKey]`와 다름)이 나오면 `ReleaseMismatch`(어느 모션 · 아이템인지).

- [ ] **Step 1: 시험을 쓴다.** `test_write_dotlottie_has_the_v1_structure`(zip 이름 목록이 `["manifest.json", "animations/<id>.json"]`, `manifest["version"] == "1"`, `animations == [{"id": id, "playMode": "normal"}]`, 애니메이션 JSON이 입력과 같다), `test_build_release_writes_files_and_a_list`(`store` 위에서 `items=catalog.selected_items(SELECTIONS["outfit"])`, 모션 `["smile", "celebrate"]`: `release.json`의 모든 `file`이 있고 `.lottie`로 열리며, `parts`의 `z`가 `round(band*10)`, 효과 파츠의 `visibleWhen`이 null), `test_a_blocked_or_unsupported_motion_stops_before_writing`(`["smile", "think"]` · `["u_x"]` → `ValueError`, `out_dir`에 파일 없음), `test_a_mismatch_between_the_check_and_the_pieces_stops_the_release`(`monkeypatch`로 `motion_status("think")`를 `ok`로 바꾸고 `store`에 생성된 `think`로 → `ReleaseMismatch`), `test_stale_and_missing_items_are_listed_and_the_rest_go_on`(`items`에 조각이 없는 아이템 하나를 섞는다 → `failed`/`status` 기록, 나머지 정상), `test_unsupported_items_are_listed_with_their_reason`, `test_marks_from_the_caller_are_written_to_the_list`(`marks={"hair/hair001": ["신규"]}` → 그 아이템의 `marks == ["신규"]`, 없는 아이템은 `[]`), `test_an_unwritable_output_folder_is_a_korean_error_and_leaves_no_list`(읽기 전용 폴더 → `ValueError`, `release.json` 없음).
- [ ] **Step 2: 실패를 본다.** `.venv/bin/python -m pytest tests/test_lottie_release.py -v` → 새 시험 FAIL.
- [ ] **Step 3: 구현한다.** 아이템마다 `item_parts`를 모션별로 부르고(진행은 `progress(done, total, message)`), 파츠를 `write_dotlottie`로 쓴다. `release.json`은 맨 마지막에 임시 파일로 쓰고 옮긴다. 표식(`marks`)은 받은 대로 아이템의 `marks`에 적는다.
- [ ] **Step 4: 통과를 본다.** 같은 명령 → PASS.

### Task 4: 서버 (확인 엔드포인트와 `release` 작업)

**Files:**
- Modify: `tools/studio_server.py` (`MOTION_POSTS`, `motion_post`의 `act` 표, `worker`, 새 `run_release`, `new_job`의 라벨 표)
- Test: `tests/test_lottie_release_server.py`

**Interfaces:**
- Consumes: `lottie_release.check_motions`, `release_items`, `build_release`, `unsupported_items`; `export_folder`, `OUTPUT_DIR`, `new_job`, `run_generate`, `summary`.
- Produces:
  - `POST /api/lottie-release/check` `{"motions": [names]}` → `{"ok": [...], "blocked": [...], "unsupported": [...], "items": <지원 아이템 수>, "unsupportedItems": <수>}`. 모르는 이름 · 모션 이름 형식(`MOTION_NAME`)이 아니면 400.
  - `POST /api/lottie-release` `{"motions": [names]}` → 202 + 작업 요약(`summary(job)`), `action == "release"`. 확인에서 `ok`가 아닌 모션이 하나라도 있으면 400(`error`에 이유, 아무것도 시작하지 않음). 이미 `release` 작업이 큐에 있거나 돌면 409.
  - 작업 `result`: `{"path": "output/<날짜_번호>/lottie-release", "folder": ..., "summary": <build_release의 요약>}`. 작업 메시지는 「생성 n/m」 → 「조립 n/m」.
  - 시험 전용 환경 변수 `AVATAR_RELEASE_ITEMS`(쉼표로 구분한 `slot/item` 목록)가 있으면 `release_items` 대신 그 아이템만 쓴다.
  - 새 두 경로 모두 `MOTION_POSTS`에 넣는다(다른 사이트의 요청 403, JSON이 아니면 415).

- [ ] **Step 1: 시험을 쓴다.** `tests/test_lottie_release_server.py`(Chrome 없이 `urllib`): `tests/test_viewer.py`의 `run_server(store, extra_env)`와 같은 방식으로 서버를 띄우되 `extra_env={"AVATAR_OUTPUT_DIR": tmp, "AVATAR_RELEASE_ITEMS": <outfit 선택의 아이템>}`. `test_check_lists_blocked_and_unsupported`, `test_check_rejects_unknown_and_malformed_names`(400), `test_release_refuses_a_blocked_motion_and_starts_nothing`(400, `GET /api/jobs`에 `release` 없음), `test_release_runs_and_writes_a_folder`(`["smile"]` → 202 → 작업이 `done`까지 폴링 → `result.path`의 `release.json` · `.lottie`가 있고 `tmp/<날짜_번호>/lottie-release` 아래), `test_a_second_release_while_one_runs_is_409`, `test_release_endpoints_refuse_a_foreign_origin_and_non_json`(403 · 415).
- [ ] **Step 2: 실패를 본다.** `.venv/bin/python -m pytest tests/test_lottie_release_server.py -v` → FAIL.
- [ ] **Step 3: 구현한다.** `run_release(job, progress)`: ① 대상 아이템(위 환경 변수 또는 `release_items`)에 고른 모션을 `run_generate`와 같은 방식으로 만든다(`dict(job, items=..., motions=..., force=False)`를 넘긴다: 이미 현재인 조각은 건너뛴다. 실패한 아이템은 `failures`에 두고 이어간다), ② 새 매니페스트와 `marks`(서버의 `catalog_diff_info()`: `added`의 키 → 「신규」, `realign`의 키 → 「다시 맞춰야 함」)로 `build_release`를 부른다. 폴더는 `export_folder()`가 만든 날짜 폴더 아래 `lottie-release/`. `JobFailed`로 한국어 이유를 낸다.
- [ ] **Step 4: 통과를 본다.** 같은 명령 → PASS. `.venv/bin/python -m pytest tests/test_lottie_release.py tests/test_lottie_release_server.py -q`도 통과.

### Task 5: 선택 · 규칙 계산을 `avatar-core.js`로 빼기 (스튜디오 결과는 그대로)

**Files:**
- Create: `catalog/studio/avatar-core.js`, `tests/viewer_core.js`, `tests/fixtures/viewer_core_expected.json`
- Modify: `catalog/studio/avatar.js`, `catalog/studio/boot.js`(`STUDIO_SCRIPTS`), `tests/test_viewer.py`(새 시험 하나)

**Interfaces:**
- Produces: `avatar-core.js`가 `avatar.js`의 순수 계산 — 머리의 `RAW` · `FILES` · `THUMBS` 읽기, 14~139행(`LOCALE` · `label` · `parseTabs`, `slots` · `rules` · `catalog` · `findItem`, `selectedItemId` · `activeTagSet` · `isVisible` · `isLayerVisible`, `hiddenSlotsByRules`, `reachablePalettes` · `paletteValue` · `paletteResolved` · `swatchHex`, `resolveAvatar`), 141~172행(`applySelection`, `disableState`, `isDisabled`), 그리고 `defaultSelection` · `effectiveSelection`(약 174~185행) — 을 **같은 이름 · 같은 결과**로 선언한다. 줄 번호는 지금 파일 기준이므로 옮길 때 함수 이름으로 확인한다. `STUDIO_SCRIPTS`에서 `studio/avatar-core.js`가 `studio/avatar.js` 앞에 온다. DOM(`$`, `document`)에 닿는 것은 `avatar.js`에 남긴다(`avatar-core.js`는 `window.AVATAR_CATALOG`가 없으면 아무것도 하지 않고 던지지 않는다: 카탈로그 없음 화면은 `avatar.js`/`boot.js`가 맡는다 — 현재 동작을 먼저 읽고 그대로 둔다).

- [ ] **Step 1: 옮기기 전의 결과를 저장한다.** `tests/viewer_core.js`(puppeteer, `viewer_compose.js` 방식): `node tests/viewer_core.js <viewer url> <selections json>` → 페이지 전역의 `resolveAvatar(sel)` · `applySelection(sel, slot, item)` · `defaultSelection()` 결과를 JSON으로 출력(선택 목록: `tests/test_equivalence.SELECTIONS` 전부, 그리고 `defaultSelection()`에 `applySelection`으로 아이템 하나씩 바꾼 것 중 슬롯마다 앞 3개). 이 출력을 **지금 코드로** `tests/fixtures/viewer_core_expected.json`에 저장한다.
- [ ] **Step 2: 시험을 쓴다.** `tests/test_viewer.py`에 `test_the_selection_core_gives_the_results_it_gave_before_it_moved`(`server` 위에서 `viewer_core.js` 출력 == `viewer_core_expected.json`). 지금(옮기기 전) 통과해야 한다. Run: `.venv/bin/python -m pytest tests/test_viewer.py -k selection_core -v` → PASS.
- [ ] **Step 3: 옮긴다.** 14~152행의 해당 선언을 `avatar-core.js`로 그대로 옮기고(복사 후 `avatar.js`에서 삭제, 한 곳에만 둔다), `boot.js`의 `STUDIO_SCRIPTS`에 `"studio/avatar-core.js"`를 `"studio/avatar.js"` 앞에 더한다. 다른 스튜디오 스크립트는 고치지 않는다(전역 선언이라 그대로 보인다).
- [ ] **Step 4: 같은 결과를 본다.** 같은 명령 → PASS. 스튜디오의 기존 시험도 돌린다: `.venv/bin/python -m pytest tests/test_viewer.py -q` → 옮기기 전과 같은 결과(실패가 새로 생기지 않는다).

### Task 6: 조합 보기 페이지와 릴리즈 폴더에 담기

**Files:**
- Create: `catalog/release/index.html`, `catalog/release/viewer.js`, `tests/viewer_release_page.js`
- Modify: `pipeline/lottie_release.py`(`build_release`가 보기 페이지 파일을 폴더에 담는다), `tools/build_catalog_viewer.py`(`build()`에서 `viewer_data_text(base, fixes) -> str`를 빼서 쓴다: 결과 바이트는 그대로), `tests/test_lottie_release.py`

**Interfaces:**
- Consumes: Task 5의 `avatar-core.js`, `catalog/vendor/lottie.min.js`, `tools/build_catalog_viewer.item_thumbnails`.
- Produces: 폴더에 `index.html` · `viewer.js` · `avatar-core.js`(스튜디오와 같은 파일의 복사) · `vendor/lottie.min.js` · `thumbs/*.png` · `data/catalog.js`(`window.AVATAR_CATALOG`: `fixes` 적용된 마스터, `window.AVATAR_THUMBS`: `thumbs/...` 경로, `window.AVATAR_FILES = {}`) · `data/release.js`(`window.RELEASE = release.json`) · `data/parts-<모션>.js`(`window.PARTS["<모션>"] = {"<슬롯>/<아이템>/<layerKey>[.<band>]": <Lottie>}`).
- 보기 페이지 동작: 슬롯마다 아이템 격자(썸네일), 필수 슬롯은 비울 수 없음, 규칙으로 잠긴 아이템은 흐리게(`applySelection`, `resolveAvatar`), 모션 고르기(릴리즈된 모션), 재생 · 정지, 미지원 · 생성 못 함 아이템은 표시하고 고를 수 없음, 위에 카탈로그 버전 · 만든 때 · 모션 해시. 보이는 파츠 = `resolveAvatar(sel).parts`의 (slotKey, itemId, layerKey)에 해당하는 릴리즈 파츠 + 표정 아이템의 효과 파츠, `band` 순서(같은 `band`는 목록 순서)로 겹친 lottie-web 플레이어(렌더러 svg, loop). 보기 전용, 기본색만.

- [ ] **Step 1: 시험을 쓴다.** `tests/viewer_release_page.js`(puppeteer, `file://<폴더>/index.html`을 열고 외부 요청이 없는지 `page.on("request")`로 센다): `node tests/viewer_release_page.js <폴더> <selection json> <motion>` → `{"layers": [<id 순서>], "externalRequests": n, "disabledItems": [...]}`. `tests/test_lottie_release.py`에 `test_the_release_folder_opens_without_a_server_and_stacks_the_parts_by_band`(Chrome 필요: `tests/test_viewer.py`와 같은 `pytestmark` skip; `store` 위에서 `build_release`로 만든 폴더, 선택 `SELECTIONS["outfit"]`, 모션 `celebrate`: 외부 요청 0, `layers`가 `band` 오름차순이고 `resolveAvatar`가 보이는 파츠 + 효과 파츠와 같은 집합, 같은 선택을 스튜디오에서 `resolveAvatar`로 푼 (slot, item, layerKey) 목록과 일치), `test_the_page_disables_unsupported_items`(합성 미지원 아이템이 `disabledItems`에 있다), `test_build_catalog_viewer_still_writes_the_same_bytes`(`viewer_data_text`로 뺀 뒤 `viewer-data.js` 결과가 같다).
- [ ] **Step 2: 실패를 본다.** `.venv/bin/python -m pytest tests/test_lottie_release.py -v -k "folder or page or viewer_still"` → FAIL.
- [ ] **Step 3: 구현한다.** `build_catalog_viewer.py`에서 텍스트 만드는 부분을 함수로 빼고(동작 변화 없음), `build_release`가 위 파일들을 담는다(데이터가 크면 파츠 파일을 모션별로 나눈 것이 그 방법이다). `viewer.js`는 `avatar-core.js`의 전역 함수만 쓴다(선택 · 규칙을 다시 쓰지 않는다).
- [ ] **Step 4: 통과를 본다.** 같은 명령 → PASS. 폴더 크기를 `tests/test_lottie_release.py`의 시험 출력에 한 줄로 찍는다(실패 기준은 아님).

### Task 7: 화면 (선택 바의 「Lottie 릴리즈」)

**Files:**
- Modify: `catalog/viewer.html`(선택 바 단추 · 안내 상자), `catalog/studio/jobs.js`(`updatePickButtons`, `releasePicked`)
- Create: `tests/viewer_release.js`
- Test: `tests/test_viewer.py` 또는 새 `tests/test_viewer_release.py`

**Interfaces:**
- Consumes: Task 4의 두 엔드포인트, `noteBox(id, text)`, `noteSaved(text, path)`, `fetchJson`, `motionLabel`, `toast`.
- Produces: `#btn-release-picked`(「Lottie 릴리즈」, 고른 모션이 있을 때만 켜짐, 제목: 「고른 모션을 모든 아이템의 파츠 Lottie와 서비스용 목록으로 저장합니다. 지금 편집 중인 조합과 상관없습니다」), 안내 상자 `#release-note`(`.need-text` 구조, `motion-summary` 옆). `releasePicked()`: ① `api/lottie-release/check` → `blocked`나 `unsupported`가 하나라도 있으면 상자에 「Lottie 릴리즈를 시작하지 않았습니다. 아래 모션은 릴리즈할 수 없습니다.」 + 모션마다 「- {motionLabel} ({name}): {reason}」 + 「선택에서 빼고 다시 눌러 주세요.」를 쓰고 끝(작업을 만들지 않는다, 가능한 모션만 따로 진행하지 않는다). ② 아니면 `confirm`(모션 수 · 아이템 수 · 「몇 분 걸립니다」) → `api/lottie-release` → 작업을 폴링하며 단추에 「Lottie 릴리즈 중 n/m」 → 끝나면 `noteSaved("Lottie 릴리즈 n개 모션을 저장했습니다 (생성 못 한 아이템 k개)", result.path)`. 실패하면 `toast`로 이유. 진행 중에는 단추가 꺼진다. 「Lottie 내보내기」 · 「GIF로 내보내기」의 동작과 문구는 그대로.

- [ ] **Step 1: 시험을 쓴다.** `tests/viewer_release.js`(`viewer_export.js` 방식: 모션 탭에서 「선택」으로 카드를 고르고 단추를 누른다; `confirm`은 자동 수락, 서버 요청은 `page.on("request")`로 센다): `node tests/viewer_release.js <url> <selection json> <motion>...` → `{"button": {text, disabled}, "note": {hidden, text}, "requests": [...], "notice": <noteSaved 막대 글>}`. 시험(`tests/test_viewer_release.py`, Chrome skip): `test_a_blocked_motion_starts_nothing_and_says_why`(`think` + `smile` 선택 → `requests`에 `api/lottie-release` 없음, `note.text`에 「think」 모션의 라벨과 「몸 앞으로 오는 팔」, 「선택에서 빼고」), `test_the_release_button_is_off_without_a_pick`, `test_a_possible_motion_is_released_and_the_notice_says_where`(서버를 `AVATAR_RELEASE_ITEMS`로 좁혀 띄운다: `smile` → `requests`에 `api/lottie-release`, 막대 글에 「Lottie 릴리즈」와 `lottie-release`, 폴더가 있다), `test_the_other_export_buttons_say_what_they_said`(기존 문구 유지).
- [ ] **Step 2: 실패를 본다.** `.venv/bin/python -m pytest tests/test_viewer_release.py -v` → FAIL.
- [ ] **Step 3: 구현한다.** `viewer.html`에 단추와 상자를 더하고 `jobs.js`에 `releasePicked`를 더한다(`updatePickButtons`가 단추 문구 · 꺼짐을 정한다). 서버가 400을 내면 같은 안내를 보인다.
- [ ] **Step 4: 통과를 본다.** 같은 명령 → PASS. `tests/viewer_export.js` 기반의 기존 내보내기 시험도 통과: `.venv/bin/python -m pytest tests/test_viewer.py -q -k export`.

### Task 8: 문서

**Files:**
- Create: `docs/lottie-release.md`
- Modify: `docs/studio-app.md`(앱에서도 쓰는 기능 표의 해당 줄), 필요하면 `docs/motion-creator.md`의 「모션 탭」 선택 바 설명 한 줄

- [ ] **Step 1: `docs/lottie-release.md`를 쓴다.** 이름(내보내기와 릴리즈의 차이), 쓰는 법, 막는 모션과 이유, 폴더 구조와 `release.json` 필드, 파츠 단위 · `band` · `z`, 색 그룹 이름, `.lottie` 구조, 보기 페이지 열기, 서비스가 하는 일(목록으로 조합, 서비스 코드는 이 저장소 밖), 알려진 차이(서비스 마스터와 `fixes.json`의 차이, 엔진의 헤어), 확인하지 못한 것(앱 재생 · 색 키패스 · 안드로이드), 나중에 넓힐 것(디자이너 모션, 모션 타입 변형, 몸 앞 팔 — 목록의 `band`로 쌓으면 맞는다는 측정 포함).
- [ ] **Step 2: 앱 문서를 고친다.** `docs/studio-app.md`에서 앱이 스튜디오 기능을 어디까지 쓰는지 적은 곳에 「Lottie 릴리즈는 앱에서도 쓸 수 있다(파이썬만 쓴다)」를 더하고, 폴더 위치(앱은 문서 폴더의 Avatar Studio/Exports)를 적는다. `app/build.sh`의 `keep`이 새 파일(`pipeline/lottie_release.py`, `catalog/release/`, `catalog/studio/avatar-core.js`)을 담는지 확인한다(`pipeline/*` · `catalog/*`가 이미 담긴다: 바뀔 것 없음을 확인하고 적는다).
- [ ] **Step 3: 확인한다.** Run: `.venv/bin/python -m pytest tests/test_lottie_release.py tests/test_lottie_release_server.py tests/test_viewer_release.py -q` → 모두 통과. 이어서 `.venv/bin/python -m pytest tests/ -q -x`(전체)로 새 실패가 없는지 본다. 실행하지 못한 것(앱 재생 등)은 문서의 「확인하지 못한 것」에 이미 있다.
