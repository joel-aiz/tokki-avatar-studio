"""Register part PNGs onto avatar.png using the known layer order.

Parts are exported at 2x. Each part is placed front-to-back: once the front
layers are fixed, their alpha defines how much of each avatar pixel is still
"transmitted" from the layers below. The next part is matched only against
that remaining signal (premultiplied RGBA, over-compositing), which handles
occlusion and translucent layers (e.g. glasses lenses at alpha 128).

Outputs (build/):
  layout.json       part positions (1x and 2x coords), size, z-order
  recomposite.png   parts re-composited back-to-front at found positions
  diff.png          |avatar - recomposite| amplified
"""
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.signal import fftconvolve

ROOT = Path(__file__).resolve().parent.parent
PARTS_DIR = ROOT / "parts"
OUT_DIR = ROOT / "build"
SCALE = 0.5  # parts are exported @2x

# Figma layer panel order: first = frontmost
LAYER_ORDER = [
    "Group 1410081961",
    "core_hair",
    "Group 1410081960",
    "headitem",
    "Group 1410081790",
    "body_line",
    "nose",
    "eye_pupil",
    "eye",
    "teeth",
    "mouth",
    "facedeco",
    "face",
    "earL",
    "Group 1410081665",
    "clothes_line",
    "body",
    "Group 15",
    "back_hair",
]

MIN_VISIBLE_RATIO = 0.05  # candidate must expose at least 5% of its opaque pixels
EPS = 1e-6


def load_premult(path, scale=1.0):
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED).astype(np.float32) / 255.0
    if scale != 1.0:
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    rgb = img[..., 2::-1]  # BGR -> RGB
    a = img[..., 3:4]
    return np.concatenate([rgb * a, a], axis=2)  # premultiplied RGBA


def correlate(image, kernel):
    """Valid-mode cross-correlation: out[y, x] = sum_uv image[y+v, x+u] * kernel[v, u]."""
    return fftconvolve(image, kernel[::-1, ::-1], mode="valid")


def match_part(target, transmit, part):
    """Find top-left (x, y) minimizing transmittance-weighted SSD.

    target:   avatar signal left for layers below the fixed front layers,
              i.e. (avatar - front_premult) / transmit, shape HxWx4
    transmit: remaining transmittance at each avatar pixel, HxW
    part:     premultiplied RGBA part, hxwx4
    """
    ph, pw = part.shape[:2]
    H, W = transmit.shape
    # pad so the part may hang partially outside the canvas
    pad_y, pad_x = ph, pw
    tgt = np.pad(target, ((pad_y, pad_y), (pad_x, pad_x), (0, 0)))
    wgt = np.pad(transmit, ((pad_y, pad_y), (pad_x, pad_x)))

    # only trust fully opaque part pixels; soft edges depend on what lies below
    m = (part[..., 3] > 0.99).astype(np.float32)
    n_opaque = m.sum()
    if n_opaque == 0:
        return None

    w2 = wgt ** 2
    visible = correlate(w2, m)
    cost = np.zeros_like(visible)
    for c in range(4):
        p = part[..., c]
        t = tgt[..., c]
        # sum m*w2*(t - p)^2 = m*p^2 (*) w2 - 2 m*p (*) w2*t + m (*) w2*t^2
        cost += correlate(w2, m * p * p) - 2 * correlate(w2 * t, m * p) + correlate(w2 * t * t, m)
    cost = cost / np.maximum(visible, EPS)
    cost[visible < MIN_VISIBLE_RATIO * n_opaque] = np.inf

    iy, ix = np.unravel_index(np.argmin(cost), cost.shape)
    return {
        "x": int(ix - pad_x),
        "y": int(iy - pad_y),
        "rmse": float(np.sqrt(max(cost[iy, ix], 0.0))),
        "visible_ratio": float(visible[iy, ix] / n_opaque),
    }


def paste(canvas_shape, part, x, y):
    """Place part on an empty canvas at (x, y), clipping to bounds."""
    out = np.zeros(canvas_shape, np.float32)
    H, W = canvas_shape[:2]
    ph, pw = part.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + pw, W), min(y + ph, H)
    if x0 < x1 and y0 < y1:
        out[y0:y1, x0:x1] = part[y0 - y:y1 - y, x0 - x:x1 - x]
    return out


def to_uint8_rgba(premult):
    a = premult[..., 3:4]
    rgb = np.where(a > EPS, premult[..., :3] / np.maximum(a, EPS), 0)
    rgba = np.concatenate([rgb, a], axis=2)
    return (np.clip(rgba, 0, 1) * 255 + 0.5).astype(np.uint8)


def main():
    OUT_DIR.mkdir(exist_ok=True)
    avatar = load_premult(ROOT / "avatar.png")
    H, W = avatar.shape[:2]

    front = np.zeros_like(avatar)  # premultiplied composite of placed layers
    transmit = np.ones((H, W), np.float32)
    layout = []

    for z, name in enumerate(LAYER_ORDER):
        path = PARTS_DIR / f"{name}.png"
        src_h, src_w = cv2.imread(str(path), cv2.IMREAD_UNCHANGED).shape[:2]
        entry = {"name": name, "z": len(LAYER_ORDER) - 1 - z, "src_size": [src_w, src_h]}
        part = load_premult(path, SCALE) if min(src_w, src_h) >= 2 else None

        if part is None or part[..., 3].max() < 0.99:
            entry["status"] = "skipped: empty or too small"
            layout.append(entry)
            print(f"{name:20s} skipped")
            continue

        target = (avatar - front) / np.maximum(transmit, EPS)[..., None]
        found = match_part(target, transmit, part)
        # A part can be fully hidden behind a front copy of itself (nose.png sits
        # under the nose baked into the glasses group). Occlusion-aware matching
        # sees nothing there, so also test the part directly against the avatar.
        direct = match_part(avatar, np.ones_like(transmit), part)
        if direct["rmse"] <= found["rmse"]:
            found = {**direct, "matched_on": "avatar_direct"}
        else:
            found["matched_on"] = "occlusion_aware"
        entry.update(found)
        entry["x2"], entry["y2"] = found["x"] * 2, found["y"] * 2
        entry["status"] = "ok"
        layout.append(entry)
        print(f"{name:20s} pos=({found['x']:4d},{found['y']:4d}) "
              f"rmse={found['rmse']:.3f} visible={found['visible_ratio']:.2f}")

        placed = paste(avatar.shape, part, found["x"], found["y"])
        front = front + transmit[..., None] * placed  # front OVER placed
        transmit = transmit * (1 - placed[..., 3])

    # front now holds the full front-to-back composite
    cv2.imwrite(str(OUT_DIR / "recomposite.png"), cv2.cvtColor(to_uint8_rgba(front), cv2.COLOR_RGBA2BGRA))
    diff = np.abs(avatar - front).max(axis=2)
    cv2.imwrite(str(OUT_DIR / "diff.png"), np.clip(diff * 4 * 255, 0, 255).astype(np.uint8))
    total_rmse = float(np.sqrt(((avatar - front) ** 2).mean()))
    bad = float((diff > 0.1).mean())
    print(f"\nwhole-image RMSE={total_rmse:.4f}  pixels off by >10%: {bad * 100:.2f}%")

    with open(OUT_DIR / "layout.json", "w") as f:
        json.dump({"canvas": [W, H], "scale": SCALE, "parts": layout}, f, indent=2)


if __name__ == "__main__":
    main()
