# Lottie 다시 가져오기 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 스튜디오가 내보낸 모션 Lottie를 AE에서 고친 것을 다시 가져와, 고친 키프레임만 모션 데이터로 읽고 새 디자이너 모션으로 등록하거나 내 디자이너 모션을 대체한다.

**Architecture:** 내보낼 때 표식에 아바타 조합과 조각 도장(stamp)을 더한다. 가져올 때 서버가 같은 조합으로 저장된 조각을 다시 합쳐(`catalog_rig.compose`) 받은 Lottie와 레이어별로 비교하고, 다른 곳만 읽는다(새 모듈 `pipeline/lottie_reimport.py`). 조합·도장이 없거나 맞지 않으면 뼈만 표식의 원래 모션과 비교해 읽는다. 결과는 `user_motions.save`로 저장하고, 화면은 「작업 ▾」의 새 창이다.

**Tech Stack:** Python 3(numpy), 스튜디오 서버(`tools/studio_server.py`), 바닐라 JS(`catalog/studio/work.js`, `catalog/viewer.html`), pytest, node 화면 시험.

**Spec:** `docs/superpowers/specs/2026-12-10-lottie-reimport-design.md`

## Global Constraints

- AI를 쓰지 않는다. 키프레임을 그대로 읽는다.
- 고치지 않은 파일을 그대로 다시 가져오면 원래 모션과 같다(`motion_data.same_frames` 또는 데이터 비교로 같음). 이것이 모든 작업의 기본 시험이다.
- 읽지 못한 것은 말없이 버리지 않는다: 모두 `skipped`(반영 안 함, 이유)나 `fixes`(고친 곳)에 한 줄씩 남는다.
- 규칙 맞추기(관절 범위, 처음·끝 쉬는 얼굴)는 고친 트랙에만 적용한다.
- 오류·알림 문구에 파일의 글(표식 표시 이름 제외)을 넣지 않는다. 레이어 이름은 `bone:<PART_NAME>` 또는 `motion_data.PART_NAME`에 맞는 것만 보인다.
- 디자이너 모션은 `user_motions/`에만 저장한다. 시험은 `AVATAR_USER_MOTIONS_DIR`을 임시 폴더로.
- 코드 모션은 대체하지 않는다.
- `fr`이 원래 모션의 fps와 다르면 거절, `op`는 1..`IMPORT_FRAMES_MAX`(서버의 기존 상수, 만들기와 같은 120).
- 커밋 제목은 바뀐 움직임을 영어 문장으로, 끝 줄은 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` / `Claude-Session: https://claude.ai/code/session_01614HfSfxmY7adFWcqk5cb4`.
- 파이프라인(`pipeline/*.py`)을 고친 작업은 끝에 `engine/scripts/fixtures.sh` → `cd engine && cargo test --release --no-fail-fast`. (이 기능은 엔진 입력 파일을 바꾸지 않으므로 통과해야 한다.)

## Review Focus

1. AE가 다시 쓴 키 형식(차원별 이징 배열 `{"x":[a,a,a]}`, 스칼라 `{"x":a}`, 홀드 키 `"h":1`, 위치 키 `ti`/`to`, 소수 6자리 반올림)을 받아도 고치지 않은 트랙이 「고친 것」으로 잡히지 않아야 한다 → Task 2 시험.
2. 레이어 순서·`ind`가 바뀐 파일(AE가 다시 번호를 매김): 비교는 이름과 아이템별 순서로 하므로 같은 결과여야 한다 → Task 4 시험.
3. 아주 큰 파일·이상한 값(NaN 문자열, 음수 시각, 키 10만 개): 400으로 거절하고 서버가 멈추지 않는다 → Task 2·6 시험.
4. 같은 뼈의 사본이 하나만 있는 조합(아이템 하나), 사본 수가 원래와 다른 파일 → Task 3 시험.
5. 대체 대상이 그 사이 지워졌거나 코드 모션 이름인 경우: 저장하지 않고 고정 문구 → Task 6 시험.

---

## File Structure

- Create `pipeline/lottie_reimport.py`: 받은 Lottie를 읽어 모션을 만드는 순수 로직(키 읽기, 뼈 판정, 레이어 비교, 얼굴 모양·색 역산, 맞추기). 서버·파일을 모른다.
- Modify `pipeline/catalog_rig.py`: `compose_stamp` 추가.
- Modify `tools/studio_server.py`: 표식에 `avatar` 더하기, `read_marker_avatar`, 엔드포인트 2개.
- Modify `catalog/studio/jobs.js`: 내보내기 본문에 `selection`.
- Modify `catalog/studio/work.js`, `catalog/viewer.html`: 메뉴 항목과 결과 창.
- Create `tests/test_lottie_reimport.py`(순수 로직), `tests/test_lottie_reimport_server.py`(서버), `tests/viewer_reimport.js`(화면).
- Modify `docs/motion-creator.md`, `docs/studio-app.md`.

---

### Task 1: 표식에 아바타 조합과 조각 도장을 넣는다

**Files:**
- Modify: `pipeline/catalog_rig.py` (compose 옆)
- Modify: `tools/studio_server.py:580-650` (`studio_marker`, `export_marker`, `export_lottie`), `read_marker` 옆
- Modify: `catalog/studio/jobs.js:106-108`
- Test: `tests/test_lottie_reimport_server.py`

**Interfaces:**
- Produces: `catalog_rig.compose_stamp(catalog, selection, motion_name, manifest=None) -> str | None` — 그 조합·모션의 `compose`가 쓰는 것(모션 타입의 트랙 파일 `motionHash`, 아이템마다 `static` 도장과 `motions[name]`의 `at`·`motionHash`, 고른 아이템 키)을 정렬한 JSON의 sha1 앞 16자. 조각이 하나라도 current가 아니면(`is_current`) None.
- Produces: 표식 `marker["avatar"] = {"selection": {slot: id|null}, "stamp": str}` (모션 탭 내보내기만. 시안 내보내기·조합 없는 요청은 칸이 없음). `MARKER_FORMAT`은 1 그대로.
- Produces: `studio_server.read_marker_avatar(marker) -> dict | None` — `avatar`가 없거나 모양이 틀리면 None(거절하지 않음: 예전 파일처럼 다룬다). selection은 `clean_selection` 통과 + 슬롯·id가 `motion_data.PART_NAME`류의 짧은 글(64자)만.
- Produces: `POST /api/export/lottie` 본문의 선택 칸 `"selection"`.

- [ ] **Step 1: 실패하는 시험 작성** (`store` 픽스처는 `tests/test_equivalence.py`에서 가져온다, `test_lottie_release.py`처럼)

```python
def test_the_motion_tabs_export_carries_the_avatar_and_its_stamp(server, store, catalog):
    sel = SELECTIONS[0]
    lottie, _ = catalog_rig.compose(catalog, sel, "cry")
    got = server.post("/api/export/lottie", {"motion": "cry", "lottie": lottie, "selection": sel})
    marker = json.loads(Path(got["path"]).read_text())["meta"][studio_server.MARKER_KEY]
    assert marker["avatar"] == {"selection": sel, "stamp": catalog_rig.compose_stamp(catalog, sel, "cry")}
    assert marker["format"] == 1

def test_an_export_without_a_selection_has_no_avatar(server, store, catalog): ...   # "avatar" not in marker
def test_a_bad_selection_is_refused_and_nothing_written(server, store, catalog): ... # {"selection": [1]} -> 400
def test_the_stamp_changes_when_a_piece_is_made_again(store, catalog, monkeypatch): ... # manifest의 at 바꾸면 다른 값
def test_read_marker_avatar_is_none_for_a_marker_without_one_or_a_broken_one(): ...   # None, {"selection": 3}, stamp 숫자
```
(`got["path"]`는 지금 응답의 파일 경로 칸 이름에 맞춘다. 실제 이름을 `export_lottie` 반환에서 확인.)

- [ ] **Step 2: 실행해 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_lottie_reimport_server.py -q`
Expected: FAIL (`compose_stamp` 없음, `avatar` 없음)

- [ ] **Step 3: 구현** — `compose_stamp`; `export_marker(body, file_name)`이 draft가 아니고 `body`에 `selection`이 있으면 `clean_selection` 후 `studio_marker(..., avatar=...)`; 도장이 None이면 `avatar`를 넣지 않는다. `jobs.js`의 내보내기 본문에 `selection: sel`.

- [ ] **Step 4: 통과 확인** — 같은 명령, PASS. `tests/test_motion_create_server.py -q -k "export or import or marker"`도 PASS(기존 표식 시험).

- [ ] **Step 5: 커밋** `Lottie export: the marker names the avatar it was composed for and a stamp of its pieces`

---

### Task 2: Lottie 속성을 트랙으로 읽는다

**Files:**
- Create: `pipeline/lottie_reimport.py`
- Test: `tests/test_lottie_reimport.py`

**Interfaces:**
- Produces: `class Unreadable(ValueError)` — 고정 한국어 문구만.
- Produces: `read_prop(prop, dims, notes) -> Track | list | float` — `{"a":0,"k":v}`는 값, `{"a":1,"k":[...]}`는 `Track`. 이징: `o`/`i`의 `x`·`y`가 스칼라 또는 배열(첫 값; 차원끼리 다르면 `notes`에 "차원별 이징을 하나로 맞춤" 한 번). 홀드 키(`h:1`)는 다음 키 시각 직전(`t1 - 1e-3`, 프레임 정수 유지가 필요하면 같은 시각 두 키 대신 `(t1-1)`에 같은 값 키)으로 계단을 만든다 — 구현자가 `Track.value`가 계단이 되는 쪽을 고르고 시험으로 고정. `ti`/`to`는 무시하고 `notes`에 "위치 곡선은 직선으로 읽음". 키 시각은 정렬·중복 없음·0 이상·유한, 값은 유한하고 `motion_data.VALUE_MAX` 이하, 키 수 ≤ 2000 아니면 `Unreadable`.
- Produces: `MAX_KEYS = 2000`.

- [ ] **Step 1: 실패하는 시험**

```python
def test_a_track_written_by_export_lottie_reads_back_as_the_same_track():
    t = Track([(0, 0.0), (6, 12.0), (20, 0.0)], [(0.3, 0, 0.7, 1), (0.42, 0, 0.58, 1)])
    prop = export_lottie.track_prop(t, 1, lambda v: [v], 0)
    got = lottie_reimport.read_prop(prop, 1, [])
    assert got.keys == t.keys and got.eases == t.eases

def test_scalar_and_per_dimension_eases_read_the_same(): ...      # {"x":0.3} == {"x":[0.3,0.3,0.3]}, notes 빈 목록
def test_unlike_per_dimension_eases_take_the_first_and_say_so(): ...  # notes == ["차원별 이징을 하나로 맞춤"]
def test_a_hold_key_holds_until_the_next(): ...                   # value(t0..t1-1) == v0, value(t1) == v1
def test_spatial_tangents_are_dropped_and_said(): ...
def test_rounded_numbers_read_as_the_same_track_within_1e_4(): ...
@pytest.mark.parametrize("bad", [{"a":1,"k":[{"t":5,"s":[1]},{"t":2,"s":[2]}]}, {"a":1,"k":[{"t":-1,"s":[1]}]},
                                 {"a":1,"k":[{"t":0,"s":["NaN"]}]}, {"a":1,"k":[{"t":i,"s":[0]} for i in range(2001)]}, "x"])
def test_a_property_that_is_not_one_is_unreadable(bad): ...       # raises Unreadable
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_lottie_reimport.py -q` — Expected: FAIL (모듈 없음)
- [ ] **Step 3:** 구현
- [ ] **Step 4:** 같은 명령 PASS
- [ ] **Step 5: 커밋** `Lottie reimport: a layer's keys, eases and holds read back as a track`

---

### Task 3: 뼈 사본을 읽고 판정한다

**Files:**
- Modify: `pipeline/lottie_reimport.py`
- Test: `tests/test_lottie_reimport.py`

**Interfaces:**
- Consumes: `read_prop` (Task 2)
- Produces: `bone_copies(lottie, notes) -> {bone: [BoneMotion]}` — `ty == 3`이고 `nm`이 `bone:<PART_NAME>`인 레이어마다 `translate = p - a`(a가 움직이면 `Unreadable` 아님, 그 사본만 `notes`에 "기준점이 움직이는 사본은 읽지 않음"), `rotate = r`, `scale = s[:2]`. 쉬는 값과 같은 정적 속성은 None.
- Produces: `NOT_MOTION_BONE = re.compile(r"acc_.*|.*_(mid|tip)|g_.*")` 와 `motion_bones(copies, original) -> set` — 모션 뼈: 이 패턴이 아니고 (원래 모션에 있거나 원래 Lottie에 같은 이름 뼈가 있는) 것.
- Produces: `decide_bones(copies, references, tol=1e-3) -> (bones: {bone: BoneMotion}, edited: set, skipped: [str], notes: [str])`
  - `references`: 고치지 않았다고 볼 값 목록 `{bone: [BoneMotion]}`(조합이 있으면 원래 Lottie에서 읽은 그 뼈의 값 하나, 예전 파일이면 표식 모션의 human 값 + `motion_types.variant`로 만든 각 타입 값).
  - 사본이 references 어느 것과도 다르면 고친 사본. 고친 사본이 없으면 원래 그대로(결과에 넣지 않음). 고친 사본들이 서로 같으면(같은 `tol` 비교: 같은 시각에서 값 비교, `Track.value`를 0..frames 정수 프레임에서) 그 값. 사본 n개 중 k개(k<n)면 notes `f"{bone}: 사본 {n}개 중 {k}개만 고쳐져 모든 아이템에 맞췄습니다"`. 서로 다르면 skipped `f"{bone}: 아이템마다 다르게 고쳐져 가져오지 않았습니다"`.
  - `NOT_MOTION_BONE`에 맞고 고쳐졌으면 skipped `f"{bone}: 보조 모션·헤어·그림의 뼈라 반영하지 않았습니다"`.
  - 모션 타입 변형이 바꾼 뼈(references 중 human과 다른 타입 값이 있는 뼈, 조합이 human이 아닐 때)가 고쳐졌으면 skipped `f"{bone}: 모션 타입 {type}으로 내보낸 파일이라 읽지 않았습니다"`.

- [ ] **Step 1: 실패하는 시험** — 원래 Lottie는 `catalog_rig.compose(catalog, SELECTIONS[0], "cry")`(store 픽스처). 도우미 `edit_bone(lottie, bone, which, fn)`(which: 몇 번째 사본, fn: 속성 바꿈).

```python
def test_an_untouched_lottie_edits_no_bone(store, catalog): ...          # edited == set(), skipped == []
def test_one_copy_edited_goes_to_every_item_and_is_said(store, catalog):
    # head 사본 하나의 r 키 값 바꿈
    assert "head" in edited and notes == [f"head: 사본 {n}개 중 1개만 고쳐져 모든 아이템에 맞췄습니다"]
def test_copies_edited_unlike_leave_the_bone_and_say_why(store, catalog): ...
def test_every_copy_edited_alike_is_taken_without_a_note(store, catalog): ...
def test_an_accessory_or_hair_bone_edited_is_not_taken(store, catalog): ...
def test_a_combination_with_one_copy_of_a_bone_reads_it(): ...           # 손으로 만든 작은 Lottie
def test_an_old_file_counts_a_variants_bone_as_untouched(): ...          # references에 variant 값
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_lottie_reimport.py -q` — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `Lottie reimport: a bone edited on one item's copy moves every item, and copies edited unlike are left`

---

### Task 4: 파트 레이어를 비교한다(불투명도·색·처음 보는 레이어·휜 경로)

**Files:**
- Modify: `pipeline/lottie_reimport.py`
- Test: `tests/test_lottie_reimport.py`

**Interfaces:**
- Produces: `part_layers(lottie) -> {(item_order, nm): layer}` — 뼈가 아닌 레이어를 `parent`가 가리키는 뼈 묶음(아이템)별 순서와 이름으로. `ind` 값 자체는 쓰지 않는다(Review Focus 2).
- Produces: `diff_parts(original, imported, motion, rigs, tol=1e-3) -> PartDiff` (dataclass: `opacity: {part: Track}`, `tints: {role: (hex, Track)}`, `morph_shapes: {part: [(t, shapes, ease)]}`, `skipped: [str]`, `notes: [str]`)
  - 원래에 없는 레이어: skipped `"새 그림 레이어는 다음 단계(그림 가져오기)에서 받습니다 (n개)"` 한 줄.
  - 원래에 있는데 빠진 레이어: 모션 변화 없음, notes `"빠진 레이어 n개는 원래대로 둡니다"`.
  - `ks.o` 차이: 원래 `ks.o`가 그 파트의 모션 opacity 트랙(없으면 정적 100)과 같았던 레이어만 읽어 `opacity[part]`. 아니면(흐림·boneOpacity) skipped `f"{part}: 흐림이 걸린 레이어의 불투명도라 반영하지 않았습니다"`.
  - 채움 `c` 차이: `rigs`의 `color_roles`로 역할을 찾고 `fit_tint` (Task 5). 못 찾으면 skipped.
  - 경로 차이: 파트가 `rig.morph_targets`에 있으면 `morph_shapes`로 넘김(Task 5가 근사). 따르는 파트(`rig.morph_follow`)나 휜(skinned) 파트면 skipped `f"{part}: 뼈에서 다시 계산되는 모양이라 반영하지 않았습니다"`.
  - `rigs`: `{(slot, item): Rig}` — 서버가 `catalog_rig.item_rig`로 만들어 준다.

- [ ] **Step 1: 실패하는 시험** (store 픽스처, `compose`로 원래 Lottie)

```python
def test_an_untouched_lottie_differs_in_no_part(store, catalog): ...       # 모든 칸 비어 있음
def test_layers_renumbered_and_reordered_within_their_band_are_the_same(store, catalog): ...
def test_a_new_layer_is_left_for_the_next_stage(store, catalog): ...
def test_a_parts_motion_opacity_edited_is_read(store, catalog): ...        # 손에 든 아이템이 있는 조합의 held 파트 등
def test_a_faded_face_items_opacity_edited_is_not_read(store, catalog): ... # 안경 coversEyes 조합
def test_a_skinned_sleeve_path_edited_is_not_read(store, catalog): ...
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_lottie_reimport.py -q` — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `Lottie reimport: a part's opacity edited is read, and a faded or bent layer edited is said and left`

---

### Task 5: 얼굴 모양과 색을 거꾸로 계산한다

**Files:**
- Modify: `pipeline/lottie_reimport.py`
- Test: `tests/test_lottie_reimport.py`

**Interfaces:**
- Produces: `fit_morph(rig, part, keys) -> ({target: Track}, worst: float)` — `keys = [(t, shapes, ease)]`, shapes는 `morph_groups`가 쓰는 꼴을 `svg_to_lottie`의 점 배열로 되돌린 것(`v`,`i`,`o` → (N,3,2)). 키마다 `rest + Σ w·(target − rest)`에 가장 가까운 w를 최소제곱(`numpy.linalg.lstsq`) 후 0..1로 자른다. 한 번도 0이 아닌 대상만 트랙으로. `worst` = 키 중 가장 큰 평균 점 거리(px). 점 개수가 rest와 다르면 `Unreadable`이 아니라 skipped(호출한 쪽이 `f"{part}: 점 개수가 달라 얼굴 모양을 읽지 못했습니다"`).
- Produces: `MORPH_WARN_PX = 1.5` (만든 뒤 스튜디오에서 보고 조정) — `worst`가 넘으면 notes `f"{part}: 기존 모양과 차이가 커 근사했습니다 (최대 {worst:.1f}px)"`.
- Produces: `fit_tint(source_hex, tint_hex, colors_by_key) -> Track | None` — 각 키 색을 source→tint 선분에 투영한 비율(0..1); 선분에서 떨어진 거리가 0.02(0..1 색 공간)를 넘는 키가 있으면 None. `tint_hex`는 원래 모션의 그 역할 tint, 원래에 없는 역할이면 키 중 source에서 가장 먼 색.

- [ ] **Step 1: 실패하는 시험**

```python
def test_a_target_shape_fits_as_weight_one(store, catalog): ...   # 입 파트에 대상 하나 w=1로 만든 모양 → Track 값 1
def test_halfway_between_two_targets_fits_without_a_warning(...): ...
def test_a_shape_far_from_every_target_warns_with_its_distance(...): ...
def test_tint_keys_written_by_apply_tints_read_back(): ...        # rig_model.tint_keys로 만든 색 → 같은 비율(1e-3)
def test_a_colour_off_the_tint_line_is_none(): ...
```

- [ ] **Step 2:** Run — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS
- [ ] **Step 5: 커밋** `Lottie reimport: a mouth or eye redrawn reads as the nearest blend of the face's shapes, a colour as its tint`

---

### Task 6: 하나로 묶고 규칙에 맞춘다

**Files:**
- Modify: `pipeline/lottie_reimport.py`
- Test: `tests/test_lottie_reimport.py`

**Interfaces:**
- Consumes: Task 2~5의 함수
- Produces: `reimport(lottie, original_motion, original_lottie=None, rigs=None, variants=None) -> Result`
  - `Result` dataclass: `motion: Motion`, `read: {"bones": int, "morphs": int, "opacity": int, "tints": int}`, `skipped: [str]`, `fixes: [str]`, `notes: [str]`, `changed: bool`.
  - `original_lottie` None(예전 파일·도장 다름): 뼈만, skipped에 `"조합 정보가 없거나 그 뒤 조각이 바뀐 파일이라 얼굴 모양·불투명도·색은 읽지 않았습니다"`(파트가 실제로 달랐는지와 상관없이 한 줄).
  - 길이: `op`. `fr != original_motion.fps` → `Unreadable("프레임 속도가 원래 모션과 다릅니다")`. `op`가 1..120 밖 → `Unreadable(f"길이는 1~{120}프레임이어야 합니다")`. `op`가 바뀌면 고치지 않은 트랙의 키는 그대로 두고(마지막 키 뒤는 마지막 값 유지), `face_span`이 새 길이를 넘으면 잘라 fixes에 적는다.
  - 맞추기(고친 트랙만): 관절 범위 — `joint_rules`의 범위 함수로 키 값을 잘라 fixes `f"{bone}: 관절 범위에 맞춰 {n}개 키를 잘랐습니다"`; 얼굴 처음·끝 — 고친 morph 트랙의 0프레임·마지막 프레임 값이 0이 아니면 그 트랙만 양 끝에 4·6프레임 쉬는 구간(0 키)을 두고 fixes `f"{part}: 처음·끝을 쉬는 얼굴로 맞췄습니다"`, 그리고 `face_span`을 고친 morph 키가 0이 아닌 구간으로 넓힌다(양 끝에 닿지 않게).
  - 결과는 `motion_data.check_motion_data(motion_to_data(m), 120)`를 통과해야 한다(못하면 `Unreadable("가져온 모션이 스튜디오 형식에 맞지 않습니다")`).
- 표식 없는 파일용: `reimport_unmarked(lottie) -> Result` — 사본끼리 같은 뼈만 절대값으로 읽고(다르면 skipped), fps는 `lottie["fr"]`가 30이어야(`user_motions.RELEASE_FPS`) 하고 아니면 `Unreadable`. 나머지 한 줄 skipped `"표식이 없는 파일이라 뼈만 읽었습니다"`.

- [ ] **Step 1: 실패하는 시험**

```python
@pytest.mark.parametrize("motion", ["cry", "wave", "hop"])
def test_an_untouched_lottie_gives_back_the_same_motion(store, catalog, motion):
    r = reimport(*inputs(store, catalog, motion))
    assert not r.changed and motion_data.motion_to_data(r.motion) == motion_data.motion_to_data(original(motion))
def test_an_old_file_reads_bones_only_and_says_so(store, catalog): ...
def test_a_longer_op_keeps_the_untouched_tracks(store, catalog): ...
def test_a_rotation_past_the_joint_range_is_cut_and_said(store, catalog): ... # 팔꿈치 회전 200°
def test_an_edited_mouth_not_at_rest_at_the_ends_is_rested_and_said(store, catalog): ...
def test_another_frame_rate_and_too_long_are_refused(store, catalog): ...
def test_an_unmarked_lottie_reads_its_bones_absolutely(): ...
```

- [ ] **Step 2:** Run — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS. 그리고 `engine/scripts/fixtures.sh` → `cd engine && cargo test --release --no-fail-fast` PASS.
- [ ] **Step 5: 커밋** `Lottie reimport: what was edited becomes the motion, fitted to the joints and resting at both ends, and the rest stays as it was`

---

### Task 7: 서버 엔드포인트

**Files:**
- Modify: `tools/studio_server.py` (import_lottie 옆, POST 라우팅, `MOTION_POSTS`, 본문 상한 표, 머리의 API 설명)
- Test: `tests/test_lottie_reimport_server.py`

**Interfaces:**
- Consumes: `lottie_reimport.reimport`, `reimport_unmarked`, `read_marker`, `read_marker_avatar`, `compose_stamp`, `replace_user_motion`의 방식
- Produces: `POST /api/motion-reimport/check {"lottie"}` → `{"label", "kind", "name" (표식의 이름 또는 null), "frames", "read", "skipped", "fixes", "notes", "changed", "replaceable": [내 디자이너 모션 이름…, 표식 이름이 그중이면 맨 앞], "changedSince": bool (표식 이름의 내 모션이 지금 표식 모션과 다름)}`. 아무것도 쓰지 않는다.
  - 원래 Lottie: `read_marker_avatar`가 있고 `compose_stamp(catalog, sel, name)`이 표식의 stamp와 같고 표식 `name`이 모션 탭 모션이면 `catalog_rig.compose(catalog, sel, name)`, rigs는 그 조합 아이템의 `item_rig`(얼굴·몸·헤어 등 Lottie에 있는 아이템). 아니면 None.
  - 예전 파일의 variants: `motion_types`의 모든 타입에 대해 `motion_types.variant(motion, type)`.
- Produces: `POST /api/motion-reimport/save {"lottie", "as": "new" | "replace", "target": 이름(replace일 때)}` → `{"name", "trashId" (replace일 때), "job"}`. 같은 Lottie를 다시 읽는다(check와 같은 함수). `changed`가 False면 400 `"바뀐 것이 없습니다"`. new: 이름은 `"u_" + 표식 이름(영숫자 소문자 _만, 없으면 "lottie")`를 `user_motions._free_name`으로. 기록: `label` 표식의 것, `kind`, `edit` `{}`, `request` `"Lottie 다시 가져오기"`, `base` 표식 이름. replace: `target`이 `user_motions.is_user_name`이고 지금 읽히는 내 모션이어야(`readable_user_motion`), 아니면 400 `"대체할 내 모션을 찾지 못했습니다"`; `user_motions_lock` 안에서 휴지통 → 저장(릴리즈 표시 유지). 저장 뒤 지금 아바타가 아니라 그 모션의 조각 생성 작업 `new_job([], [name], False, label)`(작업 zip 가져오기와 같은 방식으로 아이템 목록을 정한다).
- 본문 상한: `REIMPORT_BODY_MAX = 32 * 1024 * 1024`. 두 경로를 `MOTION_POSTS`에.
- 오류 문구: `Unreadable`의 문구, `UNREADABLE_MARKER` 문구만. 파일 글을 넣지 않는다.

- [ ] **Step 1: 실패하는 시험**

```python
def test_check_of_an_untouched_export_says_nothing_changed(server, store, catalog, tmp_path): ...
def test_check_of_an_edited_export_lists_what_it_read_and_writes_nothing(...): ...  # user_motions 폴더 비어 있음
def test_save_new_keeps_a_designers_motion_made_over_the_markers_motion(...): ...   # base, request, label
def test_save_replace_trashes_mine_and_keeps_its_release_mark(...): ...
def test_save_replace_of_a_code_motion_or_a_gone_one_is_refused(...): ...
def test_check_says_changed_since_when_mine_differs_from_the_marker(...): ...
def test_a_lottie_from_another_site_or_not_json_is_refused(...): ...                # 403, 415
def test_a_broken_lottie_is_a_400_without_its_words(...): ...                      # 응답에 "SECRET_TEXT" 없음
def test_save_of_an_unchanged_lottie_is_refused(...): ...
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_lottie_reimport_server.py -q` — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS. `tests/test_work_import.py tests/test_motion_create_server.py -q` PASS.
- [ ] **Step 5: 커밋** `Lottie reimport: the server checks an edited Lottie and keeps it as a new motion or in place of mine`

---

### Task 8: 화면(「작업 ▾」 → Lottie 다시 가져오기)

**Files:**
- Modify: `catalog/viewer.html` (메뉴 단추 `#btn-reimport`, 숨은 파일 입력 `#reimport-file`, 창 `#reimport`: `#reimport-meta`, `#reimport-body`, `select#reimport-as`(new/replace), `select#reimport-target`, `#reimport-ok`, `#reimport-cancel`)
- Modify: `catalog/studio/work.js`
- Create: `tests/viewer_reimport.js`; Test 함수는 `tests/test_lottie_reimport_server.py`에 (`tests/test_work_import.py:345`의 node 실행 방식 그대로)

**Interfaces:**
- Consumes: Task 7의 두 엔드포인트
- 동작:
  - 파일 고르면 check → 창: 메타(표시 이름 · 프레임), 「읽은 것」(예: `뼈 4개 · 얼굴 모양 2개 · 불투명도 0개 · 색 1개`, 0인 것은 뺀다), 「반영 안 함」 목록, 「고친 곳」 목록, 알림 목록. 모든 글은 `esc`/`textContent`로.
  - `changed`가 false면 `바뀐 것이 없습니다`를 보이고 `#reimport-ok` 막음.
  - `replaceable`이 비면 `#reimport-as`의 replace를 막는다. 표식 이름이 그 안에 있으면 replace와 그 이름을 기본으로.
  - replace로 저장할 때 `askYes`로 묻는다: `「<표시 이름>」을 대체합니다. 지금 모션은 휴지통으로 갑니다.` 에 `changedSince`면 앞에 `내보낸 뒤 이 모션이 바뀌었습니다. 대체하면 그 사이의 수정이 사라집니다. ` 를 붙인다.
  - 저장 뒤 토스트 `가져왔습니다: <표시 이름>` (+ replace면 ` (내 것은 휴지통)`), 모션 목록 새로 고침, `job`이 있으면 `pollJob`.
  - 결과 창 안 프리뷰는 두지 않는다(저장 뒤 모션 탭에서 재생: 계획의 판단, 스펙 7절 「프리뷰 방식은 빌더 판단」).

- [ ] **Step 1: 실패하는 화면 시험** — `viewer_reimport.js`가 서버를 띄운 페이지에서: 메뉴 → 파일(고친 내보내기) → 창의 읽은 것·반영 안 함 글 확인 → new 저장 → 토스트; 고치지 않은 파일 → ok 막힘; replace → askYes 문구(changedSince 포함) → 휴지통.
- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_lottie_reimport_server.py -q -k page` — FAIL
- [ ] **Step 3:** 구현
- [ ] **Step 4:** PASS, 그리고 `tests/test_work_import.py -q -k page` PASS(메뉴가 같이 바뀜).
- [ ] **Step 5: 커밋** `Work menu: an edited Lottie comes back in, showing what was read and what was left, as a new motion or in place of mine`

---

### Task 9: 문서와 전체 시험

**Files:**
- Modify: `docs/motion-creator.md` (가져오기 절에 「Lottie 다시 가져오기」: 비교 방식, 뼈 사본 정책, 반영 안 하는 것 표, 예전 파일·표식 없는 파일), `docs/studio-app.md` 8절(작업 메뉴)과 시험 표, `CLAUDE.md`의 「모션 만들기」 규칙에 한 줄(`lottie_reimport`는 고친 트랙에만 규칙을 적용하고, 원래 Lottie는 `compose`로 다시 합친다)
- [ ] **Step 1:** 문서 고침
- [ ] **Step 2:** 전체 시험(백그라운드, 약 26분): `.venv/bin/python -m pytest tests/ -q -x --no-header > .superpowers/sdd/2026-12-10-lottie-reimport/full.log 2>&1` — Expected: 모두 통과
- [ ] **Step 3: 커밋** `Docs: how an edited Lottie comes back, what it reads and what it leaves`
