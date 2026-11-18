# 헤어 모션 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every hair bends at its ends (roots fixed) and follows the head in every motion, and a 「헤어」 tab edits each hair's follow / wind by plan cards like the 악세사리 tab.

**Architecture:** A new `pipeline/hair_motion.py` adds a 2-bone chain and a skin to each hair layer on a rig *copy* and the chain's tracks to a motion *copy* (a damped spring driven by the head, plus a wind gust), called where `with_tail_sway` is called (bake, live compose, preview); settings live in `catalog/hair_motion.json`. A new `pipeline/hair_plan.py` is the hair's plan card (same shape as `item_plan`'s so the page's card code is reused); the studio's `/api/item-motion/*` endpoints branch on the hair slot; the page adds a `hairitems` tab to `ITEM_TABS`.

**Tech Stack:** Python 3 (numpy, the pipeline's `rig_model.Skin`), the studio server (`tools/studio_server.py`), browser JS (`catalog/studio/*.js`), node harness tests, Chrome tests.

**Spec:** `docs/superpowers/specs/2026-11-18-hair-motion-design.md`

## Global Constraints

- Settings are read only through `hair_motion.load()` (with `hair_motion.overridden` for unsaved previews). No other code opens `catalog/hair_motion.json`.
- `hair_motion.with_hair` never mutates the rig or motion it is given. With nothing to bend it returns the very objects it got.
- Items that are not hair: fragments, `motion_hash`, Lottie byte-identical to before. `catalog_rig.item_rig` is not changed. The engine bundle and its reference pictures are byte-identical (only `engine/fixtures/out/sources.json` hashes may change).
- Frame 0 and the last frame of every hair track are exactly `[0, 0]`. Points above the root line never move.
- UI copy is Korean. AI and designer words go to the page only through `esc`. Element ids are never shown.
- Spike values (spec 3.2/3.3) live as constants in `hair_motion.py` only.
- Commit subjects are English sentences describing the behaviour. Every commit ends with:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` and `Claude-Session: https://claude.ai/code/session_01WTjnrzvi45fV9Xioyhx2jV`. Work on `main` (memory: small follow-ups on main); push only when the user says so.
- A test that fails because hair now moves (spec behaviour change) is explained in the ledger before its expectation changes. Any other failing test: find the cause first.
- Test command: `.venv/bin/python -m pytest tests/ -q -x -p no:cacheprovider` (the full suite takes about 17 minutes; redirect to a file and read the tail).

## Review Focus

1. A front hair drawn as several paths / groups (`hair034`: 5 paths, 6 groups) or a back hair of 2–4 pieces (`hair014` ponytail): every path bends by the same weights, no piece left behind. → Task 1 `test_every_path_of_a_many_pieced_hair_bends_alike`.
2. A long acted script (thousands of frames) through `live_compose`: the spring must not make the acting preview slow. → Task 1 `test_a_long_motion_is_followed_quickly` (1800 frames under 1.5 s).
3. A hat that hides the front hair shows `core_hair`, which must bend by the front settings. → Task 2 `test_the_hair_under_a_hat_bends_by_the_front_settings`.
4. A preview asked with a motion name that is not a motion (a designer motion deleted meanwhile), or a non-string: 400 in Korean, nothing rigged. → Task 4 `test_a_hair_preview_needs_a_motion_there_is`.
5. A hand-edited `hair_motion.json` with a wrong value: `errors()` names it, and a save never writes one. → Task 1 `test_wrong_settings_are_named`, Task 4 `test_a_hair_save_writes_only_clean_settings`.

---

### Task 1: `hair_motion.py`: settings, chains and the two moves

**Files:**
- Create: `pipeline/hair_motion.py`, `catalog/hair_motion.json` (content `{}` + newline)
- Test: `tests/test_hair_motion.py`

**Interfaces:**
- Produces (later tasks use exactly these):
  - `HAIR_SLOT = "hair"`; `HAIR_MOTION: Path` (env `AVATAR_HAIR_MOTION`, else `ROOT/catalog/hair_motion.json`); `VERSION = 1`
  - `PARTS = {"front": ("front_hair", "core_hair"), "back": ("back_hair",)}`; `STRENGTHS = ("weak", "normal", "strong")`; `FOLLOWS = (*STRENGTHS, "off")`
  - `FOLLOW_TIMES = {"weak": 0.5, "normal": 1.0, "strong": 1.6}`; `WIND_TIMES = {"weak": 0.6, "normal": 1.0, "strong": 1.4}`
  - `DEFAULT = {"front": {"follow": "normal", "wind": None}, "back": {"follow": "normal", "wind": None}}`
  - `FACE_BOX = (146.0, 150.0, 391.0, 392.0)` (the sample face's points' box, canvas px)
  - `load(path=None) -> dict`; `overridden(settings_by_item)` (context manager, like `accessories.overridden`); `settings_for(item) -> dict` (DEFAULT filled in, deep copy)
  - `clean_settings(settings) -> dict` (missing parts/keys filled from DEFAULT; ValueError in Korean for an unknown part, key or value)
  - `errors(config, catalog) -> list[str]`; `save_settings(item, settings, path=None) -> None` (an item equal to DEFAULT is removed; written an item a line, sorted)
  - `fragment_tag(settings) -> str` (sha1 of `{"v": VERSION, "s": clean settings}` sorted JSON, first 12 hex)
  - `moves(settings) -> bool` (any part with follow != "off" or wind not None)
  - `span(layer_key, points) -> dict | None`: `{"root": y0, "bottom": y1, "x": cx, "hang": y1 - y0}` or None when `hang < MIN_HANG`
  - `catalog_points(catalog, item) -> {layer_key: ndarray (N, 2)}` (the catalog layer's paths flattened to canvas px, `bezier_points` of every subpath, as the rig's parts give them)
  - `parts_of(points_by_layer) -> {"front": [layer_key...], "back": [...]}` (only parts with a bendable layer, in PARTS order)
  - `with_hair(rig, owned, motion, settings) -> (rig, motion)`
- Consumes: `rig_model.Bone, BoneMotion, Skin, Track, LINEAR`; `svg_to_lottie.load_svg_paths, bezier_points, parse_d`; `svg_flatten.flatten` and `catalog_scene.FRAME, SCALE` (as `studio_server.item_layers` uses them).

Constants (spec 3.1–3.3, the spike's): `MIN_HANG = 30`; `FRONT_ROOT = 0.25` (face top + 0.25 × face height); `BACK_ROOT = (0.1, 0.5)` (max(layer top + 0.1 × layer height, face top + 0.5 × face height)); `REACH = {"front": 0.07, "back": 0.08}`; `LIFT = (0.05, 0.02)`; `SWING = {"front": 14, "back": 20}` frames, ×1.3 for the tip; `DAMPING = 0.3`; `SETTLE = 10`; `STEP = 0.25`, `PROBE = 0.5`; `WIND_SPAN = (0.1, 0.35, 0.6, 0.9)`; `FLUTTER = (16, 0.25)`; `WIND_LIFT = 0.15`; `WIND_LAG = 4`.

- [ ] **Step 1: Write the failing tests** in `tests/test_hair_motion.py` (a `hairs` fixture: `tmp_path/"hair_motion.json"` with `{}`, monkeypatch `hair_motion.HAIR_MOTION` and env `AVATAR_HAIR_MOTION`; a `rigged(item)` helper: `catalog_rig.item_rig(Catalog(), "hair", item, catalog_rig.reference_head_box(cat))` cached per module):
  - `test_settings_default_and_fill`: `settings_for("hair017") == DEFAULT`; after `save_settings("hair017", {"back": {"follow": "strong"}})`, `settings_for("hair017")["back"] == {"follow": "strong", "wind": None}` and `["front"] == DEFAULT["front"]`; `save_settings("hair017", DEFAULT)` leaves `load() == {}`.
  - `test_overridden_settings_win_inside_the_block_only`.
  - `test_wrong_settings_are_named`: `clean_settings({"side": {}})`, `{"front": {"follow": "big"}}`, `{"front": {"wind": "off"}}`, `{"front": {"speed": 1}}` raise ValueError; `errors({"top005": {}, "hair017": {"front": {"follow": "big"}}}, cat)` has one line naming `top005` and one naming `hair017`.
  - `test_the_face_box_is_the_sample_faces`: the `face` part's points box in `rigged("hair017")` is within 1 px of `FACE_BOX`.
  - `test_spans_read_from_the_catalog_match_the_rigs`: for hair017, hair014, hair035: `span` of `catalog_points` and of the rig part's points (`load_svg_paths` + `bezier_points` + `(x, y)`) agree within 0.5 px per field.
  - `test_short_hair_has_nothing_to_bend`: `parts_of(catalog_points(cat, "hair005")) == {}` (front 26–66 in its 200×280 drawing); hair017 gives `["back"] == ["back_hair"]` and `"front_hair" in ["front"]` (its `core_hair` may be bendable too: not asserted).
  - `test_roots_stay_and_ends_rest_at_both_ends`: `with_hair(rig, owned, tease, DEFAULT)` on hair017; bake with `bake.bake_part` the front and back parts: every point with y < root at rest is within 1e-6 of rest at every frame; frame 0 and the last frame equal rest; some tip point moves > 2 px.
  - `test_the_given_rig_and_motion_are_not_changed`: bones / skins of the rig and bones of the motion are the same dicts' content before and after; with `{"front": {"follow": "off"}, "back": {"follow": "off"}}` the call returns `(rig, motion)` themselves (`is`).
  - `test_strength_scales_the_follow`: max |tip lag| weak < normal < strong on hair017 back, tease.
  - `test_wind_blows_once_and_rests`: settings back wind normal, follow off, motion `idle`: tip x lag is 0 for f < 0.1T and f > 0.9T, positive in the middle; `WIND_TIMES` order holds.
  - `test_every_path_of_a_many_pieced_hair_bends_alike` (Review 1): hair034 front (5 paths), hair014 back (4 paths): every path with a point below its root moves at some frame.
  - `test_a_long_motion_is_followed_quickly` (Review 2): a 1800-frame motion whose `head` rotates `Track.sampled(lambda f: 5*sin(f/9), 1800, 2)`; `with_hair` on hair017 takes < 1.5 s.
  - `test_the_fragment_tag_changes_with_the_settings_and_version`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_hair_motion.py -q` — Expected: FAIL (`ModuleNotFoundError: hair_motion`).
- [ ] **Step 3: Implement `pipeline/hair_motion.py`** with the interfaces above. The algorithm, as the spike (`build/hair_spike` GIFs) did it:
  - Chain per bendable owned part (part name in `PARTS[p]`, `span` not None, its part's settings `moves`): bones `<part>_mid` (pivot `(x, root)`, parent the part's bone) and `<part>_tip` (pivot `(x, (root+bottom)/2)`, parent `_mid`); skin `Skin(weights, base=part["bone"])` with `u = (y - root)/hang`, `s1 = smooth(u/0.5)`, `s2 = smooth((u-0.5)/0.5)`, weights `{base: 1-s1, mid: s1-s2, tip: s2}`, `smooth(x) = x²(3-2x)` on `clip(x, 0, 1)`.
  - Follow lag at `at` ∈ {0.5, 1}: target = base bone world matrix × `(x, root + at*hang)`; acceleration by central differences (`PROBE`) of the target clamped to `[0, frames]`, rotated into the base bone (`np.linalg.solve(m[:2,:2], a)`); semi-implicit Euler every `STEP`: `v += (-a - w²ℓ - 2ζwℓ')·dt; ℓ += v·dt`, `w = 2π/(SWING[p] × (1.3 if at > 0.75 else 1))`; sample whole frames; then `x = soft(ℓx·k, REACH[p]·hang·at·k)`, `y = -soft(-ℓy·k, LIFT[0]·hang·at·k)` if ℓy < 0 else `soft(ℓy·k, LIFT[1]·hang·at·k)` with `k = FOLLOW_TIMES[strength]`, `soft(v, L) = L·tanh(v/L)`; times `smooth((frames - f)/SETTLE)`. Frame 0 forced `[0, 0]`.
  - Wind lag: `a, b, c, d = (s·T for s in WIND_SPAN)`, `f' = f - (WIND_LAG if at > 0.75 else 0)`, `env = smooth((f'-a)/(b-a))·smooth((d-f')/(d-c))`, `reach = REACH[p]·hang·at·WIND_TIMES[w]`, lag = `[reach·env·(1-FLUTTER[1] + FLUTTER[1]·sin(2π(f'-a)/FLUTTER[0])), -WIND_LIFT·reach·env]`; frames 0 and T forced `[0, 0]`. Not clamped (spec 3.3).
  - Tracks: `<part>_mid` translate = mid lag; `<part>_tip` translate = tip lag − mid lag; `Track([(f, [x, y]) ...], [LINEAR]*T)`.
  - Rig copy: `copy.copy(rig)`, new `bones` / `skins` dicts, `_world_cache` dropped. Motion copy: `dataclasses.replace(motion, bones={**motion.bones, **tracks})`. The follow is computed on the motion given (before the hair tracks are added).
  - `core_hair` uses the `front` settings (spec 3.1).
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_hair_motion.py -q` — Expected: all pass.
- [ ] **Step 5: Commit** `git add pipeline/hair_motion.py catalog/hair_motion.json tests/test_hair_motion.py` — `Hair: the ends of each hair bend after the head and in a gust of wind, the roots staying on the head`.

---

### Task 2: the bake, the live compose and the store follow the hair

**Files:**
- Modify: `pipeline/catalog_rig.py` (`store_info`, `wanted_hash`, `rig_item`, `live_compose`; new `hair_preview`)
- Test: `tests/test_store.py`, `tests/test_hair_motion.py`

**Interfaces:**
- Consumes: Task 1's `with_hair`, `settings_for`, `fragment_tag`, `moves`, `overridden`, `HAIR_SLOT`, `VERSION`, `load`.
- Produces:
  - `store_info(...)` gains `"hairSettings": hair_motion.load()` and `"hairVersion": hair_motion.VERSION`.
  - `wanted_hash(manifest, key, motion)`: for a `hair/` key, `f"{want}+hair:{hair_motion.fragment_tag(<the item's settings from manifest['hairSettings'], DEFAULT filled>)}"` (a manifest without `hairSettings`: DEFAULT).
  - `live_compose(catalog, selection, motion, head_box, rigs, manifest=None, fade=True, only=None)`: `only` (a `(slot, item)` source): the other items left out and not said missing.
  - `hair_preview(catalog, selection, item, settings, motion, head_box, rigs, alone=False) -> (lottie | None, missing)`: `live_compose` inside `hair_motion.overridden({item: settings})`, `only=("hair", item)` when `alone`.

- [ ] **Step 0: Baseline the engine output** (before any edit): `engine/scripts/fixtures.sh > <workspace>/fixtures-before.log 2>&1`, then `cp -R engine/fixtures/out <workspace>/fixtures-before`. Expected: `fixtures: N pictures`.
- [ ] **Step 1: Write the failing tests**
  - In `tests/test_store.py`, `test_hair_gets_a_static_fragment_and_no_motion_files` becomes `test_hair_gets_motion_files_where_the_head_moves` (spec behaviour change: hair now moves; ledger it): `generate([("hair","hair001")], ["smile","wave"])` → `smile.json`, `wave.json` exist, `own` True, both ready.
  - `test_a_hair_fragment_is_stale_when_its_settings_change`: after generate, `save_settings("hair001", {"back": {"follow": "strong"}})` (tmp `hair_motion.json`), `manifest.update(store_info())` → hair001 not current; `top/top002` generated alongside stays current; then `wanted_hash` for `top/top002` equals the plain motionHash.
  - `test_hair_follows_in_a_live_compose_before_it_is_made_again`: generate hair001 for `tease` inside `hair_motion.overridden({"hair001": {"front": {"follow": "off"}, "back": {"follow": "off"}}})` (its entry says `own: False`), then, outside the block, `live_compose(cat, {"hair": "hair001", "faceexpression": "faceexpression001-01"}, tease, head_box, {}, only=("hair", "hair001"))`: the `front_hair` layer's path is keyframed (`"a": 1` in its `ks`).
  - `test_the_hair_under_a_hat_bends_by_the_front_settings` (Review 3): generate hair017 for `tease` first; `hair_preview(cat, {"hair": "hair017", "headwear": "headwear004", "faceexpression": "faceexpression001-01"}, "hair017", DEFAULT, tease, head_box, {}, alone=True)` (headwear004 covers the front hair): the `core_hair` layer is keyframed and no `front_hair` layer is shown; with front follow `off` the `core_hair` layer is static.
  - `test_a_hair_preview_alone_has_only_the_hair`: the same call → every shape layer's `nm` is a hair layer, `missing == []`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_store.py tests/test_hair_motion.py -q` — Expected: the new tests FAIL.
- [ ] **Step 3: Implement** in `catalog_rig.py`: `rig_item`'s `bake` applies `hair_motion.with_hair(drawn, drawn_owned, baked, hair_motion.settings_for(item))` after `drawn_rig` when `slot == HAIR_SLOT`; `live_compose`'s `fragments` treats a hair source as live when `hair_motion.moves(settings_for(item))` (besides `is_live`) and applies `with_hair` the same way; `only` as above; `store_info`, `wanted_hash`, `hair_preview` as in Interfaces. Nothing for any other slot.
- [ ] **Step 4: Run** the two files — Expected: PASS. Then `.venv/bin/python -m pytest tests/ -q -x -p no:cacheprovider > <workspace>/suite-t2.log 2>&1; tail -30` — Expected: all pass; any other failure is explained in the ledger before anything else changes.
- [ ] **Step 5: Engine unchanged**: `engine/scripts/fixtures.sh`, then `diff -r -x sources.json <workspace>/fixtures-before engine/fixtures/out` — Expected: no output. Then `cd engine && cargo test 2>&1 | tail -5` — Expected: `test result: ok` for every crate.
- [ ] **Step 6: Commit** `pipeline/catalog_rig.py tests/test_store.py tests/test_hair_motion.py` — `Hair follows the head in every motion tab, acting and maker preview, and its fragments go stale when its settings change`.

---

### Task 3: `hair_plan.py`: the hair's plan card

**Files:**
- Create: `pipeline/hair_plan.py`
- Test: `tests/test_hair_plan.py`

**Interfaces:**
- Consumes: `item_plan._text, _bool, _id, plan_block, keep_uncommented, NOW_OPTION, OPTIONS_MAX, DETAILS_MAX, MAX_*`, `item_plan.clean_plan` (for `read` and `asks` alone: called with `items: []`); Task 1's `STRENGTHS`, `DEFAULT`, `clean_settings`.
- Produces:
  - `KINDS = ("follow", "wind")`; `ITEMS_MAX = 4`; `PART_WORDS = {"front": "앞머리", "back": "뒷머리"}`; `KIND_WORDS = {"follow": "따라 출렁", "wind": "바람 살랑"}`; `STRENGTH_LABELS = {"weak": "약하게", "normal": "보통", "strong": "세게"}`
  - A cleaned item: `{"id", "title", "summary", "details", "source": {"kind": "<part>_<kind>" when base else "", "text"}, "part", "kind", "elements", "side": "", "base", "key", "options": [{"id", "label", "about", "on", "move": {"strength"}, "said"}], "removed", "comment", "revised"}`; `elements` is the server's (the part's element numbers), never the AI's.
  - `PLAN_SCHEMA` (the AI's form: items `{id, title, summary, details, part: enum, kind: enum, key, options: [{id, label, about, on, strength: enum}]}`, `read`, `asks` as `item_plan`'s)
  - `describe(part, kind, strength) -> str`: follow `「고개와 몸을 따라 {앞머리|뒷머리} 끝이 {살짝 |""|크게 }출렁입니다」`, wind `「모션마다 한 번 바람이 불어 {…} 끝이 {살짝 |""|크게 }날렸다 돌아옵니다」`
  - `plan_of_settings(settings, places) -> plan` (not cleaned; places: `{"front": [element n...], "back": [...]}`, bendable parts only): per part in order, a follow item when follow != "off", a wind item when wind; each `base`, one option `NOW_OPTION` with the saved strength
  - `clean_plan(plan, places, settings) -> (plan, fixes)`: the AI's form or a cleaned plan back; an item of a part not in `places` left out (「뒷머리가 없어 뺌」), a second item of the same part and kind left out, a strength not known → ValueError; options 1..OPTIONS_MAX with one on (as `item_plan`); `base` from `settings`
  - `settings_of_plan(plan, places) -> settings`: from `{part: {"follow": "off", "wind": None}}` for the bendable parts (DEFAULT for the others), each kept item's on strength set
  - `system_text() -> str`; `build_messages(request, item, places, settings, picture, card=None, card_request=None) -> (system, content)`; `fake_plan(settings, places) -> plan`

- [ ] **Step 1: Write the failing tests** in `tests/test_hair_plan.py`:
  - `test_the_default_settings_are_a_follow_card_per_part`: `plan_of_settings(DEFAULT, {"front": [1], "back": [2]})` cleaned → two items, titles `앞머리 · 따라 출렁`, `뒷머리 · 따라 출렁`, `base` True, one option 「지금 그대로」 with `move == {"strength": "normal"}` and `said == describe("front", "follow", "normal")`.
  - `test_a_card_comes_back_to_its_settings`: for several settings (wind weak on back, front follow off, strong both), `settings_of_plan(clean_plan(plan_of_settings(s, places), places, s)[0], places) == clean_settings(s)`.
  - `test_removing_turns_off`: removing the front follow item → front follow `off`; removing a wind item → wind None.
  - `test_the_ais_answer_is_fitted`: an item of `back` for a hair with only front → left out with a fix; two `front/follow` items → the second left out; 5 items → 4; no option on → the first; `strength: "huge"` → ValueError; `elements` from the AI ignored (the server's).
  - `test_asks_are_cleaned_as_items_asks`: an ask with ways → `skip` last, `plan_block` says `PICK_WAY` until picked.
  - `test_a_refine_keeps_what_has_no_comment` (uses `item_plan.keep_uncommented` on hair items).
  - `test_the_ai_is_told_the_parts_and_settings`: `build_messages(...)` text names `front: elements [1]`, the settings JSON, the request; `system_text()` names follow and wind and the strengths.
  - `test_the_fake_answer_is_the_settings`.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_hair_plan.py -q` — Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `pipeline/hair_plan.py`.** The system text (English, as `item_plan.SYSTEM_TEXT`): the hair's parts are whole layers (front = 앞머리, back = 뒷머리) whose ends bend; two moves, follow (the ends lag behind the head and settle: on by default) and wind (once a motion a gust pushes the ends to the screen's right and flutters); strengths weak / normal / strong; every moving part after the request is an item (a part the request leaves alone: one option 「지금 그대로」 of its strength); never an option of not moving (the designer removes the item); asks for what cannot be made (one strand, a braid alone, colour, length) with ways; the house style (slow, calm, slight).
- [ ] **Step 4: Run** — Expected: PASS.
- [ ] **Step 5: Commit** `pipeline/hair_plan.py tests/test_hair_plan.py` — `Hair: a plan card says each part's follow and wind in sentences and turns back into the hair's settings`.

---

### Task 4: the studio's endpoints take a hair

**Files:**
- Modify: `tools/studio_server.py` (`item_slot`, `item_motion_info`, `item_rules_of_body`, `item_motion_preview`, `item_motion_save`, `clean_item_plan_request`, `run_item_plan`, `ITEM_SLOT_LABELS`), `pipeline/motion_ai.py` (`ask_hair_plan`)
- Test: `tests/test_hair_motion_server.py`

**Interfaces:**
- Consumes: Tasks 1–3.
- Produces (the page relies on these):
  - `ITEM_EDIT_SLOTS = ITEM_SLOTS + (hair_motion.HAIR_SLOT,)`; `item_slot` accepts them (message 「… (헤어·악세사리·바디템만)」). `ITEM_SLOT_LABELS["hair"] = "헤어"`.
  - `HAIR_PREVIEW_MOTION = "tease"`.
  - `POST /api/item-motion/item` for a hair → `{"item", "slot": "hair", "settings" (settings_for), "saved" (bool: in the file), "places": {"front": [n...], "back": [...]}, "layers", "elements", "plan" (hair_plan.clean_plan of plan_of_settings), "motions": [{"name", "label"}] (catalog_rig.all_motions order, labels from motion_labels), "motion": HAIR_PREVIEW_MOTION, "mid"}`. Element numbers of a part are those of its layers (`item_brief.elements_of(item_layers(...))` with `layer` in `PARTS[part]`), only bendable layers (`parts_of(catalog_points)`).
  - `item_rules_of_body` for a hair → `(settings, fixes, as_saved_plan)` (plan: `hair_plan.clean_plan` → `plan_block` when saving → `settings_of_plan`; a body with `"settings"` instead: `clean_settings`, plan None).
  - `POST /api/item-motion/preview` for a hair: body `"motion"` (a name of `all_motions()`, default `HAIR_PREVIEW_MOTION`) → `{"lottie", "frames", "missing", "made", "fixes", "settings", "box"}`; selection `{**avatar, "hair": item}`; `ensure_items` for it (alone too: the hair's static must exist); `catalog_rig.hair_preview(..., acting_state["rigs"])` under `acting_lock`; alone: `item_box` over the hair's layers + `crop_lottie`.
  - `POST /api/item-motion/save` for a hair: `hair_motion.save_settings` under `item_motion_lock`, `new_job([("hair", item)], None, True, f"헤어 모션 저장: {item}")`, version `kind: "save"`; answer as the item's with `"settings"` in place of `"rules"`.
  - `POST /api/item-motion/plan` for a hair: the card cleaned with `hair_plan.clean_plan`; the job calls `motion_ai.ask_hair_plan(request, item, places, settings, item_brief.item_picture(catalog, "hair", item, elements), card, card_request)`, cleans with `hair_plan.clean_plan`, `item_plan.keep_uncommented` when refining; same queue, 409 and result shape (`draftId`, `request`).
  - `motion_ai.ask_hair_plan(...) -> {"plan", "usage", "mode"}` (fake: `hair_plan.fake_plan`; `ITEM_PLAN_EFFORT`, `ITEM_PLAN_MAX_TOKENS`, `hair_plan.PLAN_SCHEMA`).

- [ ] **Step 1: Write the failing tests** in `tests/test_hair_motion_server.py` (fixtures: `server` from `test_motion_create_server`; `hairs` = tmp `hair_motion.json` + env + monkeypatch, generate jobs recorded as `test_item_motion_server.parts` does):
  - `test_a_hairs_parts_settings_and_plan_are_told`: hair017 → `slot == "hair"`, `places` has front and back with element numbers, `plan` two items, `motion == "tease"` and `"tease" in [m["name"] for m in motions]`; hair005 → `places == {}`, `plan["items"] == []`; every hair of the catalog answers 200.
  - `test_a_hair_preview_plays_the_motion_asked_with_the_cards_settings`: `catalog_rig.hair_preview` monkeypatched to record; body `{item: hair017, plan: <front follow strong>, motion: "hop", selection: {faceexpression..., hair: hair003}}` → recorded selection's hair is `hair017`, settings front strong, motion name `hop`.
  - `test_a_hair_preview_needs_a_motion_there_is` (Review 4): `motion: "u_gone"`, `motion: 3` → 400 with a Korean message; nothing recorded.
  - `test_a_hair_save_writes_only_clean_settings` (Review 5): a plan with back wind weak → file has `hair017: {back: {follow: normal, wind: weak}, front: …}`, a generate job for `[("hair","hair017")]` forced, a `save` version with slot `hair`; a body `{"settings": {"front": {"follow": "big"}}}` → 400, file unchanged; a plan equal to DEFAULT → the item gone from the file.
  - `test_a_hair_plan_job_asks_the_hair_ai_and_keeps_a_version`: fake mode → result plan equals `plan_of_settings` cleaned, `draftId` set, `/api/item-drafts` lists it with `slotLabel == "헤어"`.
  - `test_the_hair_endpoints_refuse_other_sites`: a POST with `Origin: http://evil.example` to each of the four → 403.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_hair_motion_server.py -q` — Expected: FAIL (hair refused by `item_slot`).
- [ ] **Step 3: Implement** the branches (a hair branch at the top of each function, the accessory path untouched) and `ask_hair_plan`.
- [ ] **Step 4: Run** `tests/test_hair_motion_server.py tests/test_item_motion_server.py -q` — Expected: PASS (the accessory tests unchanged).
- [ ] **Step 5: Commit** `tools/studio_server.py pipeline/motion_ai.py tests/test_hair_motion_server.py` — `Studio: a hair is told, previewed in a motion, planned by the AI and saved like an accessory`.

---

### Task 5: the 「헤어」 tab

**Files:**
- Modify: `catalog/viewer.html` (tab button; `<select id="itemedit-motion">` in `#itemedit-stage` before `#itemedit-views`, hidden unless hair), `catalog/studio/items.js`, `catalog/studio/itemedit.js`
- Test: `tests/viewer_create_logic.js` (+ fakes for a hair), `tests/test_motion_create_page.py`, `tests/viewer_items.js`, `tests/test_viewer.py`

**Interfaces:**
- Consumes: Task 4's endpoint answers.
- Produces: `ITEM_TABS = { hairitems: ["hair"], accitems: [...], bodyitems: [...] }`; tab button `<button type="button" data-mode="hairitems" aria-pressed="false">헤어</button>` right after the 아바타 button; `itemsHairInfo` (`{[id]: info}` cache of api/item-motion/item for the hair tab's bar); `itemsHairMotion` (the editor's preview motion, from `info.motion`); `hairMotionText(info) -> string`.

Behaviour (spec 6.1/6.2):
- List: slot chips hidden when the tab has one slot; filter labels for the hair tab 「전체 / 고친 헤어 / 기본 그대로」 by `manifest.hairSettings`; badge 「고침」 on a saved hair.
- Bar (hair tab): on pick, `api/item-motion/item` once per hair (cached), state 「불러오는 중…」 then `hairMotionText(info)` (e.g. 「앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 세게, 바람 약하게」, a saved hair prefixed 「고침 · 」); no place (`info.places` empty) → 「짧아서 움직이지 않음」 and 「수정」 disabled; the button always reads 「수정」.
- Editor: for a hair, `itemsAlone = false` on open; `#itemedit-motion` shown with `info.motions` (label, value name), `info.motion` selected; a change re-previews; the preview body adds `motion`; the card's 「움직이는 곳」 row reads `${PART_WORD} 전체` with no 「프리뷰에서 고르기」 and no side choices; the item column's 「저장된 움직임」 is `hairMotionText`.
- History: a hair work opens in the editor with the 헤어 tab pressed (`itemTabOf("hair") === "hairitems"`).

- [ ] **Step 1: Write the failing tests**
  - `viewer_create_logic.js`: `HAIR_INFO(id)` fixture (hair017: places front [1] back [2], two follow items; hair005: places {}, plan items []); the `api/item-motion/item` fake answers `HAIR_INFO` for ids starting `hair`. Scenarios:
    - `hair-list`: `mode = "hairitems"; openItems()` → slot chips hidden; pick hair017 → bar `{name: "헤어 · hair017", state: "앞머리 따라 출렁 보통 · 뒷머리 따라 출렁 보통", button: "수정", disabled: false}`, one info asked; pick hair017 again → still one; pick hair005 → `state: "짧아서 움직이지 않음"`, disabled true.
    - `hair-editor`: `openItemEditor("hair017")` → `#itemedit-motion` not hidden with value `tease`, `btn-itemedit-avatar` pressed, preview body `{motion: "tease", alone: false}`; the card HTML has 「앞머리 전체」 and no `data-act="pick"` nor `data-act="side"`; change the select to `hop` → a preview with `motion: "hop"`; pick option strong + save → save body `plan` carries `move: {strength: "strong"}`; leave to an accessory → `#itemedit-motion` hidden and `itemsAlone` true for it.
  - `test_motion_create_page.py`: `test_the_hair_tab_lists_hairs_and_its_bar_says_what_moves` (`hair-list`), `test_the_hair_editor_previews_a_motion_and_picks_no_place` (`hair-editor`); the modes list assertion gains `"hairitems"` after `"motion"` and the labels loop gains `("hairitems", "헤어")`.
  - `tests/viewer_items.js` + `test_viewer.py`: the modes / panel map gain `hairitems → panel-items`; a flow: 헤어 tab → hair017 → bar state not 「불러오는 중…」 → 수정 → editor with `#itemedit-motion` shown and 「아바타에 입혀 보기」 pressed, the 헤어 tab pressed.
- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_motion_create_page.py -q -k "hair or modes"` — Expected: FAIL.
- [ ] **Step 3: Implement** in `items.js`, `itemedit.js`, `viewer.html`.
- [ ] **Step 4: Run** `.venv/bin/python -m pytest tests/test_motion_create_page.py tests/test_viewer.py -q` — Expected: PASS.
- [ ] **Step 5: Commit** `catalog/viewer.html catalog/studio/items.js catalog/studio/itemedit.js tests/viewer_create_logic.js tests/test_motion_create_page.py tests/viewer_items.js tests/test_viewer.py` — `Hair tab: each hair's follow and wind edited on a plan card, previewed in a motion it is picked for`.

---

### Task 6: guides, checks and the whole suite

**Files:**
- Modify: `docs/item-motion.md` (a 헤어 section: how it moves, the settings file, the tab, the known limits: no engine / rig-tab bending, special-body dedicated motions, hairpins over side locks, no gravity), `CLAUDE.md` (the 아이템 모션 paragraph: the 「헤어」 tab, `pipeline/hair_motion.py` · `hair_plan.py`, settings only through `hair_motion.load()`), `docs/engine-app-guide.md` (「아직 엔진에 없는 것」: 헤어 끝 휘기)

- [ ] **Step 1: Write the docs** as listed (Korean, the repo's style).
- [ ] **Step 2: Checks**: `.venv/bin/python tools/check_all.py --quick > <workspace>/check.log 2>&1; tail -40` — Expected: no new problem whose target is a hair; a new one is a finding to fix (Task 1 constants) or report.
- [ ] **Step 3: Whole suite** `.venv/bin/python -m pytest tests/ -q -p no:cacheprovider > <workspace>/suite.log 2>&1; tail -15` — Expected: all pass. Engine once more: `engine/scripts/fixtures.sh && diff -r -x sources.json <workspace>/fixtures-before engine/fixtures/out && (cd engine && cargo test 2>&1 | tail -5)` — Expected: no diff, ok.
- [ ] **Step 4: Commit** `docs/item-motion.md CLAUDE.md docs/engine-app-guide.md docs/superpowers/specs/2026-11-18-hair-motion-design.md docs/superpowers/plans/2026-11-18-hair-motion.md` — `Docs: hair follows the head and is edited in the 헤어 tab; the engine does not bend it yet`.
