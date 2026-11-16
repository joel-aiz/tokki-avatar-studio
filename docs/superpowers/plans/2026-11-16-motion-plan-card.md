# Motion Maker: the Brief Becomes a Plan in Plain Words — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the brief card (rows of chips, step table) with a plan card: items in plain sentences, each saying which existing motion it borrows from, choices to pick, a ✕ per item, a comment per item, shape candidates for each new graphic, pre-checks, and ways to make what cannot be made as asked.

**Architecture:** A new module `pipeline/motion_plan.py` owns the plan's shape: `clean_plan` (the AI's answer → the cleaned plan), and what the make needs of it (`plan_frame` for the existing `motion_brief.prepare`/`apply_brief`, `plan_drop`, `lock_shapes`, `plan_text`, `keep_uncommented`, `plan_checks`, `plan_block`). `motion_ai` asks for a plan (new system text and schema) and makes from one, with the borrowed layers' tracks of `motions.ALL` given as data (`catalog/motion_layers.json` lists what each motion does by layer). The server's brief job becomes a plan job (`POST /api/motion-plan`); the make takes `plan`. On the page, `catalog/studio/plan.js` draws the card; `brief.js` keeps only the preview overlay (graphic boxes, 「사용자 설정」), reading `createPlan`. The old brief's rows, steps and chips go.

**Tech Stack:** Python 3 (pipeline, `tools/studio_server.py`), vanilla JS (`catalog/studio/*.js`), pytest, node page tests, puppeteer browser tests.

**Spec:** `docs/superpowers/specs/2026-11-16-motion-plan-card-design.md`

**Depends on:** `docs/superpowers/plans/2026-11-16-graphic-coordinates.md` and `docs/superpowers/plans/2026-11-16-maker-layout.md`, done first.

## Global Constraints

- The AI's words never go into HTML unescaped (`esc`), and graphics reach the page only as SVG the server wrote from cleaned numbers (`motion_graphics.piece_markup`, palette colours only).
- The AI's answer is paid for: what can be fitted is fitted and said in `fixes`; refusal only for unknown names and wrong formats.
- Borrow only from code motions (`motions.ALL`); never from `user_motions/` or `import:<id>`. Tests and tools never read `user_motions/`.
- The 기호 칸 is authoritative: only the mark picked there shows (`drop_unpicked_marks` and its kin stay). A plan item can only drop the base's marks or offer a mark through 「기호 칸에서 고르기」, which sets the 기호 칸.
- Chosen shape candidates are locked: the make AI adds keys only; the server writes the candidate's pieces, pivots and shapes over what came back.
- Choices that change only words and times apply at once on the page (no AI call); a way that adds a graphic sets 「다시 다듬기 필요」 and blocks the make until 「다시 다듬기」.
- A base's own layers are items (`base: true`); ✕ on one drops those layers to rest (the edit's `drop`).
- Comments are collected; 「다시 다듬기」 sends them all at once; 「이대로 만들기」 sends them as instructions for their items, but a comment never changes a locked thing (shape, stage times) at make time.
- 「다시 다듬기」 with the same request: items without a comment come back exactly as the designer left them (server-enforced); items rewritten from a comment carry `revised: true` (「코멘트 반영」 badge, not the yellow "changed" mark).
- Old drafts (`brief`, any form) stay readable and previewable; their card is not opened; 이어서 고치기 fills the request only.
- Exact Korean strings (screen and server):
  - `PLAN_NOTHING = "만들 수 있는 항목이 없습니다. 요청을 고치고 「다시 다듬기」를 눌러 주세요"`
  - `PLAN_PICK_WAY = "그대로 만들 수 없는 요청의 만들 방법을 골라 주세요"`
  - `PLAN_REFINE = "새 그림이 더해지는 방법을 골랐습니다. 「다시 다듬기」를 눌러 주세요"`
  - `OLD_PLAN = "지시서 형식이 바뀌었습니다. 연출안을 다시 받아 주세요"` (a make body with `brief`)
  - buttons: 「연출안 받기」, 「바로 만들기」, 「다시 다듬기」 (with 「 (코멘트 N)」 when N > 0), 「연출안 없이 바로 만들기」, 「이대로 만들기」, 「💬 코멘트」, 「✕ 빼기」, 「기호 칸에서 고르기」; hints 「여러 개 고를 수 있습니다」 / 「하나만 고릅니다」; badge 「코멘트 반영」, 「다시 다듬기 필요」; the locked-comment hint 「모양과 구간 시간은 「다시 다듬기」에서만 바뀝니다」.
- Commit subjects are English sentences describing the changed behaviour.

## The cleaned plan (the one shape every task uses)

```
plan = {
  "read": str (≤ 200),                      # how the AI read the request
  "frames": int,                            # 30..120 from scratch; a base's own length over a base
  "stages": [{"name": str ≤ 20, "about": str ≤ 120, "from": int, "to": int, "ease": "smooth"|"snap"}],
                                            # 1..8, 0..frames with no gap (the flow item's numbered lines)
  "flows": [{"id": str, "label": str ≤ 30, "about": str ≤ 120, "stages": [...as above]}],   # 0..3 other flows
  "items": [{
     "id": str,                             # [a-z][a-z0-9_]{0,23}, unique
     "kind": "flow"|"face"|"head"|"body"|"graphic"|"mark",
     "title": str ≤ 30, "summary": str ≤ 160, "details": [str ≤ 160] (≤ 6),
     "source": {"motion": str|None, "text": str ≤ 120},   # motion: a name of motions.ALL, None for new/base
     "base": bool,                          # a layer the base already has
     "parts": [part ids of motion_parts],   # the parts it moves (borrowed tracks; ✕ on a base item drops them)
     "options": {"multi": bool, "list": [{"id": str, "label": str ≤ 30, "about": str ≤ 120, "on": bool}]} | None,
     "graphic": str | None,                 # kind "graphic": its graphic's name
     "offer_mark": str | None,              # kind "mark": a motion_brief.IMPORTABLE mark offered
     "removed": bool, "comment": str ≤ 300, "revised": bool}],
  "graphics": [{"name", "what", "kind", "anchor", "at", "box", "size", "move", "count",   # as motion_brief's graphics
                "stages": [first, last],   # stage indices it shows in (inclusive)
                "candidates": [{"label": str ≤ 20, "about": str ≤ 60, "pieces": [{"pivot", "shapes"}]}],  # 1..3, cleaned
                "picked": int}],
  "asks": [{"asked": str ≤ 80, "why": str ≤ 80,
            "ways": [{"id": str, "label": str ≤ 30, "about": str ≤ 120, "adds": bool}],   # last is always "skip"
            "picked": str | None}],
}
```

A graphic's `from`/`to` are `stages[first].from` / `stages[last].to` (computed, never read). Single-choice options have exactly one `on`.

## Review Focus

1. A flow swapped to one with fewer stages: each graphic's `stages` is clamped into the new count, and its 「언제」 line is redrawn from the new stage names.
2. 「다시 다듬기」 where the AI drops or renames an uncommented item's id: the server puts the old item back (by id) rather than losing the designer's picks.
3. A make whose answer lacks a locked graphic or has a different piece count: the candidate's pieces are written, keys cut or reused, and it is said — never a refusal.
4. ✕ on a base item whose parts the base does not move (the AI said `base: true` wrongly): nothing is dropped, nothing raises.
5. The candidate thumbnails: an AI shape with an off-palette colour or a bad path — cleaned or refused by `motion_graphics`, never drawn raw.

---

### Task 1: The plan's shape and its cleaning (`pipeline/motion_plan.py`)

**Files:**
- Create: `pipeline/motion_plan.py`
- Test: `tests/test_motion_plan.py`

**Interfaces:**
- Consumes: `motion_brief._graphic` field rules for a graphic's place (kind, anchor, at, box, size, move, count; reuse its helpers), `motion_graphics._clean(items, frames, fixes, taken, keyed=False)` for candidate pieces, `motions.ALL` names, `motion_parts.known(part)`, `motion_brief.IMPORTABLE`.
- Produces: `PLAN_SCHEMA` (dict, the AI answer's JSON schema: as the cleaned plan without `removed`, `comment`, `revised`, `picked` fields, `on` given for options); `clean_plan(answer: dict, base, scope=None) -> tuple[dict, list[str]]` (ValueError in Korean for wrong formats and unknown names); `graphic_span(plan, g) -> tuple[int, int]`; constants `PLAN_NOTHING`, `PLAN_PICK_WAY`, `PLAN_REFINE`, `OLD_PLAN`, `SKIP = "skip"`, `MAX_ITEMS = 12`, `MAX_FLOWS = 3`, `MAX_CANDIDATES = 3`, `MAX_WAYS = 4`.

- [ ] **Step 1: Write the failing tests** (`tests/test_motion_plan.py`), with a module fixture `PLAN` (the fire example of the spec: stages 참음/폭발/활활/가라앉음 at 0/12/18/48/60, items flow·face(base)·body(multi options)·graphic(rocketfire, 3 candidates)·mark(base, drop anger), one ask with ways two_sides(adds)/head_ring/aura/skip).

```python
def test_a_good_plan_cleans_to_itself():
    plan, fixes = motion_plan.clean_plan(PLAN, base=angry())
    again, more = motion_plan.clean_plan(plan, base=angry())
    assert again == plan and more == [], more

def test_stages_are_made_gapless_and_said():
    p = copy.deepcopy(PLAN); p["stages"][1]["from"] = 14
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["stages"][1]["from"] == plan["stages"][0]["to"] and any("구간" in f for f in fixes)

def test_a_borrowed_motion_must_be_a_code_motion():
    p = copy.deepcopy(PLAN); p["items"][2]["source"]["motion"] = "my_user_motion"
    with pytest.raises(ValueError, match="모르는 모션"):
        motion_plan.clean_plan(p, base=angry())

def test_a_single_choice_has_exactly_one_on():
    p = copy.deepcopy(PLAN)
    p["items"][2]["options"] = {"multi": False, "list": [dict(o, on=True) for o in p["items"][2]["options"]["list"]]}
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert sum(o["on"] for o in plan["items"][2]["options"]["list"]) == 1 and fixes

def test_candidates_are_cleaned_by_the_graphics_rules():
    p = copy.deepcopy(PLAN); p["graphics"][0]["candidates"][0]["pieces"][0]["shapes"][0]["fill"] = "#123456"
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["graphics"][0]["candidates"][0]["pieces"][0]["shapes"][0]["fill"] in motion_graphics.PALETTE.values()

def test_every_ask_ends_with_skip_and_a_base_item_without_its_parts_in_the_base_is_not_base():
    p = copy.deepcopy(PLAN); p["asks"][0]["ways"] = p["asks"][0]["ways"][:-1]
    p["items"][1]["parts"] = ["arm_L"]                      # (angry does not move the left arm)
    plan, fixes = motion_plan.clean_plan(p, base=angry())
    assert plan["asks"][0]["ways"][-1]["id"] == motion_plan.SKIP and plan["items"][1]["base"] is False

def test_the_graphic_span_follows_its_stages():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    assert motion_plan.graphic_span(plan, plan["graphics"][0]) == (12, 60)
```

- [ ] **Step 2: Run** `.venv/bin/python -m pytest tests/test_motion_plan.py -q` — Expected: FAIL (no module).

- [ ] **Step 3: Implement `clean_plan`.** Rules: text fields cut to their limits (said); ids unique (a repeat renamed `_2`, said); unknown `kind`, unknown part, unknown motion, unknown anchor/size/move → ValueError; stages made gapless and inside `frames` (as `motion_brief._steps` does); over a base `frames` is the base's; `flows` each cleaned the same way, at most `MAX_FLOWS`; an item's `base` true only when the base moves one of its `parts` (`motion_parts.part_of_track` over the base's tracks), else false and said; `graphic` must name a plan graphic, and every graphic gets exactly one `kind: "graphic"` item (missing: added from `what`, said); graphics' place fields cleaned as `motion_brief` does (reuse its helpers, `REACH`, `COORD`), `stages` clamped into the stage count, `candidates` 1..`MAX_CANDIDATES` cleaned with `motion_graphics._clean(..., keyed=False)` (a candidate left with no piece is dropped, said; none left → ValueError), `picked` 0 when absent or out of range; asks at most `motion_brief.MAX_IMPOSSIBLE`, ways at most `MAX_WAYS` with `skip` last (added if missing, label 「빼고 만들기」); `removed` False, `comment` "", `revised` False when absent; a `scope` (parts) keeps only items whose parts are in it, plus graphic and flow items.

- [ ] **Step 4: Run** the tests — Expected: PASS.

- [ ] **Step 5: Commit** — `git add pipeline/motion_plan.py tests/test_motion_plan.py && git commit -m "Motion maker: a plan of plain-worded items, flows, shape candidates and ways is cleaned like the AI's other answers"`

---

### Task 2: What a make takes from the plan (`motion_plan.py`, continued)

**Files:**
- Modify: `pipeline/motion_plan.py`
- Test: `tests/test_motion_plan.py`

**Interfaces:**
- Consumes: Task 1's plan; `motion_brief.prepare`, `motion_brief.apply_brief` (they read `{"frames", "graphics": [{name, anchor, kind, at, box, size, from, to}]}`); `motion_graphics.fit_graphic`, `motion_graphics.reference()`.
- Produces:
  - `plan_frame(plan) -> dict` — `{"frames", "graphics"}` for `prepare`/`apply_brief` (from/to from stages; removed graphic items left out).
  - `plan_drop(plan, base) -> list[str]` — the base's track names of removed base items' parts (`motion_parts.part_of_track`), and the base's mark clips of a removed base mark item.
  - `lock_shapes(edit: dict, plan: dict, fixes: list) -> dict` — each plan graphic's picked candidate's pieces (pivot, shapes) written over the edit's graphic of that name, keys kept: extra edit pieces dropped, missing ones given the last piece's keys; a graphic the edit lacks added shown over its span with no move; each case said.
  - `plan_text(plan) -> str` — the plan for the make AI (English frame, the Korean words quoted): read; stages numbered with frames; each kept item's summary, details, chosen options (`on`), comment; removed items as "leave to rest"; graphics: "locked shapes: add keys only, do not change pieces or shapes"; asks with the picked way (skip: "leave out").
  - `keep_uncommented(old: dict, new: dict) -> dict` — the new plan with every old item that had no comment put back by id (removed state and option picks included), each graphic's `picked` kept unless its item had a comment, ask picks kept by `asked`; items taken from `new` that answered a comment get `revised: True` and `comment: ""`.
  - `plan_checks(plan) -> dict[str, list[str]]` — per graphic name, pre-check lines: a mark at its size (`motion_brief.size_target`) placed at its `at` that `fit_graphic` would shrink on the reference canvas → `"「{what}」을 이 크기로 이 자리에 두면 화면 밖으로 넘쳐 {s:.1f}배로 줄어듭니다"`; an effect box past the canvas → `"「{what}」의 영역이 화면 밖으로 넘칩니다"`.
  - `plan_block(plan, mark) -> str` — "" or, in order: `PLAN_NOTHING` (no kept non-base item, no graphic, no mark), `PLAN_PICK_WAY` (an ask with `picked` None), `PLAN_REFINE` (a picked way with `adds`).

- [ ] **Step 1: Write the failing tests**

```python
def test_the_frame_for_the_existing_fitting_has_the_spans():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    f = motion_plan.plan_frame(plan)
    assert f["frames"] == 60 and f["graphics"][0]["from"] == 12 and f["graphics"][0]["to"] == 60

def test_a_removed_base_face_drops_the_bases_face_tracks():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry()); plan["items"][1]["removed"] = True
    dropped = motion_plan.plan_drop(plan, angry())
    assert dropped and all(motion_parts.part_of_track(n) in plan["items"][1]["parts"] for n in dropped)

def test_locked_shapes_win_over_the_answers_and_keys_stay():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    edit = made_edit_with("rocketfire", pieces=1, other_shapes=True)   # helper: a cleaned edit
    fixes = []
    out = motion_plan.lock_shapes(edit, plan, fixes)
    want = plan["graphics"][0]["candidates"][plan["graphics"][0]["picked"]]["pieces"]
    assert [(p["pivot"], p["shapes"]) for p in out["graphics"][0]["pieces"]] == [(w["pivot"], w["shapes"]) for w in want]
    assert out["graphics"][0]["pieces"][0]["keys"] == edit["graphics"][0]["pieces"][0]["keys"] and fixes

def test_refining_keeps_what_had_no_comment():
    old, _ = motion_plan.clean_plan(PLAN, base=angry())
    old["items"][2]["options"]["list"][1]["on"] = False; old["items"][3]["comment"] = "더 뾰족하게"
    new = copy.deepcopy(old); new["items"][2]["summary"] = "AI가 바꿈"; new["items"][3]["summary"] = "뾰족한 불꽃"
    del new["items"][4]                                          # (the AI lost an item)
    out = motion_plan.keep_uncommented(old, new)
    assert out["items"][2] == old["items"][2] and out["items"][3]["revised"] and out["items"][3]["comment"] == ""
    assert [i["id"] for i in out["items"]] == [i["id"] for i in old["items"]]

def test_make_is_blocked_in_order():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_PICK_WAY
    plan["asks"][0]["picked"] = "two_sides"
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_REFINE
    plan["asks"][0]["picked"] = motion_plan.SKIP
    assert motion_plan.plan_block(plan, None) == ""
    for i in plan["items"]: i["removed"] = True
    plan["graphics"] = []
    assert motion_plan.plan_block(plan, None) == motion_plan.PLAN_NOTHING

def test_a_head_sized_mark_over_the_head_is_checked_before_the_make():
    plan, _ = motion_plan.clean_plan(PLAN, base=angry())
    plan["graphics"][0].update(kind="mark", anchor="top", at=[0, -1.5], size="head")
    assert any("줄어듭니다" in t for t in motion_plan.plan_checks(plan)["rocketfire"])
```

- [ ] **Step 2: Run** — Expected: FAIL. **Step 3: Implement** the functions above. **Step 4: Run** — Expected: PASS.

- [ ] **Step 5: Commit** — `git commit -m "Motion maker: a plan gives the make its spans, the base layers to drop, the locked shapes and its words, and says before the make what would be shrunk"`

---

### Task 3: What each code motion does, by layer (`catalog/motion_layers.json`)

**Files:**
- Create: `tools/motion_layers.py`, `catalog/motion_layers.json`
- Modify: `pipeline/motion_ai.py` (add `borrowed_summary`)
- Test: `tests/test_motion_layers.py`

**Interfaces:**
- Produces: `catalog/motion_layers.json` = `{"motions": {name: {"label": str, "frames": int, "about": str, "parts": [part ids]}}}` for every motion of `motions.ALL` (about: the row of `docs/emotion-motion-guide.md`'s motion table for that name; parts: the parts its moving tracks go to, `motion_parts.part_of_track`); `tools/motion_layers.py` writes it (`--check` exits 1 when the file differs). `motion_ai.borrowed_summary(name: str, parts: list[str]) -> str` — `base_summary`'s lines of that motion filtered to tracks whose part is in `parts`, under 4000 bytes.

- [ ] **Step 1: Failing tests**

```python
def test_every_code_motion_is_listed_with_its_parts():
    data = json.loads((ROOT / "catalog" / "motion_layers.json").read_text())["motions"]
    names = {m().name for m in motions.ALL}
    assert set(data) == names and all(data[n]["about"] and data[n]["parts"] for n in names)

def test_the_file_is_what_the_tool_writes_now():
    assert subprocess.run([sys.executable, "tools/motion_layers.py", "--check"], cwd=ROOT).returncode == 0

def test_a_borrowed_layer_lists_only_its_parts():
    text = motion_ai.borrowed_summary("shy", ["eyes"])
    assert "pupils" in text and "cheeks" not in text and len(text.encode()) < 4000
```

- [ ] **Step 2–4:** run (FAIL), implement, run `.venv/bin/python tools/motion_layers.py` then the tests (PASS).
- [ ] **Step 5: Commit** — `git commit -m "Motion maker: each code motion's layers are listed for the AI to borrow from"`

---

### Task 4: Asking for a plan and making from one (`pipeline/motion_ai.py`)

**Files:**
- Modify: `pipeline/motion_ai.py`; `catalog/motion_create_examples.json` (examples: a plan in place of a brief)
- Test: `tests/test_motion_ai.py`

**Interfaces:**
- Consumes: `motion_plan.PLAN_SCHEMA`, `motion_plan.plan_text`, `catalog/motion_layers.json`, `borrowed_summary`.
- Produces: `PLAN_SYSTEM_TEMPLATE` / `plan_system_text()`; `build_plan_messages(request, base, images, style="reuse", scope=None, previous_plan=None, area=None, mark=None) -> list`; `ask_plan(...)` (as the brief's ask: same queue, usage log, isolation) returning `{"plan": <answer>, "usage", "mode"}`; `PLAN_MAX_TOKENS = 24000`, `PLAN_EFFORT = "medium"`; `build_messages(..., plan=None)` replacing `brief=`; `FOLLOW_PLAN` text.

The plan system text (English, as the brief's) says: read the request; fill the layers the existing motions use (flow, face, head and gaze, body and arms, new graphics, marks), borrowing per layer from the closest motion in the layers list (by `name`), writing every summary and detail as plain Korean sentences a designer reads at once (what moves, how, when; no bare terms); `source.text` says in a sentence what is borrowed ("「놀람」 모션처럼 …"); over a base, the base's layers are items with `base: true`; the flow as numbered stages with an `about` each and up to 3 other flows; options only where the designer has a real choice, `multi` for things that combine; for each new graphic 2–3 shape candidates drawn in pieces (split into the pieces that must move apart), in the marks' flat style; for what cannot be made as asked, 2–3 ways it can be made plus `skip`, `adds` true when a way needs a new graphic; with `previous_plan` (a refine): keep every item id, rewrite only items with a comment and what the changed request needs, answer each comment.

The make prompt with a plan: `FOLLOW_PLAN` + `plan_text(plan)` + for each kept item with `source.motion`, `borrowed_summary(motion, parts)` under a heading "Borrowed layer: <motion> <parts>" + "These graphics' pieces and shapes are fixed: add keys only."

- [ ] **Step 1: Failing tests**

```python
def test_the_plan_question_lists_the_layers_and_asks_for_candidates():
    text = motion_ai.plan_system_text()
    assert "shy" in text and "candidates" in text and "plain Korean sentences" in text

def test_a_refine_sends_the_previous_plan_with_its_comments():
    msgs = motion_ai.build_plan_messages("불꽃", None, [], previous_plan=PLAN_WITH_COMMENT)
    assert "더 뾰족하게" in json.dumps(msgs, ensure_ascii=False)

def test_a_make_from_a_plan_carries_the_borrowed_tracks_and_the_lock():
    msgs = motion_ai.build_messages("불꽃", angry(), [], plan=PLAN)
    blob = json.dumps(msgs, ensure_ascii=False)
    assert "Borrowed layer: surprised" in blob and "add keys only" in blob
```

- [ ] **Step 2–4:** run (FAIL), implement, run `tests/test_motion_ai.py` (PASS). Remove the brief's question (`BRIEF_SYSTEM_TEMPLATE`, `build_brief_messages`, `FOLLOW_BRIEF`, `BRIEF_MAX_TOKENS`) here, with their tests.
- [ ] **Step 5: Commit** — `git commit -m "Motion maker: the AI is asked for a plan that borrows each layer from a code motion, and makes from it with those layers' tracks"`

---

### Task 5: The server's plan job and the make from a plan (`tools/studio_server.py`)

**Files:**
- Modify: `tools/studio_server.py` (docstring API list; `MOTION_POSTS`; `CREATE_ACTIONS = ("create", "plan")`; `clean_create`; `clean_brief_request` → `clean_plan_request`; `run_brief` → `run_plan`; the make job; `keep_draft`; `DRAFT_RESULT`; the continue path; the busy texts)
- Test: `tests/test_motion_create_server.py`

**Interfaces:**
- Consumes: Tasks 1, 2, 4.
- Produces:
  - `POST /api/motion-plan` `{"request", "base"?, "images"?, "style"?, "scope"?, "area"?, "mark"?, "fromDraft"?, "plan"? (the card's plan: a refine), "selection"}` → a job (action `"plan"`) whose result is `{"plan", "fixes", "usage", "mode", "face", "fresh", "checks": plan_checks(plan), "candidates": {name: [svg data URL per candidate]}}`. With `plan` given and the same request: `keep_uncommented(given, new)`.
  - `/api/motion-create` takes `"plan"` (cleaned with `clean_plan`; `plan_block` non-empty → 400 with that text, before the AI); a body with `"brief"` → 400 `OLD_PLAN`. The make: `prepare(answer, plan_frame(plan))`; the answer's `drop` += `plan_drop(plan, base)`; after `clean_edit`, `lock_shapes`; `apply_brief(edit, plan_frame(plan))`; the draft keeps `"plan"` (with picks and comments).
  - `motion_graphics.candidate_svg(pieces, anchor) -> str` — a data URL of the pieces at rest on the reference face, cropped around them (as `preview_svg` crops), palette colours only.
  - The draft result for 이어서 고치기 carries `"plan"` (opened as the card, no AI); a draft with an old `"brief"` carries no plan.
  - `/api/motion-brief` is removed (404).

- [ ] **Step 1: Failing tests** (fake AI as the existing server tests do)

```python
def test_a_plan_job_answers_the_cleaned_plan_with_checks_and_candidate_pictures(client): ...
    # result["plan"]["items"], result["checks"]["rocketfire"], result["candidates"]["rocketfire"][0].startswith("data:image/svg+xml")
def test_a_refine_keeps_the_items_without_a_comment(client): ...
def test_a_make_with_an_unpicked_way_is_refused_before_the_ai(client): ...    # 400 PLAN_PICK_WAY, the AI not called
def test_a_make_with_an_old_brief_is_refused(client): ...                     # 400 OLD_PLAN
def test_the_made_graphic_has_the_picked_candidates_shapes(client): ...
def test_a_removed_base_face_is_dropped_in_the_made_motion(client): ...
def test_continuing_a_plan_draft_gives_its_plan_and_an_old_one_none(client): ...
def test_the_brief_endpoint_is_gone(client): ...                              # 404
```

Each test names its exact asserts in the file as the existing server tests do (status codes, the strings above, the AI call count).

- [ ] **Step 2–4:** run (FAIL), implement, run `tests/test_motion_create_server.py tests/test_motion_plan.py` (PASS).
- [ ] **Step 5: Commit** — `git commit -m "Motion maker: the server answers a plan with its checks and shape pictures, and makes from it with the picked shapes and the base layers taken out"`

---

### Task 6: The plan card on the page (`catalog/studio/plan.js`)

**Files:**
- Create: `catalog/studio/plan.js` (loaded after `create.js`, before `brief.js`)
- Modify: `catalog/studio/brief.js` (keep only the preview overlay and place maths — `toBrief`, `fromBrief`, `overlayItems`, mark drawing, `renderBriefOverlay`, `briefPointer`, `areaPointer`, `scopeBoxesSvg`, `renderAreaOverlay` — reading `createPlan.plan.graphics`; the card code goes), `catalog/studio/create.js` (`askBrief` → `askPlan` posting `/api/motion-plan`, `btn-create-brief` text 「연출안 받기」, the poll opening `openPlan`, `continueDraft` opening a draft's `plan`, the make body `plan`), `catalog/viewer.html` (`#create-brief` → `#create-plan`; CSS of the card from the spec's mockup: items, options as checkboxes/radios, comments, candidates, checks, ways)
- Test: `tests/viewer_create_logic.js`, `tests/test_motion_create_page.py`, `tests/viewer_area.js`, `tests/test_viewer.py`

**Interfaces:**
- Consumes: Task 5's job result and make body.
- Produces (page globals): `createPlan` (`{plan, ai, asked, face, fresh, checks, candidates, picked, own}`), `openPlan(result, asked)`, `closePlan()`, `renderPlan()`, `planAct(dataset, el)`, `planBlock(createPlan) -> string` (same order and strings as `motion_plan.plan_block`), `planHtml(...)`.

Card (spec 「연출안 카드」): head 「연출안 (N초)」 + `read`; items in order, each: title row (title, 「💬 코멘트」 or 「💬 코멘트 1」, 「✕ 빼기」 / 「되돌리기」 when removed), summary, details (`<ul>`; the flow item as `<ol>` from `plan.stages`: 「<b>name</b>: about (a~b초)」), source text, options (hint 「여러 개 고를 수 있습니다」 + checkboxes when `multi`, 「하나만 고릅니다」 + radios otherwise; each option label + about), a graphic item: 언제 (from its stages' names), 어디·크기, candidates as `<img src=dataURL>` radios with label/about, its `checks` lines; a mark item with `offer_mark`: 「기호 칸에서 고르기」 (sets `createMark` via `setCreateMark`); the comment box when opened (with the locked-comment hint on graphic and flow items); `revised` → 「코멘트 반영」 badge; changed against `ai` → `.changed`. Then 길이 radios (locked with a base), the asks with their ways as radios (「다시 다듬기 필요」 on a picked way with `adds`), fixes, usage, the block line, buttons 「다시 다듬기 (코멘트 N)」, 「연출안 없이 바로 만들기」, 「이대로 만들기」. Choosing another flow swaps `plan.stages` and clamps graphics' `stages` (Review Focus 1). Discard confirm as now (`planDiscardOk`).

- [ ] **Step 1: Failing tests** — scenario `plan-card` in `viewer_create_logic.js` + asserts in `test_motion_create_page.py`:

```python
def test_the_plan_card_shows_items_in_sentences_with_their_sources():   # read, "「놀람」 모션처럼", <ol> stages with "(0~0.4초)"
def test_multi_options_are_checkboxes_and_single_ones_radios():        # type="checkbox" in body, type="radio" in flows, the two hints
def test_choosing_another_flow_applies_at_once_and_clamps_graphics():  # no AI call; graphics' stages within count
def test_a_way_that_adds_a_graphic_needs_a_refine():                   # planBlock == PLAN_REFINE, 「다시 다듬기 필요」 shown
def test_comments_are_counted_on_refine_and_sent_with_the_make():      # 「다시 다듬기 (코멘트 1)」; make body item comment
def test_removing_a_base_item_and_bringing_it_back():                  # removed true/false, 「되돌리기」
def test_the_candidates_are_images_of_the_servers_svgs_only():         # <img src="data:image/svg+xml...">; AI words escaped
def test_offering_a_mark_sets_the_mark_box():                          # createMark after 「기호 칸에서 고르기」
```

- [ ] **Step 2–4:** run (FAIL), implement, run `.venv/bin/python -m pytest tests/test_motion_create_page.py tests/test_viewer.py -q` (PASS). Update `viewer_area.js`'s brief scenario into a plan scenario (a comment typed and Tab keeps focus; the card fits its column; a candidate picked).
- [ ] **Step 5: Commit** — `git commit -m "Motion maker: the plan card shows each item in sentences with its source, its choices, a comment and the new graphics' shapes to pick"`

---

### Task 7: The old brief goes, the docs follow

**Files:**
- Modify: `pipeline/motion_brief.py` (remove rows/chips/steps: `ROWS`, `ROW_LABELS`, `CHOICES`, `CHIP_IDS`, `gesture_parts`, `choice_parts`, `page_choices`, `clean_brief`, `brief_parts`, `brief_bars`, `makeable`, `brief_text`, `brief_warnings` and their helpers; keep the graphics' place/size/area/mark/import/apply code the plan uses), `tools/studio_server.py` (the face endpoint's `choices` goes), `docs/motion-creator.md` (the 지시서 sections become 연출안: the card, the items, choices, comments, candidates, checks, ways, refine, the make, limits), `CLAUDE.md` (모션 만들기 bullets about 지시서 rows/steps/`CHOICES`/`impossible` rewritten for the plan), `docs/superpowers/specs/2026-11-13-brief-sections-design.md` (a first line: replaced by the 2026-11-16 plan card)
- Test: `tests/test_motion_brief.py` (tests of removed code go; the graphics/area/mark tests stay)

- [ ] **Step 1:** Remove the code and its tests; `grep -rn "clean_brief\|CHOICES\|brief_text\|page_choices\|briefCardHtml" pipeline tools catalog tests` returns nothing.
- [ ] **Step 2:** Run the whole suite: `.venv/bin/python -m pytest tests/ -q` — Expected: all pass.
- [ ] **Step 3:** Docs as listed; CLAUDE.md keeps its bullet style.
- [ ] **Step 4: Commit** — `git commit -m "Motion maker: the old brief's rows, chips and steps are gone; the docs describe the plan card"`
