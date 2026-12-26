"""Build the pose rig lab (the studio's 테스트 > 리깅 테스트 tab): solve the skeleton of the designer's base pose and
its poses (poses/), put the studio's motions on it (studio_motions.py: the face 인상 1 and the body per motion), convert
some studio outfits to parts v2 (parts_v2.py, docs/parts-v2.md: 상의 선택), and write the page to catalog/rig_test/index.html (the studio serves it at /rig-test/; the Mac app has catalog/ in it).

    .venv/bin/python tools/pose_rig_lab/build.py              # everything (the studio's motions take a few minutes)
    .venv/bin/python tools/pose_rig_lab/build.py --page-only  # page.html changed: the studio's motions as last built

The studio's motions are read from the test catalog (tests/fixtures/catalog) without the designers' own motions, so
the page does not change with the catalog loaded on this Mac. The outfits are read from the catalog in use (or
AVATAR_CATALOG_DIR), which has to have them all: top035-037 are new in 0.54. The page embeds the base's parts, the skeleton (bones,
pivots), each pose's angles/offsets/draw order, and each pose file's own SVG for comparison."""
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from solve import solve  # noqa: E402

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
POSES = HERE / "poses"
BASE = "베이직"
OUT = ROOT / "catalog" / "rig_test" / "index.html"
FACE = ROOT / "build" / "rig_test_studio_motions.json"  # the studio's motions as last exported (--page-only reads it)
PARTS_V2 = ROOT / "build" / "rig_test_parts_v2.json"     # the outfits converted to parts v2 (parts_v2.py), as last made
HIP_WIDTHS = HERE / "hip_widths.json"  # each bottom's 엉덩이 폭 as chosen on the page (the studio's PUT /api/rig-test/hips)
V2_LIST = ROOT / "catalog" / "rig_test" / "v2_items.json"  # the outfits converted, for the studio's 편집 (상의 · 하의: v1 / v2)
SPITEMS_V2 = HERE / "spitems_v2"  # each special item covering the body (body, feet, tail), its catalog drawing
SHOES_V2 = HERE / "shoes_v2"  # each shoe drawn from the front as the sample's (shoes_L, shoes_R; data-boot: its top, a boot's; data-over: over long trousers too)
SOCKS_V2 = HERE / "socks_v2"  # the socks drawn anew from the front (a group a foot, data-top: the height of its top)
SETUPS_V2 = HERE / "setups_v2"  # the one-piece outfits: top and bottom as drawn, in two at the waist, shoes and socks from the front (one svg each)
PART_OVERRIDES = HERE / "part_overrides.json"  # the pieces the designer replaced (the page's 조각 card, PUT /api/rig-test/parts)
PARTS_EDIT = HERE / "parts_edit.js"            # the 조각 card's script, put into the page
JOINT_RULES_V2 = HERE / "joint_rules_v2.json"  # the 각도 룰 saved on the page (PUT /api/rig-test/rules); none: joints free
ITEM_RULES = HERE / "item_rules.json"  # each outfit's own 다리 허용 범위 (a skirt's; PUT /api/rig-test/item-rules); none: the default
TOP_FITS = HERE / "top_fits.json"  # each top's own 길이 · 밑단 폭 · 치마와 입을 때 (의상 조정; PUT /api/rig-test/top-fits); none: length as drawn, width by itself, tucked
# the outfits worn as parts v2: every top and every bottom (bottom012, a knit of too many points, from its drawing with
# the stitches as plain rows: bottoms_v2/). A skirt is all on the pelvis, the legs under it within its 다리 허용 범위
# (item_rules.json)
V2_ITEMS = [f"top/top{i:03d}" for i in range(1, 38)] + [f"bottom/bottom{i:03d}" for i in range(1, 35)]
V2_ADDED = HERE / "v2_added.json"  # those drawn since, put in by the studio's 시안 → 반영 (studio_server.adopt_draft)
if V2_ADDED.exists():
    V2_ITEMS += json.loads(V2_ADDED.read_text())
V2_SETUPS = [f"{slot}/{f.stem}" for f in sorted(SETUPS_V2.glob("*.svg")) for slot in ("top", "bottom")]  # (each one-piece outfit in two at the waist)


def shoes_v2(files=None):
    """{"shoes/<id>": {"L", "R": its markup, "boot": the height of a boot's top, or None, "over": over long trousers too}}"""
    out = {}
    for f in files or sorted([*SHOES_V2.glob("*.svg"), *SETUPS_V2.glob("*.svg")]):
        got = {g.group(1): g for g in re.finditer(r'<g id="shoes_([LR])"([^>]*)>(.*?)</g>', f.read_text(), re.S)}
        boot = re.search(r'data-boot="([\d.]+)"', got["L"].group(2))
        out[f"shoes/{f.stem}"] = {sd: f"<g data-shoe=\"{sd}\"{re.sub(r' data-(boot|over)="[^"]*"', '', g.group(2))}>{g.group(3).strip()}</g>" for sd, g in got.items()} | \
            {"boot": float(boot.group(1)) if boot else None, "over": "data-over" in got["L"].group(2)}
    return out


def as_paths(markup):
    """A drawing's shapes as filled paths of M L C Q Z in its own space, circles, strokes and transforms worked in: the
    page moves their points (sockAt)."""
    sys.path.insert(0, str(ROOT / "pipeline"))
    import parts_v2_legs
    import parts_v2_lottie as lottie
    out = []

    def walk(e, m):
        m = lottie.mul(m, lottie.transform(e.get("transform") or ""))
        for c in e:
            walk(c, m)
        if e.tag == "g":
            return
        p, stroke = lottie.to_path(lottie.outline_d(e), m), e.get("stroke")
        paint, alpha = (stroke, e.get("stroke-opacity")) if stroke else (e.get("fill"), e.get("fill-opacity"))
        if stroke:
            p = lottie.stroked(p, float(e.get("stroke-width")))
        out.append(f'<path d="{parts_v2_legs.d_of(p)}" fill="{paint}"' + (f' fill-opacity="{alpha}"' if alpha else "") + "/>")
    walk(ET.fromstring(markup), lottie.IDENTITY)
    return "".join(out)


def socks_v2(files=None):
    """{"socks/<id>": {"L", "R": its markup, "boot": the height of its top (the page draws one as a boot; "bootR": the right one's), "fill": its colour,
    "up": [[y, colour], ...] of one reaching the knee: the bare leg from y down in the colour, each over the last;
    of the others "bend": {"L", "R": its shapes as paths, to be bent with the leg}}}"""
    out = {}
    for f in files or sorted([*SOCKS_V2.glob("*.svg"), *SETUPS_V2.glob("*.svg")]):
        got = {g.group(1): g for g in re.finditer(r'<g id="socks_([LR])" data-top="([\d.]+)"(?: data-up="([^"]*)")?([^>]*)>(.*?)</g>', f.read_text(), re.S)}
        if not got:  # (a one-piece outfit without socks)
            continue
        drawn = {sd: f'<g data-sock="{sd}"{g.group(4)}>{g.group(5).strip()}</g>' for sd, g in got.items()}
        out[f"socks/{f.stem}"] = drawn | \
            {"boot": float(got["L"].group(2)), "bootR": float(got["R"].group(2)), "fill": re.search(r'fill="(#\w+)"', got["L"].group(5)).group(1)} | \
            ({"up": [[float(y), c] for y, c in re.findall(r"(\S+) (\S+)", got["L"].group(3))]} if got["L"].group(3) else
             {"bend": {sd: as_paths(drawn[sd]) for sd in "LR"}})
    return out


NECK = (99.95, 4.65)  # the lab's neck: its middle and half its width
NECK_DOWN, SKIN_TOP = 0.35, 142.4  # px under the shoulder's crest the hole starts (along it: a sliver); the body's own shoulders, no skin over them


def necks_v2(items=None):
    """{"top/<item>": [clear, skin]}: the hole a top's neck is, on its torso: clear, it and up between the neck's sides, where
    no sleeve lies (a lifted arm's round shoulder came over the neck there: a step in a round one, half of top027's V);
    skin, the hole of one wider than the lab's neck, down a little under the cloth ("": none), painted as skin: with the
    sleeve out of it the background showed beside the neck (top015, 035)"""
    sys.path[:0] = [str(ROOT / "pipeline")]
    import pathops
    import splitting
    cut, whole, out = pathops.PathOp.DIFFERENCE, pathops.PathOp.UNION, {}
    for it in json.loads(PARTS_V2.read_text()) if items is None else items:
        cloth = pathops.Path()
        for p in it["pieces"] if it["id"].startswith("top/") else ():
            if p["bone"] == "torso" and p.get("fill") not in (None, "none") and float(p.get("fill-opacity") or 1) * float(p.get("opacity") or 1) == 1:
                cloth = pathops.op(cloth, splitting._to_pathops(p["d"], p.get("fill-rule"), (0, 0)), whole)
        tops = {}
        for k in range(-48, 49):
            x = NECK[0] + k / 4
            strip = pathops.op(cloth, splitting._polygon([(x - .05, 100), (x + .05, 100), (x + .05, 175), (x - .05, 175)]), pathops.PathOp.INTERSECTION)
            if list(strip):
                tops[x] = strip.bounds[1]
        sides = []
        for near in ([x for x in tops if x < NECK[0]][::-1], [x for x in tops if x > NECK[0]]):
            high = min((tops[x] for x in near), default=0)
            sides.append(next(((x, tops[x]) for x in near if tops[x] <= high + 0.4), None))  # (the neck's side: the first as high as the shoulder)
        if None in sides or NECK[0] not in tops or tops[NECK[0]] - max(y for _, y in sides) < 0.5:
            continue  # (no hole: a collar up round the neck, a top drawn flat across)
        (x0, y0), (x1, y1), (a, b) = *sides, (NECK[0] - NECK[1], NECK[0] + NECK[1])
        y0, y1 = y0 + NECK_DOWN, y1 + NECK_DOWN
        low = [(x1, max(y1, SKIN_TOP)), (x1, 175), (x0, 175), (x0, max(y0, SKIN_TOP))]
        up = [(max(a, x0), low[3][1]), (max(a, x0), 120), (min(b, x1), 120), (min(b, x1), low[0][1])]
        clear, skin = ("".join(splitting._d(c, (0, 0)) for c in pathops.op(splitting._polygon(p), cloth, cut).contours
                               if c.bounds[0] < NECK[0] < c.bounds[2] and c.bounds[3] < 170) for p in (up + low, low))
        out[it["id"]] = [clear, skin if x0 < a - 0.5 or x1 > b + 0.5 else ""]
    return out


def bellies_v2():
    """{"top/<setup>": markup}: a suit's round belly, wider than a body between its arms may be (the converter gave what was
    past the arm's line to the sleeves): whole on the torso, over it and the hips, under the arms"""
    return {f"top/{f.stem}": g.group(1).strip() for f in sorted(SETUPS_V2.glob("*.svg"))
            if (g := re.search(r'<g id="belly">(.*?)</g>', f.read_text(), re.S))}


def spitems_v2():
    """{"<id>": {"feet", "tail", "body": its markup ("": none), "foot": the height it stands on and leans about, "pivot": its
    tail's, "over": in front of the head}}: the special items covering the whole body, as drawn (the page: special)"""
    out = {}
    for f in sorted(SPITEMS_V2.glob("*.svg")):
        got = {g.group(1): g for g in re.finditer(r'<g id="(\w+)"([^>]*)>(.*?)</g>', f.read_text(), re.S)}
        body, tail = got["body"].group(2), got.get("tail")
        out[f.stem] = {k: got[k].group(3).strip() if k in got else "" for k in ("feet", "tail", "body")} | \
            {"foot": float(re.search(r'data-foot="([\d.]+)"', body).group(1)), "over": "data-over" in body,
             "pivot": [float(v) for v in re.search(r'data-pivot="([\d. ]+)"', tail.group(2)).group(1).split()] if tail else None}
    return out


def studio_motions():
    with tempfile.TemporaryDirectory() as empty:
        env = {**os.environ, "AVATAR_CATALOG_DIR": str(ROOT / "tests" / "fixtures" / "catalog"),
               "AVATAR_USER_MOTIONS_DIR": empty}
        FACE.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, str(HERE / "studio_motions.py"), str(FACE)], cwd=ROOT, env=env, check=True)
    outfits_v2()


def outfits_v2():
    """The outfits converted, from the catalog in use."""
    sys.path.insert(0, str(ROOT / "pipeline"))
    import catalog_store
    folder = catalog_store.active()
    slots = json.loads((folder / "catalog.json").read_text())["slots"] if folder else {}
    there = {f"{slot}/{it['id']}" for slot, s in slots.items() for it in s["items"]}
    missing = [k for k in [*V2_ITEMS, *(f"setup/{f.stem}" for f in SETUPS_V2.glob("*.svg"))] if k not in there]
    if missing:
        sys.exit(f"지금 카탈로그에 v2로 바꿀 옷이 없습니다: {', '.join(missing[:5])}. 0.54 이상의 카탈로그를 불러온 뒤 다시 실행하세요.")
    subprocess.run([sys.executable, str(HERE / "parts_v2.py"), str(PARTS_V2), *V2_ITEMS, *V2_SETUPS], cwd=ROOT, check=True)


def main(page_only=False):
    if not page_only or not FACE.exists() or not PARTS_V2.exists():
        studio_motions()
    base = POSES / f"{BASE}.svg"
    poses = sorted(p for p in POSES.glob("*.svg") if p != base)
    rig = solve(str(base), [str(p) for p in poses])
    rig["originals"] = {p.stem: p.read_text() for p in [base, *poses]}
    page = (HERE / "page.html").read_text()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(page.replace("/*RIG*/null", json.dumps(rig, ensure_ascii=False))
                   .replace("/*STUDIO_FACE*/null", FACE.read_text())
                   .replace("/*PARTS_V2*/null", PARTS_V2.read_text())
                   .replace("/*HIP_WIDTHS*/null", HIP_WIDTHS.read_text())
                   .replace("/*PART_OVERRIDES*/null", PART_OVERRIDES.read_text() if PART_OVERRIDES.exists() else "{}")
                   .replace("/*JOINT_RULES_V2*/null", JOINT_RULES_V2.read_text() if JOINT_RULES_V2.exists() else "null")
                   .replace("/*ITEM_RULES*/null", ITEM_RULES.read_text() if ITEM_RULES.exists() else "{}")
                   .replace("/*SHOES_V2*/null", json.dumps(shoes_v2()))
                   .replace("/*SOCKS_V2*/null", json.dumps(socks_v2()))
                   .replace("/*NECKS_V2*/null", json.dumps(necks_v2()))
                   .replace("/*BELLIES_V2*/null", json.dumps(bellies_v2()))
                   .replace("/*SPITEMS_V2*/null", json.dumps(spitems_v2()))
                   .replace("/*TOP_FITS*/null", TOP_FITS.read_text() if TOP_FITS.exists() else "{}")
                   .replace("/*PARTS_EDIT_JS*/", PARTS_EDIT.read_text()))
    V2_LIST.write_text(json.dumps([*V2_ITEMS, *(f"{slot}/{f.stem}" for slot, at in (("setup", SETUPS_V2), ("shoes", SHOES_V2), ("socks", SOCKS_V2), ("spitem", SPITEMS_V2)) for f in sorted(at.glob("*.svg")))]) + "\n")
    print(OUT, f"{OUT.stat().st_size // 1024} KB")
    for n, p in rig["poses"].items():
        big = {b: g for b, g in p["gaps"].items() if g > 0.5}
        if big:
            print(f"  {n}: joints off their pivot (px) {big}")


if __name__ == "__main__":
    main("--page-only" in sys.argv[1:])
