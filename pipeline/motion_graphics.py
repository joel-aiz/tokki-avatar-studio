"""Graphics a made motion draws for itself (모션 만들기, stage 2:
docs/superpowers/specs/2026-11-10-motion-graphics-design.md).

A graphic is attached to one of five anchors on the face, its shapes and its moves in eye radii (r) from there. The
rig keeps where the anchors are on each face (auto_rig: geometry["marks"]); the reference face's record
(catalog/motion_graphics_reference.json, written by tools/motion_graphics_reference.py) holds what is needed without
rigging: the canvas, the eyes and the mouth, and the existing comic marks drawn in r as the examples and the limits.
"""
import copy
import functools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REFERENCE = ROOT / "catalog" / "motion_graphics_reference.json"

# anchor -> the bone it rides: the cheeks turn with the features, the rest with the head
ANCHORS = {"spot": "head", "forehead": "head", "top": "head", "cheek_L": "features", "cheek_R": "features"}
# the existing comic marks written down in r as examples (the reference file's "marks")
REFERENCE_MARKS = ("anger", "exclaim", "question", "sorry_drop", "thought", "bulb", "twinkle_a", "swirl", "zzz",
                   "star_a")


@functools.lru_cache(maxsize=None)
def _reference():
    return json.loads(REFERENCE.read_text())


def reference():
    """The reference face's record (a copy: the cached one stays as read)."""
    return copy.deepcopy(_reference())
