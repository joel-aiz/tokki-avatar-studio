import copy

import pytest

import motion_brief
import motion_graphics
import motion_parts
import motion_plan
import motions


def angry():
    """The code motion 「화남」, the base of the fire example."""
    return motions.angry()


def _fill(d, color="#F2463A"):
    return {"type": "path", "d": d, "fill": color, "opacity": 1.0}


def _flame(x):
    """A piece of a flame tongue at x (r from the anchor), pointing up."""
    return {"pivot": [x, 0.0], "shapes": [_fill(f"M{x - 1} 0L{x} -4L{x + 1} 0Z")]}


def _stage(name, about, a, b, ease="smooth"):
    return {"name": name, "about": about, "from": a, "to": b, "ease": ease}


def _item(id, kind, title, *, base=False, parts=(), motion="", options=None, graphic="", offer_mark="", key=False):
    return {"id": id, "kind": kind, "title": title, "summary": f"{title}이(가) 움직입니다.",
            "details": [f"{title}의 움직임을 풀어 쓴 문장입니다."],
            "source": {"motion": motion, "text": "베이스(화남) 그대로입니다." if base else "「놀람」 모션처럼 빠르게 바뀝니다."},
            "base": base, "parts": list(parts),
            "options": options or {"multi": False, "list": []}, "graphic": graphic, "offer_mark": offer_mark, "key": key}


def _option(id, label, on):
    return {"id": id, "label": label, "about": f"{label}을(를) 합니다.", "on": on}


def _way(id, label, adds=False):
    return {"id": id, "label": label, "about": f"{label}(으)로 만듭니다.", "adds": adds}


# the fire example of the spec, as the AI answers it (PLAN_SCHEMA's form): angry's face held in, fire bursting over the
# head, burning, settling
PLAN = {
    "read": "화가 꾹 참아지다가 한순간 머리 위로 불꽃이 터져 나오고, 잠시 활활 타다가 가라앉는 모션으로 읽었습니다.",
    "frames": 60,
    "stages": [_stage("참음", "화난 얼굴로 몸이 살짝 움츠러들며 힘이 들어갑니다.", 0, 12),
               _stage("폭발", "머리 위로 불꽃이 한순간에 솟구칩니다.", 12, 18, "snap"),
               _stage("활활", "불꽃이 크게 일렁이며 탑니다.", 18, 48),
               _stage("가라앉음", "불꽃이 잦아들고 쉬는 얼굴로 돌아옵니다.", 48, 60)],
    "flows": [{"id": "slow", "label": "천천히 끓어오름", "about": "참는 구간을 길게 두고 천천히 터집니다.",
               "stages": [_stage("참음", "오래 참습니다.", 0, 24), _stage("폭발", "터집니다.", 24, 30, "snap"),
                          _stage("활활", "탑니다.", 30, 50), _stage("가라앉음", "돌아옵니다.", 50, 60)]}],
    "items": [
        _item("flow", "flow", "흐름"),   # (its other choices are the flows)
        _item("face", "face", "얼굴", base=True, parts=["eyes", "brows", "mouth", "cheeks"]),
        _item("body", "body", "몸 · 팔", parts=["body"], motion="surprised",
              options={"multi": True, "list": [_option("shrink", "움츠림", True), _option("jump", "들썩임", True),
                                               _option("shake", "부르르 떨림", False)]}),
        _item("fire", "graphic", "로켓 불꽃", parts=["graphic:rocketfire"], graphic="rocketfire", key=True),
        _item("anger_mark", "mark", "빠직 기호", base=True, parts=["mark:anger"]),
    ],
    "graphics": [{"name": "rocketfire", "what": "머리 위로 솟구치는 불꽃", "kind": "effect", "anchor": "top",
                  "at": [0, 0], "box": [-3.0, -9.0, 3.0, 0.5], "size": "mark", "move": "rise", "count": 3,
                  "stages": [1, 3],
                  "candidates": [
                      {"label": "세 갈래", "about": "가운데가 높은 세 갈래 불꽃", "pieces": [_flame(-2), _flame(0), _flame(2)]},
                      {"label": "한 줄기", "about": "곧게 뻗는 한 줄기", "pieces": [_flame(0)]},
                      {"label": "두 갈래", "about": "양쪽으로 갈라지는 불꽃",
                       "pieces": [_flame(-1.5), {"pivot": [1.5, 0.0], "shapes": [
                           {"type": "path", "d": "M0.5 0L1.5 -4L2.5 0Z", "cx": 0, "cy": 0, "rx": 0, "ry": 0,
                            "paint": "fill", "color": "#FFC928", "width": 0, "opacity": 1}]}]}]}],
    "asks": [{"asked": "몸 주변에 큰 불꽃이 일렁임", "why": "그림 하나가 몸 전체를 감쌀 만큼 크게 그려지지 않습니다.",
              "ways": [_way("two_sides", "몸 양옆에 불꽃 두 개", adds=True), _way("head_ring", "머리 둘레의 불꽃"),
                       _way("aura", "몸 뒤 붉은 기운"), _way(motion_plan.SKIP, motion_plan.SKIP_LABEL)]}],
}


def test_a_good_plan_cleans_to_itself():
    plan, fixes = motion_plan.clean_plan(PLAN, base=angry())
    again, more = motion_plan.clean_plan(plan, base=angry())
    assert again == plan and more == [], more


def test_the_example_needs_no_fixing_and_gets_the_designers_fields():
    plan, fixes = motion_plan.clean_plan(PLAN, base=angry())
    assert fixes == []
    assert all(i["removed"] is False and i["comment"] == "" and i["revised"] is False for i in plan["items"])
    assert plan["graphics"][0]["picked"] == 0 and plan["asks"][0]["picked"] is None
    assert plan["items"][0]["source"]["motion"] is None and plan["items"][0]["graphic"] is None
    assert plan["items"][4]["options"] is None and plan["items"][4]["offer_mark"] is None
    assert [i["base"] for i in plan["items"]] == [False, True, False, False, True]


def test_key_marks_what_the_request_asks_for_and_a_plan_from_before_it_reads_none():
    plan, fixes = motion_plan.clean_plan(PLAN, base=angry())
    assert fixes == [] and [i["key"] for i in plan["items"]] == [False, False, False, True, False]
    assert motion_plan.PLAN_SCHEMA["properties"]["items"]["items"]["properties"]["key"]["type"] == "boolean"
    # (a plan kept on a draft before 핵심: none of its items is one, nothing said)
    old = copy.deepcopy(PLAN)
    for item in old["items"]:
        del item["key"]
    plan, fixes = motion_plan.clean_plan(old, base=angry())
    assert fixes == [] and not any(i["key"] for i in plan["items"])
    # (a graphic the AI gave no item: the server's item is no 핵심)
    lost = copy.deepcopy(PLAN)
    del lost["items"][3]
    plan, _ = motion_plan.clean_plan(lost, base=angry())
    assert [i["key"] for i in plan["items"] if i["kind"] == "graphic"] == [False]
    bad = copy.deepcopy(PLAN)
    bad["items"][3]["key"] = "yes"
    with pytest.raises(ValueError, match="key: 참·거짓"):
        motion_plan.clean_plan(bad, base=angry())


def test_stages_are_made_gapless_and_said():
    p = copy.deepcopy(PLAN); p["stages"][1]["from"] = 14
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["stages"][1]["from"] == plan["stages"][0]["to"] and any("구간" in f for f in fixes)


def test_the_length_is_the_bases_and_the_other_flows_end_with_it():
    p = copy.deepcopy(PLAN); p["frames"] = 90; p["flows"][0]["stages"][-1]["to"] = 90
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["frames"] == 60 and plan["flows"][0]["stages"][-1]["to"] == 60 and any("베이스 길이" in f for f in fixes)
    p["frames"] = 500
    plan, fixes = motion_plan.clean_plan(p, base=None)
    assert plan["frames"] == 120 and plan["stages"][-1]["to"] == 120


def test_a_borrowed_motion_must_be_a_code_motion():
    p = copy.deepcopy(PLAN); p["items"][2]["source"]["motion"] = "my_user_motion"
    with pytest.raises(ValueError, match="모르는 모션"):
        motion_plan.clean_plan(p, base=angry())


def test_the_code_motions_are_named_as_the_motions_they_make():
    assert motion_plan.CODE_MOTIONS == tuple(make().name for make in motions.ALL)


@pytest.mark.parametrize("path, value", [
    (("items", 0, "kind"), "legs"),
    (("items", 1, "parts"), ["tail"]),
    (("graphics", 0, "anchor"), "knee"),
    (("graphics", 0, "move"), "spin"),
    (("stages", 0, "ease"), "bounce"),
    (("items", 3, "graphic"), "nofire"),
    (("items", 4, "offer_mark"), "sweat"),
    (("items", 0, "id"), "Flow"),
])
def test_unknown_names_and_wrong_formats_are_refused(path, value):
    p = copy.deepcopy(PLAN)
    *head, last = path
    target = p
    for k in head:
        target = target[k]
    target[last] = value
    with pytest.raises(ValueError):
        motion_plan.clean_plan(p, base=angry())


def test_a_repeated_id_is_renamed_and_said():
    p = copy.deepcopy(PLAN); p["items"][2]["id"] = "face"
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["items"][2]["id"] == "face_2" and any("face_2" in f for f in fixes)


def test_texts_are_cut_and_said():
    p = copy.deepcopy(PLAN); p["items"][1]["summary"] = "가" * 500; p["read"] = "나" * 500
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert len(plan["items"][1]["summary"]) == motion_plan.MAX_SUMMARY and len(plan["read"]) == motion_plan.MAX_READ
    assert len(fixes) == 2


def test_a_single_choice_has_exactly_one_on():
    p = copy.deepcopy(PLAN)
    p["items"][2]["options"] = {"multi": False, "list": [dict(o, on=True) for o in p["items"][2]["options"]["list"]]}
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert sum(o["on"] for o in plan["items"][2]["options"]["list"]) == 1 and fixes
    p["items"][2]["options"]["list"] = [dict(o, on=False) for o in p["items"][2]["options"]["list"]]
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [o["on"] for o in plan["items"][2]["options"]["list"]] == [True, False, False] and fixes


def test_candidates_are_cleaned_by_the_graphics_rules():
    p = copy.deepcopy(PLAN); p["graphics"][0]["candidates"][0]["pieces"][0]["shapes"][0]["fill"] = "#123456"
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["graphics"][0]["candidates"][0]["pieces"][0]["shapes"][0]["fill"] in motion_graphics.PALETTE.values()
    assert any(f.startswith("새 그림 rocketfire 후보 세 갈래 조각 1") for f in fixes), fixes


def test_a_candidate_left_with_no_piece_is_dropped_and_none_left_is_refused():
    p = copy.deepcopy(PLAN)
    p["graphics"][0]["candidates"][1]["pieces"] = []
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [c["label"] for c in plan["graphics"][0]["candidates"]] == ["세 갈래", "두 갈래"] and fixes
    for c in p["graphics"][0]["candidates"]:
        c["pieces"] = []
    with pytest.raises(ValueError, match="모양 후보"):
        motion_plan.clean_plan(p, base=angry())


def test_a_pick_out_of_range_is_the_first_and_the_stages_are_kept_within_the_count():
    p = copy.deepcopy(PLAN); p["graphics"][0]["picked"] = 7; p["graphics"][0]["stages"] = [2, 9]
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["graphics"][0]["picked"] == 0 and plan["graphics"][0]["stages"] == [2, 3] and len(fixes) == 2


def test_every_ask_ends_with_skip_and_a_base_item_without_its_parts_in_the_base_is_not_base():
    p = copy.deepcopy(PLAN); p["asks"][0]["ways"] = p["asks"][0]["ways"][:-1]
    p["items"][1]["parts"] = ["arm_R"]                      # (angry does not move the right arm)
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["asks"][0]["ways"][-1]["id"] == motion_plan.SKIP and plan["items"][1]["base"] is False


def test_skip_is_moved_last_and_the_ways_are_capped():
    p = copy.deepcopy(PLAN)
    ways = p["asks"][0]["ways"]
    p["asks"][0]["ways"] = [ways[-1], *ways[:-1], _way("more", "하나 더")]
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [w["id"] for w in plan["asks"][0]["ways"]] == ["two_sides", "head_ring", "aura", motion_plan.SKIP]
    assert len(fixes) == 2


def test_a_second_skip_is_left_out():
    p = copy.deepcopy(PLAN)
    p["asks"][0]["ways"].insert(1, _way(motion_plan.SKIP, motion_plan.SKIP_LABEL))
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [w["id"] for w in plan["asks"][0]["ways"]] == ["two_sides", "head_ring", "aura", motion_plan.SKIP]
    assert any("둘 이상" in f for f in fixes)


def test_with_no_base_nothing_is_the_bases():
    plan, fixes = motion_plan.clean_plan(PLAN, base=None)
    assert not any(i["base"] for i in plan["items"]) and sum("베이스가 없어" in f for f in fixes) == 2


def test_a_graphic_with_no_item_gets_one_and_a_second_item_is_dropped():
    p = copy.deepcopy(PLAN); del p["items"][3]
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    added = [i for i in plan["items"] if i["kind"] == "graphic"]
    assert len(added) == 1 and added[0]["graphic"] == "rocketfire" and added[0]["title"] == "머리 위로 솟구치는 불꽃"
    assert added[0]["source"] == {"motion": None, "text": motion_plan.NEW_SOURCE} and fixes
    p = copy.deepcopy(PLAN); p["items"].append({**copy.deepcopy(PLAN["items"][3]), "id": "fire_again"})
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [i["id"] for i in plan["items"] if i["kind"] == "graphic"] == ["fire"] and fixes


def test_a_scope_keeps_its_items_cut_to_it_and_the_flow_graphic_and_mark_items():
    plan, fixes = motion_plan.clean_plan(PLAN, base=angry(), scope=["eyes"])
    assert [i["id"] for i in plan["items"]] == ["flow", "face", "fire", "anger_mark"]
    assert plan["items"][1]["parts"] == ["eyes"] and plan["items"][1]["base"] is True
    assert len(fixes) == 2 and any("몸" in f and "고칠 범위에 없어 뺌" in f for f in fixes)
    again, more = motion_plan.clean_plan(plan, base=angry(), scope=["eyes"])
    assert again == plan and more == []
    p = copy.deepcopy(PLAN); p["items"][4]["parts"] = []; p["items"][4]["base"] = False
    plan, _ = motion_plan.clean_plan(p, base=angry(), scope=["mouth"])
    assert [i["id"] for i in plan["items"]] == ["flow", "face", "fire", "anger_mark"]


def test_a_base_item_cut_to_parts_the_base_does_not_move_is_no_longer_the_bases():
    p = copy.deepcopy(PLAN); p["items"][1]["parts"] = ["eyes", "arm_R"]
    plan, fixes = motion_plan.clean_plan(p, base=angry(), scope=["arm_R"])
    face = next(i for i in plan["items"] if i["id"] == "face")
    assert face["parts"] == ["arm_R"] and face["base"] is False
    assert motion_plan.clean_plan(plan, base=angry(), scope=["arm_R"]) == (plan, [])


def test_there_is_one_flow_item_with_no_options():
    p = copy.deepcopy(PLAN); del p["items"][0]
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    flow = plan["items"][0]
    assert flow["kind"] == "flow" and flow["title"] == "흐름" and flow["summary"] == PLAN["stages"][0]["about"]
    assert flow["options"] is None and len(fixes) == 1
    p = copy.deepcopy(PLAN)
    p["items"][0]["options"] = {"multi": False, "list": [_option("main", "한순간에 터짐", True)]}
    p["items"].append({**copy.deepcopy(PLAN["items"][0]), "id": "flow_again"})
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert [i["id"] for i in plan["items"] if i["kind"] == "flow"] == ["flow"] and plan["items"][0]["options"] is None
    assert len(fixes) == 2


def test_past_the_cap_the_other_items_go_from_the_back_and_the_plan_cleans_to_itself():
    p = copy.deepcopy(PLAN)
    del p["items"][3]                                             # (the graphic's item: added back)
    p["items"] += [_item(f"extra{k}", "head", f"고개 {k}", parts=["head"]) for k in range(8)]
    assert len(p["items"]) == motion_plan.MAX_ITEMS
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert len(plan["items"]) == motion_plan.MAX_ITEMS
    assert [i["id"] for i in plan["items"]][-2:] == ["extra6", "rocketfire"]
    assert any("상한" in f and "고개 7" in f for f in fixes)
    plan["items"][-1]["comment"] = "더 뾰족하게"; plan["items"][-1]["removed"] = True
    again, more = motion_plan.clean_plan(plan, base=angry())
    assert again == plan and more == []


def test_the_flows_and_the_candidates_are_capped():
    p = copy.deepcopy(PLAN)
    p["flows"] = [dict(copy.deepcopy(PLAN["flows"][0]), id=f"slow{k}") for k in range(motion_plan.MAX_FLOWS + 1)]
    p["graphics"][0]["candidates"].append(copy.deepcopy(PLAN["graphics"][0]["candidates"][1]))
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert len(plan["flows"]) == motion_plan.MAX_FLOWS
    assert len(plan["graphics"][0]["candidates"]) == motion_plan.MAX_CANDIDATES and len(fixes) == 2


def test_the_graphic_span_follows_its_stages():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    assert motion_plan.graphic_span(plan, plan["graphics"][0]) == (12, 60)


def test_the_schema_requires_every_field_it_names():
    def objects(s):
        if isinstance(s, dict):
            if s.get("type") == "object":
                yield s
            for v in s.values():
                yield from objects(v)
        elif isinstance(s, list):
            for v in s:
                yield from objects(v)
    found = list(objects(motion_plan.PLAN_SCHEMA))
    assert found and all(o["required"] == list(o["properties"]) and o["additionalProperties"] is False for o in found)
    item = motion_plan.PLAN_SCHEMA["properties"]["items"]["items"]["properties"]
    assert not set(item) & {"removed", "comment", "revised"}
    graphic = motion_plan.PLAN_SCHEMA["properties"]["graphics"]["items"]["properties"]
    assert "picked" not in graphic and {"stages", "candidates"} <= set(graphic)
    assert "picked" not in motion_plan.PLAN_SCHEMA["properties"]["asks"]["items"]["properties"]


# ---- what a make takes from the plan

def _keys(a, b, x=0.0):
    """Keys of a piece shown from frame a to b, moved x r to the right meanwhile."""
    return [{"frame": a - 6, "show": 0, "x": 0}, {"frame": a, "show": 100, "x": 0}, {"frame": b, "show": 100, "x": x},
            {"frame": b + 6, "show": 0, "x": x}]


def made_edit_with(name, pieces=1, other_shapes=True, frames=60):
    """A cleaned edit layer (the part lock_shapes reads: its length and graphics) with one graphic `name` of `pieces`
    pieces on the anchor top, each with its own keys; with `other_shapes` its shapes are not any candidate's."""
    def piece(i):
        shape = (_fill(f"M{i - 0.5} 0L{i} -2L{i + 0.5} 0Z", "#FFC928") if other_shapes else _flame(i)["shapes"][0])
        return {"pivot": [float(i), 0.0], "shapes": [shape], "keys": _keys(12 + i, 40, x=0.5 * (i + 1))}
    graphics = motion_graphics.clean_graphics([{"name": name, "anchor": "top",
                                                "pieces": [piece(i) for i in range(pieces)]}], frames, [])
    return {"frames": frames, "graphics": graphics, "drop": []}


def test_the_frame_for_the_existing_fitting_has_the_spans():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    f = motion_plan.plan_frame(plan)
    assert f["frames"] == 60 and f["graphics"][0]["from"] == 12 and f["graphics"][0]["to"] == 60
    g = f["graphics"][0]
    assert {k: g[k] for k in ("name", "anchor", "kind", "at", "box", "size")} == {
        k: plan["graphics"][0][k] for k in ("name", "anchor", "kind", "at", "box", "size")}
    edit = made_edit_with("rocketfire", pieces=3)
    held, fixes = motion_brief.apply_brief(edit, f)
    assert fixes and held["graphics"][0]["name"] == "rocketfire"


def test_a_removed_graphic_is_left_out_of_the_frame():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry()); plan["items"][3]["removed"] = True
    assert motion_plan.plan_frame(plan)["graphics"] == []


def test_a_removed_base_face_drops_the_bases_face_tracks():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry()); plan["items"][1]["removed"] = True
    dropped = motion_plan.plan_drop(plan, angry())
    assert dropped and all(motion_parts.part_of_track(n) in plan["items"][1]["parts"] for n in dropped)
    assert {"brows", "lids", "mouth", "cheeks"} <= set(dropped) and "anger" not in dropped


def test_the_drop_is_only_of_removed_base_items_and_takes_the_base_mark():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    assert motion_plan.plan_drop(plan, angry()) == []
    plan["items"][2]["removed"] = True                          # (not the base's: nothing to drop)
    assert motion_plan.plan_drop(plan, angry()) == []
    plan["items"][4]["removed"] = True
    assert motion_plan.plan_drop(plan, angry()) == ["anger"]
    assert motion_plan.plan_drop(plan, None) == []


def test_locked_shapes_win_over_the_answers_and_keys_stay():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    edit = made_edit_with("rocketfire", pieces=1, other_shapes=True)   # helper: a cleaned edit
    fixes = []
    out = motion_plan.lock_shapes(edit, plan, fixes)
    want = plan["graphics"][0]["candidates"][plan["graphics"][0]["picked"]]["pieces"]
    assert [(p["pivot"], p["shapes"]) for p in out["graphics"][0]["pieces"]] == [(w["pivot"], w["shapes"]) for w in want]
    assert out["graphics"][0]["pieces"][0]["keys"] == edit["graphics"][0]["pieces"][0]["keys"] and fixes
    assert all(p["keys"] == edit["graphics"][0]["pieces"][-1]["keys"] for p in out["graphics"][0]["pieces"][1:])
    assert edit == made_edit_with("rocketfire", pieces=1, other_shapes=True)   # (the edit given is not changed)


def test_locking_drops_extra_pieces_and_says_nothing_when_the_shapes_are_the_pick():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    plan["graphics"][0]["picked"] = 1                                   # (한 줄기: one piece)
    edit = made_edit_with("rocketfire", pieces=3)
    fixes = []
    out = motion_plan.lock_shapes(edit, plan, fixes)
    assert len(out["graphics"][0]["pieces"]) == 1 and out["graphics"][0]["pieces"][0]["keys"] == \
        edit["graphics"][0]["pieces"][0]["keys"]
    assert any("조각 3개 → 1개" in f for f in fixes), fixes
    again = []
    assert motion_plan.lock_shapes(out, plan, again) == out and again == []


def test_a_graphic_the_answer_lacks_is_added_over_its_span_and_a_removed_one_goes():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    fixes = []
    out = motion_plan.lock_shapes({"frames": 60, "graphics": [], "drop": []}, plan, fixes)
    g = out["graphics"][0]
    assert g["name"] == "rocketfire" and g["anchor"] == "top" and len(g["pieces"]) == 3 and fixes
    shown = [f for f in range(61) if motion_graphics.values_at(g["pieces"][0]["keys"], f)["show"] == 100]
    assert shown[0] >= 12 and shown[-1] < 60
    assert all(k["x"] == 0 and k["y"] == 0 and k["rotate"] == 0 and k["scale"] == 100
               for p in g["pieces"] for k in p["keys"])
    plan["items"][3]["removed"] = True
    fixes = []
    out = motion_plan.lock_shapes(made_edit_with("rocketfire"), plan, fixes)
    assert out["graphics"] == [] and fixes


def test_the_plan_text_tells_the_make_what_is_settled():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    plan["items"][2]["comment"] = "더 크게 들썩여 주세요"
    plan["items"][4]["removed"] = True
    plan["asks"][0]["picked"] = "head_ring"
    text = motion_plan.plan_text(plan)
    assert '"화가 꾹 참아지다가' in text and "60 frames" in text
    assert '1. "참음", frames 0-12' in text and '2. "폭발", frames 12-18, snap' in text
    assert '"움츠림"' in text and '"들썩임"' in text and '"부르르 떨림"' not in text
    assert '"더 크게 들썩여 주세요"' in text
    assert '"빠직 기호"' in text and "leave to rest" in text
    assert "locked shapes: add keys only, do not change pieces or shapes" in text and '"세 갈래"' in text
    assert "frame 12 to 60" in text and '"머리 둘레의 불꽃"' in text
    plan["asks"][0]["picked"] = motion_plan.SKIP
    assert "leave out" in motion_plan.plan_text(plan)


def test_refining_keeps_what_had_no_comment():
    old, _ = motion_plan.clean_plan(PLAN, base=angry())
    old["items"][2]["options"]["list"][1]["on"] = False; old["items"][3]["comment"] = "더 뾰족하게"
    new = copy.deepcopy(old); new["items"][2]["summary"] = "AI가 바꿈"; new["items"][3]["summary"] = "뾰족한 불꽃"
    del new["items"][4]                                          # (the AI lost an item)
    out = motion_plan.keep_uncommented(old, new)
    assert out["items"][2] == old["items"][2] and out["items"][3]["revised"] and out["items"][3]["comment"] == ""
    assert [i["id"] for i in out["items"]] == [i["id"] for i in old["items"]]


def test_refining_keeps_the_picks_of_what_had_no_comment():
    old, _ = motion_plan.clean_plan(PLAN, base=angry())
    old["graphics"][0]["picked"] = 2; old["asks"][0]["picked"] = "aura"; old["items"][1]["removed"] = True
    new = copy.deepcopy(old)
    new["graphics"][0]["picked"] = 0; new["asks"][0]["picked"] = None; new["items"][1]["removed"] = False
    new["graphics"][0]["candidates"][2]["label"] = "AI가 바꿈"
    new["items"].append({**copy.deepcopy(old["items"][2]), "id": "extra", "title": "새 항목"})
    out = motion_plan.keep_uncommented(old, new)
    assert out["graphics"][0] == old["graphics"][0] and out["asks"][0]["picked"] == "aura"
    assert out["items"][1]["removed"] is True and [i["id"] for i in out["items"]][-1] == "extra"
    assert motion_plan.clean_plan(out, base=angry()) == (out, [])
    old["items"][3]["comment"] = "다른 모양으로"
    out = motion_plan.keep_uncommented(old, new)
    assert out["graphics"][0]["picked"] == 0 and out["graphics"][0]["candidates"][2]["label"] == "AI가 바꿈"


def test_a_refine_never_keeps_a_picked_way_that_adds_a_graphic():
    """「다시 다듬기」 after a way that adds a graphic was picked: the AI was to draw it. A graphic old had not in the
    refined plan: the ask is drawn and goes; none: its pick is cleared to be picked again (not stuck at PLAN_REFINE).
    Either is said."""
    old, _ = motion_plan.clean_plan(PLAN, base=angry())
    old["asks"][0]["picked"] = "two_sides"
    assert motion_plan.plan_block(old, None) == motion_plan.PLAN_REFINE
    drew = copy.deepcopy(PLAN)   # (the AI drew the two fires but kept the ask)
    drew["graphics"].append({**copy.deepcopy(PLAN["graphics"][0]), "name": "sidefire", "what": "몸 양옆 불꽃"})
    new, _ = motion_plan.clean_plan(drew, base=angry())
    said = []
    out, _ = motion_plan.clean_plan(motion_plan.keep_uncommented(old, new, said), base=angry())
    assert [g["name"] for g in out["graphics"]] == ["rocketfire", "sidefire"] and out["asks"] == []
    assert said == ["그대로 만들 수 없는 요청 「몸 주변에 큰 불꽃이 일렁임」: 고른 방법 「몸 양옆에 불꽃 두 개」의 새 그림을 더해 뺌"]
    assert motion_plan.plan_block(out, None) == ""
    # the AI drew nothing new: the ask stays, unpicked
    same, _ = motion_plan.clean_plan(PLAN, base=angry())
    said = []
    out = motion_plan.keep_uncommented(old, same, said)
    assert out["asks"][0]["picked"] is None and motion_plan.plan_block(out, None) == motion_plan.PLAN_PICK_WAY
    assert said == ["그대로 만들 수 없는 요청 「몸 주변에 큰 불꽃이 일렁임」: 고른 방법 「몸 양옆에 불꽃 두 개」의 새 그림이 "
                    "다듬은 연출안에 없어 방법을 다시 고르게 둠"]
    # (a way that adds nothing is kept as before; a way of that id the AI now says adds a graphic is not)
    old["asks"][0]["picked"] = "head_ring"
    assert motion_plan.keep_uncommented(old, same)["asks"][0]["picked"] == "head_ring"
    adds = copy.deepcopy(same)
    adds["asks"][0]["ways"][1]["adds"] = True
    assert motion_plan.keep_uncommented(old, adds)["asks"][0]["picked"] is None


def test_the_mark_box_decides_the_base_s_mark_items():
    """A base item whose parts are all marks of the 기호 칸 is in the made motion only while one of its marks is the
    one picked there: removed otherwise; one the designer removed with its mark picked comes back, said."""
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    anger = next(i for i in plan["items"] if i["id"] == "anger_mark")
    assert motion_plan.item_marks(anger) == ["anger"] and anger["removed"] is False
    assert [motion_plan.item_marks(i) for i in plan["items"] if i["id"] != "anger_mark"] == [[]] * 4
    assert motion_plan.MARK_PARTS["mark:stars"] == "star_a" and motion_plan.MARK_PARTS["mark:twinkle"] == "twinkle_a"
    out, fixes = motion_plan.held_to_mark(plan, None)
    assert next(i for i in out["items"] if i["id"] == "anger_mark")["removed"] is True and fixes == []
    assert anger["removed"] is False   # (the plan given is not changed)
    assert [i for i in out["items"] if i["id"] != "anger_mark"] == [i for i in plan["items"] if i["id"] != "anger_mark"]
    out, fixes = motion_plan.held_to_mark(plan, "exclaim")
    assert next(i for i in out["items"] if i["id"] == "anger_mark")["removed"] is True
    anger["removed"] = True
    out, fixes = motion_plan.held_to_mark(plan, "anger")
    assert next(i for i in out["items"] if i["id"] == "anger_mark")["removed"] is False
    assert fixes == ["항목 빠직 기호: 기호 칸에서 고른 기호라 빼지 않음 (빼려면 기호 칸을 비움)"]
    # (an item of a mark and another part, or not the base's, is not the 기호 칸's to decide)
    assert motion_plan.item_marks({**anger, "parts": ["mark:anger", "head"]}) == []
    assert motion_plan.item_marks({**anger, "base": False}) == []


def test_make_is_blocked_in_order():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_PICK_WAY
    plan["asks"][0]["picked"] = "two_sides"
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_REFINE
    plan["asks"][0]["picked"] = motion_plan.SKIP
    assert motion_plan.plan_block(plan, None) == ""
    for i in plan["items"]:   # (every layer of the plan's own out, the base's kept)
        i["removed"] = not i["base"]
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_NOTHING
    assert motion_plan.plan_block(plan, "anger") == ""
    # a mark offered is something to make only once it is picked in the 기호 칸 (it shows only then)
    offer = {**copy.deepcopy(plan["items"][2]), "id": "offer", "kind": "mark", "parts": [], "removed": False,
             "offer_mark": "exclaim"}
    offered = {**plan, "items": plan["items"] + [offer]}
    assert motion_plan.plan_block(offered, None) == motion_plan.PLAN_NOTHING
    assert motion_plan.plan_block(offered, "anger") == "" and motion_plan.plan_block(offered, "exclaim") == ""
    # a base's layer removed is something to make (the base without it); a removed item of the plan's own is not
    face = next(i for i in plan["items"] if i["id"] == "face")
    face["removed"] = True
    assert motion_plan.plan_block(plan, None) == ""
    face["removed"] = False
    plan["items"][2]["removed"] = True
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_NOTHING


def test_a_head_sized_mark_over_the_head_is_checked_before_the_make():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    plan["graphics"][0].update(kind="mark", anchor="top", at=[0, -1.5], size="head")
    assert any("줄어듭니다" in t for t in motion_plan.plan_checks(plan)["rocketfire"])


def test_an_effect_box_past_the_canvas_is_said_and_one_within_it_is_not():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    # (the example's box reaches 9 r over the head's top: past the canvas's top on the reference face)
    assert motion_plan.plan_checks(plan) == {"rocketfire": ["「머리 위로 솟구치는 불꽃」의 영역이 화면 밖으로 넘칩니다"]}
    plan["graphics"][0]["box"] = [-3.0, -4.0, 3.0, 0.5]
    assert motion_plan.plan_checks(plan) == {"rocketfire": []}
    plan["graphics"][0].update(kind="mark", at=[0, -1.0], size="mark")
    assert motion_plan.plan_checks(plan) == {"rocketfire": []}
    plan["items"][3]["removed"] = True
    assert motion_plan.plan_checks(plan) == {}
