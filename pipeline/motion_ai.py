"""Asking Claude for a made motion's edit layer (모션 만들기).

The studio sends the designer's request (with up to IMAGES_MAX reference images, and the base motion if one is picked) and
gets back an edit layer (motion_edit.EDIT_SCHEMA) as JSON: no code, nothing run. One system text tells the model the
style it keeps, the motion rules, how to draw new graphics in the marks' style (what cleaning holds them to, the
marks as examples), what it may use (motion_edit.vocabulary), the motions there are and the examples
(catalog/motion_create_examples.json). The request says the designer's way with new graphics (STYLES) and, to go on
from a draft, that draft. The caller checks the answer (motion_edit.clean_edit) before using it.

Before a make the designer may ask for a brief (ask_brief: motion_brief.BRIEF_SCHEMA): a short call, with a system text
of its own (brief_system_text: the names there are, the anchors, the sizes, the moves, the parts), at low effort and
at most BRIEF_MAX_TOKENS. The make that follows is given the brief the designer settled, and the parts to change if
they were limited; it answers the other parts it changed too in the edit layer's "reasons".

The brief is being replaced by a plan (연출안, motion_plan.PLAN_SCHEMA; ask_plan): a call with a system text of its own
(plan_system_text: each layer borrowed from the closest code motion of catalog/motion_layers.json, told in plain Korean
sentences, the shape candidates of each new graphic, the ways for what cannot be made as asked), at PLAN_EFFORT and at
most PLAN_MAX_TOKENS; a refine sends the plan as the designer left it. The make that follows is given the plan
(motion_plan.plan_text), the borrowed layers' tracks (borrowed_summary) and the lock of the picked shapes.

Three ways to ask, set by MOTION_AI (local_settings): the Claude API with the team's key (api), `claude -p` on this
Mac with the user's own Claude Code login (claude-code: no tools, the answer's shape forced by --json-schema), or the
examples with no network (fake: the tests). The key is read from the environment by the SDK and never put in an
error, a log or an answer.

Each call's tokens and cost go to the usage record (build/motion_ai_usage.jsonl, AVATAR_MOTION_AI_USAGE): no request
text, no key. The API has no daily limit: it is asked whatever was spent today (the settings show the spending), its
answer streams (so a long one is not refused for the time it may take) and a make is asked for at most
MOTION_AI_MAX_TOKENS; Claude Code runs on the user's own plan, so its cost is shown for reference only (nor is it
asked within that many tokens: claude -p takes no such option).
"""
import base64
import binascii
import copy
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import numpy as np

import local_settings
import motion_brief
import motion_edit
import motion_graphics
import motion_parts
import motion_plan
import motion_style
import motions as motion_defs
import rig_pose

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "catalog" / "motion_create_examples.json"
USAGE_LOG = ROOT / "build" / "motion_ai_usage.jsonl"

FALLBACK_BETA = "server-side-fallback-2026-07-01"  # a refused request goes on with another model on the server
IMAGE_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")
IMAGE_MAX = 5 * 1024 * 1024  # a reference image's bytes
IMAGES_MAX = 3               # the reference images of one request
REQUEST_MAX = 4000           # a request's characters
BASE_LIMIT = 20_000          # the base motion's description, bytes
BORROW_LIMIT = 4000          # what a borrowed motion's tracks of some parts are told in, bytes
CLAUDE_TIMEOUT = 900         # seconds claude -p may take
BRIEF_EFFORT = "low"         # a brief is short: the model need not think long over it
BRIEF_MAX_TOKENS = 16000     # the most a brief is asked for, room for its rows, steps and graphics (only what is
                             # used is paid for; a make: local_settings.max_tokens)
PLAN_EFFORT = "medium"       # a plan picks a code motion for each layer and draws shape candidates: more thought than
                             # a brief's
PLAN_MAX_TOKENS = 24000      # the most a plan is asked for: up to 12 items of sentences, 3 other flows, 3 graphics of
                             # 3 candidates each (only what is used is paid for)
LAYERS = ROOT / "catalog" / "motion_layers.json"   # what each code motion does, by layer (tools/motion_layers.py)
ABOUT_MAX = 200              # a code motion's line in the plan's system text, characters

# the designer's way with new graphics (the maker's menu: its labels) and what the model is told of each
STYLES = {"reuse": "기존 스타일 활용 우선", "new": "스타일을 따른 채 새로 추가"}
STYLE_TEXT = {"reuse": "use the marks, effects and gestures there are wherever they do what is asked; draw a new "
                       "graphic only for what none of them is",
              "new": "draw new graphics made for the request, in the marks' style, even where a mark there is "
                     "could stand in"}


class MotionAIError(Exception):
    """Asking failed; the message is for the designer (Korean) and never carries the key."""


# ---- the usage record

def usage_path():
    return Path(os.environ.get("AVATAR_MOTION_AI_USAGE") or USAGE_LOG)


def _rows():
    try:
        lines = usage_path().read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _spent(day=None):
    total = 0.0
    for row in _rows():
        if (day is None or row.get("date") == day) and row.get("mode") == "api":
            try:
                total += float(row.get("costUsd") or 0)
            except (TypeError, ValueError):
                continue
    return total


def spent_today():
    """Dollars spent through the API today (this Mac's date). Claude Code's runs are on the user's own plan: not
    counted."""
    return _spent(date.today().isoformat())


def spent_total():
    """Dollars spent through the API on every day of the usage record (this studio's, on this Mac)."""
    return _spent()


def _log_usage(mode, model, usage):
    now = datetime.now()
    row = {"time": now.isoformat(timespec="seconds"), "date": now.date().isoformat(), "mode": mode, "model": model,
           **usage}
    path = usage_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except OSError as e:  # (the answer is kept: it has been paid for)
        print(f"[motion_ai] the usage record could not be written: {path} ({e.__class__.__name__})", file=sys.stderr)


def _usage(input_tokens, output_tokens, cost=None, model=None):
    cost_in, cost_out = local_settings.price(model or local_settings.model())
    cost = input_tokens * cost_in + output_tokens * cost_out if cost is None else cost
    return {"inputTokens": int(input_tokens), "outputTokens": int(output_tokens), "costUsd": round(float(cost), 6)}


# ---- what is sent

@functools.cache
def _examples():
    return json.loads(EXAMPLES.read_text(encoding="utf-8"))["examples"]


def _motion_list():
    import catalog_rig  # (labels only; imported here: it pulls the rigging in)
    labels = catalog_rig.motion_labels()
    lines, ins, outs = [], [], []
    for make in motion_defs.ALL:
        m = make()
        kind, label = labels.get(m.name, ("", m.name))
        span = f"face_span {list(m.face_span)}" if m.face_span else "no face_span (the resting loop)"
        lines.append(f"- {m.name}: {label} ({kind}), {m.frames} frames, {span}")
        if m.face_span:
            ins.append(m.face_span[0])
            outs.append(m.frames - m.face_span[1])
    # (the middle half of the motions' frames in and back: what "most" of them take)
    typical = lambda v: tuple(int(round(x)) for x in np.percentile(v, (25, 75)))  # noqa: E731
    return "\n".join(lines), typical(ins), typical(outs)


def _clips():
    """The marks' and gestures' lengths in frames (each plays whole)."""
    return {kind: {name: motion_edit._length(kind, name) for name in names}
            for kind, names in (("marks", motion_edit.vocabulary()["marks"]),
                                ("gestures", motion_edit.vocabulary()["gestures"]))}


SYSTEM_TEMPLATE = """\
You make one motion for the avatars of a 2D avatar studio, from a designer's request (in Korean). You answer only \
with an edit layer in JSON, of the schema you are given; the studio checks it and lays it out as the motion. You \
write no code; a new drawing is only shapes as data ("graphics", below), which the studio draws itself.

# Keep the style (the most important rule)
The motion must look like one set with the motions there are: the same avatars, the same controls, the same sizes \
and the same rhythm. Make it of what the vocabulary below offers (face channels, feelings, gaze and head, comic \
marks, eye effects, arm poses, body gestures, within the joints' ranges) and, for a thing to show that none of the \
marks or effects is, of new graphics drawn in the marks' style (# New graphics). When the request asks for \
something else the style does not have (a feeling, a pose), do not bring in a new style: build it as a new \
combination and a new timing of what is there (e.g. hunger = heavy lids + a lowered head + a slow sigh), with sizes \
and speeds within those the motions use, and say in "note" what you did instead. Reference images, if attached, are \
references for the mood, the pose, the timing and the look of new graphics: never copy or trace them, re-make them \
with the vocabulary and redraw what they show in this style (flat, the palette's colors).

# The motion rules
- 30 frames a second. From rest: {frames_min}..{frames_max} frames (most motions are 60, 90 or 120).
- Frame 0 and the last frame are the resting face: no key there may hold a pose (leave its "pose" empty). The face \
goes in (on), holds, and comes back (off). "face_span" is [on, off]: the frame the face leaves rest at and the frame \
it is back at rest by. The face stays at rest for at least {in_min} frames before on (most motions: {in_typical}) and \
is back at rest at least {out_min} frames before the last frame (most motions: {out_typical}); between on and the \
first full pose, and between the last full pose and off, it eases over several frames (10..16 in the examples).
- Nothing jumps in one frame: every change is eased over several frames. To hold a pose, key the same pose at the \
start and the end of the hold (ease "linear" into the second).
- The eyes, the mouth, the head and the effects make one action: they come in together (a feeling's change with the \
head's move), or one after another in an order (tongue out -> wink -> eyes open -> tongue in). Two things never fight \
over one part (no blink during a wink, no two of an exclusive set of effects at once).
- Moves are small and calm, as in the examples: a head turn or nod well below the channel's end, a gaze that moves \
and comes back. A feeling ("expr:<feeling>") of 0.5..0.8 is usual; the channels add to it in small amounts.
- The arms: the shoulders stay (upper_L / upper_R sway at most {shoulder} degrees, as breathing). A pose is made at \
the elbows (fore_L, fore_R), within their ranges, raised outward or folded in front of the body. Arms are optional: \
most feelings need none.
- Graphics: the comic marks and the eye effects there are, and new graphics only as # New graphics says (flat: no \
outlines, highlights or gradients).
- The mouth keeps the avatar's own drawn mouth: no teeth that are not drawn, nothing that fits one avatar only. The \
motion must suit any avatar and any outfit.

# The edit layer
- "keys": the face over time. Each key has a frame, a "pose" (a list of {{"name", "value"}}: a channel, or \
"expr:<feeling>" for a whole feeling's face from 0 to 1) and an "ease" (how the pose comes into this key). A name a \
key leaves out is at rest (0) there.
- "expr:<feeling>@<region>" gives the feeling to that region only (regions: eyes, brows, mouth, cheeks, head).
- "arms": keys of the elbow (and shoulder sway) angles in degrees, eased in and out; at rest (0) at both ends.
- "marks": a comic mark played once from its frame (each plays its length, below). "gestures": a body gesture played \
from its frame (the face stays with the keys). "effects": an eye effect shown from "from" to "to" (it fades in and \
out over {effect_fade} frames).
- "graphics": new drawings of the motion (# New graphics); empty when the marks and effects do.
- With a base motion (its tracks are listed in the request): its length and its tracks all stay, and the layer is \
added on top (bones move and turn by both, shape weights add, a part shows as much as the more shown of the two). \
Keep everything of the base by default; list in "drop" only the base's parts or bones whose tracks the request asks \
to remove or replace (e.g. the base's mouth when the request wants another mouth), or a graphic of the base by its \
name. Without a base, "drop" is empty.
- With a draft to change (in the request): answer the whole edit layer again, the draft changed only where the \
request asks; keep the rest as it is, the graphics' names and shapes too (e.g. "slower" changes the keys only). \
Write its graphics in the answer's form (# New graphics), not as the draft lists them.
- "reasons": only when the request limits the parts to change ("Change only these parts" in it): a line {{"part", \
"why"}} for each other part that you changed too, "part" one of {part_ids}, "why" one short Korean sentence; empty \
otherwise. Change the other parts only as far as joining the motion naturally takes.
- "note": one short line in Korean for the designer: what the motion does.

# New graphics
Whether to draw: the request's "Style:" line says the designer's choice. reuse: what a mark, an effect or a gesture \
there is does, do with it; draw only what none of them is, or cannot show as asked. new: think first of a new graphic \
made for the request, in the marks' style, even where a mark could stand in. Either way the face, the head and the \
arms act as in any motion, and the graphic is one action with them (it comes when the feeling peaks).
- A graphic: {{"name", "anchor", "pieces"}}; name: a-z then a-z0-9, at most 16, not a graphic of the base's. A \
piece: {{"pivot": [x, y], "shapes", "keys"}}; it moves as one, about its pivot. Pieces later in the list are drawn \
in front; graphics are drawn in front of the avatar, its hats and glasses.
- Units: eye radii (r) of the face, from the graphic's anchor, x right, y down. Every avatar draws it at its own \
anchor and eye size, so it fits any face.
- The anchors (the room is on the canvas around each, on a typical face; the eyes are 1 r in radius):
{anchors}
- A shape, every field written (one it does not use "" or 0): {{"type": "path"|"circle"|"ellipse", "d", "cx", "cy", \
"rx", "ry", "paint": "fill"|"stroke", "color", "width", "opacity"}}. A path's "d": the commands M L H V C Q Z only, \
absolute, numbers to 2 decimals; a circle: cx, cy and rx == ry its radius; an ellipse: cx, cy, rx, ry.
- Flat, as the marks: a shape is one fill or one stroke of one color, never both: no outlines, no highlights, no \
gradients or shading; a shape on another of another color is a flat second shape. A stroke over a fill only in the \
fill's own color, to round its corners (as star_a); never a line of another color around a fill. A stroke's \
"width" is in r, {stroke_lo}..{stroke_hi} as the marks' lines (a fill: 0). "opacity" {opacity_lo}..1, mostly 1.
- Colors: the palette's only (name hex): {palette}. White only as a fill.
- Size: about a mark's: all a graphic shows at one time within about {mark_max} r across (the largest mark; past \
{big} r is warned), and within the canvas at every frame it shows (past it, it is shrunk toward its anchor). Keep \
it off the eyes and the mouth unless asked (covering is warned), and not at a mark's anchor while that mark shows \
(the motion's or its base's: warned; the marks show at {mark_anchors}). A piece moves at most about {speed} r a \
frame (the marks' fastest; past {fast} r is warned).
- At most {max_graphics} graphics in the motion, the base's graphics it keeps counted (over a base with 3, one new \
one), {max_pieces} pieces in a graphic, {max_shapes} shapes in a piece, \
{max_commands} commands in a path, {max_keys} keys of its own in a piece (the hidden keys at and next to the ends \
not counted). Coordinates and pivots within ±{coord} r; a move \
within ±{move} r; scale {scale_lo}..{scale_hi}%; rotate within ±{rotate}°.
- Keys: {{"frame", "x", "y", "rotate", "scale", "show", "ease"}}. A point p of a piece is drawn at anchor + pivot + \
R(rotate)·(scale/100)·(p − pivot) + (x, y): turned clockwise and sized about the pivot, then moved by x, y (r). \
"show" 0 hidden .. 100 shown; "ease" how the key's values come in. Key frame 0 and the last frame, both hidden; a \
piece is hidden on the first two and the last two frames. As the marks do: it pops in from small (scale 20..40 up \
to about 100, "out") as its show goes from 0 to 100 over {show_frames} frames at least (3..4 is usual), settles, \
and shrinks out as it hides; never shown in one frame, nor coming and going more than {blink} times in {blink_span} \
frames.
- The marks there are, as shapes in this form (from their anchor), to draw alike:
{marks}

# The vocabulary (names and ranges)
{vocabulary}

Each mark's and gesture's length in frames: {clips}

# The motions there are (name: label (kind), length, face_span)
{motions}

# Examples (a request, its base, the edit layer)
{examples}
"""


# the existing marks shown to the model as drawn examples (motion_graphics.reference()["marks"]): the most varied for
# their length (lines, a line and a dot, a drop, a sparkle, a zigzag, the head top's star). Left out, for the system
# text's length (all ten would add some 5,600 characters to its 27,000): thought and swirl (the longest by far,
# circles written as curves), bulb (three shapes) and question (as exclaim)
PROMPT_MARKS = ("anger", "exclaim", "sorry_drop", "twinkle_a", "zzz", "star_a")
ANCHOR_ABOUT = {"spot": "where the comic marks show, up and out from the eye on the screen's right; moves with "
                        "the head",
                "forehead": "the middle of the forehead, up from between the eyes; moves with the head",
                "top": "the top of the head, where dizzy stars circle; moves with the head",
                "cheek_L": "the cheek on the screen's left, where a blush goes; moves with the face's features",
                "cheek_R": "the cheek on the screen's right; moves with the face's features"}


def _wire_shape(s):
    """A cleaned shape (motion_graphics: "fill" or "stroke", a circle's "r") in the answer's form (GRAPHICS_SCHEMA:
    every field, "paint" + "color", a circle's radius as rx == ry)."""
    paint = "fill" if "fill" in s else "stroke"
    r = s.get("r", 0.0)
    return {"type": s["type"], "d": s.get("d", ""), "cx": s.get("cx", 0.0), "cy": s.get("cy", 0.0),
            "rx": s.get("rx", r), "ry": s.get("ry", r), "paint": paint, "color": s[paint],
            "width": s.get("width", 0.0), "opacity": s.get("opacity", 1.0)}


def _anchor_lines(ref):
    """A line for each anchor: what it is, the room on the canvas around it and where the eyes and the mouth are
    from it, in r of the reference face."""
    (w, h), r = ref["canvas"], ref["r"]
    lines = []
    for name in motion_graphics.ANCHORS:  # (a new anchor with no ANCHOR_ABOUT fails here, as it should)
        about = ANCHOR_ABOUT[name]
        ax, ay = ref["anchors"][name]
        eyes = " and ".join(f"({(ex - ax) / r:.1f}, {(ey - ay) / r:.1f})" for ex, ey, _ in ref["eyes"])
        x0, y0, x1, y1 = ref["mouth"]
        lines.append(f"  - {name}: {about}. Room: left {ax / r:.1f}, right {(w - ax) / r:.1f}, up {ay / r:.1f}, "
                     f"down {(h - ay) / r:.1f}. The eyes' centres at {eyes}, the mouth x {(x0 - ax) / r:.1f}.."
                     f"{(x1 - ax) / r:.1f}, y {(y0 - ay) / r:.1f}..{(y1 - ay) / r:.1f}")
    return "\n".join(lines)


def _mark_anchors(ref):
    """Where the marks (rig_pose.MARK_CLIPS) show, by the anchor the warnings take them at
    (motion_graphics.mark_anchor): "spot (anger, …), top (stars)". The marks not recorded at an anchor are not
    warned of, so not listed."""
    at = {}
    for name, (_, parts) in rig_pose.MARK_CLIPS.items():
        anchor = motion_graphics.mark_anchor(name, parts, ref)
        if anchor is not None:
            at.setdefault(anchor, []).append(name)
    return ", ".join(f"{anchor} ({', '.join(names)})" for anchor, names in at.items())


def _graphics_rules():
    """The values of # New graphics: what cleaning (motion_graphics.clean_graphics) and the warnings hold a graphic
    to, so an answer within them is taken as it is."""
    ref = motion_graphics.reference()
    g = motion_graphics
    marks = "\n".join(f"  - {name} ({ref['marks'][name]['anchor']}): "
                      + json.dumps([_wire_shape(s) for s in ref["marks"][name]["shapes"]])
                      for name in PROMPT_MARKS)
    return {"anchors": _anchor_lines(ref), "marks": marks, "mark_anchors": _mark_anchors(ref),
            "palette": ", ".join(f"{name} {color}" for name, color in g.PALETTE.items()),
            "stroke_lo": f"{ref['strokes'][0]:g}", "stroke_hi": f"{ref['strokes'][1]:g}",
            "opacity_lo": f"{g.OPACITY[0]:g}", "mark_max": f"{ref['markMax']:g}",
            "big": f"{g.BIG * ref['markMax']:.1f}", "speed": f"{ref['speed']:g}",
            "fast": f"{g.FAST * ref['speed']:.2f}",
            "max_graphics": g.MAX_GRAPHICS, "max_pieces": g.MAX_PIECES, "max_shapes": g.MAX_SHAPES,
            "max_commands": g.MAX_COMMANDS, "max_keys": g.MAX_KEYS, "coord": f"{g.SHAPE_COORD:g}", "move": f"{g.MOVE:g}",
            "scale_lo": g.SCALE[0], "scale_hi": g.SCALE[1], "rotate": g.ROTATE[1], "show_frames": g.SHOW_FRAMES,
            "blink": g.BLINK_TIMES, "blink_span": g.BLINK_SPAN}


def _part_ids():
    """The ids a part is written as (motion_parts): the fixed parts, a mark and a graphic by name."""
    return ", ".join((*motion_parts.FIXED, "mark:<name>", "graphic:<name>"))


@functools.cache
def system_text():
    """The system text: the style, the rules, how to draw new graphics, the vocabulary, the motions there are and the
    examples. The same for every request (and both ways of asking)."""
    vocab = motion_edit.vocabulary()
    ranges = motion_style.style_ranges()
    examples = "\n\n".join(
        f"Request: {e['request']}\nBase: {e['base'] or 'none'}\n{json.dumps(e['edit'], ensure_ascii=False)}"
        for e in _examples())
    motion_list, ins, outs = _motion_list()
    return SYSTEM_TEMPLATE.format(
        frames_min=vocab["frames"]["min"], frames_max=vocab["frames"]["max"], in_min=ranges["in"],
        out_min=ranges["out"], in_typical="{}..{}".format(*ins), out_typical="{}..{}".format(*outs),
        shoulder=vocab["arms"]["shoulderSway"], effect_fade=motion_edit.EFFECT_FADE,
        vocabulary=json.dumps(vocab, ensure_ascii=False), clips=json.dumps(_clips(), ensure_ascii=False),
        motions=motion_list, examples=examples, part_ids=_part_ids(), **_graphics_rules())


PART_ABOUT = {"eyes": "the eyes: lids, blinks, pupils and gaze, and the eye effects (hearts, spirals, tears)",
              "brows": "the eyebrows",
              "mouth": "the mouth, and its effect (drool)",
              "cheeks": "the cheeks (blush)",
              "head": "the head's turns and nods, with what rides it (ears, hair behind, a hat)",
              "arm_L": "the left arm",
              "arm_R": "the right arm",
              "body": "the body: gestures (hop, sway, wave...), a tail, what is held"}

BRIEF_SYSTEM_TEMPLATE = """\
You fill in the brief of one motion for the avatars of a 2D avatar studio, from a designer's request (in Korean). The \
brief is the plan the designer checks and corrects before the motion is made: what the motion does, the chips of each \
part it changes, the length, each new graphic with its place and size (or its area) and how it moves, the steps of its \
time, and what of the request cannot be made. You answer only with the brief in JSON, of the schema you are given. \
Do not make the motion itself: no keys, no poses, no shapes. Put in the brief only what the request asks for or \
plainly needs, and nothing it does not mention.

# Keep the style
The motion will look like one set with the motions there are: the same avatars, the same controls, the same sizes and \
the same rhythm, made of the names below. The request's "Style:" line is the designer's choice for new graphics. \
reuse: a mark, an effect or a gesture there is does what it can; a new graphic only for what none of them is. new: \
a graphic made for the request, in the marks' style (flat, the palette's colors), even where a mark there is could \
stand in. A thing the style does not have (a feeling, a pose) is not a new graphic but a new combination of what \
there is. Attached images, if any, are references for the mood, the pose, the timing and the look of a new graphic: \
never copied.

# What there is (names)
- Face channels: {channels}
- Feelings (as expr:<feeling>): {feelings}
- Comic marks: {marks}
- Eye effects: {effects}
- Body gestures: {gestures}

# The parts
A part is one of these ids:
{parts}
- mark:<name>: a comic mark there is, by its name above
- graphic:<name>: a new graphic of this motion, by the name it has in "graphics"
The request's "Parts to change" line may also hold the groups "mark" (every mark) and "graphic" (every new graphic).

# The rows and their chips
A row is a part the motion changes (accents: a comic mark played over it); its chips are what the part does, each \
made of the names above. A gesture's chip moves more than its row (a hop moves the head and the arms too). The rows, \
each with the ids of its chips (the designer's words in brackets):
{rows}

# The brief
Give only the rows the request and the chosen parts need. If the request has a "Parts to change" line (the \
designer's choice), only the rows of those parts: a chosen part the request does not use may have a row with no chip \
(left as it is). Otherwise only the rows of the parts the request moves.
- "frames": the length in frames, {frames_min}..{frames_max} (30 a second; most motions are 60, 90 or 120). Over a \
base motion, its own length.
- "action": what the motion does, in one short Korean line.
- "feeling": the existing feeling (above) the face starts from, "" for none; only with a row of the face (eyes, \
brows, mouth, cheeks) with a chip.
- "rows": [{{"row", "choices"}}], a row for each part as above, with the chips the request asks for or plainly needs.
- "graphics": the NEW graphics of the motion, at most {max_graphics}; [] when the marks, effects and gestures there \
are do what is asked. A graphic: "name" (a-z then a-z0-9, at most 16), "what" (a few words in Korean), "kind", \
"anchor", "move", "count", and by its kind:
  - kind "mark" (a comic mark): "at" [x, y] where it sits ([0, 0]: where the marks there are sit at that anchor), \
"size" one of the sizes below; "box" [0, 0, 0, 0].
  - kind "effect" (fire, a cloud, sparkles: it fills an area): "box" [x0, y0, x1, y1], all it shows over the whole \
time it is seen (x0 < x1, y0 < y1); "at" [0, 0], "size" "mark".
  - Units are r, the eye radius of the face, from the graphic's anchor, x to the right, y down: "at" within \
±{coord} r, a "box" within ±{reach} r.
  - "count": how many pieces are seen together, 1..{max_pieces}. When it is shown is in the steps.
  - Keep a mark's place and an effect's box inside the room the anchor has (below), and off the eyes and the mouth \
unless asked.
- "steps": the table of the motion's time, 1 to {max_steps} steps in order: the first from frame 0, each from where \
the one before ended, the last to the end, with no gap. The first step starts from rest and the last comes back to \
rest. The face is at rest at frame 0 and at the last frame: a face row's cells start in a step from frame {in_min} or \
later and end {out_min} frames before the last frame or earlier (a step with no cell at either end rests). A step: \
"name" (a word or two in Korean), "from", "to", "ease" (smooth: eased in and out; snap: quick, as if bouncing) and \
"does": [{{"target": a row id or graphic:<name>, "text": what it does in the step, in a few Korean words}}]. A row's \
cells are when its part moves (it rests in a step it has no cell in). A new graphic has words in the cells of the \
steps it is shown in: it is shown from the first of them to the last.
- "repeat": how many times what it does repeats, when the request asks for that (at most {max_repeat}); 0 for none.
- "extra": what else the request asks that the rows and the steps do not say, in one Korean line; "" for none.
- "impossible": what the request asks that cannot be made of the names there are (the legs, leaning or turning the \
body, a side or back view, a hand shape the drawing has not got, moving across the screen), at most \
{max_impossible}: [{{"asked", "why"}}], each short, in Korean; [] when all of it can be made. The part of it that can \
be made goes in the rows (for a jump, the hop's bounce). A part the request uses that is not among the chosen parts \
is not impossible: say in "note" that it is left as it is.
- "note": how you read the request, in one Korean sentence.

# The anchors (the room is on the canvas around each, on a typical face; the eyes are 1 r in radius)
{anchors}

# A mark's sizes
{sizes}

# The moves
{moves}
"""


@functools.cache
def brief_system_text():
    """The system text of a brief: the style in a paragraph, the names there are (no ranges), the parts, the rows and
    their chips (motion_brief.CHOICES), how to fill each field, the anchors with the room around each, the sizes in r
    and the moves. Not the motion rules, the examples or how to draw a graphic. The same for every request (and both
    ways of asking)."""
    vocab = motion_edit.vocabulary()
    ranges = motion_style.style_ranges()
    named = lambda names: ", ".join(f"{name} ({label})" for name, label in names.items())  # noqa: E731
    return BRIEF_SYSTEM_TEMPLATE.format(
        channels=", ".join(c["name"] for c in vocab["channels"]), feelings=named(vocab["expressions"]),
        marks=named(vocab["marks"]), effects=named(vocab["effects"]), gestures=named(vocab["gestures"]),
        parts="\n".join(f"- {part}: {PART_ABOUT[part]}" for part in motion_parts.FIXED),
        rows="\n".join(f"- {row}: " + named({c: v["label"] for c, v in motion_brief.CHOICES[row].items()})
                       for row in motion_brief.ROWS),
        max_steps=motion_brief.MAX_STEPS, max_repeat=motion_brief.MAX_REPEAT,
        max_impossible=motion_brief.MAX_IMPOSSIBLE,
        frames_min=vocab["frames"]["min"], frames_max=vocab["frames"]["max"],
        max_graphics=motion_graphics.MAX_GRAPHICS, max_pieces=motion_graphics.MAX_PIECES,
        coord=f"{motion_graphics.COORD:g}", reach=f"{motion_brief.REACH:g}", in_min=ranges["in"], out_min=ranges["out"],
        anchors=_anchor_lines(motion_graphics.reference()),
        sizes="\n".join([f"- {size}: about {motion_brief.size_target(size):.1f} r across "
                         f"({motion_brief.SIZE_TEXT[size]})" for size in motion_brief.SIZES_IN_R] +
                        [f"- {motion_brief.OWN}: {motion_brief.SIZE_TEXT[motion_brief.OWN]}"]),
        moves="\n".join(f"- {move}: it {motion_brief.MOVE_TEXT[move]}" for move in motion_brief.MOVES))


PLAN_SYSTEM_TEMPLATE = """\
You write the plan of one motion for the avatars of a 2D avatar studio, from a designer's request (in Korean). The \
plan is what the designer reads, picks from, removes from and comments on before the motion is made: how you read \
the request, the flow in numbered stages, each layer of the motion (flow, face, head and gaze, body and arms, new \
graphics, marks) told in sentences, the shape candidates of each new graphic, and what cannot be made as asked with \
the ways it can be made. You answer only with the plan in JSON, of the schema you are given. Do not make the motion \
itself: no keys, no poses.

# Where the quality comes from
A motion there is looks good less for the two or three moves a designer would name than for its other layers: a \
glance to the other side midway, a blink, brows a little down, a body sway of a degree or two, every part going in \
and out at the same moment, small sizes tried and settled. The designer names the feeling or the situation and a \
few moves; you fill every layer the motions there are use, so the card shows the whole motion. For each layer, \
borrow from the closest motion there is (# The motions there are, by its name in source.motion) and say what is \
borrowed; only what none of them has is new (most often a new graphic).

# Keep the style
The motion will look like one set with the motions there are: the same avatars, the same controls, the same sizes \
and the same rhythm, made of the names below. The request's "Style:" line is the designer's choice for new \
graphics. reuse: a mark, an effect or a gesture there is does what it can; a new graphic only for what none of them \
is. new: a graphic made for the request, in the marks' style, even where a mark there is could stand in. A thing \
the style does not have (a feeling, a pose) is not a new graphic but a new combination of what there is. Attached \
images, if any, are references for the mood, the pose, the timing and the look of a new graphic: never copied.

# Write for the designer
Every "read", summary, detail, about and source text is in plain Korean sentences a designer reads at once: what \
moves, how and when. No bare terms, no lists of names, no channel or material names, no numbers but seconds. Not \
"참음 → 폭발 → 활활" or "찡그린 눈꺼풀", but "화난 얼굴로 몸이 살짝 움츠러들며 힘이 들어갑니다." and "눈꺼풀의 \
안쪽이 내려와 눈매가 날카로워집니다.".

# The plan
- "read": how you read the request, a sentence or two, e.g. "화가 꾹 참아지다가 한순간 머리 위로 불꽃이 터져 \
나오고, 잠시 활활 타다가 가라앉는 모션으로 읽었습니다."
- "frames": the length, {frames_min}..{frames_max} (30 a second; most motions are 60, 90 or 120). Over a base \
motion, its own length.
- "stages": the flow, 1 to {max_stages} numbered stages in order: the first from frame 0, each from where the one \
before ended, the last to the end, with no gap. A stage: "name" (a word or two), "about" (what happens in it, a \
sentence), "from", "to", "ease" (smooth: eased in and out; snap: quick, as if bouncing). The first starts from rest \
and the last comes back to rest; the face is at rest for at least {in_min} frames at the start and is back at rest \
{out_min} frames before the end.
- "flows": up to {max_flows} other flows the designer may pick instead (a slower build, a sudden one...), each with \
an "id", a "label", an "about" (how it differs, a sentence) and its own "stages" over the same length. The flow's \
choices are only these: the flow item has no options.
- "items": the layers, at most {max_items}, each once: exactly one item of kind "flow" (its summary says the flow \
in a sentence), the face, the head and gaze, the body and arms, one item of kind "graphic" for each new graphic, and \
marks, as the request and the base need. An item:
  - "id": a-z, then a-z, 0-9 or _ (at most 24), unique; "kind": {kinds}; "title": its name in Korean.
  - "summary": what it does, one sentence; "details": up to {max_details} sentences, what moves, how and when (for \
the face a sentence for each of the eyes, brows, mouth, cheeks or colour that changes).
  - "source": "motion" the name of the motion it borrows from ("" for none), and "text" a sentence of what is \
borrowed: "「놀람」 모션처럼 한순간에 바뀌는 빠른 전환을 씁니다." For a new graphic: "{new_source}".
  - "parts": the parts it moves (# The parts); the make is given the borrowed motion's tracks of these parts.
  - "base": over a base, the base's own layers are items too, with "base" true, "source.motion" "" and "text" as \
"베이스(화남) 그대로입니다." (the designer may remove one: that layer of the base goes to rest). Not over a base: \
false.
  - "options": only where the designer has a real choice: {{"multi": true}} for moves that combine (checkboxes), \
false for one of them (exactly one "on"), at most {max_options}, each with an "id", a "label", an "about" (a \
sentence) and "on" (your first pick). Never an option of doing nothing: none checked is that, and the summary says \
so ("하나도 고르지 않으면 몸은 가만히 있습니다"). No real choice: {{"multi": false, "list": []}}.
  - "graphic": a graphic item's graphic by its name in "graphics", else "".
  - "offer_mark": a mark item may only drop the base's mark (an item of the base's mark with "base" true) or offer \
an existing mark the designer can pick in the mark box ({importable}); it shows only if the designer picks it there. \
Else "".
- "graphics": the NEW graphics, at most {max_graphics}; [] when the marks, effects and gestures there are do what is \
asked. A graphic: "name" (a-z then a-z0-9, at most 16), "what" (a few words in Korean), "kind", "anchor", "move", \
"count", "stages" and "candidates", and by its kind:
  - kind "mark" (a comic mark): "at" [x, y] where it sits ([0, 0]: where the marks there are sit at that anchor), \
"size" one of the sizes below; "box" [0, 0, 0, 0].
  - kind "effect" (fire, a cloud, sparkles: it fills an area): "box" [x0, y0, x1, y1], all it shows over the whole \
time it is seen (x0 < x1, y0 < y1); "at" [0, 0], "size" "mark".
  - Units are r, the eye radius of the face, from the graphic's anchor, x to the right, y down: "at" within \
±{coord} r, a "box" within ±{reach} r. Keep a mark's place and an effect's box inside the room the anchor has \
(below), and off the eyes and the mouth unless asked.
  - "count": how many pieces are seen together, 1..{max_pieces}. "stages": [first, last], the indices (from 0) of \
the stages it shows in.
  - "candidates": {cand_lo} to {max_candidates} shape candidates to pick from, each a "label", an "about" (what it \
looks like) and its "pieces": the whole graphic drawn, split into the pieces that must move apart (a rising burst: \
a piece for each tongue of flame); a piece is {{"pivot": [x, y], "shapes"}}, it will move as one about its pivot. \
The picked candidate's pieces and shapes are fixed: the make only adds their moves. Draw each at about its size, \
in r from the anchor (the studio fits it to the place and the size after).
  - A shape, every field written (one it does not use "" or 0): {{"type": "path"|"circle"|"ellipse", "d", "cx", \
"cy", "rx", "ry", "paint": "fill"|"stroke", "color", "width", "opacity"}}. A path's "d": the commands M L H V C Q Z \
only, absolute, numbers to 2 decimals; a circle: cx, cy and rx == ry its radius. Coordinates and pivots within \
±{shape_coord} r; at most {max_shapes} shapes in a piece, {max_commands} commands in a path.
  - Flat, as the marks: a shape is one fill or one stroke of one color, never both: no outlines, no highlights, no \
gradients or shading; a shape on another of another color is a flat second shape. A stroke's "width" is in r, \
{stroke_lo}..{stroke_hi} (a fill: 0). Colors: the palette's only (name hex): {palette}. White only as a fill.
  - The marks there are, as shapes in this form (from their anchor), to draw alike:
{marks}
- "asks": what the request asks that cannot be made as asked (the legs, leaning or turning the body, a side or back \
view, a hand shape the drawing has not got, moving across the screen, a graphic too large for one), at most \
{max_asks}: "asked", "why" (short, in Korean) and "ways": 2 or 3 ways it can be made instead ("id", "label", \
"about": a sentence of what is made, "adds": true when the way needs a new graphic the plan has not got), then \
always last {{"id": "{skip}", "label": "{skip_label}", "about": a sentence, "adds": false}}. With no way to make \
it (the legs, a side view), only that last one. [] when all of it can be made.

# A refine
With "The plan to refine" in the request (the designer's comments, removed items and picks in it): answer the whole \
plan again. Keep every item id. Rewrite only the items with a comment, and what the changed request needs; keep \
the others as they are (the studio puts them back as the designer left them). Answer each comment in its item: do \
what it asks, and say in one of its details what was changed for it. Keep the picked shape candidate of a graphic \
whose item has no comment. Leave out the designer's fields (removed, comment, revised, picked): the studio keeps \
them.

# What there is (names)
- Face channels: {channels}
- Feelings: {feelings}
- Comic marks: {marks_names}
- Eye effects: {effects}
- Body gestures: {gestures}

# The parts
{parts}
- mark:<name>: a comic mark there is, by its name above
- graphic:<name>: a new graphic of this motion, by the name it has in "graphics"
The request's "Parts to change" line may also hold the groups "mark" (every mark) and "graphic" (every new graphic).

# The anchors (the room is on the canvas around each, on a typical face; the eyes are 1 r in radius)
{anchors}

# A mark's sizes
{sizes}

# The moves
{moves}

# The motions there are (name (label, frames, parts): what it does), to borrow each layer from
{motions}
"""


def _about(text, limit=ABOUT_MAX):
    """A code motion's line of the guide's table (catalog/motion_layers.json) within `limit` characters: cut after
    the last sentence end that fits (a ". " or the like; not one in its first quarter, as the emoji a row starts
    with), else at the last space with "…". The guide's bold marks are left out."""
    text = " ".join(text.replace("**", "").split())
    if len(text) <= limit:
        return text
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", text[:limit + 1]) if m.end() <= limit]
    ends = [e for e in ends if e > limit // 4]
    if ends:
        return text[:ends[-1]]
    cut = text[:limit - 1]
    return (cut[:cut.rfind(" ")] if " " in cut else cut) + "…"


@functools.cache
def _layers():
    return json.loads(LAYERS.read_text(encoding="utf-8"))["motions"]


def _layer_lines():
    """A line for each code motion (motions.ALL, never a designer's): `name (label, frames, parts): about`."""
    layers = _layers()
    return "\n".join(f"- {name} ({layers[name]['label']}, {layers[name]['frames']} frames, "
                     f"{', '.join(layers[name]['parts'])}): {_about(layers[name]['about'])}"
                     for name in motion_plan.CODE_MOTIONS)


@functools.cache
def plan_system_text():
    """The system text of a plan: what a plan is and where the quality comes from (each layer borrowed from the
    closest code motion), the style, plain Korean sentences, how to fill each field (one flow item with no options,
    its choices the other flows; options only for a real choice; 2..3 shape candidates of each new graphic in
    pieces, in the marks' flat style; 2..3 ways and the skip for what cannot be made as asked), a refine, the names
    there are, the parts, the anchors, the sizes, the moves and the code motions by layer. Not the motion rules,
    the examples or the vocabulary's ranges. The same for every request (and both ways of asking)."""
    vocab = motion_edit.vocabulary()
    ranges = motion_style.style_ranges()
    named = lambda names: ", ".join(f"{name} ({label})" for name, label in names.items())  # noqa: E731
    rules = _graphics_rules()
    return PLAN_SYSTEM_TEMPLATE.format(
        frames_min=vocab["frames"]["min"], frames_max=vocab["frames"]["max"], in_min=ranges["in"],
        out_min=ranges["out"], max_stages=motion_plan.MAX_STAGES, max_flows=motion_plan.MAX_FLOWS,
        max_items=motion_plan.MAX_ITEMS, kinds=", ".join(motion_plan.ITEM_KINDS),
        max_details=motion_plan.MAX_DETAILS, new_source=motion_plan.NEW_SOURCE, max_options=motion_plan.MAX_OPTIONS,
        importable=", ".join(motion_brief.IMPORTABLE), max_graphics=motion_graphics.MAX_GRAPHICS,
        coord=f"{motion_graphics.COORD:g}", reach=f"{motion_brief.REACH:g}", max_pieces=motion_graphics.MAX_PIECES,
        cand_lo=min(2, motion_plan.MAX_CANDIDATES), max_candidates=motion_plan.MAX_CANDIDATES,
        shape_coord=f"{motion_graphics.SHAPE_COORD:g}", max_shapes=motion_graphics.MAX_SHAPES,
        max_commands=motion_graphics.MAX_COMMANDS, stroke_lo=rules["stroke_lo"], stroke_hi=rules["stroke_hi"],
        palette=rules["palette"], marks=rules["marks"], max_asks=motion_brief.MAX_IMPOSSIBLE,
        skip=motion_plan.SKIP, skip_label=motion_plan.SKIP_LABEL,
        channels=", ".join(c["name"] for c in vocab["channels"]), feelings=named(vocab["expressions"]),
        marks_names=named(vocab["marks"]), effects=named(vocab["effects"]), gestures=named(vocab["gestures"]),
        parts="\n".join(f"- {part}: {PART_ABOUT[part]}" for part in motion_parts.FIXED),
        anchors=rules["anchors"],
        sizes="\n".join([f"- {size}: about {motion_brief.size_target(size):.1f} r across "
                         f"({motion_brief.SIZE_TEXT[size]})" for size in motion_brief.SIZES_IN_R] +
                        [f"- {motion_brief.OWN}: {motion_brief.SIZE_TEXT[motion_brief.OWN]}"]),
        moves="\n".join(f"- {move}: it {motion_brief.MOVE_TEXT[move]}" for move in motion_brief.MOVES),
        motions=_layer_lines())


def _moving(track, frames):
    """([the least], [the most]) of a track's value(s) over the motion's frames, or None when it stays put."""
    v = np.array([np.asarray(track.value(f), float).ravel() for f in range(frames + 1)])
    lo, hi = v.min(axis=0), v.max(axis=0)
    return (lo.tolist(), hi.tolist()) if np.any(hi - lo > 1e-6) else None


def _fmt(lo, hi):
    pair = lambda a, b: f"{a:g}..{b:g}"  # noqa: E731
    return pair(lo[0], hi[0]) if len(lo) == 1 else "(" + ", ".join(pair(round(a, 2), round(b, 2))
                                                                     for a, b in zip(lo, hi)) + ")"


def base_summary(base):
    """The base motion as the model reads it, within BASE_LIMIT bytes: its name, label, length, face_span and every
    track that moves with its least and most value (bones: translate px, rotate degrees, scale %; shapes 0..1;
    opacity 0..100; tints 0..1). Its graphics (a motion made here may have drawn some) first, by name: their pieces'
    tracks are not listed, as a graphic is dropped whole. Past the limit the rest is left out and said so."""
    import catalog_rig  # (labels only)
    kind, label = catalog_rig.motion_labels().get(base.name, ("", base.name))
    span = list(base.face_span) if base.face_span else None
    head = (f"Base motion: {base.name} ({label}, {kind}), {base.frames} frames, face_span {span}. Its tracks that move "
            "(least..most over its frames); the name after \"bone\", \"shapes of\", \"opacity of\" or \"tint\" (as \"head\", "
            "\"mouth\") may go in \"drop\":")
    return _fit_lines(head, _track_lines(base), BASE_LIMIT)


def _track_lines(base, parts=None):
    """The lines base_summary writes for a motion's graphics (first, by name) and the tracks that move. With `parts`
    (part ids of motion_parts) only the tracks of those parts, as motion_plan.base_parts finds them: a morph line keeps
    just the targets that are theirs, and a line none of whose tracks is theirs is left out."""
    graphics = base.graphics or []
    pieces = {motion_graphics.part_name(g["name"], i) for g in graphics for i in range(len(g["pieces"]))}
    lids = motion_parts.brows_alone_on_lids(motion_parts._tracks(base))

    def mine(name, kind="", target=""):
        return parts is None or motion_parts.part_of_key((name, kind, target), lids) in parts

    lines = [f"- graphic {g['name']} ({g['anchor']}, {len(g['pieces'])} piece{'s' * (len(g['pieces']) != 1)}): "
             "may go in \"drop\"" for g in graphics if parts is None or f"graphic:{g['name']}" in parts]
    for bone, bm in sorted(base.bones.items()):
        if bone in pieces:
            continue
        found = [f"{k} {_fmt(*r)}" for k in ("translate", "rotate", "scale") if mine(bone, k)
                 for t in [getattr(bm, k)] if t is not None for r in [_moving(t, base.frames)] if r]
        if found:
            lines.append(f"- bone {bone}: " + "; ".join(found))
    for part, shapes in sorted(base.morphs.items()):
        found = [f"{t} {_fmt(*r)}" for t, tr in sorted(shapes.items()) if mine(part, "morph", t)
                 for r in [_moving(tr, base.frames)] if r]
        if found:
            lines.append(f"- shapes of {part}: " + "; ".join(found))
    for part, tr in sorted(base.opacity.items()):
        if part in pieces or not mine(part, "opacity"):
            continue
        r = _moving(tr, base.frames)
        if r:
            lines.append(f"- opacity of {part}: {_fmt(*r)}")
    for role, (_, tr) in sorted(base.tints.items()):
        if not mine(role, "tint"):
            continue
        r = _moving(tr, base.frames)
        if r:
            lines.append(f"- tint {role}: {_fmt(*r)}")
    return lines


def _fit_lines(head, lines, limit):
    """head and as many of the lines as fit within `limit` bytes; past it the rest is left out and said so."""
    out, used = [head], len(head.encode())
    for i, line in enumerate(lines):
        tail = f"- (생략: 트랙 {len(lines) - i}개 더)"
        # (room kept for the line saying what is left out, but after the last line)
        room = limit - used - (0 if i == len(lines) - 1 else len(tail.encode()) + 1)
        if len(line.encode()) + 1 > room:
            out.append(tail)
            break
        out.append(line)
        used += len(line.encode()) + 1
    return "\n".join(out)


def borrowed_summary(name, parts):
    """What the code motion `name` (motions.ALL; never a designer's) does in `parts`, as base_summary lists a base: its
    length and the tracks of those parts with their least and most value over its frames, within BORROW_LIMIT bytes.
    The motion maker's make reads it for a plan item that borrows those parts from that motion (the keys are over the
    motion's own length: it is longer or shorter than the motion made). ValueError (Korean) for a name that is not a
    code motion's."""
    make = next((m for m in motion_defs.ALL if m.__name__ == name), None)
    if make is None:
        raise ValueError(f"모르는 모션입니다 ({name}; 기존 코드 모션만 빌려 올 수 있음)")
    motion = make()
    import catalog_rig  # (labels only)
    kind, label = catalog_rig.motion_labels().get(name, ("", name))
    head = (f"Borrowed from {name} ({label}, {kind}), {motion.frames} frames: its tracks of {', '.join(parts)} that "
            "move (least..most over its frames):")
    return _fit_lines(head, _track_lines(motion, set(parts)), BORROW_LIMIT)


def image_block(image):
    """The reference image as a content block; MotionAIError (Korean) for one it cannot send (not PNG, JPEG, WebP or
    GIF, not base64, empty or over IMAGE_MAX). The studio server checks a request's image with it before queuing."""
    if not isinstance(image, dict):
        raise MotionAIError("레퍼런스 이미지를 읽지 못했습니다")
    media = image.get("mediaType")
    if media not in IMAGE_TYPES:
        raise MotionAIError("레퍼런스 이미지 형식은 PNG, JPEG, WebP, GIF만 쓸 수 있습니다")
    data = image.get("data")
    try:
        raw = base64.b64decode(data, validate=True) if isinstance(data, str) else None
    except (binascii.Error, ValueError):
        raw = None
    if not raw:
        raise MotionAIError("레퍼런스 이미지를 읽지 못했습니다")
    if len(raw) > IMAGE_MAX:
        raise MotionAIError("레퍼런스 이미지는 5 MB까지 쓸 수 있습니다")
    return {"type": "image", "source": {"type": "base64", "media_type": media, "data": data}}


def image_blocks(images):
    """The reference images (a list of {"mediaType", "data"}; None or [] for none) as content blocks, in order;
    MotionAIError (Korean) for no list, more than IMAGES_MAX or one image_block cannot send. The studio server checks
    a request's images with it before queuing."""
    if images is None:
        return []
    if not isinstance(images, list):
        raise MotionAIError("레퍼런스 이미지를 읽지 못했습니다")
    if len(images) > IMAGES_MAX:
        raise MotionAIError(f"레퍼런스 이미지는 {IMAGES_MAX}장까지 쓸 수 있습니다")
    return [image_block(image) for image in images]


def _checked(request, style):
    """The request, stripped; MotionAIError (Korean) for an empty or too long one or a style there is none of."""
    if not isinstance(request, str) or not request.strip():
        raise MotionAIError("요청을 적어 주세요")
    request = request.strip()
    if len(request) > REQUEST_MAX:
        raise MotionAIError(f"요청은 {REQUEST_MAX}자까지 쓸 수 있습니다")
    if not isinstance(style, str) or style not in STYLES:
        raise MotionAIError(f"모르는 방식입니다 ({', '.join(STYLES.values())} 중 하나)")
    return request


def _dumped(x):
    """A draft (a cleaned edit layer or brief) as JSON text; MotionAIError (Korean) for one that is none."""
    try:
        return json.dumps(x, ensure_ascii=False)
    except (TypeError, ValueError):
        raise MotionAIError("이어서 고칠 시안을 읽지 못했습니다") from None


def _images_note(imaged):
    """The line after the request saying the attached images are references only ('' for none)."""
    if not imaged:
        return ""
    what = "image is a reference" if imaged == 1 else f"{imaged} images are references"
    return (f"\n\nThe attached {what} only (the mood, the pose, the timing, the look of a new graphic): redraw "
            "what they show in this style, never copy it.")


def _scope_parts(scope):
    """The parts a scope names (motion_brief.clean_scope: each once); [] for none. MotionAIError (Korean) for a scope
    that is no list or has a part there is none of."""
    if scope is None or scope == []:
        return []
    if not isinstance(scope, list):
        raise MotionAIError("고칠 범위를 읽지 못했습니다")
    try:
        return motion_brief.clean_scope({"mode": "parts", "parts": scope})
    except ValueError as e:
        raise MotionAIError(str(e)) from None


# what a make is told of the brief it follows, and of the parts it may change
FOLLOW_BRIEF = ("Follow the brief: use every chip of each row, of the materials named with it; small channels of the "
                "same part may be added where they join it naturally. Leave a part with no row, or a row left as it "
                "is, as it is. The steps are when each part moves: keep within a few frames of them; a step's ease is "
                "how the keys within it come in (smooth: inout; snap: out, quick). Repeat what it does as many times "
                "as Repeat says. Make nothing of what it leaves out. The new graphics are the brief's, with its names "
                "and anchors, kinds, places or boxes and sizes, moves and counts, shown from and to its frames. The "
                "studio fits each graphic's size and place to the brief, so draw it as the brief says, neither larger "
                "nor smaller.")
FOLLOW_PLAN = ("Follow the plan: make each layer it keeps as its sentences say, the options chosen and no others, "
               "within its stages (keep each layer's moves within a few frames of them; a stage's ease is how the "
               "keys within it come in: smooth: inout; snap: out, quick). A layer that borrows from a motion there "
               "is has that motion's tracks of its parts below (\"Borrowed layer\"): take their sizes, their shape "
               "over time and their small moves (blinks, glances, sways) and fit them to this motion's stages, "
               "smaller or larger as the layer's sentences say; the borrowed keys are over that motion's own "
               "length. A layer of no parts (the flow) borrows that motion's rhythm only, no tracks; a mark shows "
               "only as the plan and the mark box say, never from a borrowed motion. A layer the designer removed "
               "is left at rest (a base's layer the studio drops; a removed graphic is not drawn). A designer's comment is an instruction for its layer, but it changes no "
               "shape and no stage time. The new graphics are the plan's, with its names and anchors, kinds, places "
               "or boxes and sizes, moves and counts, shown over its frames; the studio fits each graphic's size "
               "and place to the plan, so draw it as the plan says. Of what was asked but cannot be made as asked, "
               "make the way picked and nothing of one left out.")
LOCK_TEXT = "These graphics' pieces and shapes are fixed: add keys only."
SCOPE_TEXT = ("Change only these parts: {parts}. Change another part only as far as joining the motion naturally "
              "takes; for each other part you change, write a line in \"reasons\" ({{\"part\", \"why\"}}: the part's "
              "id and why, in one Korean sentence). A part you leave as it is has no line.")


def _area_paragraph(area, scoped):
    """The paragraph that tells the AI of the area the designer drew (motion_brief.area_text; the parts it covers named
    as the ones to change only when `scoped`: the request carries scope parts), with the blank line after it; '' for
    none (None). MotionAIError (Korean) for an area it cannot read; the area's values stay out of it."""
    if area is None:
        return ""
    try:
        return motion_brief.area_text(area, scoped) + "\n\n"
    except ValueError:
        raise MotionAIError("사용자 설정의 영역을 읽지 못했습니다. 영역을 다시 그려 주세요") from None


def _mark_paragraph(mark):
    """The paragraph that tells the AI of the existing mark the designer brought in as a new graphic
    (motion_brief.mark_text), with the blank line after it; '' for none (None). MotionAIError (Korean) for a mark it
    cannot read; the mark's value stays out of it."""
    if mark is None:
        return ""
    try:
        return motion_brief.mark_text(mark) + "\n\n"
    except ValueError:
        raise MotionAIError("가져온 기호를 읽지 못했습니다. 기호를 다시 골라 주세요") from None


def _cleaned_plan(plan, base):
    """A plan (the AI's answer or a cleaned one, with the designer's picks) cleaned (motion_plan.clean_plan);
    MotionAIError (Korean) for one it cannot read, its values kept out of the message."""
    try:
        return motion_plan.clean_plan(plan, base)[0]
    except (ValueError, TypeError, KeyError, AttributeError):
        raise MotionAIError("연출안을 읽지 못했습니다. 연출안을 다시 받아 주세요") from None


def borrowed_head(name):
    """The head line of a borrowed code motion with no tracks: its name, label, length and face_span, for a layer
    that follows its rhythm only (the flow). ValueError (Korean) for a name that is not a code motion's."""
    make = next((m for m in motion_defs.ALL if m.__name__ == name), None)
    if make is None:
        raise ValueError(f"모르는 모션입니다 ({name}; 기존 코드 모션만 빌려 올 수 있음)")
    motion = make()
    import catalog_rig  # (labels only)
    kind, label = catalog_rig.motion_labels().get(name, ("", name))
    span = list(motion.face_span) if motion.face_span else None
    return (f"Borrowed from {name} ({label}, {kind}), {motion.frames} frames, face_span {span}: its rhythm only "
            "(when its parts go in, hold and come back), no tracks.")


def _borrowed_parts(part, removed):
    """Whether a part's tracks may be borrowed: not a mark's (a mark shows only when picked in the 기호 칸) and not a
    part of a layer the designer removed (it rests)."""
    return not part.startswith("mark:") and part not in removed


def _borrowed_text(plan):
    """For each layer the plan keeps that borrows from a code motion, under "Borrowed layer: <motion> <parts>", that
    motion's tracks of the layer's parts (borrowed_summary), leaving out the marks' parts, the parts of every layer
    the designer removed and the parts of that motion an earlier layer already borrowed (a track is told once); a
    layer of no parts (the flow) gets the motion's head line only (borrowed_head, once a motion), and one whose parts
    are all left out gets nothing. Then LOCK_TEXT naming the graphics drawn (their picked shapes). '' for none."""
    removed = {p for i in plan["items"] if i["removed"] for p in i["parts"]}
    blocks, told, rhythm = [], {}, set()
    for item in plan["items"]:
        motion = item["source"]["motion"]
        if item["removed"] or not motion:
            continue
        title = json.dumps(item["title"], ensure_ascii=False)
        if not item["parts"]:
            if motion not in rhythm:
                rhythm.add(motion)
                blocks.append(f"Borrowed layer: {motion} rhythm (for the layer {title}):\n{borrowed_head(motion)}")
            continue
        seen = told.setdefault(motion, set())
        parts = [p for p in item["parts"] if _borrowed_parts(p, removed) and p not in seen]
        if not parts:
            continue
        seen.update(parts)
        blocks.append(f"Borrowed layer: {motion} {', '.join(parts)} (for the layer {title}):\n"
                      f"{borrowed_summary(motion, parts)}")
    drawn = [g["name"] for g in motion_plan.kept_graphics(plan)]
    if drawn:
        blocks.append(f"{LOCK_TEXT} ({', '.join(drawn)}: one key list for each of its pieces, in the plan's order; "
                      "the studio puts the picked shapes back over what you send)")
    return "\n\n".join(blocks)


def build_messages(request, base, images, style="reuse", previous=None, brief=None, scope=None, area=None, mark=None,
                   plan=None):
    """(the system text, the user's content blocks): the reference images first if any (image_blocks), then the
    request, the draft to change (previous: a draft's cleaned edit layer) if any, the designer's way with new graphics
    (style, STYLES), the brief to follow (brief: the designer's, as motion_brief.clean_brief cleans it; checked again
    here) with FOLLOW_BRIEF, or the plan to follow (plan: the designer's, as motion_plan.clean_plan cleans it; checked
    again here) as motion_plan.plan_text tells it with FOLLOW_PLAN, the borrowed layers' tracks and the lock of its
    graphics' shapes (_borrowed_text), the area the designer drew (area: motion_brief.clean_area's form) in a
    paragraph, the existing mark the designer brought in as a new graphic (mark: a key of motion_brief.IMPORTABLE) in
    a paragraph, the parts to change with SCOPE_TEXT (scope, else the brief's parts; none when [] or there is no
    brief) and the base motion's description. ValueError for both a brief and a plan. MotionAIError for an empty or
    too long request, a style there is none of, a draft that is no edit layer, a brief, a plan, a scope, an area or a
    mark it cannot read or images it cannot send. Without an area, a mark and a plan the text is what it was before
    there were any."""
    if brief is not None and plan is not None:
        raise ValueError("a make follows a brief or a plan, not both")
    request = _checked(request, style)
    if previous is not None and not isinstance(previous, dict):
        raise MotionAIError("이어서 고칠 시안을 읽지 못했습니다")
    if brief is not None:
        try:
            brief, _ = motion_brief.clean_brief(brief, base)
        except ValueError:  # (not said: the error goes in the job's message, and the brief's values stay out of it)
            raise MotionAIError("지시서를 읽지 못했습니다. 지시서를 다시 만들어 주세요") from None
    if plan is not None:
        plan = _cleaned_plan(plan, base)
    scoped = _scope_parts(scope)
    parts = scoped or (brief["parts"] if brief is not None else [])
    area_note = _area_paragraph(area, bool(scoped))
    mark_note = _mark_paragraph(mark)
    content = image_blocks(images)
    text = f"The designer's request:\n{request}\n\n"
    if previous is not None:
        text += ("The draft to change (keep all the request does not ask to change, its graphics' shapes too):\n"
                 f"{_dumped(previous)}\n\n")
    text += f"Style: {style} — {STYLE_TEXT[style]}\n\n"
    if brief is not None:
        text += f"{motion_brief.brief_text(brief)}\n{FOLLOW_BRIEF}\n\n"
    if plan is not None:
        text += f"{motion_plan.plan_text(plan)}\n{FOLLOW_PLAN}\n\n"
        borrowed = _borrowed_text(plan)
        text += f"{borrowed}\n\n" if borrowed else ""
    text += area_note + mark_note
    if parts:
        text += SCOPE_TEXT.format(parts=", ".join(parts)) + "\n\n"
    text += base_summary(base) if base is not None else "No base motion: make it from rest."
    text += _images_note(len(content))
    content.append({"type": "text", "text": text})
    return system_text(), content


def _base_head(base):
    """The base motion for a brief: its name, label, length and face_span, and its graphics by name (not the tracks
    base_summary lists: a brief does not need them)."""
    import catalog_rig  # (labels only)
    kind, label = catalog_rig.motion_labels().get(base.name, ("", base.name))
    span = list(base.face_span) if base.face_span else None
    text = (f"Base motion: {base.name} ({label}, {kind}), {base.frames} frames, face_span {span}. It keeps its length "
            "and all it does: the brief is of what is changed or added over it.")
    if base.graphics:
        text += (" Its graphics: " + ", ".join(f"{g['name']} ({g['anchor']})" for g in base.graphics) +
                 " (a new graphic takes another name).")
    return text


# the chosen parts that are no row of their own (the "Parts to change" line of the brief's request)
_ACCENT_MARKS = ", ".join(f"mark:{u[1]}" for c in motion_brief.CHOICES["accents"].values() for u in c["uses"])
ACCENT_PARTS_TEXT = (f'a chosen mark of the accents ({_ACCENT_MARKS}) is the accents row with that chip, the group '
                     f'"mark" the whole accents row; "graphic" and "graphic:<name>" are new graphics (no row)')


def build_brief_messages(request, base, images, style="reuse", scope=None, previous_brief=None, area=None, mark=None):
    """(the brief's system text, the user's content blocks): the reference images first if any, then the request, the
    brief to change (previous_brief: a draft's brief) if any, the designer's way with new graphics (style), the
    parts the designer chose to change (scope), the area the designer drew (area) and the existing mark the designer
    brought in as a new graphic (mark) in a paragraph each, and a short description of the base motion (_base_head).
    MotionAIError (Korean) for an empty or too long request, a style there is none of, a brief that is no brief, a
    scope, an area or a mark it cannot read or images it cannot send. Without an area and a mark the text is what it
    was before there were any."""
    request = _checked(request, style)
    if previous_brief is not None and not isinstance(previous_brief, dict):
        raise MotionAIError("이어서 고칠 시안을 읽지 못했습니다")
    parts = _scope_parts(scope)
    area_note = _area_paragraph(area, bool(parts))
    mark_note = _mark_paragraph(mark)
    content = image_blocks(images)
    text = f"The designer's request:\n{request}\n\n"
    if previous_brief is not None:
        text += ("The brief to change (change only what the request asks; keep the rest as it is):\n"
                 f"{_dumped(previous_brief)}\n\n")
    text += f"Style: {style} — {STYLE_TEXT[style]}\n\n"
    text += (f"Parts to change: {', '.join(parts)} (the designer's choice: rows of exactly these parts, no others; "
             f"{ACCENT_PARTS_TEXT})" if parts else
             "Parts to change: none chosen (the parts the request needs)") + "\n\n"
    text += area_note + mark_note
    text += _base_head(base) if base is not None else "No base motion: make it from rest."
    text += _images_note(len(content))
    content.append({"type": "text", "text": text})
    return brief_system_text(), content


REFINE_TEXT = ("Refine this plan: keep every item id; rewrite only the items with a comment and what the changed "
               "request needs, and keep the others as they are; answer each comment in its item (say in one of its "
               "details what was changed for it); keep the picked shape of a graphic whose item has no comment. The "
               "designer's fields (removed, comment, revised, picked) are not part of the answer.")


def _plan_base_head(base):
    """The base motion for a plan: its name, label, length and face_span, the parts it moves (motion_plan.base_parts:
    each a layer of the base, an item with base true), what it does (a code motion's line) and its graphics by name."""
    import catalog_rig  # (labels only)
    kind, label = catalog_rig.motion_labels().get(base.name, ("", base.name))
    span = list(base.face_span) if base.face_span else None
    moves = sorted(motion_plan.base_parts(base))
    text = (f"Base motion: {base.name} ({label}, {kind}), {base.frames} frames, face_span {span}. The plan keeps its "
            f"length. It already moves: {', '.join(moves) or 'nothing'}; each of its layers is an item with \"base\" "
            f"true (source text as \"베이스({label}) 그대로입니다.\").")
    if base.name in motion_plan.CODE_MOTIONS:
        text += f" What it does: {_about(_layers()[base.name]['about'])}"
    if base.graphics:
        text += (" Its graphics: " + ", ".join(f"{g['name']} ({g['anchor']})" for g in base.graphics) +
                 " (a new graphic takes another name).")
    return text


def _wire_plan(plan):
    """A cleaned plan with its candidates' shapes in the answer's form (_wire_shape), for the AI to keep or rewrite."""
    out = copy.deepcopy(plan)
    for g in out["graphics"]:
        for c in g["candidates"]:
            for p in c["pieces"]:
                p["shapes"] = [_wire_shape(s) for s in p["shapes"]]
    return out


def build_plan_messages(request, base, images, style="reuse", scope=None, previous_plan=None, area=None, mark=None):
    """(the plan's system text, the user's content blocks): the reference images first if any, then the request,
    the plan to refine (previous_plan: cleaned again here, with the designer's comments, removed items and picks,
    its shapes in the answer's form) with REFINE_TEXT, the designer's way with new graphics (style), the parts the
    designer chose to change (scope), the area the designer drew (area) and the existing mark brought in as a new
    graphic (mark) in a paragraph each, and the base motion with its layers (_plan_base_head). MotionAIError (Korean)
    for an empty or too long request, a style there is none of, a plan, a scope, an area or a mark it cannot read or
    images it cannot send."""
    request = _checked(request, style)
    if previous_plan is not None:
        if not isinstance(previous_plan, dict):
            raise MotionAIError("연출안을 읽지 못했습니다. 연출안을 다시 받아 주세요")
        previous_plan = _cleaned_plan(previous_plan, base)
    parts = _scope_parts(scope)
    area_note = _area_paragraph(area, bool(parts))
    mark_note = _mark_paragraph(mark)
    content = image_blocks(images)
    text = f"The designer's request:\n{request}\n\n"
    if previous_plan is not None:
        text += f"The plan to refine:\n{_dumped(_wire_plan(previous_plan))}\n{REFINE_TEXT}\n\n"
    text += f"Style: {style} — {STYLE_TEXT[style]}\n\n"
    text += (f"Parts to change: {', '.join(parts)} (the designer's choice: items of these parts only, besides the "
             "flow, the new graphics and the marks)" if parts else
             "Parts to change: none chosen (the parts the request needs)") + "\n\n"
    text += area_note + mark_note
    text += _plan_base_head(base) if base is not None else "No base motion: make it from rest."
    text += _images_note(len(content))
    content.append({"type": "text", "text": text})
    return plan_system_text(), content


# ---- asking

def _sdk():
    """The anthropic package, imported only when the API is asked: a .venv made before 모션 만들기 has none until
    ./studio.sh installs it, and the studio must start without it (the other ways of asking need none)."""
    try:
        import anthropic
    except ImportError:
        raise MotionAIError("anthropic 패키지가 없습니다. 스튜디오를 끄고 ./studio.sh로 다시 켜면 설치됩니다 "
                            "(또는 .venv/bin/pip install -r requirements.txt)") from None
    return anthropic


def _client():
    """The API client; the SDK reads ANTHROPIC_API_KEY from the environment (the tests put a client of their own)."""
    return _sdk().Anthropic()


def _http_errors(e):
    """The names of the HTTP library's error classes e is one of (httpx, or httpx2 as the SDK now uses: by name, so
    this does not import the one the SDK may leave)."""
    return {c.__name__ for c in type(e).__mro__ if c.__module__.split(".")[0] in ("httpx", "httpx2")}


def _api_error(e, model):
    """A Korean message of an error of asking the API, with its status only (most specific first). Not only the SDK's
    own errors: once the answer streams, the SDK lets the HTTP library's through as they are (a connection reset, a
    body cut short) and a malformed event raises as a plain RuntimeError or the like."""
    anthropic = _sdk()
    status = getattr(e, "status_code", None)
    if isinstance(e, anthropic.AuthenticationError):
        return "API 키가 맞지 않습니다 (401). 설정에서 키를 확인해 주세요"
    if isinstance(e, anthropic.PermissionDeniedError):
        return "이 API 키로는 이 요청을 할 수 없습니다 (403). 키의 권한을 확인해 주세요"
    if isinstance(e, anthropic.NotFoundError):
        return f"모델 {model}을(를) 찾지 못했습니다 (404). 설정의 모델 이름을 확인해 주세요"
    if isinstance(e, anthropic.RateLimitError):
        return "요청이 많아 잠시 뒤에 다시 해 주세요 (429)"
    if isinstance(e, anthropic.BadRequestError):
        kind = e.body.get("error", {}).get("type") if isinstance(e.body, dict) and \
            isinstance(e.body.get("error"), dict) else None
        return f"Claude API가 요청을 받지 않았습니다 (400{', ' + kind if isinstance(kind, str) else ''})"
    if isinstance(e, anthropic.APIStatusError):
        return f"Claude API 오류입니다 ({status}). 잠시 뒤에 다시 해 주세요"
    if isinstance(e, anthropic.APITimeoutError):
        return "Claude API의 답이 너무 늦어 멈췄습니다. 잠시 뒤에 다시 해 주세요"
    if isinstance(e, anthropic.APIConnectionError):
        return "Claude API에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요"
    http = _http_errors(e)
    if "TimeoutException" in http:
        return "Claude API의 답이 너무 늦어 멈췄습니다. 잠시 뒤에 다시 해 주세요"
    if "TransportError" in http:
        return "답을 받는 중 연결이 끊겼습니다. 다시 만들어 주세요"
    return f"Claude API를 부르지 못했습니다 ({e.__class__.__name__})"


def _edit_of(text):
    try:
        edit = json.loads(text)
    except (TypeError, ValueError):
        edit = None
    if not isinstance(edit, dict):
        raise MotionAIError("Claude의 답을 읽지 못했습니다. 다시 만들어 주세요")
    return edit


def _ask_api(system, content, model, effort, schema=None, max_tokens=None):
    """The API asked (streamed) for an answer of `schema` (a make's: motion_edit.EDIT_SCHEMA) within `max_tokens`
    (a make's: the setting) -> (the answer as a dict, its usage); the usage is on the record all the same when the
    answer is refused or cut. MotionAIError (Korean) otherwise."""
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        raise MotionAIError("API 키가 없습니다. 설정에서 키를 넣어 주세요")
    _sdk()  # (a missing package is said first, as it is: not as one more failure of the call)
    try:
        # (streamed: the request is made on entering, and the answer may break off while it comes in; both raise here)
        with _client().beta.messages.stream(
                model=model, max_tokens=local_settings.max_tokens() if max_tokens is None else max_tokens,
                system=system, messages=[{"role": "user", "content": content}],
                output_config={"format": {"type": "json_schema",
                                          "schema": motion_edit.EDIT_SCHEMA if schema is None else schema},
                               "effort": effort},
                betas=[FALLBACK_BETA], fallbacks="default") as stream:
            r = stream.get_final_message()
    except Exception as e:  # (the SDK's own errors, and what it lets through once the answer streams: _api_error)
        raise MotionAIError(_api_error(e, model)) from None
    u = r.usage
    tokens_in = (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) + \
        (getattr(u, "cache_read_input_tokens", 0) or 0)
    usage = _usage(tokens_in, u.output_tokens or 0, model=model)
    _log_usage("api", model, usage)
    if r.stop_reason == "refusal":
        raise MotionAIError("Claude가 이 요청을 거절했습니다. 요청을 바꿔 다시 해 주세요")
    if r.stop_reason == "max_tokens":
        if max_tokens is not None:  # (a fixed limit, not the setting's)
            raise MotionAIError("답이 너무 길어 중간에 잘렸습니다. 요청을 짧게 하거나 다시 해 주세요")
        raise MotionAIError("답이 너무 길어 중간에 잘렸습니다. 설정에서 「최대 토큰」을 올리거나, 요청을 짧게 하거나, "
                            "다시 만들어 주세요")
    text = next((b.text for b in r.content if getattr(b, "type", None) == "text"), None)
    return _edit_of(text), usage


def _claude_failure(result, stderr, returncode):
    said = f"{(result or {}).get('result') or ''} {stderr or ''}".lower()
    if "login" in said or "logged in" in said or "/login" in said:
        return "이 맥의 Claude Code에 로그인되어 있지 않습니다. 터미널에서 claude를 실행해 로그인해 주세요"
    if result and result.get("subtype") not in (None, "success"):
        return f"Claude Code가 답하지 못했습니다 ({result['subtype']})"
    if result and result.get("stop_reason") == "refusal":
        return "Claude가 이 요청을 거절했습니다. 요청을 바꿔 다시 해 주세요"
    return f"Claude Code가 실패했습니다 (종료 코드 {returncode})"


# what claude -p loads of the user's own, kept out (Claude Code 2.1's flags): --tools "" turns off the built-in tools
# only, so the MCP servers (and their tools) are left out with --strict-mcp-config and no --mcp-config; hooks,
# CLAUDE.md and memory, skills and plugins with --safe-mode; the settings files with --setting-sources ""; the skills'
# and custom commands with --disable-slash-commands. Not --bare: it reads an API key only, never the user's login.
CLAUDE_ISOLATION = ("--tools", "", "--strict-mcp-config", "--safe-mode", "--setting-sources", "",
                    "--disable-slash-commands")


def claude_argv(system, model, effort, imaged, schema=None):
    """The argv of claude -p: no tools and nothing of the user's own (CLAUDE_ISOLATION), the answer's shape forced
    (schema: a make's EDIT_SCHEMA, a brief's BRIEF_SCHEMA), no session kept. With an image the request goes in as
    stream-json (which claude takes only with a stream-json output); else as text on stdin. (--tools takes a list: an
    option, not the prompt, comes after it.)"""
    if imaged:
        argv = ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
    else:
        argv = ["claude", "-p", "--output-format", "json"]
    return argv + ["--json-schema", json.dumps(motion_edit.EDIT_SCHEMA if schema is None else schema),
                   *CLAUDE_ISOLATION, "--system-prompt", system, "--model", model, "--effort", effort,
                   "--no-session-persistence"]


def _ask_claude_code(system, content, model, effort, schema=None):
    """claude -p (claude_argv), the request on stdin; with images, its content blocks go in as a stream-json user
    message (the result is the last line). The answer is of `schema` (a make's: motion_edit.EDIT_SCHEMA). The team's
    key is kept out of its environment: it runs on the user's own Claude Code login."""
    exe = local_settings.claude_path()
    if not exe:
        raise MotionAIError("이 맥에서 claude(Claude Code)를 찾지 못했습니다. 설치하고 로그인한 뒤 다시 해 주세요")
    imaged = any(b["type"] == "image" for b in content)
    if imaged:
        stdin = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
    else:
        stdin = "\n\n".join(b["text"] for b in content)
    argv = claude_argv(system, model, effort, imaged, schema)
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    try:
        done = subprocess.run(argv, executable=exe, input=stdin, capture_output=True, text=True, env=env,
                              cwd=tempfile.gettempdir(), timeout=CLAUDE_TIMEOUT, shell=False)
    except subprocess.TimeoutExpired:
        raise MotionAIError("Claude Code의 답이 너무 늦어 멈췄습니다. 다시 해 주세요") from None
    except OSError as e:
        raise MotionAIError(f"Claude Code를 실행하지 못했습니다 ({e.__class__.__name__})") from None
    result = None
    for line in reversed((done.stdout or "").strip().splitlines()):
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict) and row.get("type") == "result":
            result = row
            break
    if done.returncode != 0 or result is None or result.get("is_error") or result.get("subtype") != "success":
        raise MotionAIError(_claude_failure(result, done.stderr, done.returncode))
    used = result.get("modelUsage") or {}
    if used:
        tokens_in = sum((u.get("inputTokens") or 0) + (u.get("cacheReadInputTokens") or 0) +
                        (u.get("cacheCreationInputTokens") or 0) for u in used.values())
        tokens_out = sum(u.get("outputTokens") or 0 for u in used.values())
    else:
        u = result.get("usage") or {}
        tokens_in = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + \
            (u.get("cache_creation_input_tokens") or 0)
        tokens_out = u.get("output_tokens") or 0
    cost = result.get("total_cost_usd")
    usage = _usage(tokens_in, tokens_out, cost=cost if isinstance(cost, (int, float)) else None, model=model)
    _log_usage("claude-code", model, usage)
    if result.get("stop_reason") == "refusal":
        raise MotionAIError("Claude가 이 요청을 거절했습니다. 요청을 바꿔 다시 해 주세요")
    edit = result.get("structured_output")
    return (edit if isinstance(edit, dict) else _edit_of(result.get("result"))), usage


def _fake(request, base, field="edit"):
    """The `field` ("edit", "brief" or "plan") of the example of the same request, else of the same base, else of the
    first one, among the examples that have it."""
    examples = [e for e in _examples() if field in e]
    by_base = [e for e in examples if e.get("base") == (base.name if base is not None else None)]
    ex = next((e for e in examples if e["request"] == request), None) or (by_base or examples)[0]
    return copy.deepcopy(ex[field])


def ask_brief(request, base, images, style="reuse", scope=None, previous_brief=None, area=None, mark=None):
    """{"brief": the brief as answered (motion_brief.BRIEF_SCHEMA; to be checked with motion_brief.clean_brief),
    "usage", "mode"}: a short call (BRIEF_EFFORT, at most BRIEF_MAX_TOKENS, its own system text) for the plan of the
    request, in the designer's way with new graphics (style), with the parts the designer chose (scope: a list of part
    ids; None or [] for none) written as they are, with the area the designer drew (area: motion_brief.clean_area's
    form; None for none), with the existing mark the designer brought in as a new graphic (mark: a key of
    motion_brief.IMPORTABLE; None for none) and from a draft's brief (previous_brief) if given. The caller seats the
    brief's new graphics in the area (motion_brief.seat_in_area) and sees the mark's graphic is in the brief
    (motion_brief.ensure_mark_in_brief). MotionAIError (Korean) when it cannot ask or the answer is no brief."""
    system, content = build_brief_messages(request, base, images, style, scope, previous_brief, area, mark)
    mode, model = local_settings.mode(), local_settings.model()
    if mode == "fake":
        return {"brief": _fake(request.strip(), base, "brief"), "usage": _usage(0, 0, cost=0.0), "mode": mode}
    if mode == "api":
        brief, usage = _ask_api(system, content, model, BRIEF_EFFORT, motion_brief.BRIEF_SCHEMA, BRIEF_MAX_TOKENS)
    else:
        brief, usage = _ask_claude_code(system, content, model, BRIEF_EFFORT, motion_brief.BRIEF_SCHEMA)
    return {"brief": brief, "usage": usage, "mode": mode}


def ask_plan(request, base, images, style="reuse", scope=None, previous_plan=None, area=None, mark=None):
    """{"plan": the plan as answered (motion_plan.PLAN_SCHEMA; to be checked with motion_plan.clean_plan), "usage",
    "mode"}: a call of its own (PLAN_EFFORT, at most PLAN_MAX_TOKENS, plan_system_text) for the plan of the request,
    in the designer's way with new graphics (style), with the parts the designer chose (scope), the area the designer
    drew (area), the existing mark brought in as a new graphic (mark) and, to refine, the plan as the designer left it
    (previous_plan: its comments, removed items and picks). On the usage record as a make is; claude -p runs as the
    brief's (CLAUDE_ISOLATION). MotionAIError (Korean) when it cannot ask or the answer is no JSON object."""
    system, content = build_plan_messages(request, base, images, style, scope, previous_plan, area, mark)
    mode, model = local_settings.mode(), local_settings.model()
    if mode == "fake":
        return {"plan": _fake(request.strip(), base, "plan"), "usage": _usage(0, 0, cost=0.0), "mode": mode}
    if mode == "api":
        plan, usage = _ask_api(system, content, model, PLAN_EFFORT, motion_plan.PLAN_SCHEMA, PLAN_MAX_TOKENS)
    else:
        plan, usage = _ask_claude_code(system, content, model, PLAN_EFFORT, motion_plan.PLAN_SCHEMA)
    return {"plan": plan, "usage": usage, "mode": mode}


def generate(request, base, images, style="reuse", previous=None, brief=None, scope=None, area=None, mark=None,
             plan=None):
    """{"edit": the edit layer as answered (to be checked with motion_edit.clean_edit), "usage": {"inputTokens",
    "outputTokens", "costUsd"}, "mode"}: the request in the designer's way with new graphics (style, STYLES), from a
    draft's cleaned edit layer (previous) if given, following the brief the designer settled (brief) and changing
    only the parts of the scope (scope, else the brief's parts), the other parts it changes told in the layer's
    "reasons"; with the area the designer drew (area) the new graphics are told to go inside it (the caller brings
    them there: motion_brief.area_brief); with the existing mark the designer brought in as a new graphic (mark: a key
    of motion_brief.IMPORTABLE) told of it (the caller adds its graphic where the answer has none:
    motion_brief.imported_graphic); or following the plan the designer settled (plan, not with a brief: ValueError),
    told with its borrowed layers' tracks and its locked shapes (the caller locks them again: motion_plan.lock_shapes).
    MotionAIError (Korean) when it cannot ask or the answer is no edit layer."""
    system, content = build_messages(request, base, images, style, previous, brief, scope, area, mark, plan)
    mode, model, effort = local_settings.mode(), local_settings.model(), local_settings.effort()
    if mode == "fake":
        return {"edit": _fake(request.strip(), base), "usage": _usage(0, 0, cost=0.0), "mode": mode}
    if mode == "api":
        edit, usage = _ask_api(system, content, model, effort)
    else:
        edit, usage = _ask_claude_code(system, content, model, effort)
    return {"edit": edit, "usage": usage, "mode": mode}
