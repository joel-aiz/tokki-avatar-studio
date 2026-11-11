"""Format-neutral rig + motion model shared by the Lottie and SVG exporters.

Conventions
  - All coordinates are scene (world) pixels, y down, rotation in degrees
    clockwise (same as SVG and Lottie).
  - A bone's local transform is  T(pivot + translate) · R(rotate) · S(scale) · T(-pivot),
    which equals Lottie's  T(p) R S T(-a)  with a = pivot, p = pivot + translate.
    At rest every bone is identity, so parts keep their scene coordinates.
  - A Track holds keys [(frame, value)] and one cubic-bezier easing per segment
    (x1, y1, x2, y2) — the same numbers Lottie stores as o/i and SMIL as keySplines.
"""
from dataclasses import dataclass, field

import numpy as np

EASE_IN_OUT = (0.55, 0.0, 0.45, 1.0)
LINEAR = (0.0, 0.0, 1.0, 1.0)
# the eases a made motion's keys name (motion_edit, motion_graphics): here, so neither imports the other for them
EASES = {"linear": LINEAR, "in": (0.42, 0.0, 1.0, 1.0), "out": (0.0, 0.0, 0.58, 1.0), "inout": EASE_IN_OUT}


def cubic_bezier_ease(ease, x):
    """CSS/SMIL timing function: y for progress x in [0, 1]."""
    x1, y1, x2, y2 = ease
    if (x1, y1, x2, y2) == LINEAR:
        return x

    def bez(a, b, s):
        return 3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3

    lo, hi = 0.0, 1.0
    for _ in range(40):  # bisection on the monotonic x(s)
        mid = (lo + hi) / 2
        if bez(x1, x2, mid) < x:
            lo = mid
        else:
            hi = mid
    return bez(y1, y2, (lo + hi) / 2)


@dataclass
class Track:
    keys: list          # [(frame, value)]; value is float or list[float]
    eases: list = None  # one ease per segment; default ease-in-out

    def __post_init__(self):
        if self.eases is None:
            self.eases = [EASE_IN_OUT] * (len(self.keys) - 1)
        assert len(self.eases) == len(self.keys) - 1

    @classmethod
    def sampled(cls, fn, frames, step):
        """Dense linear keys from a function of frame (for procedural motion)."""
        ts = list(range(0, frames, step)) + [frames]
        return cls([(t, fn(t)) for t in ts], [LINEAR] * (len(ts) - 1))

    def value(self, frame):
        ks = self.keys
        if frame <= ks[0][0]:
            return np.asarray(ks[0][1], float)
        for (t0, v0), (t1, v1), ease in zip(ks, ks[1:], self.eases):
            if frame <= t1:
                u = cubic_bezier_ease(ease, (frame - t0) / (t1 - t0))
                return np.asarray(v0, float) + u * (np.asarray(v1, float) - np.asarray(v0, float))
        return np.asarray(ks[-1][1], float)

    def is_constant(self):
        first = np.asarray(self.keys[0][1], float)
        try:  # every key at once (an acted script has thousands of keys)
            return bool(np.allclose(np.array([v for _, v in self.keys], float), first))
        except ValueError:  # keys of unlike shapes: one by one
            return all(np.allclose(np.asarray(v, float), first) for _, v in self.keys)


@dataclass
class Bone:
    name: str
    pivot: tuple
    parent: str = None


@dataclass
class BoneMotion:
    translate: Track = None  # [dx, dy]
    rotate: Track = None     # degrees
    scale: Track = None      # [sx%, sy%]


@dataclass
class Motion:
    name: str
    fps: int
    frames: int
    bones: dict = field(default_factory=dict)  # bone name -> BoneMotion
    morphs: dict = field(default_factory=dict) # part name -> {target name: Track of weight 0..1}
    # part name -> Track of opacity 0..100. Per part, not per bone: Lottie parenting
    # does not pass opacity down to child layers.
    opacity: dict = field(default_factory=dict)
    # color role (see Rig.color_roles) -> (tint hex, Track of amount 0..1). Every path
    # filled with the role's color is blended toward the tint — e.g. all skin blushes.
    tints: dict = field(default_factory=dict)
    # (on, off) frames the expression is on (the face differs from rest); None: never (idle).
    # compose() dims eye-covering items over this span; it does not affect the fragments.
    face_span: tuple = None
    check_frames: list = None                  # frames rendered during verification
    # Graphics drawn for this motion alone (motion maker): [{"name", "anchor", "pieces": [{"pivot", "shapes"}]}], the
    # shapes already cleaned. Only the shapes: how they move is in the ordinary tracks g_<name>_<i> (bones, opacity).
    # None for every motion that has none, and then nothing about it differs (the hash, the JSON).
    graphics: list = None


def translate_m(x, y):
    return np.array([[1, 0, x], [0, 1, y], [0, 0, 1]], float)


def rotate_m(deg):
    r = np.radians(deg)
    c, s = np.cos(r), np.sin(r)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]], float)


def scale_m(sx, sy):
    return np.array([[sx, 0, 0], [0, sy, 0], [0, 0, 1]], float)


class Rig:
    def __init__(self, bones, parts, skins=None):
        self.bones = {b.name: b for b in bones}   # insertion order: parents first
        self.parts = parts                        # scene parts + "bone" key, front-to-back
        self.skins = skins or {}                  # part name -> Skin
        self.morph_targets = {}                   # part name -> {target name: (rest, target)}
        self.morph_follow = {}                    # part name -> part whose morph tracks it reuses
        self.color_roles = {}                     # role name -> fill hex found in the parts
        self.fixed_opacity = set()                # parts always shown: the motions' opacity does not apply
        self.opacity_alias = {}                   # part name -> a track name it takes first when a motion has it

    def opacity(self, motion, part_name):
        """The motion's opacity track for a part (None: none, or the part ignores it). A part with
        an alias (drawn teeth: "drawn_teeth") takes that track when the motion has one."""
        if part_name in self.fixed_opacity:
            return None
        alias = self.opacity_alias.get(part_name)
        return motion.opacity.get(alias) if alias in motion.opacity else motion.opacity.get(part_name)

    def chain(self, bone_name):
        """Bones from root down to bone_name."""
        out = []
        while bone_name:
            out.append(self.bones[bone_name])
            bone_name = self.bones[bone_name].parent
        return out[::-1]

    def local_matrix(self, bone, motion, frame):
        bm = motion.bones.get(bone.name, BoneMotion())
        px, py = bone.pivot
        dx, dy = bm.translate.value(frame) if bm.translate else (0, 0)
        rot = float(bm.rotate.value(frame)) if bm.rotate else 0.0
        sx, sy = (bm.scale.value(frame) / 100) if bm.scale else (1, 1)
        return translate_m(px + dx, py + dy) @ rotate_m(rot) @ scale_m(sx, sy) @ translate_m(-px, -py)

    def world_matrix(self, bone_name, motion, frame):
        # baking asks for the same bones at the same frames over and over: remembered per motion
        # (the motion itself is kept with them, so a new motion never meets an old one's matrices)
        cache = getattr(self, "_world_cache", None)
        if cache is None or cache[0] is not motion:
            cache = self._world_cache = (motion, {})
        key = (bone_name, frame)
        if key not in cache[1]:
            m = np.eye(3)
            for b in self.chain(bone_name):
                m = m @ self.local_matrix(b, motion, frame)
            cache[1][key] = m
        return cache[1][key]


class Skin:
    """Linear blend skinning: weight_fn(points Nx2) -> {bone name: N weights}.

    Results are expressed in the local space of `base` (the bone the skinned
    layer is parented to), so motion of the base bone itself — e.g. breathing
    on root — is left to the player and does not force a bake.
    """

    def __init__(self, weight_fn, base="root", path_context=None):
        self.weight_fn = weight_fn
        self.base = base
        # optional: rest points of one whole path -> kwargs for weight_fn, so a
        # decision can be made per path (e.g. an overall bib never follows the arms)
        self.path_context = path_context

    def context_for(self, path_pts, attrs=None):
        """kwargs for weight_fn for one path: a path cut out of one region says which
        (attribute data-region, splitting.py; "vertex": a stroke across regions, each vertex by
        its own); else path_context decides from its points."""
        region = (attrs or {}).get("data-region")
        if region == "vertex":  # a line running across regions: each vertex by its own region
            return {}
        if region == "web":  # a web between a sleeve and the torso (splitting._webs): each vertex by the region it
            return {"tube": False}  # lies in, as labeled: its torso side, by the arm, is not taken for the arm's
        if region:
            return {"region": int(region)}
        return self.path_context(path_pts) if self.path_context else {}

    def weights(self, motion, pts, context):
        """weight_fn(pts, **context), remembered while the same motion is baked: the weights are the points' own,
        the same at every frame, and baking deforms the same points at every frame and probe (computing them again
        each time was over half of a bake). Kept per motion, as the rig's matrices are, so they do not pile up."""
        cache = getattr(self, "_weight_cache", None)
        if cache is None or cache[0] is not motion:
            cache = self._weight_cache = (motion, {})
        arr = np.asarray(pts)
        try:
            key = (arr.shape, arr.dtype.str, arr.tobytes(), tuple(sorted(context.items())))
            hash(key)
        except TypeError:  # a context that cannot be a key: computed as before
            return self.weight_fn(pts, **context)
        if key not in cache[1]:
            cache[1][key] = self.weight_fn(pts, **context)
        return cache[1][key]

    def relative(self, rig, motion, frame, bone_name):
        """The bone's matrix at the frame in the base bone's space, transposed (as deform multiplies by it):
        remembered per motion, as baking asks for the same bones at the same frames for every path."""
        cache = getattr(self, "_relative_cache", None)
        if cache is None or cache[0] is not motion or cache[1] is not rig:
            cache = self._relative_cache = (motion, rig, {}, {})
        _, _, base_inv, rel = cache
        if (frame, bone_name) not in rel:
            if frame not in base_inv:
                base_inv[frame] = np.linalg.inv(rig.world_matrix(self.base, motion, frame))
            rel[(frame, bone_name)] = (base_inv[frame] @ rig.world_matrix(bone_name, motion, frame)).T
        return rel[(frame, bone_name)]

    def deform_frames(self, rig, motion, frames, pts, **context):
        """deform at each of the frames at once: (len(frames), N, 2). The same sums in the same order as deform, a
        frame at a time (baking asks for the same points at many frames: a call for each was most of its time).
        frames: a tuple (the bones' matrices at them are kept by it)."""
        weights = self.weights(motion, pts, context)
        homo = np.c_[pts, np.ones(len(pts))]
        out = np.zeros((len(frames),) + np.shape(pts), np.asarray(pts).dtype)
        self.relative(rig, motion, frames[0], self.base)  # (the cache is this motion's)
        stacks = self._relative_cache[3]
        for bone_name, w in weights.items():
            key = (frames, bone_name)
            if key not in stacks:
                stacks[key] = np.array([self.relative(rig, motion, f, bone_name) for f in frames])
            out += w[:, None] * np.matmul(homo, stacks[key])[:, :, :2]
        return out

    def deform(self, rig, motion, frame, pts, **context):
        weights = self.weights(motion, pts, context)
        homo = np.c_[pts, np.ones(len(pts))]
        out = np.zeros_like(pts)
        for bone_name, w in weights.items():
            out += w[:, None] * (homo @ self.relative(rig, motion, frame, bone_name))[:, :2]
        return out


def hex_rgb(color):
    c = color.lstrip("#")
    return np.array([int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def rgb_hex(rgb):
    return "#" + "".join(f"{int(round(v * 255)):02X}" for v in np.clip(rgb, 0, 1))


def tint_keys(source_hex, tint_hex, track):
    """[(frame, rgb)] of source blended toward tint by the track's amount."""
    src, dst = hex_rgb(source_hex), hex_rgb(tint_hex)
    return [(t, src + float(a) * (dst - src)) for t, a in track.keys]
