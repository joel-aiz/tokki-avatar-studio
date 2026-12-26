"""An outfit's or a pair of shoes' or socks' SVG that is not in the catalog (a designer's draft, pipeline/outfit_drafts.py) made parts v2 and checked.

    .venv/bin/python tools/pose_rig_lab/draft.py top/top901 <drawing.svg> <out folder>

writes items.json (the outfit converted as parts_v2.py's main converts one of the catalog) and then found.json: what the
outline check and the combination check find in the page's poses, [{"kind", "pose", "at": [x, y], "bottom", ...}]. Prints
"converted" between the two. The page with the draft put in is page_with's.
"""
import importlib.util
import json
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAGE = ROOT / "catalog" / "rig_test" / "index.html"
MARK = "/*DRAFT*/null"  # (page.html: the draft shown, none in the page as built)
TOP_WITH = ["bottom/bottom001", "bottom/bottom005"]  # a draft top is checked with these bottoms...
FEET_WITH = ["bottom/bottom001", "bottom/bottom002", "bottom/bottom019", "bottom/bottom005"]  # ...shoes and socks with short, long and ankle trousers and a skirt...
BOTTOM_WITH = ["top/top001", "shoes/shoes002"]       # ...a draft bottom with this top and the sample's shoes


def lab_build():
    spec = importlib.util.spec_from_file_location("lab_build", HERE / "build.py")  # (not pipeline/build.py)
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    return build


def page_with(draft):
    """The 리깅 테스트 page with a draft in it, {"id", "name", "items", ...} (its outfit first among the page's), its neck's
    hole told as the page's own are (a lifted arm's sleeve came over a V without)."""
    data = json.dumps({**draft, "necks": lab_build().necks_v2(draft["items"])}, ensure_ascii=False).replace("<", "\\u003c")
    return PAGE.read_text().replace(MARK, data, 1)


def feet(key, svg):
    """Shoes or socks as the page wears them (build.py), with the drawing to keep as the catalog's item's ("svg")."""
    import foot_drafts
    build = lab_build()
    slot, item = key.split("/")
    drawn = foot_drafts.feet(slot, svg.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / f"{item}.svg"
        f.write_text(drawn)
        return [{"id": key, "svg": drawn, **(build.shoes_v2 if slot == "shoes" else build.socks_v2)([f])[key]}]


def convert(key, svg):
    if key.startswith(("shoes/", "socks/")):
        return feet(key, svg)
    import catalog_rig
    import parts_v2
    slot, item = key.split("/")

    class WithDraft(parts_v2.WithSetups):
        def item_layers(self, s, i):
            if (s, i) != (slot, item):
                return super().item_layers(s, i)
            return [parts_v2.Layer(slot, slot, item, svg, None, self.bands.get(slot, 0))]

    cat = WithDraft()
    head_box = catalog_rig.reference_head_box(cat)
    if slot == "top":
        return [parts_v2.convert(cat, head_box, slot, item)]
    import parts_v2_legs
    lab = parts_v2_legs.lab_legs()
    return [parts_v2_legs.convert(cat, head_box, slot, item, lab, m) for m in (None, *parts_v2_legs.SPREADS)]


def outline_pose(pose, figs, rest, bottom):
    sys.path[:0] = [str(ROOT / "pipeline"), str(HERE)]
    import outline_check as oc
    checked = oc.check_pose(figs, rest, bottom)
    return [{**f, "pose": pose} for f in checked[0]["found"]] if checked else []


def outline(key, page):
    if key.startswith(("shoes/", "socks/")):  # (not bent: nothing of theirs to break)
        return []
    import outline_check as oc
    poses, bottom = oc.poses_of(page, key), key.startswith("bottom/")
    with ProcessPoolExecutor(5) as pool:  # (a pose takes 10 to 20 s)
        jobs = [pool.submit(outline_pose, p, figs, poses.get(oc.REST_POSE), bottom) for p, figs in poses.items()]
        return [f for job in jobs for f in job.result()]


def combos(key, page):
    import combo_check as cc
    if key.startswith("top/"):
        return [{**f, "kind": cc.KINDS[f["kind"]]} for f in cc.check_item(key, TOP_WITH, page)]
    if key.startswith(("shoes/", "socks/")):
        return [{**f, "kind": cc.KINDS[f["kind"]]} for f in cc.check_item(key, FEET_WITH, page)]
    return [{**f, "kind": cc.KINDS[f["kind"]], "bottom": key, "with": w} for w in BOTTOM_WITH for f in cc.check_item(w, [key], page)]


def main(key, svg, out):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    sys.path[:0] = [str(ROOT / "pipeline"), str(HERE)]
    import catalog_rig
    with tempfile.TemporaryDirectory() as tmp:
        catalog_rig.WORK = Path(tmp) / "work"  # (never the folder other jobs write)
        if (out / "items.json").exists():  # (checked again, its pieces as the designer changed them: parts.json)
            items = json.loads((out / "items.json").read_text())
        else:
            items = convert(key, Path(svg).resolve())
            (out / "items.new").write_text(json.dumps(items, ensure_ascii=False))
            (out / "items.new").replace(out / "items.json")
        parts = json.loads((out / "parts.json").read_text()) if (out / "parts.json").exists() else {}
        print("converted", flush=True)
        page = Path(tmp) / "index.html"
        page.write_text(page_with({"id": key, "name": key, "items": items, "parts": parts}))
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.submit(outline, key, page), pool.submit(combos, key, page)
            found = a.result() + b.result()
    (out / "found.json").write_text(json.dumps(found, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
