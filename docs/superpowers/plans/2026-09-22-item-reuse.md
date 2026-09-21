# 아이템 재활용 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 리깅 저장소를 "모션별 뼈 트랙 + 아이템 static 조각 + 바뀌는 레이어만 담은 모션 조각"으로 바꾸고, 눈을 가리는 얼굴 아이템을 표정 모션 동안 흐리게 한다.

**Architecture:** 모션은 기준점과 무관한 뼈 트랙(`_tracks/<motion>.json`)으로, 아이템은 움직임 없는 `static.json` + 모션이 실제로 바꾸는 레이어만 담은 `<motion>.json`으로 저장한다. 어떤 레이어가 바뀌는지는 리그와 모션 정의만으로 생성 전에 판정한다(`needs_motion`). 조립은 Python(`catalog_rig.compose`)과 뷰어(`composeMotion`)가 같은 순서로 하며, 결과는 지금 방식과 픽셀 단위로 같아야 한다.

**Tech Stack:** Python 3 (numpy, rlottie-python), 기존 파이프라인(`pipeline/`), 표준 라이브러리 HTTP 서버(`tools/studio_server.py`), 바닐라 JS(`catalog/viewer.html`), pytest, Node + puppeteer-core(`tools/node_modules`).

**Spec:** `docs/superpowers/specs/2026-09-22-item-reuse-design.md`

## Global Constraints

- manifest 형식 번호: `4`. 형식 3 이하는 빈 저장소로 취급한다.
- 저장 경로: `catalog/rigged/_tracks/<motion>.json`, `catalog/rigged/<slot>/<item>/static.json`, `catalog/rigged/<slot>/<item>/<motion>.json`. 환경 변수 `AVATAR_RIGGED_DIR`가 저장소 위치를 바꾼다(이미 있음).
- 눈 가림 흐림 기본값: `{"opacity": 20, "frames": 6}`.
- 눈 가림 자동 판정: 불투명도 `0.8` 이상 픽셀이 눈 영역의 `0.5` 이상을 덮으면 true. `catalog/fixes.json`의 `"coversEyes"`가 우선.
- 최종 눈 가림 아이템: faceitem004, 005, 012, 015, 016, 017, 018, 019.
- `faceSpan` 표는 스펙의 표를 그대로 따른다(idle 없음, talk (0, 90)).
- 코드·주석·커밋 메시지는 영어, 사용자에게 보이는 뷰어 문구는 한국어.
- 모든 명령은 저장소 루트(`/Users/joel/Workspace/projects/avatar_rigging`)에서, Python은 `.venv/bin/python`으로 실행한다.

---

## File Structure

| 파일 | 역할 |
|---|---|
| `pipeline/rig_model.py` (수정) | `Motion.face_span` 필드 추가 |
| `pipeline/motions.py` (수정) | 모션마다 `face_span` 설정 |
| `pipeline/fragments.py` (새로) | 저장소 조각의 순수 함수: 모션 해시·트랙, 뼈 레이어, `needs_motion`, 아이템 조각 만들기, 눈 가림 흐림 키프레임, 조각 쌓기. 파일 입출력 없음 |
| `pipeline/catalog_rig.py` (수정) | 저장소 입출력: manifest 형식 4, 트랙·static·모션 조각 쓰기, 눈 가림 판정, `generate`, `delete`, `compose` |
| `catalog/fixes.json` (수정) | `"coversEyes"` 수동 지정 |
| `tools/studio_server.py` (수정) | `/api/manifest`에 현재 모션 정보와 아이템별 `ready` 목록 |
| `catalog/viewer.html` (수정) | `ready` 기반 상태, 새 조각 로딩, `composeMotion` 재작성, 형식 변경 안내, 테스트용 `window.studioCompose` |
| `requirements-dev.txt` (새로) | pytest |
| `tests/conftest.py` (새로) | `pipeline/` import 경로, 공용 fixture |
| `tests/legacy_compose.py` (새로) | 지금 방식(아이템 × 모션 전부 내보내기) 조립. 동등성 테스트의 기준 |
| `tests/test_fragments.py` (새로) | fragments 단위 테스트 |
| `tests/test_store.py` (새로) | 저장소 생성·다시 생성·삭제·형식 변경 테스트 |
| `tests/test_eye_cover.py` (새로) | 눈 가림 판정 |
| `tests/test_equivalence.py` (새로) | 새 조립 == 지금 방식 (픽셀) |
| `tests/test_viewer.py`, `tests/viewer_compose.js` (새로) | 뷰어 조립 == Python 조립 (픽셀) |

---

### Task 1: 테스트 환경, `face_span`, 모션 해시·트랙·뼈 레이어

**Files:**
- Create: `requirements-dev.txt`, `tests/conftest.py`, `pipeline/fragments.py`, `tests/test_fragments.py`
- Modify: `pipeline/rig_model.py:84-97` (Motion), `pipeline/motions.py` (모션 함수들)

**Interfaces:**
- Produces:
  - `rig_model.Motion.face_span: tuple | None` (기본 None)
  - `fragments.motion_hash(motion) -> str` (16자 hex)
  - `fragments.motion_tracks(motion) -> {"fr": int, "op": int, "bones": {name: {"t": prop, "r": prop, "s": prop}}}`
  - `fragments.bone_layer(name: str, pivot: list[float], ind: int, parent_ind: int | None, tracks: dict) -> dict` (Lottie null 레이어)

- [ ] **Step 1: pytest 설치 파일과 conftest 만들기**

`requirements-dev.txt`:
```
-r requirements.txt
pytest>=8
```

`tests/conftest.py`:
```python
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
```

Run: `.venv/bin/pip install -q -r requirements-dev.txt && .venv/bin/python -m pytest --version`
Expected: `pytest 8.x` 출력

- [ ] **Step 2: 실패하는 테스트 작성**

`tests/test_fragments.py`:
```python
import motions as motion_defs
from auto_rig import build_rig
from catalog_model import Catalog
from catalog_scene import REFERENCE_SELECTION, build_scene
from export_lottie import export_lottie
import catalog_rig
import fragments

FACE_SPANS = {
    "idle": None, "talk": (0, 90), "wave": (12, 48), "smile": (10, 50), "angry": (8, 50),
    "cry": (8, 110), "tired": (10, 80), "nervous": (8, 50), "scared": (6, 50), "surprised": (4, 46),
    "think": (10, 78), "wink": (6, 46), "shy": (8, 50), "love": (6, 50), "bored": (10, 80),
    "dizzy": (6, 84), "sulky": (10, 78), "tease": (8, 50),
}


def test_face_spans_match_the_spec():
    assert {m.name: m.face_span for m in (make() for make in motion_defs.ALL)} == FACE_SPANS


def test_motion_hash_is_stable_and_follows_edits():
    a, b = motion_defs.smile(), motion_defs.smile()
    assert fragments.motion_hash(a) == fragments.motion_hash(b)
    b.bones["head"].rotate.keys[1] = (b.bones["head"].rotate.keys[1][0], 9.0)
    assert fragments.motion_hash(a) != fragments.motion_hash(b)


def test_face_span_does_not_change_the_hash():
    a, b = motion_defs.smile(), motion_defs.smile()
    b.face_span = (1, 2)
    assert fragments.motion_hash(a) == fragments.motion_hash(b)


def test_bone_layers_from_tracks_equal_the_exported_bones(tmp_path):
    rig, canvas = build_rig(build_scene(REFERENCE_SELECTION, tmp_path, Catalog(), bake_colors=False))
    names = list(rig.bones)
    for make in (motion_defs.wave, motion_defs.dizzy, motion_defs.surprised):
        motion = make()
        exported = {l["nm"]: l for l in export_lottie(rig, motion, canvas, only=set())["layers"] if l["ty"] == 3}
        tracks = fragments.motion_tracks(motion)
        for i, name in enumerate(names):
            bone = rig.bones[name]
            parent = names.index(bone.parent) + 1000 if bone.parent else None
            built = fragments.bone_layer(name, list(bone.pivot), 1000 + i, parent, tracks)
            assert built == exported[f"bone:{name}"], (motion.name, name)
```

- [ ] **Step 3: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'fragments'` (또는 `face_span` 속성 없음)

- [ ] **Step 4: `Motion.face_span` 추가**

`pipeline/rig_model.py`의 `Motion` 데이터클래스에서 `check_frames` 위에 한 줄 추가:
```python
    # (on, off) frames the expression is on (the face differs from rest); None: never (idle).
    # compose() dims eye-covering items over this span; it does not affect the fragments.
    face_span: tuple = None
```

- [ ] **Step 5: 모션마다 `face_span` 설정**

`pipeline/motions.py`에서 각 모션 함수의 `return m` 바로 위에 아래 줄을 넣는다(`on`/`off` 변수가 있는 모션은 그 변수를 쓴다). idle은 넣지 않는다.

| 함수 | 추가할 줄 |
|---|---|
| `talk` | `m.face_span = (0, frames)` |
| `wave` | `m.face_span = (up, hold_end)` |
| `smile` | `m.face_span = (on, off)` |
| `angry` | `m.face_span = (on, off)` |
| `cry` | `m.face_span = (on, off)` |
| `tired` | `m.face_span = (10, 80)` |
| `nervous` | `m.face_span = (on, off)` |
| `scared` | `m.face_span = (on, off)` |
| `surprised` | `m.face_span = (on, off)` |
| `think` | `m.face_span = (on, off)` |
| `wink` | `m.face_span = (on, off)` |
| `shy` | `m.face_span = (on, off)` |
| `love` | `m.face_span = (on, off)` |
| `bored` | `m.face_span = (on, off)` |
| `dizzy` | `m.face_span = (on, off)` |
| `sulky` | `m.face_span = (on, off)` |
| `tease` | `m.face_span = (on, off)` |

- [ ] **Step 6: `pipeline/fragments.py` 작성 (1부)**

```python
"""The rigged store's pieces and how they stack (no file I/O here; see catalog_rig.py).

A motion is stored as bone tracks that do not depend on any item: translate
deltas (the pivot is added when stacking), rotation and scale per bone name.
An item is stored as a static fragment (its layers at rest) plus, per motion,
only the layers that motion changes (needs_motion). Fragments carry the
definitions (pivot, parent) of the bones their layers hang from and name
their parent bone, so compose_layers() builds each item's bone layers from
its own pivots, as each fragment carried its own bone copies before.
catalog/viewer.html (composeMotion) mirrors compose_layers().
"""
import hashlib
import json

import numpy as np

from export_lottie import BONE_IND_BASE, ROOT, track_prop
from rig_model import BoneMotion, Motion, Track, hex_rgb
from svg_to_lottie import bezier_points, load_svg_paths, static

REST = Motion("rest", 30, 1)  # no tracks: every layer at rest (the static fragment)
EYE_COVER_FADE = {"opacity": 20, "frames": 6}


# ---------------------------------------------------------------- motions
def _plain(value):
    """Motion data -> JSON-able data (for hashing)."""
    if isinstance(value, Track):
        return {"keys": _plain(value.keys), "eases": _plain(value.eases)}
    if isinstance(value, BoneMotion):
        return {"t": _plain(value.translate), "r": _plain(value.rotate), "s": _plain(value.scale)}
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return _plain(value.tolist())
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    return value


def motion_hash(motion):
    """What the fragments of a motion depend on (not its face_span: compose-time only)."""
    data = {"fps": motion.fps, "frames": motion.frames, "bones": motion.bones, "morphs": motion.morphs,
            "opacity": motion.opacity, "tints": motion.tints}
    return hashlib.sha1(json.dumps(_plain(data), sort_keys=True).encode()).hexdigest()[:16]


def motion_tracks(motion):
    """Pivot-free bone tracks: translate deltas, rotation, scale (Lottie properties)."""
    bones = {}
    for name, bm in motion.bones.items():
        bones[name] = {
            "t": track_prop(bm.translate, 3, lambda v: [v[0], v[1], 0], [0, 0, 0]),
            "r": track_prop(bm.rotate, 1, lambda v: [v], 0),
            "s": track_prop(bm.scale, 3, lambda v: [v[0], v[1], 100], [100, 100, 100]),
        }
    return {"fr": motion.fps, "op": motion.frames, "bones": bones}


def _with_pivot(prop, px, py):
    if not prop.get("a"):
        k = prop["k"]
        return static([px + k[0], py + k[1], 0])
    return {"a": 1, "k": [{**kf, "s": [px + kf["s"][0], py + kf["s"][1], 0]} for kf in prop["k"]]}


def bone_layer(name, pivot, ind, parent_ind, tracks):
    """A bone's null layer (as export_lottie.bone_layer writes it) from its pivot + the motion's tracks."""
    px, py = pivot
    t = tracks["bones"].get(name)
    ks = {"o": static(100),
          "r": t["r"] if t else static(0),
          "p": _with_pivot(t["t"], px, py) if t else static([px, py, 0]),
          "a": static([px, py, 0]),
          "s": t["s"] if t else static([100, 100, 100])}
    layer = {"ddd": 0, "ind": ind, "ty": 3, "nm": f"bone:{name}", "sr": 1, "ks": ks,
             "ao": 0, "ip": 0, "op": tracks["op"], "st": 0, "bm": 0}
    if parent_ind is not None:
        layer["parent"] = parent_ind
    return layer
```

주의: `export_lottie.bone_layer`는 `ks`를 `layer_transform()`으로 만들어 키 순서가 `o, r, p, a, s`다. 위 코드도 같은 순서라 dict 비교가 그대로 맞는다. `pivot`이 numpy 실수여도 `==` 비교는 같다.

- [ ] **Step 7: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -q`
Expected: 4 passed

- [ ] **Step 8: 커밋**

```bash
git add requirements-dev.txt tests/conftest.py tests/test_fragments.py pipeline/fragments.py pipeline/rig_model.py pipeline/motions.py
git commit -m "Add motion hashes, pivot-free bone tracks and face spans

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 2: `needs_motion`과 아이템 조각 만들기

**Files:**
- Modify: `pipeline/fragments.py` (2부 추가), `pipeline/catalog_rig.py:176-195` (`rig_item`을 `item_rig`로 나눔)
- Test: `tests/test_fragments.py`

**Interfaces:**
- Consumes: Task 1의 `fragments` 모듈
- Produces:
  - `fragments.animated_bones(motion) -> set[str]`
  - `fragments.needs_motion(rig, part: dict, motion, static_layer: dict | None) -> bool`
  - `fragments.item_fragment(rig, lottie: dict, owned: dict[str, tuple[str, int]], meta: dict) -> {"meta": {..., "layers": [{"nm","layerKey","band","order"}]}, "bones": {name: {"pivot": [x, y], "parent": str|None}}, "layers": [shape layers with "parentBone"]}`
  - `fragments.motion_layers(rig, motion, owned: dict, static_frag: dict) -> set[str]`
  - `catalog_rig.item_rig(catalog, slot, item, head_box) -> (scene: dict, rig, canvas, owned: dict)`

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/conftest.py`에 공용 fixture 추가:
```python
import pytest


@pytest.fixture(scope="session")
def catalog():
    from catalog_model import Catalog
    return Catalog()


@pytest.fixture(scope="session")
def head_box(catalog):
    import catalog_rig
    return catalog_rig.reference_head_box(catalog)


@pytest.fixture(scope="session")
def item_rigs(catalog, head_box):
    """(slot, item) -> (scene, rig, canvas, owned), built once per test run."""
    import catalog_rig
    cache = {}

    def get(slot, item):
        if (slot, item) not in cache:
            cache[(slot, item)] = catalog_rig.item_rig(catalog, slot, item, head_box)
        return cache[(slot, item)]
    return get
```

`tests/test_fragments.py`에 추가:
```python
from fragments import REST


def static_of(rig, canvas, owned, slot, item):
    lottie = export_lottie(rig, REST, canvas, only=set(owned))
    return fragments.item_fragment(rig, lottie, owned, {"slot": slot, "item": item, "motion": "static"})


def changed(item_rigs, slot, item, motion):
    _, rig, canvas, owned = item_rigs(slot, item)
    return fragments.motion_layers(rig, motion, owned, static_of(rig, canvas, owned, slot, item))


def test_hair_never_needs_a_motion_fragment(item_rigs):
    for make in motion_defs.ALL:
        assert changed(item_rigs, "hair", "hair001", make()) == set()


def test_top_needs_one_only_when_the_arms_move(item_rigs):
    assert changed(item_rigs, "top", "top002", motion_defs.smile()) == set()
    assert changed(item_rigs, "top", "top002", motion_defs.wave()) != set()


def test_face_changes_only_its_expressive_layers(item_rigs):
    names = changed(item_rigs, "faceexpression", "faceexpression001-01", motion_defs.smile())
    assert "mouth" in names
    assert "nose" not in names


def test_item_fragment_names_parent_bones_and_orders_layers(item_rigs):
    _, rig, canvas, owned = item_rigs("hair", "hair001")
    frag = static_of(rig, canvas, owned, "hair", "hair001")
    assert frag["layers"] and all("parent" not in l and "ind" not in l for l in frag["layers"])
    for layer in frag["layers"]:
        name = layer["parentBone"]
        while name:  # the whole chain is defined
            assert name in frag["bones"]
            name = frag["bones"][name]["parent"]
    orders = [m["order"] for m in frag["meta"]["layers"]]
    assert orders == sorted(orders)
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -q`
Expected: FAIL — `AttributeError: module 'catalog_rig' has no attribute 'item_rig'`

- [ ] **Step 3: `catalog_rig.item_rig` 분리**

`pipeline/catalog_rig.py`의 `rig_item` 앞부분을 새 함수로 뺀다(이번 태스크에서는 `rig_item`이 이 함수를 쓰게만 바꾸고 동작은 그대로 둔다):
```python
def item_rig(catalog, slot, item, head_box):
    """The item rigged in its scene: (scene, rig, canvas, owned {part name: (layerKey, band)})."""
    scene_path = item_scene(catalog, slot, item, head_box)
    scene = json.loads(scene_path.read_text())
    rig, canvas = build_rig(scene_path)
    owned = owned_parts(rig, slot, item)
    for name, (layer_key, band) in list(owned.items()):
        if band is None:
            owned[name] = (layer_key, catalog.bands.get(layer_key, 0))
    return scene, rig, canvas, owned
```
그리고 `rig_item`의 첫 7줄(`scene_path = ...`부터 `owned[name] = ...`까지)을 아래 한 줄로 바꾼다:
```python
    scene, rig, canvas, owned = item_rig(catalog, slot, item, head_box)
```

- [ ] **Step 4: `pipeline/fragments.py`에 2부 추가**

```python
# ---------------------------------------------------------------- which layers a motion changes
def animated_bones(motion):
    """Bones whose transform changes during the motion."""
    return {name for name, bm in motion.bones.items()
            if any(t is not None and not t.is_constant() for t in (bm.translate, bm.rotate, bm.scale))}


def _skin_moves(rig, part, skin, animated):
    """Does the motion bend the skinned part (move a weighted bone relative to the skin's base)?"""
    base_chain = {b.name for b in rig.chain(skin.base)}
    movers = animated - base_chain
    if not movers:
        return False
    offset = np.array([part["x"], part["y"]])
    for path in load_svg_paths(ROOT / part["svg"]):
        subs = [bezier_points(b) + offset for b in path["subpaths"]]
        vertices = np.concatenate([s[:, 0] for s in subs])
        points = np.concatenate([s.reshape(-1, 2) for s in subs])  # vertices + handles
        weights = skin.weight_fn(points, **skin.context_for(vertices))
        for bone, w in weights.items():
            if np.max(w) > 1e-6 and movers & {b.name for b in rig.chain(bone)}:
                return True
    return False


def _static_fills(items, out):
    for it in items:
        if it.get("ty") == "gr":
            _static_fills(it["it"], out)
        elif it.get("ty") == "fl" and not it["c"].get("a"):
            out.append(it["c"]["k"][:3])
    return out


def needs_motion(rig, part, motion, static_layer):
    """Does the motion change this part beyond moving it with its bone?
    static_layer: the part's layer in the static fragment (None: hidden at rest)."""
    name = part["name"]
    if name in motion.opacity:
        return True
    if motion.morphs.get(name) or motion.morphs.get(rig.morph_follow.get(name)):
        return True
    skin = rig.skins.get(name)
    if skin and _skin_moves(rig, part, skin, animated_bones(motion)):
        return True
    if static_layer is not None:  # export_lottie.apply_tints recolors fills of the role's color
        fills = _static_fills(static_layer.get("shapes", []), [])
        for role, (_, track) in motion.tints.items():
            source = rig.color_roles.get(role)
            if source is None or track.is_constant():
                continue
            rgb = hex_rgb(source)
            if any(all(abs(a - b) < 1e-3 for a, b in zip(f, rgb)) for f in fills):
                return True
    return False


def motion_layers(rig, motion, owned, static_frag):
    """Names of the owned layers the motion changes."""
    static_by_name = {l["nm"]: l for l in static_frag["layers"]}
    parts = {p["name"]: p for p in rig.parts}
    return {n for n in owned if needs_motion(rig, parts[n], motion, static_by_name.get(n))}


# ---------------------------------------------------------------- item fragments
def item_fragment(rig, lottie, owned, meta):
    """The owned shape layers of an export, each naming its parent bone, with the
    definitions of those bones (whole chains) and each layer's rig order."""
    bone_names = list(rig.bones)
    order = {p["name"]: i for i, p in enumerate(rig.parts)}
    layers, bones, layers_meta = [], {}, []
    for layer in lottie["layers"]:
        if layer["ty"] != 4 or layer["nm"] not in owned:
            continue
        layer = dict(layer)
        del layer["ind"]
        parent = bone_names[layer.pop("parent") - BONE_IND_BASE]
        layer["parentBone"] = parent
        layers.append(layer)
        name = parent
        while name and name not in bones:
            bone = rig.bones[name]
            bones[name] = {"pivot": [float(bone.pivot[0]), float(bone.pivot[1])], "parent": bone.parent}
            name = bone.parent
        layer_key, band = owned[layer["nm"]]
        layers_meta.append({"nm": layer["nm"], "layerKey": layer_key, "band": band, "order": order[layer["nm"]]})
    return {"meta": {**meta, "layers": layers_meta}, "bones": bones, "layers": layers}
```

- [ ] **Step 5: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -q`
Expected: 8 passed

- [ ] **Step 6: 커밋**

```bash
git add pipeline/fragments.py pipeline/catalog_rig.py tests/conftest.py tests/test_fragments.py
git commit -m "Decide per layer whether a motion changes it; build item fragments with named bones

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 3: 눈 가림 판정과 흐림 키프레임

**Files:**
- Modify: `pipeline/catalog_rig.py` (상수·함수 추가), `pipeline/fragments.py` (3부 추가), `catalog/fixes.json`
- Create: `tests/test_eye_cover.py`
- Test: `tests/test_fragments.py`

**Interfaces:**
- Consumes: Task 2의 `catalog_rig.item_rig`, `item_rigs` fixture
- Produces:
  - `catalog_rig.EYE_COVER_SLOT = "faceitem"`
  - `catalog_rig.eye_cover_ratio(scene: dict, slot: str, item: str) -> float`
  - `catalog_rig.covers_eyes(scene: dict, slot: str, item: str) -> bool`
  - `fragments.eye_cover_opacity(face_span, frames: int, fade: dict = EYE_COVER_FADE) -> dict | None` (Lottie 불투명도 속성)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_eye_cover.py`:
```python
import json

import catalog_rig

EXPECTED = {f"faceitem{n:03d}" for n in (4, 5, 12, 15, 16, 17, 18, 19)}


def test_eye_covering_face_items(catalog, item_rigs):
    items = [i["id"] for i in json.loads((catalog_rig.ROOT / "catalog" / "catalog.json").read_text())
             ["slots"]["faceitem"]["items"]]
    got = {item for item in items if catalog_rig.covers_eyes(item_rigs("faceitem", item)[0], "faceitem", item)}
    assert got == EXPECTED
```

`tests/test_fragments.py`에 추가:
```python
def opacity_keys(prop):
    return [(k["t"], k["s"][0]) for k in prop["k"]]


def test_eye_cover_fade():
    assert fragments.eye_cover_opacity(None, 90) is None
    assert fragments.eye_cover_opacity((0, 90), 90) == {"a": 0, "k": 20}
    assert opacity_keys(fragments.eye_cover_opacity((8, 50), 60)) == [
        (0, 100), (2, 100), (8, 20), (50, 20), (56, 100), (60, 100)]
    # a span starting within the fade: it fades from frame 0
    assert opacity_keys(fragments.eye_cover_opacity((4, 46), 60)) == [
        (0, 100), (4, 20), (46, 20), (52, 100), (60, 100)]
    # a span ending within the fade at the end: back to 100 by the last frame
    assert opacity_keys(fragments.eye_cover_opacity((6, 84), 90)) == [
        (0, 100), (6, 20), (84, 20), (90, 100)]
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py::test_eye_cover_fade tests/test_eye_cover.py -q`
Expected: FAIL — `eye_cover_opacity`, `covers_eyes` 없음

- [ ] **Step 3: `fragments.eye_cover_opacity` 추가**

`pipeline/fragments.py` 끝에:
```python
# ---------------------------------------------------------------- eye-covering items
def eye_cover_opacity(face_span, frames, fade=EYE_COVER_FADE):
    """Opacity of an eye-covering item's layers: dimmed while the expression is on,
    so the eyes show. None: the motion has no expression (idle)."""
    if not face_span:
        return None
    on, off = face_span
    low, n = fade["opacity"], fade["frames"]
    if on <= 0 and off >= frames:
        return static(low)
    keys = []
    for t, v in [(0, 100), (max(0, on - n), 100), (on, low), (off, low), (min(frames, off + n), 100), (frames, 100)]:
        if keys and keys[-1][0] == t:
            keys[-1] = (t, v)  # a later key at the same frame wins
        else:
            keys.append((t, v))
    out = []
    for i, (t, v) in enumerate(keys):
        k = {"t": t, "s": [v]}
        if i < len(keys) - 1:
            k["o"], k["i"] = {"x": [0], "y": [0]}, {"x": [1], "y": [1]}
        out.append(k)
    return {"a": 1, "k": out}
```

확인: `(6, 84), 90` → 키 `(0,100),(0,100)→합침,(6,20),(84,20),(90,100),(90,100)→합침` = `[(0,100),(6,20),(84,20),(90,100)]`. `(4, 46), 60` → `(0,100)` 두 번이 합쳐져 `[(0,100),(4,20),(46,20),(52,100),(60,100)]`.

- [ ] **Step 4: `catalog_rig`에 눈 가림 판정 추가**

`pipeline/catalog_rig.py` 상단 import에 `import numpy as np`와 `from raster import part_mask`, `from catalog_model import FIXES`(이미 있으면 생략)를 두고, 상수 영역에 추가:
```python
EYE_COVER_SLOT = "faceitem"
EYE_COVER_OPAQUE, EYE_COVER_RATIO = 0.8, 0.5  # opacity counted as covering; share of the eyes covered
```

`owned_parts` 아래에 추가:
```python
def eye_cover_ratio(scene, slot, item):
    """Share of the sample face's eyes covered by the item's opaque pixels (tinted lenses do not count)."""
    canvas = scene["canvas"]
    eye_mask = part_mask(next(p for p in scene["parts"] if p["name"] == "eye"), canvas)
    cover = np.zeros_like(eye_mask)
    for part in scene["parts"]:
        if part.get("slot") == slot and part.get("item") == item:
            cover |= part_mask(part, canvas, threshold=EYE_COVER_OPAQUE)
    return float((eye_mask & cover).sum() / eye_mask.sum())


def covers_eyes(scene, slot, item):
    """Does the face item hide the eyes? catalog/fixes.json "coversEyes" overrides the measure."""
    overrides = json.loads(FIXES.read_text()).get("coversEyes", {}) if FIXES.exists() else {}
    if item in overrides:
        return bool(overrides[item])
    return eye_cover_ratio(scene, slot, item) >= EYE_COVER_RATIO
```

- [ ] **Step 5: `catalog/fixes.json`에 수동 지정 추가**

최상위 객체에 `"fixes"`와 나란히 추가:
```json
 "coversEyes": {
  "_comment": "Eye-covering face items the measure in catalog_rig.covers_eyes gets wrong: true = dim during expressions.",
  "faceitem015": true,
  "faceitem018": true
 },
```
`covers_eyes`는 `item in overrides`로만 보므로 `_comment` 키는 영향이 없다.

- [ ] **Step 6: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py tests/test_eye_cover.py -q`
Expected: 모두 통과 (눈 가림 테스트는 faceitem 21개 장면을 만들어 1분 안팎 걸림)

- [ ] **Step 7: 커밋**

```bash
git add pipeline/fragments.py pipeline/catalog_rig.py catalog/fixes.json tests/test_fragments.py tests/test_eye_cover.py
git commit -m "Detect eye-covering face items; dim-over-the-expression opacity keys

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 4: 저장소 형식 4 — manifest, 트랙, static, 모션 조각, 삭제

**Files:**
- Modify: `pipeline/catalog_rig.py` (docstring, 경로 함수, `store_info`, `load_manifest`, `generate`, `rig_item`, `delete`, 새 helper)
- Create: `tests/test_store.py`

**Interfaces:**
- Consumes: Task 1~3의 함수들
- Produces:
  - `catalog_rig.FORMAT = 4`
  - `catalog_rig.tracks_path(motion: str) -> Path`, `static_path(slot, item) -> Path`, `fragment_path(slot, item, motion) -> Path`(기존 유지)
  - `catalog_rig.store_info(motions=None) -> dict` (`format`, `canvas`, `motions{fps,frames,label,motionHash,faceSpan}`, `effectBands`, `supportedFace`, `eyeCoverFade`)
  - `catalog_rig.load_manifest() -> dict` (형식 3 이하면 `{"format": 4, "items": {}, "previousFormat": n}`)
  - `catalog_rig.is_current(manifest, key: str, motion: str) -> bool`
  - `catalog_rig.ready_motions(manifest, key: str) -> list[str]`
  - `catalog_rig.write_tracks(motions: dict) -> None`
  - `catalog_rig.generate(items, motion_names=None, force=False, progress=None, catalog=None) -> (manifest, failures)` (시그니처 유지)
  - `catalog_rig.delete(items, motion_names, progress=None) -> int` (시그니처 유지)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_store.py`:
```python
import json

import pytest

import catalog_rig
import motions as motion_defs


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(catalog_rig, "RIGGED", tmp_path / "rigged")
    return tmp_path / "rigged"


def entry(key):
    return catalog_rig.load_manifest()["items"][key]


def test_hair_gets_a_static_fragment_and_no_motion_files(store, catalog):
    catalog_rig.generate([("hair", "hair001")], ["smile", "wave"], catalog=catalog)
    assert (store / "hair" / "hair001" / "static.json").exists()
    assert not (store / "hair" / "hair001" / "smile.json").exists()
    e = entry("hair/hair001")
    assert e["motions"]["smile"]["own"] is False and e["motions"]["wave"]["own"] is False
    assert (store / "_tracks" / "smile.json").exists()
    assert set(catalog_rig.ready_motions(catalog_rig.load_manifest(), "hair/hair001")) == {"smile", "wave"}


def test_top_gets_a_motion_file_only_where_the_arms_move(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    e = entry("top/top002")
    assert e["motions"]["smile"]["own"] is False
    assert e["motions"]["wave"]["own"] is True
    assert (store / "top" / "top002" / "wave.json").exists()


def test_a_changed_motion_makes_only_that_motion_stale(store, catalog, monkeypatch):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    before = entry("top/top002")

    def edited_wave(fps=30, frames=60):
        m = motion_defs.wave(fps, frames)
        m.bones["head"].rotate.keys[1] = (m.bones["head"].rotate.keys[1][0], -9.0)
        return m
    real = catalog_rig.all_motions
    monkeypatch.setattr(catalog_rig, "all_motions", lambda: {**real(), "wave": edited_wave()})

    manifest = catalog_rig.load_manifest()
    manifest.update(catalog_rig.store_info())
    assert catalog_rig.is_current(manifest, "top/top002", "smile")
    assert not catalog_rig.is_current(manifest, "top/top002", "wave")

    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    after = entry("top/top002")
    assert after["static"] == before["static"]
    assert after["motions"]["smile"] == before["motions"]["smile"]
    assert after["motions"]["wave"]["motionHash"] != before["motions"]["wave"]["motionHash"]


def test_delete_removes_the_item_when_no_motion_is_left(store, catalog):
    catalog_rig.generate([("top", "top002")], ["smile", "wave"], catalog=catalog)
    catalog_rig.delete([("top", "top002")], ["smile", "wave"])
    assert "top/top002" not in catalog_rig.load_manifest()["items"]
    assert not (store / "top" / "top002").exists()


def test_an_old_store_is_reset(store, catalog):
    (store / "hair" / "hair001").mkdir(parents=True)
    (store / "hair" / "hair001" / "idle.json").write_text("{}")
    (store / "manifest.json").write_text(json.dumps({"format": 3, "items": {"hair/hair001": {"motions": {"idle": "x"}}}}))
    manifest = catalog_rig.load_manifest()
    assert manifest["items"] == {} and manifest["previousFormat"] == 3
    catalog_rig.generate([("shoes", "shoes001")], ["idle"], catalog=catalog)
    assert not (store / "hair").exists()
    assert "previousFormat" not in catalog_rig.load_manifest()
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_store.py -q`
Expected: FAIL — `static.json`이 없음 등

- [ ] **Step 3: 모듈 docstring과 import 갱신**

`pipeline/catalog_rig.py` 맨 위 docstring의 저장소 설명(“bone chain they hang from”부터 “Without --force only missing motions are made.”까지)을 아래로 바꾼다:
```
Every avatar shares the base body and face, so an item can be rigged on its own
and stacked later. The store (manifest format 4):

  catalog/rigged/manifest.json                  motions (hash, face span), items (what each has)
  catalog/rigged/_tracks/<motion>.json          the motion's bone tracks, pivot-free: shared by all items
  catalog/rigged/<slot>/<item>/static.json      the item at rest: made once, whatever the motion
  catalog/rigged/<slot>/<item>/<motion>.json    only the layers the motion changes (none: no file)

A layer needs a motion fragment when the motion bends it (skinned outfit,
arms moving), morphs it (mouth, lids), fades it (effects) or tints its color
(fragments.needs_motion); anything else just follows its bone. Fragments name
their parent bones and carry those bones' pivots, so compose() builds each
item's bone layers from the tracks (see fragments.py).

An item is rigged in a scene of the base body + face, the sample face
(faceexpression001-01) and the item, so the rig and the generated effects
(tears, lids, marks, ...) come out the same in every item's scene. The
effects belong to the face expression item, except the "///" blush lines,
which hang on the cheek blush item (facedeco). Each fragment layer carries its
layerKey and band (catalog layerBands; effects get a band that puts them where
the full-avatar pipeline draws them), so compose() can stack any combination.
Face items that hide the eyes (covers_eyes) are dimmed during expressions.

A motion fragment is current while its motionHash matches the motion's; a
changed motion makes only its own fragments stale. --force remakes everything
requested (the static fragment too).
```

import 영역에 추가(없는 것만):
```python
import shutil

import numpy as np

import fragments
from catalog_model import FIXES, Catalog
from fragments import EYE_COVER_FADE, REST, compose_layers, eye_cover_opacity, item_fragment, motion_hash, \
    motion_layers, motion_tracks
from raster import part_mask
```
(`compose_layers`는 Task 5에서 만든다. 이 태스크에서는 import 줄에서 `compose_layers`를 빼 두고 Task 5에서 넣는다.)

- [ ] **Step 4: 경로·manifest·트랙 함수 교체**

`FORMAT = 4`를 상수 영역에 넣고, `store_info`, `fragment_path`, `load_manifest`, `save_manifest`, `missing_motions`를 아래로 교체한다(`missing_motions`는 삭제):
```python
FORMAT = 4


def store_info(motions=None):
    """What the viewer needs to list and stack motions (also before anything is rigged)."""
    motions = motions or all_motions()
    labels = motion_labels()
    return {"format": FORMAT, "canvas": list(CANVAS),
            "motions": {m.name: {"fps": m.fps, "frames": m.frames, "label": list(labels.get(m.name, ("", m.name))),
                                 "motionHash": motion_hash(m),
                                 "faceSpan": list(m.face_span) if m.face_span else None}
                        for m in motions.values()},
            "effectBands": EFFECT_BANDS, "supportedFace": SUPPORTED_FACE_PREFIX, "eyeCoverFade": EYE_COVER_FADE}


# ---------------------------------------------------------------- store
def tracks_path(motion):
    return RIGGED / "_tracks" / f"{motion}.json"


def static_path(slot, item):
    return RIGGED / slot / item / "static.json"


def fragment_path(slot, item, motion):
    return RIGGED / slot / item / f"{motion}.json"


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":")))


def load_manifest():
    """The store's manifest. A store of an older format reads as empty ("previousFormat" says
    which); generate() clears it."""
    path = RIGGED / "manifest.json"
    manifest = json.loads(path.read_text()) if path.exists() else {"format": FORMAT, "items": {}}
    if manifest.get("format", 1) < FORMAT:
        return {"format": FORMAT, "items": {}, "previousFormat": manifest.get("format", 1)}
    manifest.setdefault("items", {})
    return manifest


def save_manifest(manifest):
    RIGGED.mkdir(parents=True, exist_ok=True)
    tmp = RIGGED / "manifest.json.tmp"
    tmp.write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    tmp.replace(RIGGED / "manifest.json")


def clear_store():
    """Remove everything but the manifest (an older store's files)."""
    for child in RIGGED.iterdir() if RIGGED.exists() else []:
        if child.is_dir():
            shutil.rmtree(child)


def is_current(manifest, key, motion):
    """Does the item have the motion, made from the motion as it is now?"""
    entry = manifest.get("items", {}).get(key) or {}
    done = (entry.get("motions") or {}).get(motion)
    want = (manifest.get("motions") or {}).get(motion, {}).get("motionHash")
    return bool(entry.get("static")) and done is not None and want is not None and done.get("motionHash") == want


def ready_motions(manifest, key):
    return [m for m in manifest.get("motions", {}) if is_current(manifest, key, m)]


def write_tracks(motions):
    """_tracks/<motion>.json for every motion whose file is missing or was made from another version."""
    for motion in motions.values():
        path, h = tracks_path(motion.name), motion_hash(motion)
        if path.exists() and json.loads(path.read_text()).get("motionHash") == h:
            continue
        write_json(path, {**motion_tracks(motion), "motionHash": h})
```

- [ ] **Step 5: `rig_item` 교체**

```python
def rig_item(catalog, slot, item, need_static, motions, head_box):
    """Write the item's static fragment (need_static) and its fragments for the motions.
    Returns (notes, roles, covers_eyes or None, {motion: has its own fragment})."""
    scene, rig, canvas, owned = item_rig(catalog, slot, item, head_box)
    notes = [f"{k}: {', '.join(v)} ignored" for k, v in scene.get("notes", {}).items()
             if k.startswith(f"{slot}/{item}/") or (slot == "base" and k.startswith("base/"))]
    roles = {p["name"]: f"{rig.report.get(p['name'], {}).get('role')}/{rig.report.get(p['name'], {}).get('bone')}"
             for p in rig.parts if p["name"] in owned}
    meta = {"slot": slot, "item": item}
    if need_static:
        static_frag = item_fragment(rig, export_lottie(rig, REST, canvas, BAKE_STEP, only=set(owned)), owned,
                                    {**meta, "motion": "static"})
        write_json(static_path(slot, item), static_frag)
    else:
        static_frag = json.loads(static_path(slot, item).read_text())
    covers = covers_eyes(scene, slot, item) if need_static and slot == EYE_COVER_SLOT else None
    own = {}
    for motion in motions:
        names = motion_layers(rig, motion, owned, static_frag)
        path = fragment_path(slot, item, motion.name)
        if names:
            lottie = export_lottie(rig, motion, canvas, BAKE_STEP, only=names)
            write_json(path, item_fragment(rig, lottie, owned, {**meta, "motion": motion.name}))
        elif path.exists():
            path.unlink()
        own[motion.name] = bool(names)
    return notes, roles, covers, own
```
기존 `fragment()` 함수는 삭제한다(테스트의 `legacy_compose.py`가 자기 사본을 가진다).

- [ ] **Step 6: `generate` 교체**

```python
def generate(items, motion_names=None, force=False, progress=None, catalog=None):
    """Rig items [(slot, item)] for the motions; updates the shared manifest.
    Makes an item's static fragment when it has none (or force), and the motion
    fragments that are missing or stale (or all requested, with force).
    progress(done, total, message) is called as work advances."""
    catalog = catalog or Catalog()
    motions = all_motions()
    names = motion_names or list(motions)
    manifest = load_manifest()
    if manifest.pop("previousFormat", None) is not None:
        clear_store()
    manifest.update({"catalogVersion": catalog.version, **store_info(motions)})
    write_tracks(motions)
    todo = []
    for slot, item in dict.fromkeys(items):
        key = f"{slot}/{item}"
        entry = manifest["items"].get(key, {})
        need_static = force or not entry.get("static") or "error" in entry
        stale = [m for m in names if force or need_static or not is_current(manifest, key, m)]
        if need_static or stale:
            todo.append((slot, item, need_static, stale))
    report = progress or (lambda done, total, msg: None)
    report(0, len(todo), f"{len(items)} items, {len(todo)} to rig")
    if not todo:
        save_manifest(manifest)
        return manifest, []
    head_box = reference_head_box(catalog)
    failures = []
    for n, (slot, item, need_static, stale) in enumerate(todo, 1):
        started, key = time.time(), f"{slot}/{item}"
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        prev = manifest["items"].get(key, {})
        try:
            if slot == FACE_SLOT and not item.startswith(SUPPORTED_FACE_PREFIX):
                raise ValueError("only faceexpression001-* faces are supported for now")
            notes, roles, covers, own = rig_item(catalog, slot, item, need_static, [motions[m] for m in stale],
                                                 head_box)
            done = {} if need_static else dict(prev.get("motions", {}))  # a new static fragment: old ones are void
            done.update({m: {"at": now, "own": own[m], "motionHash": manifest["motions"][m]["motionHash"]}
                         for m in stale})
            entry = {"static": now if need_static else prev["static"], "motions": dict(sorted(done.items())),
                     "notes": notes, "roles": roles}
            if slot == EYE_COVER_SLOT:
                entry["coversEyes"] = covers if need_static else prev.get("coversEyes", False)
            manifest["items"][key] = entry
            save_manifest(manifest)
            report(n, len(todo), f"{key} · 모션 {len(stale)}개 ({time.time() - started:.1f}s)")
        except Exception as e:  # noqa: BLE001 - one bad item must not stop the rest
            failures.append((slot, item, str(e)))
            manifest["items"][key] = {**prev, "motions": prev.get("motions", {}), "error": str(e)}
            save_manifest(manifest)
            report(n, len(todo), f"{key} failed: {e}")
    return manifest, failures
```

- [ ] **Step 7: `delete` 교체**

```python
def delete(items, motion_names, progress=None):
    """Remove the items' fragments of the motions from the shared store (other sets
    wearing the same items lose them too); an item left without motions loses its
    static fragment and entry."""
    manifest = load_manifest()
    report = progress or (lambda done, total, msg: None)
    items = list(dict.fromkeys(items))
    report(0, len(items), f"{len(items)} items, {len(motion_names)} motions to delete")
    removed = 0
    for n, (slot, item) in enumerate(items, 1):
        for name in motion_names:
            path = fragment_path(slot, item, name)
            if path.exists():
                path.unlink()
                removed += 1
        key = f"{slot}/{item}"
        entry = manifest.get("items", {}).get(key)
        if entry:
            entry["motions"] = {m: v for m, v in entry.get("motions", {}).items() if m not in motion_names}
            if not entry["motions"]:
                del manifest["items"][key]
                if static_path(slot, item).exists():
                    static_path(slot, item).unlink()
        folder = RIGGED / slot / item
        if folder.exists() and not any(folder.iterdir()):
            folder.rmdir()
        slot_dir = RIGGED / slot
        if slot_dir.exists() and not any(slot_dir.iterdir()):
            slot_dir.rmdir()
        save_manifest(manifest)
        report(n, len(items), key)
    return removed
```

- [ ] **Step 8: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_store.py tests/test_fragments.py -q`
Expected: 모두 통과

- [ ] **Step 9: 커밋**

```bash
git add pipeline/catalog_rig.py tests/test_store.py
git commit -m "Store format 4: shared motion tracks, static item fragments, motion fragments only where needed

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 5: Python 조립(`compose`)과 지금 방식과의 동등성

**Files:**
- Modify: `pipeline/fragments.py` (4부: `compose_layers`), `pipeline/catalog_rig.py` (`compose` 교체, import에 `compose_layers`)
- Create: `tests/legacy_compose.py`, `tests/test_equivalence.py`
- Test: `tests/test_fragments.py`

**Interfaces:**
- Consumes: Task 4의 저장소 함수, `item_rigs` fixture
- Produces:
  - `fragments.compose_layers(tracks: dict, items: list[dict], fade: dict | None) -> (parts: list[layer], bones: list[layer])`. `items`의 원소: `{"slot", "item", "static": frag, "motion": frag | None, "visible": set[str], "effects": bool, "coversEyes": bool}`
  - `catalog_rig.compose(catalog, selection, motion_name, manifest=None, fade=True) -> (lottie | None, missing: list[str])`

- [ ] **Step 1: 지금 방식의 조립을 테스트 쪽에 복사**

`tests/legacy_compose.py` — 지금 `catalog_rig.fragment()`와 `catalog_rig.compose()`의 동작을 그대로 옮긴다(저장 없이 메모리에서):
```python
"""The store before format 4, kept as the reference the new stacking must match:
every item exported whole for the motion, each fragment with its own bone chain."""
import json

import catalog_rig
from export_lottie import export_lottie


def fragment(lottie, owned):
    by_ind = {l["ind"]: l for l in lottie["layers"]}
    keep, bones = [], {}
    for layer in lottie["layers"]:
        if layer["ty"] == 4 and layer["nm"] in owned:
            keep.append(layer)
            parent = layer.get("parent")
            while parent is not None and parent not in bones:
                bones[parent] = by_ind[parent]
                parent = by_ind[parent].get("parent")
    meta = [{"nm": l["nm"], "layerKey": owned[l["nm"]][0], "band": owned[l["nm"]][1]} for l in keep]
    return {**{k: lottie[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")},
            "layers": keep + list(bones.values()), "meta": {"layers": meta}}


def legacy_compose(catalog, selection, motion, item_rigs):
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(catalog_rig.FACE_SLOT, selection)
    stack, next_ind, frame = [], 1, None
    for slot, item in catalog.selected_items(selection):
        _, rig, canvas, owned = item_rigs(slot, item)
        frag = fragment(export_lottie(rig, motion, canvas, catalog_rig.BAKE_STEP, only=set(owned)), owned)
        frame = frame or frag
        remap = {}
        for layer in frag["layers"]:
            remap[layer["ind"]] = next_ind
            next_ind += 1
        meta = {m["nm"]: m for m in frag["meta"]["layers"]}
        for layer in frag["layers"]:
            layer = json.loads(json.dumps(layer))
            layer["ind"] = remap[layer["ind"]]
            if "parent" in layer:
                layer["parent"] = remap[layer["parent"]]
            m = meta.get(layer["nm"]) if layer["ty"] == 4 else None
            if m and m["layerKey"] != "effect" and m["layerKey"] not in visible.get((slot, item), set()):
                continue
            if m and m["layerKey"] == "effect" and slot == catalog_rig.FACE_SLOT and item != face:
                continue
            stack.append((m["band"] if m else -1, len(stack), layer))
    colors = catalog.colors(selection)
    parts = sorted((s for s in stack if s[0] >= 0), key=lambda s: (-s[0], s[1]))
    bones = [s[2] for s in stack if s[0] < 0]
    for _, _, layer in parts:
        catalog_rig.recolor_shapes(layer.get("shapes", []), colors)
    return {**{k: frame[k] for k in ("v", "fr", "ip", "op", "w", "h", "ddd")}, "nm": motion.name,
            "assets": [], "layers": [p[2] for p in parts] + bones}
```

- [ ] **Step 2: 실패하는 동등성 테스트 작성**

`tests/test_equivalence.py`:
```python
import json

import numpy as np
import pytest
from rlottie_python import LottieAnimation

import catalog_rig
from catalog_scene import REFERENCE_SELECTION
from legacy_compose import legacy_compose

SELECTIONS = {
    # glasses (tinted), halo (own pivot bone), cap over hair, outfit set
    "reference": REFERENCE_SELECTION,
    # skinned top/bottom, props in both hands, eye-covering sunglasses, cheek blush ("///")
    "outfit": {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top002",
               "bottom": "bottom001", "shoes": "shoes001", "socks": "socks004", "bddeco": "item002",
               "faceitem": "faceitem005", "facedeco": "facedeco001"},
}
MOTIONS = list(catalog_rig.all_motions())


@pytest.fixture(scope="module")
def store(tmp_path_factory, catalog):
    path = tmp_path_factory.mktemp("rigged")
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = path
    items = []
    for selection in SELECTIONS.values():
        items += catalog.selected_items(selection)
    _, failures = catalog_rig.generate(items, catalog=catalog)
    assert not failures
    yield path
    catalog_rig.RIGGED = old


def render(lottie, frames, path):
    path.write_text(json.dumps(lottie))
    anim = LottieAnimation.from_file(str(path))
    return [np.asarray(anim.render_pillow_frame(frame_num=f).convert("RGBA"), dtype=np.int16) for f in frames]


@pytest.mark.parametrize("motion_name", MOTIONS)
@pytest.mark.parametrize("set_name", list(SELECTIONS))
def test_stacked_store_matches_whole_exports(store, catalog, item_rigs, tmp_path, set_name, motion_name):
    motion = catalog_rig.all_motions()[motion_name]
    selection = SELECTIONS[set_name]
    new, missing = catalog_rig.compose(catalog, selection, motion_name, fade=False)
    assert not missing
    old = legacy_compose(catalog, selection, motion, item_rigs)
    frames = motion.check_frames or [0, motion.frames // 2]
    for f, a, b in zip(frames, render(new, frames, tmp_path / "new.json"), render(old, frames, tmp_path / "old.json")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001, (set_name, motion_name, f, int(diff.max()))
```

`tests/test_fragments.py`에 흐림이 붙는지 보는 테스트 추가:
```python
def test_compose_dims_only_eye_covering_items():
    tracks = {"fr": 30, "op": 60, "bones": {}}
    frag = {"meta": {"layers": [{"nm": "a", "layerKey": "faceitem", "band": 810, "order": 0}]},
            "bones": {"head": {"pivot": [0, 0], "parent": None}},
            "layers": [{"ty": 4, "nm": "a", "parentBone": "head", "ks": {"o": {"a": 0, "k": 100}}, "shapes": []}]}
    fade = fragments.eye_cover_opacity((8, 50), 60)
    item = {"slot": "faceitem", "item": "x", "static": frag, "motion": None, "visible": {"faceitem"},
            "effects": True}
    dimmed, _ = fragments.compose_layers(tracks, [{**item, "coversEyes": True}], fade)
    plain, _ = fragments.compose_layers(tracks, [{**item, "coversEyes": False}], fade)
    assert dimmed[0]["ks"]["o"] == fade
    assert plain[0]["ks"]["o"] == {"a": 0, "k": 100}
```

- [ ] **Step 3: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py::test_compose_dims_only_eye_covering_items "tests/test_equivalence.py::test_stacked_store_matches_whole_exports[reference-idle]" -q`
Expected: FAIL — `compose_layers` 없음

- [ ] **Step 4: `fragments.compose_layers` 추가**

`pipeline/fragments.py` 끝에:
```python
# ---------------------------------------------------------------- stacking
def compose_layers(tracks, items, fade=None):
    """Stack items into Lottie layers: shape layers front to back, then bone layers.
    items: [{"slot", "item", "static": fragment, "motion": fragment or None,
             "visible": layerKeys the catalog shows, "effects": show effect layers,
             "coversEyes": dim with `fade`}]. A motion fragment's layers replace the
    static ones of the same name; each item gets its own bone layers."""
    next_ind, stack, bones_out = 1, [], []
    for it in items:
        layers, meta, bone_defs = {}, {}, {}
        for frag in (it["static"], it["motion"]):
            if frag is None:
                continue
            bone_defs.update(frag["bones"])
            meta.update({m["nm"]: m for m in frag["meta"]["layers"]})
            layers.update({l["nm"]: l for l in frag["layers"]})
        bone_ind = {}
        for name in bone_defs:
            bone_ind[name] = next_ind
            next_ind += 1
        for name, d in bone_defs.items():
            parent = bone_ind[d["parent"]] if d["parent"] else None
            bones_out.append(bone_layer(name, d["pivot"], bone_ind[name], parent, tracks))
        for nm in sorted(layers, key=lambda n: meta[n]["order"]):
            m = meta[nm]
            if m["layerKey"] == "effect" and not it["effects"]:
                continue
            if m["layerKey"] != "effect" and m["layerKey"] not in it["visible"]:
                continue  # hidden by the catalog's visibility rules (e.g. hair under a cap)
            layer = json.loads(json.dumps(layers[nm]))
            layer["ind"] = next_ind
            next_ind += 1
            layer["parent"] = bone_ind[layer.pop("parentBone")]
            layer["ip"], layer["op"] = 0, tracks["op"]
            if fade is not None and it.get("coversEyes"):
                layer["ks"]["o"] = json.loads(json.dumps(fade))
            stack.append((m["band"], len(stack), layer))
    parts = [s[2] for s in sorted(stack, key=lambda s: (-s[0], s[1]))]
    return parts, bones_out
```

- [ ] **Step 5: `catalog_rig.compose` 교체**

import 줄에 `compose_layers`를 넣고, `compose`를 교체한다:
```python
def compose(catalog, selection, motion_name, manifest=None, fade=True):
    """Stack the stored pieces of a selection into one Lottie (the viewer does the same in JS).
    fade: dim eye-covering face items over the motion's face span.
    Returns (lottie or None, missing: items not current for the motion, or "_tracks/<motion>")."""
    manifest = manifest or load_manifest()
    path = tracks_path(motion_name)
    if not path.exists():
        return None, [f"_tracks/{motion_name}"]
    tracks = json.loads(path.read_text())
    visible = {}  # (slot, item) -> visible layerKeys
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face = catalog.selected(FACE_SLOT, selection)
    items, missing = [], []
    for slot, item in catalog.selected_items(selection):
        key = f"{slot}/{item}"
        if not is_current(manifest, key, motion_name):
            missing.append(key)
            continue
        entry = manifest["items"][key]
        own = entry["motions"][motion_name]["own"]
        items.append({"slot": slot, "item": item,
                      "static": json.loads(static_path(slot, item).read_text()),
                      "motion": json.loads(fragment_path(slot, item, motion_name).read_text()) if own else None,
                      "visible": visible.get((slot, item), set()),
                      "effects": slot != FACE_SLOT or item == face,
                      "coversEyes": bool(entry.get("coversEyes"))})
    if not items:
        return None, missing
    info = manifest.get("motions", {}).get(motion_name, {})
    fade_prop = eye_cover_opacity(info.get("faceSpan"), tracks["op"],
                                  manifest.get("eyeCoverFade", EYE_COVER_FADE)) if fade else None
    parts, bones = compose_layers(tracks, items, fade_prop)
    colors = catalog.colors(selection)
    for layer in parts:
        recolor_shapes(layer.get("shapes", []), colors)
    return {"v": "5.7.0", "fr": tracks["fr"], "ip": 0, "op": tracks["op"], "w": CANVAS[0], "h": CANVAS[1],
            "ddd": 0, "nm": motion_name, "assets": [], "layers": parts + bones}, missing
```

- [ ] **Step 6: 동등성 테스트 전체 실행**

Run: `.venv/bin/python -m pytest tests/test_fragments.py tests/test_equivalence.py -q`
Expected: 모두 통과 (조합 2개 × 모션 18개 = 36개 + 단위 테스트)

실패하면: 실패한 모션에서 어떤 레이어가 달라졌는지 본다. 가장 흔한 원인은 `needs_motion`이 바뀌는 레이어를 놓친 경우다(예: 휘는 파트의 가중치 뼈 판정). `fragments.motion_layers`와 `export_lottie`의 해당 모션 결과를 레이어 이름별로 비교해 원인을 고친다. 허용 오차(`diff.max() <= 2`, 다른 픽셀 0.1% 미만)는 바꾸지 않는다.

- [ ] **Step 7: 커밋**

```bash
git add pipeline/fragments.py pipeline/catalog_rig.py tests/legacy_compose.py tests/test_equivalence.py tests/test_fragments.py
git commit -m "Stack shared tracks, static and motion fragments; match the whole-export results

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 6: 스튜디오 서버와 뷰어

**Files:**
- Modify: `tools/studio_server.py:144-151` (`/api/manifest`), `tools/studio_server.py:1-19` (docstring), `catalog/viewer.html:867-1016`, `catalog/viewer.html:1164`
- Create: `tests/viewer_compose.js`, `tests/test_viewer.py`

**Interfaces:**
- Consumes: Task 4·5의 `catalog_rig.load_manifest`, `store_info`, `ready_motions`, `compose`
- Produces:
  - `GET /api/manifest` 응답: 저장소 manifest + 현재 `store_info()` + 아이템마다 `"ready": [motion...]` + `"motionsNow"`
  - 뷰어 전역 `window.studioCompose(selection, motionName) -> Promise<{data, missing, background}>` (테스트용)

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/viewer_compose.js`:
```js
// Compose a motion in the studio viewer (catalog/viewer.html) and print the Lottie JSON.
// usage: node tests/viewer_compose.js <viewer url> <selection json> <motion>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection, motion] = process.argv.slice(2);
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.goto(url, { waitUntil: 'networkidle0' });
    await page.waitForFunction(() => typeof window.studioCompose === 'function');
    const out = await page.evaluate(async (sel, name) => {
      const r = await window.studioCompose(JSON.parse(sel), name);
      return JSON.stringify({ data: r.data, missing: r.missing });
    }, selection, motion);
    process.stdout.write(out);
  } finally {
    await browser.close();
  }
})();
```

`tests/test_viewer.py`:
```python
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import catalog_rig
from test_equivalence import SELECTIONS, store  # noqa: F401 - the generated store fixture

ROOT = Path(__file__).resolve().parent.parent
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")


@pytest.fixture(scope="module")
def server(store):  # noqa: F811
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env = {**os.environ, "AVATAR_RIGGED_DIR": str(store)}
    proc = subprocess.Popen([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.5)
    yield f"http://127.0.0.1:{port}/viewer.html"
    proc.terminate()


def lottie_web_frames(lottie, frames, out_dir):
    path = out_dir / "anim.json"
    path.write_text(json.dumps(lottie))
    subprocess.run(["node", str(ROOT / "tools" / "render_frames.js"), "lottie", str(path), str(out_dir),
                    ",".join(map(str, frames)), str(lottie["fr"])], check=True, capture_output=True)
    return [np.asarray(Image.open(out_dir / f"lottie_{f:03d}.png").convert("RGBA"), dtype=np.int16) for f in frames]


@pytest.mark.parametrize("motion_name", ["smile", "wave", "angry", "sulky"])
@pytest.mark.parametrize("set_name", list(SELECTIONS))
def test_viewer_stacks_like_python(server, catalog, tmp_path, set_name, motion_name):
    selection = SELECTIONS[set_name]
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), server, json.dumps(selection),
                          motion_name], check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, missing = catalog_rig.compose(catalog, selection, motion_name)
    assert missing == []
    frames = [0, 10, 30, 45]
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], frames, tmp_path / "v"),
                    lottie_web_frames(python, frames, tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001
```

- [ ] **Step 2: 테스트가 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "reference and smile"`
Expected: FAIL — `window.studioCompose`가 없어 타임아웃

- [ ] **Step 3: 서버의 `/api/manifest` 교체**

`tools/studio_server.py`의 `do_GET`에서:
```python
        if path == "/api/manifest":
            manifest = catalog_rig.load_manifest()
            manifest.update(catalog_rig.store_info())  # the motions as they are now: stale fragments show
            for key, entry in manifest["items"].items():
                entry["ready"] = catalog_rig.ready_motions(manifest, key)
            manifest["motionsNow"] = list(catalog_rig.all_motions())
            return self.send_json(manifest)
```
docstring의 API 설명 줄을 바꾼다:
```
  GET  /api/manifest          the rigged store (format 4): motions (hash, face span), items
                              (+ "ready": the motions each item has up to date) (+ "motionsNow")
```

- [ ] **Step 4: 뷰어 상태 계산과 로딩 교체**

`catalog/viewer.html`에서 모션 섹션 상단 주석(867~870행)을 교체:
```js
  // ---------------------------------------------------------------- 모션: the rigged store (tools/studio_server.py)
  // catalog/rigged holds per motion the bone tracks (_tracks/<motion>.json, pivot-free), per item
  // a static fragment and, per motion, only the layers that motion changes (pipeline/catalog_rig.py).
  // composeMotion mirrors fragments.compose_layers + catalog_rig.compose.
```
`let manifest = null, ...` 다음 줄의 `const fragCache = new Map();`를 `const jsonCache = new Map();`로 바꾸고, `refreshManifest`의 `fragCache.clear();`를 `jsonCache.clear();`로 바꾼다.

`itemMotions`, `itemStatus`, `loadFragment`를 교체(`loadFragment`는 삭제):
```js
  const itemReady = (slot, item) => new Set(manifest?.items?.[`${slot}/${item}`]?.ready || []);  // up-to-date motions
  function itemStatus(slot, item) {
    const e = manifest?.items?.[`${slot}/${item}`];
    if (!e) return "missing";
    if (e.error) return "error";
    const now = manifest.motionsNow || Object.keys(manifest.motions || {});
    const have = itemReady(slot, item);
    if (!now.some((m) => have.has(m))) return "missing";
    if (!now.every((m) => have.has(m))) return "partial";
    return "ok";
  }
  function loadJson(path, stamp) {  // a store file; stamp: when it was made (so a remade file is fetched again)
    const key = `${path}?t=${encodeURIComponent(stamp || "")}`;
    if (!jsonCache.has(key)) {
      jsonCache.set(key, fetch(`rigged/${key}`).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    }
    return jsonCache.get(key);
  }
```
`ready` 계산(997~999행)과 `motionHave`(1164행)에서 `name in itemMotions(x.slot, x.item)`을 `itemReady(x.slot, x.item).has(name)`으로 바꾼다.

- [ ] **Step 5: `composeMotion` 교체와 테스트용 전역**

`composeMotion` 함수 전체를 아래로 교체하고, 바로 뒤에 테스트용 전역 `window.studioCompose`를 둔다(아래 코드 끝부분):
```js
  function eyeCoverOpacity(span, frames, fade) {  // fragments.eye_cover_opacity
    if (!span) return null;
    const [on, off] = span, low = fade.opacity, n = fade.frames;
    if (on <= 0 && off >= frames) return { a: 0, k: low };
    const keys = [];
    for (const [t, v] of [[0, 100], [Math.max(0, on - n), 100], [on, low], [off, low],
                          [Math.min(frames, off + n), 100], [frames, 100]]) {
      if (keys.length && keys[keys.length - 1][0] === t) keys[keys.length - 1] = [t, v];
      else keys.push([t, v]);
    }
    return { a: 1, k: keys.map(([t, v], i) => (i < keys.length - 1
      ? { t, s: [v], o: { x: [0], y: [0] }, i: { x: [1], y: [1] } } : { t, s: [v] })) };
  }
  function withPivot(prop, px, py) {
    if (!prop.a) return { a: 0, k: [px + prop.k[0], py + prop.k[1], 0] };
    return { a: 1, k: prop.k.map((kf) => ({ ...kf, s: [px + kf.s[0], py + kf.s[1], 0] })) };
  }
  function boneLayer(name, def, ind, parentInd, tracks) {  // fragments.bone_layer
    const [px, py] = def.pivot, t = tracks.bones[name];
    const layer = { ddd: 0, ind, ty: 3, nm: `bone:${name}`, sr: 1,
      ks: { o: { a: 0, k: 100 }, r: t ? t.r : { a: 0, k: 0 }, p: t ? withPivot(t.t, px, py) : { a: 0, k: [px, py, 0] },
            a: { a: 0, k: [px, py, 0] }, s: t ? t.s : { a: 0, k: [100, 100, 100] } },
      ao: 0, ip: 0, op: tracks.op, st: 0, bm: 0 };
    if (parentInd != null) layer.parent = parentInd;
    return layer;
  }
  async function composeMotion(sel, motionName) {
    const r = resolveAvatar(sel);
    const visible = new Map();  // "slot/item" -> visible layerKeys
    for (const p of r.parts) {
      const k = `${p.slotKey}/${p.itemId}`;
      if (!visible.has(k)) visible.set(k, new Set());
      visible.get(k).add(p.layerKey);
    }
    const items = selectedItems(sel);
    const info = manifest?.motions?.[motionName];
    const tracks = info ? await loadJson(`_tracks/${motionName}.json`, info.motionHash) : null;
    if (!tracks) return { data: null, missing: [`_tracks/${motionName}`], background: r.background };
    const loaded = await Promise.all(items.map(async ([slot, item]) => {
      const e = manifest.items?.[`${slot}/${item}`];
      if (!e || !(e.ready || []).includes(motionName)) return null;
      const done = e.motions[motionName];
      const [st, mo] = await Promise.all([
        loadJson(`${slot}/${item}/static.json`, e.static),
        done.own ? loadJson(`${slot}/${item}/${motionName}.json`, done.at) : null]);
      return st && (!done.own || mo) ? { st, mo, coversEyes: !!e.coversEyes } : null;
    }));
    const face = selectedItemId("faceexpression", sel);
    const fade = eyeCoverOpacity(info.faceSpan, tracks.op, manifest.eyeCoverFade || { opacity: 20, frames: 6 });
    let nextInd = 1;
    const parts = [], bones = [], missing = [];
    items.forEach(([slot, item], n) => {
      const it = loaded[n];
      if (!it) { missing.push(`${slot}/${item}`); return; }
      const layers = new Map(), meta = new Map(), defs = {};
      for (const frag of [it.st, it.mo]) {
        if (!frag) continue;
        Object.assign(defs, frag.bones);
        frag.meta.layers.forEach((m) => meta.set(m.nm, m));
        frag.layers.forEach((l) => layers.set(l.nm, l));
      }
      const boneInd = {};
      for (const name of Object.keys(defs)) boneInd[name] = nextInd++;
      for (const [name, def] of Object.entries(defs)) {
        bones.push(boneLayer(name, def, boneInd[name], def.parent ? boneInd[def.parent] : null, tracks));
      }
      const shown = visible.get(`${slot}/${item}`) || new Set();
      const effects = slot !== "faceexpression" || item === face;
      for (const nm of [...layers.keys()].sort((a, b) => meta.get(a).order - meta.get(b).order)) {
        const m = meta.get(nm);
        if (m.layerKey === "effect" ? !effects : !shown.has(m.layerKey)) continue;  // hidden by visibleWhen / rules
        const layer = structuredClone(layers.get(nm));
        layer.ind = nextInd++;
        layer.parent = boneInd[layer.parentBone];
        delete layer.parentBone;
        layer.ip = 0;
        layer.op = tracks.op;
        if (fade && it.coversEyes) layer.ks.o = structuredClone(fade);
        recolorGroups(layer.shapes, r.colorMap);
        parts.push({ band: m.band, order: parts.length, layer });
      }
    });
    parts.sort((a, b) => b.band - a.band || a.order - b.order);  // Lottie: first layer on top
    const [w, h] = manifest.canvas || [545, 763];
    const data = parts.length ? { v: "5.7.0", fr: tracks.fr, ip: 0, op: tracks.op, w, h, ddd: 0, nm: motionName,
                                  assets: [], layers: [...parts.map((p) => p.layer), ...bones] } : null;
    return { data, missing, background: r.background };
  }
  window.studioCompose = async (sel, name) => {  // tests/viewer_compose.js (the 모션 tab may not have loaded yet)
    if (!manifest) await refreshManifest();
    return composeMotion(sel, name);
  };
```

- [ ] **Step 6: 형식 변경 안내**

`renderMotion`에서 `$("motion-summary").textContent = \`아이템 ${items.length}개 · ...\`` 문장 바로 뒤에 추가:
```js
    if (manifest.previousFormat) {
      $("motion-summary").textContent += " · 저장소 형식이 바뀌어 다시 생성이 필요합니다";
    }
```

- [ ] **Step 7: 테스트 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q`
Expected: 8 passed (Chrome/node가 없으면 skipped)

- [ ] **Step 8: 커밋**

```bash
git add tools/studio_server.py catalog/viewer.html tests/viewer_compose.js tests/test_viewer.py
git commit -m "Studio: read the format 4 store, stack tracks + fragments, dim eye-covering items

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```

---

### Task 7: 실제 저장소 다시 생성과 최종 확인

**Files:**
- 코드 변경 없음(문제가 나오면 해당 태스크의 파일을 고친다)

- [ ] **Step 1: 전체 테스트**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 모두 통과(뷰어 테스트는 Chrome/node가 있을 때만)

- [ ] **Step 2: 실제 저장소 다시 생성**

`catalog/rigged/`는 git에 없고(형식 3) 다시 만들 수 있다. 지금 저장소의 아이템 목록을 먼저 받아 두고 다시 생성한다.
```bash
ITEMS=$(.venv/bin/python -c "import json;print(' '.join(json.load(open('catalog/rigged/manifest.json'))['items']))")
echo "$ITEMS"
bash -c ".venv/bin/python pipeline/catalog_rig.py --items $ITEMS"
```
Expected: `[n/n] ... · 모션 18개` 줄들, 실패 없음. 이어서:
```bash
ls catalog/rigged/_tracks | wc -l            # 18
ls catalog/rigged/hair/hair001               # static.json 하나뿐
.venv/bin/python -c "import json;m=json.load(open('catalog/rigged/manifest.json'));print(m['format'], {k: sum(v['own'] for v in e['motions'].values()) for k, e in m['items'].items()})"
```
Expected: `4`, 헤어·신발은 0, 얼굴 표정은 17 이상, 상의는 팔이 움직이는 모션 수만큼.

- [ ] **Step 3: 스튜디오에서 눈으로 확인**

`./studio.sh --open`으로 열고 확인한다.
1. 모션 탭에서 기존 조합의 카드가 모두 재생된다.
2. 편집 탭에서 얼굴 아이템을 faceitem005(선글라스)로 바꾸고 모션 탭에서 "생성"을 누른다. 생성이 끝나면 대기 카드에서는 선글라스가 그대로이고, 웃음·화남 카드에서는 표정 동안 선글라스가 흐려졌다가 돌아온다.
3. faceitem002(색 렌즈)는 흐려지지 않는다.

- [ ] **Step 4: 저장 용량 비교 기록**

```bash
du -sh catalog/rigged
```
이전 저장소 크기(이 계획 작성 시 10개 아이템 기준 약 2.5MB)와 비교해 PR/커밋 설명에 적는다.

- [ ] **Step 5: 커밋 (문제를 고쳤을 때만)**

Step 1~3에서 고친 것이 있으면 그 파일만 커밋한다.
```bash
git add <고친 파일>
git commit -m "Fix <what> found while regenerating the store

Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>"
```
