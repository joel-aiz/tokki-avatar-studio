"""Graphics a made motion draws for itself (모션 만들기, stage 2:
docs/superpowers/specs/2026-11-10-motion-graphics-design.md).

A graphic is attached to one of five anchors on the face, its shapes and its moves in eye radii (r) from there. The
rig keeps where the anchors are on each face (auto_rig: geometry["marks"]); the reference face's record
(catalog/motion_graphics_reference.json, written by tools/motion_graphics_reference.py) holds what is needed without
rigging: the canvas, the eyes and the mouth, and the existing comic marks drawn in r as the examples and the limits.

A graphic: {"name", "anchor", "pieces": [{"pivot": [x, y], "shapes": [...], "keys": [...]}]}. A shape is flat, one
fill or one stroke of the marks' colors (PALETTE): {"type": "path", "d"} (absolute M L C Q Z, two decimals) |
{"type": "circle", "cx", "cy", "r"} | {"type": "ellipse", "cx", "cy", "rx", "ry"}, with "fill" or "stroke" + "width",
and "opacity". A key poses its piece: {"frame", "x", "y", "rotate", "scale", "show", "ease"} (place: turned and sized
about the pivot, then moved; show 0..100). clean_graphics brings the AI's answer (already paid for) within the rules
and says what it changed, as motion_edit.clean_edit does for the rest of the layer: a wrong format or a name it does
not know is refused (ValueError), the rest is cut, snapped or moved and said.
"""
import base64
import copy
import functools
import hashlib
import json
import math
import os
import re
import tempfile
from pathlib import Path

import numpy as np

import app_paths
import generated
import motions as motion_defs
import rig_pose
from rig_model import EASES, LINEAR, Bone, BoneMotion, Track, cubic_bezier_ease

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


# ---- the limits (first values: to be tuned once used in the studio)

MAX_GRAPHICS = 4     # graphics in a motion
MAX_PIECES = 8       # pieces in a graphic
MAX_SHAPES = 6       # shapes in a piece
MAX_COMMANDS = 40    # commands in a path
MAX_KEYS = 16        # keys of a piece of its own (the hidden keys at and next to the ends not counted)
RAW_KEYS = 4 * MAX_KEYS  # keys of a piece of any kind looked at, the hidden ones too
COORD = 8.0          # |a mark's place (at)| in r
SHAPE_COORD = 20.0   # |shape coordinate|, |pivot| in r: as far as an effect's box reaches (motion_brief.REACH)
MOVE = 12.0          # |key x, y| in r
SCALE = (0, 300)     # key scale, %
ROTATE = (-720, 720)  # key rotate, degrees
WIDTH = (0.1, 1.0)   # stroke width in r
OPACITY = (0.3, 1.0)
NAME = re.compile(r"[a-z][a-z0-9]{0,15}")
WIDTH_DEFAULT = 0.3  # a stroke given no width: the anger vein's
POP = 50             # a change of show this big takes SHOW_FRAMES at least
HIDDEN_ENDS = 1      # hidden this many frames next to each end too (the bone's rest there: _hide_next_to_ends)
FIT_STEP = 0.05      # a graphic past the canvas shrinks by steps of this

# the marks' and effects' colors (generated.py), and the black of the thought bubble's dots and the swirl's line
_PALETTE_NAMES = ("MARK_RED", "MARK_BLUE", "MARK_PURPLE", "MARK_GLOOM", "STAR_YELLOW", "BULB_YELLOW", "BULB_BASE",
                  "HEART_PINK", "FLUSH_PINK", "SWEAT_FILL", "TEAR_FILL", "SIGH_EDGE", "SWIRL_WHITE")
PALETTE = {**{n.lower(): getattr(generated, n).upper() for n in _PALETTE_NAMES},
           **{f"confetti_{i}": c.upper() for i, c in enumerate(generated.CONFETTI_COLORS, 1)},
           "dot_black": "#000000"}
WHITE = "#FFFFFF"  # a fill only (the swirl's disc, the sigh's puff): a white line is the outline the style has not
COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


def _show_frames():
    """The fewest frames an existing mark (rig_pose.MARK_CLIPS) takes from hidden to fully shown, at least 2: the
    marks pop in on their scale, the show of a drawn graphic is not to change in one frame."""
    fastest = None
    for motion_name, parts in rig_pose.MARK_CLIPS.values():
        m = motion_defs.__dict__[motion_name]()
        for part in parts:
            if part not in m.opacity:
                continue
            shows = [float(m.opacity[part].value(f)) for f in range(m.frames + 1)]
            top, hidden = max(shows), None
            for f, v in enumerate(shows):
                if v <= 0:
                    hidden = f
                elif v >= top and hidden is not None:
                    fastest = f - hidden if fastest is None else min(fastest, f - hidden)
                    hidden = None
    return max(2, fastest or 2)


SHOW_FRAMES = _show_frames()


def _schema():
    """The answer's form: every field required, none optional (a strict schema copes badly with many optional
    properties; motion_edit's pose is a list for the same reason). A field a shape does not use is "" or 0.
    clean_graphics takes this form or the loose one (fields left out, "fill"/"stroke", a circle's "r")."""
    num, whole = {"type": "number"}, {"type": "integer"}

    def obj(props, about=None):
        out = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}
        return {**out, "description": about} if about else out

    def arr(items, about=None):
        out = {"type": "array", "items": items}
        return {**out, "description": about} if about else out
    shape = obj({"type": {"type": "string", "enum": ["path", "circle", "ellipse"]},
                 "d": {"type": "string", "description": "path: commands M L H V C Q Z, coordinates in r; else \"\""},
                 "cx": num, "cy": num,
                 "rx": {"type": "number", "description": "circle: its radius, ry the same"}, "ry": num,
                 "paint": {"type": "string", "enum": ["fill", "stroke"]},
                 "color": {"type": "string", "description": "#RRGGBB, one of the palette's"},
                 "width": {"type": "number", "description": "stroke width in r; a fill: 0"},
                 "opacity": {"type": "number", "description": f"{OPACITY[0]:g}..{OPACITY[1]:g}, mostly 1"}},
                "flat: a fill or a stroke, never both; in r from the anchor, y down; a field it does not use \"\" or 0")
    key = obj({"frame": whole,
               "x": {"type": "number", "description": "moved by, in r"}, "y": num,
               "rotate": {"type": "number", "description": "degrees, clockwise, about the pivot"},
               "scale": {"type": "number", "description": "%, about the pivot (100: as drawn)"},
               "show": {"type": "number", "description": "0 hidden .. 100 shown"},
               "ease": {"type": "string", "enum": list(EASES), "description": "how the pose comes into this key"}})
    piece = obj({"pivot": arr(num, "[x, y] in r from the anchor: what the piece turns and sizes about"),
                 "shapes": arr(shape), "keys": arr(key)})
    graphic = obj({"name": {"type": "string", "description": "a-z then a-z0-9, at most 16"},
                   "anchor": {"type": "string", "enum": list(ANCHORS)},
                   "pieces": arr(piece)})
    return arr(graphic, "new drawings of the motion, in the existing marks' style")


GRAPHICS_SCHEMA = _schema()


# ---- placing a piece

POSE = ("x", "y", "rotate", "scale", "show")


def values_at(keys, frame):
    """A piece's {x, y, rotate, scale, show} at a frame: each key's values come in along its ease (cleaned keys). On a
    key: its values as they are (the bezier's search ends a hair short of 1, which shows a hiding key's pose)."""
    if frame <= keys[0]["frame"]:
        return {n: keys[0][n] for n in POSE}
    for a, b in zip(keys, keys[1:]):
        if frame == b["frame"]:
            return {n: b[n] for n in POSE}
        if frame < b["frame"]:
            u = cubic_bezier_ease(EASES[b["ease"]], (frame - a["frame"]) / (b["frame"] - a["frame"]))
            return {n: a[n] + u * (b[n] - a[n]) for n in POSE}
    return {n: keys[-1][n] for n in POSE}


def place(points, pivot, key, r, anchor):
    """Screen px of shape points (in r from the anchor) of a piece posed as `key` ({x, y in r; rotate in degrees,
    clockwise on screen; scale in %}): turned and sized about the piece's pivot, then moved by (x, y); r px a unit,
    from the anchor's px. The one placement every use of the keys shares."""
    p = np.asarray(points, float).reshape(-1, 2)
    c = np.asarray(pivot, float)
    t = math.radians(key.get("rotate", 0.0))
    turn = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    local = c + (p - c) @ turn.T * (key.get("scale", 100.0) / 100.0) + np.array([key.get("x", 0.0), key.get("y", 0.0)])
    return np.asarray(anchor, float) + r * local


def _shape_box(shape):
    """(x0, y0, x1, y1) in r around a cleaned shape (a path's control points hold its curves), with half its line."""
    if shape["type"] == "path":
        pts = np.array([p for _, ps in _parse_d(shape["d"], "") for p in ps], float)
        (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
    else:
        rx, ry = (shape["r"], shape["r"]) if shape["type"] == "circle" else (shape["rx"], shape["ry"])
        x0, y0, x1, y1 = shape["cx"] - rx, shape["cy"] - ry, shape["cx"] + rx, shape["cy"] + ry
    pad = shape["width"] / 2 if "stroke" in shape else 0.0
    return x0 - pad, y0 - pad, x1 + pad, y1 + pad


def _piece_corners(piece):
    """The corners, in r as drawn, of the box around a cleaned piece's shapes."""
    boxes = np.array([_shape_box(s) for s in piece["shapes"]])
    (x0, y0), (x1, y1) = boxes[:, :2].min(axis=0), boxes[:, 2:].max(axis=0)
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _placed_corners(graphic, frames):
    """The px corners of each piece's box at every frame 0..frames it shows at (show > 0: a hidden piece is not seen
    wherever it is), on the reference face."""
    ref = reference()
    anchor, r = ref["anchors"][graphic["anchor"]], ref["r"]
    for piece in graphic["pieces"]:
        corners = _piece_corners(piece)
        for f in range(frames + 1):
            pose = values_at(piece["keys"], f)
            if pose["show"] > 0:
                yield place(corners, piece["pivot"], pose, r, anchor)


def inside_canvas(graphic, frames):
    """Whether every piece of a cleaned graphic stays within the canvas at every frame it shows at, on the reference
    face."""
    w, h = reference()["canvas"]
    eps = 1e-6
    return all(c[:, 0].min() >= -eps and c[:, 0].max() <= w + eps and c[:, 1].min() >= -eps
               and c[:, 1].max() <= h + eps for c in _placed_corners(graphic, frames))


# ---- clean_graphics

def _short(v):
    s = v if isinstance(v, str) else repr(v)
    return s if len(s) <= 40 else s[:40] + "…"


def _number(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"{where}: 숫자가 아닙니다 ({_short(v)})")
    return float(v)


def _whole(v, where):
    x = _number(v, where)
    if x != int(x):
        raise ValueError(f"{where}: 정수가 아닙니다 ({_short(v)})")
    return int(x)


def _cut(v, lo, hi, fixes, what, why="범위"):
    """v within lo..hi (a float, as max(0, 0.0) is the int); a cut said in fixes."""
    c = float(min(hi, max(lo, v)))
    if c != v:
        fixes.append(f"{what}: {v:g} → {c:g} ({why} {lo:g}~{hi:g})")
    return c


def _r2(v):
    return round(v, 2) + 0.0  # (+ 0.0: never -0.0)


def _obj(x, where, allowed):
    """x, a dict of known fields, with the None values left out (as missing)."""
    if not isinstance(x, dict):
        raise ValueError(f"{where}: 객체여야 합니다 ({_short(x)})")
    extra = set(x) - set(allowed)
    if extra:
        raise ValueError(f"{where}: 모르는 항목 {', '.join(sorted(_short(str(e)) for e in extra))}")
    return {k: v for k, v in x.items() if v is not None}


def _list(x, field, where):
    got = x.get(field)
    if got is None:
        return []
    if not isinstance(got, list):
        raise ValueError(f"{where}: {field}는 목록이어야 합니다")
    return got


def _capped(items, cap, fixes, what):
    if len(items) > cap:
        fixes.append(f"{what} {len(items)}개 → {cap}개 (상한이라 뒤의 것을 뺌)")
    return items[:cap]


_ARITY = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "Q": 4, "Z": 0}
_TOKEN = re.compile(r"([A-Za-z])|([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)|([\s,]+)|(.)", re.S)


def _parse_d(d, where):
    """[(command, [(x, y)...])] of a path's d in absolute M L C Q Z: H and V become L, relative commands absolute, a
    command's numbers repeated repeat it (after M: L). ValueError for any other command, or what is not a number."""
    if not isinstance(d, str) or not d.strip():
        raise ValueError(f"{where}: 경로 d가 비어 있거나 글이 아닙니다 ({_short(d)})")
    tokens = []
    for m in _TOKEN.finditer(d):
        letter, num, _, other = m.groups()
        if letter:
            if letter.upper() not in _ARITY:
                raise ValueError(f"{where}: 경로 명령 {letter}은(는) 쓸 수 없습니다 (M L H V C Q Z만)")
            tokens.append(letter)
        elif num:
            v = float(num)
            if not math.isfinite(v):
                raise ValueError(f"{where}: 경로의 숫자가 아닙니다 ({_short(num)})")
            tokens.append(v)
        elif other:
            raise ValueError(f"{where}: 경로에 숫자도 명령도 아닌 것이 있습니다 ({_short(other)})")
    if not tokens or tokens[0] not in ("M", "m"):
        raise ValueError(f"{where}: 경로는 M으로 시작해야 합니다 ({_short(d)})")
    out, cur, start, cmd, i = [], (0.0, 0.0), (0.0, 0.0), None, 0
    while i < len(tokens):
        if isinstance(tokens[i], str):
            cmd = tokens[i]
            i += 1
            if cmd in "Zz":
                out.append(("Z", []))
                cur = start
                continue
        elif cmd in "Zz":
            raise ValueError(f"{where}: 명령 없는 숫자가 있습니다 ({tokens[i]:g})")
        n = _ARITY[cmd.upper()]
        args = tokens[i:i + n]
        if len(args) < n or any(isinstance(a, str) for a in args):
            raise ValueError(f"{where}: 경로 명령 {cmd}의 숫자 개수가 맞지 않습니다 ({n}개씩)")
        i += n
        rel, up = cmd.islower(), cmd.upper()
        ox, oy = cur if rel else (0.0, 0.0)
        if up == "H":
            up, pts = "L", [(args[0] + ox, cur[1])]
        elif up == "V":
            up, pts = "L", [(cur[0], args[0] + oy)]
        else:
            pts = [(args[j] + ox, args[j + 1] + oy) for j in range(0, n, 2)]
        out.append((up, pts))
        cur = pts[-1]
        if up == "M":
            start, cmd = cur, ("l" if rel else "L")
    return out


def _write_d(cmds):
    return "".join(c + " ".join(f"{_r2(x):.2f} {_r2(y):.2f}" for x, y in pts) for c, pts in cmds)


def _nearest(color):
    """(name, color) of the palette's color nearest by RGB."""
    rgb = [int(color[i:i + 2], 16) for i in (1, 3, 5)]
    return min(PALETTE.items(),
               key=lambda kv: sum((a - int(kv[1][i:i + 2], 16)) ** 2 for a, i in zip(rgb, (1, 3, 5))))


_SHAPE_FIELDS = ("type", "d", "cx", "cy", "r", "rx", "ry", "fill", "stroke", "width", "opacity", "paint", "color")
_SIZES = {"circle": ("cx", "cy", "r"), "ellipse": ("cx", "cy", "rx", "ry")}


def _loose(s, where, fixes):
    """A shape of the answer's form (GRAPHICS_SCHEMA: "paint" + "color", a circle's radius as rx == ry) in the loose
    one ("fill" or "stroke", a circle's "r"); a loose one as it is. A circle of unlike rx and ry is the ellipse it
    draws (said)."""
    s = dict(s)
    if "paint" in s or "color" in s:
        if "fill" in s or "stroke" in s:
            raise ValueError(f"{where}: paint·color와 fill·stroke를 함께 쓸 수 없습니다")
        paint, color = s.pop("paint", None), s.pop("color", None)
        if paint not in ("fill", "stroke"):
            raise ValueError(f"{where}: 모르는 paint {_short(paint)} (fill, stroke 중 하나)")
        s[paint] = color
        if paint == "fill":
            s.pop("width", None)  # (unused: 0 in the answer)
    if s.get("type") == "circle" and "r" not in s and "rx" in s:
        rx, ry = s["rx"], s.get("ry", s["rx"])
        if rx == ry:
            s["r"] = rx
        else:
            fixes.append(f"{where}: 원의 rx {_short(rx)}·ry {_short(ry)}가 달라 타원으로 그림")
            s["type"] = "ellipse"
    return s


def _clean_shape(s, where, fixes):
    """A shape cleaned, or None when nothing is left of it (said)."""
    s = _loose(_obj(s, where, _SHAPE_FIELDS), where, fixes)
    kind = s.get("type")
    if kind not in ("path", "circle", "ellipse"):
        raise ValueError(f"{where}: 모르는 도형 {_short(kind)} (path, circle, ellipse 중 하나)")
    out = {"type": kind}
    if kind == "path":
        cmds = _parse_d(s.get("d"), where)
        if len(cmds) > MAX_COMMANDS:
            fixes.append(f"{where}: 경로 명령 {len(cmds)}개 → {MAX_COMMANDS}개 (상한이라 뒤를 자름)")
            cmds = cmds[:MAX_COMMANDS]
        out["d"] = _write_d(cmds)  # (past SHAPE_COORD: fit_coords moves or shrinks the whole graphic, never a point)
    else:
        for k in _SIZES[kind]:
            if k not in s:
                raise ValueError(f"{where}: {kind}에 {k}가 없습니다")
            v = _number(s[k], f"{where} {k}")
            if k not in ("cx", "cy"):
                if v <= 0:
                    fixes.append(f"{where}: 반지름 {k}가 {v:g}라 보이지 않아 뺌")
                    return None
                v = max(0.01, v)
            out[k] = _r2(v)
    # colors: a fill or a stroke of the palette's; a white line the sigh's edge (no white outline)
    paint = {}
    for k in ("fill", "stroke"):
        if k in s:
            if not isinstance(s[k], str) or not COLOR.fullmatch(s[k]):
                raise ValueError(f"{where}: 색 {_short(s[k])}이(가) #RRGGBB 형식이 아닙니다")
            paint[k] = s[k]
    if len(paint) == 2:
        fixes.append(f"{where}: 면과 선이 다 있어 선({paint.pop('stroke')})을 뺌 (면 또는 선 하나만)")
    for k, c in list(paint.items()):
        if c.upper() not in PALETTE.values():
            name, near = _nearest(c.upper())
            fixes.append(f"{where}: 색 {c} → {near} (팔레트에 없어 가장 가까운 {name})")
            c = near
        paint[k] = c.upper()
    if paint.get("stroke") == WHITE:
        fixes.append(f"{where}: 흰 선은 쓰지 않아 {PALETTE['sigh_edge']}(sigh_edge)로 바꿈")
        paint["stroke"] = PALETTE["sigh_edge"]
    if not paint:
        fixes.append(f"{where}: 면도 선도 없어 뺌")
        return None
    out.update(paint)
    if "stroke" in out:
        w = _number(s["width"], f"{where} width") if "width" in s else WIDTH_DEFAULT
        out["width"] = _r2(_cut(w, *WIDTH, fixes, f"{where} 선 굵기"))
    out["opacity"] = _r2(_cut(_number(s.get("opacity", 1.0), f"{where} opacity"), *OPACITY, fixes,
                              f"{where} 투명도"))
    return out


_KEY_RANGES = {"x": ((-MOVE, MOVE), 0.0), "y": ((-MOVE, MOVE), 0.0), "rotate": (ROTATE, 0.0),
               "scale": (SCALE, 100.0), "show": ((0, 100), None)}


def _clean_key(k, where, fixes):
    k = _obj(k, f"{where} 키", ("frame", *POSE, "ease"))
    if "frame" not in k:
        raise ValueError(f"{where} 키: frame이 없습니다")
    f = _whole(k["frame"], f"{where} 키 frame")
    at = f"{where} 키 {f}프레임"
    if "show" not in k:
        raise ValueError(f"{at}: show가 없습니다")
    out = {"frame": f}
    for n, ((lo, hi), default) in _KEY_RANGES.items():
        out[n] = _cut(_number(k.get(n, default), f"{at} {n}"), lo, hi, fixes, f"{at} {n}")
    ease = k.get("ease", "inout")
    if not isinstance(ease, str) or ease not in EASES:
        raise ValueError(f"{at}: 모르는 이징 {_short(ease)} ({', '.join(EASES)} 중 하나)")
    out["ease"] = ease
    return out


def clean_piece_keys(raw, frames, fixes, where):
    """A piece's keys cleaned: within the motion (of two at one frame the later), hidden at both ends, and no change of
    show by POP or more in fewer than SHOW_FRAMES."""
    keys = [_clean_key(k, where, fixes) for k in raw]
    for k in keys:
        k["frame"] = int(_cut(k["frame"], 0, frames, fixes, f"{where} 키 {k['frame']}프레임", "길이"))
    at = {}
    for k in sorted(keys, key=lambda k: k["frame"]):  # (stable: the later of two at one frame last)
        if k["frame"] in at:
            fixes.append(f"{where} 키 {k['frame']}프레임이 두 번 있어 뒤의 것을 씀")
        at[k["frame"]] = k
    keys = list(at.values())
    if not keys:
        return []
    for end, near in ((0, keys[0]), (frames, keys[-1])):
        if near["frame"] == end:
            if near["show"]:
                fixes.append(f"{where} 키 {end}프레임: {'첫' if end == 0 else '마지막'} 프레임이라 보임 "
                             f"{near['show']:g} → 0")
                near["show"] = 0.0
        else:
            keys.insert(0 if end == 0 else len(keys), {**near, "frame": end, "show": 0.0, "ease": "inout"})
            fixes.append(f"{where}: {end}프레임 키가 없어 가까운 키의 자리에 보임 0으로 더함")
    _hide_next_to_ends(keys, frames, fixes, where)
    _spread(keys, frames, fixes, where)  # (after: a show changed here never pops)
    return keys


def _hide_next_to_ends(keys, frames, fixes, where):
    """Hidden on the second and the second-to-last frame too (HIDDEN_ENDS): the bone goes to rest on the first and
    the last frame (graphic_tracks), and a player draws between frames (lottie-web: half frames on a 60 Hz screen),
    so a piece shown at frame 1 showed for half a frame between its rest pose and its first key's. A key there shown
    is hidden; else, where the piece would show there, a hidden key is put in on its pose. Said."""
    for f in (HIDDEN_ENDS, frames - HIDDEN_ENDS):
        if not 0 < f < frames:
            continue
        at = next((k for k in keys if k["frame"] == f), None)
        if at is not None:
            if at["show"]:
                fixes.append(f"{where} 키 {f}프레임: 처음·끝 둘째 프레임이라 보임 {at['show']:g} → 0")
                at["show"] = 0.0
            continue
        pose = values_at(keys, f)
        if pose["show"] > 0:
            later = next(i for i, k in enumerate(keys) if k["frame"] > f)
            pose = {n: round(v, 3) + 0.0 for n, v in pose.items()}
            keys.insert(later, {"frame": f, **pose, "show": 0.0, "ease": keys[later]["ease"]})
            fixes.append(f"{where}: {f}프레임에 보임 0인 키를 더함 (처음·끝 둘째 프레임은 숨김)")


def _spread(keys, frames, fixes, where):
    """No two neighbouring keys whose show differs by POP or more closer than SHOW_FRAMES. Once over the keys from the
    first: the hidden side's key moved out (before a coming in, after a going out) to SHOW_FRAMES apart, or where that
    is past the motion or another key, the other key the other way. What is left (neither could move, or a move
    brought a key near its other neighbour) is softened: the shown side's show lowered to POP - 1 over the other's,
    until none is left (a show only goes down, by 1 at least: it ends). One line said for each key changed."""
    n = SHOW_FRAMES
    was = [(k["frame"], k["show"]) for k in keys]

    def pop(a, b):
        return abs(a["show"] - b["show"]) >= POP and b["frame"] - a["frame"] < n
    for i in range(len(keys) - 1):
        a, b = keys[i], keys[i + 1]
        if not pop(a, b):
            continue
        moves = [(i, b["frame"] - n), (i + 1, a["frame"] + n)]
        if a["show"] > b["show"]:  # (going out: the later key, hidden, moves later)
            moves.reverse()
        for j, t in moves:
            lo = keys[j - 1]["frame"] if j > 0 else -1
            hi = keys[j + 1]["frame"] if j + 1 < len(keys) else frames + 1
            if 0 <= t <= frames and lo < t < hi:
                keys[j]["frame"] = t
                break
    while True:
        left = [(a, b) for a, b in zip(keys, keys[1:]) if pop(a, b)]
        if not left:
            break
        a, b = left[0]
        low, high = (a, b) if a["show"] < b["show"] else (b, a)
        high["show"] = low["show"] + POP - 1
    for k, (f, s) in zip(keys, was):
        if (k["frame"], k["show"]) != (f, s):
            moved = f" → {k['frame']}프레임" if k["frame"] != f else ""
            soft = f", 보임 {s:g} → {k['show']:g}" if k["show"] != s else ""
            fixes.append(f"{where} 키 {f}프레임{moved}{soft} (보임이 {n}프레임보다 빨리 {POP} 이상 바뀌지 않게)")


def _free(name, used):
    """name, or with 2, 3… after it (cut to fit NAME) when used."""
    if name not in used:
        return name
    k = 2
    while True:
        cand = name[:16 - len(str(k))] + str(k)
        if cand not in used:
            return cand
        k += 1


def _own_keys_capped(raw, frames, fixes, what):
    """A piece's keys with at most MAX_KEYS of its own: the hidden keys at the frames cleaning hides (the ends and
    the frames next to them, as _keys adds) are not counted, so a cleaned piece (a draft continued) cleans to itself.
    Past the cap, its own keys from the back are left out (said); before that, past RAW_KEYS keys of any kind (a
    flood of hidden ones) the rest, in one line. A frame that is no number is not an end's: _clean_key refuses it."""
    if len(raw) > RAW_KEYS:
        fixes.append(f"{what} {len(raw)}개 → {RAW_KEYS}개 (너무 많아 뒤의 것을 뺌)")
        raw = raw[:RAW_KEYS]
    ends = {0, HIDDEN_ENDS, frames - HIDDEN_ENDS, frames}

    def hidden_at_end(k):
        if not isinstance(k, dict):
            return False
        f = k.get("frame")
        return isinstance(f, (int, float)) and not isinstance(f, bool) and f in ends and k.get("show") == 0
    hidden_end = [hidden_at_end(k) for k in raw]
    own = len(raw) - sum(hidden_end)
    if own <= MAX_KEYS:
        return raw
    fixes.append(f"{what} {own}개 → {MAX_KEYS}개 (상한이라 뒤의 것을 뺌)")
    out, kept = [], 0
    for k, end in zip(raw, hidden_end):
        if end or kept < MAX_KEYS:
            out.append(k)
            kept += not end
    return out


def _clean_piece(p, frames, fixes, where, keyed):
    p = _obj(p, where, ("pivot", "shapes", "keys") if keyed else ("pivot", "shapes"))
    pivot = p.get("pivot", [0.0, 0.0])
    if not isinstance(pivot, list) or len(pivot) < 2:
        raise ValueError(f"{where}: pivot은 [x, y]여야 합니다 ({_short(pivot)})")
    if len(pivot) > 2:  # (a paid answer: the first two kept, read as numbers below)
        fixes.append(f"{where} pivot: 숫자 {len(pivot)}개 → 앞의 2개 ([x, y])")
        pivot = pivot[:2]
    pivot = [_r2(_number(v, f"{where} pivot")) for v in pivot]  # (past SHAPE_COORD: fit_coords fits the whole graphic)
    shapes = _capped(_list(p, "shapes", where), MAX_SHAPES, fixes, f"{where} 도형")
    shapes = [c for j, s in enumerate(shapes) if (c := _clean_shape(s, f"{where} 도형 {j + 1}", fixes)) is not None]
    if not shapes:
        fixes.append(f"{where}: 도형이 없어 뺌")
        return None
    out = {"pivot": pivot, "shapes": shapes}
    if keyed:
        keys = clean_piece_keys(_own_keys_capped(_list(p, "keys", where), frames, fixes, f"{where} 키"), frames, fixes, where)
        if not keys:
            fixes.append(f"{where}: 키가 없어 보이지 않으므로 뺌")
            return None
        out["keys"] = keys
    return out


def _scaled(graphic, s):
    """The graphic s times as big about its anchor: shapes, pivots and moves (the lines as thick)."""
    out = copy.deepcopy(graphic)
    for piece in out["pieces"]:
        piece["pivot"] = [_r2(v * s) for v in piece["pivot"]]
        for shape in piece["shapes"]:
            if shape["type"] == "path":
                shape["d"] = _write_d([(c, [(x * s, y * s) for x, y in pts]) for c, pts in _parse_d(shape["d"], "")])
            else:
                for k in _SIZES[shape["type"]]:
                    shape[k] = _r2(shape[k] * s) if k in ("cx", "cy") else max(0.01, _r2(shape[k] * s))
        for k in piece.get("keys", []):  # (an unkeyed graphic: the defs of a file, an import's)
            k["x"], k["y"] = round(k["x"] * s, 3) + 0.0, round(k["y"] * s, 3) + 0.0
    return out


FIT_SLACK = 0.01     # r: the numbers are written to two decimals, so a graphic this near the limit is within it


def _extent(graphic):
    """[x0, y0, x1, y1] in r of every piece's pivot, path points (control points too) and circle's or ellipse's box."""
    xs, ys = [], []
    for piece in graphic["pieces"]:
        xs.append(piece["pivot"][0])
        ys.append(piece["pivot"][1])
        for shape in piece["shapes"]:
            if shape["type"] == "path":
                for _, pts in _parse_d(shape["d"], ""):
                    xs += [x for x, _ in pts]
                    ys += [y for _, y in pts]
            else:
                rx, ry = shape.get("rx", shape.get("r")), shape.get("ry", shape.get("r"))
                xs += [shape["cx"] - rx, shape["cx"] + rx]
                ys += [shape["cy"] - ry, shape["cy"] + ry]
    return [min(xs), min(ys), max(xs), max(ys)]


def _moved_whole(graphic, dx, dy):
    """The graphic with its shapes and pivots moved by (-dx, -dy) and every key's x and y by (+dx, +dy): drawn where
    it was, in other coordinates (a piece turns and sizes about its pivot, which moves with its shapes)."""
    out = copy.deepcopy(graphic)
    for piece in out["pieces"]:
        piece["pivot"] = [_r2(piece["pivot"][0] - dx), _r2(piece["pivot"][1] - dy)]
        for shape in piece["shapes"]:
            if shape["type"] == "path":
                shape["d"] = _write_d([(c, [(x - dx, y - dy) for x, y in pts]) for c, pts in _parse_d(shape["d"], "")])
            else:
                shape["cx"], shape["cy"] = _r2(shape["cx"] - dx), _r2(shape["cy"] - dy)
        for k in piece["keys"]:
            k["x"], k["y"] = round(k["x"] + dx, 3) + 0.0, round(k["y"] + dy, 3) + 0.0
    return out


def fit_coords(graphic, fixes):
    """A cleaned graphic with every shape coordinate and pivot within ±SHAPE_COORD (a new dict; the given one is not
    changed). One that is within comes back as it is. One past it is moved whole first, shapes and pivots one way and
    every key's x, y the other, so it is drawn where it was (said), when it is no wider or higher than the range and
    the moved keys stay within ±MOVE. Otherwise (too wide, a key would move past MOVE, or no keys to move back: a
    graphic of a file) it is shrunk whole about its anchor by one scale (said). The shape is kept either way: no point
    is cut by itself."""
    x0, y0, x1, y1 = _extent(graphic)
    limit = SHAPE_COORD + FIT_SLACK
    if max(-x0, -y0, x1, y1) <= limit:
        return copy.deepcopy(graphic)
    name = graphic["name"]
    keyed = all("keys" in p for p in graphic["pieces"])
    if keyed and x1 - x0 <= 2 * SHAPE_COORD and y1 - y0 <= 2 * SHAPE_COORD:
        dx = x1 - SHAPE_COORD if x1 > limit else x0 + SHAPE_COORD if x0 < -limit else 0.0
        dy = y1 - SHAPE_COORD if y1 > limit else y0 + SHAPE_COORD if y0 < -limit else 0.0
        if all(abs(k["x"] + dx) <= MOVE and abs(k["y"] + dy) <= MOVE
               for p in graphic["pieces"] for k in p["keys"]):
            fixes.append(f"그림 {name}: 도형이 기준점에서 {SHAPE_COORD:g}r을 넘어 모양 그대로 옮김")
            return _moved_whole(graphic, dx, dy)
    s = SHAPE_COORD / max(-x0, -y0, x1, y1)  # (not rounded: a huge drawing's s would round to 0)
    fixes.append(f"그림 {name}: 도형이 기준점에서 {SHAPE_COORD:g}r을 넘어 모양 그대로 {s:.2f}배로 줄임")
    return _scaled(graphic, s)


def graphic_shifted(graphic, dx, dy):
    """The graphic moved by (dx, dy) r: every key's x and y (a copy)."""
    out = copy.deepcopy(graphic)
    for piece in out["pieces"]:
        for k in piece["keys"]:
            k["x"], k["y"] = round(k.get("x", 0.0) + dx, 3) + 0.0, round(k.get("y", 0.0) + dy, 3) + 0.0
    return out


def fit_graphic(graphic, frames, fixes):
    """The graphic within the canvas on the reference face at every frame: as it is, or shrunk toward its anchor by
    the largest step of FIT_STEP that brings it in (said)."""
    if inside_canvas(graphic, frames):
        return graphic
    ref = reference()
    (w, h), anchor = ref["canvas"], np.array(ref["anchors"][graphic["anchor"]], float)
    room = 1.0
    for c in _placed_corners(graphic, frames):  # (the lines keep their width: a first guess, checked below)
        d = c - anchor
        for axis, size in ((0, w), (1, h)):
            out_lo, out_hi = d[:, axis].min(), d[:, axis].max()
            if out_lo < 0:
                room = min(room, anchor[axis] / -out_lo)
            if out_hi > 0:
                room = min(room, (size - anchor[axis]) / out_hi)
    s = math.floor(room / FIT_STEP + 1e-9) * FIT_STEP
    while True:
        if s <= 0:
            s = FIT_STEP / 2 if s == 0 else s / 2  # (below the steps: only a graphic far past the canvas)
        small = _scaled(graphic, round(s, 4))
        if inside_canvas(small, frames) or s < 1e-3:
            fixes.append(f"그림 {graphic['name']}: 대표 얼굴에서 캔버스({w}×{h}) 밖으로 나가 기준점 쪽으로 "
                         f"{round(s, 4):g}배로 줄임")
            return small
        s = s - FIT_STEP if s > FIT_STEP + 1e-9 else s / 2


def _clean(items, frames, fixes, taken, keyed, cap=MAX_GRAPHICS):
    if not isinstance(items, list):
        raise ValueError("graphics: 목록이어야 합니다")
    if cap < MAX_GRAPHICS and len(items) > cap:  # (the room the base's graphics leave)
        fixes.append(f"그림 {len(items)}개 → {cap}개 (상한 {MAX_GRAPHICS}개에 베이스의 그림 {MAX_GRAPHICS - cap}개가 "
                     "들어 있어 뒤의 것을 뺌)")
        items = items[:cap]
    items = _capped(items, MAX_GRAPHICS, fixes, "그림")
    used, out = set(taken), []
    for g in items:
        g = _obj(g, "그림", ("name", "anchor", "pieces"))
        name = g.get("name")
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise ValueError(f"그림 이름 {_short(name)}: 영어 소문자로 시작하는 소문자·숫자 16자 이내여야 합니다")
        anchor = g.get("anchor")
        if not isinstance(anchor, str) or anchor not in ANCHORS:
            raise ValueError(f"그림 {name}: 모르는 기준점 {_short(anchor)} ({', '.join(ANCHORS)} 중 하나)")
        if "pieces" not in g:
            raise ValueError(f"그림 {name}: pieces가 없습니다")
        new = _free(name, used)
        if new != name:
            fixes.append(f"그림 이름 {name} → {new} ({'베이스' if name in taken else '앞의 그림'}에 같은 이름이 있음)")
        used.add(new)
        where = f"그림 {new}"
        pieces = _capped(_list(g, "pieces", where), MAX_PIECES, fixes, f"{where} 조각")
        pieces = [c for i, p in enumerate(pieces)
                  if (c := _clean_piece(p, frames, fixes, f"{where} 조각 {i + 1}", keyed)) is not None]
        if not pieces:
            fixes.append(f"{where}: 남은 조각이 없어 뺌")
            continue
        graphic = fit_coords({"name": new, "anchor": anchor, "pieces": pieces}, fixes)
        out.append(fit_graphic(graphic, frames, fixes) if keyed else graphic)
    return out


def clean_graphics(items, frames, fixes, taken=frozenset(), kept=0):
    """The AI's graphics cleaned (keys too), what was changed said in fixes (Korean). A wrong format, a name that is
    not NAME, an anchor or a shape there is none of, a path command other than M L H V C Q Z raise ValueError naming
    it. Fixed and said: a graphic named as one of `taken` (the base's) or an earlier one renamed with a number; what
    is past a cap left out from the back (the graphics past MAX_GRAPHICS less the `kept` the base keeps too: the motion
    holds both); moves, sizes, turns, widths, opacities cut to their ranges; coordinates past ±SHAPE_COORD not
    cut point by point: the graphic moved whole or shrunk whole (fit_coords);
    paths rewritten absolute; colors snapped to the palette, a fill and a stroke the fill alone, a white line the
    sigh's edge; keys within the motion, hidden at both ends, a show never changing by POP in under SHOW_FRAMES; a
    graphic past the canvas on the reference face shrunk toward its anchor."""
    return _clean(items, frames, fixes, taken, keyed=True, cap=max(0, MAX_GRAPHICS - kept))


def defs(graphics):
    """The shapes of cleaned graphics without their keys (Motion.graphics: the moves are in the tracks)."""
    return [{"name": g["name"], "anchor": g["anchor"],
             "pieces": [{"pivot": list(p["pivot"]), "shapes": copy.deepcopy(p["shapes"])} for p in g["pieces"]]}
            for g in graphics]


GRAPHIC_PART = re.compile(r"g_(.+)_(\d+)")  # what part_name writes


def part_name(graphic, i):
    """The part and the bone a graphic's piece i plays as (its tracks', its layer's)."""
    return f"g_{graphic}_{i}"


def graphic_of(name, graphics):
    """The name of the graphic of `graphics` a part name (part_name) is a piece of, or None."""
    m = GRAPHIC_PART.fullmatch(name)
    if m is None:
        return None
    return next((g["name"] for g in graphics if g["name"] == m.group(1) and int(m.group(2)) < len(g["pieces"])),
                None)


def graphic_tracks(graphics, frames):
    """({part: BoneMotion}, {part: opacity Track}) of cleaned graphics' pieces: the keys eased frame by frame (one
    linear key a frame, as motion_edit lays its tracks). Moved by (x, y) × the reference face's r px (the tracks are
    shared by every face), turned in degrees, sized (s, s) %, shown 0..100. The bone is at rest on the first and the
    last frame (the motions' rule; the piece is hidden there, so nothing is seen of it)."""
    r = reference()["r"]
    track = lambda values: Track(list(enumerate(values)), [LINEAR] * frames)  # noqa: E731
    bones, opacity = {}, {}
    for g in graphics:
        for i, piece in enumerate(g["pieces"]):
            poses = [values_at(piece["keys"], f) for f in range(frames + 1)]
            for end in (0, frames):
                poses[end] = {**poses[end], "x": 0.0, "y": 0.0, "rotate": 0.0, "scale": 100.0}
            name = part_name(g["name"], i)
            bones[name] = BoneMotion(translate=track([[p["x"] * r, p["y"] * r] for p in poses]),
                                     rotate=track([p["rotate"] for p in poses]),
                                     scale=track([[p["scale"], p["scale"]] for p in poses]))
            opacity[name] = track([p["show"] for p in poses])
    return bones, opacity


# ---- drawing: a motion's pieces as parts of the face item's rig (the bake and the preview alike)

GRAPHIC_BAND = 1001  # stacked over the existing marks (catalog_rig.EFFECT_BANDS: 1000), so over hats and glasses
GRAPHICS_DIR = app_paths.data_path("build", "motion_graphics")  # the pieces' SVGs, named by their content


def _px(v):
    return f"{round(v, 2) + 0.0:.2f}"  # (+ 0.0: never -0.00)


def piece_markup(piece, anchor_px, r):
    """A piece's shapes as SVG paths in a face's px (its anchor at anchor_px, r px an eye radius), as drawn at rest:
    the paths and paints svg_to_lottie reads (a fill, or a round stroke with no fill), the palette's colors only."""
    ax, ay = (float(v) for v in anchor_px)
    out = []
    for s in piece["shapes"]:
        if s["type"] == "path":
            d = "".join(c + " ".join(f"{_px(ax + r * x)} {_px(ay + r * y)}" for x, y in pts)
                        for c, pts in _parse_d(s["d"], ""))
        elif s["type"] == "circle":
            d = generated._circle_d(ax + r * s["cx"], ay + r * s["cy"], r * s["r"])
        else:
            d = generated._ellipse_d(ax + r * s["cx"], ay + r * s["cy"], r * s["rx"], r * s["ry"])
        opacity = f"{s['opacity']:.2f}"
        color = s.get("fill", s.get("stroke"))
        # (the one string put into an attribute: a saved or imported motion's shapes come here uncleaned)
        if not isinstance(color, str) or color not in PALETTE.values():
            raise ValueError(f"그림의 색 {_short(color)}이(가) 팔레트에 없습니다")
        if "fill" in s:
            out.append(f'<path d="{d}" fill="{s["fill"]}" fill-opacity="{opacity}"/>')
        else:
            out.append(f'<path d="{d}" fill="none" stroke="{s["stroke"]}" stroke-width="{r * s["width"]:.2f}" '
                       f'stroke-opacity="{opacity}" stroke-linecap="round" stroke-linejoin="round"/>')
    return "".join(out)


def _write_svg(markup, canvas):
    """The path (relative to ROOT when under it) of a canvas-sized SVG of the markup (generated.write_part's head),
    written once: named by its content, the same piece on the same face is the same file."""
    w, h = canvas
    text = (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" '
            f'xmlns="http://www.w3.org/2000/svg">{markup}</svg>')
    path = GRAPHICS_DIR / f"{hashlib.sha1(text.encode()).hexdigest()[:16]}.svg"
    if not path.exists():
        GRAPHICS_DIR.mkdir(parents=True, exist_ok=True)
        # (whole or not at all, a temp file of its own: processes bake at once, and the server's threads)
        fd, tmp = tempfile.mkstemp(dir=GRAPHICS_DIR, prefix=f".{path.stem}.", suffix=".tmp")
        try:
            os.fchmod(fd, 0o644)  # (as the other parts' SVGs: mkstemp makes it the owner's only)
            with os.fdopen(fd, "w") as f:
                f.write(text)
            if path.exists():  # (written meanwhile by another: the same content)
                os.unlink(tmp)
            else:
                os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
    return str(path.relative_to(ROOT) if path.is_relative_to(ROOT) else path)


def with_graphics(rig, owned, motion):
    """(rig, owned) with the motion's graphics added as parts of the face (a copy: the rig and owned stay as they
    are, live_compose keeps its rigs between calls): each piece a hidden part with a bone of its name
    (part_name: its tracks move and show it) on its anchor's bone, its pivot at the anchor + pivot × r of this face
    (geometry["marks"]), its shapes in this face's px. Put after every part (no other part's order changes), the
    last piece first: drawn in front, as the later shape of an SVG. owned: ("effect", GRAPHIC_BAND) each. A motion
    without graphics: the very rig and owned."""
    if not motion.graphics:
        return rig, owned
    marks = rig.geometry["marks"]
    r = marks["r"]
    canvas = reference()["canvas"]  # (every avatar's)
    z = next((p["z"] for p in rig.parts if p["name"] == "exclaim"), 0)  # (the marks': the eye's)
    out = copy.copy(rig)
    out.parts, out.bones = list(rig.parts), dict(rig.bones)
    out.__dict__.pop("_world_cache", None)  # (the original's: its bones only)
    owned = dict(owned)
    added = []
    for g in motion.graphics:
        anchor = np.asarray(marks[g["anchor"]], float)
        for i, piece in enumerate(g["pieces"]):
            name = part_name(g["name"], i)
            pivot = anchor + r * np.asarray(piece["pivot"], float)
            out.bones[name] = Bone(name, (float(pivot[0]), float(pivot[1])), ANCHORS[g["anchor"]])
            added.append({"id": name, "name": name, "z": z, "x": 0.0, "y": 0.0, "width": canvas[0],
                          "height": canvas[1], "svg": _write_svg(piece_markup(piece, anchor, r), canvas),
                          "bone": name, "role": "generated", "hidden": True, "pivot": pivot})
            owned[name] = ("effect", GRAPHIC_BAND)
    out.parts += reversed(added)
    return out, owned


def preview_svg(graphic, motion):
    """A graphic of a made motion alone, as the maker's 「새 그림」 shows it: on the reference face's r, each piece
    posed as its tracks have it at the frame it is most shown at (the first of them), that show its opacity; the
    view around the posed pieces."""
    ref = reference()
    r, anchor = ref["r"], np.asarray(ref["anchors"][graphic["anchor"]], float)
    groups, corners = [], []
    for i, piece in enumerate(graphic["pieces"]):
        name = part_name(graphic["name"], i)
        show = motion.opacity.get(name)
        shows = [float(show.value(f)) if show else 0.0 for f in range(motion.frames + 1)]  # (no track: hidden, as drawn)
        f = shows.index(max(shows))
        bm = motion.bones.get(name, BoneMotion())
        dx, dy = (float(v) for v in bm.translate.value(f)) if bm.translate else (0.0, 0.0)
        turn = float(bm.rotate.value(f)) if bm.rotate else 0.0
        size = float(bm.scale.value(f)[0]) if bm.scale else 100.0
        pose = {"x": dx / r, "y": dy / r, "rotate": turn, "scale": size}
        corners.append(place(_piece_corners(piece), piece["pivot"], pose, r, anchor))
        px, py = anchor + r * np.asarray(piece["pivot"], float)
        transform = (f"translate({_px(px + dx)} {_px(py + dy)}) rotate({_px(turn)}) scale({size / 100:.4f}) "
                     f"translate({_px(-px)} {_px(-py)})")
        groups.append(f'<g transform="{transform}" opacity="{max(shows) / 100:.2f}">'
                      f'{piece_markup(piece, anchor, r)}</g>')
    pts = np.concatenate(corners)
    pad = 0.25 * r
    (x0, y0), (x1, y1) = pts.min(axis=0) - pad, pts.max(axis=0) + pad
    return (f'<svg viewBox="{_px(x0)} {_px(y0)} {_px(x1 - x0)} {_px(y1 - y0)}" fill="none" '
            f'xmlns="http://www.w3.org/2000/svg">{"".join(groups)}</svg>')


CANDIDATE_URL = "data:image/svg+xml;base64,"


def candidate_svg(pieces, anchor):
    """A shape candidate of a plan's new graphic (its cleaned pieces: {"pivot", "shapes"}, keys or none) as the plan
    card shows it: every piece at rest and fully shown on the reference face's r at `anchor`, the later piece in front,
    the view around them as preview_svg crops it, its size in px that view's. The palette's colors only (piece_markup
    refuses another) and nothing but numbers and those colors in it: no word of the AI's. A data URL
    (CANDIDATE_URL + the SVG in base64) for an <img>, never markup of the page's. ValueError for an anchor there is none
    of, no pieces, or a color off the palette."""
    if anchor not in ANCHORS:
        raise ValueError(f"기준점 {_short(anchor)}이(가) 없습니다")
    if not pieces:
        raise ValueError("조각이 없습니다")
    ref = reference()
    r, at = ref["r"], np.asarray(ref["anchors"][anchor], float)
    markup = "".join(piece_markup(piece, at, r) for piece in pieces)
    pts = np.concatenate([place(_piece_corners(piece), piece["pivot"], {}, r, at) for piece in pieces])
    pad = 0.25 * r
    (x0, y0), (x1, y1) = pts.min(axis=0) - pad, pts.max(axis=0) + pad
    svg = (f'<svg width="{_px(x1 - x0)}" height="{_px(y1 - y0)}" '
           f'viewBox="{_px(x0)} {_px(y0)} {_px(x1 - x0)} {_px(y1 - y0)}" fill="none" '
           f'xmlns="http://www.w3.org/2000/svg">{markup}</svg>')
    return CANDIDATE_URL + base64.b64encode(svg.encode("ascii")).decode("ascii")


def check_defs(graphics):
    """Graphics read from a file (an import): as cleaning leaves them, else ValueError saying what it would change.
    A file is not a paid answer: nothing is fixed, a bad one is refused."""
    fixes = []
    out = _clean(graphics, 0, fixes, frozenset(), keyed=False)
    if fixes:
        more = f" 외 {len(fixes) - 1}곳" if len(fixes) > 1 else ""
        raise ValueError(f"그림을 정리하면 바뀌는 곳이 있습니다: {fixes[0]}{more}")
    if out != graphics:
        raise ValueError("그림이 정리한 형식과 다릅니다 (숫자의 자릿수, 색의 대문자, 빠진 항목)")
    return out


# ---- warnings: what a drawn graphic does past the existing marks (shown to the designer, never fixed)

BIG = 1.5            # corner to corner of what is seen at once, times the marks' largest
FAST = 1.5           # a piece's move in one frame, times the marks' fastest
SEEN = POP           # a piece shown this much (of 100) counts as seen: for its size, covering the face, meeting a mark
COVER = 0.25         # a piece covers the face when its box covers this share of an eye's disc or of the mouth's box
DISC_STEPS = 21      # sample points across an eye's disc (a share of the disc is counted on them)
# a piece comes (again) when its show rises past this. Not POP: an alternation of 0 and 100 every frame that cleaning
# cannot spread is softened to 0 and POP - 1, which blinks on the screen all the same
BLINK_FROM = POP // 2
BLINK_TIMES = 3      # more comings than this ...
BLINK_SPAN = 30      # ... within this many frames is a blink


def _poses(m, graphic):
    """[[{x, y (r), rotate, scale (%), show} for each frame 0..frames] for each piece]: where the motion's tracks put
    the pieces, on the reference face's r (the tracks are in its px). A piece with no track of show is not drawn: 0."""
    r = reference()["r"]
    out = []
    for i in range(len(graphic["pieces"])):
        name = part_name(graphic["name"], i)
        bm, show = m.bones.get(name, BoneMotion()), m.opacity.get(name)
        poses = []
        for f in range(m.frames + 1):
            dx, dy = (float(v) for v in bm.translate.value(f)) if bm.translate else (0.0, 0.0)
            poses.append({"x": dx / r, "y": dy / r, "rotate": float(bm.rotate.value(f)) if bm.rotate else 0.0,
                          "scale": float(bm.scale.value(f)[0]) if bm.scale else 100.0,
                          "show": float(show.value(f)) if show else 0.0})
        out.append(poses)
    return out


def _disc_points(eye):
    """DISC_STEPS² sample points over the square around an eye (cx, cy, radius) that lie in its disc, in px."""
    cx, cy, rad = eye
    g = np.linspace(-1.0, 1.0, DISC_STEPS)
    xs, ys = np.meshgrid(g, g)
    keep = xs ** 2 + ys ** 2 <= 1.0
    return np.stack([cx + rad * xs[keep], cy + rad * ys[keep]], axis=1)


def _share_of_disc(box, points):
    """The share (0..1) of an eye's sample points (_disc_points) inside a px box (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = box
    return float(np.mean((points[:, 0] >= x0) & (points[:, 0] <= x1) & (points[:, 1] >= y0) & (points[:, 1] <= y1)))


def _share_of_box(box, other):
    """The share (0..1) of the px box `other` that a px box covers."""
    w = min(box[2], other[2]) - max(box[0], other[0])
    h = min(box[3], other[3]) - max(box[1], other[1])
    return max(0.0, w) * max(0.0, h) / ((other[2] - other[0]) * (other[3] - other[1]))


def mark_anchor(name, parts, ref):
    """The anchor an existing mark clip is drawn from: its record in the reference (by the clip's name, else by a part
    of it: the dizzy stars' star_a), else None. A mark not recorded (the sweat, the sigh, the heartbeat...) is drawn
    from where its own part is, not known to be at an anchor: no meeting with it is warned."""
    for key in (name, *parts):
        if key in ref["marks"]:
            return ref["marks"][key]["anchor"]
    return None


def _marks_shown(m, ref):
    """[(anchor, label, frames)] of the existing marks (rig_pose.MARK_CLIPS) the motion shows, and the frames it does:
    the recorded ones only (mark_anchor)."""
    out = []
    for name, (_, parts) in rig_pose.MARK_CLIPS.items():
        if mark_anchor(name, parts, ref) is None:
            continue
        tracks = [m.opacity[p] for p in parts if p in m.opacity]
        frames = {f for f in range(m.frames + 1) if any(float(t.value(f)) >= SEEN for t in tracks)}
        if frames:
            out.append((mark_anchor(name, parts, ref), rig_pose.MARK_LABELS.get(name, name), frames))
    return out


def _comings(poses):
    """The most times a piece comes (its show rising past BLINK_FROM) within BLINK_SPAN frames."""
    up = [p["show"] >= BLINK_FROM for p in poses]
    came = [f for f, on in enumerate(up) if on and (f == 0 or not up[f - 1])]
    return max((sum(1 for later in came[i:] if later < first + BLINK_SPAN) for i, first in enumerate(came)),
               default=0)


def _seen_at(graphic, pose_of, frames):
    """[(frame, [(piece index, its box's px corners)])] of the frames 0..frames some piece is seen at (show of SEEN or
    more), on the reference face; pose_of(i, f) is piece i's pose at frame f."""
    ref = reference()
    r, anchor = ref["r"], np.asarray(ref["anchors"][graphic["anchor"]], float)
    corners = [_piece_corners(p) for p in graphic["pieces"]]
    out = []
    for f in range(frames + 1):
        seen = []
        for i, piece in enumerate(graphic["pieces"]):
            pose = pose_of(i, f)
            if pose["show"] >= SEEN:
                seen.append((i, place(corners[i], piece["pivot"], pose, r, anchor)))
        if seen:
            out.append((f, seen))
    return out


def _on_keys(graphic):
    return lambda i, f: values_at(graphic["pieces"][i]["keys"], f)


def _most(seen, measure):
    """The largest of measure(px points of what is seen at a frame) / r over the frames, 0 when nothing is seen."""
    r = reference()["r"]
    return max((measure(np.concatenate([c for _, c in pieces])) / r for _, pieces in seen), default=0.0)


def _diagonal(pts):
    return float(np.hypot(*(pts.max(axis=0) - pts.min(axis=0))))


def graphic_size(graphic, frames):
    """The biggest a cleaned graphic is at one time, in r: corner to corner of the pieces seen then (show of SEEN or
    more), posed by their keys on the reference face. 0 when it is never seen."""
    return _most(_seen_at(graphic, _on_keys(graphic), frames), _diagonal)


def graphic_width(graphic, frames):
    """The widest a cleaned graphic is at one time, in r (as graphic_size, across x only)."""
    return _most(_seen_at(graphic, _on_keys(graphic), frames), lambda pts: float(np.ptp(pts[:, 0])))


def graphic_extent(graphic, frames):
    """(x0, y0, x1, y1) in r from the anchor around every piece's box at every frame it is seen at (all the cleaned
    graphic shows, over the whole time), on the reference face; None when it is never seen."""
    seen = _seen_at(graphic, _on_keys(graphic), frames)
    if not seen:
        return None
    ref = reference()
    pts = (np.concatenate([c for _, pieces in seen for _, c in pieces]) - ref["anchors"][graphic["anchor"]]) / ref["r"]
    (x0, y0), (x1, y1) = pts.min(axis=0), pts.max(axis=0)
    return float(x0), float(y0), float(x1), float(y1)


def _warn_graphic(m, g, ref, marks, sized=frozenset()):
    """One graphic's warnings, a kind once (graphic_warnings)."""
    said, r = f"새 그림 {g['name']}", ref["r"]
    anchor, poses = np.asarray(ref["anchors"][g["anchor"]], float), _poses(m, g)
    corners = [_piece_corners(p) for p in g["pieces"]]
    discs = [_disc_points(eye) for eye in ref["eyes"]]

    def placed(i, f):  # a piece's box corners in px, posed as at a frame
        return place(corners[i], g["pieces"][i]["pivot"], poses[i][f], r, anchor)
    out = []
    # the biggest it is at one time (the pieces seen then), corner to corner (graphic_size, on the tracks); not of a
    # graphic whose size the brief chose
    size = _most(_seen_at(g, lambda i, f: poses[i][f], m.frames), _diagonal)
    if size > BIG * ref["markMax"] and g["name"] not in sized:
        out.append(f"{said}: 기존 기호보다 큽니다 ({size:.1f}r, 기호 최대 {ref['markMax']:.1f}r)")
    # over the eyes or the mouth: a piece's box, at any frame it is seen, covering a good part of one (COVER)
    over = set()
    for i, ps in enumerate(poses):
        for f in (f for f, p in enumerate(ps) if p["show"] >= SEEN):
            pts = placed(i, f)
            box = (*pts.min(axis=0), *pts.max(axis=0))
            if any(_share_of_disc(box, d) >= COVER for d in discs):
                over.add("눈")
            if _share_of_box(box, ref["mouth"]) >= COVER:
                over.add("입")
    if over:
        out.append(f"{said}: 얼굴({'·'.join(k for k in ('눈', '입') if k in over)})을 가립니다")
    # the fastest a piece moves in one frame, in the frames it is shown in
    speed = max((math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for ps in poses for a, b in zip(ps, ps[1:])
                 if max(a["show"], b["show"]) > 0), default=0.0)
    if speed > FAST * ref["speed"]:
        out.append(f"{said}: 기존 기호보다 훨씬 빠르게 움직입니다 ({speed:.2f}r/프레임, 기호 최대 {ref['speed']:.2f}r)")
    # a line thicker or thinner than the marks'
    lo, hi = ref["strokes"]
    off = next((s["width"] for p in g["pieces"] for s in p["shapes"]
                if "stroke" in s and not lo - 1e-9 <= s["width"] <= hi + 1e-9), None)
    if off is not None:
        out.append(f"{said}: 선 굵기가 기존 기호 범위를 벗어납니다 ({off:.2f}r, 기호 {lo:g}~{hi:g}r)")
    # shown at the same time as an existing mark drawn from the same anchor
    shown = {f for f in range(m.frames + 1) if any(ps[f]["show"] >= SEEN for ps in poses)}
    meets = [label for a, label, frames in marks if a == g["anchor"] and frames & shown]
    if meets:
        out.append(f"{said}: 기존 기호({', '.join(meets)})와 같은 기준점({g['anchor']})에서 같은 때에 보입니다")
    times = max((_comings(ps) for ps in poses), default=0)
    if times > BLINK_TIMES:
        out.append(f"{said}: {BLINK_SPAN}프레임 안에 {times}번 나타났다 사라져 깜빡입니다")
    return out


def graphic_warnings(m, sized=frozenset()):
    """What the motion's drawn graphics do past the existing marks, in Korean, a kind once for a graphic; [] for a
    motion with none. Measured on the reference face (reference()), from the motion's tracks: bigger than BIG × the
    marks' largest (what is seen at one time, corner to corner; not said of a graphic named in `sized`, whose size the
    brief chose), covering COVER of an eye or of the mouth at any
    frame it is seen (a mark on a cheek touches the eye's edge: no cover), faster in one frame
    than FAST × the marks' fastest, a line outside the marks' widths, shown while an existing mark of the same
    anchor is, and coming more than BLINK_TIMES times within BLINK_SPAN frames. Only said: nothing is fixed (the
    designer may have asked for it)."""
    if not m.graphics:
        return []
    ref = reference()
    marks = _marks_shown(m, ref)
    return [line for g in m.graphics for line in _warn_graphic(m, g, ref, marks, sized)]
