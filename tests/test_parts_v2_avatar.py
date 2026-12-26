"""The face, hair and accessories of 편집's avatar for the 리깅 테스트 page (pipeline/parts_v2_avatar.py)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pipeline")]
import catalog_rig  # noqa: E402
import motions  # noqa: E402
import parts_v2_avatar  # noqa: E402
import studio_server  # noqa: E402
from catalog_model import Catalog  # noqa: E402
from test_motion_create_server import _raw, server  # noqa: E402,F401  (the studio in this process)


@pytest.fixture(scope="module")
def layers():
    catalog, rigs = Catalog(), {}
    head_box = catalog_rig.reference_head_box(catalog)
    return lambda selection, motion=None: parts_v2_avatar.avatar(catalog, selection, motion or motions.idle(), head_box, rigs)


def test_each_item_hangs_on_its_bone_back_to_front(layers):
    got = layers({"faceexpression": "faceexpression002-01", "faceitem": "faceitem002", "bditem": "backitem003"})["layers"]
    assert [l["band"] for l in got] == sorted(l["band"] for l in got)
    assert {(l["slot"], l["bone"], l["turn"]) for l in got} >= {
        ("base", "head", False), ("hair", "head", False), ("faceexpression", "head", True), ("faceitem", "head", True),
        ("bditem", "torso", False)}


@pytest.mark.parametrize("item, bones, held", [
    ("item013", {"both"}, {"LR"}),             # a barbell: one piece, gone while either arm moves
    ("item021", {"foreR"}, {"R"}),             # a bat: while its own arm does
    ("item002", {"foreL", "foreR"}, {None}),   # gloves are worn: they go with the hands
])
def test_what_a_hand_holds_names_the_arms_that_hide_it(layers, item, bones, held):
    got = [l for l in layers({"bddeco": item})["layers"] if l["slot"] == "bddeco"]
    assert ({l["bone"] for l in got}, {l["held"] for l in got}) == (bones, held)


def test_a_barbell_is_one_piece_all_through_the_idle(layers):
    """(the idle sways each hand's half by its own: the bar and the plates came apart)"""
    def moves(item):
        return [v for l in layers({"bddeco": item})["layers"] if l["slot"] == "bddeco" for v in l["values"] if len(v["u"]) > 1]
    assert moves("item013") == [] and moves("item021")


def test_the_skin_colour_reaches_the_face_and_its_blush(layers):
    def face(selection):
        d = layers(selection, motions.angry())
        layer = next(l for l in d["layers"] if l["slot"] == "base")
        return d["skin"], json.dumps(layer)
    (skin, drawn), (other, drawn_other) = face({}), face({"faceexpression_palette": "skincolor005"})
    assert skin != other and drawn != drawn_other


def test_the_page_asks_with_a_selection_and_a_known_motion(server):  # noqa: F811
    assert "/api/rig-test/avatar" in studio_server.MOTION_POSTS

    def send(body):
        return _raw(server, "POST", "/api/rig-test/avatar", json.dumps(body).encode(), {"Content-Type": "application/json"})
    for bad in ([], {"selection": {}, "motion": "nope"}, {"selection": {}, "motion": ["idle"]}, {"selection": [], "motion": "idle"}):
        assert send(bad)[0] == 400
    code, said = send({"selection": {}, "motion": "idle"})
    assert code == 200 and said["layers"], said


def test_the_page_draws_it_over_the_backdrop_and_hides_a_barbell_as_the_arms_move(server):  # noqa: F811
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_test_avatar.js"), f"{server.base}/rig_test/index.html"],
                          check=True, capture_output=True, text=True, cwd=ROOT)
    got = json.loads(done.stdout)
    assert got["errors"] == []
    frames = got["out"]["frames"]
    assert all(over for worn in frames for _, over in worn), frames  # (the back hair was drawn under it: not seen)
    assert ["bddeco" in {slot for slot, _ in worn} for worn in frames] == [True, False, True]
    assert all({"hair", "bditem", "faceexpression"} <= {slot for slot, _ in worn} for worn in frames)
    assert got["out"]["again"] == [False, True, False]
    assert "양말 socks099" in got["out"]["note"]
    assert max(got["out"]["size"]) < 400_000, got["out"]["size"]  # (the preview stutters as a frame's drawing grows)


def test_a_barbells_plates_lie_on_its_bar_on_both_sides(layers):
    """(pieces of one height: the bar lay on the plates of the right)"""
    bar, plates = [l["template"] for l in layers({"bddeco": "item013"})["layers"] if l["slot"] == "bddeco"]
    assert 'id="front_bddeco_L"' in bar and 'id="front_bddeco_R"' in plates
