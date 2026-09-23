# 액세서리 보조 모션 손질 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 스튜디오 검토에서 나온 보조 모션 수정 요청 9건(구름 비, 별 회전, 고글 속도, 발톱 장갑 삭제, 막대사탕·부채 분리, 물총 간헐 발사, 꼬리 살랑, 천사링 둥실)을 반영한다.

**Architecture:** 대부분은 `catalog/accessory_parts.json`(무엇이 움직이나)과 `pipeline/accessories.py`(어떻게 움직이나)의 설정·트랙 수정이다. 손에 든 아이템이 갈라지는 버그는 `auto_rig`가 한 아이템의 파트를 한 소품 뼈에 모으게 해서 고친다. 꼬리 살랑임은 꼬리 휨이 리깅할 때 경로에 구워지므로, `catalog_rig`가 해당 아이템의 모션 조각을 굽기 전에 꼬리 뼈 회전에 살랑임을 더한다.

**Tech Stack:** Python 3.12 (numpy), pytest, 바닐라 JS + lottie-web, puppeteer-core + Chrome

**Spec:** `docs/superpowers/specs/2026-09-23-accessory-motion-fixes-design.md`

## Global Constraints

- 보조 모션 주기는 30프레임(`PERIOD`). 0프레임과 30·60·90·120프레임 값이 같아야 한다.
- 모션 길이는 60·90·120프레임. 주기를 늘리지 않고 한 주기 안의 움직임으로 "천천히"·"쉬었다 다시"를 만든다.
- L = 화면 왼쪽, 회전은 화면 기준 시계 방향 +. 캔버스 545×763.
- 수치: 별 회전 3°, 부채 ±5°, 꼬리 `tail0` ±3° / `tail1` ±5°(4프레임 늦게), 고글 24프레임 한 방향, 방울 수명 14·발사 0·3·6·9, 빗방울 수명 14·발사 0·4·8·낙하 34px.
- 설정 항목 수: 51 → 50(Task 1, `item019` 삭제) → 55(Task 6, 꼬리 5개).
- 브랜치: `main`에서 `feature/accessory-motion-fixes`. 태스크마다 커밋.
- 테스트: `.venv/bin/python -m pytest <경로> -v`. 커밋 메시지 끝: `Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>`
- 파일 읽기·편집은 Read/Edit/Write 도구로 한다(sed·heredoc 편집 금지).

## Review Focus

- 장갑처럼 양손에 나뉘는 아이템(`item001`)이 "한 아이템 한 소품 뼈" 규칙 때문에 한 손으로 합쳐지면 안 된다 → Task 4의 `test_gloves_still_get_a_bone_per_hand`.
- 날개 같은 백아이템 보조 뼈가 새 `bditem` 규칙 뒤에도 `root`에 붙어야 한다 → Task 5의 `ACCESSORIES` 표(날개 행)와 `test_back_items_hang_their_accessories_on_root`.
- 꼬리가 아닌 아이템의 모션 조각 해시가 바뀌면 스토어 전체가 불필요하게 다시 만들어진다 → Task 7의 `test_a_changed_sway_makes_only_the_swaying_tails_stale`(`backitem001`은 그대로 최신).
- 살랑임을 더할 때 모션 원본 트랙을 건드리면 다른 아이템 굽기에 새어 나간다 → Task 6의 `test_tail_sway_is_added_to_the_motions_tail_bend`(원본 트랙이 그대로인지 확인).
- 전체 파이프라인 출력(`output/`)은 보조 모션을 쓰지 않으므로 바뀌지 않아야 한다 → Task 9에서 `run.sh` 뒤 `git status output/`로 확인.

---

## File Structure

| 파일 | 할 일 |
|---|---|
| `pipeline/accessories.py` | 종류 제거(`spin_y`, `scratch`)·추가(`fan`, `drip`, `tailsway`), 트랙·투명도 수치, `tail_sway`·`with_tail_sway`·`tail_sway_motion`, `TRACK_KINDS` 검증 |
| `catalog/accessory_parts.json` | 아이템 설정 |
| `pipeline/auto_rig.py` | 손에 든 아이템은 한 소품 뼈, 백아이템 보조 뼈는 `root` |
| `pipeline/catalog_scene.py` | 뼈 없는 종류(`tailsway`)는 파트를 나누지 않음 |
| `pipeline/catalog_rig.py` | 꼬리 살랑 굽기, `tailSwayHash`, 아이템별 기대 해시 |
| `catalog/viewer.html` | 종류 한국어 이름 |
| `tests/test_accessories.py`, `tests/test_fragments.py`, `tests/test_store.py`, `tests/test_accessories_viewer.py` | 태스크별 |
| `docs/superpowers/specs/2026-09-22-accessory-secondary-motion-design.md` | 제거된 종류 표시 |

---

### Task 0: 브랜치

- [ ] `git checkout -b feature/accessory-motion-fixes main`

---

### Task 1: 안 쓰는 종류 걷어내기, 천사링 둥실, 별 회전 축소

발톱 장갑(`item019`)의 모션을 빼고 천사링(`headitem003`)을 `float`으로 바꾸면 `scratch`와 `spin_y`를 쓰는 아이템이 없어진다. 두 종류를 코드에서 지우고, 별(`twinkle`) 회전을 12°에서 3°로 줄인다.

**Files:**
- Modify: `catalog/accessory_parts.json` (`item019` 줄 삭제, `headitem003` 줄 교체)
- Modify: `pipeline/accessories.py`
- Test: `tests/test_accessories.py`, `tests/test_fragments.py`

**Interfaces:**
- Produces: `accessories.TWINKLE_TURN = 3`. `KINDS`·`GENERATED`·`GENERATORS`·`PIVOTS`·`tracks()`·`opacity()`에서 `spin_y`, `scratch_1`, `SCRATCH_*`가 사라진다.

- [ ] **Step 1: 실패하는 테스트**

`tests/test_accessories.py` 맨 위 import에 `import pytest` 추가. `test_the_studio_config_has_no_errors`의 개수를 바꾼다:

```python
    assert len(config) == 50
```

`test_tracks_loop_every_30_frames_and_start_at_rest`의 쉬는 자세 줄에서 `SCRATCH_KINDS`를 뺀다:

```python
        rest_scale = [0, 0] if kind in acc.SPARKLE_KINDS else \
            [40, 40] if kind in acc.RIPPLE_KINDS else [100, 100]
```

파일 끝에 추가:

```python
def test_removed_kinds_are_gone():
    assert "spin_y" not in acc.KINDS and "scratch_1" not in acc.KINDS
    assert "scratch" not in acc.GENERATED and "scratch" not in acc.GENERATORS


def test_stars_turn_only_a_little():
    m = acc.accessory_motion(30)
    for k in acc.TWINKLE_KINDS:
        turn = max(abs(float(m.bones[f"acc_{k}"].rotate.value(t))) for t in range(31))
        assert turn == pytest.approx(acc.TWINKLE_TURN) and acc.TWINKLE_TURN == 3
```

`tests/test_fragments.py`의 `ACCESSORIES` 표에서 `("bddeco", "item019"): ("prop", ["scratch_1"]),`를 지우고 천사링 행을 바꾼다:

```python
    ("bddeco", "item020"): ("prop", ["slash"]),
    ...
    ("headitem", "headitem003"): ("headitem", ["float"]),
```

`test_accessory_pivots_follow_the_kind`에서 `item019`를 보는 세 줄(`_, rig, _, owned = item_rigs("bddeco", "item019")`와 그 아래 `assert` 두 줄)을 지운다.

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py -v`
Expected: `test_the_studio_config_has_no_errors`(51 != 50), `test_removed_kinds_are_gone`, `test_stars_turn_only_a_little`(`TWINKLE_TURN` 없음) FAIL

- [ ] **Step 3: 설정 수정**

`catalog/accessory_parts.json`에서 `"item019": {...},` 줄을 지우고, `headitem003` 줄을 다음으로 바꾼다:

```json
 "headitem003": {"float": {"ids": ["headitem003"]}},
```

- [ ] **Step 4: `pipeline/accessories.py` 수정**

모듈 docstring 첫 문단에서 `claw marks by a paw, `와 `a halo spinning, `을 지우고, 15번째 줄을 다음으로 바꾼다:

```python
"sparkle", "ripple", "bubble", "glint", "power" and "rain" are not drawn in the item (GENERATED): {"layer": <layerKey>}
```

상수 정의(44·51~56·62·64·73번째 줄 근처)를 다음처럼 바꾼다:

```python
GLINT_KINDS = ("glint_1",)
```

```python
GENERATED = {"sparkle": SPARKLE_KINDS, "ripple": RIPPLE_KINDS, "bubble": BUBBLE_KINDS,
             "glint": GLINT_KINDS, "power": POWER_KINDS, "rain": RAIN_KINDS}
BUZZ_KINDS, STEAM_KINDS = ("buzz_1", "buzz_2"), ("steam_1", "steam_2")
KINDS = ("flap_L", "flap_R", "ear_L", "ear_R", "spin", "flash", "flicker", "swing", "whirl", "tap", "slash",
         "sway", "float", "jelly", "wiggle") + BUZZ_KINDS + STEAM_KINDS + SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS \
    + GLINT_KINDS + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS
```

```python
PIVOTS = {"flap_L": "right", "flap_R": "left", "ear_L": "bottom", "ear_R": "bottom",
          "spin": "center", "flash": "center", "flicker": "bottom", "swing": "parent",
          "whirl": "near_parent", "tap": "parent", "slash": "parent",
          "sway": "bottom", "float": "center", "jelly": "bottom", "wiggle": "center",
          **{k: "center" for k in BUZZ_KINDS + STEAM_KINDS},
          **{k: "center" for k in SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS + GLINT_KINDS
             + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS}}
```

`SCRATCH_STROKE, SCRATCH_WIDTH, ...` 줄을 지운다. `scratch_paths` 함수 전체를 지운다. `GENERATORS`에서 `"scratch": scratch_paths, `를 지운다.

`tracks()`에서 `# claw marks: ...` 주석과 `"acc_scratch_1": ...` 항목, `# a coin turning ...` 주석과 `"acc_spin_y": ...` 항목을 지운다. 별 항목의 회전 12를 상수로 바꾼다:

```python
            rotate=_repeat(([(0, 0)] if o else []) + [(o, 0), (o + 6, TWINKLE_TURN), (o + 10, 0), (30, 0)], frames))
```

`TWINKLE_STARTS = (0, 15, 7, 20)` 줄을 다음으로 바꾼다:

```python
TWINKLE_STARTS, TWINKLE_TURN = (0, 15, 7, 20), 3  # degrees: a hint of a turn, not a spin
```

`opacity()`에서 `"acc_scratch_1": _repeat(...),` 줄을 지운다.

- [ ] **Step 5: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v`
Expected: 모두 PASS

- [ ] **Step 6: 커밋**

```bash
git add catalog/accessory_parts.json pipeline/accessories.py tests/test_accessories.py tests/test_fragments.py
git commit -m "$(cat <<'EOF'
Accessories: halo floats, stars barely turn, claw gloves keep still

Drops the spin_y and scratch kinds, which nothing uses any more.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 2: 고글 한 방향 천천히, 물총 방울 간헐 발사

**Files:**
- Modify: `pipeline/accessories.py`
- Test: `tests/test_accessories.py`

**Interfaces:**
- Consumes: Task 1의 `accessories` (`GLINT_TRAVEL`, `BUBBLE_KINDS`, `opacity()`)
- Produces: `accessories.GLINT_PASS = 24`, `_glint_x(t) -> float`. `opacity()`에 `acc_glint_1`이 생긴다. `BUBBLE_LIFE = 14`, `BUBBLE_STARTS = (0, 3, 6, 9)`.

- [ ] **Step 1: 실패하는 테스트**

`tests/test_accessories.py`의 `STREAM` 줄 아래에 추가하고, 쉬는 자세 검사를 두 집합 모두 건너뛰게 한다:

```python
HIDDEN_AT_0 = set(acc.GLINT_KINDS)  # out of sight at frame 0 (opacity 0): where it waits does not matter
```

`test_tracks_loop_every_30_frames_and_start_at_rest` 안의

```python
            if kind not in STREAM:
```

를

```python
            if kind not in STREAM | HIDDEN_AT_0:
```

로 바꾼다. 파일 끝에 추가:

```python
def test_the_glint_sweeps_slowly_one_way_and_comes_back_unseen():
    m = acc.accessory_motion(30)
    x = [float(m.bones["acc_glint_1"].translate.value(t)[0]) for t in range(31)]
    o = [float(m.opacity["acc_glint_1"].value(t)) for t in range(31)]
    assert x[:25] == sorted(x[:25])  # one way over 24 frames
    assert x[0] == pytest.approx(-acc.GLINT_TRAVEL) and x[24] == pytest.approx(acc.GLINT_TRAVEL)
    assert o[12] == 100 and all(v == 0 for v in o[24:])  # seen on the way, not on the way back


def test_bubbles_come_in_bursts():
    m = acc.accessory_motion(30)
    seen = [t for t in range(30) if any(m.opacity[f"acc_{k}"].value(t) > 0 for k in acc.BUBBLE_KINDS)]
    assert seen[0] <= 1 and max(seen) <= 23  # a burst, then a rest until the next period
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py -v`
Expected: `test_the_glint_sweeps_slowly_one_way_and_comes_back_unseen`(KeyError `acc_glint_1` 투명도 없음), `test_bubbles_come_in_bursts`(max 29) FAIL

- [ ] **Step 3: 구현**

`pipeline/accessories.py`의 `GLINT_WIDTH, GLINT_TRAVEL = 20, 62` 아래에 추가:

```python
GLINT_PASS = 24  # frames the glint takes across (seen); the rest of the period it goes back unseen
```

`tracks()`의 고글 항목을 바꾼다:

```python
        # the glint sweeps slowly across the line, then goes back unseen (opacity), once a second
        "acc_glint_1": BoneMotion(translate=Track.sampled(lambda t: [_glint_x(t), 0], frames, 1)),
```

`# bubbles: a steady stream, ...` 주석을 바꾼다:

```python
        # bubbles: a burst, each floats up and away from the muzzle, growing, and pops; then a rest
```

`BUBBLE_LIFE, BUBBLE_STARTS = 22, (0, 7, 15, 22)`를 바꾼다:

```python
BUBBLE_LIFE, BUBBLE_STARTS = 14, (0, 3, 6, 9)  # all out by frame 23, then a rest to the period's end
```

`_bubble()`의 궤적을 수명에 맞춰 줄인다(속도는 전과 같게):

```python
    x = -23 * u + 2 * math.sin(3 * math.pi * u)
    y = 5 * u - 27 * u * u
```

`_bubble()` 아래에 추가:

```python
def _glint_x(t):
    """Where the glint is along its line at frame t: eased across in GLINT_PASS frames, straight back."""
    p = t % PERIOD
    if p <= GLINT_PASS:
        return -GLINT_TRAVEL * math.cos(math.pi * p / GLINT_PASS)
    return GLINT_TRAVEL - 2 * GLINT_TRAVEL * (p - GLINT_PASS) / (PERIOD - GLINT_PASS)
```

`opacity()`의 딕셔너리에 추가(`"acc_scratch_1"`이 있던 자리):

```python
            "acc_glint_1": _repeat([(0, 0), (3, 100), (GLINT_PASS - 3, 100), (GLINT_PASS, 0), (30, 0)], frames),
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 커밋**

```bash
git add pipeline/accessories.py tests/test_accessories.py
git commit -m "$(cat <<'EOF'
Accessories: the goggle glint sweeps slower, toy guns blow bubbles in bursts

Both stay on the 30-frame period so every motion length still loops cleanly.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 3: 구름 비 (`drip`)

**Files:**
- Modify: `pipeline/accessories.py`, `catalog/accessory_parts.json`
- Test: `tests/test_accessories.py`, `tests/test_fragments.py`

**Interfaces:**
- Consumes: `accessories._bbox`, `_top_y`의 샘플링 방식, `RAIN_COLOR`, `GENERATED`/`GENERATORS`
- Produces: `DRIPS = 3`, `DRIP_KINDS = ("drip_1", "drip_2", "drip_3")`, `drip_paths(paths, hands, origin_paths=None)`, `_drip(t, start) -> (0..1 how far, opacity)`, `DRIP_LIFE, DRIP_STARTS, DRIP_FALL = 14, (0, 4, 8), 34`

- [ ] **Step 1: 실패하는 테스트**

`tests/test_accessories.py` 끝에 추가:

```python
def test_raindrops_are_drawn_under_the_cloud():
    cloud = PATH(["cloud"], "M100 100L200 100L200 140L100 140Z")
    rules = {"float": {"ids": ["cloud"]}, "drip": {"around": "float", "layer": "headitem"}}
    out = acc.split([cloud], rules, "headitem", hands={"L": (0, 0)})
    assert [n for n, _, _ in out] == ["headitem_float"] + [f"headitem_{k}" for k in acc.DRIP_KINDS]
    for _, _, (drop,) in out[1:]:
        x0, y0, x1, y1 = acc._bbox([drop])
        assert 100 < x0 and x1 < 200 and y0 >= 140  # under the cloud, within its width


def test_the_cloud_drips_a_few_then_rests():
    m = acc.accessory_motion(30)
    shown = [[t for t in range(30) if m.opacity[f"acc_{k}"].value(t) > 0] for k in acc.DRIP_KINDS]
    assert [ts[0] for ts in shown] == sorted(ts[0] for ts in shown)  # one after another
    assert max(t for ts in shown for t in ts) <= 22  # then none to the period's end
    y = [float(m.bones["acc_drip_1"].translate.value(t)[1]) for t in range(14)]
    assert y == sorted(y) and y[-1] > 20  # falling
```

`tests/test_fragments.py`의 `ACCESSORIES` 표에서 구름 행을 바꾼다:

```python
    ("headitem", "headitem010"): ("headitem", ["sway"]),
    ("headitem", "headitem012"): ("headitem", ["float", *__import__("accessories").DRIP_KINDS]),
```

`test_accessory_parts_ride_on_their_own_bones`의 `want` 줄을 바꾼다(그려 넣은 모양은 둘러싼 종류의 뼈에 붙는다):

```python
            want = "acc_swing" if item == "item022" and k.startswith("sparkle") else \
                "acc_float" if k.startswith("drip") else parent  # shapes drawn around a kind ride on it
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py -v -k "drip or cloud or raindrops"`
Expected: FAIL (`DRIP_KINDS` 없음)

- [ ] **Step 3: 구현**

`pipeline/accessories.py`:

`RAIN_KINDS = ...` 아래에 추가:

```python
DRIPS = 3
DRIP_KINDS = tuple(f"drip_{n}" for n in range(1, DRIPS + 1))
```

`GENERATED`에 `"drip": DRIP_KINDS`를 더하고, `KINDS` 끝에 `+ DRIP_KINDS`를 더하고, `PIVOTS`의 마지막 `center` 묶음에 `+ DRIP_KINDS`를 더한다:

```python
GENERATED = {"sparkle": SPARKLE_KINDS, "ripple": RIPPLE_KINDS, "bubble": BUBBLE_KINDS,
             "glint": GLINT_KINDS, "power": POWER_KINDS, "rain": RAIN_KINDS, "drip": DRIP_KINDS}
```

```python
    + GLINT_KINDS + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS + DRIP_KINDS
```

```python
          **{k: "center" for k in SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS + GLINT_KINDS
             + POWER_KINDS + RAIN_KINDS + TWINKLE_KINDS + DRIP_KINDS}}
```

`RAIN_XS = ...` 아래에 추가:

```python
DRIP_WIDTH, DRIP_HEIGHT = 7, 10
DRIP_XS = (0.3, 0.55, 0.78)  # under the cloud (0 left .. 1 right)
```

모듈 docstring 15번째 줄의 목록에 `"drip"`을 더한다:

```python
"sparkle", "ripple", "bubble", "glint", "power", "rain" and "drip" are not drawn in the item (GENERATED): {"layer": <layerKey>}
```

`rain_paths` 아래에 추가:

```python
def _bottom_y(paths, x):
    """The bottom of the shape `paths` at x (sampled along its outline)."""
    from svgpathtools import parse_path
    ys = [pt.imag for p in paths for seg in parse_path(p["d"]) for pt in (seg.point(t) for t in np.linspace(0, 1, 40))
          if abs(pt.real - x) < 3]
    return max(ys)


def _drop_d(x, top, w=DRIP_WIDTH, h=DRIP_HEIGHT):
    """A raindrop: pointed at the top, round at the bottom."""
    r = w / 2
    cy, k, mid = top + h - r, 0.5523 * r, top + (h - 2 * r) / 2
    return (f"M{x:.2f} {top:.2f}C{x + 0.2 * r:.2f} {mid:.2f} {x + r:.2f} {cy - 0.6 * r:.2f} {x + r:.2f} {cy:.2f}"
            f"C{x + r:.2f} {cy + k:.2f} {x + k:.2f} {cy + r:.2f} {x:.2f} {cy + r:.2f}"
            f"C{x - k:.2f} {cy + r:.2f} {x - r:.2f} {cy + k:.2f} {x - r:.2f} {cy:.2f}"
            f"C{x - r:.2f} {cy - 0.6 * r:.2f} {x - 0.2 * r:.2f} {mid:.2f} {x:.2f} {top:.2f}Z")


def drip_paths(paths, hands, origin_paths=None):
    """DRIPS raindrops just under the cloud `paths` (they fall from there: tracks)."""
    x0, _, x1, _ = _bbox(paths)
    out = []
    for n, f in enumerate(DRIP_XS, 1):
        x = x0 + f * (x1 - x0)
        out.append((n, [{"d": _drop_d(x, _bottom_y(paths, x) + 2), "fill": RAIN_COLOR,
                         "ids": [f"drip_{n}"], "element_id": f"drip_{n}", "color_id": None}]))
    return out
```

`GENERATORS`에 `"drip": drip_paths`를 더한다.

`tracks()`의 비 항목 아래에 추가:

```python
        # raindrops from a cloud: a few fall in turn, then a rest
        **{f"acc_{k}": BoneMotion(translate=Track.sampled(lambda t, o=o: [0, DRIP_FALL * _drip(t, o)[0]], frames, 1))
           for k, o in zip(DRIP_KINDS, DRIP_STARTS)},
```

`RAIN_LIFE, RAIN_STARTS = ...` 줄 아래에 추가:

```python
DRIP_LIFE, DRIP_STARTS, DRIP_FALL = 14, (0, 4, 8), 34  # the last is gone by frame 22: a rest to the period's end
```

`_rain` 아래에 추가:

```python
def _drip(t, start):
    """(how far down 0..1, opacity) of a raindrop from a cloud at frame t: hangs, then falls faster."""
    u = ((t - start) % PERIOD) / DRIP_LIFE
    if u >= 1:
        return 0, 0
    return u * u, 90 * min(u / 0.15, 1) * (1 if u < 0.6 else (1 - u) / 0.4)
```

`opacity()`의 비 항목 아래에 추가:

```python
            **{f"acc_{k}": Track.sampled(lambda t, o=o: _drip(t, o)[1], frames, 1) for k, o in zip(DRIP_KINDS, DRIP_STARTS)},
```

`catalog/accessory_parts.json`의 구름 줄을 바꾼다:

```json
 "headitem012": {"float": {"ids": ["headitem012"]}, "drip": {"around": "float", "layer": "headitem"}},
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 커밋**

```bash
git add pipeline/accessories.py catalog/accessory_parts.json tests/test_accessories.py tests/test_fragments.py
git commit -m "$(cat <<'EOF'
Accessories: rain drips from the cloud now and then

Three drops fall in turn and hang on the cloud's float bone, then a rest.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 4: 손에 든 아이템은 한 소품 뼈 (`auto_rig`)

막대사탕(`item023`)과 창(`item018`)의 뒤 레이어가 꼬리로 분류돼 몸통에 매달려 휘는 버그를 고친다.

**Files:**
- Modify: `pipeline/auto_rig.py:264-295` (`build_rig`의 역할 정한 뒤 ~ 소품 뼈 만드는 루프)
- Test: `tests/test_fragments.py`

**Interfaces:**
- Consumes: `build_rig` 안의 `parts`(각 파트 `role`, `bone`, `slot`, `item`), `masks`, `geo["arms"]`, `hand_bone(mask, side=None)`
- Produces: 한 아이템(`slot`, `item`)의 손 소품 파트는 손마다 소품 뼈 하나를 함께 쓴다. 이후 Task 5는 이 뼈를 보조 뼈 부모로 쓴다.

- [ ] **Step 1: 실패하는 테스트**

`tests/test_fragments.py` 끝에 추가:

```python
def test_a_held_item_is_one_piece(item_rigs):
    # the back half of a stick is drawn behind the body: it must ride the hand, not bend like a tail
    for item in ("item023", "item018"):
        _, rig, _, owned = item_rigs("bddeco", item)
        own = [n for n in owned if rig.report[n]["role"] != "accessory"]
        assert {rig.report[n]["role"] for n in own} == {"prop"}, item
        bones = {rig.report[n]["bone"] for n in own}
        assert len(bones) == 1 and next(iter(bones)).startswith("prop_"), (item, bones)
    _, rig, _, owned = item_rigs("bddeco", "item023")
    stick = next(rig.report[n]["bone"] for n in owned if rig.report[n]["role"] == "prop")
    assert rig.bones["acc_spin"].parent == stick  # the candy turns on the stick's bone


def test_gloves_still_get_a_bone_per_hand(item_rigs):
    _, rig, _, owned = item_rigs("bddeco", "item001")
    assert {rig.report[n]["bone"] for n in owned if rig.report[n]["role"] != "accessory"} == {"prop_L", "prop_R"}
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -v -k "held_item or gloves"`
Expected: `test_a_held_item_is_one_piece` FAIL(`{"prop", "appendage"}`), `test_gloves_still_get_a_bone_per_hand` PASS

- [ ] **Step 3: 구현**

`pipeline/auto_rig.py`의 첫 번째 파트 루프가 끝난 뒤(`attach_mask |= masks[name]  # a special item's body ...` 줄 다음), `props_per_hand = {}` 앞에 추가:

```python
    # an item held in the hand is one piece: when any of its parts is a hand prop, its parts drawn
    # behind the body (a stick's back half) are props too, not a bending tail or an outfit
    held = {}  # (slot, item) -> names of its hand props
    for name, part in parts.items():
        if part["role"] == "prop" and part["bone"] is None and part.get("item"):
            held.setdefault((part.get("slot"), part["item"]), []).append(name)
    for name, part in parts.items():
        if (part.get("slot"), part.get("item")) in held and part["role"] in ("appendage", "outfit"):
            part["role"], part["bone"] = "prop", None
```

`hand_bone` 정의 바로 아래에 추가:

```python
    def nearest_hand(mask):
        ys, xs = np.nonzero(mask)
        pix = np.c_[xs, ys]
        return min(geo["arms"], key=lambda s: np.min(np.linalg.norm(pix - geo["arms"][s]["hand"], axis=1)))

    # the hand each held item is in, when all its props are in one (gloves: one per hand, None)
    held_side = {}
    for key, names in held.items():
        sides = {nearest_hand(masks[n]) for n in names}
        held_side[key] = sides.pop() if len(sides) == 1 else None
    item_bones = {}  # (slot, item, side) -> the prop bone the item's parts in that hand share

    def item_hand_bone(part, mask):
        key = (part.get("slot"), part.get("item"))
        if key not in held:
            return hand_bone(mask)
        side = held_side[key] or nearest_hand(mask)
        if (*key, side) not in item_bones:
            item_bones[(*key, side)] = hand_bone(mask, side)
        return item_bones[(*key, side)]
```

두 번째 루프의 소품 분기를 바꾼다:

```python
        elif part["role"] == "prop" and part["bone"] is None:
            part["bone"] = item_hand_bone(part, masks[name])
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_fragments.py -v`
Expected: 모두 PASS (기존 `ACCESSORIES` 표의 `item023` 행 `("prop", ["spin"])`도 통과)

- [ ] **Step 5: 등가성 확인**

전체 파이프라인 결과(참조 아바타)는 바뀌지 않아야 한다. 참조 씬의 파트에는 `item`이 없어 새 규칙을 타지 않는다.

Run: `.venv/bin/python -m pytest tests/test_equivalence.py -v`
Expected: 모두 PASS

- [ ] **Step 6: 커밋**

```bash
git add pipeline/auto_rig.py tests/test_fragments.py
git commit -m "$(cat <<'EOF'
Rig a held item as one piece: its back half rides the hand, not a tail

The lollipop's stick and the spear's shaft were drawn behind the body, so
they were bent like a tail on root while the front rode the hand.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 5: 부채는 쥔 손을 축으로 (`fan`), 리본은 한 덩어리, 백아이템 보조 뼈는 `root`

**Files:**
- Modify: `pipeline/accessories.py`, `pipeline/auto_rig.py:317-319`, `catalog/accessory_parts.json`
- Test: `tests/test_accessories.py`, `tests/test_fragments.py`

**Interfaces:**
- Consumes: Task 4의 소품 뼈 규칙
- Produces: 종류 `fan`(`PIVOTS["fan"] = "parent"`, `FAN_SWAY = 5`).

- [ ] **Step 1: 실패하는 테스트**

`tests/test_accessories.py` 끝에 추가:

```python
def test_the_fan_rocks_a_little():
    m = acc.accessory_motion(30)
    assert max(abs(float(m.bones["acc_fan"].rotate.value(t))) for t in range(31)) == pytest.approx(5, abs=0.05)
    assert acc.PIVOTS["fan"] == "parent"  # from the hand holding it
```

`tests/test_fragments.py`의 `ACCESSORIES` 표에 두 행을 더한다:

```python
    ("bddeco", "Item030"): ("prop", ["fan"]), ("bditem", "backitem006"): ("root", ["wiggle"]),
```

`tests/test_fragments.py` 끝에 추가:

```python
def test_the_fan_rocks_from_the_hand_holding_it(item_rigs):
    _, rig, _, owned = item_rigs("bddeco", "Item030")
    assert {rig.report[n]["bone"] for n in owned} == {"acc_fan"}  # the handle's back half too
    parent = rig.bones["acc_fan"].parent
    assert parent.startswith("prop_") and rig.bones["acc_fan"].pivot == rig.bones[parent].pivot


def test_back_items_hang_their_accessories_on_root(item_rigs):
    _, rig, _, owned = item_rigs("bditem", "backitem006")
    assert {rig.report[n]["bone"] for n in owned} == {"acc_wiggle"}  # the knot in front too
    assert rig.bones["acc_wiggle"].parent == "root"
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v -k "fan or back_items or ride_on"`
Expected: FAIL (`acc_fan` 없음, 리본 앞 레이어가 `root`)

- [ ] **Step 3: 종류 추가**

`pipeline/accessories.py`:

`KINDS`의 `"wiggle"` 뒤에 `"fan"`을 더한다:

```python
         "sway", "float", "jelly", "wiggle", "fan") + BUZZ_KINDS + STEAM_KINDS + SPARKLE_KINDS + RIPPLE_KINDS + BUBBLE_KINDS \
```

`PIVOTS`의 `"wiggle": "center",` 뒤에 `"fan": "parent",`를 더한다.

`PERIOD = 30` 위에 추가:

```python
FAN_SWAY = 5  # degrees each way: a fan waved gently from the hand
```

`tracks()`의 `"acc_wiggle"` 항목 아래에 추가:

```python
        # a fan waved gently from the hand holding it, once a second
        "acc_fan": BoneMotion(rotate=Track.sampled(lambda t: FAN_SWAY * wave(t, 30), frames, 1)),
```

모듈 docstring 첫 문단의 `a bow wiggling,` 뒤에 ` a fan waved,`를 더한다.

- [ ] **Step 4: 백아이템 보조 뼈는 `root`**

`pipeline/auto_rig.py`의 보조 뼈 부모 고르는 부분에서

```python
            if not own and classify({"name": bone, "z": z}, {bone: mask}, face_bottom,
                                    body_mask, parts[BODY_PART]["z"]) == "prop":
                own = hand_bone(mask)
```

을 다음으로 바꾼다:

```python
            # a back item is never held: its accessories stay on its slot's bone (a bow with a knot drawn
            # in front of the body is not a prop)
            if not own and slot != "bditem" and classify({"name": bone, "z": z}, {bone: mask}, face_bottom,
                                                         body_mask, parts[BODY_PART]["z"]) == "prop":
                own = hand_bone(mask)
```

- [ ] **Step 5: 설정**

`catalog/accessory_parts.json`의 두 줄을 바꾼다:

```json
 "Item030": {"fan": {"ids": ["item030", "item030_back"]}},
```

```json
 "backitem006": {"wiggle": {"ids": ["backitem006_back", "backitem006_front"]}},
```

- [ ] **Step 6: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v`
Expected: 모두 PASS (날개 `backitem004`·`009`·`010` 행의 부모 `root` 포함)

- [ ] **Step 7: 커밋**

```bash
git add pipeline/accessories.py pipeline/auto_rig.py catalog/accessory_parts.json tests/test_accessories.py tests/test_fragments.py
git commit -m "$(cat <<'EOF'
Accessories: the fan waves from the hand, the bow moves with its knot

The fan's handle and the bow's knot sat in the other layer, so they were
left behind bending like a tail. A back item's accessory bone always hangs
on root: it is never held.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 6: 꼬리 살랑임 종류 (`tailsway`)

**Files:**
- Modify: `pipeline/accessories.py`, `pipeline/catalog_scene.py:150-152`, `catalog/accessory_parts.json`
- Test: `tests/test_accessories.py`, `tests/test_fragments.py`

**Interfaces:**
- Consumes: `rig_model.Motion`, `BoneMotion`, `Track.sampled`, `Track.value`, `motions.idle()`(`tail0`/`tail1` 트랙 있음)
- Produces:
  - `TRACK_KINDS = ("tailsway",)`: 파트를 고르지 않고 뼈도 만들지 않는 종류
  - `TAIL_SWAY = {"tail0": (3, 0), "tail1": (5, 4)}` (뼈: (각도, 늦는 프레임))
  - `tail_sway(frames) -> {"tail0": Track, "tail1": Track}`
  - `tail_sway_motion(frames) -> Motion` (해시용, 이름 `"tailsway"`)
  - `with_tail_sway(motion) -> Motion` (복사본, `tail0`/`tail1` 회전 = 모션 + 살랑임)

- [ ] **Step 1: 실패하는 테스트**

`tests/test_accessories.py`의 설정 개수를 바꾼다:

```python
    assert len(config) == 55
```

파일 끝에 추가:

```python
def test_tail_sway_is_added_to_the_motions_tail_bend():
    import motions as motion_defs
    m = motion_defs.idle()
    before = [float(m.bones["tail0"].rotate.value(t)) for t in range(0, 91, 5)]
    swayed = acc.with_tail_sway(m)
    sway = acc.tail_sway(m.frames)
    for bone in ("tail0", "tail1"):
        for t in (0, 7, 22, 45):
            assert float(swayed.bones[bone].rotate.value(t)) == pytest.approx(
                float(m.bones[bone].rotate.value(t)) + float(sway[bone].value(t)), abs=1e-6), (bone, t)
    assert swayed.bones["head"] is m.bones["head"]  # the rest as it was
    assert [float(m.bones["tail0"].rotate.value(t)) for t in range(0, 91, 5)] == before  # the motion untouched
    assert max(abs(float(sway["tail0"].value(t))) for t in range(31)) == pytest.approx(3, abs=0.05)
    assert max(abs(float(sway["tail1"].value(t))) for t in range(31)) == pytest.approx(5, abs=0.05)
    for bone, track in sway.items():
        assert float(track.value(0)) == pytest.approx(float(track.value(90))), bone  # loops


def test_tail_sway_takes_no_settings_and_is_for_back_items(catalog):
    assert acc.errors({"backitem019": {"tailsway": {}}}, catalog) == []
    bad = {"backitem019": {"tailsway": {"ids": ["x"]}}, "headitem012": {"tailsway": {}}}
    assert len(acc.errors(bad, catalog)) == 2


def test_split_leaves_a_tail_sway_item_whole():
    ps = [PATH(["tail"], "M0 0L1 1")]
    assert acc.split(ps, {"tailsway": {}}, "back_bditem") == [("back_bditem", None, ps)]
```

`tests/test_fragments.py` 끝에 추가:

```python
def test_swaying_tails_are_still_bending_tails(item_rigs):
    for item in ("backitem002", "backitem018", "backitem019", "backitem020", "backitem021"):
        _, rig, _, owned = item_rigs("bditem", item)
        assert {rig.report[n]["role"] for n in owned} == {"appendage"}, item  # no accessory part split off


def test_the_sway_changes_the_baked_tail(item_rigs):
    import json
    import accessories
    from export_lottie import export_lottie
    _, rig, canvas, owned = item_rigs("bditem", "backitem019")
    m = motion_defs.idle()
    plain = export_lottie(rig, m, canvas, 2, only=set(owned))
    swayed = export_lottie(rig, accessories.with_tail_sway(m), canvas, 2, only=set(owned))
    assert json.dumps(plain["layers"]) != json.dumps(swayed["layers"])
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v -k "tail or config"`
Expected: FAIL (`with_tail_sway` 없음, 개수 50 != 55)

- [ ] **Step 3: `pipeline/accessories.py` 구현**

import에 `dataclasses`를 더한다:

```python
import dataclasses
import json
import math
```

모듈 docstring 끝(`compose() uses them for any acc_* bone a motion does not move itself.` 다음 줄)에 추가:

```python

"tailsway" takes no settings ({}) and makes no bone: a back item's tail (a bending chain, tail0 /
tail1) sways on its own over whatever bend the motion gives it. The tail is baked into the item's
motion fragments, so catalog_rig adds the sway to the motion before baking (with_tail_sway).
```

`TWINKLE_KINDS = ...` 아래에 추가:

```python
TRACK_KINDS = ("tailsway",)  # no parts, no bone: tracks added to the item's own bones (a tail's chain)
TAIL_SWAY = {"tail0": (3, 0), "tail1": (5, 4)}  # bone: (degrees each way, frames behind): the tip lags
```

`errors()`의 종류 루프 맨 앞(`for kind, rule in parts.items():` 바로 아래)에 추가:

```python
            if kind in TRACK_KINDS:
                if rule or slot != "bditem":
                    msgs.append(f"{item}.{kind}: takes no settings ({{}}) and is for back items (bditem) only")
                continue
```

`split()`의 경로 루프 조건에 뼈 없는 종류를 건너뛰게 한다:

```python
            if kind in GENERATED or kind in TRACK_KINDS or rule.get("layer", layer_key) != layer_key \
                    or not chain & set(rule["ids"]):
                continue
```

`accessory_motion` 아래에 추가:

```python
def tail_sway(frames):
    """{tail0, tail1: Track of degrees}: a tail swaying to and fro once a PERIOD, the tip lagging."""
    return {bone: Track.sampled(lambda t, a=a, lag=lag: a * math.sin(2 * math.pi * (t - lag) / PERIOD), frames, 1)
            for bone, (a, lag) in TAIL_SWAY.items()}


def tail_sway_motion(frames):
    """The tail sway as a Motion (for its hash)."""
    return Motion("tailsway", 30, frames, bones={b: BoneMotion(rotate=t) for b, t in tail_sway(frames).items()})


def with_tail_sway(motion):
    """A copy of the motion with the tail sway added to its tail bones' turn (the motion is not changed)."""
    bones = dict(motion.bones)
    for bone, sway in tail_sway(motion.frames).items():
        old = bones.get(bone) or BoneMotion()
        turn = Track.sampled(lambda t, base=old.rotate, s=sway: (float(base.value(t)) if base else 0.0)
                             + float(s.value(t)), motion.frames, 1)
        bones[bone] = BoneMotion(translate=old.translate, rotate=turn, scale=old.scale)
    return dataclasses.replace(motion, bones=bones)
```

- [ ] **Step 4: 씬은 뼈 없는 종류를 나누지 않음**

`pipeline/catalog_scene.py`의 `write_scene`에서

```python
        elif layer.item in acc_rules:  # an accessory with moving parts (accessories.py)
            rules = acc_rules[layer.item]
```

을 다음으로 바꾼다:

```python
        elif rules := {k: r for k, r in acc_rules.get(layer.item, {}).items() if k not in accessories.TRACK_KINDS}:
            # an accessory with moving parts (accessories.py); a tail sway alone splits nothing
```

같은 함수의 `ordered = groups if layer.item in acc_rules else ...` 줄을 바꾼다:

```python
        ordered = groups if rules else sorted(groups, key=lambda g: paths.index(g[1][0]))
```

그리고 레이어 루프 맨 앞(`for layer in layers:` 바로 아래)에 `rules = None`을 둔다(스펙 분기에서 `rules`가 정해지지 않은 경우 대비):

```python
    for layer in layers:
        rules = None
```

- [ ] **Step 5: 설정**

`catalog/accessory_parts.json`의 마지막 항목 뒤에 다섯 줄을 더한다(앞 항목 끝에 쉼표):

```json
 "backitem002": {"tailsway": {}},
 "backitem018": {"tailsway": {}},
 "backitem019": {"tailsway": {}},
 "backitem020": {"tailsway": {}},
 "backitem021": {"tailsway": {}}
```

- [ ] **Step 6: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_accessories.py tests/test_fragments.py -v`
Expected: 모두 PASS

- [ ] **Step 7: 커밋**

```bash
git add pipeline/accessories.py pipeline/catalog_scene.py catalog/accessory_parts.json tests/test_accessories.py tests/test_fragments.py
git commit -m "$(cat <<'EOF'
Accessories: a tail sway kind for five back-item tails

It adds a gentle sway to the tail chain's turn over the motion's own bend.
It takes no parts and makes no bone; baking it in comes next.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 7: 꼬리 살랑임을 모션 조각에 굽기 (`catalog_rig`)

**Files:**
- Modify: `pipeline/catalog_rig.py` (`store_info`, `is_current`, `rig_item`, `generate`)
- Test: `tests/test_store.py`

**Interfaces:**
- Consumes: Task 6의 `accessories.with_tail_sway`, `tail_sway_motion`, `load()`
- Produces:
  - 매니페스트 `tailSwayHash`
  - `catalog_rig.wanted_hash(manifest, key, motion) -> str | None`: 아이템 모션 조각이 만들어져야 하는 해시. `tailsway` 아이템은 `f"{motionHash}+{tailSwayHash}"`.

- [ ] **Step 1: 실패하는 테스트**

`tests/test_store.py` 맨 위 import에 추가:

```python
import math
```

파일 끝에 추가:

```python
def test_a_swaying_tail_is_made_from_the_sway_too(store, catalog):
    catalog_rig.generate([("bditem", "backitem019"), ("bditem", "backitem001")], ["idle"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    motion = manifest["motions"]["idle"]["motionHash"]
    assert entry("bditem/backitem019")["motions"]["idle"]["motionHash"] == f"{motion}+{manifest['tailSwayHash']}"
    assert entry("bditem/backitem001")["motions"]["idle"]["motionHash"] == motion
    assert catalog_rig.is_current(manifest, "bditem/backitem019", "idle")


def test_a_changed_sway_makes_only_the_swaying_tails_stale(store, catalog):
    catalog_rig.generate([("bditem", "backitem019"), ("bditem", "backitem001")], ["idle"], catalog=catalog)
    manifest = catalog_rig.load_manifest()
    manifest["tailSwayHash"] = "changed"
    assert not catalog_rig.is_current(manifest, "bditem/backitem019", "idle")
    assert catalog_rig.is_current(manifest, "bditem/backitem001", "idle")


def test_the_sway_is_baked_into_swaying_tails(store, catalog, monkeypatch):
    seen = {}
    real = catalog_rig.export_lottie

    def spy(rig, motion, *args, **kwargs):
        seen[motion.name] = motion
        return real(rig, motion, *args, **kwargs)
    monkeypatch.setattr(catalog_rig, "export_lottie", spy)
    catalog_rig.generate([("bditem", "backitem019")], ["idle"], catalog=catalog)
    idle = motion_defs.idle()
    baked = float(seen["idle"].bones["tail0"].rotate.value(7))
    assert baked == pytest.approx(float(idle.bones["tail0"].rotate.value(7)) + 3 * math.sin(2 * math.pi * 7 / 30),
                                  abs=1e-6)
```

- [ ] **Step 2: 실패 확인**

Run: `.venv/bin/python -m pytest tests/test_store.py -v -k "sway"`
Expected: FAIL (`KeyError: 'tailSwayHash'`)

- [ ] **Step 3: 구현**

`pipeline/catalog_rig.py`:

`store_info()`의 `"accessoryHash": ...` 줄 아래에 추가:

```python
            # the tail sway baked into some back items' motion fragments (accessories.with_tail_sway)
            "tailSwayHash": motion_hash(accessories.tail_sway_motion(max(m.frames for m in motions.values()))),
```

`is_current` 위에 추가하고, `is_current`가 쓰게 바꾼다:

```python
def sways(manifest, key):
    """Is the item a tail that sways (its motion fragments are baked with the sway)?"""
    return "tailsway" in (manifest.get("accessories") or {}).get(key.split("/", 1)[1], [])


def wanted_hash(manifest, key, motion):
    """The hash the item's fragment of the motion must be made from: the motion's (and the tail sway's)."""
    want = (manifest.get("motions") or {}).get(motion, {}).get("motionHash")
    if want is not None and sways(manifest, key):
        want = f"{want}+{manifest.get('tailSwayHash')}"
    return want


def is_current(manifest, key, motion):
    """Does the item have the motion, made from the motion as it is now?"""
    entry = manifest.get("items", {}).get(key) or {}
    if entry.get("error"):
        return False
    done = (entry.get("motions") or {}).get(motion)
    want = wanted_hash(manifest, key, motion)
    return bool(entry.get("static")) and done is not None and want is not None and done.get("motionHash") == want
```

`rig_item()`의 모션 루프 앞에서 살랑임 여부를 정하고, 굽는 모션을 바꾼다:

```python
    sway = "tailsway" in accessories.load().get(item, {})
    own = {}
    for motion in motions:
        baked = accessories.with_tail_sway(motion) if sway else motion  # the tail sways over the motion's bend
        names = motion_layers(rig, baked, owned, static_frag)
        path = fragment_path(slot, item, motion.name)
        if names:
            lottie = export_lottie(rig, baked, canvas, BAKE_STEP, only=names)
```

(그 아래 `write_json(...)`, `elif path.exists(): ...`, `own[motion.name] = bool(names)`는 그대로)

`generate()`에서 기록하는 해시를 바꾼다:

```python
            done.update({m: {"at": now, "own": own[m], "motionHash": wanted_hash(manifest, key, m)}
                         for m in stale})
```

- [ ] **Step 4: 통과 확인**

Run: `.venv/bin/python -m pytest tests/test_store.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 커밋**

```bash
git add pipeline/catalog_rig.py tests/test_store.py
git commit -m "$(cat <<'EOF'
Bake the tail sway into swaying tails' motion fragments

Their fragments are stamped with the sway's hash too, so changing the sway
remakes only those five items.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 8: 뷰어 이름, 뷰어·Python 등가성, 기존 스펙 표시

**Files:**
- Modify: `catalog/viewer.html:943-947`
- Modify: `docs/superpowers/specs/2026-09-22-accessory-secondary-motion-design.md`
- Test: `tests/test_accessories_viewer.py`

**Interfaces:**
- Consumes: Task 3·5의 `drip`, `fan`, Task 6의 `tailsway`

- [ ] **Step 1: 등가성 테스트에 조합 추가**

`tests/test_accessories_viewer.py`의 `FADING = ...` 줄 아래에 추가:

```python
CLOUD = {"faceexpression": "faceexpression001-01", "headitem": "headitem012", "bddeco": "Item030",
         "bditem": "backitem019"}  # raindrops fade, the fan waves, the tail sways (baked)
```

`acc_server` 픽스처의 아이템 목록에 더한다:

```python
    items = sorted(set(catalog.selected_items(ACC)) | set(catalog.selected_items(FADING))
                   | set(catalog.selected_items(CLOUD)))
```

매개변수 목록을 바꾼다:

```python
@pytest.mark.parametrize("selection", [ACC, FADING, CLOUD], ids=["moving", "fading", "cloud"])
```

- [ ] **Step 2: 통과 확인(조합 규칙은 바뀌지 않았으므로 바로 통과해야 한다)**

Run: `.venv/bin/python -m pytest tests/test_accessories_viewer.py -v`
Expected: 3개 PASS (Chrome·node가 없으면 SKIP — 그러면 보고할 것)

- [ ] **Step 3: 뷰어 한국어 이름**

`catalog/viewer.html`의 `ACCESSORY_KINDS`를 바꾼다(`scratch`, `spin_y` 제거, `fan`, `drip`, `tailsway` 추가):

```js
  const ACCESSORY_KINDS = { flap: "날개 파닥임", ear: "귀 까딱임", spin: "회전", flash: "번쩍임", flicker: "일렁임", swing: "흔들기", sparkle: "반짝이",
                           whirl: "돌리기", tap: "탁탁 치기", ripple: "물결",
                           bubble: "비눗방울", slash: "휘두르기", glint: "반사광",
                           power: "전투력 숫자", twinkle: "반짝임", rain: "빗줄기", drip: "빗방울",
                           sway: "살랑", float: "둥실", jelly: "말랑", wiggle: "까딱", fan: "부채 살랑", buzz: "윙윙", steam: "김",
                           tailsway: "꼬리 살랑" };
```

- [ ] **Step 4: 뷰어 테스트**

Run: `.venv/bin/python -m pytest tests/test_viewer.py tests/test_accessories_viewer.py -v`
Expected: 모두 PASS

- [ ] **Step 5: 기존 스펙에 제거 표시**

`docs/superpowers/specs/2026-09-22-accessory-secondary-motion-design.md`의 종류 표에서 `acc_scratch_1` 행과 `acc_spin_y` 행의 첫 칸 끝에 ` (2026-09-23 제거)`를 붙인다. 예:

```markdown
| `acc_scratch_1` (2026-09-23 제거) | 발톱 장갑(`item019`) ...
| `acc_spin_y` (2026-09-23 제거) | 천사링(`headitem003`) ...
```

`acc_glint_1`, `acc_twinkle_1~4`, `acc_bubble_1~4`, `acc_wiggle`, `acc_float` 행 끝 칸 뒤에는 손대지 않는다(변경 내용은 2026-09-23 스펙에 있다).

- [ ] **Step 6: 커밋**

```bash
git add catalog/viewer.html tests/test_accessories_viewer.py docs/superpowers/specs/2026-09-22-accessory-secondary-motion-design.md
git commit -m "$(cat <<'EOF'
Studio: names for the fan, raindrop and tail sway kinds

The viewer matches Python on a cloud + fan + swaying tail set.

Co-Authored-By: Claude Opus 5.5 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

### Task 9: 전체 테스트, 저장소 재생성, 출력 확인

**Files:** 없음(생성물만). `catalog/rigged/`는 git 관리 밖.

- [ ] **Step 1: 전체 테스트**

Run: `.venv/bin/python -m pytest tests -q`
Expected: 전부 PASS (Chrome·node 없는 환경의 SKIP은 보고)

- [ ] **Step 2: 리깅 저장소 전체 재생성**

설정과 리깅 규칙이 바뀌어 정지 조각까지 새로 만들어야 하므로 `--force`로 매니페스트의 모든 아이템을 다시 만든다.

Run:

```bash
.venv/bin/python pipeline/catalog_rig.py --force --items $(.venv/bin/python -c "import json; print(' '.join(json.load(open('catalog/rigged/manifest.json'))['items']))")
```

Expected: 실패 없이 끝남(마지막 줄에 `failed`가 없음). 이어서 요청한 아이템을 저장소에 넣는다(없으면 만들어짐):

```bash
.venv/bin/python pipeline/catalog_rig.py --items headitem/headitem003 headitem/headitem012 headitem/headitem014 faceitem/faceitem012 bddeco/item018 bddeco/item019 bddeco/item023 bddeco/item024 bddeco/Item030 bditem/backitem002 bditem/backitem006 bditem/backitem018 bditem/backitem019 bditem/backitem020 bditem/backitem021
```

- [ ] **Step 3: 전체 파이프라인 출력은 그대로인지**

Run: `./run.sh && git status --short output/`
Expected: `output/`에 변경 없음. 변경이 있으면 커밋하지 말고 어떤 파일이 왜 바뀌었는지 보고한다(참조 아바타는 보조 모션을 쓰지 않고 파트에 `item`이 없어 이번 변경을 타지 않아야 한다).

- [ ] **Step 4: 스튜디오 확인은 사용자에게 넘김**

Run: `.venv/bin/python tools/studio_server.py` 후 `http://127.0.0.1:8765/viewer.html`

사용자가 볼 항목: 구름 비, 별 회전, 고글 속도, 발톱 장갑 정지, 막대사탕·창·부채·리본이 붙어 있는지, 물총 쉬는 간격, 꼬리 다섯 개 살랑임, 천사링 둥실. 수치 조정 요청은 이 계획 밖에서 따로 받는다.
