# 엔진 정해진 모션 재생 1단계 (대표 모션 3개) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 엔진이 코드 모션 `smile`·`cry`·`angry`를 이름으로 재생하고, 한 프레임의 값과 그림이 파이썬과 같음을 시험으로 보이며, 묶음 크기를 잰다.

**Architecture:** 파이썬(`pipeline/engine_bundle.py`)이 모션마다 모션 타입별 클립을 30fps로 뽑아 `motions/<이름>.json`에 쓴다. 묶음 형식은 4이고, 기존
파일(`shared.json`, `items/`, `catalog.json`)은 바이트까지 그대로다. 엔진(`engine/core`)은 형식 3·4를 읽고, `AvatarEngine`이 연기 계획 또는 모션 하나를
재생한다. 확인은 프레임별 `Controls` 비교와 기준 그림(프로토타입 `catalog/rig_engine.js`) 비교다.

**Tech Stack:** Python 3 (pytest), Rust (engine/core, cargo test, wasm-pack), Node + puppeteer-core (기준 그림), 웹 예제(engine/web).

**Spec:** `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md` (설계 1·2·6절, 단계 1). 헤어·눈 가림 흐림·디자이너 모션·스튜디오 전환은 이 계획에 없다(뒤 단계 계획).

## Global Constraints

- 클립 값: 30fps, 뼈 `[tx, ty, rotate, sx, sy]`(크기는 배수), 소수 5자리. 뽑는 함수는 기존 `_bone_value`, `_r5`를 쓴다.
- 모든 모션 타입(`motion_types.TYPES`)을 넣고, 같은 클립은 한 번만 넣는다(`types` → `clips` 색인, `acting_data`의 `gestures`와 같은 방식).
- `FORMAT_VERSION` = 4. 엔진은 3과 4를 읽고 그 밖은 `EngineError::UnsupportedVersion`.
- 형식 4 묶음의 `shared.json`, `items/**`, `catalog.json`은 형식 3 묶음과 바이트까지 같다.
- 기존 연기 기준 시험은 기준 파일의 내용이 바뀌지 않은 채 통과한다(`performances/`, `acting/` 파일 불변).
- 그림 비교 허용치는 기존 `MAX_OFF` = 0.003. 허용치를 넓히거나 경우를 빼지 않는다.
- `play_motion`의 blend는 0 ~ `MAX_BLEND`(10초). 섞기는 `controls::mix`를 그대로 쓴다.
- 연기 경로(`play`, `play_blended`, `Playing`, `Swap`, `body::controls_at`)의 동작은 바꾸지 않는다.
- 커밋은 동작 하나에 하나, 제목은 바뀐 움직임을 영어 문장으로 쓰고, 끝에 다음 두 줄을 붙인다.
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_01614HfSfxmY7adFWcqk5cb4`
- 워크트리에는 `catalogs/`가 없다. 파이썬 명령에는 `AVATAR_CATALOG_DIR=tests/fixtures/catalog`를 준다(fixtures.sh는 스스로 준다).

## Review Focus

1. 묶음에 없는 모션 이름으로 `play_motion` → `Err`이고, 재생 중이던 것은 그대로다(연기의 `play`와 같은 규칙).
2. 형식 3 묶음(모션 없음)으로 만든 엔진 → `motion_names()`가 비고 `play_motion`은 `Err`. 연기는 그대로 된다.
3. 모션 끝을 넘어 `seek` → 마지막 프레임(쉬는 자세)에 머물고 `playing()`은 거짓. 앞으로 `seek`(시작 전) → 첫 프레임.
4. 연기 섞기 중에 `play_motion(blend > 0)` → 지금 화면 값에서 섞여 넘어가고 튀지 않는다. 반대로 모션 중 `play_blended` → 모션 값에서 섞인다.
5. 사람이 아닌 모션 타입 아바타(고양이 옷 `spitem003`, 타입 `cat`) → 그 타입의 클립을 쓴다.

---

### Task 1: 파이썬이 모션 클립을 묶음에 쓴다

**Files:**
- Modify: `pipeline/engine_bundle.py` (`FORMAT_VERSION`, 새 `motion_clips`, `write_bundle`, `main`)
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Produces:
  - `FORMAT_VERSION = 4`
  - `STAGE1_MOTIONS = ("smile", "cry", "angry")`
  - `motion_clips(motion) -> dict`: 입력은 `rig_model.Motion`(코드 모션, `motions.ALL`의 결과)이다. 돌려주는 값:
    `{"name", "fps": 30, "frames": motion.frames + 1, "faceSpan": [on, off] | None, "types": {type: index}, "clips": [{"bones", "morphs", "opacity", "tints"}]}`
    - `bones: {뼈: [[5개] × frames]}`, `morphs: {파트: {타깃: [값 × frames]}}`, `opacity: {파트: [값 × frames]}`, `tints: {역할: [색, [값 × frames]]}`
    - 트랙이 있는 이름만 넣는다. 각 타입의 값은 `motion_types.variant(motion, t)`이다.
  - `write_bundle(catalog, keys, out, head_box=None, failed=None, each=None, motions=())`
    - `motions`의 각 이름을 `motions/<이름>.json`으로 쓴다.
    - `manifest["motions"] = {이름: {"file", "sha256", "frames", "source": "code"}}`를 쓴다. 모션이 없으면 이 칸을 빈 dict로 둔다.
    - `manifest["formatVersion"] = 4`
  - CLI `--motions NAME ...`(기본: `--all`이면 `STAGE1_MOTIONS`, 기준 파일 묶음도 `STAGE1_MOTIONS`).

- [ ] **Step 1: 실패하는 시험을 쓴다** (`tests/test_engine_bundle.py`)

```python
def test_a_motion_clip_is_the_motion_sampled_a_frame_for_every_motion_type():
    m = next(make() for make in motions.ALL if make().name == "smile")
    got = engine_bundle.motion_clips(m)
    assert got["fps"] == 30 and got["frames"] == m.frames + 1
    assert set(got["types"]) == set(motion_types.TYPES)
    assert len(got["clips"]) == len({json.dumps(c, sort_keys=True) for c in got["clips"]})  # (each distinct clip once)
    for t, i in got["types"].items():
        v = motion_types.variant(m, t)
        clip = got["clips"][i]
        for b, bm in v.bones.items():
            assert clip["bones"][b] == [engine_bundle._bone_value(bm, f) for f in range(m.frames + 1)]
        for p, tr in v.opacity.items():
            assert clip["opacity"][p] == [engine_bundle._r5(tr.value(f)) for f in range(m.frames + 1)]

def test_the_bundle_keeps_its_old_files_byte_for_byte_with_the_motions(tmp_path):
    cat = Catalog()
    keys = ["base/-", "top/top003"]  # (구현자: fixture 카탈로그에 있는 아이템 두엇)
    engine_bundle.write_bundle(cat, keys, tmp_path / "a")
    engine_bundle.write_bundle(cat, keys, tmp_path / "b", motions=engine_bundle.STAGE1_MOTIONS)
    for f in ["shared.json", "catalog.json", *[p.relative_to(tmp_path / "a").as_posix() for p in (tmp_path / "a/items").rglob("*.json")]]:
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f
    man = json.loads((tmp_path / "b/manifest.json").read_text())
    assert man["formatVersion"] == 4 and set(man["motions"]) == {"smile", "cry", "angry"}
    assert json.loads((tmp_path / "a/manifest.json").read_text())["motions"] == {}
```

- [ ] **Step 2: 실패를 확인한다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -k "motion_clip or old_files" -q`
Expected: FAIL (`motion_clips` 없음)

- [ ] **Step 3: 구현한다**
  - `motion_clips`를 만든다. 클립 하나를 뽑는 부분은 `_gesture_clip`처럼 쓰되, 몸짓 규칙으로 거르지 않는다.
  - `motion_clips`는 `motions.ALL`에서 이름으로 모션을 찾는 도우미 `code_motion(name) -> Motion`과 함께 둔다. 모르는 이름은 `KeyError`.
  - `write_bundle`에 `motions`를 더한다. 파일은 기존 `_write`(sha256을 돌려줌)로 쓴다.

- [ ] **Step 4: 통과를 확인한다**

Run: 같은 명령. Expected: PASS. 이어서 `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q`도 모두 PASS.

- [ ] **Step 5: 커밋한다** — `Engine bundle: the fixed motions are written a clip per motion type in motions/ (format 4)`

### Task 2: 엔진이 형식 4 묶음과 모션 파일을 읽는다

**Files:**
- Modify: `engine/core/src/bundle.rs` (`FORMAT_VERSION`, `Manifest`, 새 `MotionClips`, `Bundle::from_files`, `Bundle`)
- Test: `engine/core/tests/bundle.rs`

**Interfaces:**
- Consumes: Task 1의 `motions/<이름>.json` 형식과 manifest의 `motions`.
- Produces:
  - `pub const FORMAT_VERSION: u32 = 4;`, `pub const OLDEST_FORMAT: u32 = 3;`
  - `Manifest.motions: BTreeMap<String, ManifestMotion>`(`#[serde(default)]`), `ManifestMotion { file: String, frames: usize, source: String }`
  - `pub struct MotionClip { bones: BTreeMap<String, Vec<[f64; 5]>>, morphs: BTreeMap<String, BTreeMap<String, Vec<f64>>>, opacity: BTreeMap<String, Vec<f64>>, tints: BTreeMap<String, (String, Vec<f64>)> }`
    (모든 칸 `#[serde(default)]`)
  - `pub struct MotionClips { name: String, fps: f64, frames: usize, face_span: Option<[f64; 2]>, types: BTreeMap<String, usize>, clips: Vec<MotionClip> }`
  - `Bundle.motions: HashMap<String, Arc<MotionClips>>`
    - 파일이 없는 모션은 아이템처럼 건너뛴다.
    - 있는데 읽을 수 없으면 `EngineError::Format`.
    - 클립의 프레임 수가 `frames`와 다르거나 `types`의 색인이 범위 밖이면 `EngineError::Format`.
  - `pub fn motion(&self, name: &str) -> Option<&Arc<MotionClips>>`, `pub fn motion_names(&self) -> Vec<String>`(정렬)

- [ ] **Step 1: 실패하는 시험을 쓴다** (`engine/core/tests/bundle.rs`)
  - `a_format_4_bundle_has_its_motions`: `common::bundle_files()`로 읽은 묶음의 `motion_names()` == `["angry", "cry", "smile"]`, `motion("smile").frames`가 manifest와 같음.
  - `a_format_3_bundle_is_still_read_without_motions`: 파일 맵의 manifest에서 `formatVersion`을 3으로, `motions`를 지운 묶음 → `Ok`, `motion_names()`가 빔.
  - `a_format_5_bundle_is_refused`: `formatVersion` 5 → `Err(EngineError::UnsupportedVersion(5))`.
  - `a_motion_whose_file_is_missing_is_left_out`: `motions/cry.json`을 맵에서 뺌 → `Ok`, 이름 목록에 `cry` 없음.
  - `a_motion_clip_of_the_wrong_length_is_refused`: 한 클립의 뼈 배열 하나를 한 칸 줄임 → `Err(EngineError::Format(_))`.

- [ ] **Step 2: 실패를 확인한다**

Run: `engine/scripts/fixtures.sh && (cd engine && cargo test -p avatar-engine --test bundle)`
Expected: 새 시험 FAIL. 이때 fixtures.sh가 Task 1의 형식 4 묶음을 쓰므로 기존 시험도 `UnsupportedVersion(4)`로 실패할 수 있다. 같은 Step 3에서 함께 고친다.

- [ ] **Step 3: 구현한다** (`bundle.rs`). 버전 검사는 `OLDEST_FORMAT..=FORMAT_VERSION`이다.

- [ ] **Step 4: 통과를 확인한다**

Run: `(cd engine && cargo test)`
Expected: 모든 시험 PASS. 기존 연기 기준 시험도 기준 파일을 다시 만든 것 말고는 바뀐 것 없이 통과한다. 다시 만든 기준 파일 가운데 `performances/`·`acting/`이 바뀌지 않았는지 확인한다(Task 5의 불변 시험이 나중에 고정한다).

- [ ] **Step 5: 커밋한다** — `Engine: a format 4 bundle is read with its motions; a format 3 one still is, without`

### Task 3: AvatarEngine이 모션을 재생한다

**Files:**
- Create: `engine/core/src/motion.rs` (클립에서 한 순간의 `Controls`)
- Modify: `engine/core/src/engine.rs` (`playing`을 `Play`로, `play_motion`, `motion_names`, `motion_duration`, `seek`·`stop`·`playing`·`controls`), `engine/core/src/lib.rs` (`mod motion`)
- Test: `engine/core/tests/motion.rs`

**Interfaces:**
- Consumes: Task 2의 `Bundle::motion`, `MotionClips`.
- Produces:
  - `motion::controls_at(clips: &MotionClips, motion_type: &str, frame: f64) -> Controls`
    - `motion_type`이 `types`에 없으면 `"human"`의 클립을 쓴다.
    - 프레임 사이는 앞뒤 프레임을 선형 보간한다. 뼈는 5칸 각각 보간한다.
    - `frame`은 `0..=frames-1`로 자른다.
    - 클립에 없는 이름은 `Controls`에 넣지 않는다. 불투명도 기본값은 그리기가 정한다.
  - `AvatarEngine`
    - `pub fn play_motion(&mut self, name: &str, at: f64, blend: f64) -> Result<(), EngineError>`
      - `at`은 앱 시계로 모션이 시작하는 순간이다. 연기 계획의 `origin`과 같은 역할이다.
      - 설계의 `play_motion(name, blend)`에 `at`을 더했다. 연기 계획과 달리 모션에는 시각이 없어서다.
      - 묶음에 없는 이름은 `EngineError::Input`이고, 하던 것은 그대로다.
      - blend가 범위 밖이면 `play_blended`와 같은 오류다.
      - blend > 0이고 무언가 재생 중이면, 그 순간(`at`)의 화면 `Controls`에서 `blend`초 동안 `controls::mix`로 섞는다.
    - `pub fn motion_names(&self) -> Vec<String>`, `pub fn motion_duration(&self, name: &str) -> Option<f64>`
      - 길이는 `(frames - 1) / fps`초다.
    - `play`/`play_blended`는 모션 재생을 대신한다.
      - `play_blended`가 모션 재생 중에 불리면, 그 순간 모션의 `Controls`에서 섞는다. 이를 위해 `Swap.old`가 연기 또는 모션을 담을 수 있게 한다.
      - 연기끼리의 섞기 결과는 지금과 같아야 한다.
    - `seek(seconds)`: 모션 재생 중이면 앱 시계로 받는다. 프레임은 `(seconds - at) * fps`다.
    - `playing()`: 모션은 `seconds - at`이 길이 이상이면 거짓이다.
    - `controls()`: 모션 재생 중이면 `motion::controls_at`에 악세사리를 더한다.
      - 반복 종류는 앱 시계로 돈다.
      - 「한 번」 종류는 `at`에서 시작한다(`accessory::apply`의 `once` 인자 = `Some(at)`).
      - 얼굴·감정 다이얼 값(`channels_of`)은 더하지 않는다.

- [ ] **Step 1: 실패하는 시험을 쓴다** (`engine/core/tests/motion.rs`)
  - `a_motion_plays_its_clip_frame_by_frame`: basic 조합 엔진, `play_motion("smile", 0.0, 0.0)`.
    프레임 0, 10, 마지막에서 `seek(k/30)` 뒤 `controls()`의 뼈·불투명도가 `motions/smile.json`의 human 클립 값과 같다(차이 < 1e-5).
    악세사리 뼈(`acc_`로 시작)는 비교에서 뺀다.
  - `between_frames_a_motion_is_the_straight_line_between_them`: 프레임 10.5의 값이 10과 11의 평균과 같다.
  - `a_cat_suit_plays_the_cat_clip`: basic + `spitem: spitem003` 선택. 쓰인 클립이 `types["cat"]`의 것이다.
  - `an_unknown_motion_is_refused_and_what_played_goes_on`: 연기 계획 재생 중 `play_motion("nope", ..)` → `Err(Input)`. `playing()` 참이고 `controls()`가 전과 같다.
  - `a_motion_ends_at_rest_and_stops_playing`: 길이 + 1초로 `seek` → 마지막 프레임 값, `playing()` 거짓. 시작 전 시각으로 `seek` → 첫 프레임.
  - `a_motion_taken_up_from_a_plan_blends_from_what_is_shown`: 계획 재생 중 `t`에서 `play_motion("cry", t, 0.5)`.
    `seek(t)`의 값 == 갈아타기 직전 계획의 `t` 값이고, `seek(t + 0.5)`의 값 == 모션 프레임 15의 값이다.
  - `a_plan_taken_up_from_a_motion_blends_from_the_motion`: 위의 반대(`play_blended`).
  - `a_blend_out_of_range_is_refused`: blend −1, 11, NaN → `Err(Input)`.
  - `a_format_3_engine_has_no_motions`: Task 2의 형식 3 맵으로 만든 엔진 → `motion_names()` 빔, `play_motion` → `Err`.

- [ ] **Step 2: 실패를 확인한다** — Run: `(cd engine && cargo test --test motion)`. Expected: FAIL (`play_motion` 없음).

- [ ] **Step 3: 구현한다**
  - `motion.rs`를 만들고 `engine.rs`의 상태를 `enum Play { Plan(Playing), Motion(MotionPlaying) }`으로 바꾼다.
  - `MotionPlaying { clips: Arc<MotionClips>, at: f64, now: f64, swap: Option<Swap> }`이다.
  - 섞기는 `Swap`이 `Box<Play>`를 담게 해서 연기·모션 어느 쪽이든 그 순간의 `Controls`를 내게 한다.
  - `Playing::controls_at`의 연기 계산은 그대로 둔다.

- [ ] **Step 4: 통과를 확인한다** — Run: `(cd engine && cargo test)`. Expected: 새 시험과 기존 시험(`chat_blend`, `acting_render` 포함) 모두 PASS.

- [ ] **Step 5: 커밋한다** — `Engine: an avatar plays a fixed motion by name, blending from and to a plan`

### Task 4: 모션의 기준 값·기준 그림과 비교한다

**Files:**
- Modify: `pipeline/engine_bundle.py` (`write_fixtures`에서 `motion_fixtures(out)` 호출, 새 `motion_fixtures`, `motion_picks`)
- Modify: `engine/fixtures/render_reference.js` (모션 picks 그리기)
- Test: `engine/core/tests/motion_render.rs`, `engine/core/tests/motion.rs`(기준 값 비교 추가)

**Interfaces:**
- Consumes: Task 1의 `motion_clips`, `code_motion`. Task 3의 `play_motion`.
- Produces:
  - `motion_fixtures(out)`
    - `STAGE1_MOTIONS` × `motion_types.TYPES`에 대해 `out/motions/<이름>__<타입>.frames.json`을 쓴다.
    - 내용은 `{"fps": 30, "frames": [...]}`이고, 각 프레임은 `reference_frames`와 같은 모양(`bones`·`morphs`·`opacity`·`tints`, 쉬는 값은 뺌)이다.
    - 값은 클립 파일이 아니라 `motion_types.variant(code_motion(name), t)`의 트랙에서 직접 뽑는다.
  - `motion_picks(out)`: `out/motions/picks.json` = `[{"motion", "combo", "frame"}]`.
    - 조합은 basic, coat이고, 모션마다 프레임은 0, `faceSpan` 가운데, 마지막이다.
  - `render_reference.js`는 picks마다 `refs/motion__<모션>__<조합>__<프레임>.png`를 그린다. 연기 picks와 같은 방법으로 프레임 값을 프로토타입에 준다.
  - `SOURCES_BESIDE`는 바꾸지 않는다(같은 스크립트).

- [ ] **Step 1: 실패하는 시험을 쓴다**
  - `motion.rs`에 `every_frame_of_the_stage1_motions_is_the_pipelines`를 둔다.
    - 세 모션 × 시험 조합(basic, cat 선택)의 모든 프레임에서 `controls()`가 기준 프레임과 같다.
    - 뼈·모프·색은 쉬는 값을 뺀 맵으로 비교하고, 불투명도는 모두 비교한다. 차이는 < 1e-5이고, 악세사리 뼈는 뺀다.
  - `motion_render.rs`의 `the_motion_picks_are_drawn_as_the_prototype_draws_them`
    - 각 pick을 엔진으로 그려 기준 그림과 비교한다(`acting_render.rs`의 비교 함수를 그대로 쓰고 `MAX_OFF` 0.003).
    - 기준 그림에는 악세사리가 없으므로 시험 조합의 악세사리가 움직이지 않는 프레임만 picks로 고른다. picks를 고르는 파이썬 쪽에서 맞춘다.

- [ ] **Step 2: 실패를 확인한다** — Run: `(cd engine && cargo test --test motion --test motion_render)`. Expected: FAIL (기준 파일 없음).

- [ ] **Step 3: 구현한다** — `motion_fixtures`, `motion_picks`, `render_reference.js`를 고친다.

- [ ] **Step 4: 통과를 확인한다**
  - Run: `engine/scripts/fixtures.sh && (cd engine && cargo test && cargo test --features gpu --test gpu_render)`
  - Expected: 모두 PASS.
  - GPU 시험이 모션 picks를 아직 그리지 않으면 `gpu_render.rs`에 같은 picks를 더한다(CPU 그림과 비교하는 기존 방식).

- [ ] **Step 5: 커밋한다** — `Engine tests: the fixed motions' frames and pictures are the pipeline's`

### Task 5: 기존 파일·연기 불변 시험과 묶음 크기

**Files:**
- Modify: `engine/core/tests/sources.rs` 또는 새 `engine/core/tests/unchanged.rs`
- Modify: `pipeline/engine_bundle.py` (`export`가 모션 크기를 따로 알림)
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Produces:
  - `bundle_size(out, only=None)`: `only`가 주어지면 그 하위 폴더(예: `"motions"`)만 센다. 돌려주는 값은 `(files, bytes, gz_bytes)`.
  - `export`가 인쇄하는 줄에 `motions: N개, X MB (Y MB gzipped)`를 더한다.

- [ ] **Step 1: 시험을 쓴다**
  - pytest `test_the_acting_references_do_not_change_with_the_motions(tmp_path)`:
    - `acting_fixtures(tmp_path/"a")`와, 모션을 넣은 `write_fixtures`가 쓴 `performances/`·`acting/` 파일을 비교한다. 같은 이름의 파일은 바이트까지 같아야 한다.
    - 시간이 길면 `SAMPLES` 중 둘만 쓴다. 구현자가 고르되, 고른 이유를 주석에 적는다.
  - pytest `test_bundle_size_counts_a_folder_alone`: 작은 묶음에서 `bundle_size(out, "motions")`의 파일 수가 3이다.

- [ ] **Step 2: 실패를 확인한다** — Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -k "references_do_not_change or size_counts" -q`. Expected: FAIL (`only` 인자 없음).

- [ ] **Step 3: 구현한다**

- [ ] **Step 4: 통과를 확인하고 크기를 잰다**
  - Run: 같은 pytest → PASS.
  - Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python pipeline/engine_bundle.py --items base/- --motions smile cry angry --out build/engine_bundle_stage1`
  - 출력의 모션 크기 줄을 기록한다(보고용). 모든 코드 모션의 크기는 세 모션의 평균 × `len(motions.ALL)`로 추정하고, 추정이라고 적는다.

- [ ] **Step 5: 커밋한다** — `Engine bundle: the acting references stay byte for byte with motions in, and the motions' size is told apart`

### Task 6: 웹 예제에서 모션을 그대로 재생해 본다

**Files:**
- Modify: `engine/ffi/web/src/lib.rs` (`AvatarEngine.play_motion`, `motion_names_json`, `motion_duration`)
- Modify: `engine/web/session.js`, `engine/web/main.js`, `engine/web/index.html`
- Test: `engine/web/test/example_smoke.mjs`(기존)에 모션 재생 경우 추가

**Interfaces:**
- Consumes: Task 3의 `play_motion(name, at, blend)`, `motion_names`, `motion_duration`.
- Produces (wasm):
  - `play_motion(name: &str, at: f64, blend: f64) -> Result<(), JsValue>`
  - `motion_names_json() -> String`
  - `motion_duration(name: &str) -> f64`(없으면 −1)
- 웹 예제
  - 지금의 「모션」 줄(연기 지시의 `motion` 프리셋, 연기 안에서 흉내 냄)은 그대로 둔다.
  - 그 아래에 「모션 그대로」 줄을 더한다: `<select id="fixedMotion">`, `<button id="playFixed">재생</button>`.
  - 고른 아바타(`directWho`)에게 `play_motion(name, now, 0.2)`를 부르고, 끝나면 대기로 돌아간다(`session.js`의 기존 대기 흐름).
  - 제목(`title`)은 「스튜디오 모션 탭과 같은 모션을 그대로 재생합니다」.

- [ ] **Step 1: 실패하는 시험을 쓴다** — `example_smoke.mjs`에 `fixed motion plays and the avatar goes back to idle`을 더한다.
  가짜 시계로 `smile` 재생 → 길이만큼 진행 → `playing` 거짓 → 대기 계획이 재생 중.

- [ ] **Step 2: 실패를 확인한다** — Run: `engine/scripts/build-web.sh && node engine/web/test/example_smoke.mjs`. Expected: FAIL.

- [ ] **Step 3: 구현한다**

- [ ] **Step 4: 통과를 확인한다** — 같은 명령 PASS. 이어서 `engine/scripts/serve-web.sh`로 예제를 띄울 수 있는지까지만 확인한다. 화면 확인은 사용자가 한다.

- [ ] **Step 5: 커밋한다** — `Engine web example: a fixed motion is played as it is, beside the acted one`

### Task 7: 문서와 보고

**Files:**
- Modify: `engine/README.md` (「새로 된 것」, 「묶음 형식 버전 4」 절: 3·4를 읽음, 칸은 더하기만 하고 지우거나 뜻을 바꾸면 버전을 올림, `motions/` 형식)
- Modify: `CLAUDE.md` 실시간 엔진 절: 모션 클립은 `motions.py`의 결과이고, 모션을 고치면 `fixtures.sh` → `cargo test` 대상이라는 것(기존 목록에 이미 `motions.py`가 있으면 「정해진 모션 클립도」 한 마디만)
- `docs/engine-app-guide.md`는 FFI(mobile)가 들어가는 단계(7)에서 고친다. 이 계획에서는 고치지 않는다.

- [ ] **Step 1: 문서를 고친다**
- [ ] **Step 2: 전체 확인을 돌린다**
  - Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py tests/test_engine_package.py -q && engine/scripts/fixtures.sh && (cd engine && cargo test)`
  - Expected: PASS.
- [ ] **Step 3: 커밋한다** — `Engine docs: format 4 and the fixed motions`
- [ ] **Step 4: 사용자에게 보고한다**
  - 결과: 시험 결과, 세 모션의 묶음 크기와 전체 추정, 웹 예제 실행 방법(`engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh`).
  - 다음 단계(모든 코드 모션 × 모든 타입, 눈 가림 흐림)로 넓혀도 되는지 묻는다.

## 뒤 단계 계획 (이 계획 다음에 따로 쓴다)

- 단계 2: 모든 코드 모션 × 모든 모션 타입, 포함 시험(모션 클립에서 걸러 낸 값 = 연기 클립), 눈 가림 흐림.
- 단계 3: 헤어(파이썬 헤어 파일과 `headChain`, 연기 바람 끄기, Rust 스프링, 갈아탈 때 이어받기, 헤어 끈 묶음 회귀).
- 단계 4~5: 디자이너 모션(그림 없음 → 그림 있음).
- 단계 6: 스튜디오 「스튜디오 / 엔진」 전환.
- 단계 7: mobile FFI·iOS·Android·패키지·`docs/engine-app-guide.md`.
