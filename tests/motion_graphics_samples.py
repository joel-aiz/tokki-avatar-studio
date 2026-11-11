"""Samples shared by the motion graphics tests (motion maker, stage 2)."""


def flame():
    """A graphic as the AI would answer it: at the head top, a red body that pops up and rises, and a yellow spark
    over it; shown in the middle of a 60-frame motion (hidden on the first and the last two frames), within the
    canvas on the reference face, its colors the palette's (motion_graphics.PALETTE: mark_red, star_yellow). Cleaning it changes nothing."""
    return {"name": "flame", "anchor": "top", "pieces": [
        {"pivot": [0.0, 0.0],
         "shapes": [{"type": "circle", "cx": 0.0, "cy": -1.0, "r": 0.9, "fill": "#F2463A"}],
         "keys": [{"frame": 0, "y": 0.0, "scale": 40, "show": 0},
                  {"frame": 1, "y": 0.0, "scale": 40, "show": 0},
                  {"frame": 8, "y": -0.6, "scale": 100, "show": 100, "ease": "out"},
                  {"frame": 44, "y": -0.8, "scale": 100, "show": 100},
                  {"frame": 52, "y": -1.0, "scale": 60, "show": 0, "ease": "in"},
                  {"frame": 60, "y": -1.0, "scale": 60, "show": 0}]},
        {"pivot": [0.0, -2.0],
         "shapes": [{"type": "path", "d": "M0.00 -2.60L0.25 -2.00L0.00 -1.80L-0.25 -2.00Z", "fill": "#FFC928"}],
         "keys": [{"frame": 0, "show": 0},
                  {"frame": 1, "show": 0},
                  {"frame": 10, "y": -0.4, "show": 100, "ease": "out"},
                  {"frame": 40, "y": -1.2, "rotate": 20, "show": 100},
                  {"frame": 50, "y": -1.6, "rotate": 30, "scale": 50, "show": 0},
                  {"frame": 60, "y": -1.6, "rotate": 30, "scale": 50, "show": 0}]}]}


def wire(graphic):
    """A graphic in the form the AI's answer is forced into (motion_graphics.GRAPHICS_SCHEMA: every field there, the
    unused "" or 0; the paint as {"paint", "color"}, a circle's radius as rx == ry)."""
    def shape(s):
        r = s.get("r", 0.0)
        paint = "fill" if "fill" in s else "stroke"
        return {"type": s["type"], "d": s.get("d", ""), "cx": s.get("cx", 0.0), "cy": s.get("cy", 0.0),
                "rx": s.get("rx", r), "ry": s.get("ry", r), "paint": paint, "color": s[paint],
                "width": s.get("width", 0.0), "opacity": s.get("opacity", 1.0)}

    def key(k):
        return {"frame": k["frame"], "x": k.get("x", 0.0), "y": k.get("y", 0.0), "rotate": k.get("rotate", 0.0),
                "scale": k.get("scale", 100.0), "show": k["show"], "ease": k.get("ease", "inout")}
    return {"name": graphic["name"], "anchor": graphic["anchor"],
            "pieces": [{"pivot": p["pivot"], "shapes": [shape(s) for s in p["shapes"]],
                        "keys": [key(k) for k in p["keys"]]} for p in graphic["pieces"]]}


def from_rest(n):
    """A minimal edit layer from rest of n frames: no keys, the face at rest throughout."""
    return {"frames": n, "face_span": [4, n - 6], "keys": []}
