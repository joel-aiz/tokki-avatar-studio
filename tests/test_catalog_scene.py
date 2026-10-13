import json

import numpy as np
import pytest

import catalog_scene
from svg_flatten import flatten
from svg_to_lottie import bezier_points, load_svg_paths, parse_d

HEAD_X = catalog_scene.TORSO_X


def svg(width, height, d="M10 20L110 20L110 120Z"):
    return (f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" '
            f'xmlns="http://www.w3.org/2000/svg"><path d="{d}" stroke="black" stroke-width="2"/></svg>')


def points(paths):
    return np.concatenate([bezier_points(b)[:, 0] for p in paths for b in parse_d(p["d"])])


def test_a_drawing_of_the_frames_size_is_left_as_drawn():
    plain, framed = flatten(svg(200, 280), 2.0), flatten(svg(200, 280), 2.0, frame=catalog_scene.FRAME)
    assert framed == plain


def test_a_wider_drawing_is_fitted_into_the_frame_and_centered():
    """As a page or an app shows it in a 200x280 box: shrunk to the box's width, the room left above and below
    shared (headwear001 is drawn 208 wide)."""
    paths, width, height, _ = flatten(svg(208, 280), 1.0, frame=(200, 280))
    s = 200 / 208
    v = points(paths)
    assert (width, height) == (200, 280)
    assert v.min(axis=0) == pytest.approx([10 * s, 20 * s + (280 - 280 * s) / 2], abs=1e-3)
    assert v.max(axis=0) == pytest.approx([110 * s, 120 * s + (280 - 280 * s) / 2], abs=1e-3)
    assert float(paths[0]["stroke-width"]) == pytest.approx(2 * s, abs=1e-3)  # (its lines thin with it)


def test_a_taller_drawing_is_centered_across():
    v = points(flatten(svg(200, 560), 1.0, frame=(200, 280))[0])
    assert v.min(axis=0) == pytest.approx([10 * 0.5 + 50, 20 * 0.5], abs=1e-3)


def test_the_bucket_hat_sits_on_the_head(catalog, tmp_path):
    """headwear001's drawing is 208 wide: taken as 200 wide it came out 4% larger and to the right of the head."""
    scene = json.loads(catalog_scene.write_scene(catalog.item_layers("headwear", "headwear001"), tmp_path).read_text())
    hat = next(p for p in scene["parts"] if p["layerKey"] == "hat")
    v = points(load_svg_paths(catalog_scene.ROOT / hat["svg"]))
    assert (v[:, 0].min() + v[:, 0].max()) / 2 == pytest.approx(HEAD_X, abs=1.0)
    assert np.ptp(v[:, 0]) == pytest.approx(138.74 * 200 / 208 * catalog_scene.SCALE, abs=0.5)
