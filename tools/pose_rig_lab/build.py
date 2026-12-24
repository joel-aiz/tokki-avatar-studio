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
SHOES_V2 = HERE / "shoes_v2"  # each shoe drawn from the front as the sample's (shoes_L, shoes_R; data-boot: its top, a boot's; data-over: over long trousers too)
SOCKS_V2 = HERE / "socks_v2"  # the socks drawn anew from the front (a group a foot, data-top: the height of its top)
PART_OVERRIDES = HERE / "part_overrides.json"  # the pieces the designer replaced (the page's 조각 card, PUT /api/rig-test/parts)
PARTS_EDIT = HERE / "parts_edit.js"            # the 조각 card's script, put into the page
JOINT_RULES_V2 = HERE / "joint_rules_v2.json"  # the 각도 룰 saved on the page (PUT /api/rig-test/rules); none: joints free
ITEM_RULES = HERE / "item_rules.json"  # each outfit's own 다리 허용 범위 (a skirt's; PUT /api/rig-test/item-rules); none: the default
TOP_FITS = HERE / "top_fits.json"  # each top's own 길이 · 밑단 폭 · 치마와 입을 때 (의상 조정; PUT /api/rig-test/top-fits); none: length as drawn, width by itself, tucked
# the outfits worn as parts v2: every top and every bottom but bottom012 (too many points: legfix, kept as drawn). A
# skirt is all on the pelvis, the legs under it within its 다리 허용 범위 (item_rules.json)
V2_SKIPPED = {"bottom012"}
V2_ITEMS = [f"top/top{i:03d}" for i in range(1, 38)] + \
    [f"bottom/bottom{i:03d}" for i in range(1, 35) if f"bottom{i:03d}" not in V2_SKIPPED]


def shoes_v2():
    """{"shoes/<id>": {"L", "R": its markup, "boot": the height of a boot's top, or None, "over": over long trousers too}}"""
    out = {}
    for f in sorted(SHOES_V2.glob("*.svg")):
        got = {g.group(1): g for g in re.finditer(r'<g id="shoes_([LR])"([^>]*)>(.*?)</g>', f.read_text(), re.S)}
        boot = re.search(r'data-boot="([\d.]+)"', got["L"].group(2))
        out[f"shoes/{f.stem}"] = {sd: f"<g data-shoe=\"{sd}\"{re.sub(r' data-(boot|over)="[^"]*"', '', g.group(2))}>{g.group(3).strip()}</g>" for sd, g in got.items()} | \
            {"boot": float(boot.group(1)) if boot else None, "over": "data-over" in got["L"].group(2)}
    return out


def socks_v2():
    """{"socks/<id>": {"L", "R": its markup, "boot": the height of its top (the page draws one as a boot; "bootR": the right one's), "fill": its colour,
    "up": [[y, colour], ...] of one reaching the knee: the bare leg from y down in the colour, each over the last}}"""
    out = {}
    for f in sorted(SOCKS_V2.glob("*.svg")):
        got = {g.group(1): g for g in re.finditer(r'<g id="socks_([LR])" data-top="([\d.]+)"(?: data-up="([^"]*)")?([^>]*)>(.*?)</g>', f.read_text(), re.S)}
        out[f"socks/{f.stem}"] = {sd: f'<g data-sock="{sd}"{g.group(4)}>{g.group(5).strip()}</g>' for sd, g in got.items()} | \
            {"boot": float(got["L"].group(2)), "bootR": float(got["R"].group(2)), "fill": re.search(r'fill="(#\w+)"', got["L"].group(5)).group(1)} | \
            ({"up": [[float(y), c] for y, c in re.findall(r"(\S+) (\S+)", got["L"].group(3))]} if got["L"].group(3) else {})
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
    missing = [k for k in V2_ITEMS if k not in there]
    if missing:
        sys.exit(f"지금 카탈로그에 v2로 바꿀 옷이 없습니다: {', '.join(missing[:5])}. 0.54 이상의 카탈로그를 불러온 뒤 다시 실행하세요.")
    subprocess.run([sys.executable, str(HERE / "parts_v2.py"), str(PARTS_V2), *V2_ITEMS], cwd=ROOT, check=True)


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
                   .replace("/*TOP_FITS*/null", TOP_FITS.read_text() if TOP_FITS.exists() else "{}")
                   .replace("/*PARTS_EDIT_JS*/", PARTS_EDIT.read_text()))
    V2_LIST.write_text(json.dumps(V2_ITEMS) + "\n")
    print(OUT, f"{OUT.stat().st_size // 1024} KB")
    for n, p in rig["poses"].items():
        big = {b: g for b, g in p["gaps"].items() if g > 0.5}
        if big:
            print(f"  {n}: joints off their pivot (px) {big}")


if __name__ == "__main__":
    main("--page-only" in sys.argv[1:])
