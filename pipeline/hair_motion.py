"""Hair that bends at its ends: the roots stay on the head, the ends follow it a beat late and settle (follow), and a
gust of wind may blow them once a motion (wind). docs/item-motion.md has the rules; the 「헤어」 tab edits them.

Each hair layer (PARTS: the front's and the back's) whose drawing hangs MIN_HANG px or more
below its root line gets two bones under its own (<part>_mid at the root line, <part>_tip halfway down, on the mid)
and a skin: weight 0 above the root line, blending into the mid bone down to the middle of what hangs, then into
the tip bone at its lowest point. The bones only move (no turn: a side lock is not lifted). Their tracks are worked
out from the motion: the lag of the hanging middle and end behind where the head takes them (a damped spring driven
by the head's own motion, in the head's frame), plus the gust. Frame 0 and the last frame are always the rest.

hair_motion.json keeps the hairs a designer changed (the others are DEFAULT): the one of the catalog version in use
(catalogs/<version>/, catalog_store.settings_path), which the studio reads and writes; the git catalog/hair_motion.json
is the tests' settings and the seed a Mac's first load copies (editing it does not change the version the studio uses).
  {"hair017": {"front": {"follow": "normal", "wind": null}, "back": {"follow": "strong", "wind": "weak"}}}
read only through load() (overridden(): a preview's settings not saved). with_hair() makes a copy of the rig and the
motion it is given; catalog_rig calls it where it bakes, composes live and previews a hair, never in item_rig (what
the engine bundle's items: the engine bends it from hair/<item>.json, engine_bundle.hair_pack). In acting (the acting
and chat tabs, the acting check: catalog_rig.live_compose(acting=True)) the wind is not blown.
"""
import contextlib
import contextvars
import copy
import dataclasses
import hashlib
import json
import os
from pathlib import Path

import numpy as np

import catalog_store
from rig_model import LINEAR, Bone, BoneMotion, Skin, Track, cubic_bezier_ease
from svg_to_lottie import bezier_points, load_svg_paths, parse_d

ROOT = Path(__file__).resolve().parent.parent
HAIR_MOTION = Path(os.environ.get("AVATAR_HAIR_MOTION") or catalog_store.settings_path("hair_motion.json"))
HAIR_SLOT = "hair"
VERSION = 1  # what the fragments of a hair are made with: raised when how it moves changes (they go stale)

# core_hair: the front hair under a hat; deco_hair: its side locks; back_deco_hair: the back hair under a hat
PARTS = {"front": ("front_hair", "core_hair", "deco_hair"), "back": ("back_hair", "back_deco_hair")}
STRENGTHS = ("weak", "normal", "strong")
FOLLOWS = (*STRENGTHS, "off")
FOLLOW_TIMES = {"weak": 0.5, "normal": 1.0, "strong": 1.6}
WIND_TIMES = {"weak": 0.6, "normal": 1.0, "strong": 1.4}
DEFAULT = {"front": {"follow": "normal", "wind": None}, "back": {"follow": "normal", "wind": None}}

# where it bends (canvas px of 545 x 763; the sample face every hair is rigged with)
FACE_BOX = (146.0, 150.0, 391.0, 392.0)
MIN_HANG = 30              # px a layer must hang below its root line to bend (shorter: it stays as drawn)
FRONT_ROOT = 0.25          # the front's root line: the face's top + this share of its height (the forehead)
BACK_ROOT = (0.1, 0.5)     # the back's: below this share of the layer's own height, and of the face's
# how it follows (the values of the spike the user picked, build/hair_spike)
REACH = {"front": 0.07, "back": 0.08}   # the furthest sideways, x what hangs below the root line x where the point is
LIFT = (0.05, 0.02)                     # the furthest lift up / stretch down, likewise
SWING = {"front": 14, "back": 20}       # frames of one free swing; the end swings TIP_SLOWER times slower
TIP_SLOWER = 1.3
DAMPING = 0.3
SETTLE = 10                             # the last frames eased to rest
STEP, PROBE = 0.25, 0.5                 # frames: the spring's step, the head's acceleration measured over +-PROBE
# the gust: in over WIND_SPAN[0..1], out over [2..3] of the motion's length; flutter period and share; lift; the
# end's lag in frames
WIND_SPAN = (0.1, 0.35, 0.6, 0.9)
WIND_MOST = 90  # frames: a longer motion (an acted script) has its gust over its first WIND_MOST, then is still
FLUTTER = (16, 0.25)
WIND_LIFT = 0.15
WIND_LAG = 4

_OVERRIDE = contextvars.ContextVar("hair_override", default=None)


# ---------------------------------------------------------------- settings
def load(path=None):
    """The settings: HAIR_MOTION (the version folder's, else git's), with the hairs an `overridden` block sets in their place."""
    path = Path(path or HAIR_MOTION)
    config = json.loads(path.read_text()) if path.exists() else {}
    override = _OVERRIDE.get()
    if override:
        config = {**config, **override}
    return config


@contextlib.contextmanager
def overridden(settings_by_item):
    """Within the block (this thread alone), load() gives these hairs' settings in place of the file's."""
    token = _OVERRIDE.set(dict(settings_by_item))
    try:
        yield
    finally:
        _OVERRIDE.reset(token)


def clean_settings(settings):
    """The settings with DEFAULT filled in where a part or a key is missing. ValueError (Korean) for anything else: a
    part not "front"/"back", a key not "follow"/"wind", a follow not FOLLOWS, a wind not None or STRENGTHS."""
    if not isinstance(settings, dict):
        raise ValueError("헤어 설정은 {front, back} 객체여야 합니다")
    out = copy.deepcopy(DEFAULT)
    for part, got in settings.items():
        if part not in DEFAULT:
            raise ValueError(f"헤어 설정의 부분은 front, back 중 하나여야 합니다: {str(part)[:20]}")
        if not isinstance(got, dict):
            raise ValueError(f"{part}: {{follow, wind}} 객체여야 합니다")
        for key, value in got.items():
            if key == "follow":
                if value not in FOLLOWS:
                    raise ValueError(f"{part}.follow는 {', '.join(FOLLOWS)} 중 하나여야 합니다")
            elif key == "wind":
                if value is not None and value not in STRENGTHS:
                    raise ValueError(f"{part}.wind는 null 또는 {', '.join(STRENGTHS)} 중 하나여야 합니다")
            else:
                raise ValueError(f"{part}: 모르는 항목 {str(key)[:20]}")
            out[part][key] = value
    return out


def settings_for(item):
    """The hair's settings (DEFAULT filled in), a copy."""
    got = load().get(item)
    try:
        return clean_settings(got) if got is not None else copy.deepcopy(DEFAULT)
    except ValueError:  # (a hand-edited file: errors() says what is wrong; the hair moves as by default meanwhile)
        return copy.deepcopy(DEFAULT)


def errors(config, catalog):
    """What is wrong with the hair settings (empty: nothing)."""
    msgs = []
    for item, settings in config.items():
        if not catalog.item(HAIR_SLOT, item):
            msgs.append(f"{item!r} is not a hair of the catalog")
            continue
        try:
            clean_settings(settings)
        except ValueError as e:
            msgs.append(f"{item}: {e}")
    return msgs


def save_settings(item, settings, path=None):
    """The hair's settings written (cleaned; a hair whose settings are DEFAULT taken out), a hair a line, sorted."""
    path = Path(path or HAIR_MOTION)
    config = json.loads(path.read_text()) if path.exists() else {}
    clean = clean_settings(settings)
    if clean == DEFAULT:
        config.pop(item, None)
    else:
        config[item] = clean
    lines = [f" {json.dumps(k)}: {json.dumps(config[k], ensure_ascii=False)}" for k in sorted(config)]
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text("{\n" + ",\n".join(lines) + "\n}\n" if lines else "{}\n")
    tmp.replace(path)


def fragment_tag(settings):
    """What a hair's fragments are made from besides the motion: VERSION and its settings (catalog_rig.wanted_hash)."""
    data = json.dumps({"v": VERSION, "s": clean_settings(settings)}, sort_keys=True)
    return hashlib.sha1(data.encode()).hexdigest()[:12]


def _part_moves(part_settings):
    return part_settings["follow"] != "off" or part_settings["wind"] is not None


def moves(settings):
    """Does any part of the settings move (a follow not off, or a wind)?"""
    return any(_part_moves(p) for p in clean_settings(settings).values())


# ---------------------------------------------------------------- where it bends
def part_of(layer_key):
    """"front" / "back" for a hair layer key, None for any other."""
    return next((p for p, keys in PARTS.items() if layer_key in keys), None)


def span(layer_key, points):
    """{"root": the root line's y, "bottom": the lowest y, "x": the middle's x, "hang": bottom - root} of a hair
    layer's points (canvas px), or None when it hangs less than MIN_HANG below its root line (or is no hair layer)."""
    part = part_of(layer_key)
    pts = np.asarray(points, float).reshape(-1, 2)
    if part is None or not len(pts):
        return None
    top, bottom = float(pts[:, 1].min()), float(pts[:, 1].max())
    face_top, face_h = FACE_BOX[1], FACE_BOX[3] - FACE_BOX[1]
    if part == "front":
        root = face_top + FRONT_ROOT * face_h
    else:
        root = max(top + BACK_ROOT[0] * (bottom - top), face_top + BACK_ROOT[1] * face_h)
    if bottom - root < MIN_HANG:
        return None
    return {"root": root, "bottom": bottom, "x": float(pts[:, 0].min() + pts[:, 0].max()) / 2, "hang": bottom - root}


def catalog_points(catalog, item):
    """{layer key: (N, 2)} the vertices of the hair's catalog layers in canvas px (as its rig's parts have them)."""
    from catalog_scene import FRAME, SCALE
    from svg_flatten import flatten
    out = {}
    for layer in catalog.item_layers(HAIR_SLOT, item):
        pts = [bezier_points(sub)[:, 0] for p in flatten(layer.svg.read_text(), SCALE, frame=FRAME)[0]
               if p.get("d") for sub in parse_d(p["d"])]
        if pts:
            out[layer.layer_key] = np.concatenate([out[layer.layer_key], *pts]) if layer.layer_key in out \
                else np.concatenate(pts)
    return out


def parts_of(points_by_layer):
    """{"front": [layer keys], "back": [...]}: the parts with a layer that bends, in PARTS order."""
    out = {}
    for part, keys in PARTS.items():
        bends = [k for k in keys if k in points_by_layer and span(k, points_by_layer[k]) is not None]
        if bends:
            out[part] = bends
    return out


def moving_hairs(catalog):
    """{hair: {part: its settings}} of the catalog's hairs with a part that bends (parts_of) and moves by its settings
    (settings_for): a hair too short to bend, or with what it bends turned off, is not in it (the studio's 「모션」
    badge: catalog_rig.store_info)."""
    out = {}
    for item in catalog.slots.get(HAIR_SLOT, {}).get("items", []):
        settings = settings_for(item["id"])
        parts = {p: settings[p] for p in parts_of(catalog_points(catalog, item["id"])) if _part_moves(settings[p])}
        if parts:
            out[item["id"]] = parts
    return out


def _rig_points(part):
    paths = load_svg_paths(ROOT / part["svg"])
    return np.concatenate([bezier_points(s)[:, 0] for p in paths for s in p["subpaths"]]) + [part["x"], part["y"]]


# ---------------------------------------------------------------- how it moves
def _smooth(x):
    x = np.clip(x, 0.0, 1.0)
    return x * x * (3 - 2 * x)


def _sample(track, times, default):
    """The track's values at ascending `times` (an array), at once: (len(times),) or (len(times), k)."""
    if track is None:
        return np.broadcast_to(np.asarray(default, float), (len(times),) + np.shape(default)).copy()
    keys = track.keys
    out = np.empty((len(times),) + np.shape(np.asarray(keys[0][1], float)))
    k = 0
    for n, t in enumerate(times):
        if t <= keys[0][0]:
            out[n] = keys[0][1]
            continue
        if t >= keys[-1][0]:
            out[n] = keys[-1][1]
            continue
        while t > keys[k + 1][0]:
            k += 1
        (t0, v0), (t1, v1) = keys[k], keys[k + 1]
        u = cubic_bezier_ease(track.eases[k], (t - t0) / (t1 - t0))
        out[n] = np.asarray(v0, float) + u * (np.asarray(v1, float) - np.asarray(v0, float))
    return out


def _world(rig, motion, bone_name, times):
    """(len(times), 3, 3): the bone's world matrix at each of the ascending times (Rig.world_matrix, at once)."""
    m = np.broadcast_to(np.eye(3), (len(times), 3, 3)).copy()
    for bone in rig.chain(bone_name):
        bm = motion.bones.get(bone.name, BoneMotion())
        px, py = bone.pivot
        d = _sample(bm.translate, times, (0.0, 0.0))
        r = np.radians(_sample(bm.rotate, times, 0.0))
        s = _sample(bm.scale, times, (100.0, 100.0)) / 100
        c, sn = np.cos(r), np.sin(r)
        local = np.zeros((len(times), 3, 3))
        local[:, 0, 0], local[:, 0, 1] = c * s[:, 0], -sn * s[:, 1]
        local[:, 1, 0], local[:, 1, 1] = sn * s[:, 0], c * s[:, 1]
        local[:, 0, 2] = px + d[:, 0] - (local[:, 0, 0] * px + local[:, 0, 1] * py)
        local[:, 1, 2] = py + d[:, 1] - (local[:, 1, 0] * px + local[:, 1, 1] * py)
        local[:, 2, 2] = 1
        m = m @ local
    return m


def _soft(v, limit):
    return limit * np.tanh(v / limit) if limit > 0 else 0.0 * v


def _grid(frames):
    """The times the spring reads the head at: every STEP from -PROBE to frames + PROBE, held within 0..frames."""
    half = int(round(PROBE / STEP))
    return np.clip(np.arange(-half, frames * int(round(1 / STEP)) + half + 1) * STEP, 0, frames)


def _follow(world, frames, sp, part, at, strength):
    """(frames + 1, 2): the lag of the point `at` of the way down what hangs, behind where the head takes it, in the
    head's frame: a damped spring driven by the point's acceleration, cut softly to its reach, eased to rest at the end.
    world: the head's (the part's bone's) matrices at _grid(frames)."""
    per = int(round(1 / STEP))
    half = int(round(PROBE / STEP))
    rest = np.array([sp["x"], sp["root"] + at * sp["hang"], 1.0])
    target = (world @ rest)[:, :2]
    accel = (target[2 * half:] - 2 * target[half:-half] + target[:-2 * half]) / (PROBE * PROBE)  # at n*STEP, n = 0..
    local = np.linalg.solve(world[half:-half, :2, :2], accel[:, :, None])[:, :, 0]
    w = 2 * np.pi / (SWING[part] * (TIP_SLOWER if at > 0.75 else 1.0))
    lag, vel, out = np.zeros(2), np.zeros(2), np.zeros((frames + 1, 2))
    for n in range(frames * per + 1):
        if n % per == 0:
            out[n // per] = lag
        vel += (-local[n] - w * w * lag - 2 * DAMPING * w * vel) * STEP
        lag += vel * STEP
    k = FOLLOW_TIMES[strength]
    reach = REACH[part] * sp["hang"] * at * k
    up, down = LIFT[0] * sp["hang"] * at * k, LIFT[1] * sp["hang"] * at * k
    x = _soft(out[:, 0] * k, reach)
    y = np.where(out[:, 1] < 0, -_soft(-out[:, 1] * k, up), _soft(out[:, 1] * k, down))
    settle = _smooth((frames - np.arange(frames + 1)) / SETTLE)
    return np.stack([x, y], axis=1) * settle[:, None]


def _wind(frames, sp, part, at, strength):
    """(frames + 1, 2): the gust's push of the point `at` of the way down: once, to the screen's right, fluttering;
    over the motion's length, or its first WIND_MOST frames when it is longer (a move done once is short)."""
    a, b, c, d = (s * min(frames, WIND_MOST) for s in WIND_SPAN)
    f = np.arange(frames + 1) - (WIND_LAG if at > 0.75 else 0)
    env = _smooth((f - a) / (b - a)) * _smooth((d - f) / (d - c))
    reach = REACH[part] * sp["hang"] * at * WIND_TIMES[strength]
    x = reach * env * (1 - FLUTTER[1] + FLUTTER[1] * np.sin(2 * np.pi * (f - a) / FLUTTER[0]))
    return np.stack([x, -WIND_LIFT * reach * env], axis=1)


def _lag(world, frames, sp, part, at, part_settings):
    out = np.zeros((frames + 1, 2))
    if part_settings["follow"] != "off":
        out += _follow(world(), frames, sp, part, at, part_settings["follow"])
    if part_settings["wind"] is not None:
        out += _wind(frames, sp, part, at, part_settings["wind"])
    out[0] = out[-1] = 0.0
    return out


@dataclasses.dataclass
class _FrameTrack(Track):
    """A track keyed at every whole frame 0..N, linear between: its value found at once. (Track.value looks for the key
    from the first one: a hair baked a frame at a time over an acted script of thousands of frames took the square of
    its length.)"""

    def value(self, frame):
        ks, last = self.keys, len(self.keys) - 1
        if frame <= 0:
            return np.asarray(ks[0][1], float)
        if frame >= last:
            return np.asarray(ks[last][1], float)
        i = int(frame)
        a, b = np.asarray(ks[i][1], float), np.asarray(ks[i + 1][1], float)
        return a + (frame - i) * (b - a)


def _track(values):
    return _FrameTrack([(f, [float(v[0]), float(v[1])]) for f, v in enumerate(values)], [LINEAR] * (len(values) - 1))


def _weights(base, mid, tip, root, hang):
    def weights(pts, **_):
        u = (np.asarray(pts)[:, 1] - root) / hang
        s1, s2 = _smooth(u / 0.5), _smooth((u - 0.5) / 0.5)
        return {base: 1 - s1, mid: s1 - s2, tip: s2}
    return weights


def _settings(settings, wind):
    """The settings cleaned, with every part's wind taken out when `wind` is false (acting: the hair follows only)."""
    settings = clean_settings(settings)
    if not wind:
        for part in settings.values():
            part["wind"] = None
    return settings


def chains_of(rig, owned, settings, wind=True):
    """[(rig part, "front" | "back", span)] of the parts of `owned` ({part name: (layer key, band)}) that are hair
    layers hanging far enough whose part of `settings` moves (without wind when `wind` is false), in the rig's order."""
    settings = _settings(settings, wind)
    chains = []
    for part in rig.parts:
        name = part["name"]
        if name not in owned or name in rig.skins:
            continue
        which = part_of(owned[name][0])
        if which is None or not _part_moves(settings[which]):
            continue
        sp = span(owned[name][0], _rig_points(part))
        if sp is not None:
            chains.append((part, which, sp))
    return chains


def with_hair(rig, owned, motion, settings, wind=True):
    """(rig, motion) with the hair's ends bending: for each part of `owned` ({part name: (layer key, band)}) that is a
    hair layer hanging far enough, whose part (front / back) of `settings` moves, a copy of the rig with its two bones
    and its skin, and a copy of the motion with their tracks (worked out from the motion given). The rig and the
    motion given, themselves, when nothing bends. Neither is changed. `wind` false (acting): the settings' wind is not
    blown, the hair only follows the head."""
    settings = _settings(settings, wind)
    chains = chains_of(rig, owned, settings)
    if not chains:
        return rig, motion
    new = copy.copy(rig)
    new.__dict__.pop("_world_cache", None)
    new.bones, new.skins = dict(rig.bones), dict(rig.skins)
    tracks, worlds = {}, {}
    times = _grid(motion.frames)

    def world_of(base):  # (the head's matrices once for every layer on it)
        return lambda: worlds[base] if base in worlds else worlds.setdefault(base, _world(rig, motion, base, times))
    for part, which, sp in chains:
        name, base = part["name"], part["bone"]
        mid, tip = f"{name}_mid", f"{name}_tip"
        new.bones[mid] = Bone(mid, (sp["x"], sp["root"]), base)
        new.bones[tip] = Bone(tip, (sp["x"], sp["root"] + sp["hang"] / 2), mid)
        new.skins[name] = Skin(_weights(base, mid, tip, sp["root"], sp["hang"]), base=base)
        at_mid = _lag(world_of(base), motion.frames, sp, which, 0.5, settings[which])
        at_tip = _lag(world_of(base), motion.frames, sp, which, 1.0, settings[which])
        tracks[mid] = BoneMotion(translate=_track(at_mid))
        tracks[tip] = BoneMotion(translate=_track(at_tip - at_mid))
    moved = dataclasses.replace(motion, bones={**motion.bones, **tracks})
    # the bake asks the bones of the chains at every whole frame, one at a time (Rig.world_matrix: each track's key
    # looked for from the first: the square of the length over an acted script): worked out here at once, as its cache
    frames = np.arange(motion.frames + 1)
    bones = {b.name for part, _, _ in chains for b in new.chain(f"{part['name']}_tip")}
    cache = {}
    for name in bones:
        mats = _world(new, moved, name, frames.astype(float))
        cache.update({(name, int(f)): mats[f] for f in frames})
    new._world_cache = (moved, cache)
    return new, moved
