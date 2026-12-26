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
import catalog_store
import hair_motion
import item_brief
import item_plan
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
    # (the area its still picture is cut to while its preview is made: its elements', before anything is drawn moving)
    assert got["box"] == studio_server.item_box(got["layers"]), got["box"]
    # every item of the slots is told (svgpathtools measured some paths in numpy numbers: a numpy bool is no JSON)
    for slot in studio_server.ITEM_SLOTS:
        for item in studio_server.Catalog().slots[slot]["items"]:
            server.post("/api/item-motion/item", {"item": item["id"]})
    for body in ({"item": "top005"}, {"item": "nope001"}, {"item": 3}, ["backitem004"]):
        assert server.post("/api/item-motion/item", body, expect=400)["error"], body


def test_the_preview_rigs_the_item_with_the_settings_given_on_the_avatars_face(server, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(studio_server, "ensure_items", lambda catalog, selections, label: asked.append(selections) or [])
    monkeypatch.setattr(catalog_rig, "item_preview", lambda catalog, selection, slot, item, rules, head_box, work, alone=False:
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


def test_a_save_shows_on_the_parts_v2_avatar_at_once(server, parts, tmp_path, monkeypatch):  # noqa: F811
    """(파츠 v2 draws the item with the settings v1 keeps: its rig, kept between calls, was the one before the save)"""
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", tmp_path / "hair_motion.json")
    monkeypatch.setattr(studio_server, "rig_test_state", {"rigs": {}, "head_box": None})

    def moving(slot, item):
        got = server.post("/api/rig-test/avatar", {"selection": {slot: item}, "motion": "idle"})
        return any(len(v["u"]) > 1 for l in got["layers"] if l["slot"] == slot for v in l["values"])
    assert not moving("headitem", "headitem001")
    server.post("/api/item-motion/save", {"item": "headitem001", "rules": {
        "u_headitem001_1": {"ids": ["Union"], "move": {"type": "float"}}}})
    assert moving("headitem", "headitem001")
    server.post("/api/item-motion/save", {"item": "headitem001", "rules": {}})
    assert not moving("headitem", "headitem001")
    off = {"follow": "off", "wind": None}
    assert moving("hair", "hair017")
    server.post("/api/item-motion/save", {"item": "hair017", "settings": {"front": off, "back": off}})
    assert not moving("hair", "hair017")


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
    monkeypatch.setattr(catalog_rig, "item_preview", lambda catalog, selection, slot, item, rules, head_box, work, alone=False:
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


# ---------------------------------------------------------------- the item alone, cropped to it (the item editor)
def _bone(ind, p, **more):
    return {"ddd": 0, "ind": ind, "ty": 3, "nm": f"bone{ind}", "sr": 1, "ip": 0, "op": 60, "st": 0, "bm": 0, "ao": 0,
            "ks": {"o": {"a": 0, "k": 100}, "r": {"a": 0, "k": 0}, "a": {"a": 0, "k": [0, 0, 0]},
                   "s": {"a": 0, "k": [100, 100, 100]}, "p": p}, **more}


def _shape(ind, parent, p):
    tri = {"ty": "gr", "it": [
        {"ty": "sh", "ks": {"a": 0, "k": {"i": [[0, 0]] * 3, "o": [[0, 0]] * 3, "v": [[0, 0], [10, 0], [0, 10]], "c": True}}},
        {"ty": "fl", "c": {"a": 0, "k": [1, 0, 0, 1]}, "o": {"a": 0, "k": 100}},
        {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
         "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}]}
    return {**_bone(ind, {"a": 0, "k": list(p)}), "ty": 4, "nm": f"shape{ind}", "parent": parent, "shapes": [tri]}


def _keyframed(*points):
    return {"a": 1, "k": [{"t": 10 * i, "s": list(pt), **({"e": [pt[0] + 2, pt[1], 0]} if i == 0 else {}),
                           "o": {"x": [0], "y": [0]}, "i": {"x": [1], "y": [1]}} for i, pt in enumerate(points)]}


def _lottie(*layers):
    return {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 545, "h": 763, "ddd": 0, "layers": list(layers)}


def test_the_preview_of_the_item_alone_is_cropped_to_it(server, monkeypatch):  # noqa: F811
    asked, made = [], []
    monkeypatch.setattr(studio_server, "ensure_items", lambda catalog, selections, label: made.append(selections) or [])

    def drawn():
        return _lottie(_bone(1, _keyframed((300, 200, 0), (300, 190, 0))), _shape(2, 1, (10, 5, 0)))

    def preview(catalog, selection, slot, item, rules, head_box, work, alone=False):
        asked.append((selection, alone))
        return drawn(), []
    monkeypatch.setattr(catalog_rig, "item_preview", preview)
    info = server.post("/api/item-motion/item", {"item": "backitem004"})
    body = {"item": "backitem004", "plan": info["plan"], "selection": {"faceexpression": "faceexpression001-01"}}
    got = server.post("/api/item-motion/preview", {**body, "alone": True})
    box = studio_server.item_box(info["layers"], studio_server.drawn_box(drawn()))  # (the elements and what it draws)
    assert made == [] and asked[-1][1] is True and got["box"] == box, (made, asked, got["box"])
    assert (got["lottie"]["w"], got["lottie"]["h"]) == (box[2] - box[0], box[3] - box[1])
    bone, shape = got["lottie"]["layers"]
    assert bone["ks"]["p"]["k"][0]["s"] == [300 - box[0], 200 - box[1], 0]
    assert bone["ks"]["p"]["k"][0]["e"] == [302 - box[0], 200 - box[1], 0]
    assert shape["ks"]["p"]["k"] == [10, 5, 0]  # (a child moves with its bone)
    whole = server.post("/api/item-motion/preview", body)  # (on the avatar: the whole canvas, its items made)
    assert whole["box"] == [0, 0, 545, 763] and asked[-1][1] is False and made and whole["lottie"]["w"] == 545
    refused = server.post("/api/item-motion/preview", {**body, "alone": "yes"}, expect=400)
    assert refused["error"] == "alone은 true 또는 false여야 합니다"


def test_the_box_is_padded_and_kept_in_the_canvas():
    def layers(*boxes, group=False):
        return [{"layer": "x", "elements": [{"id": f"e{i}", "box": list(b), "across": False, "group": group}
                                            for i, b in enumerate(boxes)]}]
    assert studio_server.item_box(layers((100, 100, 140, 300))) == [50, 50, 190, 350]  # (the longer side 200: 50)
    assert studio_server.item_box(layers((260, 380, 270, 390))) == [220, 340, 310, 430]  # (40 at least)
    assert studio_server.item_box(layers((0, 0, 30, 30))) == [0, 0, 70, 70]  # (kept in the canvas)
    assert studio_server.item_box(layers((500, 700, 545, 763))) == [460, 660, 545, 763]
    both = layers((100, 100, 140, 300)) + layers((400, 400, 420, 410), group=True)
    assert studio_server.item_box(both) == [50, 50, 190, 350]  # (a group's box is not drawn: left out)


def test_a_cropped_lottie_still_plays_on_the_phones():
    import copy
    import lottie_compat
    split = {"s": True, "x": {"a": 0, "k": 100}, "y": {"a": 1, "k": [{"t": 0, "s": [50]}, {"t": 10, "s": [60]}]}}
    lottie = _lottie(_bone(1, {"a": 0, "k": [300, 200, 0]}), _bone(2, _keyframed((310, 210, 0), (320, 220, 0))),
                     _bone(3, split), _shape(4, 1, (10, 5, 0)))
    assert lottie_compat.problems(lottie) == []
    was = copy.deepcopy(lottie)
    cut = studio_server.crop_lottie(lottie, [100, 150, 400, 500])
    assert lottie == was  # (a new Lottie: the one given is not changed)
    assert lottie_compat.problems(cut) == [] and (cut["w"], cut["h"]) == (300, 350)
    static, keyed, apart, child = cut["layers"]
    assert static["ks"]["p"]["k"] == [200, 50, 0]
    assert [k["s"] for k in keyed["ks"]["p"]["k"]] == [[210, 60, 0], [220, 70, 0]] and keyed["ks"]["p"]["k"][0]["e"] == [212, 60, 0]
    assert apart["ks"]["p"]["x"]["k"] == 0 and [k["s"] for k in apart["ks"]["p"]["y"]["k"]] == [[-100], [-90]]
    assert child["ks"]["p"]["k"] == [10, 5, 0]


# ---------------------------------------------------------------- an item's versions (이력, the history tab)
@pytest.fixture
def drafts(tmp_path, monkeypatch):
    """The item versions kept in the test's own folder."""
    folder = tmp_path / "item_drafts"
    monkeypatch.setattr(studio_server, "ITEM_DRAFTS_DIR", folder)
    return folder


def test_each_plan_and_save_is_kept_as_a_version_of_its_work(server, parts, drafts):  # noqa: F811
    first = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 크게"})["id"])
    v1 = first["result"]["draftId"]
    card = first["result"]["plan"]
    second = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 크게",
                                                               "plan": card, "from": v1})["id"])
    v2 = second["result"]["draftId"]
    saved = server.post("/api/item-motion/save", {"item": "backitem004", "plan": second["result"]["plan"],
                                                  "request": "날개를 크게", "from": v2})
    v3 = saved["draftId"]
    assert len({v1, v2, v3}) == 3 and all(isinstance(v, str) for v in (v1, v2, v3))
    listed = server.get("/api/item-drafts")
    assert listed["kept"] == studio_server.ITEM_DRAFTS_KEPT == 50
    work, = listed["works"]
    assert [d["id"] for d in work["drafts"]] == [v1, v2, v3] and [d["kind"] for d in work["drafts"]] == ["plan", "plan", "save"]
    assert [d["from"] for d in work["drafts"]] == [None, v1, v2]
    assert {(d["item"], d["slot"], d["slotLabel"]) for d in work["drafts"]} == {("backitem004", "bditem", "백아이템")}
    assert work["drafts"][2]["request"] == "날개를 크게"
    one = server.get(f"/api/item-drafts/{v3}")
    assert one["plan"] == item_plan.clean_plan(second["result"]["plan"], item_brief.elements_of(
        studio_server.item_layers(studio_server.Catalog(), "bditem", "backitem004")), accessories.load()["backitem004"])[0]
    assert one["kind"] == "save" and one["item"] == "backitem004"
    # (settings saved as rules: no version)
    assert server.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})["draftId"] is None
    assert len(server.get("/api/item-drafts")["works"][0]["drafts"]) == 3
    for body in ({"item": "backitem004", "plan": card, "request": 3}, {"item": "backitem004", "plan": card, "request": "x" * 2001}):
        assert server.post("/api/item-motion/save", body, expect=400)["error"], body


def test_an_item_version_keeps_the_catalog_version_it_was_made_in(server, parts, drafts):  # noqa: F811
    here = catalog_store.active_name()
    assert here  # (the tests' catalog: the folder AVATAR_CATALOG_DIR names)
    asked = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개를 크게"})["id"])
    saved = server.post("/api/item-motion/save", {"item": "backitem004", "plan": asked["result"]["plan"],
                                                  "request": "날개를 크게", "from": asked["result"]["draftId"]})
    ids = [asked["result"]["draftId"], saved["draftId"]]
    work, = server.get("/api/item-drafts")["works"]
    assert [d["catalogVersion"] for d in work["drafts"]] == [here, here]
    assert [server.get(f"/api/item-drafts/{i}")["catalogVersion"] for i in ids] == [here, here]
    # a version kept before the catalog versions (no key) or with one that is not a name is listed with none
    drafts.mkdir(parents=True, exist_ok=True)
    old = json.loads((drafts / f"{ids[0]}.json").read_text())
    for name, extra in (("aaaaaaaaaaaa", {}), ("bbbbbbbbbbbb", {"catalogVersion": 3})):
        record = {k: v for k, v in old.items() if k != "catalogVersion"}
        (drafts / f"{name}.json").write_text(json.dumps({**record, "id": name, "item": "headwear029",
                                                         "slot": "headwear", "from": None, **extra}))
    listed = {d["id"]: d for w in server.get("/api/item-drafts")["works"] for d in w["drafts"]}
    assert listed["aaaaaaaaaaaa"]["catalogVersion"] is None and listed["bbbbbbbbbbbb"]["catalogVersion"] is None
    assert "catalogVersion" not in server.get("/api/item-drafts/aaaaaaaaaaaa")


def test_a_version_goes_on_only_from_the_same_items(server, parts, drafts):  # noqa: F811
    wing = server.wait(server.post("/api/item-motion/plan", {"item": "backitem004", "request": "날개"})["id"])
    ears = server.wait(server.post("/api/item-motion/plan", {"item": "headwear029", "request": "귀",
                                                             "from": wing["result"]["draftId"]})["id"])
    gone = server.wait(server.post("/api/item-motion/plan", {"item": "headwear029", "request": "귀",
                                                             "from": "0123456789ab"})["id"])  # (no such version)
    kept = {d["id"]: d for w in server.get("/api/item-drafts")["works"] for d in w["drafts"]}
    assert kept[ears["result"]["draftId"]]["from"] is None and kept[gone["result"]["draftId"]]["from"] is None
    assert len(server.get("/api/item-drafts")["works"]) == 3
    assert server.post("/api/item-motion/plan", {"item": "headwear029", "request": "귀", "from": 3}, expect=400)["error"]


def test_the_versions_are_read_from_this_server_only(server, drafts):  # noqa: F811
    from test_motion_create_server import _raw
    for path in ("/api/item-drafts", "/api/item-drafts/0123456789ab"):
        status, out = _raw(server, "GET", path, headers={"Origin": "http://evil.example"})
        assert status == 403, (path, status, out)
    assert server.get("/api/item-drafts/0123456789ab", expect=404)["error"] == "버전을 찾지 못했습니다 (최근 50개만 남습니다)"
    assert server.get("/api/item-drafts/..%2Fx", expect=400)["error"] == "버전 id가 올바르지 않습니다"
    drafts.mkdir(parents=True, exist_ok=True)
    (drafts / "aaaaaaaaaaaa.json").write_text("not json")
    assert server.get("/api/item-drafts")["works"] == []  # (a file that cannot be read: left out)
    (drafts / "aaaaaaaaaaaa.json").unlink()
    plan = {"read": "", "items": [], "asks": []}
    ids = [studio_server.keep_item_draft("backitem004", "bditem", plan, request=f"{i}", kind="plan", from_id=None)
           for i in range(studio_server.ITEM_DRAFTS_KEPT)]
    for k, i in enumerate(ids):  # (made one second apart: the oldest first)
        os.utime(drafts / f"{i}.json", (1_700_000_000 + k, 1_700_000_000 + k))
    for n in range(3):  # (each one more past the kept: the oldest goes)
        studio_server.keep_item_draft("backitem004", "bditem", plan, request=f"new {n}", kind="plan", from_id=None)
    left = {p.stem for p in drafts.glob("*.json")}
    assert len(left) == 50 and not left & set(ids[:3]) and set(ids[3:]) <= left


def _own_choice(plan, k, **move):
    """The k-th item of a plan given a choice of the item's own move, picked."""
    item = plan["items"][k]
    for o in item["options"]:
        o["on"] = False
    item["options"].append({"id": f"own{len(item['options'])}", "label": "직접", "about": "", "on": True,
                            "move": {"move": "tilt", "strength": "normal", "repeat": "loop", "from": 0, "to": 20,
                                     "count": 1, "pivot": "bottom", "reverse": False, **move}})
    return plan


def test_a_card_saved_twice_keeps_what_its_parts_hang_on(server, parts, drafts):  # noqa: F811
    """After a save the card goes on as saved (its parts the kinds they were written as): a held item's part keeps its
    hand and pieces of one element keep their piece through a second save of the same card."""
    for item, key, kept in (("item021", "hand", "R"), ("headitem014", "piece", None)):
        card = _own_choice(server.post("/api/item-motion/item", {"item": item})["plan"], 0)
        first = server.post("/api/item-motion/save", {"item": item, "plan": card})
        assert first["plan"]["items"][0]["source"]["kind"] in first["rules"], first["plan"]["items"][0]["source"]
        again = _own_choice(first["plan"], 0, strength="strong")
        second = server.post("/api/item-motion/save", {"item": item, "plan": again})
        assert second["fixes"] == [], (item, second["fixes"])
        assert second["rules"] == {**first["rules"], **{k: {**v, "move": {**v["move"], "amount": second["rules"][k]["move"]["amount"]}}
                                                       for k, v in first["rules"].items() if "move" in v}}, item
        own = next(r for k, r in second["rules"].items() if k.startswith("u_"))
        assert own.get(key) == kept if kept else key in own, (item, own)


def test_the_area_of_the_item_alone_holds_all_it_draws_while_it_moves():
    """A part that swings or whirls goes past its elements' boxes at rest: the area is drawn over the frames (rlottie)
    and holds every one, the margin around that."""
    sq = {"ty": "gr", "it": [
        {"ty": "sh", "ks": {"a": 0, "k": {"i": [[0, 0]] * 4, "o": [[0, 0]] * 4, "v": [[0, 0], [20, 0], [20, 20], [0, 20]], "c": True}}},
        {"ty": "fl", "c": {"a": 0, "k": [1, 0, 0, 1]}, "o": {"a": 0, "k": 100}},
        {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]}, "s": {"a": 0, "k": [100, 100]},
         "r": {"a": 0, "k": 0}, "o": {"a": 0, "k": 100}}]}
    goes = {"a": 1, "k": [{"t": 0, "s": [100, 100, 0], "o": {"x": [0.5], "y": [0.5]}, "i": {"x": [0.5], "y": [0.5]}},
                          {"t": 30, "s": [400, 300, 0]}]}  # (a square going from (100, 100) to (400, 300))
    moving = {**_bone(1, goes), "ty": 4, "shapes": [sq]}
    drawn = studio_server.drawn_box(_lottie(moving))
    assert drawn == [100, 100, 420, 320], drawn
    rest = [{"layer": "x", "elements": [{"id": "a", "box": [100, 100, 120, 120], "across": False, "group": False}]}]
    box = studio_server.item_box(rest, drawn)
    assert box[0] <= drawn[0] and box[1] <= drawn[1] and box[2] >= drawn[2] and box[3] >= drawn[3], (box, drawn)
    assert studio_server.item_box(rest) == [60, 60, 160, 160]  # (nothing drawn given: the elements' boxes alone)
    assert studio_server.drawn_box({"v": "5.7.0", "fr": 30, "ip": 0, "op": 30, "w": 545, "h": 763, "layers": []}) is None


def test_an_items_motion_deleted_is_seen_by_the_manifest_at_once(server, parts):  # noqa: F811
    """The list's 「삭제」 saves no settings for the item ({} takes it out of accessory_parts.json): /api/manifest, which
    keeps the store's info from a subprocess, has it gone at once (else the list would still show it moving, 수정)."""
    assert "backitem004" in server.get("/api/manifest")["accessories"]
    got = server.post("/api/item-motion/save", {"item": "backitem004", "rules": {}})
    assert got["rules"] == {} and got["job"]["state"] == "queued", got
    assert "backitem004" not in accessories.load()
    assert "backitem004" not in server.get("/api/manifest")["accessories"]


# ---- the version in use: what it added and redrew, and the redrawn items whose settings are not looked at yet ----
DIFF = {"from": "0.52.5", "added": ["bditem/backitem021", "hair/hair039"], "removed": ["bditem/backitem001"],
        "changed": ["bditem/backitem004", "bditem/backitem009", "bditem/backitem010", "bditem/backitem005",
                    "hair/hair017", "hair/hair032"],
        "carried": [], "sameBase": True}
SAME_AS_DRAWN = "그림이 바뀌었습니다. 움직임을 확인해 주세요"
NOT_FITTING = "설정이 그림과 맞지 않습니다"


@pytest.fixture
def version(tmp_path, monkeypatch):
    """A version folder of the test's own in use (the tests' catalog, its drawings linked; a meta.json whose "diff" is
    DIFF), and a hair_motion.json of the test's own that has hair032 (hair017 has none)."""
    folder = tmp_path / "catalogs" / "0.53.0"
    folder.mkdir(parents=True)
    for name in ("catalog.json", "viewer-data.js"):
        shutil.copy(catalog_store.FIXTURE / name, folder / name)
    (folder / "assets").symlink_to(catalog_store.FIXTURE / "assets")
    (folder / "meta.json").write_text(json.dumps({"version": "0.53.0", "name": "0.53.0", "from": "0.52.5",
                                                  "diff": DIFF}))
    monkeypatch.setitem(os.environ, "AVATAR_CATALOG_DIR", str(folder))
    hairs = tmp_path / "hair_motion.json"
    hairs.write_text(json.dumps({"hair032": {"front": {"follow": "off", "wind": None},
                                             "back": {"follow": "off", "wind": None}}}))
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", hairs)
    monkeypatch.setitem(os.environ, "AVATAR_HAIR_MOTION", str(hairs))
    return folder


def settings_to_realign(parts):  # noqa: F811
    """The settings made to say what the manifest should tell: backitem009's no longer fit its drawing (an element it has
    not), backitem004's fit, backitem010's were looked at already."""
    path, _ = parts
    config = json.loads(path.read_text())
    assert accessories.errors({"backitem004": config["backitem004"]}, studio_server.Catalog()) == []
    config["backitem009"] = {"flap_L": {"ids": ["Gone"]}}
    assert accessories.errors({"backitem009": config["backitem009"]}, studio_server.Catalog())
    path.write_text(json.dumps(config))
    catalog_store.mark_reviewed("bditem/backitem010")


def test_the_manifest_has_a_catalog_even_where_there_is_no_version_folder(server):  # noqa: F811
    """The tests' catalog is no version folder: nothing to compare with, said all the same."""
    assert server.get("/api/manifest")["catalog"] == {"name": catalog_store.active_name(), "from": None, "added": [],
                                                      "changed": [], "realign": {}}


def test_the_manifest_says_the_catalogs_diff_and_what_to_realign(server, parts, version):  # noqa: F811
    settings_to_realign(parts)
    got = server.get("/api/manifest")["catalog"]
    assert got["name"] == "0.53.0" and got["from"] == "0.52.5"
    assert got["added"] == DIFF["added"] and got["changed"] == DIFF["changed"]
    # (backitem004: settings that fit; 009: an element it no longer has; 010: looked at already; 005 and hair017: no
    # settings to look at; hair032: a hair's, whose settings are not checked against the drawing)
    assert got["realign"] == {"bditem/backitem004": SAME_AS_DRAWN, "bditem/backitem009": NOT_FITTING,
                              "hair/hair032": SAME_AS_DRAWN}
    assert json.loads((version / "reviewed.json").read_text()) == {"items": ["bditem/backitem010"]}  # (the read wrote none)


def test_a_save_clears_realign(server, parts, version):  # noqa: F811
    settings_to_realign(parts)
    assert set(server.get("/api/manifest")["catalog"]["realign"]) == {
        "bditem/backitem004", "bditem/backitem009", "hair/hair032"}
    server.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})
    assert set(server.get("/api/manifest")["catalog"]["realign"]) == {"bditem/backitem009", "hair/hair032"}
    server.post("/api/item-motion/save", {"item": "backitem009", "rules": {}})  # (the list's 「삭제」: settings taken out)
    assert set(server.get("/api/manifest")["catalog"]["realign"]) == {"hair/hair032"}
    server.post("/api/item-motion/save", {"item": "hair032", "settings": {"front": {"follow": "off"}}})
    assert "hair032" in hair_motion.load()  # (its settings stay: it is the save that takes it off the list)
    assert server.get("/api/manifest")["catalog"]["realign"] == {}
    assert json.loads((version / "reviewed.json").read_text())["items"] == [
        "bditem/backitem010", "bditem/backitem004", "bditem/backitem009", "hair/hair032"]
    # a save that is refused marks nothing
    server.post("/api/item-motion/save", {"item": "backitem005", "rules": {
        "u_backitem005_1": {"ids": ["Nope"], "move": {"type": "float"}}}}, expect=400)
    assert "bditem/backitem005" not in catalog_store.reviewed()


def test_an_item_pending_from_the_version_before_is_to_realign_until_saved(server, parts, version):  # noqa: F811
    """backitem004 was redrawn in the version before this one and its settings never looked at there: this version's
    diff does not list it as changed (drawn as in the version before) but as pending. It is still to realign."""
    settings_to_realign(parts)
    meta = json.loads((version / "meta.json").read_text())
    meta["diff"]["changed"] = [k for k in meta["diff"]["changed"] if k not in ("bditem/backitem004", "hair/hair032")]
    meta["diff"]["pending"] = ["bditem/backitem004", "hair/hair032", "bditem/backitem005", "bditem/backitem010"]
    (version / "meta.json").write_text(json.dumps(meta))
    got = server.get("/api/manifest")["catalog"]
    # (005: no settings; 010: looked at already; 009: changed, its settings not fitting; the hair's: always the same words)
    assert got["realign"] == {"bditem/backitem009": NOT_FITTING, "bditem/backitem004": SAME_AS_DRAWN,
                              "hair/hair032": SAME_AS_DRAWN}
    assert got["changed"] == meta["diff"]["changed"] and "bditem/backitem004" not in got["changed"]
    server.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})
    server.post("/api/item-motion/save", {"item": "hair032", "settings": {"front": {"follow": "off"}}})
    assert server.get("/api/manifest")["catalog"]["realign"] == {"bditem/backitem009": NOT_FITTING}


def test_a_pending_list_that_is_not_one_is_ignored(server, parts, version):  # noqa: F811
    settings_to_realign(parts)
    meta = json.loads((version / "meta.json").read_text())
    for pending in ("bditem/backitem004", {"bditem/backitem004": 1}, [4, None, ["bditem/backitem004"]]):
        meta["diff"]["pending"] = pending
        (version / "meta.json").write_text(json.dumps(meta))
        assert "bditem/backitem004" in server.get("/api/manifest")["catalog"]["realign"]  # (it is in "changed" too)
    meta["diff"]["changed"] = []
    (version / "meta.json").write_text(json.dumps(meta))
    assert server.get("/api/manifest")["catalog"]["realign"] == {}


def test_a_save_goes_on_when_the_reviewed_list_cannot_be_written(server, parts, version, monkeypatch, capfd):  # noqa: F811
    """The settings are written before the item is marked looked at: a mark that cannot be written (a full disk) must not
    answer the save with a 500 and skip the generate job. The item only shows 「다시 맞춰야 함」 once more."""
    path, queued = parts

    def full(key):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(catalog_store, "mark_reviewed", full)
    got = server.post("/api/item-motion/save", {"item": "backitem004", "rules": WING})
    assert got["item"] == "backitem004" and got["job"]["state"] == "queued"
    assert json.loads(path.read_text())["backitem004"] == got["rules"]  # (the settings are written)
    assert queued == [([("bditem", "backitem004")], None, True, "generate")]
    got = server.post("/api/item-motion/save", {"item": "hair032", "settings": {"front": {"follow": "off"}}})
    assert got["item"] == "hair032" and queued[-1] == ([("hair", "hair032")], None, True, "generate")
    assert "No space left on device" in capfd.readouterr().err  # (said in the server's log, not hidden)
