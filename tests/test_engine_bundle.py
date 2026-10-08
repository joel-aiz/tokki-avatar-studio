import json

import pytest

import catalog_rig
import engine_bundle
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
    assert manifest["formatVersion"] == engine_bundle.FORMAT_VERSION == 2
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
    assert set(combos) == {"basic", "coat", "gloves", "sleeveless", "coloring"}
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
               "LID_FLOOR": "lidFloor", "LID_REST": "lidRest", "LID_SHAPES": "lidShapes", "LID_TARGETS": "lidTargets",
               "MOUTH_INNER": "mouthInner", "MOUTH_MAX": "mouthMax", "MOUTH_OPENING": "mouthOpening",
               "MOUTH_TARGETS": "mouthTargets", "OPEN_SHAPES": "openShapes", "REGIONS": "regions",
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
    for name in ("PLAIN_LEVEL", "V2_LEVELS", "LEVELS", "REACTIONS", "FACE_MIN_P", "CUE_MIN_P", "FEELS", "CUES"):
        assert name in rules, name
    assert rules["FEELS"] == chat_classify.FEELS
    assert rules["expressions"] == list(acting.LABELS)
    assert rules["gestureInfo"]["wave"]["frames"] == acting.gesture_motion("wave").frames
    assert set(rules["gestureInfo"]) == set(engine_bundle.acting_data()["gestures"])
    assert set(rules["markInfo"]) == set(acting.MARK_CLIPS)
    assert "GESTURE_BONE" in rules["_notData"] and "GESTURE_BONE" not in rules
    assert json.loads(json.dumps(rules)) == rules
    assert engine_bundle.shared_data()["rules"] == rules


def test_the_planner_chat_sets_have_the_sizes_the_rust_port_is_compared_on():
    sets = engine_bundle.planner_chat_sets()
    assert len(sets["samples"]) == 32 and len(sets["solo"]) == 32 and len(sets["corpus"]) == 300
    assert len(sets["rules"]) >= 5 and len(sets["edges"]) >= 5
    ids = [c["id"] for chats in sets.values() for c in chats]
    assert len(ids) == len(set(ids))
    assert all(l["who"] == "me" for c in sets["solo"] for l in c["chat"]["lines"])
    assert {c["chat"]["at_once"] for c in sets["samples"]} == {True, False}
    # the corpus' labels were turned into the fields the actor reads, by chat_classify.to_line_v2
    assert all("beats" in l for c in sets["corpus"] for l in c["chat"]["lines"])
    assert {c["chat"]["lines"][0]["who"] for c in sets["corpus"]} == {"other"}


@pytest.fixture(scope="module")
def planner(tmp_path_factory):
    out = tmp_path_factory.mktemp("planner")
    engine_bundle.planner_fixtures(out, corpus=5)
    return out / "planner"


def test_the_planner_fixtures_are_written_with_their_shapes(planner):
    import acting
    index = json.loads((planner / "chats" / "index.json").read_text())
    assert set(index) == {"samples", "rules", "corpus", "edges", "solo"} and len(index["corpus"]) == 5
    assert len(index["samples"]) == 32 and len(index["solo"]) == 32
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
    assert set(s) == {"text", "end", "emotion", "intensity", "tags", "tagged", "plain", "face", "act", "sure", "hold", "cap"}
    assert s["emotion"] == [["joy", 1.0]] and s["tagged"] is True
    mouths = json.loads((planner / "mouths.json").read_text())
    assert len(mouths) >= 300 and {e["rate"] for e in mouths} >= {acting.SYLLABLE}
    assert len({e["rate"] for e in mouths}) == 3
    m = mouths[0]
    syl, stop = acting.syllable_mouths(m["text"], m["t0"], m["rate"])
    assert m["stop"] == stop and len(m["syllables"]) == len(syl)
    assert m["beats"] == [[a, b, p, list(map(list, pose.items())), ss, se]
                          for a, b, p, pose, ss, se in acting.mouth_beats(syl)]
    lines = json.loads((planner / "lines.json").read_text())
    assert len(lines) == 5 + 32 + 32 + len(index["rules"]) + len(index["edges"]) and all(
        len(e["moods"]) == len(e["budget"]) == len(e["at_once"]) == len(e["lines"]) for e in lines)
    samples = json.loads((planner / "chat_samples.json").read_text())
    assert len(samples) == 16 and samples[0].keys() == {"id", "title", "lines"} and samples[0]["lines"][0].keys() == {"who", "text"}


def test_a_chat_file_holds_the_chat_and_the_plans_the_actor_makes_again(planner):
    import acting
    index = json.loads((planner / "chats" / "index.json").read_text())
    for set_name, solo in (("samples", False), ("solo", True), ("corpus", False), ("edges", False)):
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
