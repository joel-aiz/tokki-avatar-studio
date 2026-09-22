# 액세서리 보조 모션 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 날개·동물 탈 귀·이펙트 소품 18개 아이템의 일부분이 어떤 모션 위에서도 계속 움직이게(보조 모션) 한다.

**Architecture:** `catalog/accessory_parts.json`이 아이템별로 움직일 요소를 지정한다. 씬을 만들 때 그 요소를 파트로 떼어(`accessories.split`) `acc_<종류>` 뼈에 붙이고, 리깅은 종류별 규칙으로 뼈 기준점과 부모를 정한다. 보조 모션 트랙은 모션 트랙과 별도 파일(`_tracks/_accessory.json`)에 두고, 조합(Python·뷰어 JS)할 때 모션에 없는 `acc_*` 뼈를 그 트랙으로 채운다.

**Tech Stack:** Python 3.12 (numpy), pytest, 바닐라 JS + lottie-web, puppeteer-core + Chrome

**Spec:** `docs/superpowers/specs/2026-09-22-accessory-secondary-motion-design.md`

## Global Constraints

- 종류(뼈 `acc_<종류>`): `flap_L`, `flap_R`, `ear_L`, `ear_R`, `spin`, `flash`, `flicker`, `twinkle`.
- 보조 모션 주기는 30프레임의 약수(15·10·30). 0프레임은 가만히 있는 자세(회전 0, 크기 100%).
- 보조 트랙은 모션 해시에 섞지 않는다(`accessoryHash` 따로). 모션에 `acc_*` 트랙이 있으면 그것이 우선.
- L = 화면 왼쪽, 회전은 화면 기준 시계 방향 +. 캔버스 545×763, 가운데 x = 272.5.
- 보조 아이템이 없는 조합의 결과는 지금과 같아야 한다(기존 테스트 유지).
- 브랜치: `main`에서 `feature/accessory-motion`을 만들어 작업. 커밋은 전체 테스트 통과 후.
- 테스트: `.venv/bin/python -m pytest <경로> -v`. 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>`

---

## File Structure

| 파일 | 할 일 |
|---|---|
| `pipeline/accessories.py` (새) | 설정 읽기·검증, 경로 나누기(`split`), 기준점 규칙(`pivot`), 보조 트랙(`tracks`, `accessory_motion`) |
| `catalog/accessory_parts.json` (새) | 18개 아이템의 요소 매핑 (설계 문서 그대로) |
| `pipeline/catalog_scene.py` | 설정에 있는 아이템의 레이어를 `split`으로 나누고 보조 파트에 역할 적기 |
| `pipeline/auto_rig.py` | `accessory` 파트의 `acc_*` 뼈(기준점·부모) 만들기 |
| `pipeline/catalog_rig.py` | `_tracks/_accessory.json` 쓰기, `accessoryHash`, 조합 시 채우기 |
| `catalog/viewer.html` | 뷰어 조합 JS에서 같은 방식으로 채우기 |
| `tests/test_accessories.py` (새), `tests/test_fragments.py`, `tests/test_store.py`, `tests/test_accessories_viewer.py` (새) | 아래 태스크별 |

---

### Task 0: 브랜치

- [ ] `git checkout -b feature/accessory-motion main`

---

### Task 1: `accessories` 모듈과 설정 파일

**Files:** Create `pipeline/accessories.py`, `catalog/accessory_parts.json`, `tests/test_accessories.py`

**Interfaces (Produces):**
- `ACCESSORY_PARTS: Path` (env `AVATAR_ACCESSORY_PARTS`로 바꿀 수 있음), `KINDS: tuple[str]`, `PIVOTS: {kind: "left"|"right"|"bottom"|"center"}`, `SLOT_PARENT: {slot: bone}`, `PERIOD = 30`
- `load(path=None) -> dict`, `errors(config, catalog) -> [str]`
- `subpaths(path) -> [path]`, `split(paths, rules, layer_key, mid_x=272.5) -> [(part name, kind or None, paths)]`
- `pivot(kind, mask) -> (x, y)`
- `tracks(frames) -> {bone: BoneMotion}`, `accessory_motion(frames) -> Motion`

- [ ] **Step 1: 실패하는 테스트** — `tests/test_accessories.py`:

```python
import numpy as np

import accessories as acc

PATH = lambda ids, d: {"d": d, "ids": ids, "element_id": ids[-1], "fill": "#000"}  # noqa: E731


def test_the_studio_config_has_no_errors(catalog):
    config = acc.load()
    assert len(config) == 18
    assert acc.errors(config, catalog) == []


def test_errors_catch_bad_entries(catalog):
    bad = {"nope001": {"spin": {"ids": ["x"]}},
           "item007": {"wiggle": {"ids": ["Group 1410081784"]}},
           "item010": {"flicker": {"ids": ["No Such Id"]}},
           "backitem004": {"flap_L": {"ids": ["Union"], "side": "middle"}}}
    assert len(acc.errors(bad, catalog)) == 4


def test_split_keeps_order_and_splits_sides():
    p1 = PATH(["item", "a"], "M0 0L1 1")
    p2 = PATH(["item", "b"], "M300 0L301 1M100 0L101 1")  # right subpath, then left
    p3 = PATH(["item", "c"], "M5 5L6 6")
    rules = {"ear_L": {"ids": ["b"], "side": "L"}, "spin": {"ids": ["a"]}}
    out = acc.split([p1, p2, p3], rules, "hood")
    assert [(n, k, [q["d"] for q in ps]) for n, k, ps in out] == [
        ("hood_spin", "spin", ["M0 0L1 1"]),
        ("hood_ear_L", "ear_L", ["M100 0L101 1"]),
        ("hood", None, ["M300 0L301 1", "M5 5L6 6"])]


def test_split_numbers_parts_that_come_back():
    ps = [PATH(["i", "a"], "M0 0L1 1"), PATH(["i", "x"], "M0 0L1 1"), PATH(["i", "a"], "M0 0L1 1")]
    names = [n for n, _, _ in acc.split(ps, {"spin": {"ids": ["a"]}}, "k")]
    assert names == ["k_spin", "k", "k_spin_2"]


def test_split_honours_layer():
    ps = [PATH(["i", "a"], "M0 0L1 1")]
    assert acc.split(ps, {"spin": {"ids": ["a"], "layer": "front"}}, "back") == [("back", None, ps)]


def test_pivots():
    mask = np.zeros((20, 30), bool)
    mask[5:15, 10:20] = True  # x 10..19, y 5..14
    assert acc.pivot("flap_L", mask) == (19.0, 9.5)
    assert acc.pivot("flap_R", mask) == (10.0, 9.5)
    assert acc.pivot("ear_L", mask) == (14.5, 14.0)
    assert acc.pivot("spin", mask) == (14.5, 9.5)


def test_tracks_loop_every_30_frames_and_start_at_rest():
    m = acc.accessory_motion(120)
    assert set(m.bones) == {f"acc_{k}" for k in acc.KINDS}
    for name, bm in m.bones.items():
        for prop, rest in (("rotate", 0), ("scale", [100, 100])):
            track = getattr(bm, prop)
            if track is None:
                continue
            assert np.allclose(track.value(0), rest), (name, prop)
            for t in (30, 60, 90, 120):
                assert np.allclose(track.value(t), track.value(0)), (name, prop, t)
    assert not np.allclose(m.bones["acc_flap_L"].rotate.value(7.5), 0)  # it moves in between
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_accessories.py -v` → FAIL (`No module named 'accessories'`)

- [ ] **Step 3: 구현** — `pipeline/accessories.py`:

```python
"""Accessory secondary motion: parts of an item that move on their own (wings flapping,
an animal hood's ears flicking, a wand's star twinkling), over whatever motion plays.

catalog/accessory_parts.json names, per item, the SVG elements of each moving part:
  {"backitem009": {"flap_L": {"ids": ["Union_2"]}, "flap_R": {"ids": ["Union"]}}, ...}
  ids    a path belongs to the part when any id on its id chain (its own or a group's) is listed
  side   "L" / "R": only the path's subpaths left / right of the middle (one element holding both)
  layer  only in this layer (an item with several)

Each kind is a bone acc_<kind>: its parts ride on it as one piece, it turns / scales around a
pivot found from the parts' shape (PIVOTS) and hangs on the bone of the item's other parts (or
SLOT_PARENT). The bone's tracks (tracks) repeat every PERIOD frames, which every motion's length
is a multiple of; catalog_rig keeps them apart from the motions' (_tracks/_accessory.json) and
compose() uses them for any acc_* bone a motion does not move itself.
"""
import json
import math
import os
import re
from pathlib import Path

import numpy as np

from rig_model import LINEAR, BoneMotion, Motion, Track
from svg_to_lottie import bezier_points, parse_d

ROOT = Path(__file__).resolve().parent.parent
ACCESSORY_PARTS = Path(os.environ.get("AVATAR_ACCESSORY_PARTS") or ROOT / "catalog" / "accessory_parts.json")
KINDS = ("flap_L", "flap_R", "ear_L", "ear_R", "spin", "flash", "flicker", "twinkle")
PIVOTS = {"flap_L": "right", "flap_R": "left", "ear_L": "bottom", "ear_R": "bottom",
          "spin": "center", "flash": "center", "flicker": "bottom", "twinkle": "center"}
SLOT_PARENT = {"bditem": "root", "bddeco": "root", "headwear": "head", "faceitem": "head", "headitem": "headitem"}
PERIOD = 30
MID_X = 545 / 2  # the pipeline canvas's middle


def load(path=None):
    path = Path(path or ACCESSORY_PARTS)
    return json.loads(path.read_text()) if path.exists() else {}


def _slot_of(catalog, item):
    return next((s for s, spec in catalog.slots.items() if any(i.get("id") == item for i in spec.get("items", []))), None)


def errors(config, catalog):
    """What is wrong with the accessory settings (empty: nothing)."""
    from svg_flatten import flatten
    msgs = []
    for item, parts in config.items():
        slot = _slot_of(catalog, item)
        if not slot:
            msgs.append(f"{item!r} is not a catalog item")
            continue
        layers = {l.layer_key: flatten(l.svg.read_text(), 1.0)[0] for l in catalog.item_layers(slot, item)}
        for kind, rule in parts.items():
            if kind not in KINDS:
                msgs.append(f"{item}: {kind!r} is not a kind ({', '.join(KINDS)})")
                continue
            if rule.get("side") not in (None, "L", "R"):
                msgs.append(f"{item}.{kind}: side must be L or R")
                continue
            chains = [set(p.get("ids") or []) for key, ps in layers.items()
                      if rule.get("layer", key) == key for p in ps]
            missing = [i for i in rule.get("ids") or [""] if not any(i in c for c in chains)]
            if missing:
                msgs.append(f"{item}.{kind}: no element {', '.join(map(repr, missing))}")
    return msgs


def subpaths(path):
    """The path split into one path per subpath (flattened d: every subpath starts with an absolute M)."""
    return [{**path, "d": d} for d in re.split(r"(?=M)", path["d"]) if d.strip()]


def _center_x(path):
    pts = np.concatenate([bezier_points(b)[:, 0] for b in parse_d(path["d"])])
    return (pts[:, 0].min() + pts[:, 0].max()) / 2


def split(paths, rules, layer_key, mid_x=MID_X):
    """A layer's paths as [(part name, kind or None, paths)] by the item's rules, in drawing order:
    runs of consecutive paths of one part. The item's own part keeps the layer's name, a moving
    part is <layerKey>_<kind>; a part that comes back after another gets _2, _3 ..."""
    pieces = []
    for p in paths:
        chain = set(p.get("ids") or [])
        pending = [p]
        for kind, rule in rules.items():
            if rule.get("layer", layer_key) != layer_key or not chain & set(rule["ids"]):
                continue
            if "side" not in rule:
                pieces += [(kind, q) for q in pending]
                pending = []
                break
            keep = []
            for q in pending:
                for s in subpaths(q):
                    if ("L" if _center_x(s) < mid_x else "R") == rule["side"]:
                        pieces.append((kind, s))
                    else:
                        keep.append(s)
            pending = keep
        pieces += [(None, q) for q in pending]
    runs = []
    for kind, q in pieces:
        if runs and runs[-1][0] == kind:
            runs[-1][1].append(q)
        else:
            runs.append((kind, [q]))
    out, count = [], {}
    for kind, ps in runs:
        base = layer_key if kind is None else f"{layer_key}_{kind}"
        count[base] = count.get(base, 0) + 1
        out.append((base if count[base] == 1 else f"{base}_{count[base]}", kind, ps))
    return out


def pivot(kind, mask):
    """Where the kind's bone turns: from the bounding box of its parts' shape (canvas px)."""
    ys, xs = np.nonzero(mask)
    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    rule = PIVOTS[kind]
    if rule == "right":
        return x1, (y0 + y1) / 2
    if rule == "left":
        return x0, (y0 + y1) / 2
    if rule == "bottom":
        return (x0 + x1) / 2, y1
    return (x0 + x1) / 2, (y0 + y1) / 2


def _repeat(keys, frames, period=PERIOD):
    """One period's keys [(t, value)] repeated over frames (t = 0 .. period)."""
    out = []
    for start in range(0, frames, period):
        for t, v in keys:
            if start + t <= frames and not (out and out[-1][0] == start + t):
                out.append((start + t, v))
    return Track(out, [LINEAR] * (len(out) - 1))


def tracks(frames):
    """{acc_<kind>: BoneMotion}: the secondary motions over frames (a multiple of PERIOD)."""
    wave = lambda t, period: math.sin(2 * math.pi * t / period)  # noqa: E731
    flap = lambda t: 14 * (0.5 - 0.5 * math.cos(2 * math.pi * t / 15))  # noqa: E731  up to 14 deg, twice a second

    def flicker(t):
        s = wave(t, 10)
        return [100 - 4 * s, 100 + (10 if s > 0 else 6) * s]

    return {
        "acc_flap_L": BoneMotion(rotate=Track.sampled(lambda t: flap(t), frames, 1)),   # left wing up: clockwise
        "acc_flap_R": BoneMotion(rotate=Track.sampled(lambda t: -flap(t), frames, 1)),
        "acc_ear_L": BoneMotion(rotate=_repeat([(0, 0), (3, 0), (6, -12), (9, 0), (30, 0)], frames)),  # outward
        "acc_ear_R": BoneMotion(rotate=_repeat([(0, 0), (18, 0), (21, 12), (24, 0), (30, 0)], frames)),
        "acc_spin": BoneMotion(rotate=Track([(t, 12 * t) for t in range(0, frames + 1, PERIOD)],
                                            [LINEAR] * (frames // PERIOD))),  # a turn a second
        "acc_flash": BoneMotion(scale=_repeat([(0, [100, 100]), (1, [125, 125]), (3, [100, 100]), (15, [100, 100])],
                                              frames, 15)),
        "acc_flicker": BoneMotion(scale=Track.sampled(flicker, frames, 1)),
        "acc_twinkle": BoneMotion(scale=Track.sampled(lambda t: [100 + 5 * (1 - math.cos(2 * math.pi * t / 15))] * 2,
                                                      frames, 1),
                                  rotate=Track.sampled(lambda t: 6 * wave(t, 30), frames, 1)),
    }


def accessory_motion(frames):
    """The secondary motions as a Motion of bone tracks only (catalog_rig stores it apart)."""
    return Motion("accessory", 30, frames, bones=tracks(frames))
```

`catalog/accessory_parts.json`: 설계 문서의 "이번 대상의 매핑" JSON 그대로.

- [ ] **Step 4:** Run `tests/test_accessories.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "accessories: moving parts of accessories and their secondary motion tracks"

---

### Task 2: 씬에서 떼고 리깅에서 `acc_*` 뼈에 붙이기

**Files:** Modify `pipeline/catalog_scene.py`, `pipeline/auto_rig.py`; Test `tests/test_fragments.py`

**Interfaces:** 씬 파트 필드 `"role": "accessory"`, `"bone": "acc_<kind>"`, `"accessory": <kind>`. auto_rig는 소품 뼈를 만든 뒤, 종류마다 뼈를 한 번 만든다(기준점 `accessories.pivot(kind, 그 종류 파트들의 합친 마스크)`, 부모 = 같은 아이템의 accessory가 아닌 첫 파트의 뼈, 없으면 `SLOT_PARENT[slot]`).

- [ ] **Step 1: 실패하는 테스트** — `tests/test_fragments.py`에 추가:

```python
ACCESSORIES = {
    ("bditem", "backitem004"): ("root", ["flap_L", "flap_R"]),
    ("bditem", "backitem009"): ("root", ["flap_L", "flap_R"]),
    ("bditem", "backitem010"): ("root", ["flap_L", "flap_R"]),
    **{("headwear", f"headwear{n:03d}"): ("head", ["ear_L", "ear_R"]) for n in range(29, 39)},
    ("bddeco", "item005"): ("prop", ["spin"]), ("bddeco", "item006"): ("prop", ["flash"]),
    ("bddeco", "item007"): ("prop", ["flicker"]), ("bddeco", "item022"): ("prop", ["twinkle"]),
    ("bddeco", "item010"): ("prop", ["flicker"]),
}


def test_accessory_parts_ride_on_their_own_bones(item_rigs):
    import accessories
    for (slot, item), (parent, kinds) in ACCESSORIES.items():
        _, rig, _, owned = item_rigs(slot, item)
        riding = {rig.report[n]["bone"] for n in owned if rig.report[n]["role"] == "accessory"}
        assert riding == {f"acc_{k}" for k in kinds}, item
        for k in kinds:
            assert rig.bones[f"acc_{k}"].parent.startswith(parent), (item, k, rig.bones[f"acc_{k}"].parent)
        assert changed(item_rigs, slot, item, motion_defs.wave()) == set(), item  # one piece each: no fragments


def test_accessory_pivots_follow_the_kind(item_rigs):
    import numpy as np
    from raster import part_mask
    _, rig, _, owned = item_rigs("bditem", "backitem009")
    parts = {p["name"]: p for p in rig.parts}
    left = part_mask(parts["back_bditem_flap_L"], [545, 763])
    ys, xs = np.nonzero(left)
    x, y = rig.bones["acc_flap_L"].pivot
    assert abs(x - xs.max()) < 1 and ys.min() < y < ys.max()  # the left wing turns at its inner (right) end
    _, rig, _, owned = item_rigs("headwear", "headwear030")
    parts = {p["name"]: p for p in rig.parts}
    ear = np.logical_or.reduce([part_mask(parts[n], [545, 763]) for n in owned if n.startswith("hood_ear_L")])
    ys, xs = np.nonzero(ear)
    assert abs(rig.bones["acc_ear_L"].pivot[1] - ys.max()) < 1  # the ear turns at its bottom
```

- [ ] **Step 2:** Run → FAIL

- [ ] **Step 3: 구현**

`pipeline/catalog_scene.py`: import `import accessories`. `write_scene`의 그룹 나누기를 목록 `[(name, paths, fields)]`로 바꾼다:

```python
    acc_rules = accessories.load()
    ...
        spec = SPLITS.get("face" if layer.layer_key == "face" else layer.layer_key)
        if spec:
            groups = [(n, ps, {}) for n, ps in split_paths(paths, spec).items()]
        elif layer.item in acc_rules:  # an accessory with moving parts (accessories.py)
            groups = [(n, ps, {} if kind is None else
                       {"role": "accessory", "bone": f"acc_{kind}", "accessory": kind})
                      for n, kind, ps in accessories.split(paths, acc_rules[layer.item], layer.layer_key)]
        elif layer.slot == "spitem" and any(map(is_tail, paths)) and not all(map(is_tail, paths)):
            groups = [(layer.layer_key, [p for p in paths if not is_tail(p)], {}),
                      (f"{layer.layer_key}_tail", [p for p in paths if is_tail(p)],
                       {"role": "tail_rigid", "bone": "tail0"})]
        elif layer.layer_key in HAND_ITEM_KEYS and (hands := split_by_hand(paths)):
            groups = [(f"{layer.layer_key}_{side}", ps, {}) for side, ps in hands.items()]  # one per hand
        else:
            groups = [(layer.layer_key, paths, {})]
        # a file's later paths are in front: keep document order back to front
        # (accessories.split already returns its runs in drawing order, with subpaths not in `paths`)
        ordered = groups if layer.item in acc_rules else sorted(groups, key=lambda g: paths.index(g[1][0]))
        for name, ps, fields in ordered:
            back_to_front.append((name, layer, ps, fields))
```

파트 만들기 루프는 `for z, (name, layer, ps, fields) in enumerate(back_to_front):`로, `LAYER_ROLES` 적용과 기존 `_tail` 분기를 `part.update(fields)`로 바꾼다(`LAYER_ROLES`를 먼저 적용하고 `fields`로 덮음).

`pipeline/auto_rig.py`: import `import accessories`. 두 번째 루프에서 `accessory` 파트는 건너뛰고(`if part["role"] == "accessory": continue`, `report`는 아래에서), 루프가 끝난 뒤:

```python
    # accessory parts (accessories.py): one bone per kind, turning at the pivot its parts' shape
    # gives, hanging on the bone of the item's other parts (or the slot's usual bone)
    acc_parts = {}
    for name, part in parts.items():
        if part["role"] == "accessory":
            acc_parts.setdefault((part.get("slot"), part.get("item"), part["accessory"]), []).append(name)
    for (slot, item, kind), names in acc_parts.items():
        bone = f"acc_{kind}"
        if bone not in {b.name for b in bones}:
            own = next((p["bone"] for p in parts.values() if p.get("item") == item and p.get("slot") == slot
                        and p["role"] != "accessory" and p["bone"]), None)
            parent = own or accessories.SLOT_PARENT.get(slot, "root")
            mask = np.logical_or.reduce([masks[n] for n in names])
            bones.append(Bone(bone, tuple(accessories.pivot(kind, mask)), parent))
        for n in names:
            report[n] = {"role": "accessory", "bone": bone}
```

(부모가 `headitem`처럼 아직 없는 뼈이면 안 된다: 헤드템은 이번 범위에 없음. `SLOT_PARENT`의 `headitem` 값은 헤드템 파트가 있을 때만 유효하다는 주석을 남긴다.)

- [ ] **Step 4:** Run `tests/test_fragments.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "Accessories: moving parts ride on acc_* bones (wings, animal-hood ears, effect props)"

---

### Task 3: 저장소 — 보조 트랙 파일과 조합

**Files:** Modify `pipeline/catalog_rig.py`; Test `tests/test_store.py`

**Interfaces:** `accessory_tracks_path()`, `store_info()["accessoryHash"]`, `write_tracks`가 `_tracks/_accessory.json`도 씀, `compose`가 모션에 없는 `acc_*` 뼈를 채움.

- [ ] **Step 1: 실패하는 테스트**:

```python
ACC = {"faceexpression": "faceexpression001-01", "headwear": "headwear030", "bditem": "backitem009",
       "bddeco": "item007"}


def test_accessory_tracks_are_stored_apart_and_fill_the_acc_bones(store, catalog, monkeypatch):
    catalog_rig.generate(catalog.selected_items(ACC), ["wave"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    data = json.loads((store / "_tracks" / "_accessory.json").read_text())
    assert data["motionHash"] == manifest["accessoryHash"]
    lottie, missing = catalog_rig.compose(catalog, ACC, "wave")
    assert not missing

    def bone(lottie, nm):
        return next(l for l in lottie["layers"] if l["ty"] == 3 and l["nm"] == f"bone:{nm}")
    for nm in ("acc_flap_L", "acc_ear_R", "acc_flicker"):
        ks = bone(lottie, nm)["ks"]
        assert ks["r"].get("a") or ks["s"].get("a"), nm  # moving
    # a motion that moves an acc_* bone itself wins over the secondary motion
    real = catalog_rig.all_motions

    def with_ears():
        ms = real()
        from rig_model import BoneMotion, Track
        ms["wave"].bones["acc_ear_L"] = BoneMotion(rotate=Track([(0, 20), (60, 20)]))
        return ms
    monkeypatch.setattr(catalog_rig, "all_motions", with_ears)
    catalog_rig.write_tracks(catalog_rig.all_motions())
    lottie, _ = catalog_rig.compose(catalog, ACC, "wave")
    assert bone(lottie, "acc_ear_L")["ks"]["r"] == {"a": 0, "k": 20}
```

- [ ] **Step 2:** Run → FAIL

- [ ] **Step 3: 구현** (`pipeline/catalog_rig.py`): import `import accessories`

```python
def accessory_tracks_path():
    return RIGGED / "_tracks" / "_accessory.json"


def accessory_motion(motions):
    """The accessories' secondary motions over the longest motion (every length is a multiple of their period)."""
    return accessories.accessory_motion(max(m.frames for m in motions.values()))
```

`store_info`: `"accessoryHash": motion_hash(accessory_motion(motions)),` 추가.

`write_tracks` 끝에:

```python
    motion = accessory_motion(motions)
    path, h = accessory_tracks_path(), motion_hash(motion)
    if not (path.exists() and json.loads(path.read_text()).get("motionHash") == h):
        write_json(path, {**motion_tracks(motion), "motionHash": h})
```

`compose`에서 `tracks = json.loads(path.read_text())` 다음에:

```python
    acc_path = accessory_tracks_path()
    if acc_path.exists():  # the accessories' secondary motions, where the motion does not move those bones itself
        tracks["bones"] = {**json.loads(acc_path.read_text())["bones"], **tracks["bones"]}
```

- [ ] **Step 4:** Run `tests/test_store.py tests/test_equivalence.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "Store: accessory secondary tracks apart from the motions; compose fills the acc_* bones"

---

### Task 4: 뷰어 조합 JS

**Files:** Modify `catalog/viewer.html`; Create `tests/test_accessories_viewer.py`

- [ ] **Step 1: 실패하는 테스트** — `tests/test_accessories_viewer.py`:

```python
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

import catalog_rig
from test_viewer import CHROME, lottie_web_frames, run_server

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
ACC = {"faceexpression": "faceexpression001-01", "headwear": "headwear030", "bditem": "backitem009",
       "bddeco": "item007"}


@pytest.fixture(scope="module")
def acc_server(tmp_path_factory, catalog):
    root = tmp_path_factory.mktemp("acc")
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = root / "rigged"
    _, failures = catalog_rig.generate(catalog.selected_items(ACC), ["wave"], catalog=catalog)
    assert not failures
    yield from run_server(root / "rigged")
    catalog_rig.RIGGED = old


def test_viewer_moves_accessories_like_python(acc_server, catalog, tmp_path):
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_compose.js"), acc_server, json.dumps(ACC), "wave"],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    viewer = json.loads(out)
    assert viewer["missing"] == []
    python, _ = catalog_rig.compose(catalog, ACC, "wave")
    frames = [0, 4, 8, 22]
    (tmp_path / "v").mkdir()
    (tmp_path / "p").mkdir()
    for a, b in zip(lottie_web_frames(viewer["data"], frames, tmp_path / "v"),
                    lottie_web_frames(python, frames, tmp_path / "p")):
        diff = np.abs(a - b)
        assert diff.max() <= 2 and (diff > 0).mean() < 0.001
```

- [ ] **Step 2:** Run → FAIL (날개·귀·불꽃이 뷰어에서 안 움직여 프레임 4·8·22에서 차이)

- [ ] **Step 3: 구현** (`catalog/viewer.html`의 `composeMotion`): 트랙을 읽은 다음 줄에

```js
    // accessories' secondary motions (_tracks/_accessory.json): for acc_* bones the motion does not move
    const acc = manifest.accessoryHash ? await loadJson("_tracks/_accessory.json", manifest.accessoryHash) : null;
    if (acc) tracks = { ...tracks, bones: { ...acc.bones, ...tracks.bones } };
```

(`tracks`를 `let`으로 바꾸거나 새 이름으로 받는다.)

- [ ] **Step 4:** Run `tests/test_accessories_viewer.py tests/test_viewer.py tests/test_motion_types_viewer.py` → PASS
- [ ] **Step 5:** 전체 테스트 후 커밋 "Viewer: accessories move with their secondary motion like compose()"

---

### Task 5: 마무리

- [ ] 전체 테스트, `./run.sh`의 `output/`이 이전과 같은지(체크섬), 스크래치 스토어에서 날개·동물 탈·이펙트 5종의 손 흔들기·기본 대기 프레임을 렌더링해 눈으로 확인하고 수치(각도·크기)를 필요하면 조정, 설계 문서 상태 "구현됨".
