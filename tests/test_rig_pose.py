"""The 리깅 tab's pose (pipeline/rig_pose.py): one motion from the controls, rest at both ends."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import face_channels  # noqa: E402
import joint_rules  # noqa: E402
import motion_types  # noqa: E402
import motions  # noqa: E402
import rig_pose  # noqa: E402

ARM = {"shoulder": np.array([300.0, 400.0]), "elbow": np.array([310.0, 460.0]), "hand": np.array([315.0, 515.0]),
       "radius": 12.0}


def make(**body):
    return rig_pose.pose_motion(rig_pose.clean(body), ARM)


def test_a_motion_is_played_whole_and_sized_within_the_rules():
    """모션: one of the avatar's motions by its name, sized from rest (0.5 to 1.5, 1 without a name): the skeleton's
    turns only, the face, the marks and the graphics as the motion has them, within the joints' rules."""
    assert rig_pose.clean({"motion": "nod", "motion_size": 9})["motion_size"] == rig_pose.GESTURE_SIZE[1]
    assert rig_pose.clean({"motion_size": 0.5}) | {} == rig_pose.clean({}) and rig_pose.clean({})["motion"] is None
    for bad in (5, "", "x" * 81):
        with pytest.raises(ValueError):
            rig_pose.clean({"motion": bad})
    m = joint_rules.conform(motions.celebrate())
    assert rig_pose.sized(m, 1.0) is m
    big, small = rig_pose.sized(m, 1.5), rig_pose.sized(m, 0.5)
    peak = lambda mm, b: max(abs(float(v)) for _, v in mm.bones[b].rotate.keys)  # noqa: E731
    assert peak(small, "head") == pytest.approx(peak(m, "head") * 0.5) and peak(big, "head") == pytest.approx(peak(m, "head") * 1.5)
    assert peak(big, "forearm_R") <= joint_rules.limit("forearm_R")[1]  # (cut at the elbow's end)
    assert big.opacity is m.opacity and big.morphs is m.morphs and big.face_span == m.face_span
    assert all(big.bones[b] is m.bones[b] for b in m.bones if b not in rig_pose.SIZED_BONES)


def test_a_request_is_cleaned():
    got = rig_pose.clean({"face": {"smile": 3}, "arms": {"L": [20, -30], "R": [2, 999]}, "mode": "hold",
                          "legs": {"L": [99, -99], "R": [-5, 12]}})
    assert got["face"] == {"smile": 1.0} and got["mode"] == "hold"
    # the shoulders stay put (the upper arm's angle dropped), the elbows within reach (joint_rules)
    assert got["arms"] == {"L": [0.0, -30.0], "R": [0.0, rig_pose.FORE["R"][1]]}
    assert got["legs"] == {"L": [joint_rules.HIP_OUT, -joint_rules.KNEE], "R": [-5.0, 12.0]}
    # under a skirt: the avatar's own limits (the package's legLimits)
    skirt = rig_pose.clean({"legs": {"L": [15, 20], "R": [-15, -20]}, "leg_limits": {"hipOut": 5, "hipIn": 0, "knee": 10}})
    assert skirt["legs"] == {"L": [5.0, 10.0], "R": [-5.0, -10.0]}
    for bad in ({"face": {"nope": 1}}, {"marks": ["nope"]}, {"effects": ["nope"]}, {"gesture": "nope"},
                {"feel": {"nope": 1}}):
        with pytest.raises(ValueError):
            rig_pose.clean(bad)


def test_effects_in_one_place_are_one_at_a_time():
    """하트 눈 and 나선 눈 both take the pupils' place: not both at once. The tears run below the eyes, with either."""
    with pytest.raises(ValueError):
        rig_pose.clean({"effects": ["heart_eyes", "spiral_eyes"]})
    assert rig_pose.clean({"effects": ["heart_eyes", "tears"]})["effects"] == ["heart_eyes", "tears"]
    assert ["heart_eyes", "spiral_eyes"] in rig_pose.options()["exclusive"]["effects"]


def test_played_it_rests_at_both_ends():
    """Rest -> the pose -> rest, as every motion (docs/emotion-motion-guide.md 2): the first and last frames are the
    avatar at rest, whatever is set."""
    m = make(face={"smile": 1, "lid_flat": 1, "brow_angry": 1}, feel={"joy": 1}, look={"x": 1, "y": -1, "head": 1},
             marks=["bulb", "thought"], effects=["heart_eyes", "welling"], arms={"L": [8, 120], "R": [4, 140]},
             heart=True, gesture="hop")
    assert m.frames >= rig_pose.IN + rig_pose.HOLD + rig_pose.OUT
    for f in (0, m.frames):
        for bone, bm in m.bones.items():
            if bone in m.opacity and float(m.opacity[bone].value(f)) == 0:
                continue  # a hidden part's bone (the heart waits by the resting hand, unseen)
            if bm.rotate is not None:
                assert abs(float(bm.rotate.value(f))) < 0.01, (bone, f)
            if bm.translate is not None:
                assert np.allclose(bm.translate.value(f), 0, atol=0.01), (bone, f)
        for part, track in m.opacity.items():
            rest = face_channels.rest_opacity(part) if not part.startswith("held") else 100
            assert abs(float(track.value(f)) - rest) < 0.01, (part, f)
    mid = rig_pose.IN + 4
    assert float(m.bones["pupils"].translate.value(mid)[0]) > 0  # looking right meanwhile
    assert float(m.opacity["bulb"].value(mid + 10)) > 0  # a mark pops as the pose is in
    held = m.frames - rig_pose.OUT - 5  # an effect runs up to the pose starting back (no swap while it is held)
    assert float(m.opacity["heart_eyes"].value(held)) > 0
    assert float(m.opacity["eye_pupil"].value(held)) == 0  # the heart eyes take the pupils' place


def test_an_arm_folded_in_is_drawn_in_front_either_arm():
    m = make(arms={"R": [0, 150]}, mode="hold")
    assert float(m.opacity[motions.ARM_FRONT_TRACK].value(1)) == 100
    assert float(m.opacity[motions.ARM_FRONT_LINE_TRACK].value(1)) == 100
    assert float(m.bones["forearm_R"].rotate.value(1)) == 150
    left = make(arms={"L": [0, -90]}, mode="hold")  # the screen-left arm folds in the other way round, its own copies
    copies, line, _ = motions.ARM_FRONT_TRACKS["L"]
    assert float(left.bones["forearm_L"].rotate.value(1)) == -90
    assert float(left.opacity[copies].value(1)) == 100 == float(left.opacity[line].value(1))
    assert motions.ARM_FRONT_TRACK not in left.opacity
    raised = make(arms={"L": [0, 90]}, mode="hold")  # raised outward: beside the body, no copies
    assert all(t not in raised.opacity or float(raised.opacity[t].value(1)) == 0
               for t in (copies, motions.ARM_FRONT_TRACK))
    assert "upperarm_L" not in make(arms={"L": [8, 90], "R": [8, -90]}, mode="hold").bones  # the shoulders stay put


def test_the_legs_turn_at_the_hips_and_the_knees():
    m = make(legs={"L": [15, -20], "R": [-15, 20]}, mode="hold")
    assert [float(m.bones[b].rotate.value(1)) for b in ("thigh_L", "shin_L", "thigh_R", "shin_R")] == [15, -20, -15, 20]
    assert "thigh_L" not in make(mode="hold").bones


def test_the_hands_items_go_while_the_arms_move():
    m = make(arms={"R": [0, 140]})
    assert float(m.opacity[motions.HELD_R].value(0)) == 100
    assert float(m.opacity[motions.HELD_R].value(rig_pose.IN + 10)) == 0
    assert float(m.opacity[motions.HELD_R].value(m.frames)) == 100


def test_the_heart_follows_the_hand():
    """Drawn past the fingertips as the thanks lays the hand on the chest (THANKS_ARM): moved to where it is past them
    now, the way the forearm points (heart_at). The hand on the chest keeps it where it is drawn."""
    at = lambda m: np.array(m.bones["thanks_heart"].translate.value(1))  # noqa: E731
    laid = make(arms={"R": list(motions.THANKS_ARM)}, heart=True, mode="hold")
    assert np.allclose(at(laid), 0, atol=0.01)
    raised = make(arms={"R": [0, -110]}, heart=True, mode="hold")
    thanks = rig_pose.heart_at(ARM, *motions.THANKS_ARM)
    assert np.allclose(at(raised), rig_pose.heart_at(ARM, 0, -110) - thanks, atol=0.01)
    assert float(raised.opacity["thanks_heart"].value(1)) == 100
    # a hand down: past the fingertips, as far from the elbow as the forearm is long plus the reach
    hand, elbow = rig_pose._hand(ARM, 0, 0)
    heart = rig_pose.heart_at(ARM, 0, 0)
    assert np.isclose(np.linalg.norm(heart - elbow), np.linalg.norm(hand - elbow) + rig_pose.heart_reach(ARM))
    # a hand raised (한 손 들기, 만세): its middle on the fingertips (one hand radius past the hand's middle), up by
    # half its size
    hand, elbow = rig_pose._hand(ARM, 0, -110)
    heart = rig_pose.heart_at(ARM, 0, -110) + [0, rig_pose.heart_lift(ARM)]
    assert np.isclose(np.linalg.norm(heart - elbow), np.linalg.norm(hand - elbow) + ARM["radius"])
    # the wave's upright forearm: held where 한 손 들기 holds it, from the hand
    for fore in (-120, -150):
        hand, _ = rig_pose._hand(ARM, 0, fore)
        assert np.allclose(rig_pose.heart_at(ARM, 0, fore) - hand, rig_pose.heart_at(ARM, 0, -110) - rig_pose._hand(ARM, 0, -110)[0])
    # a gesture's arm (the wave) takes it along too
    waved = make(gesture="wave", heart=True)
    fore = lambda f: float(waved.bones["forearm_R"].rotate.value(f))  # noqa: E731
    f = max(range(waved.frames + 1), key=lambda f: abs(fore(f)))
    assert np.allclose(np.array(waved.bones["thanks_heart"].translate.value(f)),
                       rig_pose.heart_at(ARM, 0, fore(f)) - thanks, atol=0.01)


def test_the_fear_lines_are_held_grown():
    """무서움 선: the scared motion's gloom lines, held where they are whole (grown down, not growing)."""
    m = make(effects=["fear_lines"], mode="hold")
    assert float(m.opacity["gloom"].value(1)) == 100
    assert np.allclose(m.bones["gloom"].scale.value(1), [100, 100])


def test_the_sway_moves_the_body_not_the_arm_and_a_gesture_sizes():
    """살랑살랑: the body sways from side to side (the root), the head and the tail as in the wave, no arm (the
    팔·손 tab waves it). A gesture's size scales how far its bones go."""
    m = make(gesture="sway")
    turned = lambda m, bone: max(abs(float(m.bones[bone].rotate.value(f))) for f in range(m.frames + 1))  # noqa: E731
    moved = lambda m, bone: bone in m.bones and m.bones[bone].rotate is not None and turned(m, bone) > 1  # noqa: E731
    assert not moved(m, "forearm_R") and not moved(m, "upperarm_R") and moved(m, "head") and moved(m, "root")
    assert np.isclose(turned(make(gesture="sway", gesture_size=1.5), "head"), 1.5 * turned(m, "head"))
    assert rig_pose.clean({"gesture_size": 9})["gesture_size"] == rig_pose.GESTURE_SIZE[1]
    with pytest.raises(ValueError):
        rig_pose.clean({"gesture": "wave_body"})  # (what 살랑 was: the wave without its arm, the body still)


def test_an_avatar_whose_arms_stay_put_waves_with_its_body():
    """손 흔들기 on a special item or an animal suit is the sway (the arm's wave is taken out of its motions:
    motion_types.stripped); a person's wave turns the forearm and leaves the body on its feet."""
    req = rig_pose.clean({"gesture": "wave", "mode": "play"})
    swings = lambda m: max(abs(float(m.bones["root"].rotate.value(f))) for f in range(m.frames + 1)) \
        if "root" in m.bones and m.bones["root"].rotate is not None else 0.0  # noqa: E731
    person = rig_pose.pose_motion(req, ARM)
    assert "forearm_R" in person.bones and swings(person) < 1
    for kind in ("cat", "tub", "animal", "suit"):
        m = motion_types.stripped(rig_pose.pose_motion(req, ARM, kind), kind)
        assert swings(m) > 5 and "forearm_R" not in m.bones, kind
        same = motion_types.stripped(rig_pose.pose_motion(rig_pose.clean({"gesture": "sway", "mode": "play"}), ARM, kind), kind)
        assert np.isclose(swings(same), swings(m)), kind


def test_a_gesture_moves_the_body_not_the_face():
    m = make(gesture="hop", look={"x": 0.5, "y": 0})
    hop = motions.hop()
    assert m.frames >= hop.frames
    assert "root" in m.bones and any(abs(float(m.bones["root"].translate.value(f)[1])) > 5 for f in range(m.frames))
    # the eyes look where the joystick says, not where the hop's face looks
    assert all(abs(float(m.bones["pupils"].translate.value(f)[1])) < 1e-6 for f in range(m.frames + 1))


def test_the_options_name_what_it_offers():
    o = rig_pose.options()
    assert {"lid_flat", "mouth_flat", "gaze_x"} <= {c["name"] for c in o["channels"]}
    assert {"thought", "bulb", "sorry_drop"} <= set(o["marks"]) and "heart_eyes" in o["effects"]
    assert "unamused" in o["feelings"] and "neutral" not in o["feelings"]


def test_every_motion_keeps_the_joints_rules():
    """The shoulders stay put but for a breath's sway, the elbows, the hips and the knees turn within their ranges
    (joint_rules): every motion goes through joint_rules.conform, so one that asks for more is brought within them
    (the celebration's upper arms, 4 degrees out, to the sway)."""
    for make in motions.ALL:
        m = make()
        for bone, bm in m.bones.items():
            lim = joint_rules.limit(bone)
            if lim is None or bm.rotate is None:
                continue
            turned = [float(bm.rotate.value(f)) for f in range(m.frames + 1)]
            assert lim[0] - 0.01 <= min(turned) and max(turned) <= lim[1] + 0.01, (m.name, bone, min(turned), max(turned))
    assert joint_rules.limit("root") is None and joint_rules.limit("upperarm_L") == (-2.5, 2.5)
    still = motions.think()
    assert joint_rules.conform(still) is still  # within the rules already: the motion itself
    assert motions.BREATH_ARMS[0] == joint_rules.SHOULDER_SWAY
    over = rig_pose.pose_motion(rig_pose.clean({"gesture": "celebrate", "mode": "play"}), ARM)
    assert max(abs(float(over.bones["upperarm_L"].rotate.value(f))) for f in range(over.frames + 1)) <= 2.5 + 0.01


def test_what_a_hand_holds_is_rigged_live_whatever_its_stored_motions():
    """A wand in the screen-left hand made with the talk and the think alone (neither moves that arm, so it has no
    layers of its own in them) was drawn from its stored still picture, and stayed while the left arm moved in the
    리깅 tab. Its store entry names the tracks of what a hand holds ("held"): rigged live for a motion that has one."""
    import catalog_rig
    entry = {"motions": {"talk": {"own": False}, "think": {"own": False}}, "held": [motions.HELD_L]}
    src = ("bddeco", "item005")
    assert not catalog_rig.is_live(entry, src)
    assert catalog_rig.is_live(entry, src, tracks=make(arms={"L": [0, -90]}).opacity)
    assert not catalog_rig.is_live(entry, src, tracks=make(arms={"R": [0, 150]}).opacity)  # the right arm's leaves it
    assert not catalog_rig.is_live({"motions": {}}, ("hair", "hair001"), legs=True, tracks=catalog_rig.HELD_TRACKS)
    assert catalog_rig.is_live({"motions": {}}, ("shoes", "shoes001"), legs=True)  # what goes with a leg
    left = make(arms={"L": [0, -90]})
    assert float(left.opacity[motions.HELD_L].value(rig_pose.IN + 10)) == 0 and motions.HELD_R not in left.opacity
