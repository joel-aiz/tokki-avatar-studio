"""The 악세사리 · 바디템 tabs' endpoints (tools/studio_server.py: item_motion_info, item_motion_preview,
item_motion_save, run_item_plan): an
item's own secondary motion edited apart from any avatar, previewed on the face, skin and hair of 편집's avatar, and
written to catalog/accessory_parts.json (a copy of the tests' own here) with the item rigged again."""
import json
import os
import shutil

import pytest

import accessories
import catalog_rig
from test_motion_create_server import _worker, server  # noqa: F401 - the server fixture (and its workers)

import studio_server

WING = {"u_backitem004_1": {"ids": ["Union"], "side": "L",
                            "move": {"type": "swing", "amount": 8, "from": 0, "to": 20, "pivot": "right"}}}


@pytest.fixture
def parts(tmp_path, monkeypatch):
    """catalog/accessory_parts.json copied for the test (the server and a generate's process read the copy), and the
    generate jobs a save queues recorded, not run."""
    path = tmp_path / "accessory_parts.json"
    shutil.copy(accessories.ACCESSORY_PARTS, path)
    monkeypatch.setattr(accessories, "ACCESSORY_PARTS", path)
    monkeypatch.setitem(os.environ, "AVATAR_ACCESSORY_PARTS", str(path))
    queued, real = [], studio_server.new_job

    def new_job(items, motions, force, label, action="generate", **kw):  # (a generate recorded; the others run)
        if action != "generate":
            return real(items, motions, force, label, action, **kw)
        queued.append((items, motions, force, action))
        return {"id": "x", "label": label, "action": action, "state": "queued", "created": 0, "items": items,
                "motions": motions, "force": force, "done": 0, "total": 0, "message": "", "log": [], "failures": []}
    monkeypatch.setattr(studio_server, "new_job", new_job)
    return path, queued


def test_an_items_drawing_and_settings_are_told(server):  # noqa: F811
    got = server.post("/api/item-motion/item", {"item": "backitem004"})
    assert got["slot"] == "bditem" and got["rules"] == accessories.load()["backitem004"]
    union = next(e for layer in got["layers"] for e in layer["elements"] if e["id"] == "Union")
    assert union["across"] is True and union["box"][0] < got["mid"] < union["box"][2]  # (both wings: one element)
    assert set(got["moves"]) == set(accessories.MOVES) and "flap_L" in {k["id"] for k in got["kinds"]}
    assert "sparkle_1" not in {k["id"] for k in got["kinds"]}  # (the drawn kinds only)
    wand = server.post("/api/item-motion/item", {"item": "item023"})  # (its spin picks a group: told as one)
    group = next(e for layer in wand["layers"] for e in layer["elements"] if e["id"] == "Group 1410081993")
    assert group["group"] is True and not union["group"]
    # every item of the slots is told (svgpathtools measured some paths in numpy numbers: a numpy bool is no JSON)
    for slot in studio_server.ITEM_SLOTS:
        for item in studio_server.Catalog().slots[slot]["items"]:
            server.post("/api/item-motion/item", {"item": item["id"]})
    for body in ({"item": "top005"}, {"item": "nope001"}, {"item": 3}, ["backitem004"]):
        assert server.post("/api/item-motion/item", body, expect=400)["error"], body


def test_the_preview_rigs_the_item_with_the_settings_given_on_the_avatars_face(server, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(studio_server, "ensure_items", lambda catalog, selections, label: asked.append(selections) or [])
    monkeypatch.setattr(catalog_rig, "item_preview", lambda catalog, selection, slot, item, rules, head_box, work:
                        asked.append((selection, slot, item, rules, work)) or ({"layers": []}, []))
    body = {"item": "backitem004", "selection": {"faceexpression": "faceexpression002-01", "hair": "hair003",
                                                 "headwear": "headwear029"},
            "rules": {"u_backitem004_1": {**WING["u_backitem004_1"],
                                          "move": {**WING["u_backitem004_1"]["move"], "amount": 99}}}}
    got = server.post("/api/item-motion/preview", body)
    assert got["frames"] == catalog_rig.ITEM_PREVIEW_FRAMES and got["fixes"] and "15" in got["fixes"][0]
    made_for, (selection, slot, item, rules, work) = asked
    assert made_for == [{"faceexpression": "faceexpression002-01", "hair": "hair003"}]  # (no other accessory)
    assert selection == {"faceexpression": "faceexpression002-01", "hair": "hair003", "bditem": "backitem004"}
    assert (slot, item) == ("bditem", "backitem004") and rules["u_backitem004_1"]["move"]["amount"] == 15
    assert work == studio_server.ITEM_PREVIEW_WORK
    server.post("/api/item-motion/preview", {**body, "rules": {  # (one element, a side each: no clash)
        "flap_L": {"ids": ["Union"], "side": "L"}, "u_backitem004_1": {"ids": ["Union"], "side": "R",
                                                                        "move": {"type": "float"}}}})
    for rules in ({"u_backitem004_1": {"ids": ["Nope"], "move": {"type": "swing"}}},
                  {"u_backitem009_1": {"ids": ["Union"], "move": {"type": "swing"}}},
                  {"u_backitem004_1": {"ids": ["Union"], "move": {"type": "spin"}}},
                  {"u_backitem004_1": {"ids": ["Union"], "speed": 3, "move": {"type": "swing"}}},
                  {"flap_L": "Union"}, ["flap_L"],
                  # two kinds moving one part (the right wing): split gives it to the first alone
                  {"flap_R": {"ids": ["Union"], "side": "R"},
                   "u_backitem004_1": {"ids": ["Union"], "side": "R", "move": {"type": "float"}}},
                  {"flap_R": {"ids": ["Union"], "side": "R"}, "u_backitem004_1": {"ids": ["Union"], "move": {"type": "float"}}}):
        assert server.post("/api/item-motion/preview", {**body, "rules": rules}, expect=400)["error"], rules


def test_a_save_writes_the_settings_an_item_a_line_and_rigs_the_item_again(server, parts):  # noqa: F811
    path, queued = parts
    before = json.loads(path.read_text())
    got = server.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})
    assert got["rules"] == {"u_backitem004_1": {**WING["u_backitem004_1"], "move": {
        "type": "swing", "amount": 8, "from": 0, "to": 20, "count": 1, "once": False, "pivot": "right",
        "reverse": False}}}
    assert got["fixes"] == [] and queued == [([("bditem", "backitem004")], None, True, "generate")]
    text = path.read_text()
    after = json.loads(text)
    assert after["backitem004"] == got["rules"] and list(after) == list(before)  # (in its place)
    assert {k: v for k, v in after.items() if k != "backitem004"} == {k: v for k, v in before.items()
                                                                      if k != "backitem004"}
    assert len(text.splitlines()) == len(after) + 2  # ({, an item a line, })
    assert accessories.errors(after, studio_server.Catalog()) == []
    # a new item at the end; {} takes it out
    server.post("/api/item-motion/save", {"item": "headitem001", "rules": {
        "u_headitem001_1": {"ids": ["Nope"], "move": {"type": "float"}}}}, expect=400)  # (no such element: refused)
    assert json.loads(path.read_text()) == after
    assert "headitem001" not in after
    server.post("/api/item-motion/save", {"item": "headitem001", "rules": {
        "u_headitem001_1": {"ids": ["Union"], "move": {"type": "float"}}}})
    assert list(json.loads(path.read_text()))[-1] == "headitem001"
    server.post("/api/item-motion/save", {"item": "backitem004", "rules": {}})
    assert "backitem004" not in json.loads(path.read_text())


def test_the_card_asks_the_ai_once_and_previews_and_saves_its_plan(server, parts, monkeypatch):  # noqa: F811
    """연출안 받기 is a job of the makers' queue (the fake connection answers the settings there are as a plan); the
    preview and the save take the plan and turn it into settings with no AI (item_plan.brief_of_plan, rules_of); a
    plan with an ask whose way is not picked is not saved."""
    path, queued = parts
    info = server.post("/api/item-motion/item", {"item": "backitem004"})
    assert [i["source"]["kind"] for i in info["plan"]["items"]] == ["flap_L", "flap_R"]
    assert all(i["base"] and len(i["options"]) == 1 and i["options"][0]["on"] for i in info["plan"]["items"])
    job = server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 크게"}, expect=202)
    assert job["action"] == "itemplan"
    done = server.wait(job["id"])
    assert done["state"] == "done", done["message"]
    plan = done["result"]["plan"]
    assert [i["source"]["kind"] for i in plan["items"]] == ["flap_L", "flap_R"] and done["result"]["usage"]["costUsd"] == 0
    assert done["result"]["request"] == "날개를 크게"
    for body in ({"item": "backitem004", "request": " "}, {"item": "top005", "request": "x"},
                 {"item": "backitem004", "request": "x" * 2001}, {"item": "backitem004", "request": "x", "planRequest": "y"},
                 {"item": "backitem004", "request": "x", "plan": {"items": "x"}}):
        assert server.post("/api/item-motion/plan", body, expect=400)["error"], body
    # the left wing given a choice of the item's own strong tilt, picked; the right one kept
    plan["items"][0]["options"].append({"id": "big", "label": "크게 까딱", "about": "크게 들렸다 내려옵니다", "on": True,
                                        "move": {"move": "tilt", "strength": "strong", "repeat": "loop", "from": 0,
                                                 "to": 30, "count": 1, "pivot": "right", "reverse": False}})
    plan["items"][0]["options"][0]["on"] = False
    monkeypatch.setattr(studio_server, "ensure_items", lambda catalog, selections, label: [])
    seen = []
    monkeypatch.setattr(catalog_rig, "item_preview", lambda catalog, selection, slot, item, rules, head_box, work:
                        seen.append(rules) or ({"layers": []}, []))
    got = server.post("/api/item-motion/preview", {"item": "backitem004", "plan": plan,
                                                   "selection": {"faceexpression": "faceexpression001-01"}})
    assert set(got["rules"]) == {"u_backitem004_1", "flap_R"} and seen[-1] == got["rules"]
    assert got["rules"]["u_backitem004_1"]["move"]["amount"] == 14.4
    # an ask with no way picked: previewed, not saved
    asked = {**plan, "asks": [{"asked": "꼬리 살랑", "why": "꼬리가 없습니다", "ways": [], "picked": None}]}
    server.post("/api/item-motion/preview", {"item": "backitem004", "plan": asked,
                                             "selection": {"faceexpression": "faceexpression001-01"}})
    stopped = server.post("/api/item-motion/save", {"item": "backitem004", "plan": asked}, expect=400)
    assert stopped["error"] == "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요" and queued == []
    saved = server.post("/api/item-motion/save", {"item": "backitem004", "plan": plan})
    assert json.loads(path.read_text())["backitem004"] == saved["rules"] == got["rules"]
    # the right wing taken out (✕): its motion gone
    plan["items"][1]["removed"] = True
    gone = server.post("/api/item-motion/save", {"item": "backitem004", "plan": plan})
    assert set(gone["rules"]) == {"u_backitem004_1"}


def test_a_refine_keeps_what_has_no_comment(server, monkeypatch):  # noqa: F811
    """다시 다듬기 with the same request: an item with no comment comes back as the designer left it, a commented one
    is the AI's, marked 코멘트 반영; with another request the AI's plan as it is (the card and the request it was
    asked with go to the AI)."""
    import motion_ai
    info = server.post("/api/item-motion/item", {"item": "backitem004"})
    card = info["plan"]
    card["items"][0]["removed"] = True
    card["items"][1]["comment"] = "더 크게"
    told = []

    def ask(request, item, layers, rules, picture, card=None, card_request=None):
        told.append((request, card, card_request))
        answer = {"read": "날개를 크게", "items": [
            {**{k: v for k, v in i.items() if k not in ("removed", "comment", "revised", "base")},
             "title": f"새 {i['title']}", "options": [{k: v for k, v in o.items() if k != "said"} for o in i["options"]]}
            for i in info["plan"]["items"]], "asks": []}
        return {"plan": answer, "usage": motion_ai._usage(0, 0, cost=0.0), "mode": "fake"}
    monkeypatch.setattr(motion_ai, "ask_item_plan", ask)
    done = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 크게",
                                                             "plan": card, "planRequest": "날개를 크게"})["id"])
    left, right = done["result"]["plan"]["items"]
    assert left["removed"] is True and left["title"] == "왼쪽 날개" and left["revised"] is False  # (as left)
    assert right["title"] == "새 오른쪽 날개" and right["revised"] is True and right["comment"] == ""  # (rewritten)
    assert told[-1][1]["items"][1]["comment"] == "더 크게" and told[-1][2] == "날개를 크게"
    done = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 작게",
                                                             "plan": card, "planRequest": "날개를 크게"})["id"])
    assert [i["title"] for i in done["result"]["plan"]["items"]] == ["새 왼쪽 날개", "새 오른쪽 날개"]
    assert not any(i["removed"] or i["revised"] for i in done["result"]["plan"]["items"])
