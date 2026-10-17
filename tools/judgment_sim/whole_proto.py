"""Throwaway: three rows of frames for one short line. A: the chat acting as it is (the gesture: spirals, stars,
body wobble; the face one frozen frame). B: the emotion motion as the motion tab plays it. C: a prototype of
"whole for real": the motion's head, lids, brows, ears and pupils laid over the acting for its span, the mouth left
to the words. usage: whole_proto.py <emotion tag> <text> <motion name> <out.png>"""
import sys, math
sys.path.insert(0, '/Users/joel/Workspace/projects/avatar-studio/pipeline')
import acting, motions, checks
from rig_model import Track, BoneMotion, Motion
from catalog_model import Catalog
from PIL import Image, ImageDraw
import copy

tag, text, mname, out = sys.argv[1:5]
FPS = 30
chat = {"lines": [{"who": "me", "text": f"[{tag}] {text}"}]}
perf = acting.perform(acting.chat_script(chat, "me"))
m = acting._motion(perf, "x", FPS, "human")
line = perf.lines[0]
t0 = line["t0"]
d = getattr(motions, mname)()
on, off = d.face_span
k0 = int(round(t0 * FPS)) - on + 4          # the motion's face comes on as the words start
frames = m.frames
MOUTH = {"mouth", "tongue"}
EASE = 6

def w(k):  # the motion's weight over the acting: in over EASE frames, full between on/off, out over EASE
    j = k - k0
    if j < on - EASE or j > off + EASE: return 0.0
    if j < on: return (j - (on - EASE)) / EASE
    if j > off: return 1 - (j - off) / EASE
    return 1.0

def track_of(fn):
    return Track([(k, fn(k)) for k in range(frames + 1)])

def lerp(a, b, t):
    if isinstance(a, list): return [x + (y - x) * t for x, y in zip(a, b)]
    return a + (b - a) * t

def rest_of(tr, dim):
    return tr.value(0) if tr is not None else ([0.0, 0.0] if dim == 2 else (0.0 if dim == 1 else [100.0, 100.0]))

proto = copy.deepcopy(m)
# bones: head, headitem, ears, pupils-hiding effects already there; add the motion's deltas (rotate/translate additive, scale multiplicative)
for name in ("head", "headitem", "eyes", "pupils", "acc_ear_L", "acc_ear_R"):
    bm = d.bones.get(name)
    if not bm: continue
    was = proto.bones.get(name) or BoneMotion()
    for ch, dim in (("rotate", 1), ("translate", 2), ("scale", 3)):
        dt = getattr(bm, ch)
        if dt is None: continue
        at = getattr(was, ch)
        rest = rest_of(dt, dim)
        def fn(k, at=at, dt=dt, rest=rest, dim=dim, ch=ch):
            base = at.value(k) if at is not None else rest_of(None, dim)
            mv = dt.value(max(0, min(d.frames, k - k0)))
            wk = w(k)
            if ch == "scale":
                return [b * (1 + (x / 100 - 1) * wk) for b, x in zip(base, mv)]
            if dim == 1: return base + (mv - rest) * wk
            return [b + (x - r) * wk for b, x, r in zip(base, mv, rest)]
        setattr(was, ch, track_of(fn))
    proto.bones[name] = was
# morphs: lids, brows, eye_pupil ... everything but the mouth, cross-faded
for part, targets in d.morphs.items():
    if part in MOUTH: continue
    for target, dt in targets.items():
        at = proto.morphs.get(part, {}).get(target)
        def fn(k, at=at, dt=dt):
            base = at.value(k) if at is not None else 0.0
            return lerp(base, dt.value(max(0, min(d.frames, k - k0))), w(k))
        proto.morphs.setdefault(part, {})[target] = track_of(fn)
# opacity the motion sets (pupils hidden under spirals etc.): cross-faded
for name, dt in [(n, t) for n, t in d.opacity.items() if not n.startswith("held") and n != "teeth"]:
    at = proto.opacity.get(name)
    def fn(k, at=at, dt=dt):
        base = at.value(k) if at is not None else dt.value(0)  # (an effect the acting never shows rests as the motion rests it)
        return lerp(base, dt.value(max(0, min(d.frames, k - k0))), w(k))
    proto.opacity[name] = track_of(fn)

sel = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}
cat = Catalog()
BOX = (110, 80, 440, 410)
times = [t0 - 0.2 + 0.35 * i for i in range(9)]
ks = [int(round(t * FPS)) for t in times]
rows = []
for label, mo, fr in (("A 지금 채팅 연기", m, ks), ("B 모션 탭의 모션", d, [max(0, min(d.frames, k - k0)) for k in ks]), ("C 시제품: 모션의 머리·눈·눈썹을 연기 위에", proto, ks)):
    imgs = [Image.fromarray(i).crop(BOX) for i in checks.render(checks._live(cat, sel, mo), fr)]
    rows.append((label, imgs))
cw, ch = rows[0][1][0].size
sheet = Image.new("RGB", (cw * len(ks), (ch + 22) * 3), "white"); dr = ImageDraw.Draw(sheet)
for r, (label, imgs) in enumerate(rows):
    y = r * (ch + 22); dr.text((4, y + 4), label, fill="black")
    for n, (img, t) in enumerate(zip(imgs, times)):
        sheet.paste(img, (n * cw, y + 22)); dr.text((n * cw + 4, y + 22 + 4), f"{t - t0:+.2f}s", fill="red")
sheet.save(out)
print("saved", out, "line", t0, "->", line["t1"], "acted", line["acted"][0]["gesture"], line["acted"][0]["whole"])
