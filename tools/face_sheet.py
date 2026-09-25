"""Check sheet of the face channels (pipeline/face_channels.py) on each face.

usage: .venv/bin/python tools/face_sheet.py [--faces faceexpression001-01 ...] [--channels gaze_x blink ...]
  -> build/face_channels/index.html

Per face: the rest face, then each channel at its ends (and half way for a 0..1 channel), cropped to
the head. Look at every face: a channel whose look a face lacks (eyebrows on a face drawn without
them) stays at rest there.
"""
import argparse
import base64
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import catalog_rig  # noqa: E402
import face_channels as fc  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from export_lottie import export_lottie  # noqa: E402

OUT = ROOT / "build" / "face_channels"
FACES = ["faceexpression001-01", "faceexpression002-01", "faceexpression003-01", "faceexpression004-01"]
PAD = 12   # px around the head box
ZOOM = 1.6


def values_of(ch):
    return [ch.lo, ch.hi] if ch.lo < 0 else [0.5, 1.0]


def render_poses(catalog, head_box, face, poses):
    """[PIL image of each pose] of the face on the base body, cropped to the head."""
    from rlottie_python import LottieAnimation
    _, rig, canvas, _ = catalog_rig.item_rig(catalog, "faceexpression", face, head_box)
    motion = fc.pose_motion(poses)
    anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, motion, canvas, catalog_rig.BAKE_STEP)))
    x0, y0, x1, y1 = rig.geometry["head_box"]
    box = (int(x0) - PAD, int(y0) - PAD, int(x1) + PAD, int(y1) + PAD)
    out = []
    for k in range(len(poses)):
        im = anim.render_pillow_frame(frame_num=k).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        crop = bg.crop(box)
        out.append(crop.resize((int(crop.width * ZOOM), int(crop.height * ZOOM)), Image.LANCZOS))
    return out


def render_motion_frames(catalog, head_box, face, specs):
    """[PIL image] of motion frames [(motion name, frame)] of the face, cropped like render_poses."""
    import expressions
    from rlottie_python import LottieAnimation
    _, rig, canvas, _ = catalog_rig.item_rig(catalog, "faceexpression", face, head_box)
    x0, y0, x1, y1 = rig.geometry["head_box"]
    box = (int(x0) - PAD, int(y0) - PAD, int(x1) + PAD, int(y1) + PAD)
    out = []
    for name, frame in specs:
        anim = LottieAnimation.from_data(json.dumps(export_lottie(rig, expressions.motion(name), canvas,
                                                                  catalog_rig.BAKE_STEP)))
        im = anim.render_pillow_frame(frame_num=frame).convert("RGBA")
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        bg.alpha_composite(im)
        crop = bg.crop(box)
        out.append(crop.resize((int(crop.width * ZOOM), int(crop.height * ZOOM)), Image.LANCZOS))
    return out


def expression_sheet(catalog, head_box, face):
    """Per expression (expressions.py): its motion at the frame it is taken from, then the expression the
    actor plays (the face only, extended), side by side."""
    import expressions
    names = [n for n in expressions.EXPRESSIONS if n != "neutral"]
    acted = render_poses(catalog, head_box, face, [{fc.EXPR + n: 1.0} for n in names])
    specs = [(e.motion, expressions.frame_of(e)) for e in (expressions.EXPRESSIONS[n] for n in names) if e.motion]
    frames = iter(render_motion_frames(catalog, head_box, face, specs))
    images, captions = [], []
    for n, im in zip(names, acted):
        e = expressions.EXPRESSIONS[n]
        if e.motion:
            images.append(next(frames))
            captions.append(f"모션 {e.motion} {expressions.frame_of(e)}")
        else:
            images.append(Image.new("RGBA", im.size, (255, 255, 255, 255)))
            captions.append("(모션 없음)")
        images.append(im)
        captions.append(f"액팅 {e.label}")
    return sheet(images, captions, columns=8)


DISTINCT_WEIGHT = 0.75  # the intensity the expressions are compared at (a sentence's default)


def distinct_pairs(catalog, head_box, faces):
    """[(difference, a, b)] of every pair of expressions, closest first: the share of the face's pixels that
    differ between them (at DISTINCT_WEIGHT, averaged over the faces). The closest pairs are the ones a
    viewer confuses; tell them apart by more than the face (docs/face-acting.md)."""
    import expressions
    import numpy as np
    names = [n for n in expressions.EXPRESSIONS if n != "neutral"]
    diffs = {}
    still = fc.controls

    def held_head(pose):  # the head held still: its tilt moves the whole outline and would outweigh the face
        c = still(pose)
        c.bones.pop("head", None)
        return c
    fc.controls = held_head
    try:
        rendered = {face: render_poses(catalog, head_box, face, [{fc.EXPR + n: DISTINCT_WEIGHT} for n in names])
                    for face in faces}
    finally:
        fc.controls = still
    for face in faces:
        ims = [np.asarray(im.convert("RGB"), dtype=np.int16) for im in rendered[face]]
        for i, a in enumerate(names):
            for j in range(i + 1, len(names)):
                d = float((np.abs(ims[i] - ims[j]).max(axis=2) > 24).mean())
                diffs[(a, names[j])] = diffs.get((a, names[j]), 0.0) + d / len(faces)
    return sorted((d, a, b) for (a, b), d in diffs.items())


def sheet(images, captions, columns=8):
    w, h = images[0].size
    rows = (len(images) + columns - 1) // columns
    out = Image.new("RGB", (w * columns, (h + 22) * rows), "white")
    draw = ImageDraw.Draw(out)
    try:
        font = ImageFont.truetype("/System/Library/Fonts/AppleSDGothicNeo.ttc", 14)
    except OSError:
        font = ImageFont.load_default()
    for i, (im, text) in enumerate(zip(images, captions)):
        x, y = (i % columns) * w, (i // columns) * (h + 22)
        out.paste(im.convert("RGB"), (x, y))
        draw.text((x + 4, y + h + 2), text, fill=(40, 40, 40), font=font)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--faces", nargs="+", default=FACES)
    ap.add_argument("--channels", nargs="+")
    ap.add_argument("--expressions", action="store_true", help="each expression beside the motion frame it is from")
    ap.add_argument("--distinct", type=int, nargs="?", const=12, metavar="N",
                    help="the N most alike pairs of expressions (the ones to tell apart better)")
    args = ap.parse_args()
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
    if args.distinct:
        import expressions
        pairs = distinct_pairs(catalog, head_box, args.faces)
        label = lambda n: expressions.EXPRESSIONS[n].label
        for d, a, b in pairs[:args.distinct]:
            print(f"{d * 100:5.2f}%  {label(a)} ↔ {label(b)}")
        return
    if args.expressions:
        OUT.mkdir(parents=True, exist_ok=True)
        for face in args.faces:
            path = OUT / f"expressions_{face}.png"
            expression_sheet(catalog, head_box, face).save(path)
            print(path, flush=True)
        return
    channels = [fc.BY_NAME[n] for n in args.channels] if args.channels else fc.CHANNELS
    poses, captions = [{}], ["쉬는 얼굴"]
    for ch in channels:
        for v in values_of(ch):
            poses.append({ch.name: v})
            captions.append(f"{ch.label} {v:g}")
    OUT.mkdir(parents=True, exist_ok=True)
    body = ""
    for face in args.faces:
        images = render_poses(catalog, head_box, face, poses)
        buf = io.BytesIO()
        sheet(images, captions).save(buf, "PNG")
        (OUT / f"{face}.png").write_bytes(buf.getvalue())
        body += f'<h2>{face}</h2><img src="data:image/png;base64,{base64.b64encode(buf.getvalue()).decode()}">'
        print(OUT / f"{face}.png", flush=True)
    (OUT / "index.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Face channels</title>'
        '<style>body{font:14px system-ui;margin:16px;background:#f4f4f4}img{max-width:100%;display:block}</style>'
        '<h1>얼굴 채널 점검</h1><p>채널마다 끝값(0..1 채널은 0.5와 1)을 렌더한 것. 인상에 없는 부품의 채널은 쉬는 얼굴 그대로다.</p>'
        + body)
    print(OUT / "index.html")


if __name__ == "__main__":
    main()
