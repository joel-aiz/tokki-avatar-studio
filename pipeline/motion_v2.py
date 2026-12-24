"""파츠 v2 모션 made by words (the 모션 tab with 파츠 v2, docs/parts-v2.md 「말로 모션 만들기」).

The designer writes what they want; Claude answers a motion as data: a length, one of the studio's faces (an emotion
motion's, played as it is) and keys for the channels below; nothing is run. clean_motion holds the answer to what the
rig can show: known channels, values within reach, no turn faster than the motions there are, the rest pose at both
ends; what it changed is said to the designer. The page (tools/pose_rig_lab/page.html, madeMotion) turns the channels
into its own tracks: which way each side turns, how low the body sits for the feet to stay on the floor, when an arm is
drawn over the body.

Kept as user_motions/v2/<name>.json, apart from v1's (user_motions.py reads the top folder alone): neither the tests,
the releases nor the engine reads them. The studio server asks it as a job of the AI's queue (studio_server.run_motion_v2).
"""
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone

import app_paths
import motion_ai
import user_motions

LAYERS = app_paths.ROOT / "catalog" / "motion_layers.json"
FPS = 30
FRAMES = (20, 240)
KEYS_MAX = 80            # of a channel
LABEL_MAX = user_motions.LABEL_MAX
REQUEST_MAX = motion_ai.REQUEST_MAX
TEXT_MAX = 300
NAME = re.compile(r"m2_[0-9a-f]{8}")
TRASH_ID = re.compile(r"m2_[0-9a-f]{8}-\d{8}T\d{12}", re.ASCII)
EFFORT = "medium"
MAX_TOKENS = 20000

# channel -> (lowest, highest, the most it may change a frame, what it is told as). 0 is the rest pose in all of them.
# The ranges are what the page's own motions reach, the speeds what their fastest do
_SIDES = {"L": "the arm or leg on the left of the screen", "R": "the one on the right"}
CHANNELS = {
    "hop": (0, 16, 4, "how far the feet leave the floor, px (a jump: 8 to 14). The body is lowered by itself when the knees bend"),
    "shiftX": (-14, 14, 2, "the whole body moved sideways, px, + to the right of the screen"),
    "lean": (-10, 10, 2, "the whole body turned about the hips, degrees, + to the right"),
    "torso": (-8, 8, 2.5, "the chest turned on the hips, + to the right"),
    "head": (-10, 10, 4.5, "the head tilted, + to the right"),
    "faceTurn": (-0.6, 0.6, 0.12, "the face turned sideways, + to the right (0.3 is a clear look aside)"),
    "facePitch": (-0.6, 0.6, 0.12, "the face turned down (+) or up (-)"),
}
for _s in "LR":
    CHANNELS |= {
        f"arm{_s}": (-10, 80, 20, "the upper arm raised outward from hanging, degrees (80: a little under level)"),
        f"elbow{_s}": (-160, 160, 36, "the forearm turned at the elbow, degrees: + outward and up (90 level outward, 150 the hand by the "
                                      "head), - inward over the body (-90 level across the belly, -140 the hand on the chest)"),
        f"leg{_s}": (-3, 45, 12, "the thigh turned outward, degrees"),
        f"knee{_s}": (0, 60, 14, "the shin turned back inward at the knee, degrees (as much as leg: the shin upright)"),
        f"lift{_s}": (0, 1, 0.25, "the knee lifted to the front, 0 to 1 (marching; one leg at a time)"),
    }


OVER = ("", "L", "R", "LR")  # the forearms drawn over the body while folded in
# the arm poses the converted motions use (tools/pose_rig_lab/studio_motions.py), in these channels
POSES = """hands clasped at the chest: arm 24, elbow -132, both, over LR
hands together low in front: arm 28, elbow -110, both, over LR
arms crossed: armL 6, elbowL -118, armR 2, elbowR -128, over LR
hands up before the chest, shrinking: arm 16, elbow -150, both, over LR
a hand at the chin: arm 0, elbow -160, that side over; the other arm propping it across the belly: arm 8, elbow -100, over
a hand on the chest: arm 8, elbow -122, over
hands on the hips: arm 29, elbow -98, not over
arms up in a V beside the head (hooray): arm 46, elbow 55, both
a hand behind the head: arm 50, elbow 122
a hand up by the shoulder (an idea, a greeting): arm 14, elbow 112
a forearm out, explaining: arm 10, elbow 48
arms hanging heavy: arm -7, elbow -6"""


def faces():
    """{name: (label, frames)}: the faces a motion may wear, the code's motions' (catalog/motion_layers.json)."""
    return {name: (m["label"], m["frames"]) for name, m in json.loads(LAYERS.read_text())["motions"].items()}


def _schema():
    text = {"type": "string"}

    def obj(props):
        return {"type": "object", "additionalProperties": False, "required": list(props), "properties": props}
    key = obj({"f": {"type": "integer"}, "v": {"type": "number"}})
    track = obj({"channel": {"type": "string", "enum": list(CHANNELS)}, "keys": {"type": "array", "items": key}})
    return obj({"label": text, "about": text, "cannot": text, "frames": {"type": "integer"},
                "face": {"type": "string", "enum": ["", *faces()]}, "over": {"type": "string", "enum": list(OVER)},
                "tracks": {"type": "array", "items": track}})


EXAMPLES = """Waving (60 frames, face "wave"): elbowR (0,0)(12,140)(18,120)(24,150)(30,120)(36,150)(42,120)(48,140)(60,0); \
armR (0,0)(12,4)(48,4)(58,0); head (0,0)(12,-4)(48,-4)(60,0); faceTurn (0,0)(14,0.3)(48,0.3)(60,0); lean (0,0)(12,-1.5)(48,-1.5)(60,0); \
legL (0,0)(12,4)(48,4)(60,0); kneeL (0,0)(12,7)(48,7)(60,0).
A squat, twice (80 frames, no face): legL and legR (0,0)(16,30)(24,30)(40,0)(56,30)(64,30)(80,0); kneeL and kneeR the same; \
armL and armR (0,0)(16,20)(24,20)(40,0)(56,20)(64,20)(80,0); elbowL and elbowR (0,0)(16,-120)(24,-120)(40,-20)(56,-120)(64,-120)(80,0); \
facePitch (0,0)(16,0.2)(24,0.2)(40,0)(56,0.2)(64,0.2)(80,0)."""


def system_text():
    lines = "\n".join(f"- {k}: {lo:g} to {hi:g}. {about}" for k, (lo, hi, _, about) in CHANNELS.items())
    about = {n: motion_ai._about(m["about"], 110) for n, m in json.loads(LAYERS.read_text())["motions"].items()}
    wear = "\n".join(f"- {n} ({label}, {frames}): {about[n]}" for n, (label, frames) in faces().items())
    return f"""You make short motions for a 2D avatar, seen from the front, from a Korean designer's words. You answer data \
only: keys of the channels below, at {FPS} frames a second. Between keys the value eases smoothly and holds still at a turning point.

The avatar is a flat drawing: a big head, short arms and legs, rigid pieces turning at the joints. Every channel is 0 in the \
rest pose (standing, arms hanging). L is {_SIDES['L']}, R {_SIDES['R']} of the screen: the designer means the screen's sides too, \
unless they say the avatar's own.

Channels (value range, what it does):
{lines}

The face: "face" plays one of the motions' faces below with its eyes, mouth and effects (tears, hearts, confetti, Zzz...), stretched \
to the motion's length; of what is told of each only the face and the effects are played, not its arms or body. Pick by the look \
of the feeling asked for, not by the name of the act (a proud nod wears a pleased face, not "nod", which has no expression), and \
none whose effects say something else (Zzz is sleep, not effort). "" is a still face. The motion is at least as long as the \
face's frames. You cannot draw anything new, change a mouth or an eye, or move props, hair or clothes.

How the motions here are made:
- Frame 0 and the last frame are the rest pose: every channel's first key is 0 at frame 0, its last 0 at the last frame.
- 60 to 120 frames for one gesture, at most {FRAMES[1]}. In within 8 to 14 frames, hold or repeat, out within 10 to 16.
- One main movement, the rest helping it: the head, the lean and the knees go with the arms a little, a few frames later. \
Small values read well: head 3 to 6, lean 1 to 3, torso 1 to 4. A nod or a shake that is the point of the motion is large: \
facePitch from -0.15 to 0.5, faceTurn -0.45 to 0.45, 10 to 14 frames a beat.
- The feet stay on the floor by themselves. Bend both knees (leg and knee alike) before a hop and after it, 8 to 16 degrees.
- Repeat a beat evenly (6 to 10 frames a swing). Do not shake many parts at once out of step.
- The hands reach the chin at most: nothing goes over the face or above the head, nor behind the back.
- "over": which forearms are drawn over the body while folded in (L, R, LR or ""). Without it a folded arm lies behind the clothes.
- Leave out the channels that do not move.

Arm poses that look right on this rig ("arm", "elbow": the channel of that side). Start from the closest:
{POSES}

The faces, name (label, its frames): how it looks
{wear}

Examples:
{EXAMPLES}

Answer in the schema. "label": a short Korean name (at most 20 characters). "about": one or two plain Korean sentences, what \
moves when, for the designer. "cannot": what was asked that this rig cannot show and what you did instead, one plain Korean \
sentence, or "". """


def _cut(s, limit=TEXT_MAX):
    s = " ".join(str(s or "").split()) if isinstance(s, str) else ""
    return s if len(s) <= limit else s[:limit - 1] + "…"


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def _tracks(raw):
    """[(channel, [(f, v)])] of either form: the answer's list, or the {channel: [[f, v]]} kept."""
    if isinstance(raw, dict):
        raw = [{"channel": k, "keys": [{"f": p[0], "v": p[1]} if isinstance(p, list) and len(p) == 2 else None for p in v]
                if isinstance(v, list) else None} for k, v in raw.items()]
    if not isinstance(raw, list):
        raise ValueError("tracks: 채널마다의 키")
    for t in raw:
        if not isinstance(t, dict) or not isinstance(t.get("keys"), list):
            raise ValueError("tracks: 채널마다의 키")
        keys = t["keys"]
        if not all(isinstance(k, dict) and _number(k.get("f")) and _number(k.get("v")) for k in keys):
            raise ValueError("tracks: 키는 프레임과 값이어야 합니다")
        yield t.get("channel"), [(round(k["f"]), float(k["v"])) for k in keys]


def _slowed(keys, most):
    """The keys with no step between two faster than `most` a frame, both ways: the ends stay at rest."""
    for order in (range(1, len(keys)), range(len(keys) - 2, -1, -1)):
        back = order.step < 0
        for i in order:
            (f, v), (g, w) = keys[i], keys[i + 1 if back else i - 1]
            room = most * abs(f - g)
            keys[i] = (f, max(w - room, min(w + room, v)))
    return keys


def clean_motion(raw):
    """({"label", "about", "cannot", "frames", "face", "tracks": {channel: [[f, v]]}}, [what was changed, Korean]);
    ValueError (Korean) when it is no motion: no object, a channel or a face unknown, nothing that moves."""
    if not isinstance(raw, dict) or not _number(raw.get("frames")):
        raise ValueError("모션 데이터가 아닙니다")
    known, face, fixes = faces(), raw.get("face") or "", []
    if not isinstance(face, str) or (face and face not in known):
        raise ValueError("모르는 얼굴입니다")
    frames = max(FRAMES[0], min(FRAMES[1], round(raw["frames"])))
    if face and frames < known[face][1]:
        frames = known[face][1]
    if frames != round(raw["frames"]):
        fixes.append(f"길이를 {frames}프레임으로 맞춤")
    tracks, cut, slow = {}, [], []
    for channel, keys in _tracks(raw.get("tracks")):
        if not isinstance(channel, str) or channel not in CHANNELS:
            raise ValueError("모르는 채널입니다")
        lo, hi, most, _ = CHANNELS[channel]
        at = {f: max(lo, min(hi, v)) for f, v in keys if 0 <= f <= frames}
        if any(not lo - 1e-9 <= v <= hi + 1e-9 for _, v in keys):
            cut.append(channel)
        at[0] = at[frames] = 0.0
        held = sorted(at.items())
        if len(held) > KEYS_MAX:
            raise ValueError("키가 너무 많습니다")
        slowed = _slowed(list(held), most)
        if any(abs(a[1] - b[1]) > 0.02 * (hi - lo) for a, b in zip(held, slowed)):
            slow.append(channel)
        if any(abs(v) > 1e-6 for _, v in slowed):
            tracks[channel] = [[f, round(v, 3)] for f, v in slowed]
    if not tracks and not face:
        raise ValueError("움직이는 곳이 없습니다")
    if cut:
        fixes.append("움직일 수 있는 범위로 줄임: " + ", ".join(cut))
    if slow:
        fixes.append("너무 빠른 움직임을 늦춤: " + ", ".join(slow))
    return {"label": _cut(raw.get("label"), LABEL_MAX) or "새 모션", "about": _cut(raw.get("about")),
            "cannot": _cut(raw.get("cannot")), "frames": frames, "face": face,
            "over": raw["over"] if raw.get("over") in OVER else "", "tracks": tracks}, fixes


def clean_request(body):
    """POST /api/motion-v2/create {"request", "previous"?: the motion on show, to go on from} checked."""
    if not isinstance(body, dict) or not isinstance(body.get("request"), str) or not body["request"].strip():
        raise ValueError("어떤 모션인지 적어 주세요")
    if len(body["request"]) > REQUEST_MAX:
        raise ValueError(f"요청은 {REQUEST_MAX}자까지 쓸 수 있습니다")
    previous = body.get("previous")
    return {"request": body["request"].strip(), "previous": clean_motion(previous)[0] if previous else None}


def fake_motion(request, previous):
    """The fake connection's answer (tests, no AI): a wave, one turned further when there is one to go on from."""
    up = 100 if previous else 140
    return {"label": "손 흔들기 시안", "about": "오른쪽 팔을 들어 흔듭니다(가짜 연결).", "cannot": "", "frames": 60, "face": "smile",
            "over": "", "tracks": [{"channel": "elbowR", "keys": [{"f": f, "v": v} for f, v in ((0, 0), (12, up), (24, up - 20), (36, up), (48, up), (60, 0))]},
                       {"channel": "head", "keys": [{"f": 0, "v": 0}, {"f": 12, "v": -4}, {"f": 48, "v": -4}, {"f": 60, "v": 0}]}]}


def ask(request, previous=None):
    """{"motion" (as answered: clean_motion it), "usage", "mode"}; motion_ai.MotionAIError (Korean) when it cannot ask."""
    import local_settings
    mode, model = local_settings.mode(), local_settings.model()
    if mode == "fake":
        return {"motion": fake_motion(request, previous), "usage": motion_ai._usage(0, 0, cost=0.0), "mode": mode}
    text = f"The designer asks (Korean):\n{request}"
    if previous:
        text = ("The motion made so far, which the designer has on screen:\n" + json.dumps(previous, ensure_ascii=False) +
                "\n\nChange it as they ask now and answer the whole motion; what they do not mention stays as it is.\n\n" + text)
    content = [{"type": "text", "text": text}]
    ask_ai = motion_ai._ask_api if mode == "api" else motion_ai._ask_claude_code
    more = (MAX_TOKENS,) if mode == "api" else ()
    motion, usage = ask_ai(system_text(), content, model, EFFORT, _schema(), *more)
    return {"motion": motion, "usage": usage, "mode": mode}


# ---------------------------------------------------------------- kept
def folder():
    return user_motions.USER_MOTIONS_DIR / "v2"


def _kept(name):
    """The file of a motion kept (ValueError when the name is none's)."""
    if not isinstance(name, str) or not NAME.fullmatch(name) or not (folder() / f"{name}.json").is_file():
        raise ValueError("그런 모션이 없습니다")
    return folder() / f"{name}.json"


def save(body):
    """POST /api/motion-v2/save {"motion", "label", "request", "name"?}: a motion made, kept under a new name, or over the
    one of `name` (which goes to the trash) -> its record."""
    if not isinstance(body, dict):
        raise ValueError("본문: {motion, label, request}")
    over = _kept(body["name"]) if body.get("name") is not None else None
    motion, _ = clean_motion(body.get("motion"))
    label, request = body.get("label"), body.get("request", "")
    if not isinstance(label, str) or not label.strip() or len(label.strip()) > LABEL_MAX:
        raise ValueError(f"이름은 1~{LABEL_MAX}자로 적어 주세요")
    if not isinstance(request, str) or len(request) > REQUEST_MAX:
        raise ValueError("요청 글이 너무 깁니다")
    record = {**motion, "name": over.stem if over else _new_name(), "label": " ".join(label.split()), "request": request,
              "created": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if over:
        try:
            record["created"] = str(json.loads(over.read_text())["created"])  # (its place in the list stays)
        except (OSError, ValueError, KeyError, TypeError):
            pass
        shutil.copy2(over, _trash_file(over.stem))
    _write(record)
    return record


def _new_name():
    return f"m2_{uuid.uuid4().hex[:8]}"


def _write(record):
    folder().mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder(), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(record, f, ensure_ascii=False, indent=1)
        os.replace(tmp, folder() / f"{record['name']}.json")
    except BaseException:
        os.unlink(tmp)
        raise


def record_of(r, name):
    """The record of a file's JSON (this studio's or a work zip's) held to the rig; ValueError (Korean) when it is none of `name`."""
    if not isinstance(r, dict) or not NAME.fullmatch(name) or r.get("name") != name:
        raise ValueError("파일 이름과 모션 이름이 맞지 않습니다")
    return {**clean_motion(r)[0], "name": name, "request": str(r.get("request", ""))[:REQUEST_MAX], "created": str(r.get("created", ""))[:40]}


def _read(path, name):
    return record_of(json.loads(path.read_text()), name)


def mine(name):
    """My motion of `name`; None when there is none or its file does not read."""
    try:
        return _read(folder() / f"{name}.json", name)
    except (OSError, ValueError, TypeError):
        return None


def take_in(r, name, replace=False):
    """작업 가져오기: a zip's motion kept under its name; with one of that name here, under a new one, or (replace) in its place,
    mine to the trash -> (the name it got, the trash id or None)."""
    record, path, trashed_as = record_of(r, name), folder() / f"{name}.json", None
    if replace:
        trashed_as = _trash_file(name)
        shutil.copy2(path, trashed_as)
    elif path.exists():
        record["name"] = _new_name()
    _write(record)
    return record["name"], trashed_as and trashed_as.stem


def _readable(paths, name_of):
    """(path, record) of each that reads; one that does not is skipped with a line on stderr."""
    for path in paths:
        try:
            yield path, _read(path, name_of(path))
        except (OSError, ValueError, KeyError, TypeError) as e:
            print(f"[motion_v2] {path.name}을(를) 건너뜁니다: {e}", file=sys.stderr, flush=True)


def saved():
    """GET /api/motion-v2: the records kept, the oldest first."""
    return sorted((r for _, r in _readable(folder().glob("m2_*.json"), lambda p: p.stem)), key=lambda r: (r["created"], r["name"]))


# ---------------------------------------------------------------- the trash: user_motions/v2/.trash/<name>-<UTC time>.json
def _trash_file(name):
    (folder() / ".trash").mkdir(parents=True, exist_ok=True)
    return folder() / ".trash" / f"{name}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f')}.json"


def _trashed(trash_id):
    path = folder() / ".trash" / f"{trash_id}.json"
    if not isinstance(trash_id, str) or not TRASH_ID.fullmatch(trash_id) or not path.is_file():
        raise ValueError("휴지통에 그런 모션이 없습니다")
    return path


def trashed():
    """GET /api/motion-v2/trash: [{"id", "label", "trashed": when (UTC)}], the newest first."""
    out = [{"id": p.stem, "label": r["label"], "trashed": datetime.strptime(p.stem[12:], "%Y%m%dT%H%M%S%f").replace(tzinfo=timezone.utc).isoformat(timespec="seconds")}
           for p, r in _readable((p for p in (folder() / ".trash").glob("m2_*.json") if TRASH_ID.fullmatch(p.stem)), lambda p: p.stem[:11])]
    return sorted(out, key=lambda t: t["id"][12:], reverse=True)


def trash(body):
    """POST /api/motion-v2/trash {"do": "trash", "name"} | {"do": "restore" | "purge", "id"}: a kept motion put in the
    trash, one in it put back (under a new name when its own is taken: an older one saved over), or gone for good
    -> {"motions": saved(), "trash": trashed()}."""
    do = body.get("do") if isinstance(body, dict) else None
    if do == "trash":
        path = _kept(body.get("name"))
        os.replace(path, _trash_file(path.stem))
    elif do == "restore":
        path = _trashed(body.get("id"))
        record = _read(path, path.stem[:11])
        if (folder() / f"{record['name']}.json").exists():
            record["name"] = _new_name()
        _write(record)
        path.unlink()
    elif do == "purge":
        _trashed(body.get("id")).unlink()
    else:
        raise ValueError("do: trash, restore, purge 중 하나")
    return {"motions": saved(), "trash": trashed()}
