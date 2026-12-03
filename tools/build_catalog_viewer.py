"""Bundle the downloaded avatar catalog for catalog/viewer.html.

usage: python3 tools/build_catalog_viewer.py [--catalog <folder>] [--fixes catalog/fixes.json] [--vendor catalog/vendor]

Reads <catalog>/catalog.json (written by tools/fetch_catalog.py; default: the catalog version in use) and writes
<catalog>/viewer-data.js with the catalog plus the text of every SVG and the
animation JSON of every .lottie (dotLottie = zip; its first animation), so
the viewer works from file:// without a server (browsers block fetch() there).
PNGs stay files and are shown with <img>. Items with an asset that was not
downloaded are left out of the bundle, so the studio never offers them. lottie-web is copied next to it
from tools/node_modules (installed by run.sh) for offline playback.
"""
import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import catalog_store  # noqa: E402
from catalog_model import apply_fixes  # noqa: E402
LOTTIE_JS = ROOT / "tools/node_modules/lottie-web/build/player/lottie.min.js"


def asset_paths(node, out):
    if isinstance(node, dict):
        for v in node.values():
            asset_paths(v, out)
    elif isinstance(node, list):
        for v in node:
            asset_paths(v, out)
    elif isinstance(node, str) and node.startswith("assets/") and node.endswith((".svg", ".lottie")):
        out.add(node)


def drop_unavailable_items(catalog, base):
    """Remove items with an asset that is not on disk (a download that failed keeps its URL).

    The viewer then never offers them: not in the editor, the random grid or the
    rigging jobs, and saved combinations holding one drop it on load. A slot
    whose default item is removed loses its default. Returns "slot/item" ids.
    """
    dropped = []
    for slot_key, slot in catalog.get("slots", {}).items():
        keep = []
        for item in slot.get("items", []):
            files = [p for l in item.get("layers", []) for p in (l.get("assets") or {}).values()]
            if all(p.startswith("assets/") and (base / p).exists() for p in files):
                keep.append(item)
            else:
                dropped.append(f"{slot_key}/{item['id']}")
        slot["items"] = keep
        if slot.get("defaultItemId") is not None and not any(i["id"] == slot["defaultItemId"] for i in keep):
            print(f"  {slot_key}: default item {slot.pop('defaultItemId')} dropped, the slot has no default")
    return dropped


def lottie_json(path):
    with zipfile.ZipFile(path) as z:
        names = sorted(n for n in z.namelist() if n.startswith("animations/") and n.endswith(".json"))
        if not names:
            raise ValueError(f"no animation in {path}")
        return json.loads(z.read(names[0]))


PNG_HEAD = b"\x89PNG\r\n\x1a\n"


def _kind_of(head):
    """What a file is by its first bytes (Korean), for a file in the wrong place."""
    for magic, kind in ((PNG_HEAD, "PNG"), (b"\xff\xd8\xff", "JPEG"), (b"GIF8", "GIF"), (b"%PDF", "PDF"),
                        (b"PK\x03\x04", "zip")):
        if head.startswith(magic):
            return f"{kind} 파일"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "WebP 파일"
    return "알 수 없는 파일"


def unreadable(path):
    """Why build cannot take a downloaded asset (Korean), else None. Judged by content, as build does: an .svg or a
    .lottie is a dotLottie zip with an animation or UTF-8 text (an .svg with an <svg tag in it), a .png a PNG. Other
    files are not read by the bundle."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in (".svg", ".lottie", ".png"):
        return None
    data = path.read_bytes()
    if suffix == ".png":
        return None if data.startswith(PNG_HEAD) else f"PNG 자리에 {_kind_of(data[:12])}"
    if zipfile.is_zipfile(path):
        try:
            lottie_json(path)
        except (ValueError, KeyError, zipfile.BadZipFile):
            return "애니메이션을 읽을 수 없는 zip 파일"
        return None
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return f"{suffix[1:].upper()} 자리에 {_kind_of(data[:12])}"
    if suffix == ".svg" and "<svg" not in text:
        return "SVG 태그가 없는 글 파일"
    return None


def visible_area(path):
    """Opaque pixel count of a PNG (some item layers carry an empty placeholder PNG)."""
    from PIL import Image  # installed with the pipeline (.venv)
    with Image.open(path) as im:
        alpha = im.convert("RGBA").getchannel("A")
        return sum(alpha.histogram()[9:])  # alpha > 8


def item_thumbnails(catalog, base):
    """"slot/item" -> the item's most filled-in layer PNG (the square store thumbnail)."""
    thumbs = {}
    for slot_key, slot in catalog.get("slots", {}).items():
        for item in slot.get("items", []):
            pngs = [l["assets"]["png"] for l in item.get("layers", [])
                    if (l.get("assets") or {}).get("png", "").startswith("assets/") and (base / l["assets"]["png"]).exists()]
            if pngs:
                thumbs[f"{slot_key}/{item['id']}"] = max(pngs, key=lambda p: visible_area(base / p))
    return thumbs


def _bundle(base, fixes):
    """Everything viewer-data.js is made of, and what build reports of it: {"catalog": the master catalog with the
    corrections in `fixes` applied and the items with an asset that is not on disk left out, "applied": the corrections
    that applied, "dropped": the items left out ("slot/item"), "files": {asset path: SVG text or animation}, "missing":
    the asset paths not on disk, "mislabeled": the .svg paths that are dotLottie zips, "text": the file's text}."""
    base = Path(base)
    catalog = json.loads((base / "catalog.json").read_text())
    applied = apply_fixes(catalog, fixes)  # same corrections the pipeline applies
    dropped = drop_unavailable_items(catalog, base)
    paths = set()
    asset_paths(catalog, paths)
    files, missing, mislabeled = {}, [], []
    for rel in sorted(paths):
        f = base / rel
        if not f.exists():
            missing.append(rel)
            continue
        # judge by content: the catalog has files whose extension lies (an .svg that is a dotLottie zip)
        if zipfile.is_zipfile(f):
            files[rel] = lottie_json(f)
            if rel.endswith(".svg"):
                mislabeled.append(rel)
        else:
            files[rel] = f.read_text()

    thumbs = item_thumbnails(catalog, base)
    text = ("// generated by tools/build_catalog_viewer.py — do not edit\n"
            f"window.AVATAR_CATALOG = {json.dumps(catalog, ensure_ascii=False, separators=(',', ':'))};\n"
            f"window.AVATAR_FILES = {json.dumps(files, ensure_ascii=False, separators=(',', ':'))};\n"
            f"window.AVATAR_THUMBS = {json.dumps(thumbs, separators=(',', ':'))};\n")
    return {"catalog": catalog, "applied": applied, "dropped": dropped, "files": files, "missing": missing,
            "mislabeled": mislabeled, "text": text}


def viewer_data_text(base, fixes):
    """The text of <base>/viewer-data.js (what build writes there) from <base>/catalog.json and its assets, the
    corrections in `fixes` applied. Writes nothing."""
    return _bundle(base, fixes)["text"]


def build(base, fixes, vendor):
    """<base>/viewer-data.js from <base>/catalog.json and its assets, the corrections in `fixes` applied, lottie-web
    copied into `vendor` (None: not copied). -> {"version", "files": SVGs and animations bundled, "bytes": its size,
    "dropped": the items left out ("slot/item": an asset not on disk), "missing": the asset paths not on disk}"""
    base = Path(base)
    bundle = _bundle(base, fixes)
    catalog, data, files = bundle["catalog"], bundle["text"], bundle["files"]
    (base / "viewer-data.js").write_text(data)

    if vendor is not None:
        vendor = Path(vendor)
        vendor.mkdir(exist_ok=True)
        if LOTTIE_JS.exists():
            shutil.copyfile(LOTTIE_JS, vendor / "lottie.min.js")
        else:
            print("lottie-web not installed (run ./run.sh once): the viewer falls back to the cdnjs copy")

    print(f"catalog {catalog.get('version')}: {len(files)} files bundled "
          f"({len(data) / 1e6:.1f} MB) -> {base / 'viewer-data.js'}")
    for fix in bundle["applied"]:
        print(f"  fixed {fix['slot']}/{fix['item']} layer {fix['layer']}: {fix['why']}")
    if bundle["dropped"]:
        print(f"  {len(bundle['dropped'])} items left out (an asset was not downloaded): {', '.join(bundle['dropped'])}")
    for rel in bundle["missing"]:
        print(f"  missing: {rel}")
    for rel in bundle["mislabeled"]:
        print(f"  not an SVG (dotLottie zip), bundled as an animation: {rel}")
    return {"version": catalog.get("version"), "files": len(files), "bytes": len(data), "dropped": bundle["dropped"],
            "missing": bundle["missing"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--catalog", type=Path, help="default: the catalog version in use (pipeline/catalog_store.py)")
    ap.add_argument("--fixes", type=Path, default=ROOT / "catalog" / "fixes.json")
    ap.add_argument("--vendor", type=Path, default=ROOT / "catalog" / "vendor")
    args = ap.parse_args()
    build(args.catalog or catalog_store.require(), args.fixes, args.vendor)


if __name__ == "__main__":
    main()
