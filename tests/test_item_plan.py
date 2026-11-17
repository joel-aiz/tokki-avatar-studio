"""The 악세사리 · 바디템 tabs' plan (pipeline/item_plan.py): an item's secondary motion said in sentences and choices,
turned into the item's settings with no AI."""
import copy
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import accessories  # noqa: E402
import item_brief  # noqa: E402
import item_plan  # noqa: E402
import studio_server  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def layers_of(catalog, item):
    return studio_server.item_layers(catalog, studio_server.item_slot(catalog, item), item)


def settings_of(item, plan, layers, rules):
    elements = item_brief.elements_of(layers)
    brief, fixes = item_brief.clean_brief(item_plan.brief_of_plan(plan), elements, rules)
    got, more = item_brief.rules_of(item, brief, layers, rules)
    return got, fixes + more


def move(kind="tilt", **kw):
    return {"move": kind, "strength": "normal", "repeat": "loop", "from": 0, "to": 20, "count": 1, "pivot": "bottom",
            "reverse": False, **kw}


def ai_item(id, title, elements, options, *, kind="", side="", key=False):
    """An item as the AI answers it (PLAN_SCHEMA's form)."""
    return {"id": id, "title": title, "summary": f"{title}이(가) 움직입니다 (0~0.67초)", "details": [],
            "source": {"kind": kind, "text": "새 움직임입니다"}, "elements": elements, "side": side, "key": key,
            "options": options}


def test_every_saved_items_settings_come_back_through_its_plan(catalog):
    """The card of the settings as they are (plan_of_rules), cleaned, saved untouched, writes them as they were; a
    cleaned plan cleans to itself; every part is the item's now (base) with the one choice 「지금 그대로」."""
    for item, rules in accessories.load().items():
        layers = layers_of(catalog, item)
        elements = item_brief.elements_of(layers)
        plan, fixes = item_plan.clean_plan(item_plan.plan_of_rules(rules, layers), elements, rules)
        again, more = item_plan.clean_plan(plan, elements, rules)
        got, last = settings_of(item, plan, layers, rules)
        assert (got, fixes, more, last, again) == (rules, [], [], [], plan), item
        for part in plan["items"]:
            assert part["base"] and [o["label"] for o in part["options"]] == ["지금 그대로"], item
            assert part["options"][0]["said"] and not part["key"] and not part["removed"], item


def test_a_choice_picked_becomes_the_items_own_move_and_a_part_removed_goes(catalog):
    layers = layers_of(catalog, "backitem004")
    rules = accessories.load()["backitem004"]
    elements = item_brief.elements_of(layers)
    answer = {"read": "왼쪽 날개만 크게", "asks": [], "items": [
        ai_item("left", "왼쪽 날개", [1], [{"id": "now", "label": "지금 그대로", "about": "", "on": False, "move": move("keep")},
                                       {"id": "big", "label": "크게 까딱", "about": "크게 들립니다", "on": True,
                                        "move": move("tilt", strength="strong", to=30, pivot="right")}],
                kind="flap_L", side="L", key=True),
        ai_item("right", "오른쪽 날개", [1], [{"id": "now", "label": "지금 그대로", "about": "", "on": True,
                                          "move": move("keep")}], kind="flap_R", side="R")]}
    plan, fixes = item_plan.clean_plan(answer, elements, rules)
    assert fixes == [] and [i["base"] for i in plan["items"]] == [True, True] and plan["items"][0]["key"] is True
    assert plan["items"][0]["options"][1]["said"] == "1초마다 오른쪽 끝을 기준으로 크게 까딱입니다 (0~1초)"
    assert plan["items"][1]["options"][0]["said"].startswith("지금의 「날개 파닥임」 움직임 그대로입니다")
    got, more = settings_of("backitem004", plan, layers, rules)
    assert more == [] and got == {"u_backitem004_1": {"ids": ["Union"], "side": "L", "move": {
        "type": "tilt", "amount": 14.4, "from": 0, "to": 30, "count": 1, "once": False, "pivot": "right",
        "reverse": False}}, "flap_R": rules["flap_R"]}
    plan["items"][1]["removed"] = True
    assert set(settings_of("backitem004", plan, layers, rules)[0]) == {"u_backitem004_1"}


def test_a_plan_is_fitted_and_what_cannot_be_is_refused(catalog):
    layers = layers_of(catalog, "headwear029")
    rules = accessories.load()["headwear029"]
    elements = item_brief.elements_of(layers)
    good = ai_item("ear", "귀", [1, 99], [{"id": "a", "label": "까딱", "about": "", "on": False, "move": move()},
                                         {"id": "a", "label": "둥실", "about": "", "on": False, "move": move("float")},
                                         {"id": "c", "label": "x", "about": "", "on": True, "move": move()},
                                         {"id": "d", "label": "y", "about": "", "on": True, "move": move()}],
                   kind="nope")
    plan, fixes = item_plan.clean_plan({"read": "x" * 400, "items": [good, {**good, "id": "ear", "elements": [99]}],
                                        "asks": [{"asked": "꼬리", "why": "그림에 없음",
                                                  "ways": [{"id": "skip", "label": "", "about": "", "adds": False},
                                                           {"id": "body", "label": "몸통 흔들기", "about": "",
                                                            "adds": False}]}]},
                                       elements, rules)
    item, = plan["items"]  # (the second: no element there is: left out)
    assert len(plan["read"]) == item_plan.MAX_READ and item["elements"] == [1] and item["source"]["kind"] == ""
    assert item["base"] is False and [o["id"] for o in item["options"]] == ["a", "a_2", "c"]  # (three at most)
    assert [o["on"] for o in item["options"]] == [False, False, True]  # (the first of those on)
    ask, = plan["asks"]
    assert [w["id"] for w in ask["ways"]] == ["body", "skip"] and ask["ways"][-1]["label"] == item_plan.SKIP_LABEL
    assert ask["picked"] is None
    assert any("99" in f for f in fixes) and any("nope" in f for f in fixes) and any("3개" in f for f in fixes)
    # (an item with no choice: left out, said; the answer is paid for, the rest of it is kept)
    empty, said = item_plan.clean_plan({"items": [{**good, "options": []}, {**good, "id": "two"}], "asks": []}, elements, rules)
    assert [i["id"] for i in empty["items"]] == ["two"] and any("선택지가 없어 뺌" in f for f in said), said
    for bad in ({"items": "x"}, [], {"items": [{**good, "side": "M"}]},
                {"items": [{**good, "options": [{"id": "a", "on": True, "move": move("spin")}]}]},
                {"items": [{**good, "key": "yes"}]}, {"items": [{**good, "elements": "1"}]}):
        with pytest.raises(ValueError):
            item_plan.clean_plan(bad, elements, rules)


def test_what_stops_a_save():
    plan = {"items": [], "asks": [{"asked": "꼬리", "why": "", "picked": None,
                                   "ways": [{"id": "tail", "adds": True}, {"id": "skip", "adds": False}]}]}
    assert item_plan.plan_block(plan) == item_plan.PICK_WAY
    plan["asks"][0]["picked"] = "tail"
    assert item_plan.plan_block(plan) == item_plan.REFINE
    plan["asks"][0]["picked"] = "skip"
    assert item_plan.plan_block(plan) == ""
    # (the page says the same, in the same order, after an item with no place to move)
    page = (ROOT / "catalog" / "studio" / "items.js").read_text()
    assert f'const ITEM_PICK_WAY = "{item_plan.PICK_WAY}"' in page and f'const ITEM_REFINE = "{item_plan.REFINE}"' in page


def test_a_refine_with_the_same_request_keeps_what_has_no_comment():
    def item(id, title, comment="", removed=False):
        return {"id": id, "title": title, "comment": comment, "removed": removed, "revised": False,
                "options": [{"id": "now", "on": True}]}
    card = {"read": "", "items": [item("a", "왼쪽", removed=True), item("b", "오른쪽", "더 크게"), item("c", "별", "없애기")],
            "asks": [{"asked": "꼬리", "picked": "body"}]}
    answer = {"read": "새로", "items": [item("a", "새 왼쪽"), item("b", "새 오른쪽"), item("d", "새 부분")],
              "asks": [{"asked": "꼬리", "picked": None, "ways": [{"id": "body"}, {"id": "skip"}]}]}
    got = item_plan.keep_uncommented(answer, card, True)
    assert [(i["id"], i["title"], i["removed"], i["revised"], i["comment"]) for i in got["items"]] == [
        ("a", "왼쪽", True, False, ""), ("b", "새 오른쪽", False, True, ""), ("c", "별", False, False, "없애기"),
        ("d", "새 부분", False, False, "")]
    assert got["asks"][0]["picked"] == "body" and answer["items"][0]["title"] == "새 왼쪽"  # (the answer not changed)
    assert item_plan.keep_uncommented(answer, card, False) is answer


def test_the_ai_is_told_the_plan_its_parts_and_a_refine():
    schema = item_plan.PLAN_SCHEMA
    item = schema["properties"]["items"]["items"]["properties"]
    assert not set(item) & {"removed", "comment", "revised", "base"} and "said" not in str(schema)
    assert item["options"]["items"]["properties"]["move"]["properties"]["move"]["enum"] == ["keep", *accessories.MOVES]

    def objects(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                yield s
            for v in s.values():
                yield from objects(v)
        elif isinstance(s, list):
            for v in s:
                yield from objects(v)
    assert all(o["required"] == list(o["properties"]) and o["additionalProperties"] is False for o in objects(schema))
    text = item_plan.system_text()
    for said in ('"key": true', "Answer each comment", "keep every item id", "「빼고 만들기」", '"keep"', "slow and calm"):
        assert said in text, said
    for k in accessories.MOVES:
        assert f'"{k}" ({accessories.MOVES[k]["label"]})' in text


def test_the_ai_is_shown_the_items_parts_now_and_the_card_to_refine(catalog):
    layers = layers_of(catalog, "headwear029")
    rules = accessories.load()["headwear029"]
    elements = item_brief.elements_of(layers)
    card, _ = item_plan.clean_plan(item_plan.plan_of_rules(rules, layers), elements, rules)
    card["items"][0]["comment"] = "더 천천히"
    system, content = item_plan.build_messages("귀를 까딱", "headwear029", layers, rules, b"png")
    assert system == item_plan.system_text() and content[0]["type"] == "image"
    text = content[1]["text"]
    assert "Request: 귀를 까딱" in text and '"kind": "ear_L"' in text and "The plan the designer has now" not in text
    _, content = item_plan.build_messages("귀를 까딱", "headwear029", layers, rules, b"png", card, "귀를 까딱")
    text = content[1]["text"]
    assert '"comment": "더 천천히"' in text and "said" not in text and '"base"' not in text
    assert "The request the plan was asked with" not in text
    _, content = item_plan.build_messages("귀를 크게", "headwear029", layers, rules, b"png", card, "귀를 까딱")
    assert "The request the plan was asked with: 귀를 까딱" in content[1]["text"]


def test_the_fake_answer_is_a_plan_the_server_takes(catalog):
    for item in ("backitem004", "headitem001"):  # (one with parts, one with none: its first element tilted)
        layers = layers_of(catalog, item)
        rules = accessories.load().get(item, {})
        plan, _ = item_plan.clean_plan(item_plan.fake_plan(rules, layers), item_brief.elements_of(layers), rules)
        assert plan["items"] and plan["read"].startswith("연결 방식 fake")


def test_the_sentences_of_the_moves():
    assert item_plan.describe(move("swing", strength="weak")) == "1초마다 아래를 기준으로 살짝 흔들립니다 (0~0.67초)"
    assert item_plan.describe(move("bounce", strength="strong", repeat="once", count=2, to=40, reverse=True)) == \
        "처음에 한 번, 크게 아래로 2번 통통 튑니다 (0~1.33초)"
    assert item_plan.describe(move("keep"), "ear_L").startswith("지금의 「귀 까딱임」 움직임 그대로입니다")
    assert item_plan.kind_label("u_backitem004_1") == "직접 만든 움직임"


def test_the_kinds_names_are_the_motion_tabs():
    """The card's kind names are motion.js's ACCESSORY_KINDS (the 아바타 tab's tooltip): one list in two languages."""
    page = (ROOT / "catalog" / "studio" / "motion.js").read_text()
    body = re.search(r"const ACCESSORY_KINDS = \{(.*?)\};", page, re.S).group(1)
    shown = dict(re.findall(r'(\w+): "([^"]+)"', body))
    assert shown == item_plan.KIND_LABELS


def test_a_cleaned_plan_from_the_page_keeps_the_designers_fields(catalog):
    layers = layers_of(catalog, "backitem004")
    rules = accessories.load()["backitem004"]
    elements = item_brief.elements_of(layers)
    plan, _ = item_plan.clean_plan(item_plan.plan_of_rules(rules, layers), elements, rules)
    edited = copy.deepcopy(plan)
    edited["items"][0].update(removed=True, comment="  더   천천히 ", revised=True)
    edited["items"][1]["options"][0]["said"] = "<b>아무 글</b>"  # (the server's own: written again)
    got, fixes = item_plan.clean_plan(edited, elements, rules)
    assert fixes == [] and got["items"][0]["removed"] and got["items"][0]["comment"] == "더 천천히"
    assert got["items"][1]["options"][0]["said"] == plan["items"][1]["options"][0]["said"]
