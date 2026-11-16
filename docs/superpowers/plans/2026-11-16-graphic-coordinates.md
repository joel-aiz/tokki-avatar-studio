# New Graphics Keep Their Shape Past the Coordinate Limit — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A new graphic the AI draws past the coordinate limit keeps its shape: it is moved or shrunk whole, never cut coordinate by coordinate.

**Architecture:** `motion_graphics._clean_shape` and `_clean_piece` stop cutting each coordinate to ±`COORD`. A new step `fit_coords` in `_clean` looks at the whole graphic: inside the new shape limit `SHAPE_COORD` (20 r) it is left as it is; past it, it is moved whole (shapes and pivots one way, the keys the other, so nothing is seen to move), or, when that cannot fit it, shrunk whole about its anchor (`_scaled`). The existing canvas fit (`fit_graphic`) runs after, as now.

**Tech Stack:** Python 3, pytest.

**Spec:** `docs/superpowers/specs/2026-11-16-motion-plan-card-design.md`, section 「서버가 그림 좌표를 자르는 문제 (따로 고친다)」.

## Global Constraints

- The AI's answer has been paid for: what can be fitted is fitted and said in `fixes` (Korean); refusal only for unknown names and wrong formats.
- A graphic with no coordinate past the limit cleans exactly as before (same output, same fixes): `test_a_clean_flame_passes_unchanged` and `test_a_cleaned_graphic_cleans_to_itself` must stay green untouched.
- `COORD` (8 r) stays the limit of a mark's place (`at`, motion_brief) and of nothing else. `motion_brief.REACH` stays `COORD + MOVE` (20).
- Fix texts (exact): moved — `f"그림 {name}: 도형이 기준점에서 {SHAPE_COORD:g}r을 넘어 모양 그대로 옮김"`; shrunk — `f"그림 {name}: 도형이 기준점에서 {SHAPE_COORD:g}r을 넘어 모양 그대로 {s:.2f}배로 줄임"`.
- Commit subjects are English sentences describing the changed behaviour.

## Ruling against the spec

The spec says an effect may use coordinates as wide as its box while a mark keeps ±8 r. `clean_graphics` does not know a graphic's kind (the kind lives in the brief, and a make without a brief has none), so one limit is used for every graphic: `SHAPE_COORD = 20.0`, the box limit. A mark drawn large is still sized to its brief's size by `motion_brief.apply_brief` and kept on the canvas by `fit_graphic`. The spec's line is updated to say so in Task 1.

## Review Focus

1. A graphic past the limit with keys that already move far: moving it whole would push a key past `MOVE` (12 r) — it must be shrunk instead, never have its keys cut.
2. An unkeyed graphic (`keyed=False`, the brief and import paths) past the limit — `_scaled` reads `piece["keys"]`; it must not raise.
3. Circles and ellipses past the limit (centre near the limit, radius taking it past) — counted in the extent, moved or shrunk with the paths.
4. Huge numbers (1e6) in a path — shrunk to fit, not refused, not left past the limit.
5. The body fire of draft `3d73a369e18c` (six flames spread over ±14 r) — all six keep distinct shapes.

---

### Task 1: Fit a graphic's coordinates whole instead of cutting each one

**Files:**
- Modify: `pipeline/motion_graphics.py` (constants near line 62; `_clean_shape` near 384–399; `_clean_piece` near 588; `_scaled` near 604; `_clean` near 687)
- Modify: `pipeline/motion_brief.py:1174-1193` (`_reach`, `_scale`: the limit is `SHAPE_COORD`)
- Modify: `pipeline/motion_ai.py:259,350` (the AI is told shapes and pivots within ±`SHAPE_COORD`)
- Modify: `docs/motion-creator.md` (the limits table or text that says shapes are within ±8 r), `docs/superpowers/specs/2026-11-16-motion-plan-card-design.md` (the coordinate section: one limit of 20 r for every graphic)
- Test: `tests/test_motion_graphics.py`

**Interfaces:**
- Produces: `motion_graphics.SHAPE_COORD = 20.0`; `motion_graphics.fit_coords(graphic: dict, fixes: list) -> dict` (a cleaned graphic, keyed or not; returns a new dict, the given one unchanged).

- [ ] **Step 1: Write the failing tests** in `tests/test_motion_graphics.py`

```python
def _graphic(d, keys_x=0.0, pivot=(0.0, 0.0), shapes=None):
    return {"name": "fire", "anchor": "top", "pieces": [{
        "pivot": list(pivot), "shapes": shapes or [{"type": "path", "d": d, "fill": "#F2463A", "opacity": 1.0}],
        "keys": [{"frame": 10, "x": keys_x, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"},
                 {"frame": 20, "x": keys_x, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"}]}]}


def _points(g):
    return [p for s in g["pieces"][0]["shapes"] for _, pts in motion_graphics._parse_d(s["d"], "") for p in pts]


def test_a_shape_past_the_limit_is_moved_whole_and_looks_the_same():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M10 0L30 0L30 5Z")], 60, fixes)
    assert [x for x, _ in _points(g)] == [0.0, 20.0, 20.0]  # (moved 10 r left, the shape as it was)
    assert all(k["x"] == 10.0 for k in g["pieces"][0]["keys"] if k["show"])  # (the keys 10 r right: seen in place)
    assert any("모양 그대로 옮김" in f for f in fixes) and not any("자름" in f for f in fixes), fixes


def test_a_shape_too_wide_to_move_is_shrunk_whole():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M-30 0L30 0L0 15Z")], 60, fixes)
    assert _points(g) == [(-20.0, 0.0), (20.0, 0.0), (0.0, 10.0)]  # (two thirds: the shape's proportions kept)
    assert any("0.67배로 줄임" in f for f in fixes), fixes


def test_a_move_past_the_moves_limit_shrinks_instead():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M10 0L30 0L30 5Z", keys_x=5.0)], 60, fixes)  # (10 + 5 > MOVE 12)
    assert max(x for x, _ in _points(g)) == pytest.approx(20.0, abs=0.01)
    assert any("배로 줄임" in f for f in fixes), fixes


def test_circles_count_in_the_extent():
    fixes = []
    shapes = [{"type": "circle", "cx": 18, "cy": 0, "r": 6, "fill": "#F2463A", "opacity": 1.0}]
    [g] = motion_graphics.clean_graphics([_graphic("", shapes=shapes)], 60, fixes)
    c = g["pieces"][0]["shapes"][0]
    assert c["cx"] + c["r"] <= motion_graphics.SHAPE_COORD + 1e-9 and c["r"] == 6, c


def test_huge_numbers_are_shrunk_not_refused():
    fixes = []
    [g] = motion_graphics.clean_graphics([_graphic("M0 0L1000000 0L0 5Z")], 60, fixes)
    assert max(abs(v) for p in _points(g) for v in p) <= motion_graphics.SHAPE_COORD


def test_an_unkeyed_graphic_past_the_limit_is_fitted_too():
    g = _graphic("M-30 0L30 0L0 15Z")
    del g["pieces"][0]["keys"]
    fixes = []
    [out] = motion_graphics._clean([g], 60, fixes, frozenset(), keyed=False)
    assert max(abs(v) for p in _points(out) for v in p) <= motion_graphics.SHAPE_COORD


def test_six_flames_spread_wide_keep_six_shapes():
    # (the body fire of draft 3d73a369e18c: flames at x -14..14 r, cut to ±8 they flattened into one line)
    flames = [{"pivot": [x, 4.0], "shapes": [{"type": "path", "d": f"M{x} 8C{x + 1} 6 {x + 1.5} 3 {x} -2C{x - 1.5} 3 {x - 1} 6 {x} 8Z",
                                              "fill": "#F2463A", "opacity": 1.0}],
               "keys": [{"frame": 10, "x": 0, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"},
                        {"frame": 20, "x": 0, "y": 0, "rotate": 0, "scale": 100, "show": 100, "ease": "inout"}]}
              for x in (-14, -10, -6, 6, 10, 14)]
    [g] = motion_graphics.clean_graphics([{"name": "bodyfire", "anchor": "forehead", "pieces": flames}], 60, [])
    widths = [max(x for x, _ in pts) - min(x for x, _ in pts)
              for pts in ([p for _, ps in motion_graphics._parse_d(pc["shapes"][0]["d"], "") for p in ps]
                          for pc in g["pieces"])]
    assert all(w > 1.0 for w in widths), widths  # (none squashed to a line)
```

- [ ] **Step 2: Run them to see them fail**

Run: `.venv/bin/python -m pytest tests/test_motion_graphics.py -q -k "limit or wide or circles or huge or unkeyed or flames"`
Expected: FAIL (`SHAPE_COORD` missing; coordinates cut, "자름" in fixes).

- [ ] **Step 3: Implement**

- Add `SHAPE_COORD = 20.0` next to `COORD`, commented: shapes' coordinates and pivots in r, as far as an effect's box reaches (`motion_brief.REACH`); `COORD` comment becomes "a mark's place (`at`) in r".
- `_clean_shape`: drop the per-coordinate cut of paths and of `cx`/`cy`, and the `COORD` cap of radii (keep: a radius ≤ 0 is left out and said; the value must be a finite number). `_clean_piece`: the pivot is read as numbers, not cut.
- `_scaled`: skip `piece.get("keys", [])` so it takes an unkeyed graphic.
- `fit_coords(graphic, fixes)`: the extent `[x0, y0, x1, y1]` over every piece's pivot, path points, and circle/ellipse `cx ± r(x)`, `cy ± r(y)`. Inside ±`SHAPE_COORD`: return a copy unchanged, nothing said. Else, if `x1 − x0 ≤ 2·SHAPE_COORD` and `y1 − y0 ≤ 2·SHAPE_COORD`: the smallest offset `d` that brings the extent inside; shapes and pivots move by `−d`, every key's `x`, `y` by `+d` (keyed graphics); if every moved key stays within ±`MOVE`, return it with the "옮김" fix. Otherwise shrink: `s = SHAPE_COORD / max(|x0|, |y0|, |x1|, |y1|)`, `_scaled(graphic, s)` (not rounded: a huge drawing has an `s` that four decimals would make 0), the "줄임" fix with `s`.
- `_clean`: `graphic = fit_coords(graphic, fixes)` before `fit_graphic` (keyed) and for unkeyed graphics too.
- `motion_brief._reach` / `_scale`: `motion_graphics.SHAPE_COORD` in place of `COORD` (docstring and fix text too).
- `motion_ai`: the graphics rules' "Coordinates and pivots within ±{coord} r" takes `SHAPE_COORD` (the `"coord"` value at line 350); the brief's `at` line (±`COORD`) is unchanged.

- [ ] **Step 4: Run the tests**

Run: `.venv/bin/python -m pytest tests/test_motion_graphics.py tests/test_motion_brief.py tests/test_motion_edit.py tests/test_motion_ai.py tests/test_motion_create_server.py -q`
Expected: PASS. A test asserting the old "±8 안으로 자름" text is changed to the new behaviour, not deleted.

- [ ] **Step 5: Update the docs** — `docs/motion-creator.md`: where it says shapes are kept within ±8 r, say ±20 r, moved or shrunk whole with the shape kept (the two fix texts); the spec's coordinate section: one limit for every graphic (the ruling above).

- [ ] **Step 6: Commit**

```bash
git add pipeline/motion_graphics.py pipeline/motion_brief.py pipeline/motion_ai.py tests/test_motion_graphics.py docs/motion-creator.md docs/superpowers/specs/2026-11-16-motion-plan-card-design.md
git commit -m "Motion maker: a new graphic past the coordinate limit is moved or shrunk whole and keeps its shape, never cut point by point"
```
