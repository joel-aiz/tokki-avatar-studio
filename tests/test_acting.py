"""The actor (pipeline/acting.py): a script -> face channel curves."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

import acting
import auto_rig
import catalog_rig
import expressions
import face_channels as fc
from catalog_model import Catalog
from generated import BROW_BROWN, EXPR_BROWS, ROOT, first_fill

SAMPLES = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "acting_samples.json").read_text())["samples"]


def test_the_samples_show_every_emotion():
    """Each emotion has a sample to look at it in the 액팅 tab (catalog/acting_samples.json)."""
    shown = {b.emotion for s in SAMPLES for b in acting.perform(s).beats if b.speaker == "bot"}
    assert shown == set(acting.LABELS), set(acting.LABELS) - shown


LINES = ["오늘 있었던 일을 천천히 이야기해 줄게. 아침에 일어나서 밥을 먹고 학교에 갔어. 그리고 친구를 만났어.",
         "어제는 비가 많이 왔어. 우산을 안 가져가서 옷이 다 젖었지 뭐야. 집에 와서 따뜻한 차를 마셨어.",
         "주말에 공원에 갔는데 사람이 정말 많더라. 강아지도 많았고 꽃도 활짝 피어 있었어. 다음에 같이 가자."]


class _Many:
    """Several performances of one feeling (different words), for rates that don't hang on one roll."""

    def __init__(self, name):
        self.perfs = [acting.perform({"lines": [{"speaker": "bot", "text": f"[{acting.LABELS[name]}] {line}"}]})
                      for line in LINES]
        self.duration = sum(p.duration for p in self.perfs)
        self.beats = [b for p in self.perfs for b in p.beats]


def _one_feeling(name):
    return _Many(name)


def _blinks(many):
    return sum(1 for p in many.perfs for t, v in p.layers["blink"].keys["blink"] if v == 1.0)


def _darts(many):
    return sum(len(p.layers["saccade"].keys["gaze_x"]) / 2 for p in many.perfs)


def test_each_feeling_moves_in_its_own_rhythm():
    """A feeling shows in how the eyes, the head and the voice move, not only in the face it wears."""
    sad, joy, angry, fear, shy = (_one_feeling(n) for n in ("sad", "joy", "angry", "fear", "shy"))
    speaking = lambda p: sum(b.end - b.start for b in p.beats)
    assert speaking(sad) > 1.15 * speaking(joy)  # a sad voice is slower
    rate = lambda p: _blinks(p) / p.duration
    assert rate(angry) < rate(joy) < rate(fear)  # a glare barely blinks, fear blinks fast
    assert _darts(fear) / fear.duration > 1.5 * _darts(angry) / angry.duration  # scared eyes dart about
    down = lambda m: max(p.layers["gaze"].value("gaze_y", k / 30) for p in m.perfs for k in range(int(p.duration * 30)))
    assert down(sad) > 0.3 and down(shy) > 0.3  # they look down, away from the listener
    mouth = lambda m: max(sum(p.layers["mouth"].value(ch, k / 30) for ch in acting.MOUTH_CHANNELS)
                          for p in m.perfs for k in range(int(p.duration * 30)))
    assert mouth(sad) < mouth(joy)  # a sad voice barely opens the mouth


def test_a_new_feeling_comes_on_with_a_blink_and_the_head():
    """The eyes, the mouth and the head change together: a blink and a small settle of the head as a new
    feeling comes on."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[기쁨] 좋아!"},
                                     {"speaker": "bot", "text": "[슬픔] 그런데 조금 슬퍼."}]})
    sad = perf.beats[1]
    near = [k / 30 for k in range(int(perf.duration * 30)) if perf.pose(k / 30).get("blink", 0) > 0.9]
    assert any(sad.start - acting.EASE_IN - acting.LEAD - 0.3 < t < sad.start + 0.2 for t in near), near


def test_a_strong_feeling_pops_its_mark_once_a_line():
    """The feeling's comic mark (as its emotion motion shows it) pops up as it comes on strongly, once a
    line, and goes away again; a mild feeling has none."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[화남] 진짜 화나! 정말 화가 나!"}]})
    assert [n for _, n in perf.marks] == ["anger"]
    shown = [b.get(acting.OPACITY, {}).get("anger", 0) for b in perf.bodies()]
    pops = sum(1 for a, b in zip(shown, shown[1:]) if a == 0 < b)
    assert pops == 1 and shown[-1] == 0  # once, and gone
    mild = acting.perform({"lines": [{"speaker": "bot", "text": "[화남 0.4] 그만 좀 해."}]})
    assert not mild.marks


def test_a_mark_pops_on_the_word_that_says_the_feeling():
    """A sentence's point: the word that says the feeling it wears. The mark pops on that word (not as the sentence
    starts), from a mild feeling too, and while the feeling is held; a word of another feeling is no point."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[걱정 0.4] 내일 발표가 조금 걱정돼."}]})
    (at, name), = perf.marks
    said = perf.beats[0]
    assert name == "sweat" and said.start + 0.5 < at < said.end
    held = acting.perform({"lines": [{"speaker": "bot", "text": "[화남:0.5] 그만해."}, {"speaker": "bot", "text": "[화남:0.5] 진짜 짜증나."}]})
    assert [n for _, n in held.marks] == ["anger"] and held.marks[0][0] > held.beats[1].start
    assert not acting.perform({"lines": [{"speaker": "bot", "text": "[잔잔함 0.4] 걱정 마."}]}).marks
    assert [n for _, n in acting.perform({"lines": [{"speaker": "bot", "text": "[두려움:0.7] 혼자 가기 무서워."}]}).marks] == ["gloom"]


def test_a_mark_plays_as_its_motion_plays_it():
    """The sulky sigh's puff blows away as in the sulky motion (it stayed stuck over the mouth), once the
    line is said, and the next words wait for it."""
    import motions as motion_defs
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[시무룩] 흥, 몰라. 됐어."},
                                     {"speaker": "bot", "text": "[잔잔함] 알았어."}]})
    (start, name), = perf.marks
    assert name == "sigh" and start >= perf.beats[1].end  # after the whole line
    assert perf.beats[2].start > start + 0.3
    bodies = perf.bodies()
    moved = [b["sigh"][0] for b in bodies if b.get(acting.OPACITY, {}).get("sigh", 0) > 0]
    sulky = motion_defs.sulky()
    last = max(f for f in range(sulky.frames + 1) if float(sulky.opacity["sigh"].value(f)) > 0)
    assert moved[-1] == pytest.approx(list(sulky.bones["sigh"].translate.value(last)), abs=0.01)  # it travels
    assert abs(moved[-1][0] - moved[0][0]) + abs(moved[-1][1] - moved[0][1]) > 5


def test_a_mild_feeling_wears_a_milder_face():
    """A little joy is a calm smile, a little anger sulks: not the strong face faded (LADDER)."""
    low, high = acting.ladder({"joy": 1.0}, 0.3), acting.ladder({"joy": 1.0}, 0.9)
    assert low.get("calm", 0) > 0.25 and low.get("joy", 0) < 0.01
    assert high.get("joy", 0) == pytest.approx(0.9) and not high.get("calm")
    mid = acting.ladder({"angry": 1.0}, 0.55)
    assert mid["angry"] > 0 and mid["sulky"] > 0 and mid["angry"] + mid["sulky"] == pytest.approx(0.55)


def test_gestures_come_from_the_motions_once_a_line_and_never_overlap():
    """A greeting waves, a strong surprise throws the arms up, [깡충] hops: the motions' own arm and body
    tracks, one a line, one after another (each starts and ends at rest, so they join the acting)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "안녕! 반가워!"},
                                     {"speaker": "bot", "text": "[놀람] 헉, 진짜?!"},
                                     {"speaker": "bot", "text": "[기쁨] 신나! [깡충] 야호!"}]})
    names = [n for _, n in perf.gestures]
    assert names[0] == "wave" and len(names) == len(set(range(len(names))))
    ends = [(s, s + expressions.motion(n).frames / acting.FPS) for s, n in perf.gestures]
    assert all(b[0] >= a[1] for a, b in zip(ends, ends[1:]))  # never two at once
    bodies = perf.bodies()
    rest = lambda b: all(abs(x) < 1e-6 for x in b[0]) and abs(b[1]) < 1e-6 and \
        all(abs(x - 100) < 0.05 for x in b[2])
    for k in (0, len(bodies) - 1):  # at rest at both ends: the acting joins any other motion
        assert all(rest(b) for b in bodies[k].values()), bodies[k]
    arm = [b.get("forearm_R", ([0, 0], 0.0, [100, 100]))[1] for b in bodies]
    assert max(abs(a) for a in arm) > 30  # the wave's forearm comes up
    # and is down at the gesture's ends (but for the breath's swing, motions.breath_arms): it joins what comes
    # before and after
    import motions
    breath = motions.BREATH_ARMS[1] * max(b.breath_depth for b in acting.BEHAVIORS.values()) / motions.BREATH_REF
    for s, e in ends:
        for k in (int(round(s * acting.FPS)), min(int(round(e * acting.FPS)), len(arm) - 1)):
            assert abs(arm[k]) < 1.0 + breath, (s, e, arm[k])


def test_a_special_item_gestures_its_own_way():
    """A tub or animal type has no arms to wave: its version of the motion (motion_types), arms stripped."""
    motion, perf = acting.performance_motion({"lines": [{"speaker": "bot", "text": "[놀람] 헉, 진짜?!"}]},
                                             motion_type="tub")
    assert perf.gestures and not [b for b in motion.bones if b.startswith(("forearm", "upperarm"))]


def test_a_hand_to_the_chin_is_drawn_in_front_of_the_body(item_rigs):
    """The arms are drawn behind the body: the thinking hand, brought up to the chin, went behind it. The body and
    each outfit carry a copy of their screen-right arm pieces (the body's but the arm's root), skinned alike,
    shown by one track (arm_front_R) only while the arm is up, over the face and hair in the studio's stack but
    under hats, hoods, glasses and the face's expression (an octopus hat's legs over the shoulders went behind the
    arm the moment its copies showed); the forearms' over all the upper arms'. The acting's gesture shows it too."""
    import re
    import auto_rig
    _, rig, _, owned = item_rigs("top", "top002")
    bands = Catalog().bands
    copies = [p for p in rig.parts if any(p["name"].endswith((mark, mark + auto_rig.ARM_FRONT_FORE))
                                          for mark in auto_rig.ARM_FRONTS.values())]
    assert {auto_rig.arm_front_side(p["name"]) for p in copies} == {"R", "L"}  # the screen-left arm has its own
    for p in copies:
        side = auto_rig.arm_front_side(p["name"])
        assert rig.opacity_alias[p["name"]] == auto_rig.ARM_FRONT_TRACKS[side][0]
        name = p["name"].split(auto_rig.ARM_FRONTS[side])[0]
        fore = p["name"].endswith(auto_rig.ARM_FRONT_FORE)
        assert rig.skins[p["name"]] is rig.skins[name] and p["hidden"]
        if p["name"] in owned:
            assert owned[p["name"]][1] == catalog_rig.arm_front_band(owned[name][1], int(fore), side)
            assert max(bands["face"], bands["front_hair"]) < owned[p["name"]][1] < min(
                bands["hood"], bands["hat"], bands["faceexpression"], bands["faceitem"])
            other = p["name"].replace(auto_rig.ARM_FRONT_L, auto_rig.ARM_FRONT)
            if side == "L" and other in owned:  # under the right arm's of its tier (joint_rules.ORDER)
                assert owned[p["name"]][1] < owned[other][1]
    ups = [owned[p["name"]][1] for p in copies if p["name"] in owned and not p["name"].endswith(auto_rig.ARM_FRONT_FORE)]
    fores = [owned[p["name"]][1] for p in copies if p["name"] in owned and p["name"].endswith(auto_rig.ARM_FRONT_FORE)]
    assert ups and fores and max(ups) < min(fores)
    assert catalog_rig.arm_front_band(bands["front_bddeco"], 0) < catalog_rig.arm_front_band(bands["body"], 1)
    assert catalog_rig.arm_front_band(bands["front_bddeco"], 2) < bands["hood"]
    body = next(p for p in copies if p["name"] == auto_rig.BODY_PART + auto_rig.ARM_FRONT)
    ds = re.findall(r' d="([^"]+)"', (Path(ROOT) / body["svg"]).read_text())
    ys = [float(y) for d in ds for y in re.findall(r"-?[\d.]+ (-?[\d.]+)", d)]
    # the skin but the arm's root (it stays behind the outfit's armhole): from ARM_FRONT_SKIN_FROM down the upper arm
    elbow = rig.geometry["arms"]["R"]["elbow"][1] - body["y"]
    shoulder = rig.geometry["arms"]["R"]["shoulder"][1] - body["y"]
    start = shoulder + auto_rig.ARM_FRONT_SKIN_FROM * (elbow - shoulder)
    assert ys and start - 3 < min(ys) < elbow  # the upper arm (below its root) is in front: a sleeveless one too
    think = expressions.motion("think")
    assert float(think.opacity[auto_rig.ARM_FRONT_TRACK].value(45)) == 100
    assert float(think.opacity[auto_rig.ARM_FRONT_TRACK].value(0)) == 0 == float(
        think.opacity[auto_rig.ARM_FRONT_TRACK].value(think.frames))
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[턱괴기] 음, 어떻게 하지?"}]})
    assert [n for _, n in perf.gestures] == ["think"]
    start = perf.gestures[0][0]
    shown = perf.bodies()[int((start + 1.5) * acting.FPS)].get(acting.OPACITY, {})
    assert shown.get(auto_rig.ARM_FRONT_TRACK) == 100


def test_the_arm_in_front_is_outlined_once_it_moves(item_rigs):
    """Over a top of the sleeve's color the arm in front showed no shape: each copy has an outline in the outfits'
    own line (black, see-through), drawn behind it (over it, the upper arm's outline showed through the folded
    forearm), shown once the hand has left its place, gone before it is back (a line popping up around the still
    arm). A sleeveless top's edge over the arm is on the arm only till then (a sliver of it rode on the skin)."""
    import auto_rig
    _, rig, _, owned = item_rigs("top", "top029")
    names = [p["name"] for p in rig.parts]
    lines = [n for n in names if n.endswith(auto_rig.ARM_FRONT_LINE)]
    assert auto_rig.BODY_PART + auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_LINE in lines
    for n in lines:
        copy = n[: -len(auto_rig.ARM_FRONT_LINE)]
        assert rig.opacity_alias[n] == auto_rig.ARM_FRONT_TRACKS[auto_rig.arm_front_side(n)][1] and \
            rig.skins[n] is rig.skins[copy]
        assert names.index(n) == names.index(copy) + 1  # right behind its copy
        svg = (Path(ROOT) / next(p for p in rig.parts if p["name"] == n)["svg"]).read_text()
        assert 'fill="black"' in svg and f'fill-opacity="{auto_rig.ARM_FRONT_LINE_ALPHA}"' in svg
        if copy in owned:
            assert owned[n][1] == owned[copy][1]
    edges = [n for n in names if n.endswith(auto_rig.ARM_FRONT_EDGE)]
    assert edges and all(rig.opacity_alias[n] == auto_rig.ARM_FRONT_TRACKS[auto_rig.arm_front_side(n)][2] for n in edges)
    think = expressions.motion("think")
    line, edge, copy = (think.opacity[t] for t in (auto_rig.ARM_FRONT_LINE_TRACK, auto_rig.ARM_FRONT_EDGE_TRACK,
                                                   auto_rig.ARM_FRONT_TRACK))
    for f in range(think.frames + 1):
        up = float(line.value(f)) == 100
        assert float(edge.value(f)) == (0 if up or float(copy.value(f)) == 0 else 100), f
        assert not up or float(copy.value(f)) == 100
    rest = [f for f in range(think.frames + 1) if float(line.value(f)) == 0]
    assert 1 in rest and 2 in rest and think.frames - 2 in rest and 45 not in rest


def test_the_folded_forearm_covers_the_upper_arms_lines(item_rigs):
    """A copy in one layer drew its lines after its fills: the upper arm's seam line showed over the forearm
    folded up in front of it (the arm looked folded backwards); and a short sleeve's copy covered the skin forearm.
    The copies are cut at the elbow, the forearms' halves drawn over all the upper arms'."""
    import re
    import numpy as np
    import auto_rig
    _, rig, _, owned = item_rigs("setup", "setup033")
    arm = rig.geometry["arms"]["R"]
    s, e = np.asarray(arm["shoulder"], float), np.asarray(arm["elbow"], float)
    along = (e - s) / np.linalg.norm(e - s)
    for suffix, past in ((auto_rig.ARM_FRONT, False), (auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_FORE, True)):
        copy = next(p for p in rig.parts if p["name"] == "setup" + suffix)
        ds = re.findall(r' d="([^"]+)"', (Path(ROOT) / copy["svg"]).read_text())
        assert ds
        for d in ds:
            pts = np.array([[float(x), float(y)] for x, y in re.findall(r"(-?[\d.]+) (-?[\d.]+)", d)])
            pts += (copy["x"], copy["y"])
            # (an opaque forearm piece reaches ELBOW_OVERLAP back over the upper arm's: no hairline between them)
            assert (np.median((pts - e) @ along) > -(auto_rig.ELBOW_OVERLAP + 0.5) * past) == past, suffix
    names = [p["name"] for p in rig.parts]
    fore = [names.index(n) for n in names if n.endswith(auto_rig.ARM_FRONT_FORE)]
    upper = [names.index(n) for n in names if n.endswith(tuple(auto_rig.ARM_FRONTS.values()))]
    assert max(fore) < min(upper)  # front to back: every forearm's in front (either arm's)
    assert owned["setup" + auto_rig.ARM_FRONT + auto_rig.ARM_FRONT_FORE][1] > \
        owned.get("body" + auto_rig.ARM_FRONT, ("", 0))[1]


def test_a_part_over_the_arm_at_rest_stays_over_it_at_rest(item_rigs):
    """Another item's part over the arm at rest, riding neither arm (a bag's strap across the body; a barbell held
    in both hands was one before it went while the hands gesture): the copies went over it the moment they showed.
    Its piece over the arm is copied in place, over the copies, shown only while the arm is at rest (the edge's
    track)."""
    import auto_rig
    _, rig, _, owned = item_rigs("bditem", "backitem006")
    covers = [p for p in rig.parts if p["name"].endswith(auto_rig.ARM_FRONT_COVER)]
    assert covers
    for p in covers:
        assert rig.opacity_alias[p["name"]] == auto_rig.ARM_FRONT_TRACKS[auto_rig.arm_front_side(p["name"])][2] and \
            p["name"] not in rig.skins
        if p["name"] in owned:
            assert owned[p["name"]][1] >= catalog_rig.ARM_FRONT_BANDS[2]


@pytest.mark.parametrize("item, track", [("item013", "held_LR"), ("item021", "held_R"), ("Item031", "held_R"),
                                         ("Item032", "held_LR"), ("item019", None), ("item002", None), ("item005", "held_L"),
                                         ("item023", "held_L"), ("item016", "held_all")])
def test_what_the_hand_holds_goes_while_the_hands_gesture(item_rigs, item, track):
    """An item held in the screen-right hand (covering little of it: a barbell, a bat, a hugged doll, a honey
    dipper) goes, all of it, while the hands gesture and is back at rest (carried to the chin a bat crossed the
    face, a doll tore apart); held in both hands it goes while either arm moves; held in the screen-left hand alone
    (a wand) while the left arm moves, not while the right one does; a box carried in both arms over the body
    (catalog/fixes.json heldWhole: one piece, not cut at the arms like an outfit) while an arm or a leg moves. A glove
    (covering the hand) stays."""
    import motions as motion_defs
    _, rig, _, owned = item_rigs("bddeco", item)
    mine = [p["name"] for p in rig.parts if p["name"] in owned and not p.get("armFront")]
    assert mine and {rig.opacity_alias.get(n) for n in mine} == {track}
    if track:
        assert not [p for p in rig.parts if p.get("armFront") and p["name"].split("~")[0] in mine]  # no copies
        think, wave, idle = motion_defs.think(), motion_defs.wave(), motion_defs.idle()
        if track == motion_defs.HELD_L:  # the left arm's motions; the right arm's leave it
            assert track not in think.opacity and track not in wave.opacity
            for m in (motion_defs.celebrate(), motion_defs.hop()):
                seen = [float(m.opacity[track].value(f)) for f in range(m.frames + 1)]
                assert seen[0] == seen[-1] == 100 and min(seen) == 0
            return
        for m in (think, wave):
            seen = [float(m.opacity[track].value(f)) for f in range(m.frames + 1)]
            assert seen[0] == seen[-1] == 100 and min(seen) == 0
            assert all(abs(b - a) <= 100 / motion_defs.HELD_FADE + 1e-6 for a, b in zip(seen, seen[1:]))  # faded
        assert track not in idle.opacity  # (the idle sway is no gesture)
        perf = acting.perform({"lines": [{"speaker": "bot", "text": "[턱괴기] 음, 어떻게 하지?"}]})
        frame = int((perf.gestures[0][0] + 1.5) * acting.FPS)
        assert perf.bodies()[frame][acting.OPACITY][track] == 0


def test_a_glove_stays_over_the_rest_only_pieces(item_rigs):
    """What the hand holds whole (a glove) is drawn over every copy and the rest-only pieces: at rest it covered a
    sweater's seam line, and the sweater's rest-only edge came over it as the copies showed."""
    import auto_rig
    _, rig, _, owned = item_rigs("bddeco", "item019")
    held = [p["name"] for p in rig.parts if p.get("armHeld")]
    # (the screen-left hand's a little under the right's: catalog_rig.ARM_FRONT_LEFT_UNDER)
    assert held and all(owned[n][1] >= catalog_rig.ARM_FRONT_BANDS[3] - catalog_rig.ARM_FRONT_LEFT_UNDER
                        for n in held if n in owned)
    bands = Catalog().bands
    at_rest = max(catalog_rig.arm_front_band(bands[k], 2) for k in ("top", "setup", "front_bddeco", "front_bditem"))
    assert at_rest < min(owned[n][1] for n in held if n in owned)
    assert at_rest < catalog_rig.ARM_FRONT_BANDS[3] < bands["hood"]
    assert all(n.endswith(auto_rig.ARM_FRONT_FORE) for n in held)


def test_a_laugh_bounces_the_body_in_over_frames_not_at_once():
    """The body squashes with each burst of a laugh, easing in over a few frames: at the mouth's quick attack it
    reached the squash in a frame and a half (the studio's 점검 found the whole body jumping)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[웃음] 하하하 너무 웃겨!"}]})
    # (the bursts' share of the body's height: the breath and the lean move it too, slowly)
    squash = [-acting.LAUGH_BOUNCE[1] * perf.layers["body"].value("bounce", k / acting.FPS)
              for k in range(len(perf.bodies()))]
    steps = [abs(b - a) for a, b in zip(squash, squash[1:])]
    assert max(squash) > 0.8
    # no frame changes much more than the frames either side of it (pipeline/checks.py JUMP_NEXT)
    assert all(s <= 3 * max(steps[k - 1], steps[k + 1]) + 0.05 for k, s in enumerate(steps[1:-1], 1))


def test_the_body_breathes_and_leans_with_the_feeling():
    """Quick breaths when scared, slow deep ones when sad; toward the listener when curious, away in fear."""
    def root(name):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": f"[{acting.LABELS[name]}] {LINES[0]}"}]})
        return [b["root"][2] for b in perf.bodies()]
    fear, sad, curious = root("fear"), root("sad"), root("curious")
    mid = lambda r: r[len(r) // 2]
    assert mid(curious)[0] > 100.3 and mid(fear)[0] < 99.7  # the lean: bigger toward, smaller away
    peaks = lambda r: sum(1 for a, b, c in zip(r, r[1:], r[2:]) if b[1] - b[0] > a[1] - a[0] and b[1] - b[0] >= c[1] - c[0])
    assert peaks(fear) / len(fear) > 1.5 * peaks(sad) / len(sad)  # breathing quicker


def test_smiling_eyes_narrow_from_below_not_squashed(item_rigs):
    """A smile's narrow eyes are the cheeks pushing the lower lids up (a crescent), not the eyes squashed
    flat (it looked broken); only past half do they turn into "^ ^"."""
    c = fc.controls({"eye_smile": 0.25})
    assert c.morphs["lower_lids"]["smile"] == pytest.approx(0.5) and c.opacity["lower_lids"] == 100
    assert c.bones.get("eyes", {"scale": [100.0, 100.0]})["scale"] == [100.0, 100.0]
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    assert "smile" in rig.morph_targets["lower_lids"]
    names = [p["name"] for p in rig.parts]
    assert names.index("lids") < names.index("lower_lids") < names.index("eye_pupil")  # under the lids, over the pupils


def test_fun_to_come_is_joy_not_laughter_and_no_mark_is_a_star():
    assert max(*[acting.classify("오늘은 내가 재밌는 얘기 해줄게!")[0].items()], key=lambda kv: kv[1])[0] == "joy"
    assert "sparkle" not in acting.MARKS.values()  # a star beside the head reads as a sticker, not a feeling


def test_the_face_peaks_on_the_stressed_word():
    """"진짜", "정말", "너무"...: the feeling's face goes a little over on the word, then settles back: in the eyes,
    the brows, the cheeks and the head; the mouth, saying the word, as it was (EMPHASIS_ON)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[기쁨] 오늘 정말 좋았어."}]})
    beat = perf.beats[0]
    joy = lambda t, region: perf.pose(t).get(f"{fc.EXPR}joy@{region}", 0.0)
    word = beat.start + 3 * acting.SYLLABLE / acting.behavior({"joy": 1.0}, 0.75).speed  # "오늘 " then "정"
    assert max(joy(word + k * 0.02, "eyes") for k in range(12)) > joy(beat.end, "eyes") + 0.15
    assert max(joy(word + k * 0.02, "mouth") for k in range(12)) < joy(beat.end, "mouth") + 0.05


def test_a_strong_joy_comes_on_through_a_beat_of_surprise():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[기쁨 0.95] 우와, 너무 좋아!"}]})
    beat = perf.beats[0]
    eyes = fc.EXPR + "surprise@eyes"  # (region by region, as a feeling comes over the face)
    before = [perf.pose(beat.start - 0.9 + k * 0.03).get(eyes, 0.0) for k in range(20)]
    assert max(before) > 0.4 and perf.pose(beat.end).get(eyes, 0.0) < 0.05
    calm = acting.perform({"lines": [{"speaker": "bot", "text": "[기쁨 0.5] 좋아."}]})
    assert all(p.get(eyes, 0.0) < 0.01 for p in calm.poses())


def test_a_streamed_answer_is_said_as_its_sentences_come_in():
    """{"stream": {"cps": n}}: a sentence is said once all of it has come in (never before), the mouth shut
    while waiting, and the sentences already said are the same whatever comes after them."""
    lines = [{"speaker": "user", "text": "안녕!"}, {"speaker": "bot", "text": "반가워! 오늘은 날씨가 정말 좋다. 산책 갈래?"}]
    slow = acting.perform({"lines": lines, "stream": {"cps": 4}})
    line = slow.lines[-1]
    assert line["cps"] == 4 and line["text"].startswith("반가워!")
    for b in (b for b in slow.beats if b.speaker == "bot"):
        end = line["text"].index(b.text) + len(b.text)
        assert b.start >= line["t0"] + end / 4 - 0.01, (b.text, b.start)
    gaps = [(a.end + 0.2, b.start - 0.2) for a, b in zip(slow.beats[1:], slow.beats[2:]) if b.start - a.end > 0.6]
    assert gaps  # it waited for the words
    for a, b in gaps:
        assert all(sum(slow.layers["mouth"].value(ch, a + k * (b - a) / 10) for ch in acting.MOUTH_CHANNELS) < 0.05
                   for k in range(11))
    fast = acting.perform({"lines": lines, "stream": {"cps": 1000}})
    plain = acting.perform({"lines": lines})
    assert [round(b.start - plain.beats[1].start, 1) for b in plain.beats[1:]] == \
        [round(b.start - fast.beats[1].start, 1) for b in fast.beats[1:]]  # arriving at once: as if not streamed


def test_what_comes_later_never_changes_what_was_acted():
    """A streamed answer grows as it comes in: acting the first sentences, then again with one more,
    plays the same up to shortly before the new one (seeds by line and in time order, settling on its
    own clock)."""
    head = [{"speaker": "user", "text": "오늘 뭐 했어?"}, {"speaker": "bot", "text": "[기쁨] 공원에 갔어. 날씨가 좋더라."}]
    more = head + [{"speaker": "bot", "text": "[슬픔] 그런데 넘어졌어."}]
    a, b = acting.perform({"lines": head}), acting.perform({"lines": more})
    cut = b.beats[-1].start - acting.LEAD - acting.EASE_IN - 0.5
    for k in range(int(cut * acting.FPS)):
        pa, pb = a.pose(k / acting.FPS), b.pose(k / acting.FPS)
        for ch in set(pa) | set(pb):
            assert abs(pa.get(ch, 0) - pb.get(ch, 0)) < 1e-6, (k / acting.FPS, ch)


VOICED_LINE = "반가워! 오늘 날씨 좋다."


def test_a_voice_times_the_words_and_the_mouth():
    """A TTS's word timings: each sentence is said when its words are, each word's syllables in its time."""
    words = [{"start": 0.0, "end": 0.5}, {"start": 1.0, "end": 1.3}, {"start": 1.35, "end": 1.7},
             {"start": 1.75, "end": 2.2}]
    perf = acting.perform({"lines": [{"speaker": "bot", "text": VOICED_LINE, "voice": {"words": words}}]})
    t0 = perf.lines[0]["voice_t0"]
    first, second = perf.beats
    assert first.start == pytest.approx(t0) and first.end == pytest.approx(t0 + 0.5)
    assert second.start == pytest.approx(t0 + 1.0) and second.end == pytest.approx(t0 + 2.2)
    mouth = lambda t: sum(perf.layers["mouth"].value(ch, t) for ch in acting.MOUTH_CHANNELS)
    assert mouth(t0 + 0.75) < 0.05  # between the sentences the voice pauses: so does the mouth


def test_a_voice_timed_a_sentence_at_a_time():
    """A browser's voice that tells no word timings: each sentence's syllables share its measured time."""
    said = [{"start": 0.0, "end": 0.6}, {"start": 1.1, "end": 2.4}]
    perf = acting.perform({"lines": [{"speaker": "bot", "text": VOICED_LINE, "voice": {"sentences": said}}]})
    t0 = perf.lines[0]["voice_t0"]
    assert [(round(b.start - t0, 2), round(b.end - t0, 2)) for b in perf.beats] == [(0.0, 0.6), (1.1, 2.4)]


def test_the_voices_loudness_opens_the_mouth(tmp_path):
    """Levels (loudness, voice_levels of a WAV): loud syllables open wide, the silences shut the mouth, and
    with no word timings the syllables fill the voiced stretches."""
    import wave

    import numpy as np
    fps, rate = 20, 8000
    loud = [0, 0.9, 0.9, 0.9, 0.9, 0, 0, 0, 0.3, 0.3, 0.3, 0.3, 0.3, 0.3, 0]  # a loud word, a pause, a soft stretch
    samples = np.concatenate([a * 20000 * np.sin(np.arange(rate // fps) * 0.3) for a in loud]).astype(np.int16)
    path = tmp_path / "voice.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate), w.writeframes(samples.tobytes())
    levels = acting.voice_levels(path, fps=fps)
    assert len(levels["values"]) == len(loud) and levels["values"][2] > 0.9 and levels["values"][6] == 0
    perf = acting.perform({"lines": [{"speaker": "bot", "text": VOICED_LINE, "voice": {"levels": levels}}]})
    t0 = perf.lines[0]["voice_t0"]
    mouth = lambda t: sum(perf.layers["mouth"].value(ch, t) for ch in acting.MOUTH_CHANNELS)
    assert max(mouth(t0 + 0.05 + k * 0.02) for k in range(10)) > max(mouth(t0 + 0.45 + k * 0.02) for k in range(10))
    assert all(b.start >= t0 + 0.04 for b in perf.beats)  # said within the voiced stretches


def test_a_hidden_feeling_shows_for_a_moment():
    """[속마음:슬픔], or a glad "괜찮아" after sad news: the hidden feeling flickers mid-sentence and is gone."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[기쁨] 나는 정말 괜찮아, 걱정하지 마. [속마음:슬픔]"}]})
    beat = perf.beats[0]
    sad = [perf.pose(beat.start + k / 30).get(fc.EXPR + "sad", 0.0) for k in range(int((beat.end - beat.start) * 30))]
    assert max(sad) > 0.4 and sad[0] < 0.05 and sad[-1] < 0.05
    assert sum(1 for v in sad if v > 0.2) / 30 < 0.5  # a flicker, not a mood
    heard = acting.perform({"lines": [{"speaker": "user", "text": "나 너무 슬퍼…"},
                                      {"speaker": "bot", "text": "[잔잔함] 괜찮아, 다 잘될 거야."}]})
    worry = [p.get(fc.EXPR + "sad", 0.0) for p in heard.poses()]
    bot = heard.beats[1]
    assert max(worry[int(bot.start * 30):int(bot.end * 30)]) > 0.3  # the sadness heard shows through


def test_hangul_syllables_split_into_their_letters():
    assert acting.jamo("밥") == ("ㅂ", "ㅏ", "ㅂ")
    assert acting.jamo("요") == ("ㅇ", "ㅛ", "")
    assert acting.jamo("a") is None


def test_the_rules_read_the_feeling_of_a_sentence():
    assert max(acting.classify("정말 축하해!")[0], key=lambda e: acting.classify("정말 축하해!")[0][e]) == "joy"
    assert "sad" in acting.classify("너무 속상해ㅠㅠ")[0]
    assert acting.classify("내일 뭐 해?")[0] == {"curious": 1.0}
    assert "think" in acting.classify("음… 글쎄")[0]


def test_tags_set_the_acting_and_are_not_spoken():
    s = acting.parse_line("[슬픔 0.5] 미안해. 내가 깜빡했어.")
    assert [x.text for x in s] == ["미안해", "내가 깜빡했어"]
    assert all(x.emotion == {"sad": 1.0} and x.intensity == 0.5 for x in s)


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_a_performance_starts_and_ends_on_the_rest_face(sample):
    perf = acting.perform(sample)
    for t in (0.0, perf.duration):
        pose = perf.pose(t)
        assert all(abs(v) < 0.1 for v in pose.values()), (t, {k: v for k, v in pose.items() if abs(v) >= 0.1})
    for pose in perf.poses()[::5]:
        fc.controls(pose)  # every pose is one the face can take


def test_the_same_script_acts_the_same():
    a, b = acting.perform(SAMPLES[0]), acting.perform(SAMPLES[0])
    assert a.poses() == b.poses()


def test_the_mouth_moves_only_while_speaking_and_the_eyes_come_back_to_the_listener():
    perf = acting.perform(SAMPLES[0])
    mouth = lambda t: sum(perf.layers["mouth"].value(ch, t) for ch in acting.MOUTH_CHANNELS)  # speech only
    for beat in perf.beats:
        middle = (beat.start + beat.end) / 2
        if beat.speaker == "user":
            assert mouth(middle) < 0.05  # listening, mouth shut
    spoken = [b for b in perf.beats if b.speaker == "bot"]
    assert max(mouth(b.start + k * 0.05) for b in spoken for k in range(10)) > 0.4
    last = spoken[-1]
    assert abs(perf.pose(last.end + 0.3).get("gaze_x", 0)) < 0.15  # handing the turn back: eyes on the listener


def test_a_performance_is_a_motion(item_rigs):
    motion, perf = acting.performance_motion(SAMPLES[2])
    assert motion.frames == round(perf.duration * acting.FPS)
    assert "mouth" in motion.morphs and "pupils" in motion.bones


def test_direction_tags_wink_nod_and_look():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "비밀이야. [윙크]"},
                                     {"speaker": "bot", "text": "[시선:아래] 사실은 조금 부끄러워."}]})
    first, second = perf.beats
    wink = perf.pose(first.end + 0.25)
    assert wink.get("wink", 0) > 0.9 and not wink.get("blink_L") and not wink.get("blink_R")
    mid = (second.start + second.end) / 2
    assert perf.layers["look"].value("gaze_y", mid) > 0.6
    assert perf.pose(mid)["lid_heavy"] > 0.1  # the lids come down with the look down


def test_the_head_follows_the_eyes_a_moment_later():
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[시선:옆] 저기 좀 봐."}]})
    beat = perf.beats[0]
    assert perf.pose(beat.start + 0.3)["head_turn"] > 0.15
    assert abs(perf.pose(beat.start - 0.3).get("head_turn", 0)) < 0.05


@pytest.mark.parametrize("part, name", [("lids", "closed"), ("mouth", "smile")])
def test_a_one_sided_target_moves_its_side_only(item_rigs, part, name):
    """_L (screen left) keeps the target's offsets on the left and none on the right; _L and _R add up to it."""
    import numpy as np
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    rest, both = rig.morph_targets[part][name]
    left, right = rig.morph_targets[part][f"{name}_L"][1], rig.morph_targets[part][f"{name}_R"][1]
    xs = np.concatenate([r[..., 0].ravel() for p in rest for r in p])
    mid, reach = (xs.min() + xs.max()) / 2, (xs.max() - xs.min()) / 2
    for rp, bp, lp, qp in zip(rest, both, left, right):
        for r, b, l, q in zip(rp, bp, lp, qp):
            assert np.allclose((l - r) + (q - r), b - r)
            far_right = r[..., 0] > mid + 0.7 * reach
            assert np.allclose(l[far_right], r[far_right])


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_the_mouth_stays_a_drawable_shape(sample):
    """A smile and a spoken vowel together never push the mouth past its shapes (their weights add up to
    1 at most: more stretched the lips and pushed the tongue out), and the drawn teeth are there or not:
    half see-through only while they go (2 frames at most, as a motion's fade_out takes 4)."""
    run = 0
    for pose in acting.perform(sample).poses():
        c = fc.controls(pose)
        assert sum(c.morphs.get("mouth", {}).values()) <= fc.MOUTH_MAX + 1e-9
        teeth = c.opacity["drawn_teeth"]
        run = run + 1 if 5 < teeth < 95 else 0
        assert run <= 2, teeth


QUICK = {"blink", "blink_L", "blink_R", "wink", "tongue_out", "mouth_open", "mouth_oh", "mouth_e", "mouth_o", "mouth_i", "mouth_u",
         "gaze_x", "gaze_y"}  # meant to be quick: blinks, syllables, the eyes darting


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_the_face_flows_from_one_moment_to_the_next(sample):
    """No jolt: the head, brows, lids and the emotion's face move at most a little each frame (overlapping
    gestures once cut each other off: the head jumped 8° in a frame)."""
    poses = acting.perform(sample).poses()
    for ch in {c for p in poses for c in p if not c.startswith("mark_")} - QUICK:  # marks pop in on purpose
        v = [p.get(ch, 0.0) for p in poses]
        jump = max(abs(b - a) for a, b in zip(v, v[1:]))
        assert jump < 0.2, (ch, jump)


def test_a_curve_passes_through_its_keys_without_stopping_or_overshooting():
    c = acting.Curves()
    for t, v in ((0, 0.0), (1, 0.5), (2, 1.0), (3, 1.0), (4, 0.0)):
        c.add("x", t, v)
    step = 0.01
    speed = lambda t: (c.value("x", t + step) - c.value("x", t - step)) / (2 * step)
    assert speed(1.0) > 0.3  # through the middle key at speed
    assert all(0.0 <= c.value("x", k / 50) <= 1.0 for k in range(201))  # no overshoot
    assert c.value("x", 2.5) == pytest.approx(1.0)  # held between equal keys
    c.pulse("x", 2.0, [(0, 0.0), (0.5, 0.2), (1, 0.0)])  # a gesture adds on top
    assert c.value("x", 2.5) == pytest.approx(1.2)


def test_merong_sticks_the_tongue_out_and_a_tease_alone_does_not(item_rigs):
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    assert "out" in rig.morph_targets["tongue"]
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[장난] 에이~ 또 그랬지? 메롱."}]})
    merong = next(b for b in perf.beats if "메롱" in b.text)
    assert perf.pose(merong.end)["tongue_out"] > 0.9
    others = [b for b in perf.beats if b is not merong]
    assert all(perf.pose((b.start + b.end) / 2).get("tongue_out", 0) < 0.05 for b in others)
    c = fc.controls(perf.pose(merong.end))  # out, the tongue is its own shape, not the mouth's
    assert c.morphs["tongue"]["out"] > 0.9 and not c.morphs["tongue"].get("smirk") and c.morphs["mouth"]["smirk"]
    assert c.opacity["drawn_teeth"] == 0  # hidden the whole time, not popping back as the smirk fades


def test_the_stuck_out_tongue_keeps_its_size(item_rigs):
    """Out, the tongue is its own shape: the mouth's tongues (a smile's wide dome) no longer add to it, so
    it does not widen as the face moves on to a smile or the next sentence."""
    import numpy as np
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    targets = rig.morph_targets["tongue"]
    rest = targets["out"][0]
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[장난] 메롱."},
                                     {"speaker": "bot", "text": "[웃음] 정말 재밌다!"}]})
    widths = []
    for pose in perf.poses():
        if pose.get("tongue_out", 0) > 0.99:
            shape = [[r.copy() for r in rp] for rp in rest]
            for name, x in fc.controls(pose).morphs["tongue"].items():
                for sp, rp, tp in zip(shape, rest, targets[name][1]):
                    for s, r, t in zip(sp, rp, tp):
                        s += x * (t - r)
            widths.append(np.ptp(np.concatenate([s[..., 0, 0] for sp in shape for s in sp])))
    assert widths and max(widths) - min(widths) < 0.5, (min(widths), max(widths))


def test_merong_plays_one_thing_after_another_with_the_mouth_still():
    """Tongue out, then the wink; the eye opens, then the tongue goes in; the next words' face only after.
    Meanwhile the mouth keeps its shape (no syllables, no wink grin)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[장난] 에이~ 메롱."},  # the tease face already on
                                     {"speaker": "bot", "text": "[걱정] 괜찮아?"}]})
    poses = perf.poses()
    t = lambda k: k / acting.FPS
    first = lambda ch, cond: next(t(k) for k, p in enumerate(poses) if cond(p.get(ch, 0.0)))
    last = lambda ch: max(t(k) for k, p in enumerate(poses) if p.get(ch, 0.0) > 0.5)
    assert first("tongue_out", lambda v: v > 0.9) < first("wink", lambda v: v > 0.9)
    assert last("wink") < last("tongue_out")
    tongue_in = max(t(k) for k, p in enumerate(poses) if p.get("tongue_out", 0) > 0.01)
    assert first(fc.EXPR + "worry", lambda v: v > 0.01) >= tongue_in - 0.05
    out = [p for p in poses if p.get("tongue_out", 0) > 0.99]
    mouths = [fc.controls(p).morphs["mouth"] for p in out]
    for m in mouths:
        assert set(m) == set(mouths[0]) and all(abs(m[k] - mouths[0][k]) < 0.01 for k in m), m


def test_merong_winks_once_and_nothing_else_moves_that_eye():
    """One gesture for the eyes: no squeeze, no blink and no second [윙크] on the winking eye."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[장난] 메롱. [윙크]"}]})
    poses = perf.poses()
    winking = [p for p in poses if p.get("wink", 0) > 0.01]
    assert winking and max(p["wink"] for p in winking) <= 1.0 + 1e-9  # one wink, not two stacked
    assert all(p.get(ch, 0) < 0.01 for p in winking for ch in ("blink", "blink_R", "squint_R"))
    shutting = [p["wink"] for p in poses if 0.05 < p.get("wink", 0) < 0.95]
    assert len(shutting) <= 3  # quick in and out: a lid half way looks broken


def _spoken(text):
    """Per frame of the bot's line, the weight of the spoken mouth shapes as the rig gets them (controls)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
    b = next(b for b in perf.beats if b.speaker == "bot")
    out = []
    for k in range(int(b.start * acting.FPS), int(b.end * acting.FPS) + 1):
        m = fc.controls(perf.pose(k / acting.FPS)).morphs.get("mouth", {})
        out.append(sum(w for t, w in m.items() if t in ("open", "oh", "e", "o", "i", "u")))
    return out


@pytest.mark.parametrize("text", ["[기쁨] 우와, 정말 대단하다!", "안녕하세요 반갑습니다", "[웃음] 하하하 너무 웃겨!",
                                  "[화남] 왜 그랬어 진짜!"])
def test_the_jaw_opens_and_closes_with_the_beats_not_trembling(text):
    """The mouth opens and comes back up once a beat (mouth_beats): swings of the jaw, not the mouth held open
    with its shape wobbling (quick syllables at 30 fps trembled by a few hundredths)."""
    said = []
    # wide open at the limit (MOUTH_MAX): one flat peak; in steps of 0.02 (a hundredth's wobble shows nothing)
    for s in (round(round(min(s, 0.95) / 0.02) * 0.02, 2) for s in _spoken(text)):
        if not said or s != said[-1]:
            said.append(s)
    turns = [i for i in range(1, len(said) - 1) if (said[i] - said[i - 1]) * (said[i + 1] - said[i]) < 0]
    swings = [abs(said[j] - said[i]) for i, j in zip(turns, turns[1:])]
    assert len(swings) >= 4 and min(swings) > 0.12, [round(s, 2) for s in swings]
    assert sum(swings) / len(swings) > 0.3
    # at the pace of cartoon lip sync: opening 7 times a second (every syllable) chattered
    opens = sum(1 for i in range(1, len(said) - 1) if said[i - 1] < said[i] > said[i + 1])
    assert opens / (len(_spoken(text)) / acting.FPS) <= 5


def test_the_mouth_never_trembles_over_the_samples():
    """Over every sample line: the mouth never turns back within 3 frames by a small step (0.02-0.25: the same
    size, quickly, read as trembling); it opens and closes in beats a good way apart."""
    trembles, seconds = 0, 0.0
    for sample in SAMPLES:
        perf = acting.perform(sample)
        for b in (b for b in perf.beats if b.speaker == "bot"):
            op = []
            for k in range(int(b.start * acting.FPS), int(b.end * acting.FPS) + 1):
                m = fc.controls(perf.pose(k / acting.FPS)).morphs.get("mouth", {})
                op.append(sum(m.get(t, 0) for t in ("open", "oh", "e", "i", "u")))
            seconds += len(op) / acting.FPS
            turns = [i for i in range(1, len(op) - 1) if (op[i] - op[i - 1]) * (op[i + 1] - op[i]) < 0]
            trembles += sum(1 for x, y in zip(turns, turns[1:]) if y - x <= 3 and 0.02 < abs(op[y] - op[x]) < 0.25)
    assert trembles / seconds < 0.1, trembles


@pytest.mark.parametrize("text", ["[웃음] 하하하 너무 웃겨!", "[기쁨] 하하 그거 좋다", "[웃음] ㅋㅋㅋ 진짜?"])
def test_a_laugh_bursts_out_ha_ha_ha(text):
    """A laugh is not said: each "하" (or typed ㅋ, ㅎ) a burst of its own, the grin flung open and falling back
    (never shut, the smile kept: not a narrow "아"), the head tossed back and the body bouncing with each, the
    "^ ^" eyes from a moment before the first burst to the end of the last."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
    b = perf.beats[0]
    sylls, _ = acting.syllable_mouths(b.text, b.start, acting.SYLLABLE)
    bursts = [x for x in acting.mouth_beats(sylls) if acting.LAUGH in x[3]]
    assert len(bursts) >= 2 and all(x[1] - x[0] >= acting.LAUGH_BEAT - 1e-9 for x in bursts)
    for a, e, peak, *_ in bursts:  # from its peak on (the first opens from the shut mouth before the words)
        frames = range(int(peak * acting.FPS), int(e * acting.FPS) + 1)
        mouths = [fc.controls(perf.pose(k / acting.FPS)).morphs["mouth"] for k in frames]
        opens = [m.get("open", 0) for m in mouths]
        assert max(opens) - min(opens) > 0.2 and min(opens) > 0.05  # flung open, falling back, never shut
        assert all(m.get("smile", 0) > 0.15 for m in mouths)  # a grin, not a narrow "아"
    nods = [perf.pose(k / acting.FPS).get("head_nod", 0) for k in range(int(bursts[0][0] * acting.FPS),
                                                                      int(bursts[-1][1] * acting.FPS))]
    assert min(nods) < -0.15  # the head tossed back
    assert perf.pose(bursts[0][0]).get("eye_smile", 0) > 0.5 and perf.pose(bursts[-1][1] - 0.02).get("eye_smile", 0) > 0.5
    k = int((bursts[0][0] + acting.LAUGH_ATTACK * (bursts[0][1] - bursts[0][0])) * acting.FPS)
    before = int(bursts[0][0] * acting.FPS)
    assert perf.bodies()[k]["root"][2][1] < perf.bodies()[before]["root"][2][1] - 0.3  # squashed with the burst


def test_the_spoken_mouth_is_not_shrunk_under_a_smile():
    """A glad face's smile gives way to the words (face_channels.SPOKEN): they open as wide as a calm face's."""
    c = fc.controls({"expr:joy": 1.0, "mouth_open": 0.8})
    assert c.morphs["mouth"]["open"] == pytest.approx(0.8)
    assert sum(c.morphs["mouth"].values()) <= fc.MOUTH_MAX + 1e-9 and c.morphs["mouth"].get("smile", 0) > 0.1
    assert max(_spoken("[기쁨] 우와, 정말 대단하다!")) > 0.85


@pytest.mark.parametrize("face", ["faceexpression001-01", "faceexpression004-01"])
def test_drawn_teeth_go_where_the_mouth_goes(item_rigs, face):
    """A turned head shifts the mouth sideways with the features (head_turn); the drawn upper teeth hang on its
    bone and go with it (on the head they stayed behind, off the mouth)."""
    _, rig, _, _ = item_rigs("faceexpression", face)
    teeth = next(p for p in rig.parts if p["name"] == "teeth")
    assert teeth["bone"] == "mouth"
    assert auto_rig.FEATURES_BONE in [b.name for b in rig.chain("mouth")]
    assert fc.controls({"head_turn": 1.0}).bones[auto_rig.FEATURES_BONE]["translate"][0] != 0


# the parts of a face that stay on the face as the head turns: the eyes and what is drawn on them, the mouth,
# the cheeks (the face's own effects: a turn slid the eyes off the wink lid, the tears, the brows)
ON_FACE = ["eye", "eye_pupil", "lids", "lower_lids", "eye_arcs", "wink_lid", "wink_arc", "dark_circles", "welling",
           "heart_eyes", "spiral_L", "tear_l1", "flush", "sweat", "mouth", "tongue", "drool", "brows", EXPR_BROWS]


@pytest.mark.parametrize("face", ["faceexpression001-01", "faceexpression002-01", "faceexpression003-01"])
def test_a_turned_head_takes_the_whole_face_along(item_rigs, face):
    """head_turn: everything on the face slides together (the features bone), the nose further, the ears and the
    back hair the other way, both ears (the one drawn into the outline taken out of it) behind the face; the marks
    around the head stay with it."""
    _, rig, _, _ = item_rigs("faceexpression", face)
    bone = {p["name"]: p["bone"] for p in rig.parts}
    for name in ON_FACE:
        if name in bone:
            assert auto_rig.FEATURES_BONE in [b.name for b in rig.chain(bone[name])], name
    for name in ("exclaim", "question", "fear_shade"):
        assert auto_rig.FEATURES_BONE not in [b.name for b in rig.chain(bone[name])], name
    assert bone["nose"] == "nose" and rig.bones["nose"].parent == auto_rig.FEATURES_BONE
    assert bone["earL"] == bone[auto_rig.EAR_R] == "ears" and rig.bones["ears"].parent == "head"
    order = [p["name"] for p in rig.parts]
    assert order.index("face") < order.index(auto_rig.EAR_R)  # behind the face (front to back)
    assert "face" not in rig.morph_targets  # no ear morphs on the outline: they kinked its joins
    c = fc.controls({"head_turn": 1.0})
    x = lambda b: c.bones[b]["translate"][0]
    assert x("head") > 0 and x(auto_rig.FEATURES_BONE) > 0 and x("nose") > 0  # each on its parent
    assert x("head") + x("ears") < 0 and x("head") + x("back_hair") < 0
    assert "face" not in c.morphs
    assert not fc.controls({"head_turn": 0.0}).bones.get(auto_rig.FEATURES_BONE)  # at rest: nothing moves


@pytest.mark.parametrize("text, nods, shakes", [
    ("응, 좋아.", True, False), ("맞아요 그거예요.", True, False), ("아니, 그건 싫어.", False, True),
    ("안 돼, 위험해.", False, True), ("[도리도리] 안 할래.", False, True), ("응원할게!", False, False),
    ("어? 뭐야.", False, False), ("아니 근데 [끄덕]", True, False)])
def test_an_answer_says_yes_or_no_with_the_head(text, nods, shakes):
    """A line's first word says yes (a nod) or no (a head shake) with the head, as a tag does; a word merely
    beginning so ("응원") does not, nor a tag's own nod doubled by one."""
    poses = acting.perform({"lines": [{"speaker": "bot", "text": text}]}).poses()
    # (a shake swings to both sides; a look far aside turns the head to one: VARY_MOVES)
    turns = [p.get("head_turn", 0.0) for p in poses]
    assert (max(turns) > 0.3 and min(turns) < -0.3) == shakes
    head = acting.perform({"lines": [{"speaker": "bot", "text": text}]}).layers["head"]  # (a nod of yes: NOD, bowed)
    yes = max(v for _, v in acting.NOD) * acting.NOD_GAIN
    assert any(abs(max(v for _, v in keys) - yes) < 1e-9 for keys in head.pulses.get("head_pitch", [])) == nods


@pytest.mark.parametrize("text, feeling, bows", [("고마워, 정말.", "thanks", True), ("감사합니다!", "thanks", True),
                                                ("미안해, 내가 잘못했어.", "sorry", True), ("정말 [꾸벅] 좋아.", None, True),
                                                ("오늘 날씨 좋다.", None, False)])
def test_thanks_and_sorry_bow(text, feeling, bows):
    """A line beginning with thanks or sorry bows its head (head_pitch, a blink with it), as [꾸벅] does; the
    feelings 감사 and 미안 are read from those words."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
    assert (max(p.get("head_pitch", 0.0) for p in perf.poses()) > 1.0) == bows
    if feeling:
        emotion = acting.classify(text)[0]
        assert max(emotion, key=emotion.get) == feeling


def test_the_new_feelings_are_read_and_only_touched_brims():
    """감동, 의심, 기대 by their words; the brimming eyes are touched's (sadness was tuned without them)."""
    for text, feeling in (("정말 감동이야.", "touched"), ("설마 네가 그랬어?", "doubt"), ("내일이 기대돼, 얼른 가자!", "expect")):
        assert max(acting.classify(text)[0], key=acting.classify(text)[0].get) == feeling, text
    assert fc.controls({"expr:touched": 1.0}).opacity.get("welling", 0) > 50
    assert fc.controls({"expr:sad": 1.0}).opacity.get("welling", 0) == 0


def test_a_nod_bows_the_head_rather_than_moving_it_down():
    """motions.nod: at the bottom of the nod the face has gone down in its outline (features, the nose further)
    and the ears up, the whole head only a little (moving it down alone read as the head sliding)."""
    import motions
    m = motions.nod()
    f = 12  # the bottom of the big nod
    y = lambda bone: float(m.bones[bone].translate.value(f)[1])
    assert 0 < y("head") < y("features") and y("nose") > 0
    assert y("head") + y("ears") < 0 and y("head") + y("back_hair") < 0
    assert all(bm.rotate is None for b, bm in m.bones.items() if not b.startswith("tail"))  # facing front: a turn
    # of the head with the bow read as tilting to one side
    for bone in ("head", "features", "nose", "ears", "back_hair"):
        assert list(m.bones[bone].translate.value(0)) == [0, 0] == list(m.bones[bone].translate.value(m.frames))


def test_a_bow_lifts_the_ears_bottom_keeping_their_top_where_the_hair_meets_it():
    """A bow lifts the ears by their bottom, their top kept (moved up whole, the ear's tip stepped out of the hair's
    outline and at a deep bow slid under it), no further than at the nod's big bow; the face still goes down."""
    import motions
    nod, thanks = motions.nod(), motions.thanks()
    half = motions.EAR_HEIGHT / 2  # the ears' pivot is at their middle

    def ends(m, f):  # (top, bottom) of the ears moved, from where they rest
        bm = m.bones["ears"]
        t, s = float(bm.translate.value(f)[1]), float(bm.scale.value(f)[1]) / 100
        return t - half * (s - 1), t + half * (s - 1)
    y = lambda m, bone, f: float(m.bones[bone].translate.value(f)[1])
    for m in (nod, thanks):
        for f in range(m.frames + 1):
            assert abs(ends(m, f)[0]) < 1e-6, (m.name, f)
    most = min(ends(nod, f)[1] for f in range(nod.frames + 1))
    assert most < 0
    assert min(ends(thanks, f)[1] for f in range(thanks.frames + 1)) >= most - 1e-6
    deep = max(range(thanks.frames + 1), key=lambda f: y(thanks, auto_rig.FEATURES_BONE, f))
    assert y(thanks, auto_rig.FEATURES_BONE, deep) > max(y(nod, auto_rig.FEATURES_BONE, f) for f in range(nod.frames + 1))
    ears = fc.controls({"head_pitch": 3.0}).bones["ears"]
    s = ears["scale"][1] / 100
    assert abs(ears["translate"][1] - half * (s - 1)) < 1e-6 and ears["translate"][1] + half * (s - 1) >= most - 1e-6


def test_the_wink_flings_a_star_off_its_eye():
    """The wink's star pops out by the shut eye and flies off outward (screen right) and up, gone well before the
    wink ends and back in place, hidden, at the end (the sparkle beside the head was the expect's too)."""
    import motions
    wink = motions.wink()
    assert "sparkle" not in wink.opacity
    alpha = lambda m, part, f: float(m.opacity[part].value(f))
    star = wink.bones["wink_star"]
    out = [f for f in range(wink.frames + 1) if alpha(wink, "wink_star", f) > 0]
    assert out[0] >= 5 and out[-1] < 40  # with the eye shutting (on = 6), out for a moment only
    dx, dy = star.translate.value(out[-1])
    assert dx > 0 > dy
    assert list(star.translate.value(wink.frames)) == [0, 0] and alpha(wink, "wink_star", wink.frames) == 0


def test_looking_forward_to_it_the_heart_beats_softly_on_the_chest():
    """두근: a soft heart glowing on the chest (no sparkle by the head) beats as a heart does, a strong swell and a lesser one
    right after, each beat over before the face goes back; hidden at rest (the first and last frames)."""
    import motions
    m = motions.expect()
    assert "sparkle" not in m.opacity
    alpha = lambda f: float(m.opacity["heartbeat"].value(f))
    size = lambda f: float(m.bones["heartbeat"].scale.value(f)[0])
    for track in (m.opacity["heartbeat"], m.bones["heartbeat"].scale):
        keys = [t for t, _ in track.keys]
        assert keys == sorted(set(keys))
    assert alpha(0) == 0 == alpha(m.frames)
    on, off = m.face_span
    for t in motions.BEATS:
        assert size(t + 4) > size(t + 12) > size(t + 8) > size(t) and alpha(t + 4) > alpha(t)
        assert t + motions.BEAT_LEN <= off
        # its own rhythm: no swell on a frame the eyes' shine twinkles on
        shine = {k for k, _ in m.morphs["eye_shine"]["twinkle"].keys}
        assert not {t + 4, t + 12} & shine


def test_the_face_looks_nine_ways_the_head_following_part_of_the_way():
    """look_at: the eyes all the way, the head (head_turn, head_pitch) part of it; head_pitch moves the face down
    in its outline (up with the chin up) and the ears the other way, as the nod's pitch does."""
    import motions
    assert len(motions.LOOK_DIRECTIONS) == 9
    for name, (x, y) in motions.LOOK_DIRECTIONS.items():
        assert abs(math.hypot(x, y) - (0 if name == "정면" else 1)) < 1e-3, name
        pose = fc.look_at(x, y)
        assert (pose["gaze_x"], pose["gaze_y"]) == (x, y)
        assert abs(pose["head_turn"]) <= abs(x) and abs(pose["head_pitch"]) <= abs(y)
    assert fc.look_at(1, 1, head=0)["head_turn"] == 0
    y = lambda c, b: c.bones[b]["translate"][1]
    down, up = fc.controls({"head_pitch": 1.0}), fc.controls({"head_pitch": -1.0})
    assert y(down, auto_rig.FEATURES_BONE) > 0 > y(up, auto_rig.FEATURES_BONE)
    assert y(down, "head") + y(down, "ears") < 0 < y(up, "head") + y(up, "ears")


@pytest.mark.parametrize("dx, dy, snapped", [(300, 0, "오른쪽"), (-300, 0, "왼쪽"), (0, -300, "위"), (0, 300, "아래"),
                                             (250, -210, "오른쪽위"), (-200, 260, "왼쪽아래"), (300, -60, "오른쪽"),
                                             (10, 5, "정면")])
def test_a_touch_turns_the_look_its_way(dx, dy, snapped):
    """look_toward: a point on the screen (a touch) from the eyes gives the look its way, all the way from the
    reach out and less nearer; snapped, the nearest of the nine looks."""
    import motions
    x, y = fc.look_toward(dx, dy)
    d = math.hypot(dx, dy)
    assert math.hypot(x, y) == pytest.approx(min(1.0, d / fc.LOOK_REACH))
    assert x * dx >= 0 and y * dy >= 0
    assert fc.look_toward(dx, dy, snap=True) == motions.LOOK_DIRECTIONS[snapped]


def test_the_head_keeps_only_a_little_of_the_breath(item_rigs):
    """Breathing grows the body about its feet; the head takes back all but HEAD_BREATH of the lift (riding it,
    the eyes went 5 px up and down with the looks on top: dizzying) and the arms swing out with it instead."""
    import motions
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    assert rig.bones["root"].pivot[1] - rig.bones["head"].pivot[1] == pytest.approx(motions.BODY_TO_HEAD, abs=0.5)
    grow = 2.0
    s = grow / 100
    t, _ = motions.breath_head(grow)
    lift = motions.BODY_TO_HEAD * s - t * (1 + s)  # the head's pivot, on the page
    assert lift == pytest.approx(motions.HEAD_BREATH * motions.BODY_TO_HEAD * s)
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[잔잔함] 천천히 숨 쉬어 보자."}]})
    frames = perf.bodies()
    assert any(f.get("head") and f["head"][0][1] > 0 for f in frames)
    assert any(f.get("upperarm_L") and f["upperarm_L"][1] > 0.5 for f in frames)


def test_the_ear_drawn_into_the_outline_is_taken_out_as_drawn(item_rigs):
    """split_face_ear: the face's outline becomes the oval of the head (no dent, no bump) and its ear a circle
    behind it; drawn together they cover what the outline did, to its anti-aliased edge."""
    from raster import part_mask
    from svg_to_lottie import bezier_points, load_svg_paths
    scene, rig, canvas, _ = item_rigs("faceexpression", "faceexpression001-01")
    face = next(p for p in rig.parts if p["name"] == "face")
    ear = next(p for p in rig.parts if p["name"] == auto_rig.EAR_R)
    v = np.concatenate([bezier_points(b)[:, 0] for p in load_svg_paths(ROOT / face["svg"]) for b in p["subpaths"]])
    top, bottom = v[v[:, 1].argmin()], v[v[:, 1].argmax()]
    cx, cy, ry = top[0], (top[1] + bottom[1]) / 2, (bottom[1] - top[1]) / 2
    rx = cx - v[:, 0].min()
    assert np.all(np.abs(((v[:, 0] - cx) / rx) ** 2 + ((v[:, 1] - cy) / ry) ** 2 - 1) < 0.01)
    whole = part_mask(next(p for p in scene["parts"] if p["name"] == "face"), canvas)  # as drawn
    split = part_mask(face, canvas) | part_mask(ear, canvas)
    assert (split ^ whole).sum() <= 0.01 * whole.sum()


def test_a_feeling_comes_over_the_face_eyes_first_head_last():
    """Not all at once like a switch: while the feeling comes on, the eyes are ahead of the brows, the brows of
    the mouth, the mouth of the cheeks and the head (REGION_LAG); held, every region wears it alike."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[놀람] 헉, 이게 뭐야?"}]})
    key = lambda region: fc.EXPR + "surprise@" + region
    poses = perf.poses()
    eyes = [p.get(key("eyes"), 0) for p in poses]
    first = next(k for k, e in enumerate(eyes) if e > 0.1)
    rising = []
    for k in range(first, len(poses)):  # the first coming on, while the eyes' weight still grows
        if eyes[k] <= eyes[k - 1]:
            break
        rising.append(poses[k])
    assert len(rising) >= 3
    for p in rising:
        ws = [p[key(r)] for r in fc.REGIONS]
        assert ws == sorted(ws, reverse=True) and ws[0] > ws[-1]
    held = perf.pose(perf.beats[0].start + 0.3)
    assert max(held[key(r)] for r in fc.REGIONS) - min(held[key(r)] for r in fc.REGIONS) < 0.02


def test_a_face_leans_a_little_to_one_side():
    """No face is the same on both sides: each sentence's smile and brows lean a little to a side at random
    (asym), keeping the mouth's weights as they were."""
    even = fc.controls({"smile": 0.8, "brow_raise": 0.6})
    lean = fc.controls({"smile": 0.8, "brow_raise": 0.6, "asym": -0.1})
    assert lean.morphs["mouth"]["smile_R"] > 0 and lean.morphs["mouth"]["smile"] < even.morphs["mouth"]["smile"]
    assert sum(lean.morphs["mouth"].values()) == pytest.approx(sum(even.morphs["mouth"].values()))
    assert lean.morphs["brows"]["raise_R"] > 0
    performed = [acting.perform({"lines": [{"speaker": "bot", "text": f"[기쁨] {line}"}]}) for line in LINES]
    leans = [p.pose(p.beats[0].start + 0.6).get("asym", 0) for p in performed]  # a moment into the words
    assert all(0.02 < abs(a) < 0.2 for a in leans)


def test_a_held_face_is_never_quite_still():
    """alive: the head, the brows, the mouth's lean and the pupils drift a very little while a face is held
    (a still picture otherwise), too little to read as a look, and none at the ends (rest)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": f"[잔잔함] {LINES[0]}"}]})
    poses = perf.poses()
    for ch in ("head_tilt", "pupil_size"):
        v = [p.get(ch, 0.0) for p in poses]
        assert max(v) - min(v) > 0.03, ch  # it moves
    assert all(amp <= 0.1 for _, amp, _ in acting.ALIVE)
    for p in (poses[0], poses[-1]):
        assert all(abs(p.get(ch, 0)) < 0.02 for ch, _, _ in acting.ALIVE)


@pytest.mark.parametrize("face", ["faceexpression001-01", "faceexpression002-01", "faceexpression003-01",
                                  "faceexpression004-01"])
def test_a_face_without_brows_shows_the_brows_looks(item_rigs, face):
    """인상 1·3·4 show the brows' looks on their lids, nothing drawn (a V is the angry lid, worried the sad lid, low
    the heavy lid; a cocked brow nothing: one eye narrowed alone looked broken); 인상 2 keeps its own brows."""
    _, rig, _, _ = item_rigs("faceexpression", face)
    names = [p["name"] for p in rig.parts]
    if face.startswith("faceexpression002"):
        assert "expr_brows" not in names and "brows" in names
        return
    assert "expr_brows" not in names and "expr_ridge" not in names
    lids = rig.morph_targets["lids"]
    assert {"brow_angry", "brow_sad", "brow_low"} <= set(lids) and "brow_quirk" not in lids
    worried = fc.controls({"expr:worry": 0.75})
    assert worried.morphs["lids"]["brow_sad"] > 0.1 and worried.opacity["lids"] == 100
    assert sum(w for t, w in worried.morphs["lids"].items() if t != "open") <= 1 + 1e-9  # never past the eye
    assert not fc.controls({"expr:calm": 0.75}).morphs.get("lids", {}).get("brow_sad")


def test_worried_dots_slant():
    """인상 3's eyes are dots, their lid heights in dot radii: the worried lid cuts across a dot, down at the outer
    side (as deep as the eyes' shape it barely touched the dot, and worry showed nothing)."""
    import generated
    outer, inner = generated.PUPIL_LID_SHAPES["sad"]
    assert outer > 0.5 and inner < 0 and outer - inner > 1.0


def test_cartoon_brows_grow_in_with_a_feeling():
    """BROW_LOOKS "bar" (no face now): brown brows as 인상 2's over the hair, shown only while a feeling moves the
    brows, grown in from a line; none at rest, for a calm face's lift or a held face's drift."""
    bands = Catalog().bands
    assert bands["front_hair"] < catalog_rig.EFFECT_BANDS["expr_brows"] < min(bands["hood"], bands["hat"])
    for pose in ({}, {"expr:calm": 0.75}, {"brow_raise": 0.08}):
        assert fc.controls(pose).opacity.get("expr_brows", 0) == 0, pose
    angry = fc.controls({"expr:angry": 0.75})
    assert angry.opacity["expr_brows"] == 100 and angry.bones["expr_brows"]["scale"] == [100.0, 100.0]
    assert angry.morphs["expr_brows"] == angry.morphs["brows"]
    assert 0 < fc.controls({"brow_raise": 0.28}).bones["expr_brows"]["scale"][1] < 100


@pytest.mark.parametrize("pose", [{"expr:tired": 1.0}, {"expr:tired": 1.0, "gaze_y": 0.8}, {"expr:bored": 1.0},
                                  {"expr:sulky": 1.0, "lid_heavy": 1.0}])
def test_held_lids_leave_the_black_of_the_eye(pose):
    """Tired, bored, heavy: the lids come down no further than over the top of the pupil (LID_FLOOR); a blink
    still shuts them."""
    import generated
    lids = fc.controls(pose).morphs["lids"]
    edge = lambda t: generated.LID_SHAPES[generated.BROW_LIDS[t[5:]] if t.startswith("brow_") else t]
    down = sum(w * (sum(edge(t)) / 2 - generated.LID_REST) for t, w in lids.items() if t != "open")
    assert generated.LID_REST + down <= fc.LID_FLOOR + 1e-9
    assert fc.controls({**pose, "blink": 1.0}).morphs["lids"].get("closed", 0) == pytest.approx(1.0)


@pytest.mark.parametrize("feeling", ["think", "tease"])
def test_a_cocked_brow_never_shuts_one_eye(feeling):
    """On a face showing the brows' looks on its lids, one brow up is not one eye narrowed: that looked broken."""
    lids = fc.controls({f"expr:{feeling}": 1.0}).morphs.get("lids", {})
    assert not [t for t in lids if t.endswith(("_L", "_R")) or t == "brow_quirk"]


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda s: s["id"])
def test_the_teeth_do_not_come_and_go_with_the_syllables(sample):
    """Whether the drawn teeth hide is the face's (a shut look), not each syllable's: they change at most once
    in a sentence (a curious "o" gave way to every syllable and the teeth flickered)."""
    perf = acting.perform(sample)
    for b in (b for b in perf.beats if b.speaker == "bot"):
        shown = [fc.controls(perf.pose(k / acting.FPS)).opacity.get("drawn_teeth")
                 for k in range(int(b.start * acting.FPS), int(b.end * acting.FPS))]
        assert sum(1 for x, y in zip(shown, shown[1:]) if x != y) <= 1, b.text


def test_dark_circles_fade_out_from_the_eye(item_rigs):
    """Soft shadows, not rings: see-through bands, each narrower, deepest at the eye."""
    import re
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    svg = (Path(ROOT) / next(p for p in rig.parts if p["name"] == "dark_circles")["svg"]).read_text()
    paths = re.findall(r"<path [^>]*>", svg)
    assert len(paths) >= 2 * 3 and all("fill-opacity" in p for p in paths)


def test_the_muscle_over_the_eye_is_soft_shading_in_the_skins_shade(item_rigs):
    """BROW_LOOKS "ridge" / "lids+ridge": see-through crescents in the eyelid tone, recolored with the skin (the
    palette id the lids follow)."""
    import re
    from generated import expr_brows_part
    _, rig, _, _ = item_rigs("faceexpression", "faceexpression001-01")
    eye = next(p for p in rig.parts if p["name"] == "eye")
    svg = (Path(ROOT) / expr_brows_part(eye, "ridge", "#E8836F", pid="expr_ridge")["svg"]).read_text()
    paths = re.findall(r"<path [^>]*>", svg)
    assert len(paths) >= 2 * 3  # layers per eye
    assert all('data-color="eyelid"' in p and 'fill-opacity="0.3"' in p for p in paths)


def test_a_sentence_trails_off_and_its_words_lean_on_their_starts():
    """intonation: the first beats open wider than the last; a question's last beat stays up."""
    assert acting.intonation(0, 8, ".") > acting.intonation(7, 8, ".") + 0.2
    assert acting.intonation(7, 8, "?") >= 1.0 and acting.intonation(7, 8, "!") == acting.INTONATION[0]
    said = _spoken("[잔잔함] 오늘은 아침부터 하늘이 맑아서 산책하기 좋았어.")
    third = len(said) // 3
    assert max(said[:third]) > max(said[-third:])


def test_the_lips_shut_a_moment_on_m_b_p_and_round_before_o():
    """ㅁㅂㅍ: shut for a couple of frames, not a flicker; before "오"/"우" the lips already start to round."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "아마 아보"}]})
    b = perf.beats[0]
    mouth = lambda k: sum(perf.layers["mouth"].value(ch, k / acting.FPS) for ch in acting.MOUTH_CHANNELS)
    frames = range(int(b.start * acting.FPS), int(b.end * acting.FPS))
    shut = [k for k in frames if mouth(k) < 0.03]
    runs, run = [], 1
    for x, y in zip(shut, shut[1:]):
        run = run + 1 if y == x + 1 else (runs.append(run) or 1)
    runs.append(run)
    assert max(runs) >= 2
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "가가 오오"}]})
    b = perf.beats[0]
    sylls, _ = acting.syllable_mouths("가가 오오", b.start, acting.SYLLABLE / acting.BEHAVIORS["neutral"].speed)
    first = acting.mouth_beats(sylls)[0]
    between = perf.layers["mouth"].value("mouth_oh", first[1])  # the jaw up between the beats
    assert between > 0.05  # the lips already rounding for "오"


@pytest.mark.parametrize("feeling, channel", [("기쁨", "smile"), ("슬픔", "press_lips"), ("놀람", "mouth_open")])
def test_the_mouth_settles_as_the_feeling_does_after_the_words(feeling, channel):
    """Once a sentence is said: a glad face closes into a smile, a sad one presses the lips, a startled one leaves
    them parted, over the pause after it."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": f"[{feeling}] 오늘 그런 일이 있었어. 그리고 집에 왔어."}]})
    end = perf.beats[0].end
    on = f"{channel}@{fc.LIPS}"  # (on the lips: the teeth as the face has them)
    assert perf.layers["accent"].value(on, end + 0.3) > 0.1
    assert perf.layers["accent"].value(on, end - 0.2) < 0.01


def test_a_mouth_only_passing_draws_its_shape_but_leaves_the_teeth_as_they_were():
    """fc.LIPS on a mouth channel (the lips pressed as a sentence ends): drawn as the channel, the teeth as the face
    has them. A sulky face near the teeth's line hid them for a moment with the lips pressed on it."""
    sulky = {"expr:sulky": 0.2}
    assert fc.controls(sulky).opacity["drawn_teeth"] == 100
    lips, plain = fc.controls({**sulky, "press_lips@lips": 0.3}), fc.controls({**sulky, "press_lips": 0.3})
    assert lips.opacity["drawn_teeth"] == 100 and plain.opacity["drawn_teeth"] == 0
    assert lips.morphs["mouth"] == plain.morphs["mouth"]


def skin_red(controls):
    return controls.tints.get("skin", ("", 0.0))[1]


def test_the_skin_takes_its_color_from_the_held_face_only():
    """fc.SKIN: an expression's weight on the skin's color (anger's red, sulking's flush_red). A feeling only passing
    over the face, region by region, leaves the color as the held face has it."""
    sulky = {"expr:sulky": 0.4, f"expr:sulky@{fc.SKIN}": 0.4}
    passing = {f"expr:angry@{r}": 0.3 for r in fc.REGIONS}
    assert skin_red(fc.controls({**sulky, **passing})) == pytest.approx(skin_red(fc.controls(sulky)))
    assert skin_red(fc.controls({**sulky, **passing})) > 0  # (sulking's own red stays)
    assert skin_red(fc.controls({"expr:angry": 0.5})) == pytest.approx(0.35 * 0.5)  # (a pose without it: the plain weight)
    assert skin_red(fc.controls({"expr:angry": 0.5, f"expr:angry@{fc.SKIN}": 0.0})) == 0


def test_a_passing_or_hidden_feeling_does_not_flash_the_skin():
    """응! (angry, short: it passes over a sulky face) 손 흔들었는데도 그냥 갔어. (sulky) 완전 열받아! (angry): the face
    reddened to 0.15 and back within 0.3 s on 응!, a flash. Now the red comes and goes only with the held faces. A
    hidden feeling's moment (an accent of the plain key, MICRO) leaves it too."""
    text = "응! 손 흔들었는데도 그냥 갔어. 완전 열받아!"
    beats = [{"emotion": "angry", "intensity": 0.7, "sure": 0.83}, {"emotion": "sulky", "intensity": 0.4, "sure": 0.54},
             {"emotion": "angry", "intensity": 1.0, "sure": 1.0}]
    perf = acting.perform({"lines": [{"who": "me", "text": text, "beats": beats}], "me": "me"})
    assert perf.layers["accent"].pulses.get("expr:angry@cheeks")  # (응! passes)
    red = [skin_red(fc.controls(perf.pose(k / acting.FPS))) for k in range(int(perf.duration * acting.FPS))]
    within = int(0.6 * acting.FPS)
    flash = max(x - max(min(red[max(0, k - within):k] or [x]), min(red[k + 1:k + 1 + within] or [x]))
                for k, x in enumerate(red))
    assert flash < 0.03, round(flash, 3)
    assert max(red) == pytest.approx(0.35, abs=0.01)  # (완전 열받아!: anger's red, held)
    at = perf.beats[0].end + 0.5  # (the sulky sentence)
    held = skin_red(fc.controls(perf.pose(at)))
    perf.layers["accent"].pulse("expr:angry", at - 0.2, acting.MICRO)
    assert skin_red(fc.controls(perf.pose(at))) == pytest.approx(held)


def fear_shade(controls):
    return controls.opacity.get("fear_shade", fc.rest_opacity("fear_shade"))


def test_the_fear_shade_takes_its_weight_from_the_held_face_only():
    """fc.SKIN_PARTS: the scared face's shade over the upper face (fear_shade) comes and goes with the held faces, as
    the skin's color does. A fear only passing over a surprised face, region by region, leaves it as the held face has
    it (none); a held fear brings its own."""
    surprised = {"expr:surprise": 0.8, f"expr:surprise@{fc.SKIN}": 0.8}
    passing = {f"expr:fear@{r}": 0.5 for r in fc.REGIONS}
    assert fear_shade(fc.controls({**surprised, **passing})) == pytest.approx(fear_shade(fc.controls(surprised)))
    assert fear_shade(fc.controls({**surprised, **passing})) == 0
    scared = {"expr:fear": 0.5, f"expr:fear@{fc.SKIN}": 0.5}
    assert fear_shade(fc.controls(scared)) == pytest.approx(100 * 0.5 * 0.8)  # (the held fear's own, at its weight 0.8)
    assert fear_shade(fc.controls({"expr:fear": 0.5})) == pytest.approx(100 * 0.5 * 0.8)  # (a pose without it: the plain weight)


def shade_flash(perf):
    """How far the fear shade rises over what it is within 0.6 s before and after: a flash comes and goes."""
    shade = [fear_shade(fc.controls(perf.pose(k / acting.FPS))) for k in range(int(perf.duration * acting.FPS))]
    within = int(0.6 * acting.FPS)
    return max(x - max(min(shade[max(0, k - within):k] or [x]), min(shade[k + 1:k + 1 + within] or [x]))
               for k, x in enumerate(shade)), shade


def test_a_fear_passing_over_a_surprised_or_shy_face_does_not_flash_the_shade():
    """으악! (fear, short: it passes over the surprise of 깜짝이야!): the shade went up to 40 within 3 frames and out
    again within 0.4 s, a flash over the forehead and eyes. The same for a fear passing over a shy face."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "으악! 깜짝이야! 심장 떨어질 뻔했어."}]})
    assert perf.layers["accent"].pulses.get("expr:fear@eyes")  # (the fear passes)
    flash, shade = shade_flash(perf)
    assert flash < 10 and max(shade) < 10, (round(flash, 1), round(max(shade), 1))
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[부끄러움] 아 쑥스럽다 진짜. [두려움] 헉! "
                                                              "[부끄러움] 얼굴이 빨개졌어 정말."}]})
    assert perf.layers["accent"].pulses.get("expr:fear@eyes")
    assert max(shade_flash(perf)[1]) < 1


def test_a_held_fear_still_darkens_the_upper_face():
    """The shade of a scared face held through its lines is as it was (58 at the fullest in the 무서운 이야기 sample)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[두려움] 헉… 진짜? 무서워… 누가 있었던 거야?"}]})
    assert max(shade_flash(perf)[1]) > 40


def test_a_take_and_a_close_do_not_flicker_the_teeth():
    """The take (TAKE) passes over the face region by region, its mouth on the lips; over the samples the drawn
    teeth never hide and show again (or show and hide) within 0.2 s: they come and go with the faces."""
    samples = Path(__file__).resolve().parent.parent / "catalog" / "chat_samples.json"
    chat = next(c for c in json.loads(samples.read_text())["samples"] if c["id"] == "celebrate")
    perf = acting.perform(acting.chat_script({"lines": chat["messages"]}, "me"))  # (나 드디어 취업했어!: a take)
    accent = perf.layers["accent"]
    assert not accent.pulses.get("expr:surprise") and accent.pulses.get(f"expr:surprise@{fc.LIPS}")
    teeth = [fc.controls(perf.pose(k / acting.FPS)).opacity["drawn_teeth"] >= 50 for k in range(int(perf.duration * acting.FPS))]
    assert sum(a != b for a, b in zip(teeth, teeth[1:])) == 0


def test_a_take_hands_the_eyes_over_to_the_feeling():
    """The take's small pupils and wide eyes go over into a scared face's own: they never grow back to the
    face's between the two (the pupils shrank, grew back for a moment and shrank again as the fear came on)."""
    text = "응. 근데 일부러 센 척하진 않으려고. 나 지금 되게 무섭고 떨리는데, 근데 그런 내 진심을 말해 보려고."
    beats = [{"emotion": "sad", "intensity": 0.3, "face": "sad"}, None, {"emotion": "fear", "intensity": 0.85, "face": "fear"}]
    perf = acting.perform({"lines": [{"who": "me", "text": text, "beats": beats}], "me": "me"})
    assert perf.layers["accent"].pulses.get(f"expr:surprise@eyes")
    frames = range(int(perf.duration * acting.FPS))
    controls = [fc.controls(perf.pose(k / acting.FPS)) for k in frames]
    for name, of in (("pupils", lambda c: c.morphs.get("eye_pupil", {}).get("small", 0.0)),
                     ("eyes", lambda c: c.bones.get("eyes", {}).get("scale", [100, 100])[1] / 100)):
        x = [of(c) for c in controls]
        within = int(0.8 * acting.FPS)
        dip = max(min(max(x[max(0, k - within):k]), max(x[k + 1:k + within])) - x[k] for k in range(1, len(x) - 1))
        assert dip < 0.15, (name, round(dip, 2))


def test_the_take_comes_on_quick_yet_without_a_jolt():
    """The take (TAKE) is a quick beat of surprise, yet it moves the face less than 0.2 a frame, as everything else
    does (test_the_face_flows_from_one_moment_to_the_next): its 0.55 in 0.1 s jumped 0.26 in a frame."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[걱정 0.4] 내일 놀이공원 간다! [기쁨 0.9] 너무 신나!"}]})
    assert perf.layers["accent"].pulses.get(f"expr:surprise@{fc.LIPS}")  # (a take, before 너무 신나!)
    poses = perf.poses()
    for ch in {c for p in poses for c in p if c.startswith(fc.EXPR + "surprise@")}:
        v = [p.get(ch, 0.0) for p in poses]
        assert max(abs(b - a) for a, b in zip(v, v[1:])) < 0.2, ch


def test_pain_and_disgust_are_faces_of_their_own_worn_by_their_words():
    """아픔 (a wince) and 역겨움 (yuck) were worn as fear or surprise and as unamused or angry: faces of their own now, by
    a tag, by the words that say them and by the interjections ("아야!", "웩"), the model's once it is trained on them
    (catalog/recipes.json, docs/acting-judgment.md)."""
    def worn(text):
        return [b.emotion for b in acting.perform({"lines": [{"speaker": "bot", "text": text}]}).beats if b.speaker == "bot"]
    assert worn("[아픔] 발목을 삐었어.") == ["pain"] and worn("[역겨움] 그걸 먹으라고?") == ["disgust"]
    assert worn("발목 삐어서 아파 죽겠어.") == ["pain"] and worn("으 진짜 징그러워.") == ["disgust"]
    assert worn("아야!") == ["pain"] and worn("웩") == ["disgust"] and worn("Ouch!") == ["pain"]
    assert worn("강아지가 많이 아프대.") == ["worry"]  # (another's pain is a worry)
    assert {"pain", "disgust"} <= set(acting.FACES) and acting.SPLIT["pain"] == ("pain", "none")


def test_disgust_sticks_the_tongue_out_and_takes_it_back_in():
    """역겨움 sticks the tongue all the way out as the feeling comes on ("웩"), and takes it back in (YUCK_TONGUE): held
    out the whole line it read as a face stuck that way. Mild (under the recipe's "tongue" level), it stays in."""
    def tongue(text):
        return [p.get("tongue_out", 0.0) for p in acting.perform({"lines": [{"speaker": "bot", "text": text}]}).poses()]
    t = tongue("[역겨움 0.7] 웩, 이게 무슨 냄새야. 진짜 토할 것 같아.")
    out = [k for k, v in enumerate(t) if v > 0.5]
    assert max(t) > 0.95 and out and (out[-1] - out[0]) / acting.FPS < 1.0 and t[-1] == 0.0
    assert max(tongue("[역겨움 0.4] 이게 무슨 냄새야.")) == 0.0
    assert "tongue_out" not in expressions.EXPRESSIONS["disgust"].extra  # (the face itself: the tongue in)


def test_disgust_says_its_words_once_the_tongue_is_back_in():
    """"웩": the mouth opens, the tongue comes out, both held still, and the words come once the tongue is back in
    (YUCK_HOLD): a mouth talking with the tongue out looked wrong. Its first syllable starts that much later."""
    def first(text):  # (the performance, s its first character is said)
        p = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        return p, p.lines[0]["chars"][0][1]
    p, late = first("[역겨움 0.7] 웩, 이게 무슨 냄새야.")
    _, plain = first("[역겨움 0.4] 웩, 이게 무슨 냄새야.")
    assert late >= plain + acting.YUCK_HOLD - 0.01
    poses = p.poses()
    out = [k for k, q in enumerate(poses) if q.get("tongue_out", 0.0) > 0.05]
    assert out and out[-1] / acting.FPS < late  # the tongue in before the first syllable
    # the mouth held open, still, while the tongue is out
    mouths = [fc.controls(poses[k]).morphs["mouth"] for k in out if poses[k].get("tongue_out", 0.0) > 0.95]
    assert mouths and sum(mouths[0].values()) > 0.3
    for m in mouths:
        assert set(m) == set(mouths[0]) and all(abs(m[k] - mouths[0][k]) < 0.01 for k in m), m


def test_a_strong_disgust_darkens_the_face_with_the_scared_shade():
    """"우웩!": disgust at its strongest casts the scared face's shade over the face (fear_shade); "웩" does not."""
    def effects(text):
        return {e[2] for e in acting.perform({"lines": [{"speaker": "bot", "text": text}]}).effects}
    assert "fear_shade" in effects("우웩!") and "fear_shade" in effects("[역겨움 1.0] 이게 무슨 냄새야.")
    assert "fear_shade" not in effects("웩") and "fear_shade" not in effects("[역겨움 0.7] 이게 무슨 냄새야.")


def test_a_strong_feeling_passing_over_the_face_comes_on_without_a_jolt():
    """A feeling too brief for a face of its own passes over the face held (GLANCE), quickly yet less than 0.2 a frame,
    as the take does: "으악!" (fear at 1.0, as listed) before "깜짝이야!" rose 0.5 in 0.12 s, 0.2 in a frame."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "으악! 깜짝이야! 심장 떨어질 뻔했어."}]})
    assert perf.layers["accent"].pulses.get(f"{fc.EXPR}fear@head")  # (the fear passes over the surprise)
    poses = perf.poses()
    for ch in {c for p in poses for c in p if c.startswith(fc.EXPR + "fear@")}:
        v = [p.get(ch, 0.0) for p in poses]
        assert max(abs(b - a) for a, b in zip(v, v[1:])) < 0.2, ch


def model_gesture(face, act, level, text):
    """The body gesture a line said with the model's face, act and level (sure of them) is acted with, or None."""
    feel = acting.JOIN.get((face, act)) or acting.JOIN[face, "none"]
    beat = {"emotion": feel, "intensity": level, "cue": "none", "face": face, "act": act, "sure": 0.99, "hold": False}
    perf = acting.perform({"lines": [{"speaker": "bot", "text": text, "beats": [beat]}]})
    return perf.lines[0]["acted"][0]["gesture"]


def test_only_a_surprise_at_its_strongest_throws_the_arms_up():
    """"헐", "엥?", "아!", "설마…" said with a surprise of 0.7 threw both arms up, played whole for a short line and
    smaller for a longer one: too much for a mild surprise (docs/acting-judgment.md). Below 1.0 the face says it
    alone, the brows up and the eyes wide."""
    assert model_gesture("surprise", "none", 0.7, "그게 정말 무슨 말이야?") is None
    assert model_gesture("surprise", "none", 0.7, "헐 진짜?") is None
    assert model_gesture("surprise", "none", 1.0, "뭐라고?!") == "surprised"
    assert model_gesture("surprise", "none", 1.0, "그게 정말 무슨 말이야?") == "surprised"


def test_the_recipes_leave_out_the_gestures_people_rated_awkward():
    """People rated a fist with an angry face, a hand on the chest with a loving one and a hop awkward (the v6 gesture
    rating: the model's are left out by cue_skip_faces and cue_allow), and the recipes made them all the same: the
    fist from 0.55 (whole for a short line: "그게 무슨 상관이야!" was rated awkward), the hand from 0.7, the hop from
    0.95. A touched face and a thanks still put the hand on the chest (12 of 13 rated fitting)."""
    assert model_gesture("angry", "none", 0.7, "그게 무슨 상관이야!") is None
    assert model_gesture("angry", "none", 1.0, "아오!") is None
    assert model_gesture("angry", "none", 1.0, "너 진짜 왜 자꾸 그런 식으로 말해?") is None
    assert model_gesture("love", "none", 1.0, "하루도 너 잊은 적 없어.") is None
    assert model_gesture("joy", "none", 1.0, "오늘 날씨가 정말 끝내주게 좋다!") is None
    assert model_gesture("touched", "none", 0.7, "그 말 들으니까 마음이 뭉클해.") == "chest"
    assert model_gesture("joy", "thank", 0.7, "정말 고마워.") == "chest"


def test_no_word_gives_a_gesture_people_rated_awkward_with_the_face():
    """The words' gestures go by the same rating (GESTURE_SKIP_FACES, GESTURE_LEFT_OUT: as chat_classify leaves out
    the model's): no hop for "신난다!", no hand on the chest for "사랑해." or "진심이야." said lovingly, no
    fist with anger. A touched one still puts the hand there. A tag written in the script still asks for any of them."""
    assert model_gesture("joy", "none", 1.0, "신난다!") != "hop"
    assert model_gesture("love", "none", 0.7, "사랑해.") != "chest"
    assert model_gesture("touched", "none", 0.7, "진심이야.") == "chest"
    assert model_gesture("love", "none", 0.7, "진심이야.") != "chest"
    tagged = acting.perform({"lines": [{"speaker": "bot", "text": "[화남 0.9] [주먹] 진짜 화나!"}]})
    assert [g for _, g in tagged.gestures] == ["angry"]


def test_the_gestures_left_out_are_the_ones_the_model_contract_leaves_out():
    import chat_classify as cc
    gesture_of = lambda cue: acting.GESTURE_TAGS[acting.CUE_TAGS[cue]]  # noqa: E731 (a cue's tag's gesture)
    assert {gesture_of(c): tuple(f) for c, f in cc.CUE_SKIP_FACES.items()} == acting.GESTURE_SKIP_FACES
    left_out = {gesture_of(c) for c in acting.CUE_TAGS if c not in cc.CUE_ALLOW and acting.CUE_TAGS[c] in acting.GESTURE_TAGS}
    assert left_out == set(acting.GESTURE_LEFT_OUT)


def test_quick_syllables_share_a_beat_and_lips_always_close():
    sylls, _ = acting.syllable_mouths("아아아아아아 밥", 0.0, rate=0.06)
    beats = acting.mouth_beats(sylls)
    assert all(b[1] - b[0] >= acting.MOUTH_BEAT - 1e-9 for b in beats[:-2])  # 16 a second: two to a beat
    assert beats[-1][4] and beats[-1][5]  # 밥: its own beat, lips shut at both ends


CHAT = {"lines": [{"who": "me", "text": "안녕! 오늘 뭐 했어?"},
                  {"who": "other", "text": "시험 망쳤어 ㅠㅠ 너무 속상해.", "emotion": "sad", "intensity": 0.7,
                   "reaction": {"emotion": "worry", "intensity": 0.7}},
                  {"who": "me", "text": "헐 진짜? 괜찮아, 다음엔 잘 될 거야 ㅋㅋ", "emotion": {"surprise": 0.7, "laugh": 0.3}},
                  {"who": "other", "text": "[생각] 음… 그럴까? 고마워."}],
        "rate": 10}


def test_both_avatars_of_a_chat_keep_one_timeline():
    """A chat: each avatar says its lines and listens to the other's while it says them: the same times on
    both sides, and as long as each other."""
    motions = acting.chat_motions(CHAT)
    me, other = (motions[who][1] for who in ("me", "other"))
    assert me.duration == other.duration
    assert [l["speaker"] for l in me.lines] == ["bot", "user", "bot", "user"]
    assert [l["speaker"] for l in other.lines] == ["user", "bot", "user", "bot"]
    for a, b in zip(me.lines, other.lines):
        assert (a["t0"], a["t1"], a["ends"], a["chars"]) == (b["t0"], b["t1"], b["ends"], b["chars"])
    for a, b in zip(me.lines, me.lines[1:]):
        assert a["t1"] <= b["t0"] + 1e-9


def test_a_chat_line_colors_its_characters_as_they_are_said():
    """Performance.lines "chars": how many characters are said from each time on, growing, ending with the whole
    line (its end mark with the last syllable)."""
    line = acting.chat_motions(CHAT)["me"][1].lines[2]
    counts = [c[0] for c in line["chars"]]
    times = [c[1] for c in line["chars"]]
    assert counts == sorted(counts) and times == sorted(times)
    assert counts[-1] == len(line["text"]) and times[-1] == round(line["ends"][-1], 3)
    assert line["text"][:counts[0]] == "헐" and times[0] >= line["t0"] - 0.001  # (times to the ms)


def test_a_chat_goes_on_without_changing_what_was_acted():
    """A message more leaves both avatars' acting of the earlier ones as it was."""
    short = {**CHAT, "lines": CHAT["lines"][:3]}
    for who in ("me", "other"):
        a, b = acting.perform(acting.chat_script(short, who)), acting.perform(acting.chat_script(CHAT, who))
        until = b.lines[3]["t0"] - acting.EASE_IN - 0.5
        for t in [k / 10 for k in range(int(until * 10))]:
            pa, pb = a.pose(t), b.pose(t)
            assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-6 for ch in set(pa) | set(pb)), (who, t)


def test_a_chat_listener_looks_at_the_speaker_and_takes_it_in():
    """The listener's eyes go to the other avatar's side while it speaks, and its reaction comes on as it ends."""
    motions = acting.chat_motions(CHAT)
    other = motions["other"][1]
    line = other.lines[0]  # me speaking: the other avatar (on the left) looks right, at me
    assert other.layers["look"].value("gaze_x", (line["t0"] + line["ends"][-1]) / 2) > 0.3
    me = motions["me"][1]
    heard = me.lines[1]
    worry = lambda t: me.layers["emotion"].value("expr:worry", t)
    assert worry(heard["ends"][-1] + 0.1) > worry(heard["t0"] + 0.8) + 0.2


@pytest.mark.parametrize("heard, caught", [("[피곤함] 너무 졸려.", "tired"), ("[지루함] 아 심심해.", "bored"),
                                           ("[어지러움] 머리가 핑 돌아.", "dizzy"), ("[화남] 진짜 짜증나!", "angry")])
def test_a_listener_worries_over_a_state_it_does_not_catch(heard, caught):
    """Sleepy, bored, dizzy or angry talk: the listener looks concerned, not sleepy, bored, dizzy or angry itself."""
    perf = acting.perform({"lines": [{"speaker": "user", "text": heard}, {"speaker": "bot", "text": "그랬구나."}]})
    at = (perf.beats[0].start + perf.beats[0].end) / 2 + 0.2
    assert perf.layers["emotion"].value(f"expr:{caught}", at) < 0.01
    assert perf.layers["emotion"].value("expr:worry", at) > 0.1


def test_a_listener_takes_a_glad_mix_whole():
    """A laugh and joy heard together are both glad: added up, not one of them lost."""
    mixed = acting.perform({"lines": [{"speaker": "user", "text": "나 합격했어!",
                                       "emotion": {"laugh": 0.7, "joy": 0.3}, "intensity": 0.7}]})
    whole = acting.perform({"lines": [{"speaker": "user", "text": "나 합격했어!", "emotion": "joy", "intensity": 0.7}]})
    at = (mixed.beats[0].start + mixed.beats[0].end) / 2 + 0.2
    for ch in ("expr:joy", "expr:calm"):  # (mild, the listener's: mostly the calm smile, ladder)
        assert mixed.layers["emotion"].value(ch, at) > 0.01
        assert mixed.layers["emotion"].value(ch, at) == pytest.approx(whole.layers["emotion"].value(ch, at))


def test_dizzy_spins_its_eyes_the_pupils_hidden_meanwhile():
    """어지러움: its own face (round eyes, worried brows, a wobbly mouth) and the dizzy gesture, whose spirals and
    stars turn where the pupils were; the pupils hide frame for frame with the spirals and are back after."""
    motion, perf = acting.performance_motion({"lines": [{"speaker": "bot", "text": "[어지러움] 머리가 빙빙 돌아…"}]})
    assert [g for _, g in perf.gestures] == ["dizzy"]
    start = perf.gestures[0][0]
    fps = acting.FPS
    during = int((start + 1.5) * fps)
    assert motion.opacity["spiral_L"].value(during) == 100 and motion.opacity["eye_pupil"].value(during) == 0
    assert "spiral_L" in motion.bones and "star_a" in motion.bones
    assert motion.opacity["eye_pupil"].value(motion.frames) == 100
    shown = [motion.opacity["spiral_L"].value(k) > 50 for k in range(motion.frames + 1)]
    hidden = [motion.opacity["eye_pupil"].value(k) < 50 for k in range(motion.frames + 1)]
    assert shown == hidden  # never an eye with neither


BUSY = "[기쁨] 좋아! [슬픔] 근데 좀 아쉽다. [기쁨] 그래도 재밌었어! [화남] 아 근데 걔는 좀 짜증났어. [웃음] 하하 암튼 최고!"


def faces_of(sentences):
    return [max(s.emotion, key=s.emotion.get) for s in sentences]


def test_the_budget_lets_a_line_change_its_face_twice_at_most_holding_each():
    """연출 예산: a new face at most MAX_CHANGES times a line, each held HOLD_MIN (but the last), the line's end kept."""
    sentences = acting.parse_line(BUSY)
    passing = acting.budget(sentences)
    faces = faces_of(sentences)
    runs = [f for k, f in enumerate(faces) if not k or f != faces[k - 1]]
    assert len(runs) - 1 <= acting.MAX_CHANGES and runs[-1] == "laugh"
    assert passing and all(faces_of([sentences[k]])[0] != max(m, key=m.get) for k, (m, _) in passing.items())


def test_a_brief_feeling_passes_over_the_face_held():
    """A -> a brief B -> A: A held throughout, B a glance over it (the accent layer), no new face for it: region by
    region, its mouth on the lips (fc.LIPS: drawn, but the teeth stay as the held face has them)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[슬픔] 오늘 정말 힘든 하루였어. [놀람] 헉! [슬픔] 그래도 이제 집에 왔어."}]})
    assert [b.emotion for b in perf.beats] == ["sad", "sad", "sad"]
    b = perf.beats[1]
    accent = perf.layers["accent"]
    for region in ("eyes", fc.LIPS):
        assert max(accent.value(f"expr:surprise@{region}", b.start + k / 30) for k in range(-6, 12)) > 0.2
    assert not any(accent.value(f"expr:surprise{at}", b.start + k / 30) for at in ("", "@mouth") for k in range(-6, 12))


def test_a_passing_feeling_draws_its_mouth_but_leaves_the_teeth_as_they_were():
    """fc.LIPS: a shut mouth passing over a face that shows its teeth draws its shape, and the teeth stay; on the mouth
    itself the same weight hides them."""
    joy = {"expr:joy": 0.6}
    lips, mouth = fc.controls({**joy, "expr:curious@lips": 0.8}), fc.controls({**joy, "expr:curious@mouth": 0.8})
    assert fc.controls(joy).opacity["drawn_teeth"] == 100
    assert lips.opacity["drawn_teeth"] == 100 and mouth.opacity["drawn_teeth"] == 0
    assert lips.morphs["mouth"] == mouth.morphs["mouth"]


def test_a_near_face_eases_over_without_a_new_face():
    """calm into joy: no glance, no blink and nod as a new feeling (CLOSE)."""
    sentences = acting.parse_line("[잔잔함] 응. [기쁨] 그거 정말 좋다! 다음에 또 가자.")
    assert acting.budget(sentences) == {} and set(faces_of(sentences)) == {"joy"}
    assert acting.close("calm", "joy") and not acting.close("joy", "sad")


def test_a_classifier_numbers_the_sentences_as_the_actor_splits_them():
    """sentences_of: the sentences a classifier is given, one for one with the actor's (tags, ellipses, breaks)."""
    text = "헐! [놀람] 대박… 근데 너무 졸려.\n진짜? [윙크]"
    assert acting.sentences_of(text) == ["헐!", "대박…", "근데 너무 졸려.", "진짜?"]
    assert len(acting.sentences_of(text)) == len(acting.parse_line(text))


def test_a_classifiers_beats_set_each_sentence():
    """beats: each sentence its feeling, intensity and cue; one without a beat keeps the one before; a cue is its
    sentence's own; an emotion tag written in the text wins over the classifier."""
    beats = [{"emotion": "surprise", "intensity": 0.7, "cue": "arms_up"}, None,
             {"emotion": {"tired": 0.7, "joy": 0.3}, "intensity": 1.0, "cue": "none"}]
    s = acting.parse_line("헐 대박. 진짜로? 근데 너무 졸려. [슬픔] 아 몰라.", beats=beats)
    assert [faces_of([x])[0] for x in s] == ["surprise", "surprise", "tired", "sad"]
    assert s[0].tags == ["팔올림"] and s[1].tags == [] and s[2].intensity == 1.0
    hidden = acting.parse_line("시험 망쳤어. 근데 괜찮아.", beats=[{"emotion": "sad"}, {"emotion": "calm"}],
                               hidden={"emotion": "sad", "n": 1})
    assert hidden[1].tags == ["속마음:슬픔"]


def test_a_classifiers_line_gestures_only_as_it_cues():
    """With beats the gestures are the cues' alone: "생일" and "안녕" wave and celebrate no more by the word rules,
    nor does a strong feeling raise the arms; without beats (no classifier) the rules still do."""
    text = "안녕! 나 생일 까먹었어."
    ruled = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
    assert ruled.gestures
    quiet = acting.perform({"lines": [{"speaker": "bot", "text": text,
                                       "beats": [{"emotion": "calm", "cue": "none"}, {"emotion": "sad", "cue": "none"}]}]})
    assert quiet.gestures == []
    cued = acting.perform({"lines": [{"speaker": "bot", "text": text,
                                      "beats": [{"emotion": "joy", "cue": "wave"}, {"emotion": "sad"}]}]})
    assert [g for _, g in cued.gestures] == ["wave"]
    assert cued.lines[0]["acted"][0]["gesture"] == "wave" and cued.lines[0]["acted"][1]["emotion"] == "sad"
    tagged = acting.perform({"lines": [{"speaker": "bot", "text": f"[{acting.TAGS_ONLY}] {text}"}]})
    assert tagged.gestures == []  # a written line can ask for it too


def test_a_faster_chat_says_the_words_sooner():
    slow = acting.perform(acting.chat_script({**CHAT, "rate": 7}, "me"))
    fast = acting.perform(acting.chat_script({**CHAT, "rate": 14}, "me"))
    assert fast.lines[-1]["t1"] < slow.lines[-1]["t1"] - 1.0


# ---------------------------------------------------------------- the mood of a conversation, questions, the body

def test_the_words_are_read_as_conjugated_and_as_words_of_their_own():
    """Stems as they are conjugated ("무섭고", "떨리는데": fear) and a few keywords only as words of their own
    ("회사랑" is no love, "몰라도" no sulking: KEYWORD_GUARDS)."""
    assert "fear" in acting.classify("나 지금 되게 무섭고 떨리는데")[0]
    assert acting.classify("나 지금 되게 무섭고")[1] > acting.classify("나 지금 무섭고")[1]  # (되게: stronger)
    assert "love" not in acting.classify("회사랑 관련 있는 거 아니에요?")[0]
    assert "sulky" not in acting.classify("힘들진 몰라도 가능해")[0]
    assert "love" in acting.classify("난 오빠 많이 사랑하니까")[0]


def test_a_plain_sentence_wears_the_mood_of_the_conversation():
    """A sentence with no feeling of its own wears what was felt before, mildly (mood_worn), not a calm face; with
    nothing felt before it stays calm. Its speaker's mood and each one's are carried on the lines (with_moods)."""
    lines = [{"speaker": "bot", "text": "나 지금 너무 무서워."}, {"speaker": "bot", "text": "문 좀 열어 줄래."}]
    after = acting.perform({"lines": lines}).lines[1]["acted"][0]
    alone = acting.perform({"lines": lines[1:]}).lines[0]["acted"][0]
    assert after["emotion"] in ("fear", "worry") and acting.MOOD_FACE[0] <= after["intensity"] <= acting.MOOD_FACE[1]
    assert alone["emotion"] == "calm"
    moods = acting.with_moods(lines, lambda line: line.get("speaker", "bot"))
    assert moods[0]["mood"] == {} and moods[1]["mood"].get("fear", 0) > acting.MOOD_MIN


def test_the_listener_carries_what_it_heard_as_mood():
    """A chat: the one who heard sadness carries a little worry into its own plain words (heard_as, MOOD_HEARD)."""
    chat = {"lines": [{"who": "other", "text": "나 오늘 너무 슬퍼."}, {"who": "me", "text": "무슨 일 있었어."}]}
    moods = acting.with_moods(chat["lines"], lambda line: line["who"])
    assert moods[1]["mood"].get("worry", 0) > 0 and not moods[1]["mood"].get("sad")


@pytest.mark.parametrize("text, kind", [("내일 뭐 해?", "curious"), ("이런 나라도 괜찮아?", "plead"),
                                        ("그게 말이 돼?", "challenge"), ("진짜?!", "surprise"),
                                        ("[걱정] 밥은 먹었어?", "plead"), ("[어이없음] 그걸 지금 나한테 물어?", "challenge")])
def test_a_question_is_asked_as_its_words_and_feeling_say(text, kind):
    assert acting.question_kind(acting.parse_line(text)[-1]) == kind


def test_a_question_holds_its_face_until_an_answer_may_come():
    """The line's last question: the face rises to the "?" and holds after it (QUESTION_HOLD), then lets go; a
    plea asks with worried brows and pressed lips, a question in the middle of a line lets go as the next words come."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "이런 나라도 괜찮아?"}]})
    end = perf.lines[0]["ends"][-1]
    brows = lambda t: perf.pose(t).get("brow_sad", 0.0)  # noqa: E731
    assert brows(end + 0.05) > 0.45 and brows(end + acting.QUESTION_HOLD - 0.1) > 0.45
    assert brows(end + acting.QUESTION_HOLD + acting.QUESTION_FALL + 0.05) < 0.01
    assert perf.pose(end + 0.5).get("press_lips", 0.0) > 0.15
    two = acting.perform({"lines": [{"speaker": "bot", "text": "뭐 먹을래? 난 떡볶이가 좋아."}]})
    second = two.lines[0]["ends"][1]
    assert two.pose(second - 0.3).get("brow_raise", 0.0) < 0.2  # (let go while the next words are said)


def test_the_one_asked_raises_its_brows_and_thinks_before_a_long_answer():
    """Hearing a question end, the brows go up; an answer that is not a yes or no looks away to think first (the
    line carries "asked": the other avatar times it the same)."""
    chat = {"lines": [{"who": "other", "text": "주말에 뭐 할 거야?"},
                      {"who": "me", "text": "글쎄 아직 정하진 않았는데 영화 보러 갈까 생각 중이야."}], "rate": 10}
    perf = acting.perform(acting.chat_script(chat, "me"))
    heard_end = perf.lines[0]["ends"][-1]
    assert perf.pose(heard_end + 0.15).get("brow_raise", 0.0) > 0.2
    assert acting.with_moods(chat["lines"], lambda line: line["who"])[1]["asked"]
    t0 = perf.lines[1]["t0"]
    assert max(perf.layers["gaze"].value("gaze_y", t0 + k / 10) for k in range(8)) < -0.3 or \
        min(perf.layers["gaze"].value("gaze_y", t0 + k / 10) for k in range(8)) < -0.3  # (eyes up to think)


def test_a_sincere_word_lays_the_hand_on_the_chest_without_a_heart():
    """"진심" and the like: the thanks' hand on the chest, its heart left out (GESTURE_SKIP)."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "이건 내 진심이야."}]})
    assert [n for _, n in perf.gestures] == ["chest"]
    shown = [f.get(acting.OPACITY, {}) for f in perf.bodies()]
    assert not any(s.get("thanks_heart", 0) > 0 for s in shown)
    assert any(abs(f.get("forearm_R", ((0, 0), 0.0, (100, 100)))[1]) > 60 for f in perf.bodies())


def test_a_feeling_a_little_weaker_makes_a_small_gesture():
    """Fear between GESTURE_SMALL_FROM and its gesture's threshold: the flinch half way (gesture_sizes). (A surprise
    that mild is the face's alone: test_only_a_surprise_at_its_strongest_throws_the_arms_up.)"""
    small = acting.perform({"lines": [{"speaker": "bot", "text": "[두려움 0.6] 어 저기 뭐 있어"}]})
    full = acting.perform({"lines": [{"speaker": "bot", "text": "[두려움 0.9] 어 저기 뭐 있어"}]})
    assert [n for _, n in small.gestures] == [n for _, n in full.gestures] == ["scared"]
    assert small.gesture_sizes == {0: acting.GESTURE_SMALL_SIZE} and not full.gesture_sizes
    arm = lambda perf: max(abs(f.get("forearm_R", ((0, 0), 0.0, (100, 100)))[1]) for f in perf.bodies())  # noqa: E731
    assert arm(small) == pytest.approx(acting.GESTURE_SMALL_SIZE * arm(full), rel=0.2)


def test_a_shy_one_says_its_words_looking_away_and_comes_back_for_the_last():
    """SPEAK_AWAY: the eyes down and aside while the words are said (most sentences: a chance of Behavior.look_away),
    back on the listener before they end."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[부끄러움 0.9] 사실은 예전부터 너를 좋아하고 있었어. "
                                      "말하려고 몇 번이나 망설였는데. 오늘은 꼭 말하고 싶었어."}]})
    away = [b for b in perf.beats if perf.layers["look"].value("gaze_y", (b.start + b.end) / 2) > 0.15]
    assert len(away) >= 2
    assert all(abs(perf.layers["look"].value("gaze_y", b.end)) < 0.05 for b in away)


def test_the_commonest_feelings_do_something_besides_their_face():
    """Joy bobs the body, looking forward glows on the chest, a tease winks as its words end, sadness bows the head
    while it speaks, shyness turns the head a little and flushes: as the feeling comes on at ACCENT_FROM or more, once
    (held, it does not repeat), and not at all when mild."""
    def acted(text):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        poses = perf.poses()
        return perf, lambda ch: max(abs(p.get(ch, 0.0)) for p in poses)
    perf, peak = acted("[기쁨:0.7] 오늘 날씨가 정말 맑고 따뜻하네.")
    assert perf.layers["body"].pulses["bounce"] and not perf.gestures
    perf, _ = acted("[기쁨:1.0] 오늘 날씨가 참 맑고 따뜻하네.")
    assert perf.layers["body"].pulses["bounce"] and not perf.gestures  # (no hop: rated awkward, catalog/recipes.json)
    perf, _ = acted("[기대:0.7] 내일 드디어 여행 간다.")
    assert [m for _, m in perf.marks] == ["heartbeat"]
    perf, peak = acted("[장난:0.7] 그걸 이제 알았어.")
    assert peak("wink") > 0.9
    perf, peak = acted("[슬픔:0.7] 강아지가 많이 아프대. 병원에서도 어렵대.")
    # (the head held bowed once, the nods closing the sentences besides it: NOD_GAIN)
    held = [keys for keys in perf.layers["head"].pulses["head_pitch"] if len(keys) == 4 and keys[1][1] == keys[2][1] > 0]
    assert peak("head_pitch") >= acting.SAD_BOW - 0.05 and len(held) == 1
    perf, peak = acted("[부끄러움:0.7] 사실 내가 좋아하는 사람이 있어.")
    assert peak("blush") >= acting.SHY_BLUSH - 0.05 and peak("head_turn") >= acting.SHY_TURN - 0.1
    for text, ch in (("[부끄러움:0.4] 고마워.", "blush"), ("[장난:0.4] 그래.", "wink")):
        _, peak = acted(text)
        assert peak(ch) < 0.15, (text, peak(ch))
    perf, _ = acted("[슬픔:0.4] 조금 아쉽네.")  # (a mild sorrow: the head not held bowed, its close nodding as ever)
    assert not [keys for keys in perf.layers["head"].pulses.get("head_pitch", [])
                if len(keys) == 4 and keys[1][1] == keys[2][1] > 0]


def test_the_heart_is_sent_only_by_a_sentence_ending_in_liking():
    """The hand on the chest with its heart: a sentence that ends in liking or loving, said and not asked. Thanks and
    sincere words put the hand on the chest without the heart; "고백" does nothing by itself."""
    def gestures(text):
        return [g for _, g in acting.perform({"lines": [{"speaker": "bot", "text": text}]}).gestures]
    assert gestures("나 너 정말 좋아해.") == ["thanks"] and gestures("사랑해요~") == ["thanks"]
    assert gestures("나 좋아해?") != ["thanks"] and gestures("나 그거 안 좋아해.") != ["thanks"]
    assert "thanks" not in gestures("좋아해서 그랬어.") and gestures("정말 고마워.") == ["chest"]
    assert gestures("진심이야.") == ["chest"]  # (a loving face would not: GESTURE_SKIP_FACES)
    assert gestures("고백을 다섯 번만 해도 될까요?") == []


def test_a_rules_gesture_and_a_mark_rest_before_they_come_again():
    """The same gesture from the rules and the same mark: not again within GESTURE_REST, MARK_REST (a tag's gesture is
    asked for: it is made)."""
    lines = [{"speaker": "bot", "text": t} for t in ("진심이야.", "정말 진심으로 하는 말이야.", "[가슴에손] 믿어 줘.")]
    perf = acting.perform({"lines": lines})
    assert [g for _, g in perf.gestures] == ["chest", "chest"] and perf.gestures[1][0] > perf.beats[1].end
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[화남:0.7] 그만해."}, {"speaker": "bot", "text": "[잔잔함] 응."},
                                     {"speaker": "bot", "text": "[화남:0.7] 그만하라고."}]})
    assert [m for _, m in perf.marks] == ["anger"]


@pytest.mark.parametrize("tag, channel", [("애정", "head_tilt"), ("뿌듯함", "head_pitch"),
                                          ("시무룩", "head_turn"), ("피곤함", "head_pitch"), ("어이없음", "head_tilt")])
def test_the_other_feelings_hold_something_while_they_speak(tag, channel):
    perf = acting.perform({"lines": [{"speaker": "bot", "text": f"[{tag}:0.7] 오늘 일은 그렇게 됐어."}]})
    layer = perf.layers["head"]
    # (the head's own small move: HEAD_GAIN as far, HEAD_MAX at most)
    want = abs(next(v for _, ch, v, _ in acting.ACCENT_HELD[acting.TAG_EMOTIONS[tag]] if ch == channel))
    want = min(want * acting.HEAD_GAIN, acting.HEAD_MAX)
    assert any(any(abs(abs(v) - want) < 1e-6 for _, v in p) for p in layer.pulses.get(channel, []))


def test_a_strong_feeling_shows_its_effect_while_it_is_said():
    """Love at its strongest: hearts for eyes (the pupils hidden under them, swapped under a blink, no blink over
    them); a sad one's eyes well up, at its strongest tears run; a tired one at its sleepiest drools. Gone before the
    end; a milder feeling has none; one still this strong in the next sentence keeps its effect on."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "[애정:1.0] 나 너 정말 좋아해."}]})
    (start, end, name), = perf.effects
    assert name == "heart_eyes" and end < perf.duration
    bodies = perf.bodies()
    hearts = [b.get(acting.OPACITY, {}).get("heart_eyes", 0) for b in bodies]
    pupils = [b.get(acting.HIDDEN, {}).get("eye_pupil", 100) for b in bodies]
    assert max(hearts) == 100 and hearts[0] == hearts[-1] == 0
    assert all((h > 0) == (p < 100) for h, p in zip(hearts, pupils))  # the pupils go as the hearts come
    on, off = hearts.index(100), len(hearts) - 1 - hearts[::-1].index(100)
    poses = perf.poses()
    assert poses[on].get("blink", 0) > 0.9 and poses[off + 1].get("blink", 0) > 0.9  # swapped with the lids shut
    assert max(p.get("blink", 0) for p in poses[on + 12:off - 12]) < 0.05
    motion, _ = acting.performance_motion({"lines": [{"speaker": "bot", "text": "[애정:1.0] 나 너 정말 좋아해."}]})
    beat = [float(motion.morphs["heart_eyes"]["beat"].value(k)) for k in range(on, off)]
    assert max(beat) - min(beat) > 0.2  # beating
    names = lambda text: sorted(n for _, _, n in acting.perform({"lines": [{"speaker": "bot", "text": text}]}).effects)
    assert names("[슬픔:0.7] 강아지가 많이 아프대.") == ["welling"] and names("[슬픔:1.0] 강아지가 떠났어.") == ["tears", "welling"]
    assert names("[피곤함:1.0] 졸려 죽겠어.") == ["drool"] and names("[애정:0.7] 너랑 있으면 편해.") == []
    assert names("[슬픔:0.7] 강아지가 많이 아프대. 병원에서도 어렵대.") == ["welling"]  # one, held over both


def test_a_sentence_does_what_its_face_and_its_act_do():
    """The recipes (catalog/recipes.json): a face's parts with the act's laid over. A pair the 28 emotions had no name
    for does both: a sad face thanking keeps sadness's bowed head and welling eyes and bows and lays the hand on the
    chest as thanks does. Every emotion's recipe has a gaze; an act mutes the face's mark and gesture."""
    assert acting.recipe("sad", "thank")["held"] and acting.recipe("sad", "thank")["head"] == "bow"
    assert "mark" not in acting.recipe("unamused", "probe") and acting.recipe("surprise", "realize")["mark"] == "bulb"
    assert all("gaze" in parts for parts in acting.RECIPES["faces"].values())
    assert set(acting.SPLIT) == set(acting.LABELS) and len(acting.JOIN) == 31 and "firm" in acting.FACES
    line = {"speaker": "bot", "text": "그동안 정말 많이 챙겨 줬는데 이제 못 보겠네.",
            "beats": [{"emotion": "sad", "intensity": 0.7, "cue": "none", "face": "sad", "act": "thank", "sure": 0.9}]}
    perf = acting.perform({"lines": [line]})
    acted, = perf.lines[0]["acted"]
    assert acted["emotion"] == "sad" and acted["gesture"] == "chest" and acted["effects"] == ["welling"]
    assert "꾸벅" in acted["tags"] and max(p.get("head_pitch", 0) for p in perf.poses()) > 0.9  # the bow over the bowed head
    # the studio's labels: the sentence says the recipe it was matched to (all it has, done or not)
    assert (acted["face"], acted["act"]) == ("sad", "thank") and acted["recipe"]["head"] == "bow", acted
    assert acted["recipe"]["gesture"][0] == "chest" and "label" not in acting.recipe("sad", "thank")
    assert set(acting.ACT_LABELS) == set(acting.RECIPES["acts"])


def test_a_short_line_that_says_just_one_thing_plays_its_motion_whole():
    """A short sentence, strong, the model sure of it (or, without its sureness, the feeling's word in it), anywhere
    in a line: the emotion motion's body as its gesture and its mark; a longer sentence, an unsure one, a mild one do
    not."""
    def acted(text, **beat):
        beats = [{"emotion": beat.pop("emotion"), "intensity": beat.pop("intensity", 0.7), "cue": "none", **beat}] if beat else None
        return acting.perform({"lines": [{"speaker": "bot", "text": text, **({"beats": beats} if beats else {})}]}).lines[0]["acted"][0]
    got = acted("에휴, 됐어.", emotion="sulky", face="sulky", act="none", sure=0.9)
    assert got["gesture"] == "sulky" and got["whole"] and got["mark"] == "sigh"
    assert not acted("에휴, 됐어.", emotion="sulky", face="sulky", act="none", sure=0.85)["whole"]
    assert not acted("에휴, 됐어.", emotion="sulky", intensity=0.4, face="sulky", act="none", sure=0.9)["whole"]
    assert not acted("에휴, 이제 진짜 아무것도 하기 싫어졌어.", emotion="sulky", face="sulky", act="none", sure=0.9)["whole"]
    got = acted("[피곤함:0.7] 너무 졸려…")  # no sureness (a tag, the rules): the feeling's word
    assert got["whole"] and got["gesture"] == "tired" and not acted("[피곤함:0.7] 이제 갈게.")["whole"]
    assert acted("반가워!")["gesture"] == "wave"  # a word's own gesture first
    sulky = {"emotion": "sulky", "intensity": 0.7, "cue": "none", "face": "sulky", "act": "none", "sure": 0.95}
    line = acting.perform({"lines": [{"speaker": "bot", "text": "에휴, 됐어. 이제 진짜 아무것도 하기 싫어졌어.",
                                      "beats": [sulky, sulky]}]}).lines[0]
    assert line["acted"][0]["whole"] and line["acted"][0]["gesture"] == "sulky"  # (the short one, first of two)


def test_a_motion_played_whole_brings_its_face_and_head_till_the_next_face_comes():
    """A motion of WHOLE_FACE_MOTIONS played whole: its head moves and its lids shut as the motion moves them (the
    dizzy head wobbles, a surprised one is thrown back, a tired one nods off), the mouth stays the words';
    the next sentence's face takes over as it comes on. The words of a dizzy head say it by the rules alone."""
    import dataclasses
    fps = acting.FPS

    def both(text):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        return perf, acting._motion(perf, "x", fps, "human"), \
            acting._motion(dataclasses.replace(perf, wholes={}), "x", fps, "human")
    perf, m, plain = both("[어지러움] 머리가 핑 돌아…")
    (i, until), = perf.wholes.items()
    assert perf.gestures[i][1] == "dizzy" and until is None
    ks = range(m.frames + 1)
    head = lambda mo, k: float(mo.bones["head"].rotate.value(k))  # noqa: E731
    assert max(abs(head(m, k) - head(plain, k)) for k in ks) > 3
    assert all(m.morphs["mouth"][t].value(k) == plain.morphs["mouth"][t].value(k) for t in plain.morphs["mouth"] for k in ks)
    assert m.bones["head"].rotate.value(m.frames) == pytest.approx(plain.bones["head"].rotate.value(m.frames))  # (rest)
    perf, m, plain = both("[놀람 1.0] 헐, 진짜?!")  # (whole only at its strongest: WHOLE_FROM)
    assert [perf.gestures[i][1] for i in perf.wholes] == ["surprised"]
    assert max(abs(head(m, k) - head(plain, k)) for k in range(m.frames + 1)) > 3  # (the head thrown back)
    perf, m, plain = both("[피곤함] 졸려. 어제 한숨도 못 잤거든.")
    (i, until), = perf.wholes.items()
    assert perf.gestures[i][1] == "tired" and until == pytest.approx(perf.beats[1].start - acting.LEAD - acting.EASE_IN, abs=0.01)
    after = int(until * fps) + 1
    assert all(m.morphs["lids"][t].value(k) == pytest.approx(plain.morphs["lids"][t].value(k))
               for t in plain.morphs["lids"] for k in range(after, m.frames + 1))
    ruled = acting.perform({"lines": [{"speaker": "bot", "text": "머리가 핑 돌아…"}]})
    assert ruled.beats[0].emotion == "dizzy" and [g for _, g in ruled.gestures] == ["dizzy"] and ruled.wholes


def test_a_long_message_shown_all_at_once_is_acted_in_short():
    """A script's "at_once" (the message's text is on the screen whole): one that would take longer than AT_ONCE_SPAN
    is acted within it: its first sentence if it feels another way, its strongest (one that says its feeling outright
    a little more so: its gesture comes), its last; the rest skipped. A short one is acted as it is said; both
    avatars of a chat time it alike."""
    text = "아직 고백도 안 했는데 거절부터 하시면 어떡해요. 아무튼 그럼 고백해도 되는 거죠? 그럼 앞으로 딱 다섯 번만 고백하겠습니다. " \
           "교수님 제가 많이 좋아해요. 저랑 주말에 영화 보러 가실래요?"
    beats = [{"emotion": e, "intensity": v, "cue": "none"} for e, v in
             (("worry", 0.7), ("worry", 0.4), ("expect", 0.4), ("shy", 0.7), ("expect", 0.7))]
    line = {"speaker": "bot", "text": text, "beats": beats}
    full, short = acting.perform({"lines": [line]}), acting.perform({"lines": [line], "at_once": True})
    said = [b for b in short.beats if b.speaker == "bot"]
    assert [b.emotion for b in said] == ["worry", "shy", "expect"] and [g for _, g in short.gestures] == ["thanks"]
    assert said[-1].end - said[0].start <= acting.AT_ONCE_SPAN + 0.3 and full.duration > 15 > 7 > short.duration
    few = {"speaker": "bot", "text": "고마워. 잘 가!"}
    assert acting.perform({"lines": [few], "at_once": True}).duration == acting.perform({"lines": [few]}).duration
    chat = {"lines": [{"who": "me", "text": text, "beats": beats}, {"who": "other", "text": "네?"}], "at_once": True}
    both = acting.chat_motions(chat)
    assert both["me"][1].lines[0]["t1"] == pytest.approx(both["other"][1].lines[0]["t1"])


def test_a_quiet_peak_is_said_after_a_pause_with_no_mark_or_gesture():
    """A quiet face (a recipe's "quiet") at the strongest of its line, at its fullest or turned to: a pause before it,
    no mark and no gesture of the feeling, the eyes kept on the listener, said slowly; its effects stay. A loud face
    (surprise) gestures as before; a quiet one that is not the peak, or mild, is said as ever."""
    def acted(text):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        return perf, [a for l in perf.lines for a in l["acted"]]
    perf, (a,) = acted("[감동:1.0] 이런 건 처음 받아 봐서 뭐라고 해야 할지 모르겠어.")
    assert a["quiet"] and a["gesture"] is None and not perf.gestures
    loud, (b,) = acted("[놀람:1.0] 이런 건 처음 받아 봐서 뭐라고 해야 할지 모르겠어.")
    assert not b["quiet"] and b["gesture"] == "surprised"
    assert perf.beats[0].start == pytest.approx(loud.beats[0].start + acting.QUIET_PAUSE)
    assert not perf.layers["look"].pulses.get("gaze_x")  # (not said looking away)
    perf, (first, second) = acted("[잔잔함:0.4] 케이크는 잘 먹을게… [슬픔:0.7] 근데 내 생일은 어제야.")
    assert second["quiet"] and second["effects"] == ["welling"] and not first["quiet"]
    assert not acted("[슬픔:0.7] 강아지가 많이 아프대.")[1][0]["quiet"]  # (not at its fullest, not turned to)


def test_a_laugh_over_a_face_that_is_not_glad_is_a_bitter_smile():
    """A sad, tired, unamused, sulky, worried or resigned face laughing (the act, or a laugh written: ㅋㅋ): the face
    stays, the mouth smiles to one side, one small bob: no "^ ^" eyes, no bounces, no mark."""
    line = {"speaker": "bot", "text": "아 진짜 다 망했다 ㅋㅋㅋ", "beats": [{"emotion": "sad", "intensity": 0.7, "cue": "none"}]}
    perf = acting.perform({"lines": [line]})
    a, = perf.lines[0]["acted"]
    poses = perf.poses()
    assert a["bitter"] and a["emotion"] == "sad" and a["mark"] is None
    assert max(p.get("smile_L", 0) for p in poses) >= 0.4 and max(p.get("eye_smile", 0) for p in poses) < 0.3
    assert len(perf.layers["body"].pulses["bounce"]) == 1
    glad = acting.perform({"lines": [{**line, "beats": [{"emotion": "laugh", "intensity": 0.7, "cue": "none"}]}]})
    assert not glad.lines[0]["acted"][0]["bitter"] and len(glad.layers["body"].pulses["bounce"]) > 1


def sided_mouth(perf):
    """The mouth's one-sidedness at each frame: the one-sided smirk and the difference of the smile's two sides."""
    out = []
    for p in perf.poses():
        m = fc.controls(p).morphs.get("mouth", {})
        out.append(m.get("smirk", 0.0) + abs(m.get("smile_L", 0.0) - m.get("smile_R", 0.0)))
    return out


def test_a_bitter_smile_is_one_sided_only_while_the_laugh_lasts():
    """"달콤한 낮잠 자고 개운하게 일어나길 바랄게 ㅎㅎ" (a comfort, a worried face): the mouth smiled to one side through
    every word, 0.2 to 0.7 for the whole sentence, a worried face with a crooked mouth (2026-11-09). Now it smiles to one
    side as the laugh comes (ㅎㅎ, at the end here, at the start of 하하) and as long as it lasts, then lets go: the
    words keep the face's own mouth."""
    def run(text):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": text}]})
        line, mouth = perf.lines[0], sided_mouth(perf)
        return lambda a, b: mouth[int(a * acting.FPS):int(b * acting.FPS) + 1], line["t0"], line["t1"]
    frames, t0, t1 = run("[걱정 0.6] 달콤한 낮잠 자고 개운하게 일어나길 바랄게 ㅎㅎ")
    assert max(frames(t0 + 0.3, t1 - 1.2)) < 0.06, "the words"
    assert max(frames(t1 - 0.8, t1 + 0.2)) >= 0.5, "the laugh"
    assert max(frames(t1 + 0.7, t1 + 1.0)) < 0.05, "let go"
    frames, t0, t1 = run("[걱정 0.6] 하하 그래도 괜찮아 정말 다행이다.")
    assert max(frames(t0, t0 + 0.8)) >= 0.4, "the laugh at the start"
    assert max(frames(t0 + 1.6, t1)) < 0.06, "the words after it"


def test_a_laughing_act_with_no_laugh_written_smiles_to_one_side_as_the_words_end():
    """The act of laughing over a worried face with no ㅎㅎ in the words (the model's): the one-sided smile comes as the
    words end, not over them."""
    beat = {"emotion": "worry", "intensity": 0.7, "cue": "none", "face": "worry", "act": "laugh", "sure": 0.9}
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "그래도 다 잘 풀릴 거라고 생각해.", "beats": [beat]}]})
    assert perf.lines[0]["acted"][0]["bitter"]
    mouth, (t0, t1) = sided_mouth(perf), (perf.lines[0]["t0"], perf.lines[0]["t1"])
    frames = lambda a, b: mouth[int(a * acting.FPS):int(b * acting.FPS) + 1]  # noqa: E731
    assert max(frames(t0 + 0.3, t1 - 1.2)) < 0.06 and max(frames(t1 - 0.3, t1 + 0.4)) >= 0.4


def test_the_new_faces_and_pairs_have_recipes():
    """단호 and 체념 (channels only), the act of pleading, and what two together do: an
    unamused face teasing sneers (a smirk, no wink)."""
    import face_channels as fc
    for tag, feel, channel in (("단호", "firm", "press_lips"), ("체념", "resigned", "lid_heavy")):
        perf = acting.perform({"lines": [{"speaker": "bot", "text": f"[{tag}:1.0] 그렇게 하기로 했어."}]})
        assert max(p.get(fc.EXPR + feel, 0) for p in perf.poses()) > 0.9 and channel in acting.EXPRESSIONS[feel].extra
    sneer = acting.recipe("unamused", "tease")
    assert sneer["wink"] is False and any(ch == "smirk" for _, ch, _, _ in sneer["held"])
    assert "plead" in acting.ACTS and acting.recipe("sulky", "plead")["eye_contact"]


def test_a_feeling_held_in_is_worn_low_with_nothing_but_the_face():
    """The model's "hold": the face at HOLD_FACE of its level, no mark (on its word either), no gesture, no motion
    whole, the eyes down and aside while it is said."""
    beat = {"emotion": "fear", "intensity": 1.0, "cue": "none", "face": "fear", "act": "none", "sure": 0.9}
    line = lambda **more: {"speaker": "bot", "text": "됐어, 진짜 무섭지만 그만하자.", "beats": [{**beat, **more}]}  # noqa: E731
    loud, held = acting.perform({"lines": [line()]}), acting.perform({"lines": [line(hold=True)]})
    assert loud.gestures and loud.marks and not held.gestures and not held.marks
    a, = held.lines[0]["acted"]
    assert a["hold"] and a["intensity"] == pytest.approx(0.6) and held.layers["look"].pulses["gaze_y"]


def test_a_feeling_rising_from_mild_to_strong_comes_on_again_and_a_slow_line_is_cut_short():
    """A sigh wears the feeling mildly, the next sentence says it strongly: its mark comes then. A line shown at once
    is measured at its feeling's pace: a tired one of three short sentences is acted in short, within 6 s."""
    beats = [{"emotion": "tired", "intensity": v, "cue": "none"} for v in (0.4, 0.7, 0.4)]
    line = {"speaker": "bot", "text": "아. 오늘 진짜 너무 힘드네. 배고 가픈데 뭐 먹지?", "beats": beats}
    perf = acting.perform({"lines": [line]})
    assert [m for _, m in perf.marks] == ["zzz"] and perf.lines[0]["acted"][1]["mark"] == "zzz"
    short = acting.perform({"lines": [line], "at_once": True})
    assert [b.text for b in short.beats] == ["오늘 진짜 너무 힘드네.", "배고 가픈데 뭐 먹지?"] 
    assert short.duration - short.lines[0]["t0"] <= 6.0 < perf.duration - perf.lines[0]["t0"]  # (from the line's start)


def test_a_link_is_one_piece_and_is_not_said():
    """A link's or an address's dots end no sentence, and it has no syllables: the words beside it are what is said."""
    assert acting.sentences_of("https://a.b.com/x.y?z=1 이거 봐.") == ["https://a.b.com/x.y?z=1 이거 봐."]
    assert acting.sentences_of("메일은 me.kim@test.co.kr 로 줘. 고마워!") == ["메일은 me.kim@test.co.kr 로 줘.", "고마워!"]
    assert acting.sentences_of("naver.com 들어가 봐. 봤어?") == ["naver.com 들어가 봐.", "봤어?"]
    said = acting.perform({"lines": [{"speaker": "bot", "text": "이거 봐."}]}).beats[0]
    linked = acting.perform({"lines": [{"speaker": "bot", "text": "https://example.com/a/very/long/path.html 이거 봐."}]}).beats[0]
    assert linked.end - linked.start == pytest.approx(said.end - said.start, abs=0.15)
    alone = acting.perform({"lines": [{"speaker": "bot", "text": "https://example.com/a.b"}]})
    assert alone.lines[0]["chars"][-1][0] == len("https://example.com/a.b")  # shown whole, nothing said


def test_emoji_say_a_feeling():
    """A message of emoji alone is acted: its face held a moment, the mouth still, a laugh bouncing; three of one at
    its strongest (tears run); in a sentence the rules find no feeling in, the emoji's face; an unknown one: nothing."""
    perf = acting.perform({"lines": [{"speaker": "bot", "text": "😂😂"}]})
    a, = perf.lines[0]["acted"]
    assert a["emotion"] == "laugh" and a["emoji"] and len(perf.layers["body"].pulses["bounce"]) == 3
    assert max(sum(abs(p.get(ch, 0)) for ch in acting.MOUTH_CHANNELS) for p in perf.poses()) < 0.05
    cry = acting.perform({"lines": [{"speaker": "bot", "text": "😭😭😭"}]})
    assert cry.lines[0]["acted"][0]["intensity"] == 1.0 and {n for _, _, n in cry.effects} == {"welling", "tears"}
    assert acting.perform({"lines": [{"speaker": "bot", "text": "👍"}]}).layers["head"].pulses["head_pitch"]
    assert not acting.perform({"lines": [{"speaker": "bot", "text": "🍕"}]}).beats
    assert acting.perform({"lines": [{"speaker": "bot", "text": "내일 봐 🥰"}]}).beats[0].emotion == "love"
    both = acting.chat_motions({"lines": [{"who": "me", "text": "😂😂"}, {"who": "other", "text": "왜 웃어?"}]})
    assert both["me"][1].lines[0]["t1"] == pytest.approx(both["other"][1].lines[0]["t1"])


def test_the_same_judgement_is_not_acted_the_same_way_twice():
    """VARY_*: the same words said again close with another of the head's moves, beat on another word or none, and
    look aside another way; the same script is acted the same way every time; a question chooses none, and a lean
    stays well below a question's tilt."""
    calm = "[잔잔함] 어제 친구랑 같이 동네 공원에 갔었어. 날씨가 좋아서 한참 걷다가 왔어."
    script = {"lines": [{"speaker": "bot", "text": calm}] * 12}
    perf = acting.perform(script)
    drawn = [a["vary"] for line in perf.lines for a in line["acted"]]
    assert drawn == [a["vary"] for line in acting.perform(script).lines for a in line["acted"]]
    assert {v["end"] for v in drawn if "end" in v} == {"nod", "tilt", "double"}
    # (a large move, now and then: all but an exclamation's)
    assert {v["move"] for v in drawn if "move" in v} == set(acting.VARY_MOVES) - {"chin_up"}
    assert len({v.get("beat") for v in drawn}) >= 3  # (other words, and none)
    # (the eyes away more than one way: a glance's VARY_LOOKS, a large move's)
    assert len({where for v in drawn for where in v["looks"]} | {v["move"] for v in drawn if v.get("move", "").startswith("look")}) >= 3
    # (a close's lean below a question's tilt; a tilt held, a large move, as far as the rig's)
    assert acting.VARY_TILT < 0.6 * acting.BEHAVIORS["calm"].head
    worst = max(abs(perf.pose(k / acting.FPS).get("head_tilt", 0.0)) for k in range(int(perf.duration * acting.FPS)))
    assert 0.5 < worst < max(v for _, v in acting.VARY_TILT_HOLD) + 0.1
    asked = acting.perform({"lines": [{"speaker": "bot", "text": "[잔잔함] 내일 같이 공원에 갈래?"}]})
    assert "end" not in asked.lines[0]["acted"][0]["vary"]


def test_a_box_in_both_arms_does_not_bend(item_rigs):
    """fixes.json heldWhole: one piece on root. Taken for a tail, the letters on the box swung as the avatar idled."""
    _, rig, _, owned = item_rigs("bddeco", "item016")
    assert {(p["bone"], p["name"] in rig.skins) for p in rig.parts if p["name"] in owned} == {("root", False)}


def test_an_item_in_front_of_the_head_keeps_its_arm_copies_in_their_tiers():
    """front_bddeco is 870 since catalog 0.54: its forearm copy came over the hoods, its upper arm's over the forearms."""
    import catalog_rig
    band = catalog_rig.arm_front_band
    assert band(870, 0) < band(135, 1) and band(870, 1) < band(0, 2) and band(870, 2) < band(0, 3)
