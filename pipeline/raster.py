"""Rasterize placed part SVGs into scene-sized alpha masks (for geometry analysis)."""
import io
import re
from pathlib import Path

import numpy as np
import resvg_py
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def part_mask(part, canvas, threshold=0.5):
    W, H = canvas
    inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", (ROOT / part["svg"]).read_text().strip())
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" fill="none">'
           f'<g transform="translate({part["x"]} {part["y"]})">{inner}</g></svg>')
    png = resvg_py.svg_to_bytes(svg_string=svg)
    alpha = np.asarray(Image.open(io.BytesIO(bytes(png))).convert("RGBA"))[..., 3]
    return alpha > threshold * 255


def row_runs(row):
    """[(x_start, x_end_inclusive)] of True runs in a boolean row."""
    edges = np.flatnonzero(np.diff(np.r_[0, row.astype(np.int8), 0]))
    return list(zip(edges[::2], edges[1::2] - 1))
