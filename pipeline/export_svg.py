"""Rig + Motion -> animated SVG (SMIL).

SVG paints in document order, so parts are emitted back-to-front and each part
carries its own copy of its bone chain as nested groups:

  <g transform="translate(pivot)">          per bone, root first
    <g> animateTransform translate </g>     only the animated channels
    <g> animateTransform rotate    </g>
    <g> animateTransform scale     </g>
    <g transform="translate(-pivot)"> ...child bones / part... </g>

Skinned parts are baked in world space and animate their `d` attribute.
"""
import re
from pathlib import Path
from xml.sax.saxutils import quoteattr

from bake import bake_part
from morph import morph_keys
from rig_model import rgb_hex, tint_keys
from svg_to_lottie import load_svg_paths, points_to_d

ROOT = Path(__file__).resolve().parent.parent


def fmt(v):
    return f"{v:.4f}".rstrip("0").rstrip(".")


def smil_timing(track, frames, fps):
    key_times = ";".join(fmt(t / frames) for t, _ in track.keys)
    splines = ";".join(" ".join(fmt(c) for c in e) for e in track.eases)
    return (f'dur="{fmt(frames / fps)}s" repeatCount="indefinite" keyTimes="{key_times}" '
            f'calcMode="spline" keySplines="{splines}"')


def animate_transform(kind, track, to_str, frames, fps):
    values = ";".join(to_str(v) for _, v in track.keys)
    return (f'<animateTransform attributeName="transform" type="{kind}" values="{values}" '
            f'{smil_timing(track, frames, fps)}/>')


def bone_open(bone, motion):
    """Opening tags for one bone; returns (markup, number of <g> opened)."""
    bm = motion.bones.get(bone.name)
    channels = []
    if bm:
        for kind, track, to_str in (
            ("translate", bm.translate, lambda v: f"{fmt(v[0])} {fmt(v[1])}"),
            ("rotate", bm.rotate, lambda v: fmt(v)),
            ("scale", bm.scale, lambda v: f"{fmt(v[0] / 100)} {fmt(v[1] / 100)}"),
        ):
            if track is not None and not track.is_constant():
                channels.append(animate_transform(kind, track, to_str, motion.frames, motion.fps))
    if not channels:
        return "", 0
    px, py = bone.pivot
    out = [f'<g data-bone="{bone.name}" transform="translate({fmt(px)} {fmt(py)})">']
    out += [f"<g>{c}" for c in channels]
    out.append(f'<g transform="translate({fmt(-px)} {fmt(-py)})">')
    return "".join(out), len(channels) + 2


def path_attrs(p):
    return "".join(f" {k}={quoteattr(v)}" for k, v in p["attrs"].items())


def wrap_in_bones(rig, motion, bone_name, inner):
    opened, markup = 0, []
    for bone in rig.chain(bone_name):
        m, n = bone_open(bone, motion)
        markup.append(m)
        opened += n
    return "".join(markup) + inner + "</g>" * opened


def rigid_part(rig, motion, part, paths, bone_name):
    inner = (f'<g id="{part["id"]}" transform="translate({fmt(part["x"])} {fmt(part["y"])})">'
             + "".join(f'<path d="{p["d"]}"{path_attrs(p)}/>' for p in paths) + "</g>")
    return wrap_in_bones(rig, motion, bone_name, inner)


def skinned_part(rig, motion, part, paths, baked, bone_name):
    out = [f'<g id="{part["id"]}">']
    for p, b in zip(paths, baked):
        subs = b["subs"]
        if b["static"]:
            d = "".join(points_to_d(per_frame[0], bez["closed"]) for bez, per_frame in zip(p["subpaths"], subs))
            out.append(f'<path d="{d}"{path_attrs(p)}/>')
            continue
        key_times = ";".join(fmt(t / motion.frames) for t in b["frames"])
        # one d string per frame; all subpaths of a path share it (fill-rule applies across them)
        ds = ["".join(points_to_d(per_frame[i], bez["closed"]) for bez, per_frame in zip(p["subpaths"], subs))
              for i in range(len(b["frames"]))]
        out.append(f'<path d="{ds[0]}"{path_attrs(p)}>'
                   f'<animate attributeName="d" values="{";".join(ds)}" keyTimes="{key_times}" '
                   f'dur="{fmt(motion.frames / motion.fps)}s" repeatCount="indefinite" calcMode="linear"/>'
                   f"</path>")
    out.append("</g>")
    return wrap_in_bones(rig, motion, bone_name, "".join(out))


def morph_part(rig, motion, part, paths, keys):
    """Part-local paths whose d is keyframed from the morph track (spline easing)."""
    times, eases, shapes = keys
    key_times = ";".join(fmt(t / motion.frames) for t in times)
    splines = ";".join(" ".join(fmt(c) for c in e) for e in eases)
    out = [f'<g id="{part["id"]}" transform="translate({fmt(part["x"])} {fmt(part["y"])})">']
    for idx, p in enumerate(paths):
        ds = ["".join(points_to_d(shape[idx][sub], bez["closed"]) for sub, bez in enumerate(p["subpaths"]))
              for shape in shapes]
        out.append(f'<path d="{ds[0]}"{path_attrs(p)}>'
                   f'<animate attributeName="d" values="{";".join(ds)}" keyTimes="{key_times}" '
                   f'dur="{fmt(motion.frames / motion.fps)}s" repeatCount="indefinite" '
                   f'calcMode="spline" keySplines="{splines}"/></path>')
    out.append("</g>")
    return wrap_in_bones(rig, motion, part["bone"], "".join(out))


def with_opacity(markup, track, hidden, motion):
    """Wrap a part in an opacity group: animated if the motion has a track,
    fully transparent if the part is hidden by default (generated parts)."""
    if track is not None and not track.is_constant():
        values = ";".join(fmt(v / 100) for _, v in track.keys)
        return (f'<g opacity="{fmt(track.keys[0][1] / 100)}"><animate attributeName="opacity" values="{values}" '
                f'{smil_timing(track, motion.frames, motion.fps)}/>{markup}</g>')
    if track is not None:
        return f'<g opacity="{fmt(track.keys[0][1] / 100)}">{markup}</g>'
    if hidden:
        return f'<g opacity="0">{markup}</g>'
    return markup


def export_svg(rig, motion, canvas, bake_step=2):
    W, H = canvas
    body = []
    for part in reversed(rig.parts):  # back to front
        opacity = rig.opacity(motion, part["name"])
        if part.get("hidden") and opacity is None:
            continue  # generated part this motion never shows
        paths = load_svg_paths(ROOT / part["svg"])
        skin = rig.skins.get(part["name"])
        morph = morph_keys(rig, motion, part["name"])
        baked, is_static = bake_part(rig, motion, part, paths, bake_step) if skin else (None, True)
        if morph:
            markup = morph_part(rig, motion, part, paths, morph)
        elif not is_static:
            markup = skinned_part(rig, motion, part, paths, baked, skin.base)
        else:
            markup = rigid_part(rig, motion, part, paths, skin.base if skin else part["bone"])
        body.append(with_opacity(markup, opacity, part.get("hidden"), motion))
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
           f'viewBox="0 0 {W} {H}" fill="none">' + "".join(body) + "</svg>")
    return apply_tints(svg, rig, motion)


def apply_tints(svg, rig, motion):
    """Give every <path> filled with a tinted role's color an <animate> of its fill."""
    for role, (tint, track) in motion.tints.items():
        source = rig.color_roles.get(role)
        if source is None or track.is_constant():
            continue
        values = ";".join(rgb_hex(rgb) for _, rgb in tint_keys(source, tint, track))
        anim = (f'<animate attributeName="fill" values="{values}" '
                f'{smil_timing(track, motion.frames, motion.fps)}/>')
        pattern = re.compile(r'<path((?:(?!/?>).)*?\sfill="' + re.escape(source) + r'"[^>]*?)(/?)>', re.I)

        def add(m):
            attrs, self_closing = m.group(1), m.group(2)
            return f"<path{attrs}>{anim}</path>" if self_closing else f"<path{attrs}>{anim}"

        svg = pattern.sub(add, svg)
    return svg
