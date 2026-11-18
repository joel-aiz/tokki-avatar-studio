"""The 헤어 tab's plan (연출안) of a hair's bending (pipeline/hair_plan.py): each part's follow and wind said in
sentences with choices of strength, removed or commented on, turned back into the hair's settings with no AI."""
import copy

import pytest

import hair_motion
import hair_plan
import item_plan

PLACES = {"front": [1], "back": [2]}
FRONT_ONLY = {"front": [1]}


def cleaned(settings, places=PLACES):
    plan, fixes = hair_plan.clean_plan(hair_plan.plan_of_settings(settings, places), places, settings)
    return plan, fixes


def ai_item(part, kind, strengths=("normal",), on=0, **more):
    return {"id": f"{part}_{kind}", "title": "x", "summary": "", "details": [], "part": part, "kind": kind, "key": False,
            "options": [{"id": s, "label": hair_plan.STRENGTH_LABELS.get(s, s), "about": "", "on": i == on, "strength": s}
                        for i, s in enumerate(strengths)], **more}


def test_the_default_settings_are_a_follow_card_per_part():
    plan, fixes = cleaned(hair_motion.DEFAULT)
    assert fixes == []
    assert [i["title"] for i in plan["items"]] == ["앞머리 · 따라 출렁", "뒷머리 · 따라 출렁"]
    front = plan["items"][0]
    assert front["base"] is True and front["part"] == "front" and front["kind"] == "follow"
    assert front["elements"] == [1] and front["side"] == "" and front["source"]["kind"] == "front_follow"
    assert len(front["options"]) == 1
    o = front["options"][0]
    assert o["label"] == "지금 그대로" and o["on"] is True and o["move"] == {"strength": "normal"}
    assert o["said"] == hair_plan.describe("front", "follow", "normal")
    assert hair_plan.describe("back", "wind", "strong").startswith("모션마다 한 번 바람이 불어 뒷머리 끝이 크게")
    assert cleaned(hair_motion.DEFAULT, FRONT_ONLY)[0]["items"][0]["title"] == "앞머리 · 따라 출렁"
    assert len(cleaned(hair_motion.DEFAULT, FRONT_ONLY)[0]["items"]) == 1
    assert cleaned(hair_motion.DEFAULT, {})[0]["items"] == []


@pytest.mark.parametrize("settings", [
    hair_motion.DEFAULT,
    {"back": {"follow": "normal", "wind": "weak"}},
    {"front": {"follow": "off"}},
    {"front": {"follow": "strong", "wind": "strong"}, "back": {"follow": "weak", "wind": "normal"}},
])
def test_a_card_comes_back_to_its_settings(settings):
    plan, _ = cleaned(settings)
    assert hair_plan.settings_of_plan(plan, PLACES) == hair_motion.clean_settings(settings)


def test_removing_turns_off():
    plan, _ = cleaned({"back": {"wind": "weak"}})
    by = {i["id"]: i for i in plan["items"]}
    by["front_follow"]["removed"] = True
    by["back_wind"]["removed"] = True
    got = hair_plan.settings_of_plan(plan, PLACES)
    assert got["front"] == {"follow": "off", "wind": None} and got["back"] == {"follow": "normal", "wind": None}
    # a part that does not bend keeps the default (nothing to write for it)
    assert hair_plan.settings_of_plan(cleaned(hair_motion.DEFAULT, FRONT_ONLY)[0], FRONT_ONLY)["back"] == \
        hair_motion.DEFAULT["back"]


def test_the_ais_answer_is_fitted():
    answer = {"read": "뒷머리를 크게", "asks": [], "items": [
        ai_item("front", "follow", ("weak", "strong"), on=None),          # no option on: the first
        ai_item("back", "wind"),                                         # a hair with no back: left out
        dict(ai_item("front", "follow"), id="again"),                    # the same part and move twice: the second out
        ai_item("front", "wind", ("weak", "normal", "strong", "weak")),   # four choices: three kept
        dict(ai_item("front", "wind"), id="w2", elements=[9])]}          # (elements are the server's)
    plan, fixes = hair_plan.clean_plan(answer, FRONT_ONLY, hair_motion.DEFAULT)
    assert [(i["part"], i["kind"]) for i in plan["items"]] == [("front", "follow"), ("front", "wind")]
    follow, wind = plan["items"]
    assert [o["on"] for o in follow["options"]] == [True, False] and follow["base"] is True
    assert len(wind["options"]) == 3 and wind["base"] is False and wind["source"]["kind"] == ""
    assert all(i["elements"] == [1] for i in plan["items"])
    assert len(fixes) >= 4, fixes
    for bad in ({"items": [ai_item("front", "follow", ("huge",))]}, {"items": [dict(ai_item("front", "follow"), part="side")]},
                {"items": [dict(ai_item("front", "follow"), kind="spin")]}, {"items": "x"}, []):
        with pytest.raises(ValueError):
            hair_plan.clean_plan(bad, PLACES, hair_motion.DEFAULT)


def test_asks_are_cleaned_as_items_asks():
    answer = {"items": [ai_item("front", "follow")], "asks": [{"asked": "한 가닥만", "why": "그림이 한 덩어리입니다",
                                                               "ways": [{"id": "all", "label": "앞머리 전체", "about": "", "adds": False}]}]}
    plan, _ = hair_plan.clean_plan(answer, PLACES, hair_motion.DEFAULT)
    assert [w["id"] for w in plan["asks"][0]["ways"]] == ["all", item_plan.SKIP]
    assert item_plan.plan_block(plan) == item_plan.PICK_WAY
    plan["asks"][0]["picked"] = "all"
    assert item_plan.plan_block(plan) == ""
    back, _ = hair_plan.clean_plan(plan, PLACES, hair_motion.DEFAULT)  # (a cleaned plan back, as the page sends it)
    assert back == plan


def test_a_refine_keeps_what_has_no_comment():
    card, _ = cleaned(hair_motion.DEFAULT)
    card["items"][1]["comment"] = "더 크게"
    answer, _ = hair_plan.clean_plan({"items": [dict(ai_item("front", "follow", ("weak",)), id="front_follow"),
                                                dict(ai_item("back", "follow", ("strong",)), id="back_follow")]},
                                     PLACES, hair_motion.DEFAULT)
    got = item_plan.keep_uncommented(answer, card, True)
    assert got["items"][0] == card["items"][0]  # (no comment: as the designer left it)
    assert got["items"][1]["revised"] is True and got["items"][1]["options"][0]["move"] == {"strength": "strong"}


def test_the_ai_is_told_the_parts_and_settings():
    settings = {"back": {"wind": "weak"}}
    card, _ = cleaned(settings)
    system, content = hair_plan.build_messages("바람에 날리게", "hair017", PLACES, settings, b"PNG", card, "처음 요청")
    text = content[-1]["text"]
    assert content[0]["type"] == "image"
    assert "front: elements [1]" in text and "back: elements [2]" in text and '"wind": "weak"' in text
    assert "Request: 바람에 날리게" in text and "처음 요청" in text and '"said"' not in text and '"base"' not in text
    assert all(w in system for w in ("follow", "wind", "weak", "normal", "strong"))


def test_the_fake_answer_is_the_settings():
    settings = {"front": {"follow": "strong"}}
    fake = hair_plan.fake_plan(settings, PLACES)
    assert fake["read"].startswith("연결 방식 fake")
    plan, _ = hair_plan.clean_plan(copy.deepcopy(fake), PLACES, settings)
    assert hair_plan.settings_of_plan(plan, PLACES) == hair_motion.clean_settings(settings)


def test_a_part_whose_follow_is_off_keeps_its_item_to_turn_it_on_again():
    """Every part that bends has its follow item on the card (spec 6.2): one turned off comes taken out (✕), and
    put back (되돌리기) it follows again."""
    off = {"front": {"follow": "off"}}
    plan, _ = cleaned(off)
    front = next(i for i in plan["items"] if i["id"] == "front_follow")
    assert front["removed"] is True and front["base"] is False and front["source"]["kind"] == ""
    assert hair_plan.settings_of_plan(plan, PLACES)["front"]["follow"] == "off"
    front["removed"] = False
    assert hair_plan.settings_of_plan(plan, PLACES)["front"]["follow"] == "normal"
    _, content = hair_plan.build_messages("x", "hair017", PLACES, off, b"PNG")
    assert '"front_follow"' not in content[-1]["text"]  # (its moves now: not one turned off)
    assert all(i["part"] != "front" or i["kind"] != "follow" for i in hair_plan.fake_plan(off, PLACES)["items"])


def test_a_way_never_adds_a_part_to_a_hair():
    """A hair has nothing more to add (its parts are its layers): a way the AI says adds one is taken as one that does
    not, so picking it never stops the save with 「다시 다듬기」."""
    answer = {"items": [ai_item("front", "follow")], "asks": [{"asked": "한 가닥만", "why": "그림이 한 덩어리입니다",
                                                               "ways": [{"id": "lock", "label": "옆머리 한 가닥", "about": "",
                                                                         "adds": True}]}]}
    plan, _ = hair_plan.clean_plan(answer, PLACES, hair_motion.DEFAULT)
    assert all(w["adds"] is False for w in plan["asks"][0]["ways"])
    plan["asks"][0]["picked"] = "lock"
    assert item_plan.plan_block(plan) == ""
