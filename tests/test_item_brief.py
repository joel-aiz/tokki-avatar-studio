"""The 아이템 tab's brief (pipeline/item_brief.py): an item's settings said as parts with chips, turned back into
settings with no AI."""
import io
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import accessories  # noqa: E402
import item_brief  # noqa: E402
import studio_server  # noqa: E402


def layers_of(catalog, item):
    return studio_server.item_layers(catalog, studio_server.item_slot(catalog, item), item)


def test_every_saved_items_settings_come_back_through_its_brief(catalog):
    """The card of the settings as they are, saved untouched, writes them as they were: a code kind kept with its
    own ids (a group's, the whole item's), an own move with its exact amount, the code's drawn effects and tail kept."""
    for item, rules in accessories.load().items():
        layers = layers_of(catalog, item)
        brief, fixes = item_brief.clean_brief(item_brief.brief_of_rules(rules, layers), item_brief.elements_of(layers),
                                              rules)
        got, more = item_brief.rules_of(item, brief, layers, rules)
        assert (got, fixes, more) == (rules, [], []), item


def test_a_brief_part_becomes_the_items_own_move(catalog):
    layers = layers_of(catalog, "backitem004")
    rules = accessories.load()["backitem004"]
    elements = item_brief.elements_of(layers)
    part = {"name": "왼쪽 날개", "elements": [1], "side": "L", "move": "tilt", "keep": "flap_L", "strength": "strong",
            "repeat": "loop", "from": 0, "to": 30, "count": 1, "pivot": "right", "reverse": False}
    keep = {**part, "name": "오른쪽 날개", "side": "R", "move": "keep", "keep": "flap_R"}
    brief, fixes = item_brief.clean_brief({"note": "", "parts": [part, keep], "impossible": []}, elements, rules)
    got, more = item_brief.rules_of("backitem004", brief, layers, rules)
    assert fixes == [] and more == []
    assert got == {"u_backitem004_1": {"ids": ["Union"], "side": "L", "move": {
                       "type": "tilt", "amount": 14.4, "from": 0, "to": 30, "count": 1, "once": False, "pivot": "right",
                       "reverse": False}},
                   "flap_R": rules["flap_R"]}  # (the right wing stays the code's: shared with the other wings)
    # a part on the same side as an earlier one is left out (split would give it to the first), said
    twice = {"note": "", "parts": [part, {**part, "name": "또", "move": "float"}], "impossible": []}
    got, more = item_brief.rules_of("backitem004", item_brief.clean_brief(twice, elements, rules)[0], layers, rules)
    assert list(got) == ["u_backitem004_1"] and "또" in more[0]


def test_a_brief_is_fitted_and_what_cannot_be_is_refused(catalog):
    layers = layers_of(catalog, "headwear029")
    rules = accessories.load()["headwear029"]
    elements = item_brief.elements_of(layers)
    base = {"name": "귀", "elements": [1, 99], "side": "L", "move": "keep", "keep": "nope", "strength": "normal",
            "repeat": "once", "from": 50, "to": 70, "count": 3, "pivot": "bottom", "reverse": False}
    brief, fixes = item_brief.clean_brief({"note": "x" * 400, "parts": [base, {**base, "elements": [99]}],
                                           "impossible": [{"asked": "꼬리", "why": "그림에 없음"}]}, elements, rules)
    assert len(brief["note"]) == item_brief.NOTE_MAX and brief["impossible"] == [{"asked": "꼬리", "why": "그림에 없음"}]
    part, = brief["parts"]  # (the one with no element there is: left out)
    assert part["elements"] == [1] and part["move"] == "tilt" and part["keep"] == ""
    assert (part["from"], part["to"], part["count"]) == (50, 60, 1)
    # (the first: 99 dropped, the kind it keeps unknown, keep made a tilt, the end, the count; the second: 99 dropped,
    # then no element left: left out)
    assert len(fixes) == 7
    for bad in ({"parts": "x"}, {"parts": [{**base, "move": "spin"}]}, {"parts": [{**base, "side": "M"}]},
                {"parts": [{**base, "elements": "1"}]}, {"parts": [{**base, "reverse": "no"}]},
                {"parts": [{**base, "move": "tilt", "from": 1.5}]}, []):
        with pytest.raises(ValueError):
            item_brief.clean_brief(bad, elements, rules)


def test_an_own_move_kept_keeps_its_numbers(catalog):
    layers = layers_of(catalog, "backitem004")
    own = {"u_backitem004_1": {"ids": ["Union"], "move": {"type": "float", "amount": 7, "from": 2, "to": 22}}}
    part = {"name": "날개", "elements": [1], "side": "", "move": "keep", "keep": "u_backitem004_1", "strength": "weak",
            "repeat": "loop", "from": 0, "to": 20, "count": 1, "pivot": "center", "reverse": False}
    brief, _ = item_brief.clean_brief({"parts": [part]}, item_brief.elements_of(layers), own)
    got, _ = item_brief.rules_of("backitem004", brief, layers, own)
    assert got["u_backitem004_1"]["move"]["amount"] == 7 and got["u_backitem004_1"]["move"]["from"] == 2


def test_the_picture_numbers_every_element(catalog):
    layers = layers_of(catalog, "headwear029")
    elements = item_brief.elements_of(layers)
    pic = Image.open(io.BytesIO(item_brief.item_picture(catalog, "headwear", "headwear029", elements)))
    assert pic.format == "PNG" and max(pic.size) == item_brief.PICTURE_SIDE
    system, content = item_brief.build_messages("귀를 까딱", "headwear029", layers, accessories.load()["headwear029"],
                                                b"png")
    assert "keep" in system and content[0]["type"] == "image" and "Request: 귀를 까딱" in content[1]["text"]
    assert '"keep": "ear_L"' in content[1]["text"]
