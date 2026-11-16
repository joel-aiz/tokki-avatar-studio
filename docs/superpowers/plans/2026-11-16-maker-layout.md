# Motion Maker Layout: Preview Left, Request in the Middle, Base and History Right — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The motion tab's '+' maker shows the preview in the left column, the request and its card in a wide middle column, and the base, mark, scope and style choices with the history in a wide right column.

**Architecture:** Markup and CSS only, plus the drop zone in `create.js`: the three `.create-col` blocks of `#create-main` in `catalog/viewer.html` are reordered and regrouped; no element id changes, so every script keeps finding what it uses.

**Tech Stack:** HTML/CSS, vanilla JS, pytest + node/puppeteer page tests.

**Spec:** `docs/superpowers/specs/2026-11-16-motion-plan-card-design.md`, section 「화면 배치」.

## Global Constraints

- Columns (spec): left = preview and player, then 「새 그림」 list (`#create-stage` with `#create-status`, `#create-graphics`); middle (widest) = 요청 label, `#create-continue`, `#create-request`, the image row, `.create-make` buttons, `#create-progress`, `#create-brief`, `.create-send`; right = 베이스 (`#create-base`), `#btn-create-import` + `#create-import-file`, 기호 (`#create-mark`), `#create-scope`, 방식 (`#create-style`), then 이력 (`#create-history`), `#btn-create-save`, `#btn-create-export`, `#btn-create-v1`.
- Grid: `.create-main { grid-template-columns: minmax(280px, 1fr) minmax(360px, 1.3fr) minmax(280px, 1fr); }`; at `max-width: 1000px` one column in the order left, middle, right (DOM order).
- No element id is renamed or removed. The middle column gets `id="create-request-col"`, the right one `id="create-side-col"`.
- A file dropped on the middle or the right column is taken (images attached, a `.json` imported); elsewhere in the maker a dropped file is only kept from opening in the tab (as now). Both columns light up (`.dropping`) while a file is dragged over them.
- Commit subjects are English sentences describing the changed behaviour.

## Review Focus

1. The 「사용자 설정」 box and the brief's graphic boxes are drawn on the preview in its new, narrower column — the overlay must still line up (it reads the preview's own rect each time).
2. A file dragged from the right column into the middle one keeps the light on (the drag counter is per zone).
3. The narrow screen (≤1000px): the preview comes first and nothing scrolls sideways.
4. The tooltips that say where a file can be dropped (`#btn-create-import`'s "이 칸에 .json 파일을 끌어다 놓아도 됩니다", the image drop's text) still say the truth.
5. The brief card (`#create-brief`) fits its now wider column (the browser test's `fits` check).

---

### Task 1: Reorder the maker's columns

**Files:**
- Modify: `catalog/viewer.html` (markup of `#create-main` around lines 823–880; CSS `.create-main` around line 451 and `.create-col.dropping` around 471)
- Modify: `catalog/studio/create.js:688-708` (the drop zone)
- Modify: `docs/motion-creator.md` (lines 35–37, 46, 84, 93, 100, 106: where it says 왼쪽 for the input, 가운데 for the preview, 오른쪽 for the history)
- Test: `tests/test_motion_create_page.py`, `tests/viewer_create_logic.js`, `tests/test_viewer.py`, `tests/viewer_area.js`

**Interfaces:**
- Produces: `#create-request-col`, `#create-side-col` (ids later work may use).

- [ ] **Step 1: Write the failing tests** in `tests/test_motion_create_page.py`

```python
def test_the_maker_puts_the_preview_left_the_request_middle_and_the_base_with_the_history_right():
    html = (ROOT / "catalog" / "viewer.html").read_text()
    main = html[html.index('id="create-main"'):html.index('id="panel-acting"')]
    stage, middle, side = main.index('id="create-stage"'), main.index('id="create-request-col"'), main.index('id="create-side-col"')
    assert stage < middle < side
    for id_ in ("create-request", "create-image-file", "btn-create-brief", "btn-create-make", "create-brief"):
        assert middle < main.index(f'id="{id_}"') < side, id_
    for id_ in ("create-base", "btn-create-import", "create-mark", "create-scope", "create-style", "create-history",
                "btn-create-save", "btn-create-export", "btn-create-v1"):
        assert side < main.index(f'id="{id_}"'), id_
    assert "minmax(280px, 1fr) minmax(360px, 1.3fr) minmax(280px, 1fr)" in html
```

Change the order assertions that encode the old layout: line 183 (`create-stage` < `create-graphics` < `create-history`: still true, keep) and line 694 (`create-request` < `create-brief` < `create-stage` → `create-stage` < `create-request` < `create-brief`).

In `tests/viewer_create_logic.js` (the drop scenario near line 1126) the drop lands on `create-request-col` and, in a second drop, on `create-side-col`; both attach. In `tests/test_viewer.py`'s brief browser test keep the `fits` assertion (the card fits its column).

- [ ] **Step 2: Run to see the new test fail**

Run: `.venv/bin/python -m pytest tests/test_motion_create_page.py -q -k "preview_left or brief_buttons"`
Expected: FAIL (`create-request-col` missing).

- [ ] **Step 3: Implement**

- Markup: three columns in DOM order — `#create-stage` (unchanged content), `<div class="create-col" id="create-request-col">` (the middle list in Global Constraints), `<div class="create-col" id="create-side-col">` (the right list; the 이력 label stays a `.create-label` above `#create-history`). Each element moves with its label.
- CSS: the grid above; `.create-col.dropping` unchanged (it applies to whichever column is lit).
- `create.js`: the zone is `[$("create-request-col"), $("create-side-col")]`; `lit` toggles `.dropping` on both; `dragenter`/`dragleave` counted over both together (one counter: entering the other column from one is not a leave of the zone); `drop` takes the files when either contains the target. Update the comment above it.
- Tooltips: `#btn-create-import` says "이 칸이나 요청 칸에 .json 파일을 끌어다 놓아도 됩니다"; `.create-drop`'s text is unchanged.

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_motion_create_page.py tests/test_viewer.py -q -k "create or brief or area or scope or drop"`
Expected: PASS.

- [ ] **Step 5: Update `docs/motion-creator.md`** — the screen's description: 왼쪽은 미리보기(재생·반복·속도)와 새 그림, 가운데는 요청과 지시서 카드, 오른쪽은 베이스 · 기호 · 고칠 범위 · 방식과 이력. Every "왼쪽 칸" that means the input column becomes "가운데 칸" (요청) or "오른쪽 칸" (베이스 · Lottie), and the drop text says both columns take a file.

- [ ] **Step 6: Commit**

```bash
git add catalog/viewer.html catalog/studio/create.js docs/motion-creator.md tests/test_motion_create_page.py tests/viewer_create_logic.js tests/test_viewer.py tests/viewer_area.js
git commit -m "Motion maker: the preview stands on the left, the request and its card in the wide middle, the base choices and the history on the right"
```
