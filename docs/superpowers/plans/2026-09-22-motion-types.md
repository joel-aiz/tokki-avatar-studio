# 모션 타입 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 체형이 다른 스페셜 아이템이 "모션 타입"(통형·동물형)별 모션을 쓰도록 하고, 스튜디오에서 아이템마다 타입을 지정한다.

**Architecture:** 타입 버전은 사람 모션에서 뼈 트랙만 바꾼 `Motion`(`pipeline/motion_types.py`)이다. 저장소는 타입별 뼈 트랙 파일(`_tracks/<모션>@<타입>.json`)만 더 쓰고, 조합(Python·뷰어 JS)은 선택의 모션 타입에 맞는 트랙으로 뼈 레이어를 만든다. 아이템 조각은 그대로. 스페셜 아이템의 꼬리 요소는 따로 떼어 `tail0` 뼈에 통째로 붙인다.

**Tech Stack:** Python 3.12, pytest, 바닐라 JS + lottie-web, puppeteer-core + Chrome

**Spec:** `docs/superpowers/specs/2026-09-22-motion-types-design.md`

## Global Constraints

- 타입: `human`(사람), `tub`(통형), `animal`(동물형). 미지정 스페셜 아이템은 `tub`. 스페셜 아이템이 없는 조합은 `human`.
- 타입 버전은 뼈 트랙만 바꾼다: `morphs`, `opacity`, `tints`, `fps`, `frames`, `name`은 사람 모션과 같다.
- 기본 규칙: 팔·손 소품 뼈(`upperarm_L/R`, `forearm_L/R`, `prop*_L/R`) 트랙을 뺀다.
- 전용 버전: `wave`, `think`, `surprised`, `scared`, `angry` (tub·animal 공용).
- 지정 파일: `catalog/motion_types.json` (git 관리), 테스트는 `AVATAR_MOTION_TYPES`로 격리.
- 사람 조합의 결과는 지금과 같아야 한다(기존 테스트 유지).
- 화면 문구는 한국어, 식별자는 영어. 테스트: `.venv/bin/python -m pytest <경로> -v`. 커밋은 전체 테스트 통과 후.
- 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>`

---

## File Structure

| 파일 | 할 일 |
|---|---|
| `pipeline/motion_types.py` (새) | 타입 목록, 타입 버전(기본 규칙 + 전용 버전), 지정 파일 읽기·쓰기·검증, 조합의 타입 |
| `pipeline/catalog_scene.py` | 스페셜 아이템 꼬리 요소 떼기 |
| `pipeline/auto_rig.py` | `tail_rigid` 파트를 `tail0` 뼈에 붙이기 |
| `pipeline/catalog_rig.py` | 타입 트랙 파일, `variants` 해시, 조합 시 타입 트랙 |
| `tools/studio_server.py` | 세트 API(이전 브랜치에서), 모션 타입 API, 매니페스트에 `motionTypes` |
| `catalog/viewer.html` | 세트 서버 저장(이전 브랜치에서), 조합 JS 타입 트랙, 모션 탭 타입 선택 |
| `catalog/motion_types.json` (새) | 초기 지정값 |
| `tests/…` | 아래 태스크별 |

---

### Task 0: 이전 브랜치에서 가져오기

**Files:** `pipeline/catalog_scene.py`, `tests/test_fragments.py` (스페셜 아이템 root 고정: 커밋 `96496d3`), 세트 서버 저장(커밋 `51e765a`: `tools/studio_server.py`, `catalog/viewer.html`, `tests/conftest.py`, `tests/test_studio_server.py`, `tests/test_sets_viewer.py`, `tests/viewer_sets.js`), `tests/test_viewer.py`의 `run_server` 헬퍼(커밋 `a745abf`의 해당 부분)

- [ ] **Step 1:** `git cherry-pick 96496d3` (충돌 없음)
- [ ] **Step 2:** `tests/test_viewer.py`의 `server` fixture를 `run_server(store, extra_env=None)` 제너레이터 + `yield from run_server(store)` fixture로 바꾼다(이전 브랜치 `a745abf`의 그 부분과 같은 코드).
- [ ] **Step 3:** `git cherry-pick -n 51e765a` 후 충돌을 푼다.
  - `tools/studio_server.py`: 세트 관련 부분만 남긴다(`import os`, `import re`, `SETS_DIR`, `SET_ID`, `sets_lock`, `clean_set`/`list_sets`/`save_set`/`delete_set`, `GET /api/sets`, `do_PUT`의 `/api/sets/` 분기, `do_DELETE`, docstring의 세트 API 3줄). `body_rig`·`/api/body-rig` 관련 줄은 넣지 않는다. `do_PUT`은 `/api/sets/`만 받는다.
  - `tests/conftest.py`: `body_rig` 없이 세션 autouse fixture로 `os.environ["AVATAR_SETS_DIR"]`만 임시 폴더로 둔다.
  - `catalog/viewer.html`: 세트 부분만(`SERVER` 상수를 세트 절로 옮김, `loadLocalSets`/`storeLocalSets`/`keepSet`/`forgetSet`/`loadServerSets`, 세트 핸들러, `saved-note`, `studioSetsReady`).
  - `tests/test_studio_server.py`: 세트 테스트 2개만.
- [ ] **Step 4:** Run `.venv/bin/python -m pytest -q` → 모두 PASS
- [ ] **Step 5:** 커밋 "Studio: keep saved sets on the server, one file per set in sets/ (from feature/body-rig-editor)"

---

### Task 1: `motion_types` 모듈

**Files:** Create `pipeline/motion_types.py`, `catalog/motion_types.json`; Test `tests/test_motion_types.py`; Modify `tests/conftest.py`

**Interfaces (Produces):**
- `TYPES = {"human": "사람", "tub": "통형", "animal": "동물형"}`, `DEFAULT = "tub"`, `MOTION_TYPES: Path`(모듈 전역, 호출 시점에 읽음), `SPITEM_SLOT = "spitem"`
- `variant(motion, type) -> Motion`, `DEDICATED: {motion name: fn(Motion) -> Motion}`, `strip_arms(motion) -> Motion`
- `load(path=None) -> dict`, `save(config, path=None)`, `errors(config, catalog) -> [str]`
- `type_of_selection(catalog, selection, config=None) -> (type, item or None, assigned: bool)`
- `variants_of(motion) -> {type: Motion}` (human 제외)

- [ ] **Step 1: 실패하는 테스트** — `tests/test_motion_types.py`:

```python
import dataclasses

import motion_types as mt
import motions as motion_defs

ARM = ("upperarm_L", "upperarm_R", "forearm_L", "forearm_R")


def all_motions():
    return [make() for make in motion_defs.ALL]


def test_a_type_version_changes_only_bones():
    for m in all_motions():
        for t in ("tub", "animal"):
            v = mt.variant(m, t)
            for f in ("name", "fps", "frames", "morphs", "opacity", "tints", "face_span"):
                assert getattr(v, f) == getattr(m, f), (m.name, t, f)


def test_type_versions_have_no_arm_or_prop_tracks():
    for m in all_motions():
        v = mt.variant(m, "tub")
        assert not [b for b in v.bones if b in ARM or b.startswith("prop")], m.name


def test_dedicated_versions_differ_from_the_plain_rule():
    for m in all_motions():
        if m.name in mt.DEDICATED:
            assert mt.variant(m, "tub").bones != mt.strip_arms(m).bones, m.name
    assert set(mt.DEDICATED) == {"wave", "think", "surprised", "scared", "angry"}


def test_human_is_the_motion_itself():
    m = motion_defs.wave()
    assert mt.variant(m, "human") is m
    assert set(mt.variants_of(m)) == {"tub", "animal"}


def test_assignments_and_selection_types(catalog, tmp_path):
    path = tmp_path / "motion_types.json"
    assert mt.load(path) == {}
    mt.save({"spitem003": "animal"}, path)
    config = mt.load(path)
    sp = {"faceexpression": "faceexpression001-01"}
    assert mt.type_of_selection(catalog, sp, config) == ("human", None, False)
    assert mt.type_of_selection(catalog, {**sp, "spitem": "spitem003"}, config) == ("animal", "spitem003", True)
    assert mt.type_of_selection(catalog, {**sp, "spitem": "spitem001"}, config) == ("tub", "spitem001", False)
    assert mt.errors({"spitem003": "animal"}, catalog) == []
    assert len(mt.errors({"spitem999": "tub", "spitem001": "human", "spitem002": "wing"}, catalog)) == 3


def test_the_studio_file_assigns_the_known_special_items(catalog):
    from pathlib import Path
    real = mt.load(Path(__file__).resolve().parent.parent / "catalog" / "motion_types.json")
    assert real == {"spitem001": "tub", "spitem002": "tub", "spitem003": "animal"}
    assert mt.errors(real, catalog) == []
```

`tests/conftest.py`의 세션 autouse fixture에 추가:

```python
    import motion_types
    path = tmp_path_factory.mktemp("mtypes") / "motion_types.json"
    os.environ["AVATAR_MOTION_TYPES"] = str(path)
    motion_types.MOTION_TYPES = path
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_motion_types.py -v` → FAIL (`No module named 'motion_types'`)

- [ ] **Step 3: 구현** — `pipeline/motion_types.py`:

```python
"""Motion types: the motions of special items whose body is not a person's.

A combination wearing a special item (spitem001 toilet, spitem003 cat, ...) cannot follow a
person's joints: its motions are the person's motions in a version for its motion type.

  human   a person (no special item): the motions as they are
  tub     a body moving as one piece, no arms or legs (toilet, cone)
  animal  a body moving as one piece with a tail of its own (cat)

A type version changes only bone tracks: the face (morphs), opacity and tints stay the
person's, so every item's stored fragments serve every type and only the bone tracks differ
(catalog_rig writes _tracks/<motion>@<type>.json). By default a version leaves out the arm
and hand-prop tracks; the motions whose point is the arms have a version of their own that
says it with the whole body (root) and the head. tub and animal share them for now.

catalog/motion_types.json assigns a type to each special item ({"spitem001": "tub", ...});
a special item without one moves as DEFAULT.
"""
import dataclasses
import json
import os
import re
from pathlib import Path

from rig_model import LINEAR, BoneMotion, Track
from motions import hold, jitter

ROOT = Path(__file__).resolve().parent.parent
MOTION_TYPES = Path(os.environ.get("AVATAR_MOTION_TYPES") or ROOT / "catalog" / "motion_types.json")
SPITEM_SLOT = "spitem"
TYPES = {"human": "사람", "tub": "통형", "animal": "동물형"}
DEFAULT = "tub"
ARM_BONE = re.compile(r"(upperarm|forearm)_[LR]$|prop\d*_[LR]$")


def strip_arms(motion):
    return dataclasses.replace(motion, bones={n: b for n, b in motion.bones.items() if not ARM_BONE.match(n)})


def _with(motion, **bones):
    """The motion with these bones' tracks replaced (BoneMotion each)."""
    return dataclasses.replace(motion, bones={**motion.bones, **bones})


def wave(m):
    """Arms up and waving -> the body sways from side to side on its feet, a small hop in."""
    f, up, end = m.frames, 12, 48
    sway = [(0, 0), (up, 5)] + [(t, -5 if i % 2 == 0 else 5) for i, t in enumerate(range(up + 6, end, 6))]
    return _with(m, root=BoneMotion(
        rotate=Track(sway + [(end, 0), (f, 0)]),
        translate=Track([(0, [0, 0]), (6, [0, -8]), (up, [0, 0]), (f, [0, 0])]),
        scale=Track([(0, [100, 100]), (up, [102, 98]), (up + 4, [100, 100]), (f, [100, 100])])))


def think(m):
    """A hand to the chin -> the body leans to one side and the head tilts further, held."""
    f, on, off = m.frames, 10, 78
    head = m.bones.get("head") or BoneMotion()
    return _with(m, root=BoneMotion(rotate=hold(on, off, f, 4, 0)),
                 head=BoneMotion(rotate=Track([(0, 0), (on, 9), (40, 8), (60, 11), (off, 9), (f, 0)]),
                                 translate=head.translate))


def surprised(m):
    """Both arms flung up -> a bigger jump, the body stretching up and landing squashed."""
    snap = (0.2, 0.0, 0.2, 1.0)
    return _with(m, root=BoneMotion(
        translate=Track([(0, [0, 0]), (4, [0, -16]), (9, [0, 0]), (m.frames, [0, 0])],
                        [snap, (0.5, 0.0, 1.0, 1.0), (0.55, 0.0, 0.45, 1.0)]),
        scale=Track([(0, [100, 100]), (4, [96, 108]), (9, [105, 94]), (14, [100, 100]), (m.frames, [100, 100])])))


def scared(m):
    """An arm raised in fright -> the body cowers (squashed down) and trembles."""
    f, on, off = m.frames, 6, 50
    root = m.bones.get("root") or BoneMotion()
    return _with(m, root=BoneMotion(translate=root.translate, rotate=root.rotate,
                                    scale=hold(on, off, f, [104, 93], [100, 100])))


def angry(m):
    """A hammer brandished -> stronger trembling, the body puffed up."""
    f, on, off = m.frames, 8, 50
    return _with(m, root=BoneMotion(translate=jitter(on + 4, off - 4, f, 2.2),
                                    scale=hold(on, off, f, [105, 105], [100, 100])))


DEDICATED = {"wave": wave, "think": think, "surprised": surprised, "scared": scared, "angry": angry}


def variant(motion, motion_type):
    """The motion's version for a motion type (the motion itself for human)."""
    if motion_type == "human":
        return motion
    base = strip_arms(motion)
    make = DEDICATED.get(motion.name)
    return make(base) if make else base


def variants_of(motion):
    return {t: variant(motion, t) for t in TYPES if t != "human"}


def load(path=None):
    path = Path(path or MOTION_TYPES)
    return json.loads(path.read_text()) if path.exists() else {}


def save(config, path=None):
    path = Path(path or MOTION_TYPES)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(config, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    tmp.replace(path)


def errors(config, catalog):
    if not isinstance(config, dict):
        return ["motion_types.json must hold a JSON object"]
    msgs = []
    for item, t in config.items():
        if not catalog.item(SPITEM_SLOT, item):
            msgs.append(f"{item!r} is not a special item")
        elif t not in TYPES or t == "human":
            msgs.append(f"{item}: {t!r} is not a special item's motion type ({', '.join(k for k in TYPES if k != 'human')})")
    return msgs


def type_of_selection(catalog, selection, config=None):
    """(motion type, special item or None, assigned in the file?) of a combination."""
    item = catalog.selected(SPITEM_SLOT, selection)
    if not item or not catalog.item(SPITEM_SLOT, item):
        return "human", None, False
    config = load() if config is None else config
    t = config.get(item)
    return (t, item, True) if t in TYPES and t != "human" else (DEFAULT, item, False)
```

`catalog/motion_types.json`:

```json
{
 "spitem001": "tub",
 "spitem002": "tub",
 "spitem003": "animal"
}
```

- [ ] **Step 4:** Run `.venv/bin/python -m pytest tests/test_motion_types.py -v` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "motion_types: special items move by motion type (bone-only versions of the motions)"

---

### Task 2: 스페셜 아이템 꼬리를 떼어 `tail0`에 붙이기

**Files:** Modify `pipeline/catalog_scene.py`, `pipeline/auto_rig.py`; Test `tests/test_fragments.py`

**Interfaces:** 씬 파트 `<layerKey>_tail`에 `"role": "tail_rigid", "bone": "tail0"`. auto_rig: 스페셜 아이템의 다른 파트는 `attach_mask`에 더하고, `tail_rigid` 파트마다 `appendage_joints(...)[0]`에 `tail0` 뼈(부모 `root`)를 만든다.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_fragments.py`에 추가:

```python
def test_a_special_items_tail_rides_on_its_own_bone(item_rigs):
    _, rig, _, owned = item_rigs("spitem", "spitem003")
    assert rig.report["back_spitem_tail"] == {"role": "tail_rigid", "bone": "tail0"}
    assert rig.bones["tail0"].parent == "root"
    assert rig.report["back_spitem"] == {"role": "prop", "bone": "root"}
    # the tail turns around where it leaves the body, low on the cat's right
    x, y = rig.bones["tail0"].pivot
    assert 300 < x < 420 and 480 < y < 640
    for make in (motion_defs.wave, motion_defs.idle):  # rigid: it only follows its bone
        assert changed(item_rigs, "spitem", "spitem003", make()) == set()
```

또 기존 `test_special_items_are_one_rigid_piece_on_root`에서 spitem003의 파트 검사를 꼬리 파트 제외로 바꾼다:

```python
    for item in ("spitem001", "spitem002", "spitem003"):
        _, rig, _, owned = item_rigs("spitem", item)
        body = [n for n in owned if not n.endswith("_tail")]
        assert [rig.report[n] for n in body] == [{"role": "prop", "bone": "root"}], item
        assert changed(item_rigs, "spitem", item, motion_defs.wave()) == set(), item
```

- [ ] **Step 2:** Run → FAIL (`KeyError: 'back_spitem_tail'`)

- [ ] **Step 3: 구현**

`pipeline/catalog_scene.py` (상수 아래에):

```python
# a special item's tail (element id): its own part on the tail bone, so it can swing
TAIL_IDS = {"꼬리", "tail"}


def readable(key):
    """Some exports carry Korean ids as UTF-8 bytes read as Latin-1 ("ê¼¬ë¦¬" is 꼬리)."""
    try:
        return key.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return key


def is_tail(path):
    return any(readable(i).lower() in TAIL_IDS for i in path.get("ids") or [])
```

`write_scene`의 그룹 나누기에서 `spec` 분기 다음에:

```python
        elif layer.slot == "spitem" and any(is_tail(p) for p in paths) and not all(is_tail(p) for p in paths):
            groups = {layer.layer_key: [p for p in paths if not is_tail(p)],
                      f"{layer.layer_key}_tail": [p for p in paths if is_tail(p)]}
```

파트 만들기에서 `LAYER_ROLES` 적용 다음에:

```python
        if name.endswith("_tail") and layer.slot == "spitem":
            part["role"], part["bone"] = "tail_rigid", "tail0"
```

`pipeline/auto_rig.py` 역할 루프 끝(`if role == "outfit":` 블록 다음):

```python
        if part.get("slot") == "spitem" and role != "tail_rigid":
            attach_mask |= masks[name]  # a special item's body: where its tail is attached
```

두 번째 루프 `if part["role"] == "appendage":` 앞에:

```python
        if part["role"] == "tail_rigid":
            if "tail0" not in {b.name for b in bones}:
                j0 = appendage_joints(part, masks[name], attach_mask)[0]
                bones.append(Bone("tail0", tuple(j0), "root"))
            report[name] = {"role": part["role"], "bone": part["bone"]}
            continue
```

(두 번째 루프 끝의 `report[name] = ...`가 `continue`로 건너뛰어지므로 위에서 직접 기록한다.)

- [ ] **Step 4:** Run `tests/test_fragments.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "A special item's tail rides on its own bone (tail0)"

---

### Task 3: 저장소 — 타입 트랙과 조합

**Files:** Modify `pipeline/catalog_rig.py`; Test `tests/test_store.py`

**Interfaces:** `variant_tracks_path(motion, type)`, `store_info()["motions"][m]["variants"] = {type: hash}`, `write_tracks`가 타입 트랙도 씀, `compose(...)`가 `motion_types.type_of_selection`의 타입으로 트랙 파일 선택.

- [ ] **Step 1: 실패하는 테스트** — `tests/test_store.py`에 추가:

```python
import motion_types

SP = {"faceexpression": "faceexpression001-01", "spitem": "spitem003"}


def test_type_tracks_are_written_with_their_hashes(store, catalog):
    catalog_rig.generate([("hair", "hair001")], ["wave"], catalog=catalog)
    info = catalog_rig.load_manifest()["motions"]["wave"]
    for t in ("tub", "animal"):
        data = json.loads((store / "_tracks" / f"wave@{t}.json").read_text())
        assert data["motionHash"] == info["variants"][t]
        assert "forearm_R" not in data["bones"] and "root" in data["bones"]


def test_a_special_item_combination_moves_by_its_type(store, catalog):
    catalog_rig.generate(catalog.selected_items(SP), ["wave"], catalog=catalog)
    human, _ = catalog_rig.compose(catalog, {"faceexpression": "faceexpression001-01"}, "wave")
    cat, missing = catalog_rig.compose(catalog, SP, "wave")
    assert not missing
    rot = lambda l: [l["nm"] for l in l["layers"] if l["ty"] == 3 and l["nm"] == "bone:root" and l["ks"]["r"].get("a")]
    assert rot(cat) and not rot(human)  # the tub/animal wave sways the whole body
    assert not [l for l in cat["layers"] if l["nm"] == "bone:forearm_R" and l["ks"]["r"].get("a")]
```

- [ ] **Step 2:** Run → FAIL (`KeyError: 'variants'`)

- [ ] **Step 3: 구현** (`pipeline/catalog_rig.py`)

import: `import motion_types`

```python
def variant_tracks_path(motion, motion_type):
    """_tracks/<motion>.json (human) or _tracks/<motion>@<type>.json."""
    return RIGGED / "_tracks" / (f"{motion}.json" if motion_type == "human" else f"{motion}@{motion_type}.json")
```

`store_info`의 모션 dict에 `"variants": {t: motion_hash(v) for t, v in motion_types.variants_of(m).items()},` 추가.

`write_tracks`:

```python
def write_tracks(motions):
    """_tracks/<motion>.json and _tracks/<motion>@<type>.json for every motion and motion type whose
    file is missing or was made from another version."""
    for motion in motions.values():
        for t, m in [("human", motion), *motion_types.variants_of(motion).items()]:
            path, h = variant_tracks_path(motion.name, t), motion_hash(m)
            if path.exists() and json.loads(path.read_text()).get("motionHash") == h:
                continue
            write_json(path, {**motion_tracks(m), "motionHash": h})
```

`compose`:

```python
    motion_type, _, _ = motion_types.type_of_selection(catalog, selection)
    path = variant_tracks_path(motion_name, motion_type)
    if not path.exists():
        return None, [str(path.relative_to(RIGGED).with_suffix(""))]
```

(기존 `path = tracks_path(motion_name)` 두 줄 대체. `tracks_path`는 다른 곳에서 쓰이면 남긴다.)

- [ ] **Step 4:** Run `tests/test_store.py tests/test_equivalence.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "Store: type tracks per motion; a special item combination moves by its motion type"

---

### Task 4: 서버 — 모션 타입 API, 매니페스트에 지정값

**Files:** Modify `tools/studio_server.py`; Test `tests/test_studio_server.py`

**Interfaces:** `motion_types_info() -> {"types", "default", "assigned"}`, `save_motion_type(item, body) -> (HTTPStatus, payload)`; `/api/manifest`에 `"motionTypes": motion_types_info()`.

- [ ] **Step 1: 실패하는 테스트**:

```python
def test_motion_type_api_validates_and_writes(tmp_path, monkeypatch):
    import motion_types
    path = tmp_path / "motion_types.json"
    monkeypatch.setattr(motion_types, "MOTION_TYPES", path)
    info = studio_server.motion_types_info()
    assert info["types"] == {"human": "사람", "tub": "통형", "animal": "동물형"} and info["default"] == "tub"
    assert studio_server.save_motion_type("spitem003", {"type": "animal"})[0] == 200
    assert motion_types.load(path) == {"spitem003": "animal"}
    assert studio_server.save_motion_type("spitem003", {"type": "human"})[0] == 400
    assert studio_server.save_motion_type("hair001", {"type": "tub"})[0] == 404
    assert studio_server.motion_types_info()["assigned"] == {"spitem003": "animal"}
```

- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3: 구현**: import `motion_types`; `motion_types_lock = threading.Lock()`;

```python
def motion_types_info():
    return {"types": motion_types.TYPES, "default": motion_types.DEFAULT, "assigned": motion_types.load()}


def save_motion_type(item, body, catalog=None):
    """(status, payload) of PUT /api/motion-types/<item>: {"type"} -> catalog/motion_types.json."""
    catalog = catalog or Catalog()
    if not catalog.item(motion_types.SPITEM_SLOT, item):
        return HTTPStatus.NOT_FOUND, {"error": f"{item} is not a special item"}
    t = body.get("type") if isinstance(body, dict) else None
    with motion_types_lock:
        config = {**motion_types.load(), item: t}
        errs = motion_types.errors(config, catalog)
        if errs:
            return HTTPStatus.BAD_REQUEST, {"error": "; ".join(errs)}
        motion_types.save(config)
    return HTTPStatus.OK, motion_types_info()
```

`/api/manifest` 응답 전에 `manifest["motionTypes"] = motion_types_info()`; `do_PUT`에 `/api/motion-types/` 분기(`save_motion_type(unquote(...), body)`); docstring에 두 API.

- [ ] **Step 4:** PASS  **Step 5:** 커밋 "Studio server: motion type per special item (GET/PUT /api/motion-types)"

---

### Task 5: 뷰어 — 타입 트랙으로 조합, 모션 탭에서 타입 고르기

**Files:** Modify `catalog/viewer.html`; Create `tests/test_motion_types_viewer.py`, `tests/viewer_motion_type.js`

- [ ] **Step 1: 실패하는 테스트** — `tests/test_motion_types_viewer.py`:

```python
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import catalog_rig
import motion_types
from test_viewer import CHROME, lottie_web_frames, run_server

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
SP = {"faceexpression": "faceexpression001-01", "spitem": "spitem003"}


@pytest.fixture(scope="module")
def type_store(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("mtypes")
    old = catalog_rig.RIGGED, motion_types.MOTION_TYPES
    catalog_rig.RIGGED, motion_types.MOTION_TYPES = root / "rigged", root / "motion_types.json"
    motion_types.save({"spitem003": "animal"})
    _, failures = catalog_rig.generate(catalog.selected_items(SP), ["wave", "idle"], catalog=catalog)
    assert not failures
    yield root
    catalog_rig.RIGGED, motion_types.MOTION_TYPES = old


@pytest.fixture(scope="module")
def type_server(type_store):
    yield from run_server(type_store / "rigged", {"AVATAR_MOTION_TYPES": str(type_store / "motion_types.json")})


def test_viewer_moves_a_special_item_by_its_type_like_python(type_server, catalog, tmp_path):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), type_server, json.dumps(SP), "wave"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, missing = catalog_rig.compose(catalog, SP, "wave")
    assert missing == []
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], [0, 12, 30, 45], tmp_path / "v"),
                    lottie_web_frames(python, [0, 12, 30, 45], tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001


def test_motion_tab_picks_the_type(type_server, type_store):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_motion_type.js"), type_server, json.dumps(SP), "tub"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["before"] == "animal" and shown["after"] == "tub"
    assert motion_types.load(type_store / "motion_types.json") == {"spitem003": "tub"}
```

`tests/viewer_motion_type.js`: 선택으로 뷰어를 열고 모션 탭을 누른 뒤 `#motion-type` select의 값을 읽고, 인자로 받은 타입으로 바꿔 `change`를 보내고, 저장 뒤(`window.studioMotionTypeSaved` 증가) 다시 값을 읽어 `{before, after}`를 출력한다.

- [ ] **Step 2:** Run → FAIL
- [ ] **Step 3: 구현** (`catalog/viewer.html`)
  - 조합: `const motionTypeOf = (sel) => { const id = selectedItemId("spitem", sel); if (!id || !findItem("spitem", id)) return "human"; const t = manifest?.motionTypes?.assigned?.[id]; return t && t !== "human" && manifest.motionTypes.types[t] ? t : (manifest?.motionTypes?.default || "tub"); };` `composeMotion`에서 트랙 파일: `const mtype = motionTypeOf(sel); const trackFile = mtype === "human" ? `_tracks/${motionName}.json` : `_tracks/${motionName}@${mtype}.json`; const stamp = mtype === "human" ? info.motionHash : info.variants?.[mtype];` missing도 그 경로로.
  - 모션 탭: `#motion-summary` 위에 `<div class="row" id="motion-type-row" hidden><label>모션 타입 <select id="motion-type"></select></label><span class="note" id="motion-type-note" style="margin:0"></span></div>`. `renderMotion`에서 스페셜 아이템이 있으면 보이고, 옵션은 `human` 외 타입들, 값은 지정값(없으면 기본값), 노트는 `· <아이템 id>` + 미지정이면 " · 미지정: 통형으로 동작". `change` → `PUT api/motion-types/<id>` → `refreshManifest()` → `window.studioMotionTypeSaved++` → `renderMotion()`.
  - 모션 카드: `DEDICATED_VERSIONS = new Set(["wave","think","surprised","scared","angry"])`; 타입이 `human`이 아니고 이 모션이면 이름 옆에 `<span class="dur">${TYPES[mtype]} 버전</span>`.
- [ ] **Step 4:** Run `tests/test_motion_types_viewer.py tests/test_viewer.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "Viewer: a special item combination moves by its motion type, picked in the 모션 tab"

---

### Task 6: 마무리

- [ ] 전체 테스트, `./run.sh` 결과가 이전과 같은지(`output/` 체크섬 비교), 스튜디오에서 spitem001/003 조합의 손 흔들기·놀람을 눈으로 확인, 설계 문서 상태 "구현됨".
