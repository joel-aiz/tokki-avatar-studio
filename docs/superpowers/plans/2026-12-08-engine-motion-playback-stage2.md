# 엔진 모션 재생 2단계: 모든 코드 모션, 포함 시험, 눈 가림 흐림 — 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 묶음이 코드 모션 37개 전부를 모든 모션 타입으로 싣고, 엔진이 그것을 파이썬과 같은 값·그림으로 재생하며, 정해진 모션을 재생하는 동안 얼굴 아이템이 스튜디오처럼 흐려진다.

**Architecture:** 1단계의 `motion_clips`·`motion_fixtures`·`motion_picks`를 모든 코드 모션으로 넓힌다. 연기 클립이 모션 클립의 부분인지 보는 포함 시험은 파이썬에만 둔다. 눈 가림 흐림은 파이썬이 아이템의 판정(`coversEyes`)과 상수를 manifest에 쓰고, 엔진이 모션의 `faceSpan`으로 아이템 단위 불투명도(`Controls.item_opacity`)를 낸다.

**Tech Stack:** Python(pipeline, pytest), Rust(engine/core, cargo test, `--features gpu`), Node(기준 그림 `render_reference.js`, 프로토타입 `catalog/rig_engine.js`)

**Spec:** `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md` (단계 2, 설계 1·2·6절)

## Global Constraints

- 묶음의 `shared.json`·`items/`·`catalog.json`은 모션을 넣지 않은 묶음과 바이트까지 같다(기존 시험 `test_the_bundle_keeps_its_old_files_byte_for_byte_with_the_motions`).
- 형식 버전은 4 그대로다. 이번 칸(`coversEyes`, `faceFade`)은 더하기만 한다(형식 4는 아직 앱에 나가지 않았다).
- 허용 오차를 넓히거나 경우를 빼서 시험을 통과시키지 않는다. 그림은 `MAX_OFF` 0.003.
- 연기 결과는 바뀌지 않는다. 눈 가림 흐림은 연기에 적용하지 않는다(설계 2절, 「알려진 한계」에 적음).
- 포함 시험에서 다른 곳이 나와도 연기 클립을 고치지 않는다. 다른 것의 목록을 시험에 적고 다음 단계로 넘긴다.
- 시험·도구는 `AVATAR_CATALOG_DIR=tests/fixtures/catalog`로 돌리고 디자이너 모션 폴더를 보지 않는다.
- 커밋 제목은 바뀐 움직임을 영어 문장으로 쓴다. 커밋 끝에 세션의 Co-Authored-By·Claude-Session 줄.

## Review Focus

1. 얼굴 아이템이 없는 조합 → `item_opacity`가 비고 그림이 1단계와 같다(`basic`·`coat` 그림 시험이 그대로 통과).
2. `faceSpan`이 없는 모션(`idle` 등) → 흐림 없음. 얼굴이 모션 전체인 모션(`on <= 0`이고 `off >= 마지막 프레임`) → 처음부터 끝까지 낮은 값 하나.
3. 연기 계획 재생 중 → `item_opacity`가 빈다(연기에는 흐림 없음). 모션에서 연기로 `play_blended` → 흐림이 섞기 동안 100으로 돌아간다(한 프레임에 튀지 않음).
4. 형식 4이지만 `faceFade`가 없는 묶음(1단계 묶음) → 읽히고 흐림 없이 재생한다.
5. 모션 이름이 37개로 늘어도 웹 예제 「모션 그대로」 목록과 `motionNamesJson`이 모두 보이고, 처음 3개를 가정한 시험이 없다.

---

### Task 1: 묶음과 기준 파일이 모든 코드 모션을 싣는다

**Files:**
- Modify: `pipeline/engine_bundle.py` (`CODE_MOTIONS`, `code_motion` 캐시, `write_fixtures`·`export`·`motion_fixtures`·`motion_picks`·CLI 기본값)
- Modify: `tests/test_engine_bundle.py`
- Modify: `engine/core/tests/bundle.rs`, `engine/core/tests/motion_render.rs` (3개를 가정한 단언)

**Interfaces:**
- Produces:
  - `CODE_MOTIONS: tuple[str, ...]` — `motions.ALL`의 이름, 그 순서. `STAGE1_MOTIONS`는 지운다(쓰는 곳을 모두 `CODE_MOTIONS`로).
  - `code_motion(name) -> Motion` — 같은 뜻, 한 번 만든 모션을 이름별로 보관해 다시 만들지 않는다(1단계 마지막 검토의 미룬 지적).
  - `motion_fixtures(out, motions=CODE_MOTIONS)`, `motion_picks(out, motions=CODE_MOTIONS)`, `write_bundle(..., motions=())` 그대로.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `tests/test_engine_bundle.py`
  - `test_the_fixtures_carry_every_code_motion`: `engine_bundle.CODE_MOTIONS == tuple(m().name for m in motions.ALL)`, 길이 37. `write_bundle(..., motions=CODE_MOTIONS)`의 manifest `motions`의 키가 37개이고 각 `frames == code_motion(n).frames + 1`.
  - `test_code_motion_is_made_once`: 같은 이름을 두 번 부르면 같은 객체(`is`).
  - 기존 시험의 `STAGE1_MOTIONS`를 `CODE_MOTIONS`로 바꾸고 `{"smile","cry","angry"}` 집합 단언을 `set(CODE_MOTIONS)`로 바꾼다.
- [ ] **Step 2: 실패를 확인한다** — Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q -k "every_code_motion or made_once"`. Expected: FAIL (`CODE_MOTIONS` 없음).
- [ ] **Step 3: 구현한다** — 위 Interfaces대로. 그림 picks는 지금처럼 `MOTION_PICK_COMBOS`(basic, coat) × (0, 얼굴 구간 가운데, 마지막).
- [ ] **Step 4: 엔진 시험의 3개 가정을 고친다**
  - `bundle.rs:33`: `motion_names()`가 manifest `motions`의 키(정렬)와 같다.
  - `bundle.rs:58`(파일 없는 모션): `cry`가 빠지고 나머지 36개가 남는다(`!names.contains("cry") && names.len() == 36`).
  - `motion_render.rs:34`: 그린 모션의 집합이 manifest `motions`의 키와 같다.
- [ ] **Step 5: 통과를 확인한다**
  - Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q && engine/scripts/fixtures.sh && (cd engine && cargo test --test bundle --test motion --test motion_render && cargo test --features gpu --test gpu_render)`
  - Expected: PASS. `every_frame_of_the_stage1_motions_is_the_pipelines`가 37개 × 6타입을 돈다(이름에 stage1이 남아 있으면 `every_frame_of_the_motions_is_the_pipelines`로 바꾼다).
- [ ] **Step 6: 크기를 잰다** — `.venv/bin/python pipeline/engine_bundle.py`의 export 크기 줄(또는 `bundle_size(out/"bundle", only="motions")`)로 37개의 크기와 gzip 크기를 진행 기록에 적는다(1단계 추정은 약 1.5 MB, gzip 약 0.15 MB).
- [ ] **Step 7: 커밋한다** — `Engine bundle: every code motion is carried for every motion type`

### Task 2: 연기 몸짓 클립이 모션 클립의 부분인지 본다 (포함 시험)

**Files:**
- Modify: `pipeline/engine_bundle.py` (`gesture_of_clip`)
- Test: `tests/test_engine_bundle.py` (`GESTURES_APART`, 시험 하나)

**Interfaces:**
- Consumes: Task 1의 `code_motion`, `CODE_MOTIONS`, 1단계의 `motion_clips`.
- Produces: `gesture_of_clip(clip: dict, name: str, frames: int) -> dict` — 모션 클립 하나(`motion_clips(..)["clips"][i]`)를 `_gesture_clip(name, t)`와 같은 모양(`frames`, `bones`, `opacity`, `hidden`)으로 거른다. 규칙은 `_gesture_clip`과 같다: 뼈는 `acting.GESTURE_BONE`·`GESTURE_EFFECT`에 맞고 `GESTURE_SKIP[name]`에 없는 것, `opacity`는 효과 파트, `hidden`은 `GESTURE_HIDES[name]`의 파트.

- [ ] **Step 1: 시험을 쓴다** — `test_the_acting_gestures_are_part_of_the_motion_clips`
  - 몸짓 이름마다(`_gesture_names()`), `base = acting.gesture_motion(name).name`. `base`가 `CODE_MOTIONS`에 없으면 `(name, "*", "no code motion")`.
  - 있으면 모션 타입마다 `want = _gesture_clip(name, t)`, `got = gesture_of_clip(clips["clips"][clips["types"][t]], name, want["frames"])`. 다르면 `(name, t, 처음 다른 칸)`: 칸은 `"frames"`, `"bones:<뼈>"`, `"opacity:<파트>"`, `"hidden:<파트>"` 중 하나.
  - 단언: 모은 집합 == `GESTURES_APART`(시험 파일 위의 상수, 처음에는 빈 집합).
- [ ] **Step 2: 돌려 본다** — Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q -k part_of_the_motion_clips`. Expected: `gesture_of_clip` 없음으로 FAIL.
- [ ] **Step 3: `gesture_of_clip`을 구현하고 다시 돌린다.**
  - 다른 것이 나오면 그 집합을 `GESTURES_APART`에 그대로 적고, 묶음 이유(별칭 모션이 따로 만들어짐, 길이 다름 등)를 상수 위 주석 한 줄로 남긴다. 연기 클립은 고치지 않는다.
  - 진행 기록에 `Ruling:`으로 개수와 묶음을 적는다. 이 단계를 막지 않는다(설계 6절).
- [ ] **Step 4: 통과를 확인한다** — 같은 명령 PASS.
- [ ] **Step 5: 커밋한다** — `Engine bundle tests: the acting gestures are checked against the motion clips they come from`

### Task 3: 파이썬이 얼굴 아이템 흐림의 판정과 기준을 쓴다

**Files:**
- Modify: `pipeline/engine_bundle.py` (`write_bundle`의 manifest, `fixture_combos`의 `mask`, `eye_cover_values`, `motion_fixtures`의 흐림 기준, `motion_picks`의 `itemOpacity`)
- Modify: `catalog/rig_engine.js` (`c.itemOpacity`)
- Modify: `engine/fixtures/render_reference.js` (picks의 `itemOpacity`를 넘김)
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Produces (묶음):
  - manifest `items["faceitem/<id>"]`에 `"coversEyes": true|false` — 슬롯이 `catalog_rig.EYE_COVER_SLOT`("faceitem")인 아이템만. 값은 `catalog_rig.covers_eyes(scene, slot, item)`(`item_pack`이 이미 부르는 `item_rig`의 scene).
  - manifest `faceFade`: `{"slot": "faceitem", "eyeCover": fragments.EYE_COVER_FADE, "faceItem": fragments.FACE_ITEM_FADE}`.
- Produces (기준):
  - `eye_cover_values(face_span, last: int, fade: dict) -> list[float] | None` — `fragments.eye_cover_opacity(face_span, last, fade)`의 키를 프레임 0..last에서 직선으로 읽은 값(키의 `o`/`i`가 직선). `None`은 흐림 없음.
  - `out/motions/<이름>.fade.json`: `{"eyeCover": [...]|null, "faceItem": [...]|null}`. `last`는 모션의 `frames`(마지막 프레임 번호). 모션마다 하나(조합·타입과 상관없음).
  - `fixture_combos`에 `mask` = `basic` + `"faceitem": "faceitem015"`(`catalog/fixes.json`의 `coversEyes`로 눈 가림).
  - `motion_picks`: 1단계 picks에 더해, `FADE_PICK_MOTIONS = ("smile", "cry", "angry")` × `FADE_PICK_COMBOS = ("gloves", "mask")` × 프레임 {0, `max(0, on - 3)`, 얼굴 구간 가운데, 마지막}. 이 pick들만 `"itemOpacity": {"<아이템 번호>": 값}`(조합 조립 `assemble(..)`의 아이템 번호, 슬롯 faceitem인 아이템, 값은 그 프레임의 `eyeCover` 또는 `faceItem`)을 가진다.
- `rig_engine.js`: 레이어 불투명도를 정한 뒤 `c.itemOpacity`에 그 레이어의 `itemIndex`가 있으면 그 값으로 바꾼다(파이프라인 `fragments.compose_layers`가 흐림으로 레이어 불투명도를 바꾸는 것과 같다). `itemOpacity`가 없으면 그림은 그대로다.

- [ ] **Step 1: 실패하는 시험을 쓴다**
  - `test_the_manifest_tells_the_face_items_and_their_fade`: `mask` 조합의 아이템으로 쓴 묶음의 manifest에서 `items["faceitem/faceitem015"]["coversEyes"] is True`, `faceitem` 슬롯이 아닌 아이템에는 `coversEyes` 칸이 없음, `faceFade == {"slot": "faceitem", "eyeCover": EYE_COVER_FADE, "faceItem": FACE_ITEM_FADE}`.
  - `test_eye_cover_values_follow_the_fade_keys`: `eye_cover_values(None, 60, F)` is None. `eye_cover_values([10, 40], 60, {"opacity": 10, "frames": 6})`: 길이 61, 0..4는 100, 10..40은 10, 7은 55(4→10 사이 직선), 46..60은 100. `eye_cover_values([0, 60], 60, F)`는 61개 모두 `F["opacity"]`.
  - `test_the_fade_picks_carry_the_face_items_opacity`: `motion_picks` 결과에서 `combo == "mask"`인 pick은 `itemOpacity`를 가지고 그 값이 `<이름>.fade.json`의 `eyeCover[frame]`과 같다. `basic`·`coat` pick에는 `itemOpacity`가 없다.
- [ ] **Step 2: 실패를 확인한다** — Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q -k "face_items or eye_cover_values or fade_picks"`. Expected: FAIL.
- [ ] **Step 3: 구현한다** — Interfaces대로. `rig_engine.js`와 `render_reference.js`도 고친다(`given.itemOpacity = p.controls.itemOpacity`가 아니라 pick의 `itemOpacity`를 넘김).
- [ ] **Step 4: 통과를 확인한다**
  - 같은 pytest 명령 PASS.
  - `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_viewer.py -q`(프로토타입과 파이프라인 그림이 같은지) PASS.
  - `engine/scripts/fixtures.sh` 성공. `refs/motion__smile__mask__*.png`가 생긴다.
- [ ] **Step 5: 커밋한다** — `Engine bundle: the face items say whether they cover the eyes, and the motions' fade is written for the engine`

### Task 4: 엔진이 정해진 모션 동안 얼굴 아이템을 흐린다

**Files:**
- Modify: `engine/core/src/bundle.rs` (`ManifestItem.covers_eyes`, `Manifest.face_fade`, `FaceFade`, `Fade`)
- Modify: `engine/core/src/controls.rs` (`Controls.item_opacity`, `mix`)
- Modify: `engine/core/src/draw.rs` (레이어 불투명도)
- Modify: `engine/core/src/motion.rs` (`fade_at`)
- Modify: `engine/core/src/engine.rs` (모션의 controls에 흐림)
- Test: `engine/core/tests/motion.rs`, `engine/core/tests/motion_render.rs`, `engine/core/tests/gpu_render.rs`(picks를 그대로 돌므로 코드 변경 없을 수 있음), `engine/core/tests/bundle.rs`

**Interfaces:**
- Consumes: Task 3의 manifest 칸, `out/motions/<이름>.fade.json`, `itemOpacity`가 든 picks.
- Produces:
  - `pub struct Fade { pub opacity: f64, pub frames: f64 }`, `pub struct FaceFade { pub slot: String, pub eye_cover: Fade, pub face_item: Fade }` (serde: `eyeCover`, `faceItem`), `Manifest.face_fade: Option<FaceFade>`(없으면 흐림 없음), `ManifestItem.covers_eyes: bool`(serde `coversEyes`, 기본 false).
  - `Controls.item_opacity: HashMap<usize, f32>` — 장면의 아이템 번호 → 그 아이템 레이어의 불투명도(레이어 값과 `bone_opacity`를 대신한다: 파이프라인 순서와 같다).
  - `motion::fade_at(face_span: Option<[f64; 2]>, last: f64, fade: &Fade, frame: f64) -> Option<f32>` — 파이썬 `eye_cover_values`와 같은 키, 프레임 사이도 직선.
  - `mix`: `item_opacity`의 한쪽에만 있는 아이템은 100과 섞는다.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `engine/core/tests/motion.rs`
  - `the_face_items_fade_as_the_pipeline_says`: `mask`·`gloves` 조합에서 모든 코드 모션을 `play_motion(name, 0, 0)`, 프레임 k마다 `seek(k/30)` 뒤 `controls().item_opacity`: 슬롯 faceitem 아이템의 값이 `fade.json`의 `eyeCover[k]`(mask)·`faceItem[k]`(gloves)와 1e-4 안에서 같고, 그 값이 `null`인 모션에서는 칸이 없다. 다른 아이템 번호는 없다.
  - `the_face_items_do_not_fade_while_acting`: `mask` 조합으로 연기 계획(기준 샘플 하나)을 재생하는 동안 `item_opacity`가 빈다.
  - `the_fade_blends_back_into_acting`: `mask`에서 `smile`을 얼굴 구간 가운데까지 재생하고 `play_blended(plan, 0.5)`: 섞는 0.5초 동안 값이 10에서 100으로 단조롭게 오르고 한 프레임 차이가 `90 / 15 + 1e-3`을 넘지 않는다.
  - `engine/core/tests/bundle.rs`의 `a_bundle_without_face_fade_still_plays_motions`: manifest에서 `faceFade`를 지운 묶음이 읽히고 `mask`의 `item_opacity`가 빈다.
- [ ] **Step 2: 실패를 확인한다** — Run: `cd engine && cargo test --test motion --test bundle`. Expected: 컴파일 오류(`item_opacity` 없음).
- [ ] **Step 3: 구현한다**
  - 엔진은 만들 때 장면 아이템 중 슬롯이 `face_fade.slot`인 것의 (번호, `covers_eyes`)를 기억한다(manifest 키는 `"<slot>/<item>"`, 별칭이면 별칭이 가리키는 키의 값).
  - 흐림은 `Source::Motion`의 controls에서만 낸다(그래야 `Swap`의 `mix`가 섞는다). 연기(`Source::Plan`)는 손대지 않는다.
  - `draw.rs`: `bone_opacity`를 적용한 다음 줄에서 `c.item_opacity.get(&l.item_index)`가 있으면 그 값.
- [ ] **Step 4: 통과를 확인한다** — Run: `cd engine && cargo test && cargo test --features gpu --test gpu_render`. Expected: PASS. `motion_render`가 `mask`·`gloves` picks를 그리고 기준과 `MAX_OFF` 안. 그림이 어긋나면 허용치를 바꾸지 말고 원인(프로토타입과 엔진의 적용 순서, 숨은 레이어)을 찾는다.
- [ ] **Step 5: 커밋한다** — `Engine: the face items fade while a fixed motion's face is on, as in the studio`

### Task 5: 문서와 전체 확인

**Files:**
- Modify: `engine/README.md` (「새로 된 것」의 정해진 모션 항목: 37개·흐림, 「묶음 형식 버전 4」 절에 `coversEyes`·`faceFade`, 「알려진 한계」: 연기에는 눈 가림 흐림이 없음, 포함 시험에서 다른 몸짓이 있으면 그 목록)
- Modify: `CLAUDE.md` 실시간 엔진 절: `fragments.py`의 흐림 상수(`EYE_COVER_FADE`, `FACE_ITEM_FADE`)와 `catalog/fixes.json`의 `coversEyes`를 고치면 `fixtures.sh` → `cargo test`(한 마디)

- [ ] **Step 1: 문서를 고친다.**
- [ ] **Step 2: 전체 확인** — Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py tests/test_engine_package.py tests/test_viewer.py -q && engine/scripts/fixtures.sh && (cd engine && cargo test && cargo test --features gpu --test gpu_render) && engine/scripts/build-web.sh && node engine/web/test/example_smoke.mjs`. Expected: PASS.
- [ ] **Step 3: 커밋한다** — `Engine docs: every code motion and the face items' fade`
- [ ] **Step 4: 보고한다** — 시험 결과, 37개 묶음 크기, 포함 시험에서 다른 몸짓 목록, 웹 예제에서 보는 방법. 다음 단계(3단계 헤어)로 가도 되는지 묻는다.
