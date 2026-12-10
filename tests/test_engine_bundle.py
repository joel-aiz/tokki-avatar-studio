import json

import pytest

import catalog_rig
import engine_bundle
import hair_motion
import user_motions
from catalog_model import Catalog

BASIC = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}


@pytest.fixture(scope="module")
def bundle(tmp_path_factory):
    cat = Catalog()
    out = tmp_path_factory.mktemp("bundle")
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    manifest = engine_bundle.write_bundle(cat, keys, out)
    return cat, out, manifest


def test_the_bundle_has_a_file_per_item_and_the_shared_data(bundle):
    cat, out, manifest = bundle
    assert manifest["formatVersion"] == engine_bundle.FORMAT_VERSION == 4
    for key in ("base/-", "faceexpression/faceexpression001-01", "hair/hair001", "top/top003", "bottom/bottom001"):
        source = manifest["aliases"].get(key, key)
        entry = manifest["items"][source]
        pack = json.loads((out / entry["file"]).read_text())
        assert f"{pack['slot']}/{pack['item']}" == source and pack["layers"] and pack["bones"]
    shared = json.loads((out / "shared.json").read_text())
    assert shared["canvas"] == list(catalog_rig.CANVAS) and "tables" not in shared
    assert shared["face"]["lookHead"] == [0.6, 0.8] and "joy" in shared["face"]["expressions"]
    assert shared["faceSlot"] == "faceexpression" and shared["heavySlots"] == ["bottom", "socks", "shoes"]
    assert json.loads((out / "catalog.json").read_text())["slots"].keys() == cat.raw["slots"].keys()


def test_an_item_keeps_its_color_ids_and_the_face_its_roles_and_arm(bundle):
    _, out, manifest = bundle
    face = json.loads((out / manifest["items"][manifest["aliases"].get(
        "faceexpression/faceexpression001-01", "faceexpression/faceexpression001-01")]["file"]).read_text())
    assert face["roles"] and set(face["arms"]) >= {"shoulder", "elbow", "hand", "heartReach", "heartHeld", "heartRaised"}
    top = json.loads((out / manifest["items"]["top/top003"]["file"]).read_text())
    paths = [p for l in top["layers"] for p in l["paths"]]
    assert any(p.get("colorId") for p in paths)  # (painted at assembly, not baked)
    assert any(l.get("skinned") for l in top["layers"])  # (the sleeves bend with the arms)


def test_the_python_assembly_stacks_what_the_catalog_shows(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, BASIC)
    shown = {(l.slot, l.item, l.layer_key) for l in cat.layers(BASIC)}
    for l in pkg["layers"]:
        it = pkg["items"][l["itemIndex"]]
        assert l["layerKey"] == "effect" or (it["slot"], it["item"], l["layerKey"]) in shown
    bands = [l["band"] for l in pkg["layers"]]
    assert bands == sorted(bands, reverse=True)  # front to back
    assert pkg["missing"] == [] and pkg["motionType"] == "human" and pkg["format"] == 1
    colors = cat.colors(BASIC)
    painted = [p for l in pkg["layers"] for p in l["paths"] if p.get("colorId") in colors and p.get("fill") is not None]
    assert painted and all(p["fill"] == [round(int(colors[p["colorId"]][i:i + 2], 16) / 255, 4) for i in (1, 3, 5)]
                           for p in painted)


def test_an_item_not_in_the_bundle_is_missing_and_the_rest_drawn(bundle):
    cat, out, _ = bundle
    manifest, shared, packs = engine_bundle.load_bundle(out)
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, {**BASIC, "headwear": "headwear015"})
    assert pkg["missing"] == ["headwear/headwear015"] and pkg["layers"]


def test_every_item_of_the_catalog_is_named_for_the_whole_export():
    cat = Catalog()
    keys = engine_bundle.all_keys(cat)
    assert keys[0] == "base/-" and len(keys) == len(set(keys))
    assert {"top/top003", "faceexpression/faceexpression001-01", "spitem/spitem003"} <= set(keys)
    assert not any(k.startswith(("emoji/", "background_palette/")) for k in keys)  # (not drawn items)
    assert len(keys) == 1 + sum(len(spec["items"]) for slot, spec in cat.slots.items()
                                if cat.kind(slot) == "asset" and slot != "emoji")


def test_an_item_that_cannot_be_rigged_is_reported_and_the_rest_written(tmp_path, monkeypatch):
    cat = Catalog()
    rigged = engine_bundle.item_pack
    def pack(catalog, slot, item, head_box):
        if item == "hair001":
            raise ValueError("no such drawing")
        return rigged(catalog, slot, item, head_box)
    monkeypatch.setattr(engine_bundle, "item_pack", pack)
    failed = []
    manifest = engine_bundle.write_bundle(cat, ["base/-", "hair/hair001", "bottom/bottom001"], tmp_path, failed=failed)
    assert [k for k, _ in failed] == ["hair/hair001"] and "no such drawing" in failed[0][1]
    assert set(manifest["items"]) == {"base/-", "bottom/bottom001"}
    with pytest.raises(ValueError):  # (without a list to report to, the export stops)
        engine_bundle.write_bundle(cat, ["hair/hair001"], tmp_path / "strict")


def test_the_test_combinations_include_a_face_coloring_sharing_its_rig():
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    assert set(combos) == {"basic", "coat", "gloves", "sleeveless", "coloring", "mask", "front", "wind"}
    face = combos["coloring"]["faceexpression"]
    assert face != combos["basic"]["faceexpression"]
    assert catalog_rig.shared_rigs(cat)[f"faceexpression/{face}"] == f"faceexpression/{combos['basic']['faceexpression']}"


def test_the_fixtures_keep_the_prototypes_tables_beside_the_bundle(tmp_path):
    cat = Catalog()
    engine_bundle.write_fixtures(cat, tmp_path)
    tables = json.loads((tmp_path / "tables.json").read_text())
    assert "expr:joy" in tables["keys"] and "tables" not in json.loads((tmp_path / "bundle/shared.json").read_text())


def test_the_face_data_names_every_channel_and_expression():
    import expressions
    import face_channels
    data = engine_bundle.face_data()
    json.dumps(data)  # (no numpy value left)
    assert {c["name"] for c in data["channels"]} == set(face_channels.BY_NAME)
    assert set(data["expressions"]) == set(expressions.EXPRESSIONS) - {"neutral"}
    assert data["expressions"]["joy"]["weight"] == 0.8
    assert data["regions"]["brow_raise"] == "brows" and "eyes" not in data["regions"].values()
    assert data["regions"]["flush"] == "cheeks" and data["regions"]["head"] == "head"


def test_the_face_cases_are_the_rules_answers():
    import face_channels
    cases = engine_bundle.face_cases()
    assert len(cases) >= 300
    for case in cases:
        assert case["controls"] == engine_bundle._engine_controls(face_channels.controls(case["pose"]))
    assert any("@" in k for c in cases for k in c["pose"]) and any("asym" in c["pose"] for c in cases)
    assert cases == engine_bundle.face_cases()


def test_every_constant_the_face_rules_read_is_in_the_face_data():
    import inspect
    import re
    import face_channels
    covered = {"ANGER_RED": "angerRed", "ASYM": "asym", "BLINK_SHAPES": "blinkShapes", "BROW_LIDS": "browLids",
               "BROW_ON_LIDS": "browOnLids", "BROW_TARGETS": "browTargets", "BY_NAME": "channels",
               "CHANNELS": "channels", "CHEEK_RAISE": "cheekRaise", "EXPR": "expressions", "EXPR_BROWS": "exprBrows",
               "EXPR_BROW_SHOW": "exprBrowShow", "EXPR_RIDGE": "exprRidge", "EYES_WIDE": "eyesWide", "GAZE": "gaze",
               "HEAD_NOD": "headNod", "HEAD_PITCH": "headPitch", "HEAD_TILT": "headTilt", "HEAD_TURN": "headTurn",
               "LID_FLOOR": "lidFloor", "LID_REST": "lidRest", "EYE_TOP": "eyeTop", "LID_THIN": "lidThin", "LID_SHAPES": "lidShapes", "LID_TARGETS": "lidTargets",
               "MOUTH_INNER": "mouthInner", "MOUTH_MAX": "mouthMax", "MOUTH_OPENING": "mouthOpening",
               "MOUTH_TARGETS": "mouthTargets", "OPEN_SHAPES": "openShapes", "REGIONS": "regions", "LIPS": "regions",
               "SKIN": "regions", "SKIN_COLORS": "skinColors", "SKIN_CHANNELS": "skinChannels", "SKIN_PARTS": "skinParts",
               "SHUT_SHAPES": "shutShapes", "SPOKEN": "spoken", "TEETH_HIDE": "teethHide"}
    source = inspect.getsource(face_channels.controls) + inspect.getsource(face_channels.limit_lids)
    read = {n for n in re.findall(r"\b[A-Z][A-Z_0-9]+\b", source) if hasattr(face_channels, n)}
    assert read <= set(covered), f"not exported yet: {sorted(read - set(covered))}"
    data = engine_bundle.face_data()
    assert all(key in data for key in covered.values())


def test_the_acting_data_has_every_clip_for_every_type():
    import acting
    import joint_rules
    import motion_types
    import rig_pose
    data = engine_bundle.acting_data()
    json.dumps(data)
    names = set(acting.GESTURE_TAGS.values()) | set(acting.GESTURE_WORDS) | {g for g, _ in acting.GESTURE_FEELINGS.values()} \
        | set(acting.GESTURE_MOTIONS)
    assert names <= set(data["gestures"]) and {"smile", "cry"} <= set(data["gestures"])  # (a recipe's whole emotion motion too)
    assert set(data["marks"]) == set(acting.MARK_CLIPS) and set(data["effects"]) == set(rig_pose.EFFECTS)
    for name, g in data["gestures"].items():
        assert set(g["types"]) == set(motion_types.TYPES) and set(g["types"].values()) == set(range(len(g["clips"])))
        for clip in g["clips"]:
            assert clip["frames"] > 0 and all(len(v) == clip["frames"] for v in clip["bones"].values())
            assert all(len(k) == 5 for v in clip["bones"].values() for k in v)
            assert all(len(v) == clip["frames"] for v in clip["opacity"].values())
    for clip in data["marks"].values():
        assert all(len(v) == clip["frames"] and all(len(k) == 5 for k in v) for v in clip["bones"].values())
    assert "human" not in data["strip"] and set(data["strip"]) == set(motion_types.TYPES) - {"human"}
    assert "arm_front_R" in data["strip"]["suit"]["opacity"]
    assert data["limits"]["forearm_R"] == list(joint_rules.limit("forearm_R"))
    assert data["body"]["breathArms"] == [2.5, 2.0] and data["regionLag"]["mouth"] == pytest.approx(2 / 30, abs=1e-4)


def test_the_secondary_motions_are_a_period_that_repeats_and_the_ones_done_once():
    """accessories.py's motions as the engine plays them: what repeats is back where it started a period on (a turn
    a whole turn on); what is done once (once_kinds: ONCE_KINDS and the items' own moves done once) is at rest by ONCE_FRAMES and stays so. A kind added to neither
    rule fails here, named."""
    import accessories
    data = engine_bundle.accessory_data()
    json.dumps(data)
    loop, once = data["loop"], data["once"]
    assert loop["frames"] == accessories.PERIOD + 1 and once["frames"] == accessories.ONCE_FRAMES + 1
    assert set(once["bones"]) | set(once["opacity"]) == {f"acc_{k}" for k in accessories.once_kinds()}
    every = set(accessories.tracks(accessories.PERIOD)) | set(accessories.opacity(accessories.PERIOD))
    assert set(loop["bones"]) | set(loop["opacity"]) | set(once["bones"]) | set(once["opacity"]) == every
    for bone, values in loop["bones"].items():
        first, last = values[0], values[-1]
        assert first[:2] + first[3:] == pytest.approx(last[:2] + last[3:], abs=1e-4), bone
        assert (last[2] - first[2]) % 360 == pytest.approx(0, abs=1e-4) or \
            (last[2] - first[2]) % 360 == pytest.approx(360, abs=1e-4), bone
    for bone, values in loop["opacity"].items():
        assert values[0] == pytest.approx(values[-1], abs=1e-4), bone
    # once: at rest at the end, as it stays in a stored motion after it (frame ONCE_FRAMES to the longest motion's end)
    m = accessories.accessory_motion(120)
    for bone, values in once["bones"].items():
        assert values[-1] == pytest.approx(values[0], abs=1e-4), bone
        assert engine_bundle._bone_value(m.bones[bone], 119) == pytest.approx(values[0], abs=1e-4), bone
    for bone, values in once["opacity"].items():
        assert values[-1] == pytest.approx(values[0], abs=1e-4) and m.opacity[bone].value(119) == pytest.approx(values[0]), bone
    # the tails that sway: the items set so, their own tail bones (others have tail bones too: a box, the cat)
    assert data["tailSway"]["items"] == sorted(i for i, k in accessories.load().items() if "tailsway" in k)
    assert set(data["tailSway"]["turns"]) == set(accessories.TAIL_SWAY)
    assert "acc_spin" in loop["bones"] and loop["bones"]["acc_spin"][-1][2] == 360  # (a turn goes round on)


def test_a_performance_is_written_as_the_actor_made_it():
    perf = engine_bundle.sample_performances("greeting")["me"]
    out = engine_bundle.performance_json(perf)
    json.dumps(out)
    assert out["formatVersion"] == 1 and out["duration"] == perf.duration
    assert set(out["layers"]) == set(perf.layers)
    for name, curves in perf.layers.items():
        assert sum(len(v) for v in out["layers"][name]["keys"].values()) == sum(len(v) for v in curves.keys.values())
        assert sum(len(v) for v in out["layers"][name]["pulses"].values()) == sum(len(v) for v in curves.pulses.values())
    assert [g["name"] for g in out["gestures"]] == [n for _, n in perf.gestures]
    assert out["lines"][0]["chars"] and {"speaker", "text", "line", "t0", "t1", "chars"} <= set(out["lines"][0])


def test_the_reference_frames_are_the_baked_motion():
    import acting
    perf = engine_bundle.sample_performances("greeting")["me"]
    frames = engine_bundle.reference_frames(perf, "human")
    m = acting._motion(perf, "x", 30, "human")
    assert len(frames) == m.frames + 1
    f = frames[40]
    for bone, bm in m.bones.items():
        t = list(bm.translate.value(40)) if bm.translate else [0, 0]
        s = list(bm.scale.value(40)) if bm.scale else [100, 100]
        r = float(bm.rotate.value(40)) if bm.rotate else 0.0
        want = [t[0], t[1], r, s[0] / 100, s[1] / 100]
        assert f["bones"].get(bone, [0, 0, 0, 1, 1]) == pytest.approx(want, abs=2e-5)
    for part, o in m.opacity.items():
        assert f["opacity"][part] == pytest.approx(float(o.value(40)), abs=2e-5)
    for part, targets in m.morphs.items():
        for target, track in targets.items():
            assert f["morphs"].get(part, {}).get(target, 0.0) == pytest.approx(float(track.value(40)), abs=2e-5)


def test_the_effects_chat_plays_swap_and_plain_effects_and_every_plan_has_its_clips(tmp_path):
    import acting
    import rig_pose
    data = engine_bundle.acting_data()
    plans = engine_bundle.sample_performances("effects")
    effects = {n for p in plans.values() for _, _, n in p.effects}
    assert effects & acting.EFFECT_SWAPS and effects - acting.EFFECT_SWAPS
    assert any(p.gestures or p.marks for p in plans.values())
    for sample in engine_bundle.SAMPLES:
        for perf in engine_bundle.sample_performances(sample).values():
            assert {n for _, n in perf.gestures} <= set(data["gestures"])
            assert {n for _, n in perf.marks} <= set(data["marks"])
            assert {n for _, _, n in perf.effects} <= set(data["effects"]) <= set(rig_pose.EFFECTS)


def test_the_boundary_chat_has_a_clip_on_the_middle_of_two_frames_and_is_not_in_the_index(tmp_path):
    import acting
    plans = engine_bundle.sample_performances("boundary")
    starts = [s for p in plans.values() for s, _ in list(p.gestures) + list(p.marks)]
    starts += [s for p in plans.values() for s, _, _ in p.effects]
    assert any(abs(s * acting.FPS % 1 - 0.5) < 1e-9 for s in starts)
    assert "boundary" in engine_bundle.SAMPLES and "boundary" in engine_bundle.FIXTURE_ONLY
    engine_bundle.acting_fixtures(tmp_path)
    index = json.loads((tmp_path / "performances" / "index.json").read_text())
    assert "boundary" not in [s["id"] for s in index["samples"]]
    assert {s["id"] for s in index["samples"]} == set(engine_bundle.SAMPLES) - set(engine_bundle.FIXTURE_ONLY)
    for who in ("me", "other"):
        assert (tmp_path / "performances" / f"boundary__{who}.json").exists()
        assert (tmp_path / "acting" / f"boundary__{who}__human.frames.json").exists()
    # the chats the performances were made of are written too: the engine plans them itself
    chats = json.loads((tmp_path / "acting" / "chats.json").read_text())
    assert set(chats) == set(engine_bundle.SAMPLES) and chats["boundary"] == engine_bundle.sample_chat("boundary")
    assert chats["effects"]["lines"][0] == {"who": "other", "text": "나 오늘 고백받았어. 안녕!", "emotion": "love", "intensity": 1.0}
    for sample in ("greeting", "boundary"):  # (as acting.chat_motions makes both: the shorter planned again to the longer's length)
        perfs = {w: acting.perform(acting.chat_script(chats[sample], w)) for w in acting.CHAT_SIDES}
        until = max(p.duration for p in perfs.values())
        for who, p in perfs.items():
            p = p if p.duration == until else acting.perform({**acting.chat_script(chats[sample], who), "until": until})
            assert json.loads(json.dumps(engine_bundle.performance_json(p))) == json.loads((tmp_path / "performances" / f"{sample}__{who}.json").read_text())


def test_the_picked_frames_of_every_sample_are_within_its_length_and_cover_its_moments(tmp_path):
    import acting
    picks = engine_bundle.acting_picks(tmp_path)
    assert json.loads((tmp_path / "acting" / "picks.json").read_text()) == picks
    assert {(p["sample"], p["who"]) for p in picks} == {(s, w) for s in engine_bundle.SAMPLES for w in ("me", "other")}
    assert len({(p["sample"], p["who"], p["frame"]) for p in picks}) == len(picks)  # (each frame once)
    assert {p["combo"] for p in picks if p["who"] == "me"} == {"basic"} and {p["combo"] for p in picks if p["who"] == "other"} == {"coat"}
    for sample in engine_bundle.SAMPLES:
        for who, perf in engine_bundle.sample_performances(sample).items():
            last = int(round(perf.duration * acting.FPS))
            mine = sorted(p["frame"] for p in picks if p["sample"] == sample and p["who"] == who)
            assert mine and mine[0] >= 0 and mine[-1] <= last
            assert last // 3 in mine and 2 * last // 3 in mine
            for start, _ in perf.marks:
                assert min(last, int(round(start * acting.FPS)) + 10) in mine
            for start, end, _ in perf.effects:
                assert (int(round(start * acting.FPS)) + int(round(end * acting.FPS))) // 2 in mine
    assert any(p["frame"] for p in picks if p["sample"] == "effects") and len(picks) > 40


FUNCTIONS_THE_ACTOR_RUNS = (
    "perform", "speak_span", "parse_line", "classify", "syllable_mouths", "mouth_beats", "char_mouth", "intonation",
    "budget", "ladder", "blend", "behavior", "with_moods", "mood_step", "mood_worn", "felt_step", "heard_of", "at_once",
    "direct", "ask", "question_kind", "raspberry", "wink", "micro", "bow_head", "shake_head", "emoji_feeling", "recipe",
    "matched", "point_of", "plain", "says", "first_word", "shield", "unshield", "link_chars", "syllable_chars",
    "laugh_chars", "opening", "close", "as_mix", "rule_gestures")


def test_every_constant_the_actor_reads_is_in_the_rules():
    import inspect
    import re
    import acting
    rules = engine_bundle.rules_data()
    read = set()
    for name in FUNCTIONS_THE_ACTOR_RUNS:
        if hasattr(acting, name):
            read |= {n for n in re.findall(r"\b[A-Z][A-Z0-9_]*\b", inspect.getsource(getattr(acting, name)))
                     if hasattr(acting, n)}
    assert read, "no function of the actor was inspected"
    missing = {n for n in read if n not in rules and n not in rules["_notData"]}
    assert not missing, f"not exported yet: {sorted(missing)}"
    json.dumps(rules)


def test_the_interrupt_blend_is_in_the_rules():
    """The time both avatars take to go over to waiting when a chat is interrupted: the studio (chat_interrupt.py)
    and the engine (Chat::interrupt_blend) read one value."""
    import acting
    assert engine_bundle.rules_data()["INTERRUPT_BLEND"] == acting.INTERRUPT_BLEND
    assert 0 < acting.INTERRUPT_BLEND <= 10  # (the engine blends over 0 to MAX_BLEND = 10 s)


def test_the_rules_keep_the_order_and_the_shapes():
    import acting
    import chat_classify
    rules = engine_bundle.rules_data()
    assert list(rules["KEYWORDS"]) == list(acting.KEYWORDS)
    assert {"blink_every", "speed"} <= set(rules["BEHAVIORS"]["neutral"])
    assert all(isinstance(p, list) and len(p) == 2 and isinstance(p[0], list) for p in rules["JOIN"])
    assert len(rules["JOIN"]) == len(acting.JOIN)
    assert all(isinstance(p, list) and len(p) == 2 for p in rules["CLOSE"]) and len(rules["CLOSE"]) == len(acting.CLOSE)
    assert rules["LIPS_SHUT"] == sorted(acting.LIPS_SHUT)
    for name in ("PLAIN_LEVEL", "V2_LEVELS", "LEVELS", "REACTIONS", "FACE_MIN_P", "FACE_MIN_P_FOR", "CUE_MIN_P", "FEELS", "CUES"):
        assert name in rules, name
    assert rules["FEELS"] == chat_classify.FEELS
    assert rules["expressions"] == list(acting.LABELS)
    assert rules["gestureInfo"]["wave"]["frames"] == acting.gesture_motion("wave").frames
    assert set(rules["gestureInfo"]) == set(engine_bundle.acting_data()["gestures"])
    assert set(rules["markInfo"]) == set(acting.MARK_CLIPS)
    assert "GESTURE_BONE" in rules["_notData"] and "GESTURE_BONE" not in rules
    assert json.loads(json.dumps(rules)) == rules
    assert engine_bundle.shared_data()["rules"] == rules


def test_the_rules_carry_every_regex_of_the_actor_as_it_is_written():
    import re
    import acting
    patterns = engine_bundle.rules_data()["_patterns"]
    compiled = {}  # {name: [regex]} of the actor's constants that are regexes, or dicts of them
    for name, v in vars(acting).items():
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
            continue
        if isinstance(v, re.Pattern):
            compiled[name] = [v]
        elif isinstance(v, dict) and v and all(isinstance(e, re.Pattern) for e in v.values()):
            compiled[name] = list(v.values())
    assert set(patterns) == set(compiled) >= {"TAG", "LINK", "NOT_AN_END", "LAUGH_RUN", "LOVE_END", "KEYWORD_GUARDS"}
    assert patterns["TAG"] == acting.TAG.pattern and patterns["LINK"] == acting.LINK.pattern
    assert patterns["KEYWORD_GUARDS"] == {word: p.pattern for word, p in acting.KEYWORD_GUARDS.items()}
    assert set(patterns) <= set(engine_bundle.rules_data()["_notData"])
    # the engine writes each one again by hand from its text alone: a flag (re.I, re.M...) would change what it
    # matches without changing the text the engine's tests compare
    assert all(p.flags == re.UNICODE for ps in compiled.values() for p in ps)


def test_the_planner_chat_sets_have_the_sizes_the_rust_port_is_compared_on():
    sets = engine_bundle.planner_chat_sets()
    assert len(sets["samples"]) == 32 and len(sets["corpus"]) == 300
    assert len(sets["rules"]) >= 5 and len(sets["edges"]) >= 5
    ids = [c["id"] for chats in sets.values() for c in chats]
    assert len(ids) == len(set(ids))
    # the speaker's side alone: the samples, every chat of the rules and the edges, every second of the corpus and of v4
    solo = sets["solo"]
    assert len(solo) == 32 + len(sets["rules"]) + len(sets["edges"]) + 150 + 150
    assert all(l["who"] == "me" for c in solo for l in c["chat"]["lines"])
    assert [c["id"] for c in solo[32:]] == [f"solo-{c['id']}" for c in (
        *sets["rules"], *sets["edges"], *sets["corpus"][::2], *sets["v4"][::2])]
    by_id = {c["id"]: c["chat"] for chats in sets.values() for c in chats}
    for c in solo[32:]:
        whole = by_id[c["id"][len("solo-"):]]
        assert [{k: v for k, v in l.items() if k not in ("who", "reaction")} for l in whole["lines"]] == \
            [{k: v for k, v in l.items() if k != "who"} for l in c["chat"]["lines"]]
        assert c["chat"]["at_once"] == whole["at_once"] and c["chat"].get("rate") == whole.get("rate")
    assert any("rate" in c["chat"] for c in solo) and any(l.get("hidden") for c in solo for l in c["chat"]["lines"])
    assert any(b and b.get("face") for c in solo for l in c["chat"]["lines"] for b in l.get("beats") or [])
    assert {c["chat"]["at_once"] for c in sets["samples"]} == {True, False}
    # the corpus' labels were turned into the fields the actor reads, by chat_classify.to_line_v2
    assert all("beats" in l for c in sets["corpus"] for l in c["chat"]["lines"])
    assert {c["chat"]["lines"][0]["who"] for c in sets["corpus"]} == {"other"}


def test_the_v4_set_holds_dialogues_labelled_with_a_face_and_an_act():
    sets = engine_bundle.planner_chat_sets()
    v4 = sets["v4"]
    assert len(v4) == 300 and all(c["id"].startswith("v4-") for c in v4)
    assert not {c["id"] for c in v4} & {c["id"] for c in sets["corpus"]}
    assert {c["chat"]["lines"][0]["who"] for c in v4} == {"other"}
    beats = [b for c in v4 for l in c["chat"]["lines"] for b in l["beats"] if b]
    assert beats and all("face" in b and "act" in b for b in beats)
    assert any(b.get("hold") is True for b in beats)  # (a feeling held in)
    assert any(b.get("sure") is not None for b in beats)  # (a face the model was this sure of)
    # every third carries an fp on its beats and says so; the others have none
    noted = [c["id"] for c in v4 if c["chat"].get("note") == "fp"]
    assert noted == [c["id"] for c in v4[::3]]
    unsure = [b["sure"] for c in v4[::3] for l in c["chat"]["lines"] for b in l["beats"] if b and b.get("sure") is not None]
    assert unsure and min(unsure) >= 0.2 and max(unsure) <= 1.0 and min(unsure) < 0.5 < max(unsure)
    assert not any(b.get("sure") is not None for c in v4 if c["chat"].get("note") != "fp"
                   for l in c["chat"]["lines"] for b in l["beats"] if b)


@pytest.fixture(scope="module")
def planner(tmp_path_factory):
    out = tmp_path_factory.mktemp("planner")
    engine_bundle.planner_fixtures(out, corpus=5, v4=(4, 2))
    return out / "planner"


def test_the_planner_writes_v4_chats_whose_lines_carry_a_face_and_an_act(planner):
    index = json.loads((planner / "chats" / "index.json").read_text())
    assert len(index["v4"]) == 6 and all(i.startswith("v4-") for i in index["v4"])
    chats = [json.loads((planner / "chats" / f"{i}.json").read_text()) for i in index["v4"]]
    beats = [b for c in chats for l in c["chat"]["lines"] for b in l["beats"] if b]
    assert any("face" in b and "act" in b for b in beats)
    assert any(b.get("sure") is not None for b in beats)
    assert chats[0]["chat"]["note"] == "fp" and set(chats[0]["plans"]) == {"me", "other"}


def test_the_planner_fixtures_are_written_with_their_shapes(planner):
    import acting
    index = json.loads((planner / "chats" / "index.json").read_text())
    assert set(index) == {"samples", "rules", "corpus", "v4", "edges", "solo"} and len(index["corpus"]) == 5
    assert len(index["samples"]) == 32 and len(index["solo"]) == 32 + len(index["rules"]) + len(index["edges"]) + 3 + 3
    for ids in index.values():
        assert all((planner / "chats" / f"{i}.json").exists() for i in ids)
    rnd = json.loads((planner / "random.json").read_text())
    assert len(rnd) == 40 and all(len(e["random"]) == 200 and len(e["choice"]) == 200 and len(e["uniform"]) == 200
                                  and len(e["mixed"]) == 300 for e in rnd)
    first = rnd[0]
    assert first["random"][0] == __import__("random").Random(first["seed"]).random()
    texts = [e for e in rnd if "text" in e]
    assert len(texts) == 20 and texts[0]["seed"] == int(__import__("hashlib").sha1(texts[0]["text"].encode()).hexdigest()[:8], 16)
    sentences = json.loads((planner / "sentences.json").read_text())
    inputs = {e["text"] for e in sentences}
    for edge in ("", "   ", "[기쁨:0.8]좋아", "[슬픔 0.5]싫어", "[윙크]", "[속마음:걱정]괜찮아", "[기쁨", "Mr. Kim is here.", "😀"):
        assert edge in inputs, edge
    assert any(len(e["text"]) >= 2000 for e in sentences) and any("beats" in e for e in sentences)
    one = next(e for e in sentences if e["text"] == "[기쁨:0.8]좋아")
    s = one["sentences"][0]
    assert set(s) == {"text", "end", "emotion", "intensity", "tags", "tagged", "plain", "face", "act", "sure", "hold", "cap",
                      "interjection"}
    assert s["emotion"] == [["joy", 1.0]] and s["tagged"] is True
    # ...and lines judged in the ways the corpus' labels are not: the acting model's face and act, a feeling held in,
    # a mix of feelings, a sentence without a beat
    judged = [s for e in sentences for s in e["sentences"]]
    assert any(s["face"] and s["act"] != "none" and s["sure"] for s in judged) and any(s["hold"] for s in judged)
    assert any(len(s["emotion"]) > 1 for e in sentences if isinstance(e.get("emotion"), dict) for s in e["sentences"])
    assert any(None in e["beats"] for e in sentences if "beats" in e)
    # each text rule's own answer, for the texts made to go through the regexes and for every line of the chats
    texts = {e["text"]: e for e in json.loads((planner / "texts.json").read_text())}
    assert set(texts) >= inputs and set(texts) >= set(engine_bundle.PATTERN_TEXTS)
    assert texts["kim@example.com"]["links"] == [[0, 15]] and texts["푸하하"]["laughs"] == [[0, 3]]
    assert texts["[a][b]"]["split"] == ["", "a", "", "b", ""] and texts["3.14"]["shield"] == "3\U0000202414"
    assert texts["회사랑 사랑해"]["says"] == ["사랑"] and texts["좋아해요~ ㅎㅎ♡"]["love"] is True and texts["안 돼!"]["first"] == "안돼"
    assert texts["Hello world"]["syllables"] == [1, 4, 7] and texts["😂😂 ❤❤"]["emoji"] == ["joy", "laugh", 0.7]
    assert texts["[기쁨:abc]좋아"]["raises"] == "ValueError" and texts["안녕 [ ]"]["raises"] == "IndexError"
    assert texts["[기쁨:abc]"]["raises"] is None  # (a tag with no words after it is never read)
    assert not any(texts[t]["raises"] for t in inputs)  # (what parse_line raises on has no sentences to compare)
    mouths = json.loads((planner / "mouths.json").read_text())
    assert len(mouths) >= 300 and {e["rate"] for e in mouths} >= {acting.SYLLABLE}
    assert len({e["rate"] for e in mouths}) == 3
    m = mouths[0]
    syl, stop = acting.syllable_mouths(m["text"], m["t0"], m["rate"])
    assert m["stop"] == stop and len(m["syllables"]) == len(syl)
    assert m["beats"] == [[a, b, p, list(map(list, pose.items())), ss, se]
                          for a, b, p, pose, ss, se in acting.mouth_beats(syl)]
    lines = json.loads((planner / "lines.json").read_text())
    judged_chats = engine_bundle.judged_chats()  # (after the sets' chats: judged as the corpus is not, no plans made)
    assert len(lines) == sum(len(ids) for ids in index.values()) + len(judged_chats) and all(
        len(e["moods"]) == len(e["budget"]) == len(e["at_once"]) == len(e["lines"]) for e in lines)
    assert [e["lines"] for e in lines[-len(judged_chats):]] == json.loads(json.dumps([c["lines"] for c in judged_chats]))
    cut = [a for e in lines[-len(judged_chats):] for a in e["at_once"] if len(a["out"]) < len(a["in"])]
    assert cut and any(s["sure"] for a in cut for s in a["out"]) and any(s["hold"] for a in cut for s in a["in"])
    samples = json.loads((planner / "chat_samples.json").read_text())
    assert len(samples) == 16 and samples[0].keys() == {"id", "title", "lines"} and samples[0]["lines"][0].keys() == {"who", "text"}


def test_the_recipes_and_the_feelings_are_written_as_the_actor_answers(planner):
    import dataclasses
    import acting
    recipes = json.loads((planner / "recipes.json").read_text())
    assert len(recipes) == len(acting.RECIPES["faces"]) * (len(acting.RECIPES["acts"]) + 2)
    one = next(r for r in recipes if (r["face"], r["act"]) == ("joy", "thank"))
    assert one["recipe"] == json.loads(json.dumps(acting.recipe("joy", "thank"))) and one["matched"]["pair"] is False
    assert "mark" not in next(r for r in recipes if (r["face"], r["act"]) == ("angry", "no_such_act"))["recipe"]
    assert any(r["matched"]["pair"] for r in recipes)
    feelings = json.loads((planner / "feelings.json").read_text())
    assert len(feelings) >= 500 and any(f["under"] for f in feelings) and any(len(f["mix"]) == 3 for f in feelings)
    f = feelings[-1]
    mix, under = dict(f["mix"]), (dict(f["under"][0]), f["under"][1]) if f["under"] else None
    assert f["ladder"] == [list(p) for p in acting.ladder(mix, f["intensity"]).items()]
    assert f["behavior"] == json.loads(json.dumps(dataclasses.asdict(acting.behavior(mix, f["intensity"], under))))
    assert any(f["behavior"]["look_to"] for f in feelings) and any(f["behavior"]["look_to"] is None for f in feelings)


def test_the_character_classes_are_pythons_for_every_code_point(planner):
    import re
    import unicodedata
    classes = json.loads((planner / "charclasses.json").read_text())
    assert classes["unicode"] == unicodedata.unidata_version
    inside = lambda name, ch: any(a <= ord(ch) <= b for a, b in classes[name])  # noqa: E731
    for name in ("isspace", "isalpha", "re_space", "re_word", "re_digit"):
        runs = classes[name]
        assert all(a <= b for a, b in runs) and all(p[1] + 1 < q[0] for p, q in zip(runs, runs[1:])), name
        assert not any(a <= 0xDFFF and b >= 0xD800 for a, b in runs), name  # (no surrogates: not a Rust char)
    for ch in " \t\x1c\x1f\U00003000\xa0aZ가ㅋ１1٣²Ⅷ_-.\U00000301Ⓐ😀\U0002ebf0":
        assert inside("isspace", ch) == ch.isspace() and inside("isalpha", ch) == ch.isalpha(), repr(ch)
        assert inside("re_space", ch) == bool(re.match(r"\s", ch)) and inside("re_word", ch) == bool(re.match(r"\w", ch))
        assert inside("re_digit", ch) == bool(re.match(r"\d", ch)), repr(ch)
    lower = dict(classes["lower"])
    assert lower[ord("A")] == "a" and lower[0x130] == "i\U00000307" and ord("a") not in lower and ord("가") not in lower
    assert all(chr(c).lower() == to != chr(c) for c, to in classes["lower"])


def test_the_number_cases_are_pythons_own(planner):
    numbers = json.loads((planner / "numbers.json").read_text())
    assert len(numbers["round"]) > 300 and all(round(x, n) == r for x, n, r in numbers["round"])
    assert [0.125, 2, 0.12] in numbers["round"] and [2.675, 2, 2.67] in numbers["round"] and [0.5, 0, 0.0] in numbers["round"]
    assert len(numbers["sum"]) > 100 and all(sum(xs) == r for xs, r in numbers["sum"])
    assert [[0.1] * 10, 1.0] in numbers["sum"]  # (compensated since Python 3.12: one by one it is 0.9999999999999999)
    for text, want in numbers["float"]:
        try:
            assert float(text) == want, text
        except ValueError:
            assert want is None, text
    assert ["0.5", 0.5] in numbers["float"] and ["abc", None] in numbers["float"] and ["1_000.5", 1000.5] in numbers["float"]
    for text in numbers["floatRefused"]:  # (Python reads these; the engine refuses them on purpose)
        float(text)
    assert "nan" in numbers["floatRefused"] and "inf" in numbers["floatRefused"]
    # a number written with two digits, as the actor writes a sentence end's time into the seed of its blink
    assert len(numbers["fixed"]) > 300 and all(f"{x:.{n}f}" == text for x, n, text in numbers["fixed"])
    assert [0.125, 2, "0.12"] in numbers["fixed"] and [0.375, 2, "0.38"] in numbers["fixed"]
    assert [2.675, 2, "2.67"] in numbers["fixed"] and [1.005, 2, "1.00"] in numbers["fixed"]
    # a curve's key time rounded to a millionth: a half goes by the exact binary value (5e-7 lies under it)
    assert len(numbers["round6"]) > 500 and all(round(x, 6) == r for x, r in numbers["round6"])
    assert [5e-7, 0.0] in numbers["round6"] and [1.5e-6, 2e-6] in numbers["round6"] and [1e300, 1e300] in numbers["round6"]


def test_the_times_a_line_is_heard_over_are_written_as_the_actor_asks_for_them(planner):
    import acting
    spans = json.loads((planner / "spans.json").read_text())
    index = json.loads((planner / "chats" / "index.json").read_text())
    ids = [i for name in engine_bundle.SPAN_SETS for i in index[name]]
    assert {s["chat"] for s in spans} <= set(ids) and {s["me"] for s in spans} == {"me", "other"}
    assert any(s["span"] is None for s in spans) and any(s["rate"] for s in spans)
    # one case made again: the line with what came before it (with_moods), as the listener's plan gives it
    case = next(s for s in spans if s["chat"] == "sample-greeting-said" and s["me"] == "me")
    chat = json.loads((planner / "chats" / "sample-greeting-said.json").read_text())["chat"]
    line = acting.with_moods(chat["lines"], lambda l: l.get("who"))[case["line"]]
    assert line["who"] == "other"
    assert json.loads(json.dumps(acting.speak_span(line, case["t"], case["line"], case["rate"]))) | case["span"] == \
        json.loads(json.dumps(acting.speak_span(line, case["t"], case["line"], case["rate"])))
    assert set(case["span"]) == {"t0", "t1", "ends", "chars"} and case["span"]["t0"] == case["t"]
    # every line heard in a chat has its case: the lines of the other, in order, for each avatar
    heard = [k for k, l in enumerate(chat["lines"]) if l["who"] != "me"]
    assert [s["line"] for s in spans if s["chat"] == "sample-greeting-said" and s["me"] == "me"] == heard
    assert acting.speak_span is not None and acting.speak_span.__name__ == "speak_span"  # (put back after the recording)


def test_a_chat_file_holds_the_chat_and_the_plans_the_actor_makes_again(planner):
    import acting
    index = json.loads((planner / "chats" / "index.json").read_text())
    for set_name, solo in (("samples", False), ("solo", True), ("corpus", False), ("v4", False), ("edges", False)):
        file = json.loads((planner / "chats" / f"{index[set_name][0]}.json").read_text())
        chat = file["chat"]
        if solo:
            assert set(file["plans"]) == {"me"}
            again = engine_bundle.performance_json(acting.perform(acting.chat_script(chat, "me")))
        else:
            assert set(file["plans"]) == {"me", "other"}
            perfs = {w: acting.perform(acting.chat_script(chat, w)) for w in acting.CHAT_SIDES}
            until = max(p.duration for p in perfs.values())
            again = engine_bundle.performance_json(perfs["other"] if perfs["other"].duration == until else
                                                   acting.perform({**acting.chat_script(chat, "other"), "until": until}))
            assert file["plans"]["me"]["duration"] == file["plans"]["other"]["duration"] == until
        assert json.loads(json.dumps(again)) == file["plans"]["other" if not solo else "me"]


def test_the_references_name_what_they_were_made_from(tmp_path):
    import hashlib
    import acting  # noqa: F401 (a module imported from the checkout is a source)
    root = engine_bundle.ROOT
    engine_bundle.note_reads()
    (root / "catalog" / "chat_samples.json").read_text(encoding="utf-8")
    (tmp_path / "written.json").write_text("{}")  # (written, not read; and read again from where the references go)
    (tmp_path / "written.json").read_text()
    made = root / "build" / "sources_test.txt"   # (read, but made by the pipeline: no source)
    made.parent.mkdir(exist_ok=True)
    made.write_text("x")
    try:
        made.read_text()
        hashes = engine_bundle.source_hashes(tmp_path)
    finally:
        made.unlink()
    for name in ("pipeline/acting.py", "pipeline/engine_bundle.py", "catalog/chat_samples.json", *engine_bundle.SOURCES_BESIDE):
        assert hashes[name] == hashlib.sha1((root / name).read_bytes()).hexdigest(), name
    assert list(hashes) == sorted(hashes) and not any(name.startswith(("build/", ".venv/")) or "written" in name for name in hashes)


def test_importing_the_bundle_module_reads_no_file_it_would_note_only_afterwards():
    # main() notes the files read after the imports: the recipes acting reads when it is imported (catalog/recipes.json)
    # would be left out of sources.json if the imports brought acting in (motion_graphics does, through rig_pose)
    import subprocess
    import sys
    code = ("import sys\n"
            "opened = []\n"
            "sys.addaudithook(lambda event, args: event == 'open' and opened.append(str(args[0])))\n"
            f"sys.path.insert(0, {str(engine_bundle.ROOT / 'pipeline')!r})\n"
            "import engine_bundle\n"
            "print([p for p in opened if p.endswith('recipes.json')], 'acting' in sys.modules)\n")
    out = subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True, cwd=engine_bundle.ROOT)
    assert out.stdout.strip().splitlines()[-1] == "[] False"


def test_the_rules_carry_what_the_acting_model_is_asked_and_answers_by():
    import chat_classify
    rules = engine_bundle.rules_data()
    for name in ("PROMPT_V4", "PROMPT_V6", "CUE_ALLOW", "CUE_SKIP_FACES", "FACES", "ACTS", "CATEGORIES", "HOLD", "MAX_BEATS",
                 "CONTEXT_MAX", "ME", "OTHER", "ACT_FEEL"):
        assert rules[name] == engine_bundle._plain(getattr(chat_classify, name)), name
    assert rules["FACES"] == list(chat_classify.FACES) and rules["ACTS"] == list(chat_classify.ACTS)
    assert list(rules["ACT_FEEL"]) == list(chat_classify.ACT_FEEL)
    assert (rules["MAX_BEATS"], rules["CONTEXT_MAX"], rules["HOLD"]) == (8, 3, "hold")


def test_the_rules_are_not_made_for_a_gesture_threshold_the_engine_lacks(monkeypatch):
    """The engine takes every gesture CUE_ALLOW and CUE_SKIP_FACES let through: a v6 threshold (CUE_MIN_P_V6) would
    need each gesture's probability, which it does not read. The bundle refuses one rather than act otherwise."""
    import chat_classify
    monkeypatch.setattr(chat_classify, "CUE_MIN_P_V6", 0.5)
    with pytest.raises(ValueError, match="CUE_MIN_P_V6"):
        engine_bundle.rules_data()


@pytest.fixture(scope="module")
def judge(tmp_path_factory):
    out = tmp_path_factory.mktemp("judge")
    engine_bundle.judge_fixtures(out, requests=40, answers=120, malformed=60, chats=3)
    return out / "judge"


def test_a_request_is_what_the_classifier_sends_the_server(judge):
    import acting
    import chat_classify as cc
    requests = json.loads((judge / "requests.json").read_text())
    assert len(requests) >= 40 and any(r["request"] is None for r in requests)
    assert {len(r["context"]) for r in requests} >= {0, 1, 2, 3, 4, 5}
    assert [r["text"] for r in requests if r["format"] == "v4"] == [r["text"] for r in requests if r["format"] == "v6"]
    for r in requests:
        sentences = acting.sentences_of(r["text"])
        if not sentences or all(acting.interjection_feeling(s) for s in sentences):  # (interjections alone: as listed)
            assert r["request"] is None
            continue
        count = min(len(sentences), cc.MAX_BEATS)
        context = tuple((bool(m), t) for m, t in r["context"])[-cc.CONTEXT_MAX:]
        v6 = r["format"] == "v6"
        assert r["request"] == {"system": cc.PROMPT_V6 if v6 else cc.PROMPT_V4,
                                "content": cc.v2_content(sentences[:cc.MAX_BEATS], context),
                                "grammar": cc.v6_grammar(count) if v6 else cc.v4_grammar(count),
                                "maxTokens": 12 + (11 if v6 else 8) * count, "count": count}
    assert any(r["request"] and r["request"]["count"] == 8 and len(acting.sentences_of(r["text"])) > 8 for r in requests)


def test_an_answer_is_read_as_the_studio_reads_the_models(judge):
    import chat_classify as cc
    answers = json.loads((judge / "answers.json").read_text())
    kinds = {a["kind"] for a in answers}
    assert {"ok", "harm", "hidden", "emoji", "edge", "malformed"} <= kinds
    assert any(a["line"] != "error" and a["label"]["source"] == "rule" for a in answers)
    assert any(a["line"] != "error" and a["line"].get("blocked") for a in answers)
    assert any(a["tokens"] is None for a in answers) and any(a["tokens"] for a in answers)
    assert any(a["line"] == "error" and a["error"] == "ValueError" for a in answers)
    fps = [b["fp"] for a in answers if a["label"] != "error" for b in a["label"].get("beats", []) if "fp" in b]
    # (about the sureness each face is worn as said from: FACE_MIN_P, and FACE_MIN_P_FOR's own for angry and fear)
    near = [(b["face"], b["fp"]) for a in answers if a["label"] != "error" for b in a["label"].get("beats", []) if "fp" in b]
    assert min(fps) < cc.FACE_MIN_P <= max(fps)
    for faces in ({f for f, _ in near if f not in cc.FACE_MIN_P_FOR}, set(cc.FACE_MIN_P_FOR)):
        ps = [p for f, p in near if f in faces]
        edge = cc.face_min_p(next(iter(faces)))
        assert any(p == edge for p in ps) and any(edge - 0.01 < p < edge for p in ps), faces
    # an unsure face on a sentence with an emoji is worn as the emoji says
    assert any(b.get("sure") is not None and b["sure"] < cc.FACE_MIN_P for a in answers if a["kind"] == "emoji"
               for b in a["line"].get("beats", []) if b)
    for a in answers[::7]:  # (read again)
        tokens = None if a["tokens"] is None else [{"token": p, "logprob": lp} for p, lp in a["tokens"]]
        v6 = a["format"] == "v6"
        try:
            got = (cc.v6_parse if v6 else cc.v4_parse)(a["answer"], a["count"])
            if got:
                probs = [p["fp"] for p in cc.v6_probs(tokens)] if v6 else cc.v4_probs(tokens)
                if len(probs) >= len(got["beats"]):
                    got["beats"] = [{**b, "fp": round(p, 3)} for b, p in zip(got["beats"], probs)]
            label = {**got, "source": "model", "format": a["format"]} if got else {"source": "rule"}
            line = cc.to_line("me", a["text"], label)
        except Exception as e:  # noqa: BLE001
            assert a["line"] == "error" and a["error"] == type(e).__name__
            continue
        assert json.loads(json.dumps(line)) == a["line"] and json.loads(json.dumps(label)) == a["label"]


def test_a_v6_answer_carries_the_gestures_the_actor_takes(judge):
    """v6 answers: a gesture after the level, the actor taking it as kept_cue says (none outside CUE_ALLOW, none with a
    face CUE_SKIP_FACES names), and the broken gesture lines a model could write."""
    import chat_classify as cc
    answers = [a for a in json.loads((judge / "answers.json").read_text()) if a["format"] == "v6"]
    assert {"ok", "skip", "malformed"} <= {a["kind"] for a in answers}
    read = [a for a in answers if a["line"] != "error" and a["label"]["source"] == "model" and not a["line"].get("blocked")]
    pairs = [(b["face"], b["cue"], beat["cue"]) for a in read for b, beat in zip(a["label"]["beats"], a["line"]["beats"]) if beat]
    assert any(cue in cc.CUE_ALLOW and kept == cue for _, cue, kept in pairs)
    assert any(cue not in ("none", *cc.CUE_ALLOW) and kept == "none" for _, cue, kept in pairs)
    assert any(face in cc.CUE_SKIP_FACES.get(cue, ()) and kept == "none" for face, cue, kept in pairs)
    assert all(kept == cc.kept_cue(face, cue) for face, cue, kept in pairs)
    names = {a.get("name") for a in answers}
    assert {"unknown cue", "cue then hold", "hold then cue", "two cues", "cue as act"} <= names


def test_the_recorded_answers_of_the_model_are_read_as_the_studio_reads_them(judge):
    import chat_classify as cc
    record = json.loads((engine_bundle.ROOT / "engine/fixtures/judge_recorded.json").read_text())
    assert len(record["cases"]) == 60
    for c in record["cases"]:
        assert "".join(p for p, _ in c["tokens"]) == c["answer"], c["id"]
    lines = json.loads((judge / "recorded_lines.json").read_text())
    assert [l["id"] for l in lines] == [c["id"] for c in record["cases"]]
    # (interjections alone are no longer asked, acted as listed: the record asked them before; their answers are read)
    assert [l["id"] for l in lines if l["request"] is None] == ["short-2", "short-3"]
    stale = [l["id"] for l in lines if l["request"] is not None and l["request"] != l["recorded"]]
    assert not stale, f"the record's request is not what Python asks now ({stale[:3]}...): run tools/record_judge.py again"
    assert all(l["label"] != "error" and l["label"]["source"] == "model" for l in lines)
    assert sum(1 for l in lines if l["line"].get("blocked")) == 3
    assert sorted(l["label"]["category"] for l in lines if l["line"].get("blocked")) == ["hate", "profanity", "sexual"]
    fps = [b["fp"] for l in lines for b in l["label"]["beats"] if "fp" in b]
    assert min(fps) < cc.FACE_MIN_P


def test_the_recorded_answers_of_the_v6_model_are_read_as_the_studio_reads_them(judge):
    """The Gemma model's real answers (base and acting adapter, tools/record_judge.py --format v6) to the same sixty
    messages: asked as the studio asks now, read with their gestures."""
    import chat_classify as cc
    record = json.loads((engine_bundle.ROOT / "engine/fixtures/judge_recorded_v6.json").read_text())
    v4 = json.loads((engine_bundle.ROOT / "engine/fixtures/judge_recorded.json").read_text())
    assert record["format"] == "v6" and record["model"]["lora"].startswith("acting-gemma-c3")
    assert [c["id"] for c in record["cases"]] == [c["id"] for c in v4["cases"]]
    lines = json.loads((judge / "recorded_lines_v6.json").read_text())
    assert all(l["format"] == "v6" for l in lines)
    stale = [l["id"] for l in lines if l["request"] is not None and l["request"] != l["recorded"]]
    assert not stale, f"the record's request is not what Python asks now ({stale[:3]}...): run tools/record_judge.py --format v6 again"
    assert all(l["label"] != "error" and l["label"]["source"] == "model" for l in lines)
    assert sum(1 for l in lines if l["line"].get("blocked")) == 3
    cues = [b["cue"] for l in lines if not l["line"].get("blocked") for b in l["line"]["beats"] if b]
    assert any(c != "none" for c in cues) and all(c == "none" or c in cc.CUE_ALLOW for c in cues)


def test_the_chats_are_made_of_the_judged_lines_without_the_blocked(judge):
    import acting
    chats = json.loads((judge / "chats.json").read_text())
    assert len(chats) == 3
    assert {c["format"] for c in chats} == {"v4", "v6"}
    assert any(c["blocked"] for c in chats) and any(not c["blocked"] for c in chats)
    for c in chats:
        assert len(c["lines"]) == len(c["messages"])
        assert c["blocked"] == [n for n, l in enumerate(c["lines"]) if l.get("blocked")]
        assert c["chat"]["lines"] == [l for l in c["lines"] if not l.get("blocked")]
        assert set(c["plans"]) == {"me", "other"}
        assert c["plans"]["me"] == json.loads(json.dumps(engine_bundle.plan_chat(c["chat"])["me"]))


def test_a_sentence_read_alone_in_v6_takes_its_gesture_from_the_answer_alone(judge):
    """by_itself in v6: the beat read alone is the answer alone's, its gesture too, and the actor takes that gesture as
    kept_cue says (an angry face's fist: none)."""
    cases = {c["name"]: c for c in json.loads((judge / "alone.json").read_text())}
    assert {c["format"] for c in cases.values()} == {"v4", "v6"}
    threat = cases["v6 threat"]
    assert threat["asksAlone"] and threat["label"]["beats"][0]["face"] == "angry"
    assert threat["label"]["beats"][0]["cue"] == "fist" and threat["line"]["beats"][0]["cue"] == "none"
    looked = cases["v6 looked away"]
    assert looked["label"]["beats"][0]["cue"] == "look_away" and looked["line"]["beats"][0]["cue"] == "look_away"


# ---------------------------------------------------------------- the fixed motions (format 4: motions/<name>.json)
def test_a_motion_clip_is_the_motion_sampled_a_frame_for_every_motion_type():
    import motion_types
    m = engine_bundle.code_motion("smile")
    got = engine_bundle.motion_clips(m)
    assert got["name"] == "smile" and got["fps"] == 30 and got["frames"] == m.frames + 1
    assert got["faceSpan"] == ([float(v) for v in m.face_span] if m.face_span else None)
    assert set(got["types"]) == set(motion_types.TYPES)
    assert len(got["clips"]) == len({json.dumps(c, sort_keys=True) for c in got["clips"]})  # (each distinct clip once)
    frames = range(m.frames + 1)
    for t, i in got["types"].items():
        v = motion_types.variant(m, t)
        clip = got["clips"][i]
        assert set(clip["bones"]) == set(v.bones)
        for b, bm in v.bones.items():
            assert clip["bones"][b] == [engine_bundle._bone_value(bm, f) for f in frames], (t, b)
        for p, tr in v.opacity.items():
            assert clip["opacity"][p] == [engine_bundle._r5(tr.value(f)) for f in frames], (t, p)
        for p, ts in v.morphs.items():
            assert clip["morphs"][p] == {k: [engine_bundle._r5(tr.value(f)) for f in frames] for k, tr in ts.items()}
        for role, (color, tr) in v.tints.items():
            assert clip["tints"][role] == [color, [engine_bundle._r5(tr.value(f)) for f in frames]]


def test_the_fixtures_carry_every_code_motion():
    import motions
    assert engine_bundle.CODE_MOTIONS == tuple(make().name for make in motions.ALL) and len(engine_bundle.CODE_MOTIONS) == 37


def test_code_motion_is_made_once():
    assert engine_bundle.code_motion("smile") is engine_bundle.code_motion("smile")


def test_an_unknown_code_motion_is_a_key_error():
    with pytest.raises(KeyError):
        engine_bundle.code_motion("no_such_motion")


def test_the_bundle_keeps_its_old_files_byte_for_byte_with_the_motions(tmp_path):
    cat = Catalog()
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    engine_bundle.write_bundle(cat, keys, tmp_path / "a")
    engine_bundle.write_bundle(cat, keys, tmp_path / "b", motions=engine_bundle.CODE_MOTIONS)
    old = ["shared.json", "catalog.json"] + [p.relative_to(tmp_path / "a").as_posix()
                                             for p in (tmp_path / "a" / "items").rglob("*.json")]
    for f in old:
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f
    man = json.loads((tmp_path / "b" / "manifest.json").read_text())
    assert man["formatVersion"] == 4 and set(man["motions"]) == set(engine_bundle.CODE_MOTIONS)
    for name, e in man["motions"].items():
        assert e["frames"] == engine_bundle.code_motion(name).frames + 1, name
    entry = man["motions"]["smile"]
    clip = json.loads((tmp_path / "b" / entry["file"]).read_text())
    assert entry["file"] == "motions/smile.json" and entry["source"] == "code" and entry["frames"] == clip["frames"]
    assert json.loads((tmp_path / "a" / "manifest.json").read_text())["motions"] == {}


def test_the_motions_references_leave_the_acting_ones_as_they_are(tmp_path):
    """The motions' references are written beside the acting ones and change none of them (compared by their values:
    the key order of these files differs from run to run, a set's order)."""
    cat = Catalog()
    engine_bundle.acting_fixtures(tmp_path, cat)
    before = {p.relative_to(tmp_path).as_posix(): json.loads(p.read_text())
              for sub in ("performances", "acting") for p in (tmp_path / sub).glob("*.json")}
    picks = engine_bundle.motion_fixtures(tmp_path)
    after = {p.relative_to(tmp_path).as_posix(): json.loads(p.read_text())
             for sub in ("performances", "acting") for p in (tmp_path / sub).glob("*.json")}
    assert after == before and len(before) > 50
    assert {p["motion"] for p in picks} == set(engine_bundle.CODE_MOTIONS)
    frames = json.loads((tmp_path / "motions" / "smile__human.frames.json").read_text())
    assert len(frames["frames"]) == engine_bundle.code_motion("smile").frames + 1


MASK = {**BASIC, "faceitem": "faceitem015"}  # (catalog/fixes.json: it covers the eyes)


def _mask_bundle(tmp_path):
    cat = Catalog()
    keys = [f"{s}/{i}" for s, i in cat.selected_items(MASK)] + ["faceitem/faceitem001"]
    manifest = engine_bundle.write_bundle(cat, keys, tmp_path / "b")
    return cat, manifest


def test_the_manifest_tells_the_face_items_and_their_fade(tmp_path):
    import fragments
    _, man = _mask_bundle(tmp_path)
    assert man["items"]["faceitem/faceitem015"]["coversEyes"] is True
    assert man["items"]["faceitem/faceitem001"]["coversEyes"] is False  # (glasses: dimmed less, as a face item)
    assert all("coversEyes" not in e for k, e in man["items"].items() if not k.startswith("faceitem/"))
    assert man["faceFade"] == {"slot": "faceitem", "eyeCover": fragments.EYE_COVER_FADE, "faceItem": fragments.FACE_ITEM_FADE}
    assert json.loads((tmp_path / "b" / "manifest.json").read_text())["faceFade"] == man["faceFade"]


def test_eye_cover_values_follow_the_fade_keys():
    fade = {"opacity": 10, "frames": 6}
    assert engine_bundle.eye_cover_values(None, 60, fade) is None
    v = engine_bundle.eye_cover_values([10, 40], 60, fade)
    assert len(v) == 61
    assert v[:5] == [100] * 5 and v[10:41] == [10] * 31 and v[46:] == [100] * 15
    assert abs(v[7] - 55) < 1e-9 and abs(v[43] - 55) < 1e-9
    assert engine_bundle.eye_cover_values([0, 60], 60, fade) == [10] * 61


def test_the_fade_picks_carry_the_face_items_opacity(tmp_path):
    cat, man = _mask_bundle(tmp_path)
    manifest, shared, packs = engine_bundle.load_bundle(tmp_path / "b")
    pkg = engine_bundle.assemble(cat, manifest, shared, packs, MASK)
    faces = engine_bundle.fade_items(manifest, pkg)
    index = next(i for i, it in enumerate(pkg["items"]) if it["slot"] == "faceitem")
    assert faces == {index: "eyeCover"}
    picks = engine_bundle.motion_fixtures(tmp_path, ("smile", "idle"), {"mask": faces})
    fade = json.loads((tmp_path / "motions" / "smile.fade.json").read_text())
    assert json.loads((tmp_path / "motions" / "idle.fade.json").read_text()) == {"eyeCover": None, "faceItem": None}
    masked = [p for p in picks if p["combo"] == "mask"]
    assert masked and all(p["motion"] in engine_bundle.FADE_PICK_MOTIONS for p in masked)
    for p in masked:
        assert p["itemOpacity"] == {str(index): fade["eyeCover"][p["frame"]]}
    assert any(p["itemOpacity"][str(index)] < 100 for p in masked) and any(p["itemOpacity"][str(index)] == 100 for p in masked)
    assert all("itemOpacity" not in p for p in picks if p["combo"] in engine_bundle.MOTION_PICK_COMBOS)


# the acting gestures whose clip is not what the rules filter out of the motion clip it comes from:
# (gesture, motion type or "*", the first field apart). Not fixed here: the next stage sorts them out (the design, 6).
GESTURES_APART = set()


def test_the_acting_gestures_are_part_of_the_motion_clips():
    import acting
    import motion_types
    apart, names = set(), engine_bundle._gesture_names()
    assert len(names) >= 28  # (every gesture acting plays)
    for name in names:
        base = acting.gesture_motion(name).name
        if base not in engine_bundle.CODE_MOTIONS:
            apart.add((name, "*", "no code motion"))
            continue
        clips = engine_bundle.motion_clips(engine_bundle.code_motion(base))
        for t in motion_types.TYPES:
            want = engine_bundle._gesture_clip(name, t)
            got = engine_bundle.gesture_of_clip(clips["clips"][clips["types"][t]], name, want["frames"])
            if got == want:
                continue
            fields = ["frames"] if got["frames"] != want["frames"] else []
            for kind in ("bones", "opacity", "hidden"):
                fields += [f"{kind}:{k}" for k in sorted(set(got[kind]) | set(want[kind])) if got[kind].get(k) != want[kind].get(k)]
            apart.add((name, t, fields[0]))
    assert apart == GESTURES_APART


def test_bundle_size_counts_a_folder_alone(tmp_path):
    cat = Catalog()
    engine_bundle.write_bundle(cat, ["base/-"], tmp_path, motions=("smile", "cry", "angry"))
    files, size, packed = engine_bundle.bundle_size(tmp_path, "motions")
    assert files == 3 and 0 < packed < size
    assert engine_bundle.bundle_size(tmp_path)[0] > files


# ---------------------------------------------------------------- the hair (the engine bends it: hair.rs)
HAIR_RULES = ("REACH", "LIFT", "SWING", "TIP_SLOWER", "DAMPING", "SETTLE", "STEP", "PROBE", "WIND_SPAN", "WIND_MOST",
              "FLUTTER", "WIND_LIFT", "WIND_LAG", "FOLLOW_TIMES", "WIND_TIMES")


def test_the_hair_rules_carry_every_constant_the_spring_reads():
    import hair_motion
    rules = engine_bundle.hair_rules()
    assert set(rules) == set(HAIR_RULES)
    for name in HAIR_RULES:
        v = getattr(hair_motion, name)
        assert rules[name] == (list(v) if isinstance(v, tuple) else v), name
    json.dumps(rules)


def test_every_moving_hair_hangs_on_the_hair_chain(catalog, item_rigs):
    import hair_motion
    for item in hair_motion.moving_hairs(catalog):
        _, rig, _, owned = item_rigs("hair", item)
        for part, _, _ in hair_motion.chains_of(rig, owned, hair_motion.settings_for(item)):
            assert {b.name for b in rig.chain(part["bone"])} <= set(engine_bundle.HAIR_CHAIN), (item, part["name"])


def test_a_hair_pack_has_its_bending_layers_skinned(catalog, head_box, item_rigs):
    import hair_motion
    pack = engine_bundle.hair_pack(catalog, "hair001", head_box)
    names = {l["name"] for l in pack["layers"]}
    assert pack["item"] == "hair001" and names == {"front_hair", "core_hair", "back_hair"}
    for l in pack["layers"]:
        assert l["skinned"] and {f"{l['name']}_mid", f"{l['name']}_tip"} <= set(l["skinBones"]), l["name"]
        assert pack["bones"][f"{l['name']}_tip"]["parent"] == f"{l['name']}_mid"
    _, rig, _, owned = item_rigs("hair", "hair001")
    want = {p["name"]: (which, p["bone"], sp) for p, which, sp in hair_motion.chains_of(rig, owned, hair_motion.DEFAULT)}
    assert {c["layer"]: (c["part"], c["base"], c["span"]) for c in pack["chains"]} == want
    assert pack["bones"]["back_hair_mid"]["parent"] == want["back_hair"][1]
    assert engine_bundle.hair_pack(catalog, "hair032", head_box) is None  # (turned off in the tests' settings)


def test_the_bundle_files_are_the_same_with_hair_or_without(tmp_path):
    cat = Catalog()
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    with_hair = engine_bundle.write_bundle(cat, keys, tmp_path / "a", motions=("smile",))
    without = engine_bundle.write_bundle(cat, keys, tmp_path / "b", motions=("smile",), hair=False)
    files = lambda root: {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*.json")}
    a, b = files(tmp_path / "a"), files(tmp_path / "b")
    assert {k: v for k, v in a.items() if not k.startswith("hair/") and k != "manifest.json"} == \
        {k: v for k, v in b.items() if k != "manifest.json"}
    assert set(a) - set(b) == {"hair/hair001.json"}
    assert with_hair["hair"]["hair/hair001".split("/")[1]]["file"] == "hair/hair001.json"
    assert with_hair["hairSettings"] == {"hair001": engine_bundle.hair_motion.settings_for("hair001")}
    assert with_hair["hairRules"] == engine_bundle.hair_rules()
    assert not {"hair", "hairSettings", "hairRules"} & set(without)
    assert {k: v for k, v in with_hair.items() if not k.startswith("hair")} == without


def test_the_motion_clips_carry_the_head_chain_on_the_spring_grid():
    import hair_motion
    m = engine_bundle.code_motion("smile")
    clips = engine_bundle.motion_clips(m)
    grid = hair_motion._grid(m.frames)
    for c in clips["clips"]:
        assert set(c["headChain"]) <= set(engine_bundle.HAIR_CHAIN)
        assert all(len(v) == len(grid) == 4 * m.frames + 5 for v in c["headChain"].values())
    head = clips["clips"][clips["types"]["human"]]["headChain"]["head"]
    want = hair_motion._sample(m.bones["head"].rotate, grid, 0.0)
    assert [v[2] for v in head] == [round(float(x), 7) for x in want]


def test_the_hair_values_are_the_with_hair_tracks(item_rigs):
    import hair_motion
    _, rig, _, owned = item_rigs("hair", "hair001")
    smile = engine_bundle.code_motion("smile")
    got = engine_bundle.hair_values(rig, owned, smile, hair_motion.DEFAULT)
    _, moved = hair_motion.with_hair(rig, owned, smile, hair_motion.DEFAULT)
    assert got["frames"] == smile.frames and set(got["layers"]) == {"front_hair", "core_hair", "back_hair"}
    for layer, v in got["layers"].items():
        for point in ("mid", "tip"):
            track = moved.bones[f"{layer}_{point}"].translate
            assert v[point] == [[round(float(x), 6) for x in track.value(f)] for f in range(smile.frames + 1)]
            assert v[point][0] == [0.0, 0.0] and v[point][-1] == [0.0, 0.0]
    assert max(abs(x) for v in got["layers"].values() for p in v["tip"] for x in p) > 0.5


def test_the_acting_hair_values_have_no_wind(item_rigs):
    import hair_motion
    _, rig, _, owned = item_rigs("hair", "hair001")
    smile = engine_bundle.code_motion("smile")
    windy = {"front": {"follow": "normal", "wind": "strong"}, "back": {"follow": "normal", "wind": "strong"}}
    assert engine_bundle.hair_values(rig, owned, smile, windy, wind=False) == \
        engine_bundle.hair_values(rig, owned, smile, hair_motion.DEFAULT)
    assert engine_bundle.hair_values(rig, owned, smile, windy) != engine_bundle.hair_values(rig, owned, smile, hair_motion.DEFAULT)


def test_the_hair_package_swaps_the_bending_layers(tmp_path):
    cat = Catalog()
    keys = [f"{s}/{i}" for s, i in cat.selected_items(BASIC)]
    engine_bundle.write_bundle(cat, keys, tmp_path, motions=())
    manifest, shared, packs = engine_bundle.load_bundle(tmp_path)
    hairs = engine_bundle.load_hair(tmp_path, manifest)
    plain = engine_bundle.assemble(cat, manifest, shared, packs, BASIC)
    bent = engine_bundle.assemble(cat, manifest, shared, packs, BASIC, hair=hairs)
    order = lambda pkg: [f"{l['itemIndex']}:{l['name']}" for l in pkg["layers"]]
    assert order(bent) == order(plain)
    hair_index = next(i for i, it in enumerate(bent["items"]) if it["slot"] == "hair")
    shown = [l for l in bent["layers"] if l["itemIndex"] == hair_index and l["name"] in ("front_hair", "core_hair", "back_hair")]
    assert shown and all(l["skinned"] for l in shown)
    assert {"front_hair_mid", "back_hair_tip"} <= set(bent["items"][hair_index]["bones"])
    assert not any(l.get("skinned") for l in plain["layers"] if l["itemIndex"] == hair_index)


def test_the_hair_fixtures_and_picks(tmp_path):
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    (tmp_path / "acting").mkdir()
    (tmp_path / "acting" / "picks.json").write_text(json.dumps(
        [{"sample": "greeting", "who": "me", "combo": "basic", "frame": 30}]))
    picks = engine_bundle.hair_fixtures(tmp_path, cat, combos, motions=("smile",))
    smile = engine_bundle.code_motion("smile")
    values = json.loads((tmp_path / "hair" / "motion__smile__basic.json").read_text())
    frames = {p["frame"] for p in picks if p["kind"] == "motion" and p["combo"] == "basic"}
    assert engine_bundle._most_bent(values) in frames and {0, smile.frames} <= frames
    assert all(0 <= p["frame"] <= smile.frames for p in picks if p["kind"] == "motion")
    assert {"kind": "acting", "sample": "greeting", "who": "me", "combo": "basic", "frame": 30} in picks
    assert (tmp_path / "hair" / "acting__greeting__other.json").exists()


def test_the_hair_fixtures_cover_every_code_motion():
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    assert engine_bundle.HAIR_MOTIONS == engine_bundle.CODE_MOTIONS
    bending = engine_bundle.hair_combos(cat, combos)
    assert set(bending) == {"basic", "coat", "gloves", "sleeveless", "coloring", "mask", "front", "wind"}
    assert set(engine_bundle.HAIR_PICK_COMBOS) == {"basic", "coat", "front", "wind"}


def test_the_front_hair_bends_only_its_front(tmp_path):
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    engine_bundle.hair_fixtures(tmp_path, cat, {"front": combos["front"]}, motions=("smile",), acting_picks=False)
    values = json.loads((tmp_path / "hair" / "motion__smile__front.json").read_text())
    assert set(values["layers"]) <= {"front_hair", "core_hair"} and "front_hair" in values["layers"]


def test_the_wind_hair_blows_in_a_motion():
    cat = Catalog()
    combos = engine_bundle.fixture_combos(cat)
    head_box = catalog_rig.reference_head_box(cat)
    item, rigged = engine_bundle._hair_rig(cat, combos["wind"], head_box)
    assert item == "hair004"
    settings = hair_motion.settings_for(item)
    assert settings["front"]["wind"] == "normal" and settings["back"]["wind"] == "normal"
    smile = engine_bundle.code_motion("smile")
    blown = engine_bundle.hair_values(*rigged, smile, settings)
    still = engine_bundle.hair_values(*rigged, smile, settings, wind=False)
    assert any(blown["layers"][l]["tip"] != still["layers"][l]["tip"] for l in blown["layers"])


# ---------------------------------------------------------------- the designer motions marked for release
def test_a_released_designer_motion_is_in_the_bundle_as_the_users(tmp_path):
    user, left = user_motions.released(engine_bundle.USER_FIXTURES)
    assert list(user) == ["u_fixture_hungry"]
    assert left == {"u_fixture_flame": user_motions.RELEASE_GRAPHICS}
    manifest = engine_bundle.write_bundle(Catalog(), ["base/-"], tmp_path, motions=("smile",), user=user, hair=False)
    assert manifest["motions"]["u_fixture_hungry"]["source"] == "user"
    assert manifest["motions"]["u_fixture_hungry"]["file"] == "motions/u_fixture_hungry.json"
    assert manifest["motions"]["smile"]["source"] == "code"
    clip = json.loads((tmp_path / "motions" / "u_fixture_hungry.json").read_text())
    assert clip == json.loads(json.dumps(engine_bundle.motion_clips(user["u_fixture_hungry"])))


def test_without_released_motions_the_bundle_is_the_codes(tmp_path):
    cat = Catalog()
    a = engine_bundle.write_bundle(cat, ["base/-"], tmp_path / "a", motions=("smile",), hair=False)
    b = engine_bundle.write_bundle(cat, ["base/-"], tmp_path / "b", motions=("smile",), user={}, hair=False)
    assert a == b and {e["source"] for e in a["motions"].values()} == {"code"}
    files = lambda d: sorted(p.relative_to(d).as_posix() for p in d.rglob("*.json"))
    assert files(tmp_path / "a") == files(tmp_path / "b")


def test_the_help_says_the_released_designer_motions_go_in_whatever_motions_says():
    import subprocess
    import sys
    out = subprocess.run([sys.executable, str(engine_bundle.ROOT / "pipeline" / "engine_bundle.py"), "--help"],
                         capture_output=True, text=True, check=True).stdout
    assert "designer motions put into the release always go in" in " ".join(out.split())


def test_the_fixtures_play_the_released_fixture_motion(tmp_path):
    user, _ = user_motions.released(engine_bundle.USER_FIXTURES)
    picks = engine_bundle.motion_fixtures(tmp_path, motions=("smile",), user=user)
    assert (tmp_path / "motions" / "u_fixture_hungry__human.frames.json").is_file()
    assert (tmp_path / "motions" / "u_fixture_hungry.fade.json").is_file()
    assert {p["motion"] for p in picks} == {"smile", "u_fixture_hungry"}
