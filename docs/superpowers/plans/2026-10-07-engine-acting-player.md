# 엔진 패키지: 연기 재생 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 파이썬이 만든 연기 계획을 Rust 엔진이 시각 t에서 읽어 그리고, iOS·Android·웹 예제에서 두 아바타가 샘플 대화를 연기한다.

**Architecture:** 파이썬 내보내기(`pipeline/engine_bundle.py`)가 얼굴 규칙의 데이터, 몸짓·기호·효과 클립, 샘플 연기 계획과 기준 값(프레임별
제어값)을 쓴다. Rust 코어에 `face.rs`(채널 → 제어값), `curves.rs`(곡선), `performance.rs`(계획 → 채널 값), `body.rs`(숨·클립·합치기)를 더하고
엔진에 `play / seek / stop`을 더한다. 기준은 파이썬이 구운 연기 모션의 프레임별 값이다.

**Tech Stack:** Python 3(이 저장소의 파이프라인), Rust 1.99(serde, serde_json preserve_order, tiny-skia 0.11, thiserror), UniFFI 0.28,
wasm-bindgen, SwiftUI, Kotlin, Node + puppeteer-core(기준 그림).

**Spec:** `docs/superpowers/specs/2026-10-07-engine-acting-player-design.md`

## 이 계획을 읽는 법

옮기는 일(port)이 대부분이다. **옮길 코드의 정답은 파이썬 소스다.** 각 작업은 옮길 파이썬 함수의 위치, Rust 쪽 인터페이스, 데이터 형식,
시험을 적는다. Rust 본문은 파이썬을 줄 단위로 따라 쓴다. 파이썬과 다르게 동작하면 Rust를 고친다. 시험의 허용 오차를 넓히거나 경우를
빼서 통과시키지 않는다. 파이썬 연기 규칙(`pipeline/acting.py`, `face_channels.py`, `expressions.py`, `motions.py`, `motion_types.py`,
`joint_rules.py`)은 고치지 않는다.

## Global Constraints

- 파이썬 연기 규칙은 읽기만 한다. 고치는 파이썬 파일은 `pipeline/engine_bundle.py`와 그 시험뿐이다.
- 묶음 형식 버전은 작업 3에서 2가 된다(`formatVersion = 2`). 엔진은 다른 버전을 받으면 오류를 낸다. 연기 계획의 형식 버전은 따로 1이다.
- 엔진 core에는 플랫폼 코드·네트워크·파일 읽기·타이머·스레드가 없다. 시각은 앱이 준다.
- 값 비교의 허용 오차: 제어값 1e-3(투명도는 0.05), 곡선 1e-4. 한쪽에만 있는 값도 쉬는 값과 비교해 다르면 실패다. 쉬는 값: 뼈
  `[0,0,0,1,1]`, 모양 0, 색 0, 투명도는 쉬는 자세에서 보이는 부품(`eye`, `eye_pupil`, `drawn_teeth`)이면 100 아니면 0.
- 엔진의 제어값 형식은 지금과 같다: 뼈 `[tx, ty, rotate, sx, sy]`(크기는 배수), 모양 `{부품: {목표: 가중치}}`, 투명도 `{부품: 0..100}`,
  색 `{역할: (hex, 양)}`. 파이썬 모션의 뼈 크기는 %라서 100으로 나눈다.
- 그림 비교 기준은 지금과 같다(채널 차이 40 초과 픽셀의 비율 0.3% 미만).
- 잘못된 데이터(묶음, 연기 계획)는 오류로 돌려준다. 패닉하지 않는다. 시각은 0 미만이면 0, 길이 초과면 길이, 숫자가 아니면 0.
- 생성물(`engine/fixtures/out/`, 빌드 결과)은 커밋하지 않는다.
- 커밋 제목은 바뀐 것을 영어 문장으로. 메시지 끝에 다음 두 줄:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_013FcUx5VsB7P5Jgm9SoxmkS`
- 화면 확인은 스크린샷으로 하지 않는다. 숫자·로그로 확인하고 화면은 사용자가 본다.

## Review Focus

1. `seek`에 음수, 길이보다 큰 값, NaN, 무한대: 0 또는 길이로 보고 그린다. 패닉·NaN 없음 → 작업 7.
2. 60fps 시각(30fps 프레임 사이)에서 값이 이웃 두 프레임 값의 범위를 크게 벗어나지 않음(클립·숨의 이음) → 작업 7.
3. `stop` 뒤에는 쉬는 얼굴이고, 그 뒤 `setChannel`·`tick`이 재생 전과 같게 동작 → 작업 7.
4. 계획이 묶음에 없는 클립·감정·채널을 가리킬 때 `play`가 오류, 엔진 상태는 그대로 → 작업 7.
5. 키가 없는 층, 길이 0, 대사 없는 계획: 오류 없이 쉬는 얼굴 → 작업 6.

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `pipeline/engine_bundle.py` | (변경) 얼굴 데이터·연기 데이터 내보내기, 샘플 연기 계획과 기준 값 쓰기, 형식 버전 2 |
| `tests/test_engine_bundle.py` | (변경) 위의 시험 |
| `engine/fixtures/render_reference.js` | (변경) 반응표를 기준용 파일에서 읽기, 연기 프레임 그리기 |
| `engine/core/src/face.rs` | (신규) 채널 값 → 제어값 |
| `engine/core/src/curves.rs` | (신규) 단조 3차 곡선 |
| `engine/core/src/performance.rs` | (신규) 연기 계획 읽기, 시각 t의 채널 값, 대사 진행 |
| `engine/core/src/body.rs` | (신규) 숨·기울임, 클립, 합치기, 모션 타입 규칙, 관절 범위 |
| `engine/core/src/bundle.rs`, `controls.rs`, `engine.rs`, `lib.rs` | (변경) 데이터 형식, 반응표 제거, 재생 API |
| `engine/core/tests/face.rs`, `curves.rs`, `acting.rs`, `acting_render.rs` | (신규) 값·그림 비교 |
| `engine/ffi/mobile/src/lib.rs`, `engine/ffi/web/src/lib.rs` | (변경) `Performance`, `play / seek / stop` |
| `engine/web/*`, `engine/apple/Example/*`, `engine/android/app/*` | (변경) 두 아바타 대화 재생 화면 |
| `engine/README.md`, `docs/face-acting.md` | (변경) 사용법, 잰 숫자 |

기준 파일의 위치(모두 `engine/fixtures/out/` 아래, 커밋하지 않음):

| 파일 | 내용 | 만드는 작업 |
|---|---|---|
| `bundle/shared.json`의 `face` | 얼굴 데이터 | 1 |
| `face_cases.json` | `[{"pose": {채널: 값}, "controls": {bones, morphs, opacity, tints}}]` | 1 |
| `tables.json` | JS 시제품용 채널 반응표(묶음에서는 빠짐) | 3 |
| `bundle/shared.json`의 `acting` | 연기 데이터(클립, 상수, 모션 타입 규칙, 관절 범위) | 4 |
| `curve_cases.json` | `[{"keys": [[t, v]], "at": [[t, v]]}]` | 4 |
| `performances/<sample>__<who>.json` | 연기 계획(설계 문서 2.1의 형식) | 4 |
| `acting/<sample>__<who>.poses.json` | `{"fps": 30, "poses": [{채널: 값}]}`: 프레임별 `Performance.pose` | 4 |
| `acting/<sample>__<who>__<type>.frames.json` | `{"fps": 30, "frames": [{bones, morphs, opacity, tints}]}`: 구운 모션의 프레임별 제어값 | 4 |
| `acting/picks.json` | 그림 비교할 `[{"sample", "who", "combo", "frame"}]` | 8 |
| `refs/acting__<sample>__<who>__<frame>.png` | 기준 그림 | 8 |

---

### Task 1: 얼굴 데이터와 기준 경우 내보내기 (파이썬)

**Files:**
- Modify: `pipeline/engine_bundle.py` — `face_data()`, `face_cases()` 추가. `shared_data()`에 `"face": face_data()` 추가. `write_fixtures`가 `face_cases.json`을 씀
- Test: `tests/test_engine_bundle.py`

이 작업은 더하기만 한다. 묶음 형식 버전은 그대로 1, 반응표도 그대로 둔다(작업 3에서 뺀다).

**Interfaces — Produces:**

`face_data() -> dict`:
```json
{
  "channels": [{"name": "gaze_x", "lo": -1, "hi": 1}],
  "regions": {"brow_raise": "brows", "mouth": "mouth", "head": "head", "flush": "cheeks"},
  "visibleAtRest": ["drawn_teeth", "eye", "eye_pupil"],
  "gaze": [5.0, 4.0], "headTilt": 6.0, "headNod": 4.0,
  "headTurn": {"head": 2.0, "features": 6.0}, "headPitch": {"head": 2.0},
  "ears": {"rise": 5.0, "height": 59.0, "pitchMax": 1.5},
  "eyesWide": [12.0, 10.0], "cheekRaise": [4.0, 12.0],
  "mouthMax": 1.0, "teethHide": [0.375, 0.3751], "mouthOpening": 0.55, "mouthInner": "#rrggbb", "angerRed": "#rrggbb",
  "mouthTargets": {"mouth_open": "open"}, "spoken": ["mouth_open"], "shutShapes": ["frown"], "openShapes": ["open"],
  "lidTargets": {"lid_heavy": "heavy"}, "browTargets": {"brow_raise": "raise"},
  "browOnLids": {"angry": 0.35}, "browLids": {"angry": "angry"}, "lidShapes": {"heavy": [0.1, 0.1]}, "lidRest": -0.5, "lidFloor": -0.1,
  "exprBrowShow": [0.24, 0.32], "exprBrows": "expr_brows", "exprRidge": "expr_ridge",
  "asym": {"mouth": ["smile", "sad"]},
  "lidded": ["lids", "wink_lid"], "swapped": ["eye", "eye_pupil"],
  "expressions": {"joy": {"weight": 0.8, "extra": {"eye_smile": 0.12},
                          "face": {"morphs": {"mouth": {"smile": 1.0}}, "opacity": {"flush": 100.0},
                                   "bones": {"head": [0, 0, 0, 100, 100]}, "tints": {"skin": ["#rrggbb", 0.2]},
                                   "teethHidden": 0.0}}}
}
```
- `regions`: `face_channels.region_of`를 **모든 채널 이름**, 그리고 감정 표정의 얼굴에 나오는 **모든 부품·뼈·색 역할 이름**에 적용한 결과.
  값이 `"eyes"`인 것은 빼도 된다(없으면 `eyes`).
- `lidShapes`: `generated.LID_SHAPES` 중 값이 숫자 둘인 것만(값이 튜플의 튜플이면 뺀다: `limit_lids`의 `edge` 조건과 같다).
- `expressions[name].face.bones`의 값은 `[tx, ty, rotate, sx%, sy%]`(파이썬의 `(translate, rotate, scale)`을 편 것, 크기는 % 그대로).
  `neutral`은 넣지 않는다. 모션이 없는 감정은 `face`가 빈 값들이다.
- 값의 출처: `face_channels`의 상수(1~125행), `expressions.EXPRESSIONS`, `expressions.face(name)`, `expressions.LIDDED`, `expressions.SWAPPED`,
  `motions.HEAD_TURN / HEAD_PITCH / EARS_RISE / EAR_HEIGHT / EARS_PITCH_MAX / MOUTH_INNER / ANGER_RED`, `generated.BROW_LIDS / LID_REST / LID_SHAPES`.

`face_cases(seed=7) -> list`: 각 항목 `{"pose": {...}, "controls": {...}}`. `controls`는 `face_channels.controls(pose)`를 엔진 형식으로 바꾼 것
(뼈 `[tx, ty, rotate, sx/100, sy/100]`, 소수 5자리로 반올림). 경우:
1. 모든 채널을 각각 `lo`, `hi`, 그 절반에서 (값 0은 빼고).
2. 모든 감정을 0.5와 1.0에서 (`"expr:<name>"`).
3. 손으로 고른 조합(각각 한 경우): 말하는 입 + 미소(`mouth_open 0.7, smile 0.8`), 말하는 입 둘 + 감정(`mouth_open 0.8, mouth_e 0.6, expr:joy 1`),
   깜빡임 + 처진 눈꺼풀(`blink 0.6, lid_heavy 0.8`), 깜빡임 + 감정(`blink 1, expr:tired 1`), 눈웃음 0.4와 0.6, 윙크 0.5와 1,
   혀(`tongue_out 1, smile 0.6`), 비대칭 +0.3과 −0.3(`smile 0.8, brow_raise 0.5` 위에), 눈썹 문턱(`brow_raise` 0.2, 0.28, 0.4),
   눈썹이 눈꺼풀에 실리는 경우(`brow_angry 0.8`, `brow_sad 0.8`, `brow_low 0.8`), 감정 둘(`expr:joy 0.6, expr:shy 0.3`),
   부위별(`expr:joy@eyes 1, expr:joy@brows 0.8, expr:joy@mouth 0.4, expr:joy@cheeks 0.2, expr:joy@head 0`),
   부위별 + 전체(`expr:sad 0.5, expr:sad@mouth 1`), 기호 채널(`mark_exclaim 1.2`), 범위를 넘는 값(`smile 2, gaze_x -3`).
4. 씨앗 고정 난수 200경우: 채널 1~8개를 범위 안의 값으로, 감정 0~2개를 0~1로, 그중 절반은 부위 하나를 다른 값으로.

- [ ] **Step 1: 실패하는 시험** — `tests/test_engine_bundle.py`에 추가:
  - `test_the_face_data_names_every_channel_and_expression`: `face_data()`의 `channels` 이름 집합 == `face_channels.BY_NAME`, `expressions` 키 ==
    `EXPRESSIONS` − `neutral`, `expressions["joy"]["weight"] == 0.8`, `regions["brow_raise"] == "brows"`, `regions`에 `"eyes"` 값이 없어도 됨,
    `json.dumps(face_data())`가 됨(넘파이 값이 남지 않음).
  - `test_the_face_cases_are_the_rules_answers`: `face_cases()`가 300개 이상, 모든 경우의 `controls`가 `face_channels.controls(pose)`에서 다시
    계산한 것과 같음, 부위별 키(`"@"`)가 있는 경우와 `asym`이 있는 경우가 각각 하나 이상, 같은 씨앗이면 두 번 불러도 같음.
- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider` → 새 시험이 `AttributeError`로 실패하는지 확인.
- [ ] **Step 3: 구현** — 위 형식대로. 제어값을 엔진 형식으로 바꾸는 도우미 `_engine_controls(c)`를 두고 작업 4에서도 쓴다.
- [ ] **Step 4:** 시험 통과 확인. `engine/scripts/fixtures.sh`를 돌려 `face_cases.json`과 `shared.json`의 `face`가 생기는지, `cd engine && cargo test`가
  그대로 통과하는지 확인(Rust는 모르는 키를 무시한다).
- [ ] **Step 5: 커밋** — `Engine bundle: the face rules' data and their answers to a few hundred poses are written for the engine`

---

### Task 2: 얼굴 규칙 (Rust `face.rs`)

**Files:**
- Create: `engine/core/src/face.rs`
- Modify: `engine/core/src/bundle.rs` (`FaceData` 타입, `Shared.face: Option<FaceData>` — 이 작업에서는 없어도 읽히게 `Option`), `engine/core/src/lib.rs`
- Test: `engine/core/tests/face.rs`

**옮길 것:** `pipeline/face_channels.py`의 `controls`(194~410행)와 `limit_lids`(415~455행), `motions.ears_pitch`(87~91행).

**Interfaces — Produces:**
```rust
// engine/core/src/face.rs
/// The rig controls of a pose {channel: value, "expr:<name>": weight, "expr:<name>@<region>": weight}.
/// Channels the data lacks and expressions it lacks are errors (UnknownChannel / UnknownFeeling).
pub fn controls(face: &FaceData, pose: &BTreeMap<String, f64>) -> Result<Controls, EngineError>;
```
`Controls`는 지금의 `controls::Controls`(`bones: HashMap<String, [f32; 5]>` 등). `lib.rs`에서 `pub mod face;`로 공개한다(시험이 쓴다).

**주의할 곳 (파이썬과 똑같이):**
- 값은 채널의 `lo..hi`로 자른 뒤 쓴다(220행). 감정의 `extra`는 자르기 전에 더한다(213~215행), 가중치는 그 채널의 부위의 것.
- 뼈는 `c.bone`처럼 이동·회전은 더하고 크기는 곱한다. 파이썬의 크기는 %이므로 Rust에서는 처음부터 배수로 다룬다(`100 + x` → `1 + x/100`).
- 깜빡임의 `half`/`closed`(241행), 눈웃음의 절반 앞뒤(261~272행), 윙크의 0.9 문턱(280행), 이를 숨기는 smoothstep(326~327행).
- 입(292~322행): 말하는 모양 먼저, 합계 한도, `held_shut`은 줄이기 전 값으로 계산.
- 표정의 투명도(360~370행): `LIDDED`는 0.01 초과면 전부, `SWAPPED`는 0.5 이상이면 전부, 나머지는 가중치만큼. 쉬는 값에서의 변화를 더하고 0~100으로.
- 비대칭(375~384행), 눈썹이 그려지지 않은 얼굴의 눈썹(388~409행), `limit_lids`.
- 파이썬은 `c.morph`에서 가중치 0을 넣지 않는다(183행). 시험은 없는 값을 0으로 보므로 넣어도 된다.
- 계산은 `f64`로 하고 `Controls`에 넣을 때 `f32`로 바꾼다.

- [ ] **Step 1: 실패하는 시험** — `engine/core/tests/face.rs`: `engine/fixtures/out/face_cases.json`의 모든 경우에 대해
  `face::controls(&bundle.shared.face, &pose)`의 결과를 기준과 비교. `tests/controls.rs`의 양방향 비교를 `common/mod.rs`의
  `assert_controls(got: &Controls, want: &serde_json::Value, visible_at_rest: &[String], label: &str)`로 옮겨 함께 쓴다(뼈·모양·색 1e-3, 투명도 0.05,
  한쪽에만 있는 값은 쉬는 값과 비교). 실패 메시지에 경우 번호와 `pose`를 넣는다. 모르는 채널과 모르는 감정이 오류인지도 시험한다.
- [ ] **Step 2:** `cd engine && cargo test -p avatar-engine --test face` → 컴파일 오류 확인.
- [ ] **Step 3: 구현.**
- [ ] **Step 4:** 통과 확인. 실패하면 메시지의 경우를 파이썬에서 `face_channels.controls(pose)`로 직접 찍어 비교한다. `cargo test -p avatar-engine` 전체 통과, 경고 없음.
- [ ] **Step 5: 커밋** — `Engine core: a pose's rig controls come from the face rules themselves, as the pipeline computes them`

---

### Task 3: 반응표를 얼굴 규칙으로 바꾸기, 형식 버전 2

**Files:**
- Modify: `engine/core/src/controls.rs`, `bundle.rs`(`Tables`·`KeyTable`·`Answer` 제거, `Shared.face: FaceData` 필수, `look.head`와 `visibleAtRest`는
  `face` 데이터로, `FORMAT_VERSION = 2`), `engine.rs`(채널·감정 이름 확인을 `face` 데이터로), 관련 시험
- Modify: `pipeline/engine_bundle.py` (`FORMAT_VERSION = 2`, `shared_data()`에서 `tables` 제거, `face`에 `"lookHead": list(motions.LOOK_HEAD)` 추가,
  `write_fixtures`가 `tables.json`에 `rig_package.channel_tables()`를 씀), `tests/test_engine_bundle.py`
- Modify: `engine/fixtures/render_reference.js` (반응표를 `out/tables.json`에서 읽음)

**동작:** `controls::controls(shared, pose)`가 `pose.face` + `pose.feel`(→ `"expr:<name>"`) + 시선(`gaze_x`, `gaze_y`, `head_turn = lookHead[0]·x·head`,
`head_pitch = lookHead[1]·y·head`)을 한 채널 값 맵으로 만들어 `face::controls`를 부른다. 그 뒤 팔·다리 회전, 앞 팔 사본, 든 아이템 규칙은
지금 그대로 더한다. 범위를 넘는 채널 값은 `face::controls`가 자른다.

- [ ] **Step 1:** 파이썬 시험을 먼저 고친다(`shared.json`에 `tables`가 없고 `face.lookHead`가 있음, `formatVersion == 2`, `tables.json`이 생김) → 실패 확인.
- [ ] **Step 2:** 파이썬 구현, `engine/scripts/fixtures.sh`로 다시 만든다.
- [ ] **Step 3:** Rust 시험을 고친다: `tests/bundle.rs`의 버전 시험(다른 버전은 3으로), 깨진 묶음 시험 중 반응표에 기대던 것(`at`이 `values`보다 짧음)은
  얼굴 데이터의 깨진 경우(감정의 `face.bones` 값이 다섯 개가 아님 → `Format`)로 바꾼다. `tests/controls.rs`와 `tests/render.rs`는 그대로 통과해야 한다
  (JS 시제품의 기준과 같은 값·그림). 값을 넘겼을 때 끝 값이 되는 시험도 그대로.
- [ ] **Step 4:** Rust 구현. `cargo test` 전체 통과, 경고 없음. `tests/render.rs`의 가장 큰 차이 비율을 보고에 적는다(0.003 미만이어야 한다. 넘으면
  멈추고 어느 자세인지와 함께 보고).
- [ ] **Step 5:** `engine/scripts/build-web.sh && node engine/web/test/parity.mjs` → worst 0.
- [ ] **Step 6: 커밋** — `Engine: the channel tables give way to the face rules (bundle format 2)`

---

### Task 4: 연기 데이터, 샘플 계획, 기준 값 내보내기 (파이썬)

**Files:**
- Modify: `pipeline/engine_bundle.py` — `acting_data()`, `performance_json(perf)`, `curve_cases()`, `acting_fixtures(out)` 추가. `shared_data()`에
  `"acting": acting_data()`. `write_fixtures`가 `acting_fixtures`를 부름
- Test: `tests/test_engine_bundle.py`

**Interfaces — Produces:**

`acting_data() -> dict`:
```json
{
  "fps": 30,
  "regionLag": {"eyes": 0.0, "brows": 0.0333, "mouth": 0.0667, "cheeks": 0.1, "head": 0.1333},
  "gazeFollowLag": 0.1, "headFollow": [0.35, 0.25], "lidFollow": [0.3, 0.15], "aliveEase": 0.8,
  "body": {"breathEase": 0.6, "lean": 1.5, "laughBounce": [1.0, -1.5],
           "headBreath": 0.2, "bodyToHead": 256.0, "breathArms": [2.5, 2.0], "breathRef": 1.5},
  "effectEase": 0.3,
  "gestures": {"wave": {"human": {"frames": 61, "bones": {"forearm_R": [[0, 0, 0, 1, 1]]},
                                   "opacity": {"arm_front_R": [0.0]}, "hidden": {}}}},
  "marks": {"exclaim": {"frames": 30, "bones": {"exclaim": [[0, 0, 0, 1, 1]]}, "opacity": {"exclaim": [0.0]}}},
  "effects": {"heart_eyes": {"frames": 20, "swap": true, "bones": {}, "opacity": {"heart_eyes": [100.0]},
                             "hidden": {"eye_pupil": [0.0]}, "morphs": {"heart_eyes": {"beat": [0.0]}}}},
  "strip": {"tub": {"bones": ["forearm_L"], "opacity": []}, "suit": {"bones": ["forearm_L"], "opacity": ["arm_front_R"]}},
  "limits": {"upperarm_L": [-2.5, 2.5], "forearm_R": [-150, 160]}
}
```
- 클립의 뼈 값은 프레임별 `[tx, ty, rotate, sx, sy]`(크기는 배수), 프레임 수는 배열 길이와 같다.
- `gestures[name][type]`: `motion_types.variant(acting.gesture_motion(name), type)`의 0..`m.frames` 프레임. `acting.Performance.bodies`의 몸짓 부분
  (915~941행)과 **같은 걸러내기를 미리 적용**한다: 뼈는 `GESTURE_BONE` 또는 `GESTURE_EFFECT`에 맞고 `GESTURE_SKIP[name]`에 없는 것, `opacity`는
  `GESTURE_EFFECT`에 맞는 부품, `hidden`은 `GESTURE_HIDES[name]`의 부품. 몸짓 이름: `acting.GESTURE_TAGS`의 값, `GESTURE_WORDS`의 키,
  `GESTURE_FEELINGS`의 몸짓, `GESTURE_MOTIONS`의 키를 모두 모은 것. 모션 타입: `motion_types.TYPES`의 키 모두.
- `marks[name]`: `acting.mark_clip(name)`의 `f0..f1` 프레임(877~892행과 같은 부품).
- `effects[name]`: `acting.effect_clip(name)`의 `a..b` 프레임. `swap`은 `name in acting.EFFECT_SWAPS`. `morphs`는 `morphed` 부품의 목표별 값
  (`acting._motion` 2203~2212행). 이름은 `rig_pose.EFFECTS`의 키 모두.
- `strip[type]`: `human`은 넣지 않는다. 그 타입의 `motion_types.stripped`가 빼는 뼈와 투명도를, **클립과 숨이 건드릴 수 있는 모든 이름**
  (모든 몸짓·기호·효과 클립의 뼈·투명도 이름 + `motions.breath_arms`의 뼈 + `root`, `head`)에 대해 실제로 `stripped`를 적용해 얻는다
  (그 이름들을 가진 빈 모션을 만들어 넣고 남은 것을 본다).
- `limits`: 위 이름들 중 `joint_rules.limit(bone)`이 있는 것.

`performance_json(perf) -> dict`: 설계 문서 2.1의 형식. `layers[name] = {"keys": {채널: [[t, v]]}, "pulses": {채널: [[[t, v]]]}}`(`Curves.keys`,
`Curves.pulses` 그대로), `alive`는 `{"channel", "amplitude", "periods", "phases", "lifted"}`, `gestures`는 `{"start", "name", "size"}`
(`perf.gesture_sizes.get(i, 1.0)`), `marks`는 `{"start", "name"}`, `effects`는 `{"start", "end", "name"}`, `lines`는
`{"speaker", "text", "line", "t0", "t1", "chars"}`, `"formatVersion": 1`, `"duration"`.

`curve_cases() -> list`: `acting.Curves`의 한 줄(`_at`)에 대한 경우. 키 하나, 키 둘, 같은 시각의 키 둘(뒤의 것이 이김), 방향이 바뀌는 키,
같은 값이 이어지는 키, 순서가 뒤섞인 키, 씨앗 고정 난수 20줄. 각 `{"keys": [[t, v]], "at": [[t, v]]}`, `at`은 첫 키 0.5초 전부터 끝 키 0.5초 뒤까지 0.01초 간격.

`acting_fixtures(out)`: 샘플 `("greeting", "celebrate", "worry", "tease", "short")`마다 `acting.chat_motions`와 같은 방식으로 나·상대의
`Performance`를 만든다(스튜디오의 채팅이 샘플을 대본으로 바꾸는 방식: `tools/studio_server.py`의 `/api/chat` 처리를 따른다. 모델 없이).
- `performances/<sample>__<who>.json` ← `performance_json(perf)`
- `acting/<sample>__<who>.poses.json` ← `{"fps": 30, "poses": perf.poses(30)}`(값 6자리 반올림)
- `acting/<sample>__<who>__<type>.frames.json` ← `acting._motion(perf, name, 30, type)`의 프레임별 제어값(엔진 형식, 5자리 반올림). `type`은 모든
  샘플에 `human`, `greeting`과 `celebrate`에는 `tub`, `suit`, `legfix`, `cat`, `animal`도.
- `curve_cases.json`
- `performances/index.json` ← `{"samples": [{"id", "title"}], "combos": {"me": 기본 조합의 선택, "other": 코트 조합의 선택}}`(예제 앱이 읽는다.
  조합은 `fixture_combos`의 `basic`과 `coat`)

- [ ] **Step 1: 실패하는 시험:**
  - `test_the_acting_data_has_every_clip_for_every_type`: 몸짓마다 타입 여섯 개, 클립의 모든 뼈 값이 길이 5이고 프레임 수가 `frames`와 같음,
    `strip`에 `human`이 없고 `suit`의 `opacity`에 `arm_front_R`이 있음, `limits["forearm_R"] == list(joint_rules.limit("forearm_R"))`, `json.dumps`가 됨.
  - `test_a_performance_is_written_as_the_actor_made_it`: 인사 샘플의 나에 대해 `performance_json`의 `duration`, 층 이름, 키 개수, 몸짓 목록이
    `Performance`와 같고 `lines[0]["chars"]`가 있음.
  - `test_the_reference_frames_are_the_baked_motion`: `human` 프레임의 한 프레임(예: 프레임 40)의 뼈·모양·투명도가 `acting._motion`의 그 프레임
    트랙 값과 같음(뼈 크기는 100으로 나눈 값).
- [ ] **Step 2:** 실패 확인. **Step 3:** 구현. **Step 4:** 통과 확인, `engine/scripts/fixtures.sh` 실행, `shared.json`의 크기(전체와 gzip)와
  `acting/` 폴더 크기를 보고에 적는다. `cd engine && cargo test` 통과(Rust는 모르는 키를 무시).
- [ ] **Step 5: 커밋** — `Engine bundle: the gestures', marks' and effects' clips, the sample chats' acting plans and their baked frames are written`

---

### Task 5: 곡선 (Rust `curves.rs`)

**Files:** Create `engine/core/src/curves.rs`; Modify `lib.rs`; Test `engine/core/tests/curves.rs`

**옮길 것:** `acting.Curves`(755~808행)와 `_monotone`(811~828행).

**Interfaces — Produces:**
```rust
pub struct Track { /* times, values, slopes, prepared once */ }
impl Track {
    pub fn new(keys: &[(f64, f64)]) -> Track;      // sorted by time, keys at one time (rounded to 1e-6): the last wins
    pub fn at(&self, t: f64) -> f64;                // Curves._at: held before the first key and after the last
    pub fn first(&self) -> Option<(f64, f64)>;      // the earliest key
}
pub struct Curves { /* channel -> base Track, channel -> pulse Tracks */ }
impl Curves {
    pub fn new(keys: &BTreeMap<String, Vec<(f64, f64)>>, pulses: &BTreeMap<String, Vec<Vec<(f64, f64)>>>) -> Curves;
    pub fn channels(&self) -> impl Iterator<Item = &String>;
    pub fn value(&self, channel: &str, t: f64) -> f64;   // Curves.value: the base eases in over the 0.1 s before its first key
}
```
빈 키의 줄은 0. NaN·무한대인 키는 읽을 때 버린다.

- [ ] **Step 1: 실패하는 시험** — `curve_cases.json`의 모든 경우에서 `Track::new(keys).at(t)`가 기준과 1e-4 안. `Curves::value`의 첫 키 앞 0.1초 이음
  (첫 키 `(1.0, 0.8)`일 때 `t=0.9`에서 0, `t=0.95`에서 `0.8 × smoothstep(0.5) = 0.4`, `t=1.0`에서 0.8), 동작 둘이 겹치면 더해지는지, 없는 채널은 0.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: an acting layer's curves flow through their keys as the actor's do`

---

### Task 6: 연기 계획 읽기와 채널 값 (Rust `performance.rs`)

**Files:** Create `engine/core/src/performance.rs`; Modify `bundle.rs`(`ActingData` 타입, `Shared.acting`), `lib.rs`(`EngineError::Performance(String)`,
`UnsupportedPerformance(u32)`); Test `engine/core/tests/acting.rs`

**옮길 것:** `acting.Performance.pose`(944~974행).

**Interfaces — Produces:**
```rust
pub const PERFORMANCE_FORMAT: u32 = 1;
pub struct Line { pub speaker: String, pub text: String, pub line: u32, pub t0: f64, pub t1: f64, pub chars: Vec<(u32, f64)> }
pub struct Clip { pub start: f64, pub name: String, pub size: f64 }          // gestures (marks: size 1)
pub struct Effect { pub start: f64, pub end: f64, pub name: String }
pub struct Performance { /* duration, layers: BTreeMap<String, Curves>, alive, gestures, marks, effects, lines */ }
impl Performance {
    pub fn from_json(bytes: &[u8]) -> Result<Performance, EngineError>;   // Performance(..) for bad JSON, UnsupportedPerformance for the version
    pub fn duration(&self) -> f64;
    pub fn lines(&self) -> &[Line];
    /// The line being said at t and how many of its characters are said: the last line with t0 <= t < t1.
    pub fn said(&self, t: f64) -> Option<(usize, u32)>;
    /// {channel: value} at t: Performance.pose (the body layer left out).
    pub fn pose(&self, acting: &ActingData, t: f64) -> BTreeMap<String, f64>;
}
pub fn clamp_time(t: f64, duration: f64) -> f64;   // NaN -> 0, below 0 -> 0, past the end -> the end
```
- `pose`는 파이썬과 같이: 층마다(`body` 제외) 채널을 더하고, `"expr:<name>"` 채널은 부위마다 `"expr:<name>@<region>"`에 `value(ch, t − regionLag[region])`를
  더하고 원래 키에도 `value(ch, t)`를 더한다. 이미 `"@"`가 있는 채널은 그대로 더한다. 그 뒤 미세한 흔들림(`alive`), 시선을 따라가는 고개와 눈꺼풀
  (`gaze`·`look`·`saccade` 층의 `gaze_x`·`gaze_y`를 `gazeFollowLag` 전 시각에서).
- `said`: `chars`는 `[n, s]`(s초부터 앞 n글자가 말해짐). `t`에서 `s <= t`인 것 중 가장 큰 `n`.
- 값이 숫자가 아닌 키, 길이가 음수인 계획은 `Performance(..)` 오류. 층이 없거나 비어 있어도 된다.

- [ ] **Step 1: 실패하는 시험** — `tests/acting.rs`:
  - `every_frames_pose_is_the_actors`: 샘플 다섯 × 두 사람, `poses.json`의 모든 프레임에서 `pose(k / 30)`의 모든 채널이 1e-4 안(한쪽에만 있는 채널은 0과 비교).
  - `the_line_being_said_is_told`: 인사 샘플에서 `lines`의 `t0` 직전은 그 전 대사(또는 없음), `t0`에서 그 대사, 글자 수가 시간이 가며 줄지 않음,
    `t1` 뒤 다음 대사 전에는 없음.
  - `a_plan_of_nothing_rests`(Review Focus 5): `{"formatVersion": 1, "duration": 0, "layers": {}}`가 읽히고 `pose(0)`이 비어 있음(또는 모두 0), `said(0)`이 없음.
  - `a_broken_plan_is_refused`: 깨진 JSON, 버전 2, `duration`이 문자열 → 각각 맞는 오류.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과.
- [ ] **Step 5: 커밋** — `Engine core: an acting plan is read and gives the face's channels at any moment, as the actor's pose does`

---

### Task 7: 몸과 클립, 재생 API (Rust `body.rs`, `engine.rs`)

**Files:** Create `engine/core/src/body.rs`; Modify `engine.rs`, `controls.rs`, `lib.rs`(`EngineError::UnknownClip(String)`); Test `engine/core/tests/acting.rs`(추가)

**옮길 것:** `acting.Performance.bodies`(847~942행), `face_channels.pose_motion`의 합치기(461~474행), `acting._motion`의 효과 모양(2203~2212행),
`motion_types.stripped`(데이터 `strip`으로), `joint_rules.conform`(데이터 `limits`로), `motions.breath_head`·`breath_arms`(148~159행).

**Interfaces — Produces:**
```rust
// body.rs
pub struct Breath { /* phase at every 1/fps frame, prepared from the body layer once */ }
impl Breath { pub fn new(body: Option<&Curves>, duration: f64, fps: f64) -> Breath; }
/// The rig controls of a performance at t for a motion type: the face rules on its pose (plus `added` channels),
/// then the breath, lean and bounce, the marks, effects and gestures, the type's stripping and the joints' ranges.
pub fn controls_at(shared: &Shared, perf: &Performance, breath: &Breath, t: f64, motion_type: &str,
                   added: &BTreeMap<String, f64>) -> Result<Controls, EngineError>;
/// Every clip, feeling and channel the plan names is in the bundle (else UnknownClip / UnknownFeeling / UnknownChannel).
pub fn check(shared: &Shared, perf: &Performance) -> Result<(), EngineError>;

// engine.rs
impl AvatarEngine {
    pub fn play(&mut self, performance: std::sync::Arc<Performance>) -> Result<(), EngineError>;  // checked first; the state kept on error
    pub fn seek(&mut self, seconds: f64);
    pub fn stop(&mut self);
    pub fn playing(&self) -> bool;
}
```
- `AvatarEngine::controls()`: 재생 중이면 `controls_at(shared, perf, breath, clamp_time(t), scene.motion_type, added)`. `added`는 `setChannel`·`setFeeling`·
  `setLook`으로 넣은 지금 값(따라가는 자세 `pose`의 얼굴·감정·시선을 채널 맵으로). 팔·다리 직접 조작은 재생 중에는 더하지 않는다. 재생하지 않으면 지금과 같다.
- **숨**(862~876행): 파이썬은 프레임 `k`마다 `phase += 2π / (fps · max(0.5, body.value("breath", k/fps)))`를 누적한 뒤 그 프레임의 값을 쓴다. `Breath`가
  프레임별 `phase`를 미리 계산한다. 시각 `t`의 값은 프레임 `⌊t·fps⌋`와 그다음 프레임에서 각각 계산한 **제어값 기여분**을 선형으로 잇는다(프레임 시각에서는
  파이썬과 같다). `ends`(시작·끝에서 잦아듦), `lean`, `bounce`도 같은 방식으로 프레임 값에서 잇는다.
- **클립**: 시작 프레임 `k0 = round(start · fps)`. 시각 `t`의 클립 프레임은 `t·fps − k0`(실수). 그 앞뒤 정수 프레임 값을 선형으로 잇고, 범위 밖이면 그 클립은
  기여하지 않는다. 몸짓의 크기 배율: 이동·회전은 `× size`, 크기는 `1 + (s − 1) × size`. 효과: 켜진 동안 `w = min(1, (t − start)/ease, (end − t)/ease)`,
  `swap`이면 `w >= 0.5 ? 1 : 0`, 아니면 `max(0, w)`. 클립 프레임은 `(k − k0) mod frames`(반복). 프레임 사이를 이을 때 반복의 끝과 처음 사이는 잇지 않고
  앞 프레임 값을 쓴다.
- **합치기**: 뼈는 더하고(크기는 곱), 클립이 보이는 부품은 `max(지금 값 또는 0, 클립 값)`, 숨기는 부품은 `min(지금 값 또는 쉬는 값, 클립 값)`.
- **효과의 모양**: 효과가 켜진 동안(`start <= t <= end`) 그 부품·목표의 모양 가중치를 클립 값으로 **바꾼다**(더하지 않는다). 꺼져 있을 때는 얼굴 규칙이 낸 값
  그대로 둔다(파이썬은 그 부품이 숨겨진 동안 다른 값을 넣기도 하지만 보이지 않는다. 아래 시험의 예외 참고).
- **모션 타입**: `strip[type]`의 뼈와 투명도를 뺀다. **관절 범위**: `limits`에 있는 뼈의 회전을 범위로 자른다.

- [ ] **Step 1: 실패하는 시험** — `tests/acting.rs`에 추가:
  - `every_frame_is_the_baked_motions`: 모든 `frames.json`(샘플 × 사람 × 타입)의 모든 프레임에서 `controls_at(.., k/30, type, 빈 맵)`을
    `assert_controls`로 비교. **예외 하나**: 효과가 모양을 바꾸는 부품(`acting.effects[*].morphs`의 부품)은, 기준에서 그 부품의 투명도가 0인 프레임에서는
    모양을 비교하지 않는다.
  - `between_frames_nothing_jumps`(Review Focus 2): 인사 샘플에서 `t = (k + 0.5)/30`의 모든 뼈 값이, 프레임 `k`와 `k+1` 값의 범위에서 그 둘 차이의
    0.5배 + 1e-3 넘게 벗어나지 않음.
  - `any_time_is_drawn`(Review Focus 1): `seek`에 `-5.0`, `1e9`, `NaN`, `INFINITY`를 넣고 `render`가 `545×763×4` 바이트이고 제어값이 모두 유한.
  - `a_plan_naming_what_the_bundle_lacks_is_refused`(Review Focus 4): 몸짓 이름을 `"nope"`로 바꾼 계획 → `play`가 `UnknownClip`, 그 전에 재생하던
    계획은 그대로 재생 중.
  - `stopping_rests_and_the_dials_work_again`(Review Focus 3): `play` → `seek(중간)` → `stop` 뒤 `controls()`가 새 엔진의 쉬는 값과 같고,
    `set_channel("smile", 1)` + `snap` 뒤 제어값이 재생한 적 없는 엔진과 같음.
  - `a_dial_turned_while_playing_adds_to_the_plan`: 재생 중 `set_look(0.5, 0, 0)` + `snap`이 `pupils` 뼈의 x 이동을 `gaze[0] × 0.5`만큼(범위 안에서) 더함.
- [ ] **Step 2~4:** 실패 확인, 구현, 통과. 다르면 실패 메시지의 샘플·타입·프레임·이름으로 파이썬의 그 프레임을 직접 찍어 비교한다.
- [ ] **Step 5: 커밋** — `Engine core: a performance is played: the breath, the gestures, marks and effects over the face, frame for frame the baked motion`

---

### Task 8: 그림 비교

**Files:** Modify `pipeline/engine_bundle.py`(`acting_picks(out)`: 고른 프레임을 `acting/picks.json`에), `engine/fixtures/render_reference.js`,
`engine/scripts/fixtures.sh`; Create `engine/core/tests/acting_render.rs`; Modify `engine/core/tests/render.rs`(픽셀 비교 도우미 `off`를 `common/mod.rs`로)

- 고르는 프레임: 샘플마다 나·상대 각각 (a) 몸짓이 있으면 그 몸짓의 가운데 프레임, (b) 기호가 있으면 뜬 지 10프레임 뒤, (c) 효과가 있으면 켜진 구간의 가운데,
  (d) 감정 층의 값이 가장 큰 프레임, (e) 길이의 1/3과 2/3 지점. 조합은 나 = `basic`, 상대 = `coat`.
- 기준 그림: `render_reference.js`가 조합의 패키지로 `RigEngine`을 만들고, `frames.json`의 그 프레임 제어값을 그대로 그리게 한다(`engine.controls`를 그 값을
  돌려주는 함수로 바꾼 뒤 `draw`). 파일 `refs/acting__<sample>__<who>__<frame>.png`. `RigEngine.draw`가 제어값을 어디서 얻는지 `catalog/rig_engine.js`에서
  확인하고 맞춘다.
- Rust 시험 `every_picked_frame_draws_the_reference`: 조합으로 엔진을 만들고 `play` → `seek(frame / 30)` → `render(545, 763)` → 기준과 비교(0.003 미만).
  가장 큰 값을 찍는다. `native/acting__….rgba`도 쓴다(웹 비교용).

- [ ] **Step 1:** 파이썬 시험(`acting_picks`가 샘플마다 프레임을 고르고 모두 범위 안) → 실패 → 구현 → 통과.
- [ ] **Step 2:** 기준 렌더러 변경, `engine/scripts/fixtures.sh` 실행, 기준 그림 개수 확인.
- [ ] **Step 3:** Rust 시험 작성 → 실패 확인 → 통과시킴. 가장 큰 차이가 0.003 이상이면 **멈추고** 그 프레임의 차이 그림을 `engine/fixtures/out/diff/`에 만들어
  원인을 찾는다(0.01 위로 기준을 올리지 않는다).
- [ ] **Step 4:** `engine/web/test/parity.mjs`에 연기 프레임 비교를 더한다(작업 9의 웹 API가 필요하면 그 작업으로 미루고 보고에 적는다).
- [ ] **Step 5: 커밋** — `Engine: picked moments of the sample chats are drawn as the pipeline's frames draw`

---

### Task 9: 모바일·웹 연결

**Files:** Modify `engine/ffi/mobile/src/lib.rs`, `engine/ffi/mobile/tests/api.rs`, `engine/ffi/web/src/lib.rs`, `engine/web/test/parity.mjs`,
`engine/apple/AvatarEngine/Tests/AvatarEngineTests/RenderTests.swift`

**Interfaces — Produces (UniFFI; Swift/Kotlin 이름은 생성기가 정한다):**
```rust
#[derive(uniffi::Record)] pub struct SpokenLine { pub speaker: String, pub text: String, pub start: f64, pub end: f64 }
#[derive(uniffi::Record)] pub struct Said { pub line: u32, pub chars: u32 }
#[derive(uniffi::Object)] pub struct Performance { inner: Arc<avatar_engine::Performance> }
#[uniffi::export] impl Performance {
    #[uniffi::constructor] pub fn new(json: Vec<u8>) -> Result<Arc<Self>, MobileError>;
    pub fn duration(&self) -> f64;
    pub fn lines(&self) -> Vec<SpokenLine>;
    pub fn said(&self, seconds: f64) -> Option<Said>;   // line: index into lines()
}
// AvatarEngine: play(performance: Arc<Performance>) -> Result<(), MobileError>; seek(seconds: f64); stop(); playing() -> bool
```
웹(wasm-bindgen): `new Performance(bytes: Uint8Array)`, `duration`, `linesJson(): string`(`[{speaker, text, start, end}]`), `saidLine(seconds): number`(없으면 −1),
`saidChars(seconds): number`, 엔진의 `play(performance)`, `seek(seconds)`, `stop()`, `playing()`.

- [ ] **Step 1: 실패하는 시험:** `api.rs`에 인사 샘플을 읽어 `play` → `seek(1.0)` → `render_into` → 버퍼가 배경색만은 아님, `said`가 대사를 알려 줌,
  깨진 JSON이 오류. Swift 시험에 같은 것(시뮬레이터 `iPhone 15 Pro, OS=17.5`), `parity.mjs`에 연기 프레임이 맥의 `native/acting__….rgba`와 같은지.
- [ ] **Step 2~4:** 실패 확인, 구현, `cargo test`, `engine/scripts/build-ios.sh` + `xcodebuild test`, `engine/scripts/build-web.sh` + `node engine/web/test/parity.mjs`,
  `engine/scripts/build-android.sh`(빌드만).
- [ ] **Step 5: 커밋** — `Engine for the apps: a performance is loaded, played and sought from Swift, Kotlin and JS`

---

### Task 10: 웹 예제 (두 아바타 대화)

**Files:** Modify `engine/web/index.html`, `engine/web/main.js`, `engine/scripts/serve-web.sh`(`performances` 폴더도 연결)

화면: 아바타 둘(상대 왼쪽 = `coat` 조합, 나 오른쪽 = `basic` 조합), 말풍선(지금 말하는 사람과 말한 글자까지), 샘플 선택, 재생/멈춤, 다시, 시각 슬라이더와
`3.2 / 8.5초`, `계산·그리기 N ms (두 명)`. 시계는 `performance.now()`로 앱이 가진다. 끝에 닿으면 멈춘다. 슬라이더를 끌면 멈춘 채 그 시각을 보인다.
샘플 목록과 조합은 작업 4가 쓴 `performances/index.json`(`{"samples": [{"id", "title"}], "combos": {"me": {...}, "other": {...}}}`)에서 읽는다.
오류(파일 없음, 엔진 오류)는 화면에 글로 보인다.

- [ ] **Step 1:** 구현. **Step 2:** 확인 — `engine/scripts/serve-web.sh`를 띄우고 `curl`로 `index.html`, `performances/index.json`, 계획 파일 하나가 200인지,
  Node에서 `main.js`가 쓰는 엔진 호출 순서(`play`, `seek`, `render`, `saidLine`)를 `pkg-node`로 한 번 돌려 오류가 없는지 본다. 서버를 끈다. 브라우저 화면은
  사용자가 본다.
- [ ] **Step 3: 커밋** — `Engine web example: two avatars act the sample chats, with a time slider and the line being said`

---

### Task 11: iOS 예제

**Files:** Modify `engine/apple/Example/Sources/ContentView.swift`, `engine/apple/Example/project.yml`(`performances` 폴더를 리소스로)

작업 10과 같은 화면. 엔진 둘과 버퍼 둘(`renderInto`), `TimelineView`로 매 프레임 `seek` → 그리기. 시계는 `Date`. 콘솔에 불러오기 결과와 1초 평균 프레임 시간(두 명)을
`print`한다. 파일 목록은 `FileManager.subpathsOfDirectory`로 읽는다(지금 방식).

- [ ] **Step 1:** 구현. **Step 2:** `xcodegen generate`, 시뮬레이터 빌드(`BUILD SUCCEEDED`), 시뮬레이터에 설치·실행해 콘솔에서 불러오기 성공과 프레임 시간이
  찍히는지 확인(`xcrun simctl launch --console-pty`), 앱과 시뮬레이터를 끈다.
- [ ] **Step 3: 커밋** — `Engine iOS example: two avatars act the sample chats`

---

### Task 12: Android 예제

**Files:** Modify `engine/android/app/src/main/java/dev/avatar/example/MainActivity.kt`, `engine/scripts/build-android.sh`(`performances`를 assets로)

작업 10과 같은 화면(`Spinner`, 버튼, `SeekBar`). 엔진 둘, 직접 버퍼 둘, `Choreographer`로 매 프레임. 수명 주기 처리(`onResume`/`onPause`/`onDestroy`)는 지금처럼.
`Log.i("avatar", …)`로 불러오기 결과와 1초 평균 프레임 시간.

- [ ] **Step 1:** 구현. **Step 2:** `build-android.sh` + `./gradlew assembleDebug`, 에뮬레이터(`Pixel_8_API_34`, 창 없이)에 설치·실행(화면을 깨운 뒤), `adb logcat -s avatar`에서
  불러오기 성공과 프레임 시간 확인, 크래시 없음 확인, 에뮬레이터를 끄고 `./gradlew --stop`.
- [ ] **Step 3: 커밋** — `Engine Android example: two avatars act the sample chats`

---

### Task 13: README와 잰 숫자

**Files:** Modify `engine/README.md`, `docs/face-acting.md`(단계 표의 6단계 줄에 연기 재생 추가)

- 연기 재생 사용법(API, 시계는 앱이, 재생 중 직접 조작), 「규칙이 앱에 들어가는 방법」(로직은 Rust 코드, 값은 묶음), 파이썬 규칙을 고친 뒤의 절차
  (`engine/scripts/fixtures.sh` → `cargo test` → 어긋난 곳을 Rust에서 고침).
- 잰 숫자: 공통 파일 크기의 변화(반응표 제거 전후, gzip), 연기 계획 하나의 크기, 두 아바타 프레임 시간(맥, iOS 시뮬레이터, Android 에뮬레이터),
  값 비교한 프레임 수, 그림 비교의 가장 큰 차이.
- 아직 안 하는 것(대사에서 계획 만들기, 모델, 스트리밍, 보조 모션).

- [ ] **Step 1:** 작성. **Step 2:** `cd engine && cargo test`, 파이썬 시험, `parity.mjs` 통과 확인. **Step 3: 커밋** —
  `Engine: how a performance is played, how the rules reach the apps, and the numbers measured`
