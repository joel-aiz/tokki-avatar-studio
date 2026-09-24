"""Check sheet of the face channels (pipeline/face_channels.py) on each face.

usage: .venv/bin/python tools/face_channels.py [--faces faceexpression001-01 ...] [--channels gaze_x blink ...]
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
    args = ap.parse_args()
    catalog = Catalog()
    head_box = catalog_rig.reference_head_box(catalog)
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
