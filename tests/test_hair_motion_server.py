"""The 헤어 tab's endpoints (tools/studio_server.py's /api/item-motion/* for a hair): a hair's places and settings
told as a plan card, previewed in a motion the designer picks, planned by the AI and saved to catalog/hair_motion.json
(a copy of the test's own here) with the hair rigged again."""
import copy
import json
import os

import pytest

import catalog_rig
import hair_motion
import hair_plan
from test_motion_create_server import _raw, _worker, server  # noqa: F401 - the server fixture (and its workers)

import studio_server


@pytest.fixture
def hairs(tmp_path, monkeypatch):
    """catalog/hair_motion.json of the test's own (empty), and the generate jobs a save queues recorded, not run."""
    path = tmp_path / "hair_motion.json"
    path.write_text("{}\n")
    monkeypatch.setattr(hair_motion, "HAIR_MOTION", path)
    monkeypatch.setitem(os.environ, "AVATAR_HAIR_MOTION", str(path))
    queued, real = [], studio_server.new_job

    def new_job(items, motions, force, label, action="generate", **kw):  # (a generate recorded; the others run)
        if action != "generate":
            return real(items, motions, force, label, action, **kw)
        queued.append((items, motions, force, label))
        return {"id": "x", "label": label, "action": action, "state": "queued", "created": 0, "items": items,
                "motions": motions, "force": force, "done": 0, "total": 0, "message": "", "log": [], "failures": []}
    monkeypatch.setattr(studio_server, "new_job", new_job)
    return path, queued


@pytest.fixture
def drafts(tmp_path, monkeypatch):
    folder = tmp_path / "item_drafts"
    monkeypatch.setattr(studio_server, "ITEM_DRAFTS_DIR", folder)
    return folder


def with_option(plan, item_id, strength):
    """The plan with the item's one choice the strength given (as the page sends a choice it made)."""
    plan = copy.deepcopy(plan)
    item = next(i for i in plan["items"] if i["id"] == item_id)
    item["options"] = [{"id": strength, "label": hair_plan.STRENGTH_LABELS[strength], "about": "", "on": True,
                        "move": {"strength": strength}}]
    return plan


def test_a_hairs_places_settings_and_plan_are_told(server, hairs):  # noqa: F811
    got = server.post("/api/item-motion/item", {"item": "hair017"})
    assert got["slot"] == "hair" and got["settings"] == hair_motion.DEFAULT and got["saved"] is False
    assert set(got["places"]) == {"front", "back"} and all(got["places"][p] for p in got["places"])
    assert [i["title"] for i in got["plan"]["items"]] == ["앞머리 · 따라 출렁", "뒷머리 · 따라 출렁"]
    assert got["motion"] == "tease" and "tease" in [m["name"] for m in got["motions"]]
    assert all(isinstance(m["label"], str) and m["label"] for m in got["motions"])
    short = server.post("/api/item-motion/item", {"item": "hair005"})
    assert short["places"] == {} and short["plan"]["items"] == []
    for item in studio_server.Catalog().slots["hair"]["items"]:
        server.post("/api/item-motion/item", {"item": item["id"]})


def test_a_hair_preview_plays_the_motion_asked_with_the_cards_settings(server, hairs, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(studio_server, "ensure_items", lambda catalog, selections, label: asked.append(selections) or [])
    monkeypatch.setattr(catalog_rig, "hair_preview", lambda catalog, selection, item, settings, motion, head_box, rigs,
                        alone=False: asked.append((selection, item, settings, motion.name, alone)) or
                        ({"layers": [], "op": motion.frames, "fr": 30, "w": 545, "h": 763}, []))
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    plan = with_option(info["plan"], "front_follow", "strong")
    got = server.post("/api/item-motion/preview", {"item": "hair017", "plan": plan, "motion": "hop",
                                                   "selection": {"faceexpression": "faceexpression002-01", "hair": "hair003"}})
    made_for, (selection, item, settings, motion, alone) = asked
    assert made_for == [{"faceexpression": "faceexpression002-01", "hair": "hair017"}]
    assert selection["hair"] == "hair017" and item == "hair017" and motion == "hop" and alone is False
    assert settings["front"] == {"follow": "strong", "wind": None} and got["settings"] == settings
    assert got["frames"] == catalog_rig.all_motions()["hop"].frames and got["box"] == [0, 0, 545, 763]
    asked.clear()
    server.post("/api/item-motion/preview", {"item": "hair017", "plan": plan, "selection": {}})
    assert asked[-1][3] == studio_server.HAIR_PREVIEW_MOTION == "tease"


def test_a_hair_preview_needs_a_motion_there_is(server, hairs, monkeypatch):  # noqa: F811
    asked = []
    monkeypatch.setattr(catalog_rig, "hair_preview", lambda *a, **k: asked.append(a) or ({"layers": []}, []))
    for motion in ("u_gone", 3, ""):
        out = server.post("/api/item-motion/preview", {"item": "hair017", "settings": {}, "motion": motion,
                                                       "selection": {}}, expect=400)
        assert "모션" in out["error"], out
    assert asked == []


def test_a_hair_save_writes_only_clean_settings(server, hairs, drafts):  # noqa: F811
    path, queued = hairs
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    plan = copy.deepcopy(info["plan"])
    plan["items"].append({"id": "back_wind", "title": "", "summary": "", "details": [], "part": "back", "kind": "wind",
                          "key": True, "options": [{"id": "weak", "label": "약하게", "about": "", "on": True,
                                                    "move": {"strength": "weak"}}]})
    saved = server.post("/api/item-motion/save", {"item": "hair017", "plan": plan, "request": "바람"})
    assert json.loads(path.read_text()) == {"hair017": {"front": {"follow": "normal", "wind": None},
                                                         "back": {"follow": "normal", "wind": "weak"}}}
    assert saved["settings"]["back"]["wind"] == "weak" and isinstance(saved["draftId"], str)
    assert [i["id"] for i in saved["plan"]["items"]] == ["front_follow", "back_follow", "back_wind"]
    assert saved["plan"]["items"][2]["base"] is True  # (saved: the wind is the hair's now)
    assert queued[-1][0] == [("hair", "hair017")] and queued[-1][2] is True
    kept = json.loads((drafts / f"{saved['draftId']}.json").read_text())
    assert kept["slot"] == "hair" and kept["kind"] == "save" and kept["request"] == "바람"
    before = path.read_text()
    assert server.post("/api/item-motion/save", {"item": "hair017", "settings": {"front": {"follow": "big"}}},
                       expect=400)["error"]
    assert path.read_text() == before
    server.post("/api/item-motion/save", {"item": "hair017", "plan": info["plan"]})  # (as by default: out of the file)
    assert json.loads(path.read_text()) == {}
    assert server.post("/api/item-motion/item", {"item": "hair017"})["saved"] is False


def test_a_hair_plan_job_asks_the_hair_ai_and_keeps_a_version(server, hairs, drafts):  # noqa: F811
    job = server.post("/api/item-motion/plan", {"item": "hair017", "request": "뒷머리를 크게"}, expect=202)
    done = server.wait(job["id"])
    assert done["state"] == "done", done["message"]
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    plan = done["result"]["plan"]
    assert [(i["part"], i["kind"]) for i in plan["items"]] == [(i["part"], i["kind"]) for i in info["plan"]["items"]]
    assert done["result"]["request"] == "뒷머리를 크게" and isinstance(done["result"]["draftId"], str)
    again = server.wait(server.post("/api/item-motion/plan", {"item": "hair017", "request": "뒷머리를 크게", "plan": plan,
                                                              "from": done["result"]["draftId"]})["id"])
    assert again["state"] == "done", again["message"]
    work, = server.get("/api/item-drafts")["works"]
    assert [d["slotLabel"] for d in work["drafts"]] == ["헤어", "헤어"] and work["drafts"][0]["item"] == "hair017"
    assert server.post("/api/item-motion/plan", {"item": "hair017", "request": "x", "plan": {"items": "x"}},
                       expect=400)["error"]


def test_the_hair_endpoints_refuse_other_sites(server):  # noqa: F811
    for path in ("/api/item-motion/item", "/api/item-motion/preview", "/api/item-motion/save", "/api/item-motion/plan"):
        status, out = _raw(server, "POST", path, json.dumps({"item": "hair017"}).encode(),
                           {"Content-Type": "application/json", "Origin": "http://evil.example"})
        assert status == 403, (path, status, out)


def test_a_hair_save_is_seen_by_the_manifest_at_once(server, hairs, drafts):  # noqa: F811
    """/api/manifest reads the store's info from a subprocess it keeps till the pipeline changes: a hair's settings
    saved are in it at once (else the saved hair would show as made from other settings: stale)."""
    assert server.get("/api/manifest")["hairSettings"] == {}
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    server.post("/api/item-motion/save", {"item": "hair017", "plan": with_option(info["plan"], "back_follow", "strong")})
    assert server.get("/api/manifest")["hairSettings"]["hair017"]["back"]["follow"] == "strong"


def test_a_hairs_area_is_told_for_its_still_picture(server, hairs):  # noqa: F811
    """The list and the editor draw the hair still, cut to its area, while its preview is made (alone)."""
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    assert info["box"] == studio_server.item_box(info["layers"]), info["box"]


def test_the_manifest_tells_which_hairs_move(server, hairs, drafts):  # noqa: F811
    """The lists' 「모션」 badge on a hair (헤어, 편집): /api/manifest's "hairMotion" has every hair that bends with the
    parts that move, a save seen at once; a hair too short to bend, or turned off, is not in it."""
    moving = server.get("/api/manifest")["hairMotion"]
    assert moving["hair017"] == hair_motion.DEFAULT and "hair005" not in moving
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    plan = copy.deepcopy(info["plan"])
    for item in plan["items"]:
        item["removed"] = True
    server.post("/api/item-motion/save", {"item": "hair017", "plan": plan})
    assert "hair017" not in server.get("/api/manifest")["hairMotion"]


def test_a_part_turned_off_stays_on_the_card_to_turn_on_again(server, hairs, drafts):  # noqa: F811
    info = server.post("/api/item-motion/item", {"item": "hair017"})
    plan = copy.deepcopy(info["plan"])
    next(i for i in plan["items"] if i["id"] == "front_follow")["removed"] = True
    saved = server.post("/api/item-motion/save", {"item": "hair017", "plan": plan})
    assert saved["settings"]["front"]["follow"] == "off"
    front = next(i for i in saved["plan"]["items"] if i["id"] == "front_follow")
    assert front["removed"] is True and front["base"] is False
    again = server.post("/api/item-motion/item", {"item": "hair017"})
    assert next(i for i in again["plan"]["items"] if i["id"] == "front_follow")["removed"] is True
