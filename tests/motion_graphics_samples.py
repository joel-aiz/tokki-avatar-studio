"""Samples shared by the motion graphics tests (motion maker, stage 2)."""


def flame():
    """A graphic as the AI would answer it: at the head top, a red body that pops up and rises, and a yellow spark
    over it; shown in the middle of a 60-frame motion (hidden at both ends), within the canvas on the reference face,
    its colors the palette's (motion_graphics.PALETTE: mark_red, star_yellow). Cleaning it changes nothing."""
    return {"name": "flame", "anchor": "top", "pieces": [
        {"pivot": [0.0, 0.0],
         "shapes": [{"type": "circle", "cx": 0.0, "cy": -1.0, "r": 0.9, "fill": "#F2463A"}],
         "keys": [{"frame": 0, "y": 0.0, "scale": 40, "show": 0},
                  {"frame": 8, "y": -0.6, "scale": 100, "show": 100, "ease": "out"},
                  {"frame": 44, "y": -0.8, "scale": 100, "show": 100},
                  {"frame": 52, "y": -1.0, "scale": 60, "show": 0, "ease": "in"},
                  {"frame": 60, "y": -1.0, "scale": 60, "show": 0}]},
        {"pivot": [0.0, -2.0],
         "shapes": [{"type": "path", "d": "M0.00 -2.60L0.25 -2.00L0.00 -1.80L-0.25 -2.00Z", "fill": "#FFC928"}],
         "keys": [{"frame": 0, "show": 0},
                  {"frame": 10, "y": -0.4, "show": 100, "ease": "out"},
                  {"frame": 40, "y": -1.2, "rotate": 20, "show": 100},
                  {"frame": 50, "y": -1.6, "rotate": 30, "scale": 50, "show": 0},
                  {"frame": 60, "y": -1.6, "rotate": 30, "scale": 50, "show": 0}]}]}


def from_rest(n):
    """A minimal edit layer from rest of n frames: no keys, the face at rest throughout."""
    return {"frames": n, "face_span": [4, n - 6], "keys": []}
