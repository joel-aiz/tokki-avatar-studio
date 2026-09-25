"""The actor's expressions (pipeline/expressions.py): the emotion motions' faces, extended."""
import pytest

import acting
import expressions
import face_channels as fc
import motions as motion_defs

WITH_MOTION = [n for n, e in expressions.EXPRESSIONS.items() if e.motion]


def test_the_acting_emotions_are_the_expressions():
    assert set(acting.LABELS) == set(expressions.EXPRESSIONS)
    assert set(acting.KEYWORDS) <= set(expressions.EXPRESSIONS)
    assert {e.motion for e in expressions.EXPRESSIONS.values() if e.motion} <= {m().name for m in motion_defs.ALL}


@pytest.mark.parametrize("name", WITH_MOTION)
def test_an_expression_is_its_motions_face_at_its_frame(name):
    """The face tracks (lids, brows, mouth...) at the frame, never the motion's marks, arms or blinks."""
    e = expressions.EXPRESSIONS[name]
    m = expressions.motion(e.motion)
    on, off = m.face_span
    assert on <= expressions.frame_of(e) <= off  # held, not on the way in or out
    face = expressions.face(name)
    assert face["morphs"] or face["opacity"], name
    assert set(face["morphs"]) <= expressions.FACE_MORPHS
    assert set(face["opacity"]) <= expressions.FACE_OPACITY
    assert set(face["bones"]) <= expressions.FACE_BONES
    for part, target in (t.split(":") for t in expressions.ALWAYS_DROP):
        assert target not in face["morphs"].get(part, {})


def test_a_pose_of_an_expression_is_the_motions_face():
    """An expression at full weight sets what its motion sets (its extras on top); half weight half of it."""
    c = fc.controls({fc.EXPR + "angry": 1.0})
    angry = expressions.motion("angry")
    f = expressions.frame_of(expressions.EXPRESSIONS["angry"])
    assert c.morphs["lids"]["angry"] == pytest.approx(float(angry.morphs["lids"]["angry"].value(f)))
    assert c.tints["skin"][1] == pytest.approx(float(angry.tints["skin"][1].value(f)))
    half = fc.controls({fc.EXPR + "angry": 0.5})
    assert half.morphs["lids"]["angry"] == pytest.approx(c.morphs["lids"]["angry"] / 2)
    assert c.opacity["drawn_teeth"] == 100  # a grimace shows the teeth
    assert fc.controls({fc.EXPR + "think": 1.0}).opacity["drawn_teeth"] == 0  # pushed aside, the motion hides them


@pytest.mark.parametrize("name", ["tired", "bored", "angry", "sulky", "tease"])
def test_a_weaker_expression_lowers_its_lids_less_but_never_fades_them(name):
    """The lid plates of an expression at 75% are opaque (a see-through lid showed the pupil through it
    in 피곤함 and 지루함): how far down is the lids' shape, not their opacity; a blush fades."""
    c = fc.controls({fc.EXPR + name: 0.75})
    for part in expressions.LIDDED | expressions.SWAPPED:
        if part in c.opacity:
            assert c.opacity[part] in (0, 100), (part, c.opacity[part])


def test_the_lids_never_come_down_past_the_eye():
    """Lid shapes add up to shut (1) at most, even with a blink on bored lids (1.8 slid them below the eye),
    and a blink only goes down from where the lids are (through "half" it first lifted heavy lids)."""
    import json
    from pathlib import Path
    samples = json.loads((Path(__file__).resolve().parent.parent / "catalog" / "acting_samples.json").read_text())
    for s in samples["samples"]:
        for pose in acting.perform(s).poses():
            lids = fc.controls(pose).morphs.get("lids", {})
            assert sum(w for t, w in lids.items() if t != "open") <= 1 + 1e-9, (s["id"], lids)
    shut = lambda b: sum(w for t, w in fc.controls({fc.EXPR + "bored": 0.75, "blink": b}).morphs["lids"].items()
                         if t != "open")
    downs = [shut(b / 10) for b in range(11)]
    assert all(b >= a - 1e-9 for a, b in zip(downs, downs[1:])), downs  # never back up on the way down


def test_joy_keeps_the_eyes_open():
    """A grin held through a sentence with the smile motion's "^ ^" would read as eyes shut."""
    c = fc.controls({fc.EXPR + "joy": 1.0})
    assert c.opacity.get("eye_arcs", 0) == 0 and c.opacity.get("eye", 100) == 100


def test_unknown_expressions_are_refused():
    with pytest.raises(AssertionError):
        fc.controls({fc.EXPR + "no_such_feeling": 1.0})
