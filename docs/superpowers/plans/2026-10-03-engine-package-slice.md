# 엔진 패키지 시험판 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 아이템별 데이터 묶음을 Rust 엔진이 조립·계산·그려(tiny-skia) iOS·Android·웹에서 아바타 하나를 움직인다.

**Architecture:** 파이썬 내보내기(`pipeline/engine_bundle.py`)가 아이템별 리그 조각·공통 표·카탈로그 규칙을 JSON 묶음으로 쓰고, 같은 묶음을
파이썬이 조립한 기준(쌓는 순서)과 지금의 JS 엔진 시제품(`catalog/rig_engine.js`)이 그린 기준 그림·제어값을 함께 만든다. Rust `avatar-engine`
크레이트가 묶음을 읽어 조립·계산·그리기를 하고 기준과 비교한다. 얇은 연결 크레이트 둘(UniFFI, wasm-bindgen)이 Swift·Kotlin·JS 인터페이스를
만들고, 플랫폼마다 최소 예제가 붙는다.

**Tech Stack:** Python 3(이 저장소의 파이프라인), Node + puppeteer-core(기준 그림), Rust stable, serde/serde_json(preserve_order), tiny-skia 0.11,
thiserror, UniFFI 0.28, wasm-bindgen 0.2, wasm-pack, cargo-ndk, XcodeGen, Gradle 8.11 + AGP 8.7 + Kotlin 2.0, JNA 5.15.

**Spec:** `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md`

## Global Constraints

- 데이터 묶음 형식 버전 `formatVersion = 1`. 엔진은 다른 버전을 받으면 오류를 낸다.
- 묶음은 JSON. 좌표는 장면 좌표(캔버스 `[545, 763]` 기준). 팔레트 색은 아이템 파일에 굽지 않고 색 ID로 둔다.
- 모든 아이템을 리그(`catalog_rig.item_rig`)에서 내보낸다. 저장된 Lottie 조각을 읽지 않는다(리깅 저장소가 비어 있어도 된다).
- 같은 리그를 쓰는 아이템은 manifest의 `aliases`로 원본 파일을 가리킨다.
- 엔진 core에는 플랫폼 코드·네트워크·파일 읽기·타이머·스레드가 없다.
- 모르는 채널·감정 이름, 모르는 형식 버전은 오류. 묶음에 없는 아이템만 예외로 나머지로 그리고 `missing`에 남긴다.
- 어깨는 고정이다(`joint_rules`): 팔은 팔꿈치(`fore`)만 받는다. 설계 문서의 `setArm(.right, upper:, fore:)`는 `setArm(side, fore)`로 둔다.
- 시험판 밖: 연기 엔진, 모델, 몸짓·기호·효과·하트 재생, 두 아바타, 스트리밍, 이진 형식, 내려받기·캐시, 배포.
- 생성된 묶음과 기준(`engine/fixtures/out/`)은 커밋하지 않는다. `engine/scripts/fixtures.sh`로 다시 만든다.
- 커밋 제목은 바뀐 것을 영어 문장으로 쓴다(이 저장소 규칙). 메시지 끝에 저장소가 쓰는 Co-Authored-By 줄을 붙인다.

## Review Focus

1. 화면 크기가 0이거나 1처럼 아주 작을 때: 엔진이 멈추거나 패닉하지 않고 빈 버퍼(또는 배경만)를 돌려준다 → Task 7에 시험.
2. 화면 비율이 캔버스와 다를 때(가로로 긴 뷰): 아바타가 가운데 맞춰지고 남는 곳은 배경색이다 → Task 7에 시험.
3. `tick`에 0, 음수, 아주 큰 `dt`가 들어올 때: NaN 없이 0~0.1초로 잘라 계산한다(시제품과 같음) → Task 6에 시험.
4. 고른 조합에 묶음에 없는 아이템이 있을 때: 나머지로 그리고 `missing`에 남는다 → Task 5에 시험.
5. 채널 값이 표의 범위를 넘을 때(예: `smile` 2.0): 양 끝 값으로 잘린다(보간 `t`를 0~1로) → Task 6에 시험.

---

## 파일 구조

| 파일 | 하는 일 |
|---|---|
| `pipeline/engine_bundle.py` | 아이템 조각·공통 표·카탈로그를 묶음으로 쓰기, 파이썬 조립(기준), 시험 조합·자세 쓰기 |
| `tests/test_engine_bundle.py` | 내보내기와 파이썬 조립 시험 |
| `engine/fixtures/render_reference.js` | JS 시제품으로 기준 그림·제어값 만들기 |
| `engine/scripts/fixtures.sh` | 파이썬 환경·노드 모듈을 갖추고 묶음과 기준을 만듦 |
| `engine/Cargo.toml`, `engine/rust-toolchain.toml` | Rust 작업 공간, 툴체인 고정 |
| `engine/core/src/bundle.rs` | 묶음 형식 타입과 읽기 |
| `engine/core/src/catalog.rs` | 카탈로그 규칙(보이기, 숨기기, 색, 배경, 아이템 목록) |
| `engine/core/src/assemble.rs` | 조립: 장면(아이템 뼈, 앞→뒤 부품, 역할, 팔, 다리 한계, 모션 타입) |
| `engine/core/src/geom.rs` | 2D 아핀 행렬 |
| `engine/core/src/pose.rs` | 자세, 정리(관절 범위), 따라가기 |
| `engine/core/src/controls.rs` | 채널 반응표 보간과 합산, 팔·다리·앞 팔 사본·든 아이템 |
| `engine/core/src/draw.rs` | 뼈 행렬, 변형·스킨 경로, tiny-skia 그리기 |
| `engine/core/src/engine.rs` | `AvatarEngine`: 위 단계를 묶은 공개 API |
| `engine/core/src/lib.rs` | 모듈과 공개 타입 |
| `engine/core/tests/*.rs` | 묶음, 조립, 제어값, 그림 비교 시험 |
| `engine/ffi/mobile/` | UniFFI 연결(Swift·Kotlin), `uniffi-bindgen` 실행 파일 |
| `engine/ffi/web/` | wasm-bindgen 연결 |
| `engine/scripts/build-ios.sh`, `build-android.sh`, `build-web.sh` | 플랫폼 빌드 |
| `engine/apple/` | Swift 패키지(시험 포함) + XcodeGen 예제 앱 |
| `engine/android/` | Gradle 예제 앱 |
| `engine/web/` | 웹 예제와 Node 비교 시험 |
| `engine/README.md` | 빌드·실행 방법, 잰 시간 표 |

---

### Task 1: 아이템별 묶음 내보내기 (파이썬)

**Files:**
- Create: `pipeline/engine_bundle.py`
- Test: `tests/test_engine_bundle.py`
- Modify: `.gitignore` (끝에 `engine/fixtures/out/`, `engine/target/` 추가)

**Interfaces:**
- Consumes: `catalog_rig.item_rig(catalog, slot, item, head_box) -> (scene, rig, canvas, owned)`, `rig_package._live_layers(rig, owned)`,
  `rig_package._rgb`, `rig_package.leg_limits`, `rig_package.channel_tables()`, `joint_rules.options()`, `catalog_rig.shared_rigs(catalog)`
- Produces:
  - `FORMAT_VERSION = 1`
  - `item_pack(catalog, slot, item, head_box) -> dict` (`slot, item, bones, layers, legLimits?, roles?, arms?`)
  - `item_motion_type(catalog, slot, item) -> str | None`
  - `shared_data() -> dict` (`canvas, tables, joints, held, armFront, thanksArm, faceSlot, spitemSlot, suitSlot, heavySlots`)
  - `write_bundle(catalog, keys, out: Path, head_box=None) -> dict` (manifest를 돌려줌)
  - 묶음 파일: `out/manifest.json`, `out/catalog.json`, `out/shared.json`, `out/items/<slot>/<item>.json`

- [ ] **Step 1: 파이썬 환경 준비(워크트리에 `.venv`가 없을 때)**

Run: `python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt`
Expected: 끝까지 오류 없이 설치됨.

- [ ] **Step 2: 실패하는 시험 쓰기**

```python
# tests/test_engine_bundle.py
import json

import pytest

import catalog_rig
import engine_bundle
from catalog_model import Catalog

BASIC = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    cat = Catalog()
    out = tmp_path_factory.mktemp("bundle")
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    manifest = engine_bundle.write_bundle(cat, keys, out)
    return cat, out, manifest


def test_the_bundle_has_a_file_per_item_and_the_shared_tables(bundle):
    cat, out, manifest = bundle
    assert manifest["formatVersion"] == engine_bundle.FORMAT_VERSION == 1
    for key in ("base/-", "faceexpression/faceexpression001-01", "hair/hair001", "top/top003", "bottom/bottom001"):
        source = manifest["aliases"].get(key, key)
        entry = manifest["items"][source]
        pack = json.loads((out / entry["file"]).read_text())
        assert f"{pack['slot']}/{pack['item']}" == source and pack["layers"] and pack["bones"]
    shared = json.loads((out / "shared.json").read_text())
    assert shared["canvas"] == list(catalog_rig.CANVAS) and "expr:joy" in shared["tables"]["keys"]
    assert shared["faceSlot"] == "faceexpression" and shared["heavySlots"] == ["bottom", "socks", "shoes"]
    assert json.loads((out / "catalog.json").read_text())["slots"].keys() == cat.raw["slots"].keys()


def test_an_item_keeps_its_color_ids_and_the_face_its_roles_and_arm(bundle):
    _, out, manifest = bundle
    face = json.loads((out / manifest["items"][manifest["aliases"].get(
        "faceexpression/faceexpression001-01", "faceexpression/faceexpression001-01")]["file"]).read_text())
    assert face["roles"] and set(face["arms"]) >= {"shoulder", "elbow", "hand", "heartReach", "heartHeld", "heartRaised"}
    top = json.loads((out / manifest["items"]["top/top003"]["file"]).read_text())
    paths = [p for l in top["layers"] for p in l["paths"]]
    assert any(p.get("colorId") for p in paths)  # (painted at assembly, not baked)
    assert any(l.get("skinned") for l in top["layers"])  # (the sleeves bend with the arms)
```

- [ ] **Step 3: 시험이 실패하는지 확인**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine_bundle'`

- [ ] **Step 4: 내보내기 구현**

```python
# pipeline/engine_bundle.py
"""The real-time engine's data bundle (docs/superpowers/specs/2026-10-03-engine-package-slice-design.md): each
item's rig as the engine (engine/) reads it, the tables every avatar shares, and the catalog's rules, as JSON files.
Every item is taken from its rig (catalog_rig.item_rig), the static ones too: one form, no stored fragments needed.
The palette's colors are not baked: a path keeps its color id, painted as the engine assembles a combination.

Also the references the engine is tested against (engine/fixtures): the Python assembly of the test combinations
(assemble: what rig_package.build does, from these files) and the poses the reference renderer draws.

usage: .venv/bin/python pipeline/engine_bundle.py --out engine/fixtures/out [--combos basic coat gloves sleeveless]
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path

import catalog_rig
import joint_rules
import motion_types
import motions as motion_defs
import regions
import rig_package
from catalog_model import Catalog

ROOT = Path(__file__).resolve().parent.parent
FORMAT_VERSION = 1
COMBOS = ROOT / "catalog" / "check_combos.json"
COMBO_IDS = ("basic", "coat", "gloves", "sleeveless")
# the poses the reference renderer draws (the ones tests/test_viewer.py checks the prototype against the pipeline with)
POSES = {"rest": {}, "look": {"look": {"x": 0.8, "y": -0.6, "head": 0.6}, "face": {"head_tilt": 0.6}},
         "arms": {"arms": {"L": [0, 100], "R": [0, 150]}}, "face": {"face": {"smile": 1, "brow_sad": 0.8}},
         "fold_left": {"arms": {"L": [0, -140], "R": [0, 0]}}, "legs": {"legs": {"L": [15, -20], "R": [-10, 15]}},
         "feel": {"feel": {"unamused": 1}}}


def item_pack(catalog, slot, item, head_box):
    """One item's rig as the engine reads it: bones, layers (every part, hidden ones too), and what goes with it."""
    _, rig, canvas, owned = catalog_rig.item_rig(catalog, slot, item, head_box)
    pack = {"slot": slot, "item": item,
            "bones": {n: {"pivot": [float(b.pivot[0]), float(b.pivot[1])], "parent": b.parent} for n, b in rig.bones.items()},
            "layers": rig_package._live_layers(rig, owned)}
    if slot in catalog_rig.LIMB_SLOTS:
        pack["legLimits"] = rig_package.leg_limits((slot, item), rig, canvas, owned) or None
    if slot == catalog_rig.FACE_SLOT:
        import rig_pose
        pack["roles"] = {role: rig_package._rgb(c) for role, c in rig.color_roles.items()}
        arm = rig.geometry["arms"]["R"]
        pack["arms"] = {k: [float(v) for v in arm[k]] for k in ("shoulder", "elbow", "hand")}
        pack["arms"].update(heartReach=float(rig_pose.heart_reach(arm)),
                            heartHeld=[float(v) for v in rig_pose.heart_held(arm)], heartRaised=float(rig_pose.HEART_RAISED))
    return pack


def item_motion_type(catalog, slot, item):
    """The motion type an item gives the combination wearing it (motion_types.type_of_selection), or None."""
    if slot == motion_types.SPITEM_SLOT:
        t = motion_types.load().get(item)
        return t if t in motion_types.TYPES and t != "human" else motion_types.DEFAULT
    if slot == motion_types.SUIT_SLOT and item in motion_types.suits():
        return motion_types.SUIT
    if slot in regions.HEAVY_SLOTS and motion_types.leg_fixed(catalog, slot, item):
        return motion_types.LEGFIX
    return None


def shared_data():
    """What every avatar shares: the channel tables, the joint rules, the names of the tracks the engine sets."""
    return {"canvas": list(catalog_rig.CANVAS), "tables": rig_package.channel_tables(), "joints": joint_rules.options(),
            "held": {"R": motion_defs.HELD_R, "LR": motion_defs.HELD_LR, "L": motion_defs.HELD_L, "all": motion_defs.HELD_ALL},
            "armFront": {"copies": motion_defs.ARM_FRONT_TRACK, "line": motion_defs.ARM_FRONT_LINE_TRACK,
                         "edge": motion_defs.ARM_FRONT_EDGE_TRACK,
                         **{side: {"copies": t[0], "line": t[1], "edge": t[2]} for side, t in motion_defs.ARM_FRONT_TRACKS.items()}},
            "thanksArm": [float(v) for v in motion_defs.THANKS_ARM], "faceSlot": catalog_rig.FACE_SLOT,
            "spitemSlot": motion_types.SPITEM_SLOT, "suitSlot": motion_types.SUIT_SLOT, "heavySlots": list(regions.HEAVY_SLOTS)}


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text)
    return hashlib.sha256(text.encode()).hexdigest()


def write_bundle(catalog, keys, out, head_box=None):
    """Write the bundle of these items ("slot/item") into out; returns the manifest. An item drawn as an earlier one
    of its group (a face's colorings: catalog_rig.shared_rigs) is written once and aliased."""
    out = Path(out)
    head_box = head_box or catalog_rig.reference_head_box(catalog)
    shared_rigs = catalog_rig.shared_rigs(catalog)
    manifest = {"formatVersion": FORMAT_VERSION, "items": {}, "aliases": {}}
    for key in keys:
        source = shared_rigs.get(key, key)
        if source != key:
            manifest["aliases"][key] = source
        if source in manifest["items"]:
            continue
        slot, item = source.split("/", 1)
        file = f"items/{slot}/{item.replace('/', '_')}.json"
        digest = _write(out / file, item_pack(catalog, slot, item, head_box))
        manifest["items"][source] = {"file": file, "sha256": digest, "motionType": item_motion_type(catalog, slot, item)}
    _write(out / "catalog.json", catalog.raw)  # (with catalog/fixes.json applied, as the pipeline reads it)
    _write(out / "shared.json", shared_data())
    _write(out / "manifest.json", manifest)
    return manifest
```

- [ ] **Step 5: 시험 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider`
Expected: PASS (아이템 리깅에 몇십 초 걸릴 수 있다)

- [ ] **Step 6: 커밋**

```bash
git add pipeline/engine_bundle.py tests/test_engine_bundle.py .gitignore
git commit -m "Engine bundle: each item's rig, the shared tables and the catalog's rules are written as the engine's files"
```

---

### Task 2: 파이썬 조립 기준과 시험 조합

**Files:**
- Modify: `pipeline/engine_bundle.py` (함수 `load_bundle`, `assemble`, `fixture_combos`, `write_fixtures`, `main` 추가)
- Test: `tests/test_engine_bundle.py` (시험 추가)

**Interfaces:**
- Consumes: Task 1의 묶음 파일, `Catalog.layers`, `Catalog.selected_items`, `Catalog.colors`, `Catalog.background`
- Produces:
  - `load_bundle(out) -> (manifest, shared, packs: {source: pack})`
  - `assemble(catalog, manifest, shared, packs, selection) -> dict` — 시제품 엔진이 읽는 패키지(`format 1`, `rig_package.build`와 같은 키)
  - `fixture_combos(catalog) -> {id: selection}` — `check_combos.json`의 `basic, coat, gloves, sleeveless` + `coloring`(basic의 얼굴을 같은 리그의 색 변형으로)
  - `write_fixtures(catalog, out)` — `out/bundle/…`, `out/combos/<id>.json` (`{"selection", "package", "order", "missing", "motionType", "background"}`), `out/poses.json`
  - `order` 형식: 앞→뒤 `["<itemIndex>:<layer name>", …]`

- [ ] **Step 1: 실패하는 시험 쓰기**

```python
# tests/test_engine_bundle.py (append)


def test_the_python_assembly_stacks_what_the_catalog_shows(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, BASIC)
    shown = {(l.slot, l.item, l.layer_key) for l in cat.layers(BASIC)}
    for l in pkg["layers"]:
        it = pkg["items"][l["itemIndex"]]
        assert l["layerKey"] == "effect" or (it["slot"], it["item"], l["layerKey"]) in shown
    bands = [l["band"] for l in pkg["layers"]]
    assert bands == sorted(bands, reverse=True)  # front to back
    assert pkg["missing"] == [] and pkg["motionType"] == "human" and pkg["format"] == 1
    colors = cat.colors(BASIC)
    painted = [p for l in pkg["layers"] for p in l["paths"] if p.get("colorId") in colors and p.get("fill") is not None]
    assert painted and all(p["fill"] == [round(int(colors[p["colorId"]][i:i + 2], 16) / 255, 4) for i in (1, 3, 5)]
                           for p in painted)


def test_an_item_not_in_the_bundle_is_missing_and_the_rest_drawn(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, {**BASIC, "headwear": "headwear015"})
    assert pkg["missing"] == ["headwear/headwear015"] and pkg["layers"]


def test_the_test_combinations_include_a_face_coloring_sharing_its_rig():
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    assert set(combos) == {"basic", "coat", "gloves", "sleeveless", "coloring"}
    face = combos["coloring"]["faceexpression"]
    assert face != combos["basic"]["faceexpression"]
    assert catalog_rig.shared_rigs(cat)[f"faceexpression/{face}"] == f"faceexpression/{combos['basic']['faceexpression']}"
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider`
Expected: FAIL — `AttributeError: module 'engine_bundle' has no attribute 'load_bundle'`

- [ ] **Step 3: 구현**

```python
# pipeline/engine_bundle.py (append)


def load_bundle(out):
    out = Path(out)
    manifest = json.loads((out / "manifest.json").read_text())
    shared = json.loads((out / "shared.json").read_text())
    packs = {key: json.loads((out / entry["file"]).read_text()) for key, entry in manifest["items"].items()}
    return manifest, shared, packs


def motion_type(catalog, manifest, selection, shared):
    """motion_types.type_of_selection, from the items' own types in the manifest."""
    own = lambda slot: (manifest["items"].get(manifest["aliases"].get(f"{slot}/{catalog.selected(slot, selection)}",  # noqa: E731
                                                                         f"{slot}/{catalog.selected(slot, selection)}")) or {}).get("motionType")
    sp = catalog.selected(shared["spitemSlot"], selection)
    if sp and catalog.item(shared["spitemSlot"], sp):
        return own(shared["spitemSlot"]) or motion_types.DEFAULT
    if own(shared["suitSlot"]) == motion_types.SUIT:
        return motion_types.SUIT
    if any(own(slot) == motion_types.LEGFIX for slot in shared["heavySlots"] if catalog.selected(slot, selection)):
        return motion_types.LEGFIX
    return "human"


def assemble(catalog, manifest, shared, packs, selection):
    """The rig package (format 1, as catalog/rig_engine.js reads it) of a selection from the bundle's items: what
    rig_package.build makes, every item from its rig. The engine's assembly is tested against it."""
    from auto_rig import BROWS_PART, CHEEK_PART
    visible = {}
    for layer in catalog.layers(selection):
        visible.setdefault((layer.slot, layer.item), set()).add(layer.layer_key)
    face_slot = shared["faceSlot"]
    face = catalog.selected(face_slot, selection)
    stack, items, missing, roles, arms, leg_limit = [], [], [], {}, None, {}
    for slot, item in catalog.selected_items(selection):
        key = f"{slot}/{item}"
        pack = packs.get(manifest["aliases"].get(key, key))
        if pack is None:
            missing.append(key)
            continue
        if pack.get("legLimits"):
            leg_limit = {k: min(leg_limit.get(k, v), v) for k, v in pack["legLimits"].items()}
        if slot == face_slot:
            roles, arms = pack["roles"], pack["arms"]
        effects = slot != face_slot or item == face
        shown = visible.get((slot, item), set())
        kept = [copy.deepcopy(l) for l in pack["layers"] if (l["layerKey"] == "effect" and effects) or l["layerKey"] in shown]
        index = len(items)
        items.append({"slot": slot, "item": item, "bones": pack["bones"]})
        for l in sorted(kept, key=lambda l: l["order"]):
            l["itemIndex"] = index
            stack.append((l["band"], len(stack), l))
    layers = [s[2] for s in sorted(stack, key=lambda s: (-s[0], s[1]))]
    colors = catalog.colors(selection)
    for l in layers:
        for p in l["paths"]:
            if p.get("fill") is not None:
                p["role"] = next((r for r, c in roles.items() if all(abs(a - b) < 2e-3 for a, b in zip(c, p["fill"]))), None)
            if p.get("colorId") and p["colorId"] in colors:
                rgb = rig_package._rgb(colors[p["colorId"]])
                if p.get("fill") is not None:
                    p["fill"] = rgb
                elif p.get("stroke") is not None:
                    p["stroke"] = rgb
    background = catalog.background(selection)
    return {"format": 1, "canvas": shared["canvas"], "items": items, "layers": layers,
            "face": {"brows": any(l["name"] == BROWS_PART for l in layers), "cheeks": any(l["name"] == CHEEK_PART for l in layers)},
            "roles": roles, "arms": arms, "missing": missing, "joints": shared["joints"], "legLimits": leg_limit or None,
            "motionType": motion_type(catalog, manifest, selection, shared), "held": shared["held"],
            "armFront": shared["armFront"], "thanksArm": shared["thanksArm"],
            "background": rig_package._rgb(background) if background else None}


def fixture_combos(catalog):
    """{id: selection} the engine is tested with: some of catalog/check_combos.json and a face coloring sharing the
    basic face's rig (catalog_rig.shared_rigs)."""
    listed = {c["id"]: c["selection"] for c in json.loads(COMBOS.read_text())["combos"]}
    combos = {i: dict(listed[i]) for i in COMBO_IDS}
    face = combos["basic"]["faceexpression"]
    alias = next(k for k, v in sorted(catalog_rig.shared_rigs(catalog).items()) if v == f"faceexpression/{face}")
    combos["coloring"] = {**combos["basic"], "faceexpression": alias.split("/", 1)[1]}
    return combos


def write_fixtures(catalog, out):
    """The bundle of the test combinations' items and, per combination, the Python assembly (out/combos)."""
    out = Path(out)
    combos = fixture_combos(catalog)
    keys = sorted({f"{s}/{i}" for sel in combos.values() for s, i in catalog.selected_items(sel)})
    write_bundle(catalog, keys, out / "bundle")
    manifest, shared, packs = load_bundle(out / "bundle")
    for cid, sel in combos.items():
        pkg = assemble(catalog, manifest, shared, packs, sel)
        _write(out / "combos" / f"{cid}.json", {
            "selection": sel, "package": pkg, "missing": pkg["missing"], "motionType": pkg["motionType"],
            "background": pkg["background"], "order": [f"{l['itemIndex']}:{l['name']}" for l in pkg["layers"]]})
    _write(out / "poses.json", POSES)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=str(ROOT / "engine" / "fixtures" / "out"))
    args = ap.parse_args()
    write_fixtures(Catalog(), args.out)
    print(f"bundle and fixtures -> {args.out}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider`
Expected: PASS

- [ ] **Step 5: 기준 묶음을 실제로 만들어 보기**

Run: `.venv/bin/python pipeline/engine_bundle.py --out engine/fixtures/out && ls engine/fixtures/out/combos && du -sh engine/fixtures/out/bundle`
Expected: `basic.json coat.json coloring.json gloves.json sleeveless.json`와 묶음 크기가 나온다. **크기를 기록**해 둔다(Task 12의 README 표).

- [ ] **Step 6: 커밋**

```bash
git add pipeline/engine_bundle.py tests/test_engine_bundle.py
git commit -m "Engine bundle: the Python assembly of the test combinations is written as the engine's reference"
```

---

### Task 3: JS 시제품으로 기준 그림과 제어값 만들기

**Files:**
- Create: `engine/fixtures/render_reference.js`
- Create: `engine/scripts/fixtures.sh`

**Interfaces:**
- Consumes: `catalog/rig_engine.js` (`new RigEngine(pkg, tables)`, `setTarget`, `snap`, `controls(pose)`, `draw(ctx, w, h)`), Task 2의 `out/combos/*.json`, `out/bundle/shared.json`, `out/poses.json`
- Produces: `out/refs/<combo>__<pose>.png` (캔버스 크기 545×763, 투명 바탕), `out/refs/<combo>__<pose>.controls.json` (`{bones, morphs, opacity, tints}`)

- [ ] **Step 1: 기준 렌더러 쓰기**

```js
// engine/fixtures/render_reference.js
// The engine's reference pictures: each test combination (engine_bundle.write_fixtures) in each pose, drawn by the
// rig engine prototype (catalog/rig_engine.js, itself checked against the pipeline: tests/test_viewer.py), at the
// canvas' own size, and the rig controls of each pose.
// usage: node engine/fixtures/render_reference.js engine/fixtures/out
const fs = require('fs');
const path = require('path');
const puppeteer = require('../../tools/node_modules/puppeteer-core');

(async () => {
  const out = process.argv[2];
  const engineSrc = fs.readFileSync(path.join(__dirname, '../../catalog/rig_engine.js'), 'utf8');
  const tables = JSON.parse(fs.readFileSync(path.join(out, 'bundle/shared.json'), 'utf8')).tables;
  const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
  fs.mkdirSync(path.join(out, 'refs'), { recursive: true });
  const browser = await puppeteer.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    await page.evaluate(engineSrc);
    for (const file of fs.readdirSync(path.join(out, 'combos'))) {
      const combo = file.replace(/\.json$/, '');
      const pkg = JSON.parse(fs.readFileSync(path.join(out, 'combos', file), 'utf8')).package;
      const shots = await page.evaluate((pkg, tables, poses) => {
        const engine = new RigEngine(pkg, tables);
        const canvas = document.createElement('canvas');
        canvas.width = pkg.canvas[0]; canvas.height = pkg.canvas[1];
        const ctx = canvas.getContext('2d');
        const res = {};
        for (const [name, pose] of Object.entries(poses)) {
          engine.setTarget(pose); engine.snap();
          engine.draw(ctx, canvas.width, canvas.height);
          res[name] = { png: canvas.toDataURL('image/png'), controls: engine.controls(engine.pose) };
        }
        return res;
      }, pkg, tables, poses);
      for (const [name, s] of Object.entries(shots)) {
        fs.writeFileSync(path.join(out, 'refs', `${combo}__${name}.png`), Buffer.from(s.png.split(',')[1], 'base64'));
        fs.writeFileSync(path.join(out, 'refs', `${combo}__${name}.controls.json`), JSON.stringify(s.controls));
      }
    }
  } finally {
    await browser.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
```

- [ ] **Step 2: 한 번에 만드는 스크립트 쓰기**

```bash
#!/usr/bin/env bash
# engine/scripts/fixtures.sh: the engine's bundle and references (engine/fixtures/out, not committed).
set -euo pipefail
cd "$(dirname "$0")/../.."
PY=.venv/bin/python
if [[ ! -x "$PY" ]]; then python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
if [[ ! -d tools/node_modules/puppeteer-core ]]; then npm --prefix tools ci; fi
"$PY" pipeline/engine_bundle.py --out engine/fixtures/out
node engine/fixtures/render_reference.js engine/fixtures/out
echo "fixtures: $(ls engine/fixtures/out/refs/*.png | wc -l | tr -d ' ') pictures"
```

- [ ] **Step 3: 실행해 기준이 생기는지 확인**

Run: `chmod +x engine/scripts/fixtures.sh && engine/scripts/fixtures.sh`
Expected: `fixtures: 35 pictures` (조합 5 × 자세 7). `engine/fixtures/out/refs/basic__rest.png`를 열면 아바타가 보인다(사용자가 확인).

- [ ] **Step 4: 커밋**

```bash
git add engine/fixtures/render_reference.js engine/scripts/fixtures.sh
git commit -m "Engine fixtures: the prototype engine draws the reference pictures and controls of the test poses"
```

---

### Task 4: Rust 작업 공간과 묶음 읽기

**Files:**
- Create: `engine/Cargo.toml`, `engine/rust-toolchain.toml`, `engine/core/Cargo.toml`, `engine/core/src/lib.rs`, `engine/core/src/bundle.rs`
- Test: `engine/core/tests/bundle.rs`, `engine/core/tests/common/mod.rs`

**Interfaces:**
- Produces:
  - `pub const FORMAT_VERSION: u32 = 1`
  - `pub enum EngineError { Format(String), UnsupportedVersion(u32), MissingFile(String), UnknownChannel(String), UnknownFeeling(String) }` (`thiserror`)
  - `pub struct Bundle { pub manifest: Manifest, pub catalog: serde_json::Value, pub shared: Shared, pub packs: HashMap<String, ItemPack> }`
  - `impl Bundle { pub fn from_files(files: &HashMap<String, Vec<u8>>) -> Result<Bundle, EngineError>; pub fn pack(&self, key: &str) -> Option<&ItemPack> }` — `key`는 `"slot/item"`, aliases를 따라감
  - 타입: `Manifest, ManifestItem, Shared, Tables, KeyTable, Answer, Joints, Held, ArmFront, ArmFronts, ItemPack, Bone, LayerSpec, PathSpec, Sub, Arms`

- [ ] **Step 1: 툴체인 올리기와 고정**

Run: `rustup update stable && rustc --version`
Expected: 1.8x 이상. 나온 버전을 `engine/rust-toolchain.toml`에 적는다:

```toml
# engine/rust-toolchain.toml
[toolchain]
channel = "1.89.0"   # rustc --version 의 값으로 바꾼다
targets = ["aarch64-apple-ios", "aarch64-apple-ios-sim", "aarch64-linux-android", "armv7-linux-androideabi",
           "x86_64-linux-android", "wasm32-unknown-unknown"]
```

- [ ] **Step 2: 작업 공간 파일**

```toml
# engine/Cargo.toml
[workspace]
resolver = "2"
members = ["core", "ffi/mobile", "ffi/web"]

[workspace.dependencies]
serde = { version = "1", features = ["derive"] }
serde_json = { version = "1", features = ["preserve_order"] }
thiserror = "1"
tiny-skia = { version = "0.11", default-features = false, features = ["std", "simd", "png-format"] }

[profile.release]
opt-level = 3
lto = true
```

```toml
# engine/core/Cargo.toml
[package]
name = "avatar-engine"
version = "0.1.0"
edition = "2021"

[lib]
name = "avatar_engine"

[dependencies]
serde = { workspace = true }
serde_json = { workspace = true }
thiserror = { workspace = true }
tiny-skia = { workspace = true }
```

Task 8·9가 만들기 전까지 `ffi/mobile`, `ffi/web`이 없으므로 이 Task에서는 `members = ["core"]`로 두고 Task 8에서 늘린다.

- [ ] **Step 3: 시험 공통 도우미와 실패하는 시험**

```rust
// engine/core/tests/common/mod.rs
use std::collections::HashMap;
use std::path::PathBuf;

pub fn out_dir() -> PathBuf {
    let dir = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../fixtures/out");
    assert!(dir.join("bundle/manifest.json").exists(), "no fixtures: run engine/scripts/fixtures.sh");
    dir
}

/// Every file of the bundle, by its path in the bundle ("manifest.json", "items/top/top003.json", ...).
pub fn bundle_files() -> HashMap<String, Vec<u8>> {
    let root = out_dir().join("bundle");
    let mut files = HashMap::new();
    let mut stack = vec![root.clone()];
    while let Some(dir) = stack.pop() {
        for entry in std::fs::read_dir(dir).unwrap() {
            let path = entry.unwrap().path();
            if path.is_dir() {
                stack.push(path);
            } else {
                let name = path.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/");
                files.insert(name, std::fs::read(&path).unwrap());
            }
        }
    }
    files
}

pub fn combo(id: &str) -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join(format!("combos/{id}.json"))).unwrap()).unwrap()
}

pub fn poses() -> serde_json::Value {
    serde_json::from_slice(&std::fs::read(out_dir().join("poses.json")).unwrap()).unwrap()
}

pub fn selection(combo: &serde_json::Value) -> std::collections::BTreeMap<String, String> {
    combo["selection"].as_object().unwrap().iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect()
}
```

Task 6에서 이 파일 끝에 `apply_pose`를 더한다(그때 `AvatarEngine`이 생긴다).

```rust
// engine/core/tests/bundle.rs
mod common;
use avatar_engine::{Bundle, EngineError, FORMAT_VERSION};

#[test]
fn a_bundle_reads_its_items_and_follows_aliases() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    assert_eq!(bundle.manifest.format_version, FORMAT_VERSION);
    let top = bundle.pack("top/top003").expect("top003");
    assert!(!top.layers.is_empty() && !top.bones.is_empty());
    let coloring = common::combo("coloring");
    let face = coloring["selection"]["faceexpression"].as_str().unwrap();
    assert!(bundle.pack(&format!("faceexpression/{face}")).is_some()); // (an alias of the basic face)
    assert!(bundle.shared.tables.keys.contains_key("expr:joy"));
}

#[test]
fn another_format_version_is_refused() {
    let mut files = common::bundle_files();
    let mut manifest: serde_json::Value = serde_json::from_slice(&files["manifest.json"]).unwrap();
    manifest["formatVersion"] = 2.into();
    files.insert("manifest.json".into(), serde_json::to_vec(&manifest).unwrap());
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::UnsupportedVersion(2))));
}

#[test]
fn a_file_the_manifest_names_must_be_there() {
    let mut files = common::bundle_files();
    files.remove("items/top/top003.json");
    assert!(matches!(Bundle::from_files(&files), Err(EngineError::MissingFile(f)) if f == "items/top/top003.json"));
}
```

- [ ] **Step 4: 실패 확인**

Run: `cd engine && cargo test -p avatar-engine --test bundle`
Expected: 컴파일 오류 — `unresolved import avatar_engine::Bundle`

- [ ] **Step 5: 구현**

```rust
// engine/core/src/lib.rs
//! The avatar engine: an avatar assembled from its items' rigs (a data bundle written by
//! pipeline/engine_bundle.py), moved by face channels, feelings, the gaze and the limbs, drawn into a pixel buffer.
mod assemble;
mod bundle;
mod catalog;
mod controls;
mod draw;
mod engine;
mod geom;
mod pose;

pub use bundle::*;
pub use engine::{AvatarEngine, Side};
pub use controls::Controls;

#[derive(Debug, thiserror::Error)]
pub enum EngineError {
    #[error("bundle format: {0}")]
    Format(String),
    #[error("bundle format version {0} (this engine reads {FORMAT_VERSION})")]
    UnsupportedVersion(u32),
    #[error("bundle file missing: {0}")]
    MissingFile(String),
    #[error("unknown channel: {0}")]
    UnknownChannel(String),
    #[error("unknown feeling: {0}")]
    UnknownFeeling(String),
}
```

이 Task에서는 `assemble, catalog, controls, draw, engine, geom, pose` 모듈이 아직 없으므로 `lib.rs`에서 그 줄과 `pub use engine…`, `pub use controls…`를
빼고 시작한다. 각 Task에서 해당 줄을 되살린다.

```rust
// engine/core/src/bundle.rs
use crate::EngineError;
use serde::Deserialize;
use std::collections::{BTreeMap, HashMap};

pub const FORMAT_VERSION: u32 = 1;

fn one() -> f32 { 1.0 }
fn butt() -> String { "butt".into() }
fn miter() -> String { "miter".into() }

#[derive(Debug, Clone, Deserialize)]
pub struct Manifest {
    #[serde(rename = "formatVersion")]
    pub format_version: u32,
    pub items: BTreeMap<String, ManifestItem>,
    #[serde(default)]
    pub aliases: BTreeMap<String, String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ManifestItem {
    pub file: String,
    #[serde(rename = "motionType", default)]
    pub motion_type: Option<String>,
}

/// A channel's (or a feeling's) answer: the rig controls it changes, as change from the rest face.
#[derive(Debug, Clone, Default, Deserialize)]
pub struct Answer {
    #[serde(default)]
    pub bones: HashMap<String, [f32; 5]>, // translate x, y, rotate, scale x, y (scale as a factor)
    #[serde(default)]
    pub morphs: HashMap<String, HashMap<String, f32>>,
    #[serde(default)]
    pub opacity: HashMap<String, f32>,
    #[serde(default)]
    pub tints: HashMap<String, (String, f32)>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct KeyTable {
    pub values: Vec<f32>,
    pub at: Vec<Answer>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct LookTable {
    pub head: [f32; 2],
}

#[derive(Debug, Clone, Deserialize)]
pub struct Tables {
    pub keys: HashMap<String, KeyTable>,
    #[serde(rename = "visibleAtRest")]
    pub visible_at_rest: Vec<String>,
    pub look: LookTable,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Joints {
    pub elbow: HashMap<String, [f32; 2]>,
    pub hip: HashMap<String, [f32; 2]>,
    pub knee: HashMap<String, [f32; 2]>,
    #[serde(rename = "foldFrom")]
    pub fold_from: f32,
    #[serde(rename = "frontLineFrom")]
    pub front_line_from: f32,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Held {
    #[serde(rename = "R")]
    pub r: String,
    #[serde(rename = "LR")]
    pub lr: String,
    #[serde(rename = "L", default)]
    pub l: Option<String>,
    #[serde(default)]
    pub all: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ArmFront {
    pub copies: String,
    pub line: String,
    pub edge: String,
}

#[derive(Debug, Clone, Deserialize)]
pub struct ArmFronts {
    #[serde(rename = "L", default)]
    pub l: Option<ArmFront>,
    #[serde(rename = "R", default)]
    pub r: Option<ArmFront>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Shared {
    pub canvas: [f32; 2],
    pub tables: Tables,
    pub joints: Joints,
    pub held: Held,
    #[serde(rename = "armFront")]
    pub arm_front: ArmFronts,
    #[serde(rename = "faceSlot")]
    pub face_slot: String,
    #[serde(rename = "spitemSlot")]
    pub spitem_slot: String,
    #[serde(rename = "suitSlot")]
    pub suit_slot: String,
    #[serde(rename = "heavySlots")]
    pub heavy_slots: Vec<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Bone {
    pub pivot: [f32; 2],
    pub parent: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct Sub {
    pub closed: bool,
    pub pts: Vec<[f32; 6]>, // vertex x, y, in-handle x, y, out-handle x, y (absolute)
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct PathSpec {
    pub fill: Option<[f32; 3]>,
    #[serde(default = "one")]
    pub fill_opacity: f32,
    pub stroke: Option<[f32; 3]>,
    #[serde(default = "one")]
    pub stroke_opacity: f32,
    #[serde(default = "one")]
    pub stroke_width: f32,
    #[serde(default = "butt")]
    pub line_cap: String,
    #[serde(default = "miter")]
    pub line_join: String,
    #[serde(default = "one")]
    pub opacity: f32,
    #[serde(default)]
    pub evenodd: bool,
    #[serde(default)]
    pub color_id: Option<String>,
    pub subs: Vec<Sub>,
    /// a skinned path's weights, per sub: bone -> a weight per flat point (3 a control point: vertex, in, out)
    #[serde(default)]
    pub weights: Option<Vec<HashMap<String, Vec<f32>>>>,
    /// the skin's color role (set at assembly)
    #[serde(skip)]
    pub role: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct LayerSpec {
    pub name: String,
    pub bone: String,
    pub x: f32,
    pub y: f32,
    pub band: f64,
    pub order: f64,
    pub layer_key: String,
    pub opacity: f32,
    // (band: a layer in front of the arms' copies may get a band computed as a float: catalog_rig.arm_front_band)
    #[serde(default)]
    pub fixed: bool,
    #[serde(default)]
    pub alias: Option<String>,
    /// target -> per path -> per sub -> points
    #[serde(default)]
    pub morph: Option<HashMap<String, Vec<Vec<Vec<[f32; 6]>>>>>,
    #[serde(default)]
    pub follow: Option<String>,
    #[serde(default)]
    pub skinned: bool,
    #[serde(default)]
    pub skin_bones: Vec<String>,
    pub paths: Vec<PathSpec>,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Arms {
    pub shoulder: [f32; 2],
    pub elbow: [f32; 2],
    pub hand: [f32; 2],
    pub heart_reach: f32,
    pub heart_held: [f32; 2],
    pub heart_raised: f32,
}

#[derive(Debug, Clone, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct ItemPack {
    pub slot: String,
    pub item: String,
    pub bones: HashMap<String, Bone>,
    pub layers: Vec<LayerSpec>,
    #[serde(default)]
    pub leg_limits: Option<HashMap<String, f32>>,
    #[serde(default)]
    pub roles: Option<HashMap<String, [f32; 3]>>,
    #[serde(default)]
    pub arms: Option<Arms>,
}

pub struct Bundle {
    pub manifest: Manifest,
    pub catalog: serde_json::Value,
    pub shared: Shared,
    pub packs: HashMap<String, ItemPack>,
}

fn parse<T: serde::de::DeserializeOwned>(files: &HashMap<String, Vec<u8>>, name: &str) -> Result<T, EngineError> {
    let bytes = files.get(name).ok_or_else(|| EngineError::MissingFile(name.into()))?;
    serde_json::from_slice(bytes).map_err(|e| EngineError::Format(format!("{name}: {e}")))
}

impl Bundle {
    /// The bundle of its files (path in the bundle -> bytes). The manifest's version first: another is refused.
    pub fn from_files(files: &HashMap<String, Vec<u8>>) -> Result<Bundle, EngineError> {
        let head: serde_json::Value = parse(files, "manifest.json")?;
        let version = head.get("formatVersion").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
        if version != FORMAT_VERSION {
            return Err(EngineError::UnsupportedVersion(version));
        }
        let manifest: Manifest = parse(files, "manifest.json")?;
        let mut packs = HashMap::new();
        for (key, entry) in &manifest.items {
            packs.insert(key.clone(), parse::<ItemPack>(files, &entry.file)?);
        }
        Ok(Bundle { catalog: parse(files, "catalog.json")?, shared: parse(files, "shared.json")?, manifest, packs })
    }

    /// The pack of an item ("slot/item"), through the aliases (a face coloring drawn as its source).
    pub fn pack(&self, key: &str) -> Option<&ItemPack> {
        self.packs.get(self.manifest.aliases.get(key).map(String::as_str).unwrap_or(key))
    }

    /// The motion type an item gives a combination (engine_bundle.item_motion_type), through the aliases.
    pub fn item_motion_type(&self, key: &str) -> Option<&str> {
        let source = self.manifest.aliases.get(key).map(String::as_str).unwrap_or(key);
        self.manifest.items.get(source).and_then(|e| e.motion_type.as_deref())
    }
}
```

- [ ] **Step 6: 통과 확인**

Run: `cd engine && cargo test -p avatar-engine --test bundle`
Expected: PASS (3 tests)

- [ ] **Step 7: 커밋**

```bash
git add engine/Cargo.toml engine/rust-toolchain.toml engine/core
git commit -m "Engine core: a bundle is read with its version checked, its items found through the aliases"
```

---

### Task 5: 카탈로그 규칙과 조립 (Rust)

**Files:**
- Create: `engine/core/src/catalog.rs`, `engine/core/src/assemble.rs`
- Modify: `engine/core/src/lib.rs` (`mod catalog; mod assemble;` 추가, `pub use assemble::Scene;`)
- Test: `engine/core/tests/assemble.rs`

**Interfaces:**
- Consumes: `Bundle`, `Bundle::pack`, `Bundle::item_motion_type`, `Shared`
- Produces:
  - `pub struct Scene { pub canvas: [f32;2], pub items: Vec<SceneItem>, pub layers: Vec<SceneLayer>, pub roles: HashMap<String,[f32;3]>, pub arms: Option<Arms>, pub leg_limits: HashMap<String,f32>, pub motion_type: String, pub background: Option<[f32;3]>, pub missing: Vec<String> }`
  - `pub struct SceneItem { pub slot: String, pub item: String, pub bones: HashMap<String,Bone>, pub order: Vec<String> }` (`order`: 부모 먼저)
  - `pub struct SceneLayer { pub item_index: usize, pub spec: LayerSpec, pub morph_delta: Option<HashMap<String, Vec<Vec<Option<Vec<[f32;6]>>>>>> }`
  - `pub fn assemble(bundle: &Bundle, selection: &BTreeMap<String,String>) -> Scene` — `layers`는 앞→뒤
  - `Scene::order_names(&self) -> Vec<String>` (`"<itemIndex>:<layer name>"`, Task 2의 `order`와 같은 형식)

- [ ] **Step 1: 실패하는 시험**

```rust
// engine/core/tests/assemble.rs
mod common;
use avatar_engine::{assemble, Bundle};
use common::selection;

#[test]
fn every_test_combination_stacks_as_the_python_assembly() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        let scene = assemble(&bundle, &selection(&combo));
        let want: Vec<String> = combo["order"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().into()).collect();
        assert_eq!(scene.order_names(), want, "{id}");
        assert_eq!(scene.motion_type, combo["motionType"].as_str().unwrap(), "{id}");
        assert!(scene.missing.is_empty(), "{id}: {:?}", scene.missing);
    }
}

#[test]
fn the_palette_paints_the_paths_as_the_python_assembly() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let combo = common::combo("basic");
    let scene = assemble(&bundle, &selection(&combo));
    let want = combo["package"]["layers"].as_array().unwrap();
    for (layer, w) in scene.layers.iter().zip(want) {
        for (p, wp) in layer.spec.paths.iter().zip(w["paths"].as_array().unwrap()) {
            if let (Some(fill), Some(wf)) = (p.fill, wp["fill"].as_array()) {
                for (a, b) in fill.iter().zip(wf) {
                    assert!((a - b.as_f64().unwrap() as f32).abs() < 1e-3, "{}: {fill:?} {wf:?}", layer.spec.name);
                }
            }
            assert_eq!(p.role.as_deref(), wp["role"].as_str(), "{}", layer.spec.name);
        }
    }
}

#[test]
fn an_item_not_in_the_bundle_is_missing_and_the_rest_assembled() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut sel = selection(&common::combo("basic"));
    sel.insert("headwear".into(), "headwear999".into());
    let scene = assemble(&bundle, &sel);
    assert!(!scene.layers.is_empty());
    // an id the catalog does not have is not worn at all (Catalog.selected_items); one it has but the bundle not:
    sel.insert("headwear".into(), "headwear001".into());
    let scene = assemble(&bundle, &sel);
    assert_eq!(scene.missing, vec!["headwear/headwear001".to_string()]);
}
```

`assemble`을 공개하려면 `lib.rs`에 `pub use assemble::{assemble, Scene, SceneItem, SceneLayer};`를 둔다. `headwear001`이 카탈로그에 없으면
`python3 -c "import json;print([i['id'] for i in json.load(open('catalog/catalog.json'))['slots']['headwear']['items']][:3])"`로 있는 아이디를 골라 바꾼다.

- [ ] **Step 2: 실패 확인**

Run: `cd engine && cargo test -p avatar-engine --test assemble`
Expected: 컴파일 오류 — `unresolved import avatar_engine::assemble`

- [ ] **Step 3: 카탈로그 규칙 구현 (`pipeline/catalog_model.py`를 옮김)**

```rust
// engine/core/src/catalog.rs
//! The catalog's rules (pipeline/catalog_model.py): which layers a selection shows, its colors and background.
//! Read from the catalog as written (catalog.json, catalog/fixes.json applied); its order kept (preserve_order).
use serde_json::{Map, Value};
use std::collections::{BTreeMap, HashMap, HashSet};

pub struct Catalog<'a> {
    raw: &'a Value,
    reachable_palettes: HashSet<String>,
}

pub struct ShownLayer {
    pub slot: String,
    pub item: String,
    pub layer_key: String,
}

impl<'a> Catalog<'a> {
    pub fn new(raw: &'a Value) -> Self {
        let mut c = Catalog { raw, reachable_palettes: HashSet::new() };
        fn walk(c: &mut Catalog, tabs: Option<&Value>) {
            for t in tabs.and_then(Value::as_array).into_iter().flatten() {
                if let Some(slot) = t.get("slot").and_then(Value::as_str) {
                    if c.kind(slot) == "palette" {
                        c.reachable_palettes.insert(slot.to_string());
                    }
                }
                walk(c, t.get("children"));
            }
        }
        let tabs = raw.get("tabs").cloned();
        walk(&mut c, tabs.as_ref());
        c
    }

    fn slots(&self) -> &Map<String, Value> {
        self.raw["slots"].as_object().expect("catalog slots")
    }

    pub fn kind(&self, slot: &str) -> String {
        self.slots().get(slot).and_then(|s| s.get("kind")).and_then(Value::as_str).unwrap_or("").to_lowercase()
    }

    pub fn item(&self, slot: &str, id: &str) -> Option<&Value> {
        self.slots().get(slot)?.get("items")?.as_array()?.iter().find(|i| i.get("id").and_then(Value::as_str) == Some(id))
    }

    pub fn selected(&self, slot: &str, selection: &BTreeMap<String, String>) -> Option<String> {
        selection.get(slot).cloned().or_else(|| {
            self.slots().get(slot)?.get("defaultItemId")?.as_str().map(String::from)
        })
    }

    fn active_tags(&self, selection: &BTreeMap<String, String>) -> HashSet<String> {
        let mut tags = HashSet::new();
        for slot in self.slots().keys() {
            if let Some(id) = self.selected(slot, selection) {
                if let Some(item) = self.item(slot, &id) {
                    for t in item.get("tags").and_then(Value::as_array).into_iter().flatten() {
                        if let Some(t) = t.as_str() {
                            tags.insert(t.to_string());
                        }
                    }
                }
            }
        }
        tags
    }

    fn any_of(list: Option<&Value>, tags: &HashSet<String>) -> Option<bool> {
        let list = list?.as_array()?;
        Some(list.iter().filter_map(Value::as_str).any(|t| tags.contains(t)))
    }

    fn visible(&self, layer_key: &str, declared: Option<&Value>, tags: &HashSet<String>) -> bool {
        let vw = declared.filter(|v| !v.is_null()).or_else(|| self.raw.get("layerVisibilityDefaults")?.get(layer_key));
        let Some(vw) = vw.filter(|v| v.as_object().map_or(false, |o| !o.is_empty())) else { return true };
        if Self::any_of(vw.get("anySelectedHasTag"), tags) == Some(false) {
            return false;
        }
        if Self::any_of(vw.get("noneSelectedHasTag"), tags) == Some(true) {
            return false;
        }
        true
    }

    fn hidden_slots(&self, selection: &BTreeMap<String, String>, tags: &HashSet<String>) -> HashSet<String> {
        let mut hidden = HashSet::new();
        for rule in self.raw.get("rules").and_then(Value::as_array).into_iter().flatten() {
            if rule.get("enabled").and_then(Value::as_bool) == Some(false) || rule.get("type").and_then(Value::as_str) != Some("MUTEX_TAG") {
                continue;
            }
            if Self::any_of(rule.get("when").and_then(|w| w.get("anySelectedHasTag")), tags) != Some(true) {
                continue;
            }
            for u in rule.get("then").and_then(|t| t.get("unset")).and_then(Value::as_array).into_iter().flatten() {
                let Some(slot) = u.get("slot").and_then(Value::as_str) else { continue };
                let default = self.slots().get(slot).and_then(|s| s.get("defaultItemId")).and_then(Value::as_str);
                if self.slots().contains_key(slot) && self.selected(slot, selection).as_deref() == default {
                    hidden.insert(slot.to_string());
                }
            }
        }
        hidden
    }

    /// Recolor map: color id -> hex, from the palettes the editor exposes.
    pub fn colors(&self, selection: &BTreeMap<String, String>) -> HashMap<String, String> {
        let mut out = HashMap::new();
        for (part, binding) in self.raw.get("colorBindings").and_then(Value::as_object).into_iter().flatten() {
            let Some(binding) = binding.as_str() else { continue };
            let (slot, tone) = binding.split_once('.').unwrap_or((binding, ""));
            if !self.reachable_palettes.contains(slot) || self.kind(slot) != "palette" {
                continue;
            }
            let hex = self.selected(slot, selection).and_then(|id| self.item(slot, &id))
                .and_then(|i| i.get("palette")?.get(tone)?.as_str().map(String::from));
            if let Some(hex) = hex {
                out.insert(part.clone(), hex);
            }
        }
        out
    }

    pub fn background(&self, selection: &BTreeMap<String, String>) -> Option<String> {
        let id = self.selected("background_palette", selection)?;
        self.item("background_palette", &id)?.get("palette")?.get("color")?.as_str().map(String::from)
    }

    /// (slot, item) of every asset item a selection wears, base first (emoji excluded).
    pub fn selected_items(&self, selection: &BTreeMap<String, String>) -> Vec<(String, String)> {
        let mut out = vec![("base".to_string(), "-".to_string())];
        for slot in self.slots().keys() {
            if self.kind(slot) == "asset" && slot != "emoji" {
                if let Some(id) = self.selected(slot, selection) {
                    if self.item(slot, &id).is_some() {
                        out.push((slot.clone(), id));
                    }
                }
            }
        }
        out
    }

    /// The layers a selection shows (visibility and the MUTEX_TAG rules; order does not matter here).
    pub fn layers(&self, selection: &BTreeMap<String, String>) -> Vec<ShownLayer> {
        let tags = self.active_tags(selection);
        let hidden = self.hidden_slots(selection, &tags);
        let mut out = Vec::new();
        let mut add = |layer: &Value, slot: &str, item: &str| {
            let key = layer.get("layerKey").and_then(Value::as_str).unwrap_or("");
            let has_svg = layer.get("assets").and_then(|a| a.get("svg")).map_or(false, |s| !s.is_null());
            if self.visible(key, layer.get("visibleWhen"), &tags) && has_svg {
                out.push(ShownLayer { slot: slot.into(), item: item.into(), layer_key: key.into() });
            }
        };
        for layer in self.raw.get("base").and_then(|b| b.get("layers")).and_then(Value::as_array).into_iter().flatten() {
            add(layer, "base", "-");
        }
        for slot in self.slots().keys() {
            if self.kind(slot) != "asset" || slot == "emoji" || hidden.contains(slot) {
                continue;
            }
            if let Some(id) = self.selected(slot, selection) {
                if let Some(item) = self.item(slot, &id) {
                    for layer in item.get("layers").and_then(Value::as_array).into_iter().flatten() {
                        add(layer, slot, &id);
                    }
                }
            }
        }
        out
    }
}

pub fn hex_rgb(hex: &str) -> [f32; 3] {
    let h = hex.trim_start_matches('#');
    let c = |i: usize| (u8::from_str_radix(&h[i..i + 2], 16).unwrap_or(0) as f32 / 255.0 * 10000.0).round() / 10000.0;
    [c(0), c(2), c(4)]
}
```

- [ ] **Step 4: 조립 구현 (`engine_bundle.assemble`을 옮김)**

```rust
// engine/core/src/assemble.rs
//! A selection assembled from the bundle (engine_bundle.assemble): its items' bones, the layers it shows front to
//! back, the palette painted, the skin's roles found, the limits and the motion type of the whole.
use crate::bundle::{Arms, Bone, Bundle, LayerSpec};
use crate::catalog::{hex_rgb, Catalog};
use std::collections::{BTreeMap, HashMap, HashSet};

pub struct SceneItem {
    pub slot: String,
    pub item: String,
    pub bones: HashMap<String, Bone>,
    pub order: Vec<String>, // parents first
}

pub struct SceneLayer {
    pub item_index: usize,
    pub spec: LayerSpec,
    /// a morph's targets as offsets from the rest shape: target -> path -> sub -> points (None: no rest sub)
    pub morph_delta: Option<HashMap<String, Vec<Vec<Option<Vec<[f32; 6]>>>>>>,
}

pub struct Scene {
    pub canvas: [f32; 2],
    pub items: Vec<SceneItem>,
    pub layers: Vec<SceneLayer>, // front to back
    pub roles: HashMap<String, [f32; 3]>,
    pub arms: Option<Arms>,
    pub leg_limits: HashMap<String, f32>,
    pub motion_type: String,
    pub background: Option<[f32; 3]>,
    pub missing: Vec<String>,
}

impl Scene {
    pub fn order_names(&self) -> Vec<String> {
        self.layers.iter().map(|l| format!("{}:{}", l.item_index, l.spec.name)).collect()
    }
}

fn bone_order(bones: &HashMap<String, Bone>) -> Vec<String> {
    let mut names: Vec<&String> = bones.keys().collect();
    names.sort();
    let mut order = Vec::new();
    let mut seen = HashSet::new();
    fn visit(n: &str, bones: &HashMap<String, Bone>, seen: &mut HashSet<String>, order: &mut Vec<String>) {
        if seen.contains(n) || !bones.contains_key(n) {
            return;
        }
        if let Some(p) = &bones[n].parent {
            visit(p, bones, seen, order);
        }
        seen.insert(n.to_string());
        order.push(n.to_string());
    }
    for n in names {
        visit(n, bones, &mut seen, &mut order);
    }
    order
}

fn morph_delta(spec: &LayerSpec) -> Option<HashMap<String, Vec<Vec<Option<Vec<[f32; 6]>>>>>> {
    let morph = spec.morph.as_ref()?;
    let mut out = HashMap::new();
    for (target, shape) in morph {
        let paths = shape.iter().enumerate().map(|(pi, subs)| {
            subs.iter().enumerate().map(|(si, pts)| {
                let rest = spec.paths.get(pi)?.subs.get(si)?;
                Some(pts.iter().enumerate().map(|(k, p)| {
                    let r = rest.pts.get(k).copied().unwrap_or(*p);
                    let mut d = [0.0; 6];
                    for j in 0..6 {
                        d[j] = p[j] - r[j];
                    }
                    d
                }).collect())
            }).collect()
        }).collect();
        out.insert(target.clone(), paths);
    }
    Some(out)
}

fn motion_type(bundle: &Bundle, cat: &Catalog, selection: &BTreeMap<String, String>) -> String {
    let s = &bundle.shared;
    let own = |slot: &str| cat.selected(slot, selection).and_then(|id| bundle.item_motion_type(&format!("{slot}/{id}")).map(String::from));
    if let Some(id) = cat.selected(&s.spitem_slot, selection) {
        if cat.item(&s.spitem_slot, &id).is_some() {
            return own(&s.spitem_slot).unwrap_or_else(|| "tub".into());
        }
    }
    if own(&s.suit_slot).as_deref() == Some("suit") {
        return "suit".into();
    }
    if s.heavy_slots.iter().any(|slot| own(slot).as_deref() == Some("legfix")) {
        return "legfix".into();
    }
    "human".into()
}

pub fn assemble(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Scene {
    let cat = Catalog::new(&bundle.catalog);
    let face_slot = bundle.shared.face_slot.as_str();
    let mut visible: HashMap<(String, String), HashSet<String>> = HashMap::new();
    for l in cat.layers(selection) {
        visible.entry((l.slot, l.item)).or_default().insert(l.layer_key);
    }
    let face = cat.selected(face_slot, selection);
    let (mut items, mut missing, mut stack) = (Vec::new(), Vec::new(), Vec::new());
    let (mut roles, mut arms, mut leg_limits) = (HashMap::new(), None, HashMap::new());
    for (slot, item) in cat.selected_items(selection) {
        let key = format!("{slot}/{item}");
        let Some(pack) = bundle.pack(&key) else {
            missing.push(key);
            continue;
        };
        for (k, v) in pack.leg_limits.iter().flatten() {
            let got = leg_limits.entry(k.clone()).or_insert(*v);
            *got = got.min(*v);
        }
        if slot == face_slot {
            roles = pack.roles.clone().unwrap_or_default();
            arms = pack.arms.clone();
        }
        let effects = slot != face_slot || face.as_deref() == Some(item.as_str());
        let shown = visible.get(&(slot.clone(), item.clone())).cloned().unwrap_or_default();
        let mut kept: Vec<&LayerSpec> = pack.layers.iter()
            .filter(|l| (l.layer_key == "effect" && effects) || shown.contains(&l.layer_key)).collect();
        kept.sort_by(|a, b| a.order.partial_cmp(&b.order).unwrap_or(std::cmp::Ordering::Equal)); // (stable)
        let index = items.len();
        items.push(SceneItem { slot, item, bones: pack.bones.clone(), order: bone_order(&pack.bones) });
        for l in kept {
            let n = stack.len();
            stack.push((l.band, n, index, l.clone()));
        }
    }
    stack.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal).then(a.1.cmp(&b.1)));
    let colors = cat.colors(selection);
    let layers = stack.into_iter().map(|(_, _, item_index, mut spec)| {
        for p in &mut spec.paths {
            if let Some(fill) = p.fill {
                p.role = roles.iter()
                    .filter(|(_, c)| c.iter().zip(fill.iter()).all(|(a, b)| (a - b).abs() < 2e-3))
                    .map(|(r, _)| r.clone()).min(); // (the first in name order if two match)
            }
            if let Some(hex) = p.color_id.as_ref().and_then(|id| colors.get(id)) {
                let rgb = hex_rgb(hex);
                if p.fill.is_some() {
                    p.fill = Some(rgb);
                } else if p.stroke.is_some() {
                    p.stroke = Some(rgb);
                }
            }
        }
        let morph_delta = morph_delta(&spec);
        SceneLayer { item_index, spec, morph_delta }
    }).collect();
    Scene { canvas: bundle.shared.canvas, items, layers, roles, arms, leg_limits,
            motion_type: motion_type(bundle, &cat, selection), background: cat.background(selection).map(|h| hex_rgb(&h)), missing }
}
```

- [ ] **Step 5: 통과 확인**

Run: `cd engine && cargo test -p avatar-engine --test assemble`
Expected: PASS (3 tests). 순서가 다르면 실패 메시지의 조합 이름과 두 목록을 비교해 `catalog.rs`의 해당 규칙을 파이썬과 다시 맞춘다.

- [ ] **Step 6: 커밋**

```bash
git add engine/core
git commit -m "Engine core: a selection is assembled from its items as the Python assembly does: shown layers, order, palette, roles"
```

---

### Task 6: 자세, 따라가기, 채널 계산 (Rust)

**Files:**
- Create: `engine/core/src/geom.rs`, `engine/core/src/pose.rs`, `engine/core/src/controls.rs`
- Modify: `engine/core/src/lib.rs` (`mod geom; mod pose; mod controls;`, `pub use controls::Controls; pub use pose::Pose;`)
- Test: `engine/core/tests/controls.rs`

**Interfaces:**
- Consumes: `Scene`, `Shared`, `Tables`, `Answer`
- Produces:
  - `geom::Mat = [f32; 6]`, `geom::{IDENTITY, mul, inv, translate, rotate, scale, apply, turned}`
  - `pub struct Pose { pub face: BTreeMap<String,f32>, pub feel: BTreeMap<String,f32>, pub look: [f32;3], pub arms: [[f32;2];2], pub legs: [[f32;2];2] }` (`arms[0]`=L, `[1]`=R; 각 `[upper, fore]`, `legs` 각 `[thigh, shin]`)
  - `pose::ease(pose: &mut Pose, target: &Pose, dt: f32, follow: f32)` — `dt`를 0~0.1로 자름
  - `pose::clean_fore(shared, scene, side, fore) -> f32`, `pose::clean_leg(shared, scene, side, [f32;2]) -> [f32;2]`
  - `pub struct Controls { pub bones: HashMap<String,[f32;5]>, pub morphs: HashMap<String,HashMap<String,f32>>, pub opacity: HashMap<String,f32>, pub tints: HashMap<String,(String,f32)> }`
  - `controls::answer(tables, key, v) -> Option<Answer>`, `controls::controls(shared, pose) -> Controls`

- [ ] **Step 1: 실패하는 시험 (JS 시제품의 제어값과 비교)**

```rust
// engine/core/tests/common/mod.rs (append)
use avatar_engine::{AvatarEngine, Side};

/// A reference pose (engine/fixtures/out/poses.json) set on the engine and snapped to.
pub fn apply_pose(engine: &mut AvatarEngine, pose: &serde_json::Value) {
    for (k, v) in pose.get("face").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_channel(k, v.as_f64().unwrap() as f32).unwrap();
    }
    for (k, v) in pose.get("feel").and_then(|f| f.as_object()).into_iter().flatten() {
        engine.set_feeling(k, v.as_f64().unwrap() as f32).unwrap();
    }
    if let Some(l) = pose.get("look") {
        let g = |k: &str| l.get(k).and_then(|v| v.as_f64()).unwrap_or(0.0) as f32;
        engine.set_look(g("x"), g("y"), g("head"));
    }
    for (side, key) in [(Side::Left, "L"), (Side::Right, "R")] {
        if let Some(a) = pose.get("arms").and_then(|a| a.get(key)) {
            engine.set_arm(side, a[1].as_f64().unwrap() as f32);
        }
        if let Some(l) = pose.get("legs").and_then(|a| a.get(key)) {
            engine.set_leg(side, l[0].as_f64().unwrap() as f32, l[1].as_f64().unwrap() as f32);
        }
    }
    engine.snap();
}
```

```rust
// engine/core/tests/controls.rs
mod common;
use avatar_engine::{AvatarEngine, Bundle};
use common::{apply_pose, selection};

#[test]
fn every_pose_gives_the_prototypes_controls() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let poses = common::poses();
    for id in ["basic", "coat"] {
        let combo = common::combo(id);
        for (name, pose) in poses.as_object().unwrap() {
            let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
            apply_pose(&mut engine, pose);
            let got = engine.controls();
            let want: serde_json::Value = serde_json::from_slice(&std::fs::read(
                common::out_dir().join(format!("refs/{id}__{name}.controls.json"))).unwrap()).unwrap();
            for (bone, w) in want["bones"].as_object().unwrap() {
                let g = got.bones.get(bone).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
                for j in 0..5 {
                    assert!((g[j] - w[j].as_f64().unwrap() as f32).abs() < 1e-3, "{id} {name} bone {bone}: {g:?} {w}");
                }
            }
            for (part, ts) in want["morphs"].as_object().unwrap() {
                for (t, w) in ts.as_object().unwrap() {
                    let g = got.morphs.get(part).and_then(|m| m.get(t)).copied().unwrap_or(0.0);
                    assert!((g - w.as_f64().unwrap() as f32).abs() < 1e-3, "{id} {name} morph {part}.{t}");
                }
            }
            for (part, w) in want["opacity"].as_object().unwrap() {
                let g = got.opacity.get(part).copied().unwrap_or(f32::NAN);
                assert!((g - w.as_f64().unwrap() as f32).abs() < 1e-2, "{id} {name} opacity {part}: {g} {w}");
            }
        }
    }
}

#[test]
fn a_value_past_the_table_takes_its_end_and_a_wrong_name_is_refused() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_channel("smile", 1.0).unwrap();
    engine.snap();
    let at_one = engine.controls();
    engine.set_channel("smile", 2.0).unwrap();
    engine.snap();
    let past = engine.controls();
    assert_eq!(format!("{:?}", sorted(&at_one.morphs)), format!("{:?}", sorted(&past.morphs)));
    assert!(engine.set_channel("no_such_channel", 1.0).is_err());
    assert!(engine.set_feeling("no_such_feeling", 1.0).is_err());
}

#[test]
fn a_tick_of_any_length_never_gives_nan() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    engine.set_feeling("joy", 0.8).unwrap();
    for dt in [0.0, -1.0, 1e9, f32::NAN] {
        engine.tick(dt);
        let c = engine.controls();
        assert!(c.bones.values().all(|b| b.iter().all(|v| v.is_finite())), "dt {dt}");
    }
}

fn sorted(m: &std::collections::HashMap<String, std::collections::HashMap<String, f32>>) -> Vec<(String, Vec<(String, String)>)> {
    let mut v: Vec<_> = m.iter().map(|(k, ts)| {
        let mut t: Vec<_> = ts.iter().map(|(a, b)| (a.clone(), format!("{b:.4}"))).collect();
        t.sort();
        (k.clone(), t)
    }).collect();
    v.sort();
    v
}
```

이 시험은 Task 7의 `AvatarEngine`을 쓴다. 이 Task에서 `engine.rs`의 최소 판(`new, set_*, snap, tick, controls`)을 함께 만들고,
`render`는 Task 7에서 더한다.

- [ ] **Step 2: 실패 확인**

Run: `cd engine && cargo test -p avatar-engine --test controls`
Expected: 컴파일 오류 — `unresolved import avatar_engine::AvatarEngine`

- [ ] **Step 3: 행렬**

```rust
// engine/core/src/geom.rs
//! 2D affine [a, b, c, d, e, f]: x' = a x + c y + e, y' = b x + d y + f (as the canvas and tiny-skia take it).
pub type Mat = [f32; 6];
pub const IDENTITY: Mat = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0];

pub fn mul(m: &Mat, n: &Mat) -> Mat {
    [m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1], m[0] * n[2] + m[2] * n[3],
     m[1] * n[2] + m[3] * n[3], m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5]]
}

pub fn inv(m: &Mat) -> Mat {
    let det = m[0] * m[3] - m[1] * m[2];
    [m[3] / det, -m[1] / det, -m[2] / det, m[0] / det, (m[2] * m[5] - m[3] * m[4]) / det, (m[1] * m[4] - m[0] * m[5]) / det]
}

pub fn translate(x: f32, y: f32) -> Mat { [1.0, 0.0, 0.0, 1.0, x, y] }
pub fn rotate(deg: f32) -> Mat {
    let (s, c) = deg.to_radians().sin_cos();
    [c, s, -s, c, 0.0, 0.0]
}
pub fn scale(sx: f32, sy: f32) -> Mat { [sx, 0.0, 0.0, sy, 0.0, 0.0] }
pub fn apply(m: &Mat, x: f32, y: f32) -> [f32; 2] { [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]] }
```

- [ ] **Step 4: 자세와 따라가기 (`rig_engine.js`의 `emptyPose, cleanLeg, setTarget, ease`)**

```rust
// engine/core/src/pose.rs
use crate::assemble::Scene;
use crate::bundle::Shared;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Default)]
pub struct Pose {
    pub face: BTreeMap<String, f32>,
    pub feel: BTreeMap<String, f32>,
    pub look: [f32; 3],         // x, y, head
    pub arms: [[f32; 2]; 2],    // [L, R], each [upper, fore] (the upper arm stays put: 0)
    pub legs: [[f32; 2]; 2],    // [L, R], each [thigh, shin]
}

pub const SIDES: [&str; 2] = ["L", "R"];

/// A forearm's angle within the elbow's range; 0 for a combination whose arms stay put (a special item, a suit).
pub fn clean_fore(shared: &Shared, scene: &Scene, side: usize, fore: f32) -> f32 {
    if !matches!(scene.motion_type.as_str(), "human" | "legfix") || !fore.is_finite() {
        return 0.0;
    }
    match shared.joints.elbow.get(SIDES[side]) {
        Some(r) => fore.clamp(r[0], r[1]),
        None => fore,
    }
}

/// A leg's (thigh, shin) within the rules and the avatar's own limits under a skirt (joint_rules.clean_leg).
pub fn clean_leg(shared: &Shared, scene: &Scene, side: usize, leg: [f32; 2]) -> [f32; 2] {
    if scene.motion_type == "legfix" {
        return [0.0, 0.0];
    }
    let j = &shared.joints;
    let lim = |k: &str| scene.leg_limits.get(k).copied().unwrap_or(f32::INFINITY);
    let [mut lo, mut hi] = j.hip[SIDES[side]];
    let (out, inn) = (lim("hipOut"), lim("hipIn"));
    let knee = j.knee[SIDES[side]][1].min(lim("knee"));
    if side == 0 {
        lo = lo.max(-inn);
        hi = hi.min(out);
    } else {
        lo = lo.max(-out);
        hi = hi.min(inn);
    }
    let f = |v: f32| if v.is_finite() { v } else { 0.0 };
    [f(leg[0]).clamp(lo, hi), f(leg[1]).clamp(-knee, knee)]
}

fn step(from: &mut BTreeMap<String, f32>, to: &BTreeMap<String, f32>, k: f32) {
    let keys: Vec<String> = from.keys().chain(to.keys()).cloned().collect();
    let mut out = BTreeMap::new();
    for key in keys {
        let a = from.get(&key).copied().unwrap_or(0.0);
        let b = to.get(&key).copied().unwrap_or(0.0);
        let v = a + (b - a) * k;
        if v.abs() > 1e-4 || to.contains_key(&key) {
            out.insert(key, v);
        }
    }
    *from = out;
}

/// The shown pose a step closer to the target (dt in seconds, taken as 0..0.1 as the prototype's loop does).
pub fn ease(pose: &mut Pose, target: &Pose, dt: f32, follow: f32) {
    let dt = if dt.is_finite() { dt.clamp(0.0, 0.1) } else { 0.0 };
    let k = if follow > 0.0 { 1.0 - (-dt / follow).exp() } else { 1.0 };
    step(&mut pose.face, &target.face, k);
    step(&mut pose.feel, &target.feel, k);
    for i in 0..3 {
        pose.look[i] += (target.look[i] - pose.look[i]) * k;
    }
    for s in 0..2 {
        for i in 0..2 {
            pose.arms[s][i] += (target.arms[s][i] - pose.arms[s][i]) * k;
            pose.legs[s][i] += (target.legs[s][i] - pose.legs[s][i]) * k;
        }
    }
}
```

- [ ] **Step 5: 채널 계산 (`rig_engine.js`의 `answer, controls`; 하트·기호·효과는 시험판 밖)**

```rust
// engine/core/src/controls.rs
use crate::bundle::{Answer, Shared, Tables};
use crate::pose::Pose;
use std::collections::{HashMap, HashSet};

#[derive(Debug, Clone, Default)]
pub struct Controls {
    pub bones: HashMap<String, [f32; 5]>,
    pub morphs: HashMap<String, HashMap<String, f32>>,
    pub opacity: HashMap<String, f32>,
    pub tints: HashMap<String, (String, f32)>,
}

const NO_MOVE: [f32; 5] = [0.0, 0.0, 0.0, 1.0, 1.0];
fn lerp(a: f32, b: f32, t: f32) -> f32 { a + (b - a) * t }

/// A channel's (or a feeling's, "expr:<name>") answer at a value: its sampled answers interpolated, the value
/// taken within the samples' range. None for a key the tables lack, or at 0.
pub fn answer(tables: &Tables, key: &str, v: f32) -> Option<Answer> {
    let tab = tables.keys.get(key)?;
    if v == 0.0 || !v.is_finite() || tab.values.len() < 2 {
        return None;
    }
    let vs = &tab.values;
    let mut i = 0;
    while i < vs.len() - 2 && vs[i + 1] < v {
        i += 1;
    }
    let span = vs[i + 1] - vs[i];
    let t = ((v - vs[i]) / if span != 0.0 { span } else { 1.0 }).clamp(0.0, 1.0);
    let (a, b) = (&tab.at[i], &tab.at[i + 1]);
    let rest: HashSet<&str> = tables.visible_at_rest.iter().map(String::as_str).collect();
    let mut out = Answer::default();
    for bone in a.bones.keys().chain(b.bones.keys()) {
        let x = a.bones.get(bone).copied().unwrap_or(NO_MOVE);
        let y = b.bones.get(bone).copied().unwrap_or(NO_MOVE);
        out.bones.insert(bone.clone(), std::array::from_fn(|j| lerp(x[j], y[j], t)));
    }
    for part in a.morphs.keys().chain(b.morphs.keys()) {
        let (x, y) = (a.morphs.get(part), b.morphs.get(part));
        let targets: HashSet<&String> = x.into_iter().flat_map(|m| m.keys()).chain(y.into_iter().flat_map(|m| m.keys())).collect();
        let m = out.morphs.entry(part.clone()).or_default();
        for tg in targets {
            let xv = x.and_then(|m| m.get(tg)).copied().unwrap_or(0.0);
            let yv = y.and_then(|m| m.get(tg)).copied().unwrap_or(0.0);
            m.insert(tg.clone(), lerp(xv, yv, t));
        }
    }
    for part in a.opacity.keys().chain(b.opacity.keys()) {
        let r = if rest.contains(part.as_str()) { 100.0 } else { 0.0 };
        out.opacity.insert(part.clone(), lerp(a.opacity.get(part).copied().unwrap_or(r), b.opacity.get(part).copied().unwrap_or(r), t));
    }
    for role in a.tints.keys().chain(b.tints.keys()) {
        let (x, y) = (a.tints.get(role), b.tints.get(role));
        let hex = x.or(y).map(|v| v.0.clone()).unwrap_or_default();
        out.tints.insert(role.clone(), (hex, lerp(x.map_or(0.0, |v| v.1), y.map_or(0.0, |v| v.1), t)));
    }
    Some(out)
}

/// The rig controls of a pose: every channel's and feeling's answer added up (moves add, scales multiply, a
/// part's opacity the one furthest from its rest), then the limbs and the rules around them.
pub fn controls(shared: &Shared, pose: &Pose) -> Controls {
    let tables = &shared.tables;
    let mut c = Controls::default();
    let mut face = pose.face.clone();
    let [lx, ly, lh] = pose.look;
    let head = tables.look.head;
    *face.entry("gaze_x".into()).or_insert(0.0) += lx;
    *face.entry("gaze_y".into()).or_insert(0.0) += ly;
    *face.entry("head_turn".into()).or_insert(0.0) += head[0] * lx * lh;
    *face.entry("head_pitch".into()).or_insert(0.0) += head[1] * ly * lh;
    let keys = face.iter().map(|(k, v)| (k.clone(), *v)).chain(pose.feel.iter().map(|(k, v)| (format!("expr:{k}"), *v)));
    let mut opacity: HashMap<String, Vec<f32>> = HashMap::new();
    for (k, v) in keys {
        let Some(a) = answer(tables, &k, v) else { continue };
        for (b, m) in a.bones {
            let g = c.bones.entry(b).or_insert(NO_MOVE);
            *g = [g[0] + m[0], g[1] + m[1], g[2] + m[2], g[3] * m[3], g[4] * m[4]];
        }
        for (part, ts) in a.morphs {
            let g = c.morphs.entry(part).or_default();
            for (t, w) in ts {
                *g.entry(t).or_insert(0.0) += w;
            }
        }
        for (part, o) in a.opacity {
            opacity.entry(part).or_default().push(o);
        }
        for (role, (hex, amt)) in a.tints {
            c.tints.entry(role).or_insert((hex, 0.0)).1 += amt;
        }
    }
    let rest: HashSet<&str> = tables.visible_at_rest.iter().map(String::as_str).collect();
    for (part, os) in opacity {
        let v = if rest.contains(part.as_str()) { os.iter().cloned().fold(f32::INFINITY, f32::min) }
                else { os.iter().cloned().fold(f32::NEG_INFINITY, f32::max) };
        c.opacity.insert(part, v);
    }
    // the arms (upper arm L turns clockwise to go out, R the other way) and the legs
    let mut add_rot = |b: &str, deg: f32| {
        if deg != 0.0 {
            c.bones.entry(b.into()).or_insert(NO_MOVE)[2] += deg;
        }
    };
    let ([up_l, fore_l], [up_r, fore_r]) = (pose.arms[0], pose.arms[1]);
    add_rot("upperarm_L", up_l);
    add_rot("upperarm_R", -up_r);
    add_rot("forearm_L", fore_l);
    add_rot("forearm_R", fore_r);
    for (s, name) in ["L", "R"].iter().enumerate() {
        add_rot(&format!("thigh_{name}"), pose.legs[s][0]);
        add_rot(&format!("shin_{name}"), pose.legs[s][1]);
    }
    // an arm folded in front of the body: its copies (forearm_R + folds in, forearm_L -)
    let j = &shared.joints;
    for (af, fold) in [(&shared.arm_front.l, -fore_l), (&shared.arm_front.r, fore_r)] {
        let Some(af) = af else { continue };
        if fold <= j.fold_from {
            continue;
        }
        c.opacity.insert(af.copies.clone(), 100.0);
        c.opacity.insert(if fold > j.front_line_from { af.line.clone() } else { af.edge.clone() }, 100.0);
    }
    // what the hands hold goes while they move (an arm turned past 10 degrees)
    let gone = |sides: &[usize]| sides.iter().map(|&s| pose.arms[s][0].abs().max(pose.arms[s][1].abs())).fold(0.0, f32::max);
    let fade = |g: f32| 100.0 * (1.0 - g / 10.0).clamp(0.0, 1.0);
    c.opacity.insert(shared.held.r.clone(), fade(gone(&[1])));
    c.opacity.insert(shared.held.lr.clone(), fade(gone(&[0, 1])));
    if let Some(l) = &shared.held.l {
        c.opacity.insert(l.clone(), fade(gone(&[0])));
    }
    if let Some(all) = &shared.held.all {
        let legs = (0..2).map(|s| pose.legs[s][0].abs().max(pose.legs[s][1].abs())).fold(0.0, f32::max);
        c.opacity.insert(all.clone(), fade(gone(&[0, 1]).max(legs)));
    }
    c
}
```

- [ ] **Step 6: 엔진 최소판 (`render` 없이)**

```rust
// engine/core/src/engine.rs
use crate::assemble::{assemble, Scene};
use crate::bundle::{Bundle, Shared};
use crate::controls::{controls, Controls};
use crate::pose::{clean_fore, clean_leg, ease, Pose};
use crate::EngineError;
use std::collections::BTreeMap;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Side { Left, Right }

pub struct AvatarEngine {
    pub(crate) shared: Shared,
    pub(crate) scene: Scene,
    target: Pose,
    pub(crate) pose: Pose,
    /// seconds the shown pose takes to catch up with the target (the prototype's follow)
    pub follow: f32,
    pub(crate) pixmap: Option<tiny_skia::Pixmap>,
}

impl AvatarEngine {
    pub fn new(bundle: &Bundle, selection: &BTreeMap<String, String>) -> Result<AvatarEngine, EngineError> {
        Ok(AvatarEngine { shared: bundle.shared.clone(), scene: assemble(bundle, selection), target: Pose::default(),
                          pose: Pose::default(), follow: 0.06, pixmap: None })
    }

    /// The items of the selection the bundle lacks (drawn without them).
    pub fn missing(&self) -> &[String] { &self.scene.missing }

    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if name.starts_with("expr:") || !self.shared.tables.keys.contains_key(name) {
            return Err(EngineError::UnknownChannel(name.into()));
        }
        self.target.face.insert(name.into(), if value.is_finite() { value } else { 0.0 });
        Ok(())
    }

    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), EngineError> {
        if !self.shared.tables.keys.contains_key(&format!("expr:{name}")) {
            return Err(EngineError::UnknownFeeling(name.into()));
        }
        self.target.feel.insert(name.into(), if value.is_finite() { value } else { 0.0 });
        Ok(())
    }

    pub fn set_look(&mut self, x: f32, y: f32, head: f32) {
        let f = |v: f32| if v.is_finite() { v } else { 0.0 };
        self.target.look = [f(x), f(y), f(head)];
    }

    /// The elbow (degrees); the shoulders stay put (joint_rules).
    pub fn set_arm(&mut self, side: Side, fore: f32) {
        let s = side as usize;
        self.target.arms[s] = [0.0, clean_fore(&self.shared, &self.scene, s, fore)];
    }

    pub fn set_leg(&mut self, side: Side, thigh: f32, shin: f32) {
        let s = side as usize;
        self.target.legs[s] = clean_leg(&self.shared, &self.scene, s, [thigh, shin]);
    }

    /// The shown pose at the target at once.
    pub fn snap(&mut self) { self.pose = self.target.clone(); }

    pub fn tick(&mut self, dt: f32) { ease(&mut self.pose, &self.target, dt, self.follow); }

    /// The rig controls of the shown pose.
    pub fn controls(&self) -> Controls { controls(&self.shared, &self.pose) }
}
```

`Shared`와 그 안의 타입에 `Clone`이 있어야 한다(Task 4에서 `#[derive(Clone)]`을 붙여 두었다). `lib.rs`에 `mod engine; pub use engine::{AvatarEngine, Side};`, `pub use pose::Pose;`, `pub use controls::Controls;`를 되살린다.

- [ ] **Step 7: 통과 확인**

Run: `cd engine && cargo test -p avatar-engine --test controls`
Expected: PASS (3 tests). 뼈 값이 다르면 실패 메시지의 자세·뼈 이름으로 `controls.rs`와 `rig_engine.js`의 해당 줄을 비교한다.

- [ ] **Step 8: 커밋**

```bash
git add engine/core
git commit -m "Engine core: a pose eases toward its target and its rig controls are the prototype's, channel by channel"
```

---

### Task 7: 그리기와 기준 그림 비교 (Rust, tiny-skia)

**Files:**
- Create: `engine/core/src/draw.rs`
- Modify: `engine/core/src/engine.rs` (`render` 추가), `engine/core/src/lib.rs` (`mod draw;`)
- Test: `engine/core/tests/render.rs`

**Interfaces:**
- Consumes: `Scene`, `Controls`, `geom::*`
- Produces:
  - `draw::render(scene: &Scene, c: &Controls, pixmap: &mut Pixmap)` — 배경(조합의 배경색, 없으면 흰색)을 칠하고 뒤→앞으로 그림
  - `AvatarEngine::render(&mut self, width: u32, height: u32) -> &[u8]` — RGBA 8비트, 불투명이라 미리 곱한 값과 같음. 크기 0이면 빈 슬라이스
  - 시험이 쓰는 원시 출력: `engine/fixtures/out/native/<combo>__<pose>.rgba` (Task 9의 웹 비교용)

- [ ] **Step 1: 실패하는 시험**

```rust
// engine/core/tests/render.rs
mod common;
use avatar_engine::{AvatarEngine, Bundle};
use common::{apply_pose, selection};

/// Share of pixels differing by more than 40 in a channel, the reference composited onto the engine's background.
fn off(engine_rgba: &[u8], reference: &tiny_skia::Pixmap, bg: [u8; 3]) -> f64 {
    let mut differ = 0usize;
    for (k, px) in reference.pixels().iter().enumerate() {
        let c = px.demultiply();
        let a = c.alpha() as f32 / 255.0;
        let r = [c.red(), c.green(), c.blue()];
        let mut worst = 0i32;
        for j in 0..3 {
            let want = (r[j] as f32 * a + bg[j] as f32 * (1.0 - a)).round() as i32;
            worst = worst.max((want - engine_rgba[k * 4 + j] as i32).abs());
        }
        differ += (worst > 40) as usize;
    }
    differ as f64 / reference.pixels().len() as f64
}

const MAX_OFF: f64 = 0.003; // Step 4에서 첫 결과를 보고 정해 고정한다

#[test]
fn every_pose_draws_the_prototypes_picture() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let poses = common::poses();
    let native = common::out_dir().join("native");
    std::fs::create_dir_all(&native).unwrap();
    let mut worst = (0.0, String::new());
    for id in ["basic", "coat", "gloves", "sleeveless", "coloring"] {
        let combo = common::combo(id);
        for (name, pose) in poses.as_object().unwrap() {
            let mut engine = AvatarEngine::new(&bundle, &selection(&combo)).unwrap();
            apply_pose(&mut engine, pose);
            let [w, h] = [545u32, 763u32];
            let bg = combo["background"].as_array().map(|c| std::array::from_fn(|j| (c[j].as_f64().unwrap() * 255.0).round() as u8)).unwrap_or([255, 255, 255]);
            let rgba = engine.render(w, h).to_vec();
            std::fs::write(native.join(format!("{id}__{name}.rgba")), &rgba).unwrap();
            let reference = tiny_skia::Pixmap::load_png(common::out_dir().join(format!("refs/{id}__{name}.png"))).unwrap();
            let o = off(&rgba, &reference, bg);
            println!("{id} {name}: {o:.5}");
            if o > worst.0 {
                worst = (o, format!("{id} {name}"));
            }
        }
    }
    assert!(worst.0 < MAX_OFF, "worst {:.5} at {}", worst.0, worst.1);
}

#[test]
fn a_tiny_or_odd_canvas_is_drawn_without_a_panic() {
    let bundle = Bundle::from_files(&common::bundle_files()).unwrap();
    let mut engine = AvatarEngine::new(&bundle, &selection(&common::combo("basic"))).unwrap();
    assert!(engine.render(0, 0).is_empty());
    assert_eq!(engine.render(1, 1).len(), 4);
    let wide = engine.render(400, 100).to_vec(); // the avatar in the middle, the background either side
    assert_eq!(&wide[0..3], &[255, 255, 255]);
    assert_eq!(&wide[(400 * 50 + 399) * 4..(400 * 50 + 399) * 4 + 3], &[255, 255, 255]);
}
```

`dev-dependencies`는 필요 없다(`tiny-skia`의 `png-format` 기능으로 PNG를 읽는다). `common/mod.rs`의 도우미 중 이 파일이 쓰지 않는 것이
있어 경고가 나면 `common/mod.rs` 맨 위에 `#![allow(dead_code)]`를 둔다.

- [ ] **Step 2: 실패 확인**

Run: `cd engine && cargo test -p avatar-engine --test render`
Expected: 컴파일 오류 — `no method named render found for struct AvatarEngine`

- [ ] **Step 3: 그리기 구현 (`rig_engine.js`의 `matrices, draw`)**

```rust
// engine/core/src/draw.rs
use crate::assemble::Scene;
use crate::catalog::hex_rgb;
use crate::controls::Controls;
use crate::geom::{apply, inv, mul, rotate, scale, translate, Mat, IDENTITY};
use std::collections::HashMap;
use tiny_skia::{Color, FillRule, LineCap, LineJoin, Paint, PathBuilder, Pixmap, Stroke, Transform};

fn worlds(scene: &Scene, c: &Controls) -> Vec<HashMap<String, Mat>> {
    scene.items.iter().map(|it| {
        let mut w: HashMap<String, Mat> = HashMap::new();
        for n in &it.order {
            let b = &it.bones[n];
            let [px, py] = b.pivot;
            let m = c.bones.get(n).copied().unwrap_or([0.0, 0.0, 0.0, 1.0, 1.0]);
            let local = mul(&mul(&mul(&translate(px + m[0], py + m[1]), &rotate(m[2])), &scale(m[3], m[4])), &translate(-px, -py));
            let world = match b.parent.as_ref().and_then(|p| w.get(p)) { Some(pw) => mul(pw, &local), None => local };
            w.insert(n.clone(), world);
        }
        w
    }).collect()
}

fn cap(s: &str) -> LineCap { match s { "round" => LineCap::Round, "square" => LineCap::Square, _ => LineCap::Butt } }
fn join(s: &str) -> LineJoin { match s { "round" => LineJoin::Round, "bevel" => LineJoin::Bevel, _ => LineJoin::Miter } }

fn color(rgb: [f32; 3], alpha: f32) -> Color {
    Color::from_rgba(rgb[0].clamp(0.0, 1.0), rgb[1].clamp(0.0, 1.0), rgb[2].clamp(0.0, 1.0), alpha.clamp(0.0, 1.0)).unwrap()
}

/// The scene in the pose of the controls, onto the pixmap: its background, then the layers back to front.
pub fn render(scene: &Scene, c: &Controls, pixmap: &mut Pixmap) {
    let bg = scene.background.unwrap_or([1.0, 1.0, 1.0]);
    pixmap.fill(color(bg, 1.0));
    let (width, height) = (pixmap.width() as f32, pixmap.height() as f32);
    let [cw, ch] = scene.canvas;
    let k = (width / cw).min(height / ch);
    let view = mul(&translate((width - cw * k) / 2.0, (height - ch * k) / 2.0), &scale(k, k));
    let w = worlds(scene, c);
    for l in scene.layers.iter().rev() {
        let s = &l.spec;
        let op = if s.fixed { s.opacity } else {
            s.alias.as_ref().and_then(|a| c.opacity.get(a)).or_else(|| c.opacity.get(&s.name)).copied().unwrap_or(s.opacity)
        };
        if op <= 0.5 {
            continue;
        }
        let bone = w[l.item_index].get(&s.bone).copied().unwrap_or(IDENTITY);
        let mut pts: Option<Vec<Vec<Vec<[f32; 6]>>>> = None;
        let m = if s.skinned {
            let base_inv = inv(&bone);
            let rel: HashMap<&String, Mat> = s.skin_bones.iter().map(|b| (b, mul(&base_inv, w[l.item_index].get(b).unwrap_or(&IDENTITY)))).collect();
            pts = Some(s.paths.iter().map(|p| p.subs.iter().enumerate().map(|(si, sub)| {
                let wt = p.weights.as_ref().and_then(|ws| ws.get(si));
                sub.pts.iter().enumerate().map(|(qi, q)| {
                    let mut out = [0.0f32; 6];
                    for (b, ws) in wt.into_iter().flatten() {
                        let mm = rel.get(b).copied().unwrap_or(IDENTITY);
                        for (slot, (x, y)) in [(0usize, (q[0], q[1])), (1, (q[2], q[3])), (2, (q[4], q[5]))] {
                            let wv = ws.get(qi * 3 + slot).copied().unwrap_or(0.0);
                            if wv != 0.0 {
                                let [a, bb] = apply(&mm, x, y);
                                out[slot * 2] += wv * a;
                                out[slot * 2 + 1] += wv * bb;
                            }
                        }
                    }
                    out
                }).collect()
            }).collect()).collect());
            bone
        } else {
            let weights = c.morphs.get(&s.name).or_else(|| s.follow.as_ref().and_then(|f| c.morphs.get(f)));
            if let (Some(delta), Some(weights)) = (&l.morph_delta, weights) {
                pts = Some(s.paths.iter().enumerate().map(|(pi, p)| p.subs.iter().enumerate().map(|(si, sub)| {
                    sub.pts.iter().enumerate().map(|(qi, q)| {
                        let mut out = *q;
                        for (t, wv) in weights {
                            if let Some(Some(d)) = delta.get(t).and_then(|dt| dt.get(pi)).and_then(|ds| ds.get(si)).map(|o| o.as_ref().and_then(|v| v.get(qi))) {
                                for j in 0..6 {
                                    out[j] += wv * d[j];
                                }
                            }
                        }
                        out
                    }).collect()
                }).collect()).collect());
            }
            mul(&bone, &translate(s.x, s.y))
        };
        let t = mul(&view, &m);
        let transform = Transform::from_row(t[0], t[1], t[2], t[3], t[4], t[5]);
        for (pi, p) in s.paths.iter().enumerate() {
            let mut pb = PathBuilder::new();
            for (si, sub) in p.subs.iter().enumerate() {
                let sp: &Vec<[f32; 6]> = match &pts { Some(all) => &all[pi][si], None => &sub.pts };
                if sp.is_empty() {
                    continue;
                }
                pb.move_to(sp[0][0], sp[0][1]);
                for q in 1..sp.len() {
                    pb.cubic_to(sp[q - 1][4], sp[q - 1][5], sp[q][2], sp[q][3], sp[q][0], sp[q][1]);
                }
                if sub.closed {
                    let last = sp[sp.len() - 1];
                    pb.cubic_to(last[4], last[5], sp[0][2], sp[0][3], sp[0][0], sp[0][1]);
                    pb.close();
                }
            }
            let Some(path) = pb.finish() else { continue };
            let alpha = op / 100.0 * p.opacity;
            if let Some(mut rgb) = p.fill {
                if let Some((hex, amt)) = p.role.as_ref().and_then(|r| c.tints.get(r)) {
                    if *amt != 0.0 {
                        if let Some(src) = scene.roles.get(p.role.as_ref().unwrap()) {
                            let to = hex_rgb(hex);
                            rgb = std::array::from_fn(|i| (rgb[i] + amt * (to[i] - src[i])).clamp(0.0, 1.0));
                        }
                    }
                }
                let mut paint = Paint::default();
                paint.set_color(color(rgb, alpha * p.fill_opacity));
                paint.anti_alias = true;
                pixmap.fill_path(&path, &paint, if p.evenodd { FillRule::EvenOdd } else { FillRule::Winding }, transform, None);
            }
            if let Some(rgb) = p.stroke {
                let mut paint = Paint::default();
                paint.set_color(color(rgb, alpha * p.stroke_opacity));
                paint.anti_alias = true;
                let stroke = Stroke { width: p.stroke_width, line_cap: cap(&p.line_cap), line_join: join(&p.line_join), ..Stroke::default() };
                pixmap.stroke_path(&path, &paint, &stroke, transform, None);
            }
        }
    }
}
```

`engine.rs`에 더한다:

```rust
    /// The shown pose drawn into a width x height RGBA buffer (kept and reused; opaque, so premultiplied or not is
    /// the same). Empty for a size of 0.
    pub fn render(&mut self, width: u32, height: u32) -> &[u8] {
        if width == 0 || height == 0 {
            return &[];
        }
        if self.pixmap.as_ref().map_or(true, |p| p.width() != width || p.height() != height) {
            self.pixmap = tiny_skia::Pixmap::new(width, height);
        }
        let c = self.controls();
        let pixmap = self.pixmap.as_mut().expect("pixmap");
        crate::draw::render(&self.scene, &c, pixmap);
        pixmap.data()
    }
```

- [ ] **Step 4: 첫 결과로 기준값 정하기**

Run: `cd engine && cargo test -p avatar-engine --test render -- --nocapture`
Expected: 조합·자세마다 차이 비율이 찍힌다. 가장 큰 값이 0.003 아래면 그대로 둔다. 0.003~0.01이면 `MAX_OFF`를 가장 큰 값 × 1.5로 고치고
이유(가장자리 계단 처리 차이)를 주석으로 적는다. 0.01을 넘으면 **멈추고** 그 조합·자세의 `native/*.rgba`와 기준 PNG를 비교 그림으로 만들어
원인(스킨, 변형, 순서, 색)을 찾는다. 기준값을 0.01 위로 올려 통과시키지 않는다.

- [ ] **Step 5: 통과 확인**

Run: `cd engine && cargo test -p avatar-engine`
Expected: 모든 시험 PASS

- [ ] **Step 6: 커밋**

```bash
git add engine/core
git commit -m "Engine core: the avatar is drawn with tiny-skia as the prototype draws it, every test pose within the reference"
```

---

### Task 8: 모바일 연결 (UniFFI) 과 iOS 빌드

**Files:**
- Create: `engine/ffi/mobile/Cargo.toml`, `engine/ffi/mobile/src/lib.rs`, `engine/ffi/mobile/uniffi-bindgen.rs`, `engine/ffi/mobile/tests/api.rs`
- Create: `engine/scripts/build-ios.sh`
- Create: `engine/apple/AvatarEngine/Package.swift`, `engine/apple/AvatarEngine/Tests/AvatarEngineTests/RenderTests.swift`
- Modify: `engine/Cargo.toml` (`members`에 `ffi/mobile` 추가)

**Interfaces:**
- Consumes: `avatar_engine::{Bundle, AvatarEngine, Side, EngineError}`
- Produces (Swift·Kotlin에 생성됨): `AvatarBundle(files: [String: Data])`, `AvatarEngine(bundle:selection:)`, `setChannel(name:value:)`, `setFeeling(name:value:)`,
  `setLook(x:y:head:)`, `setArm(side:fore:)`, `setLeg(side:thigh:shin:)`, `snap()`, `tick(dt:)`, `render(width:height:) -> Data`, `missing() -> [String]`,
  `enum Side { left, right }`, `enum MobileError`

- [ ] **Step 1: 실패하는 시험 (Rust 쪽에서 연결 API를 부름)**

```rust
// engine/ffi/mobile/tests/api.rs
use avatar_ffi::{AvatarBundle, AvatarEngine, Side};
use std::collections::HashMap;
use std::path::PathBuf;

fn files() -> HashMap<String, Vec<u8>> {
    let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../fixtures/out/bundle");
    let mut out = HashMap::new();
    let mut stack = vec![root.clone()];
    while let Some(d) = stack.pop() {
        for e in std::fs::read_dir(d).expect("run engine/scripts/fixtures.sh") {
            let p = e.unwrap().path();
            if p.is_dir() { stack.push(p) } else {
                out.insert(p.strip_prefix(&root).unwrap().to_string_lossy().replace('\\', "/"), std::fs::read(&p).unwrap());
            }
        }
    }
    out
}

#[test]
fn the_mobile_api_draws_a_pose() {
    let bundle = AvatarBundle::new(files()).unwrap();
    let sel: HashMap<String, String> = [("faceexpression", "faceexpression001-01"), ("hair", "hair001"), ("top", "top003"), ("bottom", "bottom001")]
        .into_iter().map(|(a, b)| (a.into(), b.into())).collect();
    let engine = AvatarEngine::new(bundle, sel).unwrap();
    engine.set_feeling("joy".into(), 0.8).unwrap();
    engine.set_arm(Side::Right, 40.0);
    engine.tick(0.5);
    assert_eq!(engine.render(100, 140).len(), 100 * 140 * 4);
    assert!(engine.missing().is_empty());
    assert!(engine.set_channel("nope".into(), 1.0).is_err());
}
```

- [ ] **Step 2: 실패 확인**

Run: `cd engine && cargo test -p avatar-ffi`
Expected: 오류 — `package ID specification avatar-ffi did not match any packages` (아직 없음)

- [ ] **Step 3: 연결 크레이트**

```toml
# engine/ffi/mobile/Cargo.toml
[package]
name = "avatar-ffi"
version = "0.1.0"
edition = "2021"

[lib]
name = "avatar_ffi"
crate-type = ["lib", "staticlib", "cdylib"]

[[bin]]
name = "uniffi-bindgen"
path = "uniffi-bindgen.rs"

[dependencies]
avatar-engine = { path = "../../core" }
thiserror = { workspace = true }
uniffi = { version = "0.28", features = ["cli"] }
```

```rust
// engine/ffi/mobile/uniffi-bindgen.rs
fn main() {
    uniffi::uniffi_bindgen_main()
}
```

```rust
// engine/ffi/mobile/src/lib.rs
//! The engine for Swift and Kotlin (UniFFI): the core's API behind objects the apps hold.
use std::collections::{BTreeMap, HashMap};
use std::sync::{Arc, Mutex};

uniffi::setup_scaffolding!();

#[derive(Debug, thiserror::Error, uniffi::Error)]
#[uniffi(flat_error)]
pub enum MobileError {
    #[error("{0}")]
    Engine(String),
}

impl From<avatar_engine::EngineError> for MobileError {
    fn from(e: avatar_engine::EngineError) -> Self { MobileError::Engine(e.to_string()) }
}

#[derive(uniffi::Enum, Clone, Copy)]
pub enum Side { Left, Right }

impl From<Side> for avatar_engine::Side {
    fn from(s: Side) -> Self { match s { Side::Left => avatar_engine::Side::Left, Side::Right => avatar_engine::Side::Right } }
}

#[derive(uniffi::Object)]
pub struct AvatarBundle {
    inner: avatar_engine::Bundle,
}

#[uniffi::export]
impl AvatarBundle {
    /// The bundle of its files: path in the bundle -> bytes.
    #[uniffi::constructor]
    pub fn new(files: HashMap<String, Vec<u8>>) -> Result<Arc<Self>, MobileError> {
        Ok(Arc::new(AvatarBundle { inner: avatar_engine::Bundle::from_files(&files)? }))
    }
}

#[derive(uniffi::Object)]
pub struct AvatarEngine {
    inner: Mutex<avatar_engine::AvatarEngine>,
}

#[uniffi::export]
impl AvatarEngine {
    #[uniffi::constructor]
    pub fn new(bundle: Arc<AvatarBundle>, selection: HashMap<String, String>) -> Result<Arc<Self>, MobileError> {
        let selection: BTreeMap<String, String> = selection.into_iter().collect();
        Ok(Arc::new(AvatarEngine { inner: Mutex::new(avatar_engine::AvatarEngine::new(&bundle.inner, &selection)?) }))
    }
    pub fn set_channel(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.inner.lock().unwrap().set_channel(&name, value)?)
    }
    pub fn set_feeling(&self, name: String, value: f32) -> Result<(), MobileError> {
        Ok(self.inner.lock().unwrap().set_feeling(&name, value)?)
    }
    pub fn set_look(&self, x: f32, y: f32, head: f32) { self.inner.lock().unwrap().set_look(x, y, head) }
    pub fn set_arm(&self, side: Side, fore: f32) { self.inner.lock().unwrap().set_arm(side.into(), fore) }
    pub fn set_leg(&self, side: Side, thigh: f32, shin: f32) { self.inner.lock().unwrap().set_leg(side.into(), thigh, shin) }
    pub fn snap(&self) { self.inner.lock().unwrap().snap() }
    pub fn tick(&self, dt: f32) { self.inner.lock().unwrap().tick(dt) }
    /// The shown pose drawn: width x height RGBA (opaque). Copied out of the engine's buffer (UniFFI hands bytes over
    /// by copy).
    pub fn render(&self, width: u32, height: u32) -> Vec<u8> { self.inner.lock().unwrap().render(width, height).to_vec() }
    pub fn missing(&self) -> Vec<String> { self.inner.lock().unwrap().missing().to_vec() }
}
```

`engine/Cargo.toml`의 `members`를 `["core", "ffi/mobile"]`로 늘린다.

- [ ] **Step 4: 통과 확인**

Run: `cd engine && cargo test -p avatar-ffi`
Expected: PASS (1 test)

- [ ] **Step 5: iOS 빌드 스크립트**

```bash
#!/usr/bin/env bash
# engine/scripts/build-ios.sh: the engine for iOS -> engine/apple/AvatarEngine (AvatarFFI.xcframework + Swift)
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build -p avatar-ffi --release --target aarch64-apple-ios
cargo build -p avatar-ffi --release --target aarch64-apple-ios-sim
cargo build -p avatar-ffi --release   # (the host library the bindings are read from)
OUT=apple/AvatarEngine
GEN=target/uniffi-swift
rm -rf "$GEN" "$OUT/AvatarFFI.xcframework" && mkdir -p "$GEN/include" "$OUT/Sources/AvatarEngine"
cargo run -p avatar-ffi --bin uniffi-bindgen -- generate --library target/release/libavatar_ffi.dylib --language swift --out-dir "$GEN"
cp "$GEN/avatar_ffiFFI.h" "$GEN/include/"
cp "$GEN/avatar_ffiFFI.modulemap" "$GEN/include/module.modulemap"
xcodebuild -create-xcframework \
  -library target/aarch64-apple-ios/release/libavatar_ffi.a -headers "$GEN/include" \
  -library target/aarch64-apple-ios-sim/release/libavatar_ffi.a -headers "$GEN/include" \
  -output "$OUT/AvatarFFI.xcframework"
cp "$GEN/avatar_ffi.swift" "$OUT/Sources/AvatarEngine/avatar_ffi.swift"
echo "ios: $OUT"
```

- [ ] **Step 6: Swift 패키지와 시뮬레이터 시험**

```swift
// engine/apple/AvatarEngine/Package.swift
// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "AvatarEngine",
    platforms: [.iOS(.v15)],
    products: [.library(name: "AvatarEngine", targets: ["AvatarEngine"])],
    targets: [
        .binaryTarget(name: "avatar_ffiFFI", path: "AvatarFFI.xcframework"),
        .target(name: "AvatarEngine", dependencies: ["avatar_ffiFFI"]),
        .testTarget(name: "AvatarEngineTests", dependencies: ["AvatarEngine"]),
    ]
)
```

```swift
// engine/apple/AvatarEngine/Tests/AvatarEngineTests/RenderTests.swift
import XCTest
@testable import AvatarEngine

final class RenderTests: XCTestCase {
    /// The bundle written by engine/scripts/fixtures.sh (the simulator reads the Mac's files).
    func bundleFiles() throws -> [String: Data] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../fixtures/out/bundle").standardized
        var files: [String: Data] = [:]
        let walker = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)!
        for case let url as URL in walker where !url.hasDirectoryPath {
            let name = String(url.standardized.path.dropFirst(root.path.count + 1))
            files[name] = try Data(contentsOf: url)
        }
        return files
    }

    func testAPoseIsDrawn() throws {
        let bundle = try AvatarBundle(files: bundleFiles())
        let engine = try AvatarEngine(bundle: bundle, selection: ["faceexpression": "faceexpression001-01", "hair": "hair001",
                                                                  "top": "top003", "bottom": "bottom001"])
        try engine.setFeeling(name: "joy", value: 0.8)
        engine.setArm(side: .right, fore: 40)
        engine.snap()
        let start = Date()
        let frame = engine.render(width: 545, height: 763)
        print("render ms:", Date().timeIntervalSince(start) * 1000)
        XCTAssertEqual(frame.count, 545 * 763 * 4)
        XCTAssertTrue(engine.missing().isEmpty)
    }
}
```

Run: `engine/scripts/build-ios.sh && cd engine/apple/AvatarEngine && xcodebuild test -scheme AvatarEngine -destination 'platform=iOS Simulator,name=iPhone 16'`
Expected: `** TEST SUCCEEDED **`. 시뮬레이터 이름이 없으면 `xcrun simctl list devices available`에서 있는 아이폰 이름으로 바꾼다. `render ms:` 값을 기록한다.

- [ ] **Step 7: 커밋**

```bash
printf 'AvatarFFI.xcframework/\nSources/AvatarEngine/avatar_ffi.swift\n.build/\n' > engine/apple/AvatarEngine/.gitignore
git add engine/Cargo.toml engine/ffi/mobile engine/scripts/build-ios.sh engine/apple/AvatarEngine
git commit -m "Engine for iOS: the core behind Swift objects (UniFFI), built as an xcframework and tested on the simulator"
```

---

### Task 9: 웹 연결 (wasm-bindgen) 과 Node 비교

**Files:**
- Create: `engine/ffi/web/Cargo.toml`, `engine/ffi/web/src/lib.rs`
- Create: `engine/scripts/build-web.sh`
- Create: `engine/web/test/parity.mjs`
- Modify: `engine/Cargo.toml` (`members`에 `ffi/web` 추가)

**Interfaces:**
- Consumes: core API
- Produces (JS): `new BundleBuilder()`, `builder.addFile(name: string, bytes: Uint8Array)`, `builder.build(): Bundle`,
  `new AvatarEngine(bundle, selectionJson: string)`, `setChannel, setFeeling, setLook, setArm(left: boolean, fore), setLeg(left, thigh, shin), snap, tick`,
  `render(width, height): void`, `framePtr(): number`, `frameLen(): number`, `frameCopy(): Uint8Array`, `missing(): string[]`

- [ ] **Step 1: 실패하는 시험 (Node에서 wasm 그림이 맥 Rust 그림과 같은지)**

```js
// engine/web/test/parity.mjs
// The web build draws what the Mac's build draws: each test pose against engine/fixtures/out/native (written by
// the core's render test). usage: node engine/web/test/parity.mjs
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.join(here, '../../fixtures/out');
const wasm = await import(path.join(here, '../pkg-node/avatar_web.js'));
const { BundleBuilder, AvatarEngine } = wasm.default ?? wasm;

const builder = new BundleBuilder();
const walk = (dir) => fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => e.isDirectory() ? walk(path.join(dir, e.name)) : [path.join(dir, e.name)]);
for (const f of walk(path.join(out, 'bundle'))) builder.addFile(path.relative(path.join(out, 'bundle'), f).split(path.sep).join('/'), fs.readFileSync(f));
const bundle = builder.build();
const poses = JSON.parse(fs.readFileSync(path.join(out, 'poses.json'), 'utf8'));
let worst = 0;
for (const id of ['basic', 'coat']) {
  const combo = JSON.parse(fs.readFileSync(path.join(out, 'combos', `${id}.json`), 'utf8'));
  for (const [name, pose] of Object.entries(poses)) {
    const engine = new AvatarEngine(bundle, JSON.stringify(combo.selection));
    for (const [k, v] of Object.entries(pose.face || {})) engine.setChannel(k, v);
    for (const [k, v] of Object.entries(pose.feel || {})) engine.setFeeling(k, v);
    if (pose.look) engine.setLook(pose.look.x || 0, pose.look.y || 0, pose.look.head || 0);
    for (const [s, a] of Object.entries(pose.arms || {})) engine.setArm(s === 'L', a[1]);
    for (const [s, l] of Object.entries(pose.legs || {})) engine.setLeg(s === 'L', l[0], l[1]);
    engine.snap();
    engine.render(545, 763);
    const got = engine.frameCopy();
    const want = fs.readFileSync(path.join(out, 'native', `${id}__${name}.rgba`));
    let differ = 0;
    for (let k = 0; k < want.length; k += 4) {
      const d = Math.max(Math.abs(got[k] - want[k]), Math.abs(got[k + 1] - want[k + 1]), Math.abs(got[k + 2] - want[k + 2]));
      if (d > 2) differ++;
    }
    worst = Math.max(worst, differ / (want.length / 4));
  }
}
console.log('worst', worst);
if (worst > 0.0005) { console.error('the web build draws otherwise'); process.exit(1); }
```

- [ ] **Step 2: 실패 확인**

Run: `node engine/web/test/parity.mjs`
Expected: 오류 — `Cannot find module …/pkg-node/avatar_web.js`

- [ ] **Step 3: 웹 연결 크레이트와 빌드**

```toml
# engine/ffi/web/Cargo.toml
[package]
name = "avatar-web"
version = "0.1.0"
edition = "2021"

[lib]
name = "avatar_web"
crate-type = ["cdylib", "rlib"]

[dependencies]
avatar-engine = { path = "../../core" }
serde_json = { workspace = true }
wasm-bindgen = "0.2"
```

```rust
// engine/ffi/web/src/lib.rs
//! The engine for the web (wasm-bindgen). The frame stays in the wasm memory: framePtr/frameLen view it without a copy.
use std::collections::{BTreeMap, HashMap};
use wasm_bindgen::prelude::*;

fn err(e: impl std::fmt::Display) -> JsError { JsError::new(&e.to_string()) }

#[wasm_bindgen]
pub struct BundleBuilder { files: HashMap<String, Vec<u8>> }

#[wasm_bindgen]
pub struct Bundle { inner: avatar_engine::Bundle }

#[wasm_bindgen]
impl BundleBuilder {
    #[wasm_bindgen(constructor)]
    pub fn new() -> BundleBuilder { BundleBuilder { files: HashMap::new() } }
    #[wasm_bindgen(js_name = addFile)]
    pub fn add_file(&mut self, name: String, bytes: Vec<u8>) { self.files.insert(name, bytes); }
    pub fn build(&self) -> Result<Bundle, JsError> {
        Ok(Bundle { inner: avatar_engine::Bundle::from_files(&self.files).map_err(err)? })
    }
}

#[wasm_bindgen]
pub struct AvatarEngine { inner: avatar_engine::AvatarEngine, len: usize }

fn side(left: bool) -> avatar_engine::Side { if left { avatar_engine::Side::Left } else { avatar_engine::Side::Right } }

#[wasm_bindgen]
impl AvatarEngine {
    #[wasm_bindgen(constructor)]
    pub fn new(bundle: &Bundle, selection_json: &str) -> Result<AvatarEngine, JsError> {
        let selection: BTreeMap<String, String> = serde_json::from_str(selection_json).map_err(err)?;
        Ok(AvatarEngine { inner: avatar_engine::AvatarEngine::new(&bundle.inner, &selection).map_err(err)?, len: 0 })
    }
    #[wasm_bindgen(js_name = setChannel)]
    pub fn set_channel(&mut self, name: &str, value: f32) -> Result<(), JsError> { self.inner.set_channel(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setFeeling)]
    pub fn set_feeling(&mut self, name: &str, value: f32) -> Result<(), JsError> { self.inner.set_feeling(name, value).map_err(err) }
    #[wasm_bindgen(js_name = setLook)]
    pub fn set_look(&mut self, x: f32, y: f32, head: f32) { self.inner.set_look(x, y, head) }
    #[wasm_bindgen(js_name = setArm)]
    pub fn set_arm(&mut self, left: bool, fore: f32) { self.inner.set_arm(side(left), fore) }
    #[wasm_bindgen(js_name = setLeg)]
    pub fn set_leg(&mut self, left: bool, thigh: f32, shin: f32) { self.inner.set_leg(side(left), thigh, shin) }
    pub fn snap(&mut self) { self.inner.snap() }
    pub fn tick(&mut self, dt: f32) { self.inner.tick(dt) }
    pub fn render(&mut self, width: u32, height: u32) { self.len = self.inner.render(width, height).len(); }
    #[wasm_bindgen(js_name = framePtr)]
    pub fn frame_ptr(&mut self) -> usize { self.inner.frame().as_ptr() as usize }
    #[wasm_bindgen(js_name = frameLen)]
    pub fn frame_len(&self) -> usize { self.len }
    #[wasm_bindgen(js_name = frameCopy)]
    pub fn frame_copy(&mut self) -> Vec<u8> { self.inner.frame().to_vec() }
    pub fn missing(&self) -> Vec<String> { self.inner.missing().to_vec() }
}
```

core의 `engine.rs`에 마지막 그림을 다시 그리지 않고 보는 함수를 더한다:

```rust
    /// The last frame drawn (empty before any).
    pub fn frame(&self) -> &[u8] { self.pixmap.as_ref().map_or(&[], |p| p.data()) }
```

```bash
#!/usr/bin/env bash
# engine/scripts/build-web.sh: the engine for the web -> engine/web/pkg (browser) and engine/web/pkg-node (tests)
set -euo pipefail
cd "$(dirname "$0")/.."
command -v wasm-pack >/dev/null || cargo install wasm-pack
wasm-pack build ffi/web --release --target web --out-dir ../../web/pkg
wasm-pack build ffi/web --release --target nodejs --out-dir ../../web/pkg-node
echo "web: web/pkg"
```

`engine/Cargo.toml`의 `members`를 `["core", "ffi/mobile", "ffi/web"]`로 늘린다.

- [ ] **Step 4: 통과 확인**

Run: `engine/scripts/build-web.sh && (cd engine && cargo test -p avatar-engine --test render) && node engine/web/test/parity.mjs`
Expected: `worst 0` 근처, 종료 코드 0

- [ ] **Step 5: 커밋**

```bash
printf 'pkg/\npkg-node/\n' > engine/web/.gitignore
git add engine/Cargo.toml engine/ffi/web engine/core/src/engine.rs engine/scripts/build-web.sh engine/web
git commit -m "Engine for the web: the core in wasm draws what the Mac's build draws, the frame read from wasm memory"
```

---

### Task 10: 웹 예제

**Files:**
- Create: `engine/web/index.html`, `engine/web/main.js`, `engine/scripts/serve-web.sh`

**Interfaces:**
- Consumes: Task 9의 `pkg/avatar_web.js` (`default` init, `BundleBuilder`, `AvatarEngine`), `engine/fixtures/out/bundle`

- [ ] **Step 1: 예제 쓰기**

```html
<!-- engine/web/index.html -->
<!doctype html>
<meta charset="utf-8">
<title>Avatar engine</title>
<style>body { font: 14px sans-serif; margin: 16px } canvas { width: 272px; height: 381px; border: 1px solid #ddd }
label { display: block; margin: 6px 0 }</style>
<canvas id="view" width="545" height="763"></canvas>
<label>기쁨 <input id="joy" type="range" min="0" max="1" step="0.01" value="0"></label>
<label>시선 좌우 <input id="gaze" type="range" min="-1" max="1" step="0.01" value="0"></label>
<label>오른팔 접기 <input id="arm" type="range" min="0" max="150" step="1" value="0"></label>
<div id="ms"></div>
<script type="module" src="./main.js"></script>
```

```js
// engine/web/main.js
import init, { BundleBuilder, AvatarEngine } from './pkg/avatar_web.js';

const selection = { faceexpression: 'faceexpression001-01', hair: 'hair001', top: 'top003', bottom: 'bottom001' };
const wasm = await init();
const manifest = await (await fetch('bundle/manifest.json')).json();
const files = ['manifest.json', 'catalog.json', 'shared.json', ...Object.values(manifest.items).map((i) => i.file)];
const builder = new BundleBuilder();
for (const f of files) builder.addFile(f, new Uint8Array(await (await fetch('bundle/' + f)).arrayBuffer()));
const engine = new AvatarEngine(builder.build(), JSON.stringify(selection));
const canvas = document.getElementById('view');
const ctx = canvas.getContext('2d');
const $ = (id) => document.getElementById(id);
let last = performance.now();
const loop = (now) => {
  engine.setFeeling('joy', +$('joy').value);
  engine.setLook(+$('gaze').value, 0, 1);
  engine.setArm(false, +$('arm').value);
  engine.tick((now - last) / 1000);
  last = now;
  const t = performance.now();
  engine.render(canvas.width, canvas.height);
  const pixels = new Uint8ClampedArray(wasm.memory.buffer, engine.framePtr(), engine.frameLen());
  ctx.putImageData(new ImageData(pixels, canvas.width, canvas.height), 0, 0);
  $('ms').textContent = `계산·그리기 ${(performance.now() - t).toFixed(1)} ms`;
  requestAnimationFrame(loop);
};
requestAnimationFrame(loop);
```

```bash
#!/usr/bin/env bash
# engine/scripts/serve-web.sh: the web example on http://127.0.0.1:8790 (the bundle from engine/fixtures/out)
set -euo pipefail
cd "$(dirname "$0")/../web"
ln -sfn ../fixtures/out/bundle bundle
python3 -m http.server 8790
```

- [ ] **Step 2: 실행 확인**

Run: `engine/scripts/build-web.sh && engine/scripts/serve-web.sh` (백그라운드), 그 뒤 `curl -s http://127.0.0.1:8790/ | head -3`
Expected: HTML이 나온다. 브라우저 화면(아바타, 슬라이더, ms 표시)은 사용자가 http://127.0.0.1:8790 에서 확인한다.

- [ ] **Step 3: 커밋**

```bash
printf 'bundle\n' >> engine/web/.gitignore
git add engine/web/index.html engine/web/main.js engine/web/.gitignore engine/scripts/serve-web.sh
git commit -m "Engine web example: the avatar drawn in a canvas every frame, sliders for joy, the gaze and the right elbow"
```

---

### Task 11: iOS 예제 앱

**Files:**
- Create: `engine/apple/Example/project.yml`, `engine/apple/Example/Sources/ExampleApp.swift`, `engine/apple/Example/Sources/ContentView.swift`

**Interfaces:**
- Consumes: Task 8의 Swift 패키지 `AvatarEngine`, `engine/fixtures/out/bundle` (앱 리소스로 복사)

- [ ] **Step 1: XcodeGen 준비**

Run: `command -v xcodegen || brew install xcodegen`
Expected: `xcodegen` 경로가 나온다.

- [ ] **Step 2: 프로젝트와 화면**

```yaml
# engine/apple/Example/project.yml
name: AvatarExample
options:
  bundleIdPrefix: dev.avatar
  deploymentTarget: { iOS: "15.0" }
packages:
  AvatarEngine: { path: ../AvatarEngine }
targets:
  AvatarExample:
    type: application
    platform: iOS
    sources: [Sources]
    resources:
      - path: ../../fixtures/out/bundle
        type: folder
    dependencies:
      - package: AvatarEngine
    info:
      path: Sources/Info.plist
      properties: { UILaunchScreen: {} }
```

```swift
// engine/apple/Example/Sources/ExampleApp.swift
import SwiftUI

@main
struct ExampleApp: App {
    var body: some Scene { WindowGroup { ContentView() } }
}
```

```swift
// engine/apple/Example/Sources/ContentView.swift
import AvatarEngine
import SwiftUI

final class Avatar: ObservableObject {
    let engine: AvatarEngine
    @Published var image: CGImage?
    @Published var ms: Double = 0
    var joy: Float = 0, gaze: Float = 0, arm: Float = 0
    private var last = Date()
    let width: UInt32 = 545, height: UInt32 = 763

    init() {
        let root = Bundle.main.url(forResource: "bundle", withExtension: nil)!
        var files: [String: Data] = [:]
        for case let url as URL in FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)! where !url.hasDirectoryPath {
            files[String(url.standardized.path.dropFirst(root.standardized.path.count + 1))] = try! Data(contentsOf: url)
        }
        engine = try! AvatarEngine(bundle: try! AvatarBundle(files: files),
                                   selection: ["faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"])
    }

    func frame() {
        try? engine.setFeeling(name: "joy", value: joy)
        engine.setLook(x: gaze, y: 0, head: 1)
        engine.setArm(side: .right, fore: arm)
        let now = Date()
        engine.tick(dt: Float(now.timeIntervalSince(last)))
        last = now
        let t = Date()
        let data = engine.render(width: width, height: height)
        ms = Date().timeIntervalSince(t) * 1000
        let provider = CGDataProvider(data: data as CFData)!
        image = CGImage(width: Int(width), height: Int(height), bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: Int(width) * 4,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                        provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }
}

struct ContentView: View {
    @StateObject var avatar = Avatar()
    @State var joy = 0.0, gaze = 0.0, arm = 0.0

    var body: some View {
        VStack {
            TimelineView(.animation) { context in
                Group {
                    if let image = avatar.image { Image(decorative: image, scale: 2) } else { Color.white }
                }
                .onChange(of: context.date) { _ in avatar.frame() }
            }
            .frame(width: 272, height: 381)
            Slider(value: $joy, in: 0...1) { Text("기쁨") }.onChange(of: joy) { avatar.joy = Float($0) }
            Slider(value: $gaze, in: -1...1) { Text("시선") }.onChange(of: gaze) { avatar.gaze = Float($0) }
            Slider(value: $arm, in: 0...150) { Text("오른팔") }.onChange(of: arm) { avatar.arm = Float($0) }
            Text(String(format: "계산·그리기 %.1f ms", avatar.ms))
        }
        .padding()
    }
}
```

- [ ] **Step 3: 시뮬레이터 빌드**

Run: `cd engine/apple/Example && xcodegen generate && xcodebuild -project AvatarExample.xcodeproj -scheme AvatarExample -destination 'platform=iOS Simulator,name=iPhone 16' build`
Expected: `** BUILD SUCCEEDED **`. 화면 확인과 실제 아이폰에서의 ms 측정은 사용자가 한다(Xcode에서 실행).

- [ ] **Step 4: 커밋**

```bash
printf 'AvatarExample.xcodeproj/\nSources/Info.plist\n' > engine/apple/Example/.gitignore
git add engine/apple/Example
git commit -m "Engine iOS example: the avatar drawn every frame in SwiftUI with sliders for joy, the gaze and the right elbow"
```

---

### Task 12: Android 연결과 예제 앱

**Files:**
- Create: `engine/scripts/build-android.sh`
- Create: `engine/android/settings.gradle.kts`, `engine/android/build.gradle.kts`, `engine/android/gradle.properties`,
  `engine/android/app/build.gradle.kts`, `engine/android/app/src/main/AndroidManifest.xml`,
  `engine/android/app/src/main/java/dev/avatar/example/MainActivity.kt`

**Interfaces:**
- Consumes: Task 8의 `avatar-ffi`(Kotlin 생성물 `uniffi.avatar_ffi.*`), `engine/fixtures/out/bundle`

- [ ] **Step 1: 도구 준비**

Run:
```bash
command -v cargo-ndk || cargo install cargo-ndk
command -v gradle || brew install gradle
export ANDROID_HOME="$HOME/Library/Android/sdk"
export ANDROID_NDK_HOME="$ANDROID_HOME/ndk/$(ls "$ANDROID_HOME/ndk" | sort -V | tail -1)"
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"   # (Gradle은 Java 17~21에서 돈다)
"$JAVA_HOME/bin/java" -version
```
Expected: Java 17 또는 21. Android Studio가 없으면 `brew install openjdk@21`로 받고 `JAVA_HOME`을 그 경로로 둔다.

- [ ] **Step 2: 빌드 스크립트**

```bash
#!/usr/bin/env bash
# engine/scripts/build-android.sh: the engine for Android -> engine/android/app (jniLibs, Kotlin bindings, assets)
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export ANDROID_NDK_HOME="${ANDROID_NDK_HOME:-$ANDROID_HOME/ndk/$(ls "$ANDROID_HOME/ndk" | sort -V | tail -1)}"
APP=android/app/src/main
cargo ndk -t arm64-v8a -t armeabi-v7a -t x86_64 -o "$APP/jniLibs" build -p avatar-ffi --release
cargo build -p avatar-ffi --release
cargo run -p avatar-ffi --bin uniffi-bindgen -- generate --library target/release/libavatar_ffi.dylib --language kotlin --out-dir "$APP/java"
rm -rf "$APP/assets/bundle" && mkdir -p "$APP/assets" && cp -R fixtures/out/bundle "$APP/assets/bundle"
echo "android: $APP"
```

- [ ] **Step 3: Gradle 프로젝트**

```kotlin
// engine/android/settings.gradle.kts
pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement { repositories { google(); mavenCentral() } }
rootProject.name = "AvatarExample"
include(":app")
```

```kotlin
// engine/android/build.gradle.kts
plugins {
    id("com.android.application") version "8.7.3" apply false
    id("org.jetbrains.kotlin.android") version "2.0.21" apply false
}
```

```properties
# engine/android/gradle.properties
android.useAndroidX=true
org.gradle.jvmargs=-Xmx2g
```

```kotlin
// engine/android/app/build.gradle.kts
plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "dev.avatar.example"
    compileSdk = 35
    defaultConfig {
        applicationId = "dev.avatar.example"
        minSdk = 24
        targetSdk = 35
        versionCode = 1
        versionName = "0.1"
    }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
}

dependencies {
    implementation("net.java.dev.jna:jna:5.15.0@aar")
}
```

```xml
<!-- engine/android/app/src/main/AndroidManifest.xml -->
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="Avatar engine">
        <activity android:name=".MainActivity" android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
```

```kotlin
// engine/android/app/src/main/java/dev/avatar/example/MainActivity.kt
package dev.avatar.example

import android.app.Activity
import android.graphics.Bitmap
import android.os.Bundle
import android.view.Choreographer
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.SeekBar
import android.widget.TextView
import java.nio.ByteBuffer
import uniffi.avatar_ffi.AvatarBundle
import uniffi.avatar_ffi.AvatarEngine
import uniffi.avatar_ffi.Side

class MainActivity : Activity(), Choreographer.FrameCallback {
    private lateinit var engine: AvatarEngine
    private lateinit var view: ImageView
    private lateinit var ms: TextView
    private val bitmap = Bitmap.createBitmap(545, 763, Bitmap.Config.ARGB_8888)
    private var joy = 0f; private var gaze = 0f; private var arm = 0f
    private var last = 0L

    private fun bundleFiles(dir: String = "bundle", base: String = ""): Map<String, ByteArray> =
        assets.list(dir)!!.flatMap { name ->
            val path = "$dir/$name"
            val inner = assets.list(path)!!
            if (inner.isEmpty()) listOf((if (base.isEmpty()) name else "$base/$name") to assets.open(path).readBytes())
            else bundleFiles(path, if (base.isEmpty()) name else "$base/$name").toList()
        }.toMap()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        engine = AvatarEngine(AvatarBundle(bundleFiles()), mapOf("faceexpression" to "faceexpression001-01",
            "hair" to "hair001", "top" to "top003", "bottom" to "bottom001"))
        view = ImageView(this)
        ms = TextView(this)
        fun slider(max: Int, set: (Int) -> Unit) = SeekBar(this).apply {
            this.max = max
            setOnSeekBarChangeListener(object : SeekBar.OnSeekBarChangeListener {
                override fun onProgressChanged(s: SeekBar, p: Int, u: Boolean) = set(p)
                override fun onStartTrackingTouch(s: SeekBar) {}
                override fun onStopTrackingTouch(s: SeekBar) {}
            })
        }
        setContentView(LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(view, LinearLayout.LayoutParams(-1, 0, 1f))
            addView(slider(100) { joy = it / 100f })
            addView(slider(200) { gaze = it / 100f - 1f })
            addView(slider(150) { arm = it.toFloat() })
            addView(ms)
        })
        Choreographer.getInstance().postFrameCallback(this)
    }

    override fun doFrame(frameTimeNanos: Long) {
        engine.setFeeling("joy", joy)
        engine.setLook(gaze, 0f, 1f)
        engine.setArm(Side.RIGHT, arm)
        engine.tick(if (last == 0L) 0f else (frameTimeNanos - last) / 1e9f)
        last = frameTimeNanos
        val t = System.nanoTime()
        val pixels = engine.render(545u, 763u)
        bitmap.copyPixelsFromBuffer(ByteBuffer.wrap(pixels))  // RGBA, opaque: as ARGB_8888 keeps it in memory
        ms.text = "계산·그리기 %.1f ms".format((System.nanoTime() - t) / 1e6)
        view.setImageBitmap(bitmap)
        Choreographer.getInstance().postFrameCallback(this)
    }
}
```

UniFFI 0.28의 Kotlin 생성물은 `render`를 `ByteArray`로, `UInt`를 `UInt`로 받는다. 생성된 `avatar_ffi.kt`에서 실제 시그니처를 열어 보고
`render(545u, 763u)`, `setArm(Side.RIGHT, …)` 호출이 맞지 않으면 생성물에 맞춘다.

- [ ] **Step 4: 빌드**

Run:
```bash
engine/scripts/build-android.sh
cd engine/android && gradle wrapper --gradle-version 8.11.1 && ./gradlew assembleDebug
```
Expected: `BUILD SUCCESSFUL`, `app/build/outputs/apk/debug/app-debug.apk`. 에뮬레이터가 있으면(`$ANDROID_HOME/emulator/emulator -list-avds`)
`adb install` 후 실행해 뜨는지만 본다. 화면과 실제 기기 ms는 사용자가 확인한다.

- [ ] **Step 5: 커밋**

```bash
printf 'app/src/main/jniLibs/\napp/src/main/java/uniffi/\napp/src/main/assets/bundle/\n.gradle/\nbuild/\napp/build/\nlocal.properties\n' > engine/android/.gitignore
git add engine/scripts/build-android.sh engine/android
git commit -m "Engine for Android: the core behind Kotlin objects (UniFFI, JNA) in an example app with the same sliders"
```

---

### Task 13: README와 잰 숫자

**Files:**
- Create: `engine/README.md`
- Modify: `docs/face-acting.md` (`## 단계` 표의 6단계 줄)

- [ ] **Step 1: README 쓰기**

```markdown
# 아바타 엔진 (시험판)

설계: `docs/superpowers/specs/2026-10-03-engine-package-slice-design.md` · 계획: `docs/superpowers/plans/2026-10-03-engine-package-slice.md`

## 만들기
| 할 일 | 명령 |
|---|---|
| 묶음과 기준 | `engine/scripts/fixtures.sh` |
| 시험(맥) | `cd engine && cargo test` |
| 웹 | `engine/scripts/build-web.sh`, `engine/scripts/serve-web.sh` → http://127.0.0.1:8790 |
| iOS | `engine/scripts/build-ios.sh`, `cd engine/apple/Example && xcodegen generate` 후 Xcode로 실행 |
| Android | `engine/scripts/build-android.sh`, `cd engine/android && ./gradlew assembleDebug` |

## 잰 숫자 (545×763, 기본 조합)
| 항목 | 값 |
|---|---|
| 묶음 크기(시험 조합 다섯의 아이템) | Task 2 Step 5의 값 |
| 기준 그림과의 차이(가장 큰 것) | Task 7 Step 4의 값 |
| 맥(시험) 프레임당 | `cargo test --release` 출력 |
| iOS 시뮬레이터 프레임당 | Task 8 Step 6의 `render ms` |
| 아이폰 / Android 기기 / 브라우저 | 사용자가 예제 앱에서 잰 값 |
```

표의 "…의 값" 칸은 해당 Step에서 기록한 실제 숫자로 채운다. 기기 값은 비워 두고 사용자에게 받는다.

- [ ] **Step 2: 가이드의 단계 표 고치기**

`docs/face-acting.md`의 `| 6 | 실시간 엔진(Rust + ThorVG → 웹 WASM·iOS·Android) | |` 줄을 다음으로 바꾼다:

```markdown
| 6 | 실시간 엔진: Rust + tiny-skia 시험판(아이템별 묶음 조립, 계산, 그리기, iOS·Android·웹 예제). `engine/README.md` | 시험판 |
```

- [ ] **Step 3: 전체 확인과 커밋**

Run: `cd engine && cargo test && cd .. && .venv/bin/python -m pytest tests/test_engine_bundle.py -q -p no:cacheprovider`
Expected: 모두 PASS

```bash
git add engine/README.md docs/face-acting.md
git commit -m "Engine: how to build and run the slice on each platform, and the numbers measured"
```
