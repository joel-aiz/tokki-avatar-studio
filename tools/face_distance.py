"""How different two feelings look on the face, as the actor wears them: each feeling's face (acting.blend: at a low
intensity its milder face stands in, LADDER) rendered on the four faces with the head held still, and the share of
the face's pixels that differ between two (tools/face_sheet: the same measure as its --distinct). A feeling's own
step, its face at lv 1 against lv 2, is how much one label's face varies anyway: a wrong feeling whose face differs
less than that looks right (the acting model's evaluation "looks right": tokki-models acting/scripts/eval.py).

usage: .venv/bin/python tools/face_distance.py [--out build/face_distance.json]
Made again when the expressions change (expressions.py, the emotion motions' faces); the model project takes the
result as its acting/data/face_distance.json.
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tools"))

import acting  # noqa: E402
import catalog_rig  # noqa: E402
import chat_classify as cc  # noqa: E402
import face_channels as fc  # noqa: E402
import face_sheet  # noqa: E402
from catalog_model import Catalog  # noqa: E402

OUT = ROOT / "build/face_distance.json"
LEVELS = {1: 0.4, 2: 0.7}  # chat_classify.V2_LEVELS: the faces compared at lv 2, a feeling's step lv 1 -> 2


def diff(a, b):
    return float((np.abs(a - b).max(axis=2) > 24).mean())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT))
    out = Path(ap.parse_args().out)
    out.parent.mkdir(parents=True, exist_ok=True)
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
    feels = list(cc.FEELS)
    poses = [acting.blend({f: 1.0}, LEVELS[lv]) for lv in (2, 1) for f in feels]
    still = fc.controls

    def held_head(pose):  # (the head's tilt moves the whole outline: it would outweigh the face)
        c = still(pose)
        c.bones.pop("head", None)
        return c
    fc.controls = held_head
    try:
        rendered = {face: [np.asarray(im.convert("RGB"), dtype=np.int16)
                           for im in face_sheet.render_poses(catalog, head_box, face, poses)]
                    for face in face_sheet.FACES}
    finally:
        fc.controls = still
    n = len(feels)
    pairs, steps = {}, {}
    for i, a in enumerate(feels):
        steps[a] = round(sum(diff(ims[i], ims[n + i]) for ims in rendered.values()) / len(rendered), 5)
        for j in range(i + 1, n):
            d = sum(diff(ims[i], ims[j]) for ims in rendered.values()) / len(rendered)
            pairs[f"{a}|{feels[j]}"] = round(d, 5)
    out.write_text(json.dumps({"faces": face_sheet.FACES, "levels": LEVELS, "steps": steps, "pairs": pairs},
                              ensure_ascii=False, indent=1))
    closest = sorted(pairs.items(), key=lambda kv: kv[1])[:12]
    print("a feeling's own step (lv 1 -> 2), median:", round(float(np.median(list(steps.values()))) * 100, 2), "%")
    print("closest pairs:", ", ".join(f"{k} {v * 100:.2f}%" for k, v in closest))
    print(out)


if __name__ == "__main__":
    main()
