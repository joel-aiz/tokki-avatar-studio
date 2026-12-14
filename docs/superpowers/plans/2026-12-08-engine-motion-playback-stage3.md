# 엔진 모션 재생 3단계: 헤어 휨 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 엔진이 정해진 모션과 연기에서 헤어 끝을 스튜디오(파이썬 `hair_motion.py`)와 같은 계산으로 휘게 한다. 연기에서는 바람을 끈다.

**Architecture:** 파이썬이 휘는 헤어마다 가중치가 든 레이어와 뼈 두 개(`hair/<아이템>.json`), 헤어 설정·상수(manifest), 모션 클립의 고개 체인 값(`headChain`)을 내보낸다. 엔진은 새 모듈 `hair.rs`에서 같은 스프링을 돌려 `<레이어>_mid`·`<레이어>_tip` 뼈 값을 `Controls`에 넣고, 그리기는 이미 있는 스킨 경로(`draw.rs`)를 쓴다. 기존 연기·모션 시험은 헤어 파일을 뺀 묶음으로 그대로 돌고, 헤어는 새 기준 파일로 따로 비교한다.

**Tech Stack:** Python 3(numpy), Rust(`engine/core`), Node(`render_reference.js` + `catalog/rig_engine.js`).

**Spec:** `docs/superpowers/specs/2026-12-08-engine-motion-playback-design.md` (3절 헤어 휨, 1절 묶음의 `hair/`·`headChain`, 6절 확인, 단계 3)

## Global Constraints

- 워크트리 `/Users/joel/Worksapce/avatar-studio/.claude/worktrees/studio-collab-menu`, 브랜치 `feature/engine-motion-playback`. 파이썬 도구에는 `AVATAR_CATALOG_DIR=tests/fixtures/catalog`를 준다.
- 묶음의 기존 파일(`shared.json`, `items/`, `catalog.json`)은 헤어를 넣기 전과 바이트까지 같아야 한다. 새 데이터는 `hair/`와 manifest의 새 칸, `motions/<이름>.json`의 새 칸에만 넣는다. 형식은 4 그대로다(칸을 더하기만 한다).
- 헤어 휨 말고 연기 결과가 바뀌면 안 된다. 헤어 파일을 뺀 묶음으로 돌린 기존 시험은 기준 파일을 다시 만들지 않고 통과해야 한다.
- 허용 오차를 넓히거나 경우를 빼서 시험을 통과시키지 않는다. 그림 허용치는 `MAX_OFF` 0.003 그대로다.
- `hair_motion.VERSION`은 올리지 않는다(정해진 모션의 계산은 바뀌지 않는다).
- 연기(엔진의 계획, 스튜디오의 액팅·채팅 탭, 연기 점검)에서는 바람이 없다. 정해진 모션에서는 설정대로 분다.
- `with_hair`는 리그·모션의 사본에만 더하고 `item_rig`에 넣지 않는다(CLAUDE.md).
- `docs/engine-app-guide.md`는 고치지 않는다. 2단계 결정대로 7단계(FFI)에서 고친다.
- 대표 먼저(CLAUDE.md): 작업 1~7은 대표 헤어 2개(basic의 `hair001`, coat의 `hair028`) × `smile`·`cry`·`angry`와 연기 샘플로 한다. 작업 7이 끝나면 **멈추고 사용자에게 보인다**. 사용자가 괜찮다고 하면 작업 8~9로 넓힌다.

## Review Focus

1. 연기 도중 `play_blended`로 갈아탈 때(채팅 중단): 헤어가 한 프레임에 튀지 않고, 새 계획 끝에서 쉬는 모양이 된다. → 작업 6 `a_swap_does_not_jump_the_hair`, `the_hair_rests_at_the_end_of_a_plan_taken_up`
2. 모션 → 연기, 연기 → 모션으로 섞어 갈아탈 때: 1과 같다. 바람이 불던 모션에서 넘어가도 튀지 않는다. → 작업 6 `a_swap_between_a_motion_and_a_plan_does_not_jump_the_hair`
3. 갈아탄 계획을 갈아탄 순간보다 앞으로 `seek`할 때: 패닉 없이 계산해 둔 값의 첫 프레임에 머문다. → 작업 6 `seeking_before_a_swap_holds_the_first_hair_frame`
4. manifest에 헤어가 있는데 `hair/` 파일이 없을 때(앱이 나눠 받는 경우), 형식 3 묶음일 때: 오류 없이 헤어가 휘지 않는다. → 작업 4 `a_hair_without_its_file_stands_as_drawn`, `a_bundle_without_hair_bends_no_hair`
5. 헤어를 입었지만 쉬는 자세일 때: 가중치가 든 레이어도 원래 그림과 같다. → 작업 7 `the_hair_layers_draw_as_drawn_at_rest`

---

### Task 1: 파이썬 — 연기에서 바람 끄기

**Files:**
- Modify: `pipeline/hair_motion.py` (`with_hair`, 모듈 docstring의 "the engine does not bend hair yet")
- Modify: `pipeline/catalog_rig.py` (`live_compose`)
- Modify: `pipeline/checks.py` (`_live`, `check_acting`)
- Modify: `tools/studio_server.py` (액팅 대본 1300행 근처, 채팅 준비 3782행 근처, 채팅 3928행 근처의 `live_compose` 호출)
- Test: `tests/test_hair_motion.py`, `tests/test_checks.py`

**Interfaces:**
- Produces: `hair_motion.with_hair(rig, owned, motion, settings, wind=True)`. `wind=False`면 모든 부분의 `wind`를 `None`으로 보고 계산한다. 휘는 레이어를 고르는 것은 설정 그대로다(바람만 켠 부분은 `wind=False`면 움직이지 않으므로 고르지 않는다).
- Produces: `catalog_rig.live_compose(..., acting=False)`. `acting=True`면 `with_hair(..., wind=False)`.
- Produces: `hair_motion.chains_of(rig, owned, settings, wind=True) -> list[(part, which, span)]`. 지금 `with_hair` 안의 레이어 고르기 반복문을 꺼낸 것이다. 작업 2가 쓴다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_acting_has_no_wind(item_rigs):
    # 바람을 켠 설정도 wind=False면 바람 없는 설정과 같은 트랙
    windy = {"front": {"follow": "normal", "wind": "strong"}, "back": {"follow": "normal", "wind": "strong"}}
    still = {"front": {"follow": "normal", "wind": None}, "back": {"follow": "normal", "wind": None}}
    # item_rigs의 hair001 리그와 smile로 with_hair(..., windy, wind=False)와 with_hair(..., still)의
    # 모든 _mid/_tip 이동 트랙의 키가 같다

def test_wind_alone_does_not_bend_while_acting(item_rigs):
    # follow off + wind normal 설정: wind=False면 (rig, motion) 그대로 돌려준다 (is 비교)

def test_live_compose_acting_turns_the_wind_off(monkeypatch):
    # hair_motion.with_hair를 감싸 wind 인자를 모은다: live_compose(..., acting=True) → [False], 기본 → [True]
```

`tests/test_checks.py`: `check_acting`이 `live_compose`를 `acting=True`로 부르는지 monkeypatch로 본다(`test_the_acting_check_composes_without_wind`).

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_hair_motion.py tests/test_checks.py -k "wind or acting" -v`
Expected: FAIL (`with_hair() got an unexpected keyword argument 'wind'` 등)

- [ ] **Step 3: 구현한다**

`chains_of`를 꺼내고 `with_hair`가 그것을 쓴다. `wind=False`면 `settings`의 각 부분 `wind`를 `None`으로 바꾼 사본으로 계산한다. `live_compose`의 `acting` 인자를 `with_hair`까지 넘긴다. 연기 호출 네 곳(액팅 대본, 채팅 준비, 채팅, `checks.check_acting`)만 `acting=True`다. 리깅 탭 포즈(`rig_pose_play`), 모션 만들기 미리보기, `arm_issues`는 그대로 둔다(설계가 꼽은 곳은 액팅·채팅 탭과 연기 점검뿐이다). docstring의 "the engine does not bend hair yet"을 "the engine bends it from hair/<item>.json (engine_bundle.hair_pack)"로 고친다.

- [ ] **Step 4: 통과와 기존 시험을 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_hair_motion.py tests/test_hair_motion_server.py tests/test_checks.py -q`
Expected: 모두 통과

- [ ] **Step 5: 커밋**

```bash
git add pipeline/hair_motion.py pipeline/catalog_rig.py pipeline/checks.py tools/studio_server.py tests/test_hair_motion.py tests/test_checks.py
git commit -m "Hair: no wind while acting, in the acting and chat tabs and the acting check"
```

---

### Task 2: 파이썬 — 묶음에 헤어 넣기 (`hair/`, manifest, `headChain`)

**Files:**
- Modify: `pipeline/engine_bundle.py` (`write_bundle`, `_motion_clip`/`motion_clips`, 새 `hair_pack`, `hair_rules`, `HAIR_CHAIN`)
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Consumes: `hair_motion.chains_of` (작업 1)
- Produces:
  - `HAIR_CHAIN = ("root", "head", "back_hair")`: 헤어 레이어가 붙는 뼈의 체인을 모두 합친 것.
  - `hair_rules() -> dict`: `REACH, LIFT, SWING, TIP_SLOWER, DAMPING, SETTLE, STEP, PROBE, WIND_SPAN, WIND_MOST, FLUTTER, WIND_LIFT, WIND_LAG, FOLLOW_TIMES, WIND_TIMES`를 같은 이름으로 담는다(튜플은 리스트로).
  - `hair_pack(catalog, item, head_box) -> dict | None`: `{"item", "layers": [...], "bones": {"<레이어>_mid": {"pivot", "parent"}, "<레이어>_tip": {...}}, "chains": [{"layer", "part": "front"|"back", "base", "span": {"root","bottom","x","hang"}}]}`. `layers`는 `with_hair`를 1프레임 쉬는 모션(`Motion("rest", 30, 1)`)으로 거친 리그에서 `rig_package._live_layers`로 뽑고, 휘는 레이어(`chains`의 레이어)만 남긴 것이다. 휘는 레이어가 없으면(설정으로 꺼짐, 너무 짧음) `None`.
  - `write_bundle(..., hair=True)`: 헤어 슬롯 아이템마다 `hair_pack`이 있으면 `hair/<아이템>.json`을 쓰고 manifest에 `"hair": {아이템: {"file", "sha256"}}`, `"hairSettings": {아이템: hair_motion.settings_for(아이템)}`, `"hairRules": hair_rules()`를 넣는다. `hair=False`면 셋 다 넣지 않는다. 별칭으로 묶인 헤어는 원본 키로 한 번만 쓴다. `failed`가 주어졌을 때 `hair_pack`의 실패는 그 헤어만 빼고 `failed`에 더한다(아이템 팩과 같다).
  - 모션 클립의 각 클립에 `"headChain": {뼈: [[tx, ty, rotate, sx, sy], ...]}`. `HAIR_CHAIN` 중 그 변형에 트랙이 있는 뼈만, `hair_motion._grid(frames)`의 시각마다 `hair_motion._sample`로 읽은 값(`_bone_value`와 같은 단위·`_r5`). 길이는 `4 × frames + 3`.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_the_hair_rules_carry_every_constant_the_spring_reads():
    # hair_rules()의 키 = 위 15개 이름, 값 = hair_motion의 값(튜플은 list로)

def test_every_moving_hair_hangs_on_the_hair_chain(catalog):
    # moving_hairs의 모든 헤어: item_rig의 휘는 레이어 뼈의 rig.chain ⊆ HAIR_CHAIN

def test_a_hair_pack_has_its_bending_layers_skinned(catalog, head_box):
    # hair_pack(catalog, "hair001", hb): layers 이름 = {front_hair, core_hair, back_hair}, 모두 skinned,
    # skinBones ⊇ {<레이어>_mid, <레이어>_tip}; bones의 tip parent = mid; chains의 span = hair_motion.span 값
    # hair_pack(catalog, "hair032", hb) is None (시험 설정에서 꺼짐)

def test_the_bundle_files_are_the_same_with_hair_or_without(catalog, tmp_path):
    # write_bundle(keys=basic 조합 + hair001, hair=True)와 hair=False: shared.json, catalog.json, items/** 바이트가 같다.
    # hair=True만 hair/hair001.json과 manifest의 hair·hairSettings·hairRules를 가진다

def test_the_motion_clips_carry_the_head_chain_on_the_spring_grid():
    # motion_clips(code_motion("smile")): 클립마다 headChain의 뼈 ⊆ HAIR_CHAIN, 길이 4*frames+3,
    # "head" 값의 [k]가 hair_motion._sample(head.rotate, _grid(...), 0)[k]와 _r5까지 같다
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -k "hair or head_chain" -v`
Expected: FAIL (`hair_rules` 없음 등)

- [ ] **Step 3: 구현한다**

`write_fixtures`는 `hair=True`로 부른다(기본값). `export`(`--all`)도 그대로 헤어를 넣는다.

- [ ] **Step 4: 통과와 묶음 시험 전체를 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py tests/test_engine_package.py -q`
Expected: 모두 통과

- [ ] **Step 5: 커밋**

```bash
git add pipeline/engine_bundle.py tests/test_engine_bundle.py
git commit -m "Engine bundle: the bending hairs, their settings and the spring's constants, and the head chain of every motion"
```

---

### Task 3: 파이썬 — 헤어 기준 파일과 기준 그림 (대표 2개)

**Files:**
- Modify: `pipeline/engine_bundle.py` (새 `hair_fixtures`, `hair_picks`, `assemble(..., hair=False)`, `write_fixtures`)
- Modify: `engine/fixtures/render_reference.js`
- Test: `tests/test_engine_bundle.py`

**Interfaces:**
- Consumes: `hair_pack`, `HAIR_CHAIN` (작업 2), `with_hair(..., wind=)` (작업 1)
- Produces:
  - `HAIR_COMBOS = ("basic", "coat")`, `HAIR_MOTIONS = ("smile", "cry", "angry")` (작업 8에서 넓힌다).
  - `assemble(catalog, manifest, shared, packs, selection, hair=None)`: `hair`가 `{아이템: hair pack}`이면 그 헤어의 같은 이름 레이어를 hair pack 레이어로 바꾸고 `items[i]["bones"]`에 mid·tip 뼈를 더한다. 엔진의 조립(작업 4)이 이것과 비교된다.
  - `combos/<id>.json`에 `"hairPackage"`(헤어가 휘는 조합만).
  - `hair_values(rig, owned, motion, settings, wind) -> {"frames": N, "layers": {레이어: {"mid": [[x, y]...], "tip": [[x, y]...]}}}`: `with_hair`가 더한 트랙 값(tip은 트랙 그대로, 즉 mid에서 본 값). 소수 6자리.
  - `out/hair/motion__<모션>__<조합>.json`: 조합의 모션 타입 변형(`motion_types.variant`)으로, 바람은 설정대로.
  - `out/hair/acting__<샘플>__<who>.json`: `PICK_COMBOS[who]` 조합, `acting._motion(perf, "reference", 30, "human")`, `wind=False`. 모든 `SAMPLES`.
  - `out/hair/picks.json`: `[{"kind": "motion"|"acting", "motion"|"sample", "who"?, "combo", "frame"}]`. 모션: `HAIR_COMBOS` × `HAIR_MOTIONS`의 `{0, 얼굴 구간 가운데, tip 이동 크기가 가장 큰 프레임, 마지막}`. 연기: `acting/picks.json`의 프레임 그대로.
  - `render_reference.js`가 `hair/picks.json`을 `hairPackage`와 (프레임 값 + 그 프레임의 헤어 뼈 `[x, y, 0, 1, 1]`)로 그려 `refs/hair__<kind>__<이름>__<조합>__<프레임>.png`를 쓴다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```python
def test_the_hair_values_are_the_with_hair_tracks(catalog, head_box):
    # hair_values(hair001 리그, smile): layers의 mid[f] = with_hair 결과 motion.bones["front_hair_mid"].translate.value(f)
    # (소수 6자리), [0]과 [-1]은 [0, 0]

def test_the_acting_hair_values_have_no_wind(catalog, head_box):
    # 바람을 켠 설정(overridden)으로도 acting 헤어 값 = 바람 없는 설정의 값

def test_the_hair_package_swaps_the_bending_layers(catalog, tmp_path):
    # assemble(..., hair={hair001: pack})의 front_hair/back_hair 레이어가 skinned이고 순서(order 이름 목록)는 hair=None과 같다

def test_the_hair_picks_include_the_frame_the_hair_bends_most():
    # hair_picks 결과: 모션마다 tip 크기 최대 프레임이 있고, 모든 프레임이 0..last 안
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -k hair -v`
Expected: FAIL

- [ ] **Step 3: 구현한다**

`write_fixtures`가 헤어 기준과 picks를 쓰고, `hairPackage`를 `combos/<id>.json`에 넣는다. `render_reference.js`는 기존 그림은 그대로 두고 헤어 그림만 더 그린다.

- [ ] **Step 4: 기준 파일을 만든다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -q && engine/scripts/fixtures.sh`
Expected: 시험 통과, `fixtures: N pictures`(N은 2단계의 246 + 헤어 그림 수), `engine/fixtures/out/hair/`와 `bundle/hair/hair001.json`·`hair028.json`이 있다.

- [ ] **Step 5: 커밋**

```bash
git add pipeline/engine_bundle.py engine/fixtures/render_reference.js tests/test_engine_bundle.py
git commit -m "Engine references: the hair's bend of the motions and of the acting, and its pictures"
```

---

### Task 4: Rust — 묶음 읽기와 조립

**Files:**
- Modify: `engine/core/src/bundle.rs` (`Manifest.hair`, `hair_settings`, `hair_rules`; `HairPack`; `MotionClip.head_chain`; `Bundle.hairs`)
- Modify: `engine/core/src/assemble.rs`
- Modify: `engine/core/tests/common/mod.rs`
- Test: `engine/core/tests/bundle.rs`, `engine/core/tests/assemble.rs`

**Interfaces:**
- Produces:
  - `HairRules` (serde, 이름은 파이썬 그대로 `#[serde(rename = "REACH")]` 등), `PartSettings { follow: String, wind: Option<String> }`, `HairSettings { front, back }`.
  - `HairPack { item, layers: Vec<LayerSpec>, bones: HashMap<String, Bone>, chains: Vec<HairChain> }`, `HairChain { layer, part, base, span: Span }`, `Span { root, bottom, x, hang }`.
  - `MotionClip.head_chain: BTreeMap<String, Vec<[f64; 5]>>` (`#[serde(rename = "headChain", default)]`).
  - `Bundle.hairs: HashMap<String, Arc<HairPack>>`: manifest의 `hair` 중 파일이 있는 것. 파일이 없으면 건너뛴다(아이템처럼 오류가 아니다). sha256이 다르면 아이템과 같은 오류.
  - `Scene.hair: Vec<SceneHair>`: 조립한 장면에서 휘는 헤어마다 `{ item_index, chains, settings }`. 그 아이템의 같은 이름 레이어를 `HairPack` 레이어로 바꾸고 mid·tip 뼈를 `SceneItem.bones`·`order`에 더한다.
  - `common::bundle_files()`는 이제 `hair/`를 뺀 파일을 준다(기존 시험이 헤어 없는 묶음으로 돈다). `common::bundle_files_with_hair()`가 전부를 준다.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```rust
#[test] fn the_bundle_reads_the_bending_hairs()            // with_hair 묶음: hairs에 hair001·hair028, hair_rules.STEP == 0.25
#[test] fn a_hair_without_its_file_stands_as_drawn()       // bundle_files(): hairs 비었음, 조립한 basic의 front_hair가 skinned 아님
#[test] fn a_bundle_without_hair_bends_no_hair()           // manifest에서 hair·hairSettings·hairRules를 지운 묶음: 읽힘, Scene.hair 비었음
#[test] fn every_motion_clip_has_its_head_chain()          // 모든 모션의 클립: head_chain 값 길이 == 4*(frames-1)+3
#[test] fn the_assembly_with_hair_is_the_pipelines()       // assemble.rs: hair 묶음으로 조립한 basic·coat의 레이어 순서·skin_bones·뼈 = combos/<id>.json의 hairPackage
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `cd engine && cargo test -p avatar-engine --test bundle --test assemble 2>&1 | tail -20`
Expected: 컴파일 실패(`bundle_files_with_hair`, `hairs` 없음)

- [ ] **Step 3: 구현한다**

- [ ] **Step 4: 통과와 전체를 본다**

Run: `cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | sort | uniq -c`
Expected: 모든 `test result: ok`. 기존 시험은 `bundle_files()`(헤어 없음)로 돌아 기준 파일을 고치지 않고 통과한다.

- [ ] **Step 5: 커밋**

```bash
git add engine/core/src/bundle.rs engine/core/src/assemble.rs engine/core/tests/common/mod.rs engine/core/tests/bundle.rs engine/core/tests/assemble.rs
git commit -m "Engine: reads the bending hairs and assembles their skinned layers"
```

---

### Task 5: Rust — 스프링(`hair.rs`)과 정해진 모션의 헤어

**Files:**
- Create: `engine/core/src/hair.rs`
- Modify: `engine/core/src/lib.rs`, `engine/core/src/engine.rs`
- Create: `engine/core/tests/hair.rs`

**Interfaces:**
- Consumes: `Scene.hair`, `HairRules`, `MotionClip.head_chain` (작업 4)
- Produces:
  - `hair::lag(worlds: &[[[f64; 3]; 3]], frames: usize, span: &Span, part: &str, at: f64, settings: &PartSettings, rules: &HairRules, wind: bool, start: Option<Spring>) -> (Vec<[f64; 2]>, Vec<Spring>)`: 파이썬 `_lag`. `worlds`는 `_grid(frames)` 시각의 베이스 뼈 월드 행렬. 돌려주는 두 번째 값은 프레임마다(0..frames)의 날 스프링 값(`_soft`·끝 쉬기 전). `start`가 `Some`이면 그 값에서 시작하고 `out[0] = 0`을 적용하지 않는다.
  - `Spring { lag: [f64; 2], vel: [f64; 2] }`.
  - `hair::world_of(item: &SceneItem, base: &str, values: &dyn Fn(&str) -> [f64; 5]) -> [[f64; 3]; 3]`: 파이썬 `_world` 한 시각.
  - 엔진: `Playing`이 `hair: Option<HairPlay>`를 가진다. `HairPlay`는 계획(또는 모션) 전체의 mid·tip 값을 필요한 프레임까지 앞에서부터 계산해 쌓는다(스프링은 앞 값만 쓰므로 나눠 계산해도 결과가 같다). `play_motion`·`play`·`play_blended`·`seek`(모두 `&mut self`)이 보이는 프레임 + 1까지 계산한다. `controls_at`의 `own`에 `<레이어>_mid = [mid.x, mid.y, 0, 1, 1]`, `<레이어>_tip = [tip.x - mid.x, tip.y - mid.y, 0, 1, 1]`을 프레임 사이 선형 보간으로 넣는다(`Swap`의 `mix`로 섞이게 `own`에 넣는다).
  - 모션의 고개 움직임: 앞 재생 없이 시작한 모션은 클립의 `head_chain` 값(격자 시각 그대로). 바람은 `hairSettings`대로.

- [ ] **Step 1: 실패하는 시험을 쓴다**

```rust
const HAIR_TOL: f64 = 1e-4; // px

#[test] fn the_spring_is_the_pipelines()
// out/hair/motion__<m>__<c>.json 마다(HAIR_COMBOS × HAIR_MOTIONS): head_chain과 조합의 뼈로 worlds를 만들어 hair::lag한 값 = 파이썬 값.
// 비교한 값 수와 최악 차이를 출력, 최악 < HAIR_TOL

#[test] fn a_played_motion_bends_the_hair_as_the_pipeline()
// with_hair 묶음, 각 조합으로 play_motion(m, 0, 0) 후 frame/30마다 seek: controls().bones의 _mid/_tip = 파이썬 값 (< HAIR_TOL)

#[test] fn the_spring_worked_out_in_pieces_is_the_same()
// 같은 모션을 frame 1씩 seek한 값 = 마지막 프레임으로 한 번에 seek한 뒤 되돌아 읽은 값 (정확히 같음)

#[test] fn no_hair_bones_without_a_bending_hair()
// bundle_files()(헤어 없음)로 play_motion: controls에 "_mid"/"_tip"으로 끝나는 뼈가 없다
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `cd engine && cargo test -p avatar-engine --test hair 2>&1 | tail -20`
Expected: 컴파일 실패(`hair` 모듈 없음)

- [ ] **Step 3: 구현한다**

파이썬 `_follow`의 순서를 그대로 옮긴다: 가속도는 `(target[n+2h] - 2·target[n+h] + target[n]) / PROBE²`, 머리 좌표계로 `solve`, 반복은 `vel += (...) * STEP; lag += vel * STEP`, 프레임마다 기록은 갱신 전 값. `_soft`, `_smooth`, `_wind`도 같은 식이다. `at > 0.75`이면 끝 점(`TIP_SLOWER`, `WIND_LAG`).

- [ ] **Step 4: 통과와 전체를 본다**

Run: `cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | sort | uniq -c`
Expected: 모두 ok

- [ ] **Step 5: 커밋**

```bash
git add engine/core/src/hair.rs engine/core/src/lib.rs engine/core/src/engine.rs engine/core/tests/hair.rs
git commit -m "Engine: the hair's ends follow the head in a fixed motion, as the studio bends them"
```

---

### Task 6: Rust — 연기의 헤어와 갈아탈 때 규칙

**Files:**
- Modify: `engine/core/src/engine.rs`, `engine/core/src/hair.rs`
- Test: `engine/core/tests/hair.rs`

**Interfaces:**
- Consumes: `hair::lag`, `HairPlay` (작업 5)
- Produces (설계 3절 규칙 그대로):
  - 계획의 고개 움직임: 계획의 정수 프레임마다 `controls_at`(숨쉬기·시선, 다이얼 `added` 제외)의 체인 뼈 값, 격자 시각은 앞뒤 프레임의 선형 보간. 바람 없음. 프레임 수는 파이썬 `acting._motion`과 같게(시험이 비교한다).
  - 갈아탈 때(`play_blended`, 섞기가 있는 `play_motion`): 새 재생의 스프링은 갈아타는 순간 앞 재생의 날 스프링 값(레이어·점마다)에서 시작하고 `out[0] = 0`을 적용하지 않는다. 그 순간보다 앞 프레임은 첫 계산 프레임 값에 머문다. 고개 움직임은 섞기가 들어간 값(앞 재생의 체인 값과 새 재생의 체인 값을 `mix`와 같은 k로 섞음; 모션 쪽 값은 `head_chain`). 마지막 프레임 0과 끝 쉬기는 그대로다. 바람은 이어받지 않는다.
  - 섞기 없는 `play`·`play_motion`은 처음부터 시작한다(파이썬과 같다).

- [ ] **Step 1: 실패하는 시험을 쓴다**

```rust
#[test] fn an_acted_plan_bends_the_hair_as_the_pipeline()
// out/hair/acting__<sample>__<who>.json 마다: with_hair 묶음, PICK 조합으로 play(performances/<s>__<w>.json), frame마다 seek:
// _mid/_tip = 파이썬 값 (< HAIR_TOL). 비교한 값 수와 최악 출력

#[test] fn a_swap_does_not_jump_the_hair()
// greeting/me를 1.0 s까지 재생, celebrate/me로 play_blended(…, 0.3): 1/30 s 간격의 tip 변화 중 갈아탄 순간을 지나는 것이
// 두 계획을 따로 재생했을 때의 최대 프레임 간 변화 이하(×1.01 + 1e-6)

#[test] fn a_swap_between_a_motion_and_a_plan_does_not_jump_the_hair()
// 위와 같은 기준으로 smile(바람 켠 설정이면 바람 포함) → greeting/me, greeting/me → smile

#[test] fn the_hair_rests_at_the_end_of_a_plan_taken_up()
// 갈아탄 계획(및 모션)의 마지막 프레임에서 _mid/_tip 모두 |v| < 1e-9

#[test] fn seeking_before_a_swap_holds_the_first_hair_frame()
// 갈아탄 뒤 갈아탄 순간보다 0.5 s 앞으로 seek: 패닉 없음, 헤어 값 = 갈아탄 순간에 계산한 첫 프레임 값
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `cd engine && cargo test -p avatar-engine --test hair 2>&1 | tail -20`
Expected: 새 시험 FAIL(연기에 헤어 뼈 없음)

- [ ] **Step 3: 구현한다**

- [ ] **Step 4: 통과와 전체를 본다**

Run: `cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | sort | uniq -c`
Expected: 모두 ok

- [ ] **Step 5: 커밋**

```bash
git add engine/core/src/engine.rs engine/core/src/hair.rs engine/core/tests/hair.rs
git commit -m "Engine: the hair follows the head in acting, without wind, and goes on from where it is when a plan is taken over"
```

---

### Task 7: Rust — 헤어 그림 비교와 사용자 확인용 비교 페이지

**Files:**
- Create: `engine/core/tests/hair_render.rs`
- Modify: `engine/core/tests/gpu_render.rs`
- Modify: `engine/fixtures/render_reference.js` (비교 페이지)

**Interfaces:**
- Consumes: `refs/hair__*.png`, `hair/picks.json` (작업 3), 엔진 헤어(작업 5·6)
- Produces: `engine/fixtures/out/native/hair__*.png`(엔진 그림), `engine/fixtures/out/hair_sheet.html`(기준과 엔진 그림을 나란히, 같은 장면은 프레임 순서로).

- [ ] **Step 1: 실패하는 시험을 쓴다**

```rust
#[test] fn every_hair_pick_draws_the_reference()
// hair/picks.json 마다 with_hair 묶음의 엔진(모션: play_motion, 연기: play)으로 그려 refs/hair__*.png와 off() < MAX_OFF.
// 그림 수 == picks 수, 최악·평균 출력, 엔진 그림을 out/native/hair__*.png로 쓴다

#[test] fn the_hair_layers_draw_as_drawn_at_rest()
// 각 조합: with_hair 묶음과 bundle_files() 묶음의 쉬는 자세 그림 off() < MAX_OFF

// gpu_render.rs (--features gpu):
#[test] fn every_hair_pick_draws_the_reference_on_the_gpu()  // 같은 picks, GPU 그림 vs 기준·CPU 각각 < MAX_OFF
```

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `cd engine && cargo test -p avatar-engine --test hair_render 2>&1 | tail -20`
Expected: 그림이 다르면 FAIL. 이미 통과하면 `draw.rs`의 스킨 줄을 잠깐 막아 실패하는 것을 보고 되돌린다(2단계 흐림 시험과 같은 확인).

- [ ] **Step 3: 어긋나면 고친다**

허용치를 넓히지 않는다. 쉬는 자세가 다르면 나누는 방식(파이썬 `_live_layers`)을 고친다(설계 3절 「그리기」).

- [ ] **Step 4: 전체 확인**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py tests/test_engine_package.py tests/test_viewer.py tests/test_hair_motion.py -q && engine/scripts/fixtures.sh && (cd engine && cargo test 2>&1 | grep -E "^test result|FAILED|panicked" | sort | uniq -c) && (cd engine && cargo test --features gpu --test gpu_render 2>&1 | tail -5)`
Expected: 모두 통과. `hair_sheet.html`이 만들어진다.

- [ ] **Step 5: 커밋**

```bash
git add engine/core/tests/hair_render.rs engine/core/tests/gpu_render.rs engine/fixtures/render_reference.js
git commit -m "Engine tests: the bent hair is drawn as the pipeline draws it, on the CPU and the GPU"
```

- [ ] **Step 6: 멈추고 사용자에게 보인다**

보고: 숫자 비교(값 수·최악), 그림 비교(수·최악), `hair_sheet.html`의 절대 경로, 바람 끈 연기 결과. 사용자가 괜찮다고 하기 전에는 작업 8로 가지 않는다.

---

### Task 8: 넓히기 — 모든 코드 모션 × 모든 시험 조합, 앞머리만 휘는 헤어, 바람 헤어

**Files:**
- Modify: `pipeline/engine_bundle.py` (`HAIR_COMBOS`, `HAIR_MOTIONS`, `fixture_combos`)
- Modify: `catalog/hair_motion.json` (시험 설정에 `hair004`의 바람)
- Test: `tests/test_engine_bundle.py`, `engine/core/tests/hair.rs`, `engine/core/tests/hair_render.rs`

**Interfaces:**
- Produces:
  - `fixture_combos`에 `"front": {**basic, "hair": "hair002"}`(앞머리만 휨), `"wind": {**basic, "hair": "hair004"}`.
  - `catalog/hair_motion.json`에 `"hair004": {"front": {"follow": "normal", "wind": "normal"}, "back": {"follow": "normal", "wind": "normal"}}`. 이 파일은 시험 설정이자 맥에서 처음 카탈로그를 불러올 때 복사되는 시작 설정이다. 스튜디오가 지금 쓰는 버전 폴더의 설정은 바뀌지 않는다.
  - 숫자 비교: `HAIR_MOTIONS = CODE_MOTIONS`, 헤어가 휘는 모든 시험 조합(basic·coat·gloves·sleeveless·coloring·mask·front·wind).
  - 그림 비교: 대표 picks는 그대로 두고 `front`·`wind` 조합 × `smile`·`cry`·`angry`를 더한다(크기 때문에 37개 모두 그리지 않는다; 2단계 흐림 그림과 같은 방식).

- [ ] **Step 1: 실패하는 시험을 쓴다**

`tests/test_engine_bundle.py`: 조합 집합 기대값에 `front`·`wind`를 더하고(의도한 변경), `test_the_hair_fixtures_cover_every_code_motion`(`out/hair/motion__*`가 CODE_MOTIONS × 헤어 조합 전부), `test_the_wind_hair_blows_in_a_motion`(wind 조합 smile의 tip 값이 바람 없는 설정과 다름). Rust `the_spring_is_the_pipelines`에 「비교한 파일 수 ≥ 37 × 8」 단언.

- [ ] **Step 2: 돌려서 실패를 본다**

Run: `AVATAR_CATALOG_DIR=tests/fixtures/catalog .venv/bin/python -m pytest tests/test_engine_bundle.py -k "hair or combo" -v`
Expected: FAIL

- [ ] **Step 3: 구현하고 기준 파일을 다시 만든다**

Run: `engine/scripts/fixtures.sh`

- [ ] **Step 4: 전체 확인**

Step 4 of Task 7과 같은 명령. Expected: 모두 통과. 묶음 크기(`bundle_size`)를 재서 `hair/` 몫을 보고에 적는다.

- [ ] **Step 5: 커밋**

```bash
git add pipeline/engine_bundle.py catalog/hair_motion.json tests/test_engine_bundle.py engine/core/tests/hair.rs engine/core/tests/hair_render.rs
git commit -m "Engine tests: the hair's bend of every code motion on every test combination, a front-only hair and a windy one"
```

---

### Task 9: 계산 시간과 문서

**Files:**
- Modify: `engine/core/tests/hair.rs` (`#[ignore]` 측정 시험)
- Modify: `engine/README.md`, `CLAUDE.md`, `docs/item-motion.md`

**Interfaces:**
- Produces: `measure_the_hair_of_a_long_plan` (`#[ignore]`): 엔진이 만든 300초 이상 계획(대기 계획, `idle.rs`)을 hair001 조합으로 재생해 끝까지 `seek`할 때 헤어 계산에 든 시간을 출력한다. `cargo test --release -- --ignored`로 돌린다. 기준(설계): 300초 계획에 5 ms 이하. 넘으면 결과를 보고에 적고 진행 기록에 Ruling을 남긴다(나눠 계산은 이미 작업 5에서 했다).

- [ ] **Step 1: 측정 시험을 쓰고 돌린다**

Run: `cd engine && cargo test --release -p avatar-engine --test hair measure_the_hair_of_a_long_plan -- --ignored --nocapture`
Expected: 걸린 시간 출력

- [ ] **Step 2: 문서를 고친다**

- `engine/README.md`: 「새로 된 것」(헤어 휨), 형식 4 절에 `hair/`·`hairSettings`·`hairRules`·`headChain`, 「규칙 표」와 「파이썬에 없는 것」에 갈아탈 때 규칙(작업 6), 「알려진 한계」에 시선 다이얼에 헤어가 반응하지 않음, 측정 결과.
- `CLAUDE.md` 실시간 엔진 절: `fixtures.sh` → `cargo test` 대상에 `hair_motion.py`와 git의 `catalog/hair_motion.json`을 더한다. 헤어 문단의 「`item_rig`에 넣지 않는다(엔진 묶음이 바뀌지 않게)」 옆에 엔진은 `hair/<아이템>.json`(`engine_bundle.hair_pack`)으로 휜다는 것.
- `docs/item-motion.md` 헤어 절: 엔진도 같은 계산을 한다, 연기(액팅·채팅 탭, 연기 점검, 엔진의 계획)에서는 바람이 없다.

- [ ] **Step 3: 전체 확인**

Step 4 of Task 7과 같은 명령. Expected: 모두 통과.

- [ ] **Step 4: 커밋**

```bash
git add engine/core/tests/hair.rs engine/README.md CLAUDE.md docs/item-motion.md
git commit -m "Engine docs: the hair bends in the engine, and what it does when a plan is taken over"
```
