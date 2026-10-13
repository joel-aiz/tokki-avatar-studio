# 연기 지시 (계획 A: 파이썬 연기자와 스튜디오) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 대본의 줄에 글 대신 연기 지시(`"direct"`: 감정과 시선의 조합)를 적으면 파이썬 연기자가 연기하고, 스튜디오 채팅 탭에서 넣어 보고 조정할 수 있게 한다.

**Architecture:** 연기자(`pipeline/acting.py`의 `perform`)에 줄의 한 종류를 더한다. 이모지만 있는 메시지를 연기하는 부분(글 없이 감정을 들이고 기호·효과를 켜고 유지한 뒤 쉬는 얼굴로)과 같은 재료(`emotion_to`, `onset`, `mark`, `gesture`, `effects`, `look` 계층)를 쓴다. 지시가 언제 연기되는지는 지시와 시작 시각과 줄 번호만으로 정해지는 함수(`direction_span`)가 계산해서, 대화의 두 아바타가 같은 시간을 쓴다. 엔진(Rust)은 이 계획에서 고치지 않는다.

**Tech Stack:** Python 3.12(pytest), 스튜디오 화면은 `catalog/viewer.html`의 바닐라 JS, 화면 시험은 puppeteer.

**Spec:** `docs/superpowers/specs/2026-10-13-acting-direction-design.md`

## Global Constraints

- 브랜치는 `feature/acting-direction`. 커밋 제목은 바뀐 동작을 영어 문장으로 쓴다. 커밋 메시지 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- 파일 읽기·수정은 Read/Edit/Write 도구로 한다. Bash는 git, 테스트, 빌드에만 쓴다.
- 지시가 없는 대본의 연기는 한 프레임도 바뀌지 않는다. `acting.py`에 `direct`라는 함수가 이미 있다(문장의 연출 태그를 연기하는 함수). 새 함수 이름은 `clean_direction`, `direction_span`이다. 그 함수를 고치거나 이름을 가리지 않는다.
- Rust 엔진의 코드는 고치지 않는다. `acting.py`에 상수가 늘어 묶음의 `rules`가 바뀌므로, 끝에 `engine/scripts/fixtures.sh` → `cd engine && cargo test`로 엔진이 그대로 통과하는지 본다.
- 처음 값: 이름으로 적은 방향의 크기 0.7(대각선 0.5씩), 감정의 세기 0.6, 한 곳에 머무는 시간 1.0초, 시선을 옮기는 시간 0.25초, 「자연스럽게」에서 머무는 시간의 폭 70~130%, 깜빡임을 넣는 시선 거리 0.5, 감정만 있는 지시의 유지 시간 `EMOJI_HOLD`(1.6초).
- 범위: 세기 0~1, 좌표 -1~1, `each` 0.3~60초, `hold` 0.3~600초, 시선 목록 1~12개.
- 지시는 대화의 분위기(`with_moods`)를 바꾸지 않고, 입을 움직이지 않고, 상대 아바타는 반응하지 않는다.
- 오류 메시지에 지시의 내용(사용자가 준 값)을 되풀이하지 않는다.
- 화면을 직접 캡처해 판단하지 않는다. 시험과 수치로 확인하고, 눈으로 보는 것은 사용자가 한다.

## Review Focus

- 지시를 연달아 둘 준다(같은 아바타에게). 두 번째의 표정은 첫 번째가 쉬는 얼굴로 돌아간 뒤에 들어와야 한다(한 프레임에 바뀌지 않는다). → Task 3의 `test_two_directions_in_a_row_each_come_from_rest`.
- 같은 몸짓을 15초 안에 다시 시킨다. 메시지 연기의 규칙대로 두 번째는 하지 않아야 한다. → Task 3의 `test_a_gesture_is_not_made_over_one_still_playing`.
- 대화의 맨 처음 줄이 지시다(앞에 메시지가 없다). 첫 프레임은 쉬는 얼굴이어야 한다. → Task 3의 `test_a_direction_first_in_the_chat_starts_from_rest`.
- 시선 목록에 같은 곳을 두 번 연달아 적는다(`["up", "up"]`). 움직이지 않는 이동에 깜빡임을 넣거나 0으로 나누지 않아야 한다. → Task 2의 `test_the_same_place_twice_is_one_long_stay`.
- 스튜디오에서 지시만 있고 메시지가 없는 대화를 재생한다. 말풍선이 없어도 오류 없이 재생돼야 한다. → Task 5의 화면 시험.

---

## File Structure

| 파일 | 하는 일 | 태스크 |
|---|---|---|
| `pipeline/acting.py` | 상수 `DIRECT_*`, `clean_direction`, `direction_span`, `perform`과 `with_moods`의 지시 줄 | 1, 2, 3 |
| `tests/test_direction.py` (새 파일) | 그 시험 | 1, 2, 3 |
| `tools/studio_server.py` | `POST /api/chat`의 `messages`에 지시 항목, `GET /api/chat/options` | 4 |
| `catalog/viewer.html` | 채팅 탭의 「연기 지시」 입력과 목록의 줄 | 5 |
| `tests/viewer_chat_direct.js` (새 파일), `tests/test_viewer.py` | 서버·화면 시험, 그려서 보는 점검 | 4, 5, 6 |
| `docs/face-acting.md` | 연기 지시 절 | 6 |

---

### Task 1: 지시의 형식 검사

**Files:**
- Modify: `pipeline/acting.py` (`EMOJI_HOLD` 상수 아래, 432행 근처)
- Test: `tests/test_direction.py` (새 파일)

**Interfaces:**
- Produces:
  - 상수 `DIRECT_LOOKS: dict[str, tuple[float, float]]`(아홉 방향), `DIRECT_OTHER = "other"`, `DIRECT_OPEN = "until released"`, `DIRECT_LEVEL`, `DIRECT_EACH`, `DIRECT_SHIFT`, `DIRECT_VARY`, `DIRECT_BLINK_FROM`, `DIRECT_EACH_RANGE`, `DIRECT_HOLD_RANGE`, `DIRECT_PLACES`
  - `clean_direction(d) -> dict`: `{"feel": (name, level) | None, "parts": {"gesture"?: str, "mark"?: str, "effects"?: list[str]}, "gaze": {"to": list[str | tuple[float, float]], "each": float, "order": "listed" | "random", "natural": bool, "repeat": bool} | None, "hold": float | None, "open": bool}`. 틀리면 `ValueError`.

- [ ] **Step 1: 시험을 쓴다**

`tests/test_direction.py`를 만든다.

```python
"""A direction: what an app has an avatar act without a message, a feeling and where to look put together
(pipeline/acting.py: clean_direction, direction_span, perform)."""
import pytest

import acting
from acting import clean_direction


def test_a_direction_is_read_with_what_it_leaves_out_filled_in():
    got = clean_direction({"feel": {"name": "curious"}, "gaze": {"to": ["up", [0.4, -0.2], "other"]}})
    assert got == {"feel": ("curious", acting.DIRECT_LEVEL), "parts": {},
                   "gaze": {"to": ["up", (0.4, -0.2), "other"], "each": acting.DIRECT_EACH, "order": "listed",
                            "natural": True, "repeat": False},
                   "hold": None, "open": False}
    whole = clean_direction({"feel": {"name": "joy", "level": 0.9},
                             "parts": {"gesture": "none", "mark": "question", "effects": ["heart_eyes"]},
                             "gaze": {"to": ["left"], "each": 2, "order": "random", "natural": False, "repeat": True},
                             "hold": 3})
    assert whole["feel"] == ("joy", 0.9) and whole["hold"] == 3.0 and not whole["open"]
    assert whole["parts"] == {"gesture": "none", "mark": "question", "effects": ["heart_eyes"]}
    assert whole["gaze"] == {"to": ["left"], "each": 2.0, "order": "random", "natural": False, "repeat": True}
    held = clean_direction({"gaze": {"to": ["other"]}, "hold": "until released"})
    assert held["feel"] is None and held["hold"] is None and held["open"]


def test_the_nine_directions_are_named():
    assert set(acting.DIRECT_LOOKS) == {"front", "up", "down", "left", "right", "up_left", "up_right", "down_left",
                                        "down_right"}
    assert acting.DIRECT_LOOKS["front"] == (0.0, 0.0) and acting.DIRECT_LOOKS["up"] == (0.0, -0.7)
    assert acting.DIRECT_LOOKS["down_left"] == (-0.5, 0.5)
    for name, (x, y) in acting.DIRECT_LOOKS.items():
        assert ("left" in name) == (x < 0) and ("right" in name) == (x > 0)
        assert ("up" in name) == (y < 0) and ("down" in name) == (y > 0)


@pytest.mark.parametrize("bad", [
    None, "wave", [], {},                                                   # not a direction, or an empty one
    {"hold": 2},                                                            # neither a feeling nor a gaze
    {"feel": {"name": "curious"}, "sound": "ding"},                         # a member it does not know
    {"feel": "curious"}, {"feel": {"name": "nowhere"}}, {"feel": {"name": "neutral"}},
    {"feel": {"name": "joy", "level": 1.5}}, {"feel": {"name": "joy", "level": True}},
    {"feel": {"name": "joy", "strength": 1}},
    {"parts": {"gesture": "none"}, "gaze": {"to": ["up"]}},                 # parts of no feeling
    {"feel": {"name": "joy"}, "parts": {"gesture": "moonwalk"}},
    {"feel": {"name": "joy"}, "parts": {"mark": "star"}},
    {"feel": {"name": "joy"}, "parts": {"effects": "heart_eyes"}},
    {"feel": {"name": "joy"}, "parts": {"effects": ["rainbow"]}},
    {"feel": {"name": "joy"}, "parts": {"legs": 1}},
    {"gaze": {"to": []}}, {"gaze": {"to": "up"}}, {"gaze": {"to": ["sideways"]}},
    {"gaze": {"to": [[2, 0]]}}, {"gaze": {"to": [[0.1]]}}, {"gaze": {"to": [[0.1, float("nan")]]}},
    {"gaze": {"to": ["up"] * 13}},
    {"gaze": {"to": ["up"], "each": 0.1}}, {"gaze": {"to": ["up"], "each": 61}},
    {"gaze": {"to": ["up"], "order": "backwards"}}, {"gaze": {"to": ["up"], "natural": "yes"}},
    {"gaze": {"to": ["up"], "repeat": 1}}, {"gaze": {"to": ["up"], "speed": 2}},
    {"gaze": {"to": ["up"]}, "hold": 0.1}, {"gaze": {"to": ["up"]}, "hold": 601}, {"gaze": {"to": ["up"]}, "hold": "forever"},
])
def test_what_is_not_a_direction_is_refused(bad):
    with pytest.raises(ValueError):
        clean_direction(bad)


def test_a_refusal_does_not_repeat_what_was_given():
    with pytest.raises(ValueError) as e:
        clean_direction({"feel": {"name": "비밀번호는 1234"}})
    assert "1234" not in str(e.value) and "비밀" not in str(e.value)
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -3`
Expected: FAIL, `ImportError: cannot import name 'clean_direction' from 'acting'`

- [ ] **Step 3: 상수와 검사 함수를 더한다**

`pipeline/acting.py`에서 `EMOJI_HOLD = 1.6      # s the face of a message of emoji alone is held` 줄 아래(그 줄에 이어지는 주석이 있으면 그 주석 아래)에 더한다. 파일 머리에 `import json`, `import math`, `import hashlib`, `import random`이 이미 있다(없는 것이 있으면 더한다).

```python
# a direction (a line with "direct" and no text): what an app has an avatar act at an event of its screen, without a
# message: a feeling and where to look, put together (docs/face-acting.md 「연기 지시」). As a message of emoji alone
# is acted: the face comes on, is held and goes back to rest, the mouth still
DIRECT_LOOKS = {"front": (0.0, 0.0), "up": (0.0, -0.7), "down": (0.0, 0.7), "left": (-0.7, 0.0), "right": (0.7, 0.0),
                "up_left": (-0.5, -0.5), "up_right": (0.5, -0.5), "down_left": (-0.5, 0.5),
                "down_right": (0.5, 0.5)}  # a place to look by its name (gaze x, y: as far as LOOKS, the cue tags')
DIRECT_OTHER = "other"          # a place to look: the other avatar (a chat's "toward")
DIRECT_OPEN = "until released"  # a hold with no end of its own (an engine's app ends it; a script: as none given)
DIRECT_LEVEL = 0.6              # a feeling's level when none is given
DIRECT_EACH = 1.0               # s the eyes stay on a place when none is given
DIRECT_SHIFT = 0.25             # s the eyes take from one place to the next
DIRECT_VARY = (0.7, 1.3)        # natural: each stay this share of "each", drawn anew for every place
DIRECT_BLINK_FROM = 0.5         # natural: a move of the gaze this far or farther blinks
DIRECT_EACH_RANGE = (0.3, 60.0)
DIRECT_HOLD_RANGE = (0.3, 600.0)
DIRECT_PLACES = 12              # the most places a direction looks at


def clean_direction(d):
    """A direction as the actor reads it, what it leaves out filled in: {"feel": (name, level) or None, "parts":
    {"gesture", "mark", "effects": what takes the place of the feeling's own, each only if given}, "gaze": {"to":
    [a name of DIRECT_LOOKS, DIRECT_OTHER or (x, y)], "each", "order", "natural", "repeat"} or None, "hold": s or
    None (its own length), "open": held till it is released}. ValueError when it is not one; the message names the
    member, never what was written in it."""
    import rig_pose
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)  # noqa: E731

    def within(what, v, lo, hi):
        if not (number(v) and lo <= v <= hi):
            raise ValueError(f"direct.{what}: {lo:g} to {hi:g}")
        return float(v)

    def members(what, got, known):
        if not isinstance(got, dict) or set(got) - set(known):
            raise ValueError(f"direct{what}: an object of {', '.join(known)}")

    members("", d, ("feel", "parts", "gaze", "hold"))
    feel, parts, gaze, hold = (d.get(k) for k in ("feel", "parts", "gaze", "hold"))
    if feel is None and gaze is None:
        raise ValueError("direct: a feel or a gaze")
    out = {"feel": None, "parts": {}, "gaze": None, "hold": None, "open": hold == DIRECT_OPEN}
    if feel is not None:
        members(".feel", feel, ("name", "level"))
        if feel.get("name") not in SPLIT or feel["name"] == "neutral":
            raise ValueError("direct.feel.name: a feeling the actor has")
        out["feel"] = (feel["name"], within("feel.level", feel.get("level", DIRECT_LEVEL), 0.0, 1.0))
    if parts is not None:
        members(".parts", parts, ("gesture", "mark", "effects"))
        if feel is None:
            raise ValueError("direct.parts: the parts of a feel")
        for key, known in (("gesture", set(GESTURE_TAGS.values())), ("mark", set(MARK_CLIPS))):
            if key in parts:
                if parts[key] != "none" and parts[key] not in known:
                    raise ValueError(f'direct.parts.{key}: one the actor has, or "none"')
                out["parts"][key] = parts[key]
        if "effects" in parts:
            names = parts["effects"]
            if not isinstance(names, list) or any(not isinstance(n, str) or n not in rig_pose.EFFECTS for n in names) \
                    or any(sum(e in names for e in group) > 1 for group in rig_pose.EFFECT_EXCLUSIVE):
                raise ValueError("direct.parts.effects: a list of effects the actor has, one of a kind")
            out["parts"]["effects"] = list(dict.fromkeys(names))
    if gaze is not None:
        members(".gaze", gaze, ("to", "each", "order", "natural", "repeat"))
        to = gaze.get("to")
        if not isinstance(to, list) or not 0 < len(to) <= DIRECT_PLACES:
            raise ValueError(f"direct.gaze.to: 1 to {DIRECT_PLACES} places")
        places = []
        for p in to:
            if isinstance(p, str) and (p in DIRECT_LOOKS or p == DIRECT_OTHER):
                places.append(p)
            elif isinstance(p, (list, tuple)) and len(p) == 2 and all(number(v) and -1 <= v <= 1 for v in p):
                places.append((float(p[0]), float(p[1])))
            else:
                raise ValueError(f'direct.gaze.to: a direction\'s name, "{DIRECT_OTHER}" or [x, y] within -1 to 1')
        if gaze.get("order", "listed") not in ("listed", "random"):
            raise ValueError('direct.gaze.order: "listed" or "random"')
        for flag in ("natural", "repeat"):
            if not isinstance(gaze.get(flag, False), bool):
                raise ValueError(f"direct.gaze.{flag}: true or false")
        out["gaze"] = {"to": places, "each": within("gaze.each", gaze.get("each", DIRECT_EACH), *DIRECT_EACH_RANGE),
                       "order": gaze.get("order", "listed"), "natural": gaze.get("natural", True),
                       "repeat": gaze.get("repeat", False)}
    if hold is not None and not out["open"]:
        out["hold"] = within("hold", hold, *DIRECT_HOLD_RANGE)
    return out
```

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -3`
Expected: 모두 PASS

`rig_pose.EFFECT_EXCLUSIVE`나 `rig_pose.EFFECTS`의 이름이 다르면(`grep -n "^EFFECT" pipeline/rig_pose.py`) 그 이름으로 고친다. `heart_eyes`가 효과 이름에 없으면 시험의 효과 이름을 `rig_pose.EFFECTS`에 있는 것으로 바꾼다.

- [ ] **Step 5: 묶음 시험이 그대로 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_engine_bundle.py -q 2>&1 | tail -2`
Expected: 모두 PASS (새 상수는 `rules_data()`가 대문자 상수를 모두 내보내므로 저절로 나간다. 값은 수와 문자열과 튜플뿐이다)

- [ ] **Step 6: 커밋**

```bash
git add pipeline/acting.py tests/test_direction.py
git commit -m "Acting: a direction is read, a feeling and where to look put together, and what is not one refused

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: 지시가 연기되는 시간

**Files:**
- Modify: `pipeline/acting.py` (`clean_direction` 아래)
- Test: `tests/test_direction.py`

**Interfaces:**
- Consumes: `clean_direction`의 결과, `DIRECT_*`, `EASE_IN`(0.45), `EMOJI_HOLD`(1.6).
- Produces: `direction_span(direct, t, line_no, toward=None) -> dict`
  - `"on"`: 감정이 다 들어온 시각(감정이 없으면 `None`)
  - `"stop"`: 유지가 끝나는 시각
  - `"end"`: 쉬는 얼굴(정면)로 돌아온 시각
  - `"stops"`: `[(x, y, 도착, 떠남)]` 눈이 머무는 곳들. 시각은 모두 `t`와 같은 시계
  - `direct`는 `clean_direction`의 결과. `toward`는 「상대」의 가로 값(없으면 0). 같은 `direct`, `t`, `line_no`면 `toward`가 달라도 시각은 같다.

- [ ] **Step 1: 시험을 쓴다**

`tests/test_direction.py`의 끝에 더한다.

```python
from acting import direction_span

GAP = acting.DIRECT_SHIFT


def span(d, t=2.0, line_no=3, toward=None):
    return direction_span(clean_direction(d), t, line_no, toward)


def test_a_feeling_alone_is_held_as_an_emoji_is():
    got = span({"feel": {"name": "joy"}})
    assert got["on"] == pytest.approx(2.0 + acting.EASE_IN) and got["stops"] == []
    assert got["stop"] == pytest.approx(got["on"] + acting.EMOJI_HOLD)
    assert got["end"] == pytest.approx(got["stop"] + acting.EASE_IN)
    assert span({"feel": {"name": "joy"}, "hold": 4})["stop"] == pytest.approx(2.0 + acting.EASE_IN + 4)


def test_the_places_are_looked_at_in_the_order_listed():
    got = span({"gaze": {"to": ["up", [0.4, -0.2], "other"], "each": 1.0, "natural": False}}, toward=-0.35)
    assert got["on"] is None
    assert [(x, y) for x, y, _, _ in got["stops"]] == [(0.0, -0.7), (0.4, -0.2), (-0.35, 0.0)]
    arrive = [a for _, _, a, _ in got["stops"]]
    leave = [b for _, _, _, b in got["stops"]]
    assert arrive == pytest.approx([2.0 + GAP, 2.0 + 2 * GAP + 1.0, 2.0 + 3 * GAP + 2.0])
    assert [b - a for a, b in zip(arrive, leave)] == pytest.approx([1.0, 1.0, 1.0])
    assert got["stop"] == pytest.approx(leave[-1]) and got["end"] == pytest.approx(got["stop"] + GAP)
    # (the other avatar is nowhere when the script has no "toward": the front)
    assert span({"gaze": {"to": ["other"]}})["stops"][0][:2] == (0.0, 0.0)


def test_both_avatars_time_a_direction_the_same():
    d = {"feel": {"name": "think"}, "gaze": {"to": ["up", "other", "left", "down"], "order": "random", "repeat": True},
         "hold": 9}
    mine, others = span(d, toward=-0.35), span(d, toward=0.35)
    assert [s[2:] for s in mine["stops"]] == [s[2:] for s in others["stops"]]
    assert (mine["on"], mine["stop"], mine["end"]) == (others["on"], others["stop"], others["end"])
    assert span(d) == span(d), "the same direction at the same place is timed anew"


def test_natural_stays_vary_and_plain_ones_do_not():
    d = {"gaze": {"to": ["up", "left", "right", "down", "up_left", "down_right"], "each": 2.0}}
    stays = [b - a for _, _, a, b in span({**d, "gaze": {**d["gaze"], "natural": True}})["stops"]]
    lo, hi = acting.DIRECT_VARY
    assert all(2.0 * lo - 1e-9 <= s <= 2.0 * hi + 1e-9 for s in stays) and max(stays) - min(stays) > 0.2
    assert [b - a for _, _, a, b in span({**d, "gaze": {**d["gaze"], "natural": False}})["stops"]] == pytest.approx([2.0] * 6)


def test_a_random_order_looks_at_every_place_once_a_round():
    names = ["up", "left", "right", "down", "up_left"]
    d = {"gaze": {"to": names, "each": 0.5, "order": "random", "natural": False}}
    seen = [(x, y) for x, y, _, _ in span(d)["stops"]]
    assert sorted(seen) == sorted(acting.DIRECT_LOOKS[n] for n in names)
    orders = {tuple((x, y) for x, y, _, _ in span(d, line_no=n)["stops"]) for n in range(8)}
    assert len(orders) > 1, "every direction is looked through in the same order"
    # again and again: a round after a round, the place just left never the next one
    again = span({"gaze": {**d["gaze"], "repeat": True}, "hold": 30})["stops"]
    assert len(again) > 2 * len(names)
    assert all(a[:2] != b[:2] for a, b in zip(again, again[1:]))


def test_the_gaze_lasts_as_long_as_the_hold():
    d = {"gaze": {"to": ["up", "left"], "each": 1.0, "natural": False}}
    short = span({**d, "hold": 1.6})  # cut off in the second stay
    assert len(short["stops"]) == 2 and short["stop"] == pytest.approx(2.0 + 1.6)
    assert short["stops"][-1][3] == pytest.approx(short["stop"])
    long = span({**d, "hold": 6.0})   # no repeat: both looked at once, then the front till the hold is over
    assert len(long["stops"]) == 2 and long["stop"] == pytest.approx(8.0) and long["stops"][-1][3] < 5.0
    again = span({"gaze": {**d["gaze"], "repeat": True}, "hold": 6.0})
    assert len(again["stops"]) == 5 and again["stops"][-1][3] == pytest.approx(8.0)
    # a feeling with a gaze: held for the longer of the two
    both = span({"feel": {"name": "joy"}, **d})
    assert both["stop"] == pytest.approx(2.0 + 2 * (GAP + 1.0)) and both["end"] == pytest.approx(both["stop"] + acting.EASE_IN)


def test_the_same_place_twice_is_one_long_stay():
    """Review focus: a place listed twice in a row is stayed on for both, the eyes not leaving it between."""
    got = span({"gaze": {"to": ["up", "up", "left"], "each": 1.0, "natural": False}})
    assert [s[:2] for s in got["stops"]] == [(0.0, -0.7), (0.0, -0.7), (-0.7, 0.0)]
    assert got["stops"][1][2] == pytest.approx(got["stops"][0][3])  # (no move between them: it arrives as it leaves)


def test_a_hold_with_no_end_is_in_a_script_as_none_given():
    d = {"gaze": {"to": ["other", "up"], "natural": False}}
    assert span({**d, "hold": "until released"}) == span(d)
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -3`
Expected: FAIL, `ImportError: cannot import name 'direction_span'`

- [ ] **Step 3: 구현한다**

`pipeline/acting.py`의 `clean_direction` 아래에 더한다.

```python
def direction_span(direct, t, line_no, toward=None):
    """When a direction (clean_direction) laid from t is acted: {"on": s its feeling is on (None: it has none),
    "stops": [(x, y, s the eyes come to it, s they leave it)], "stop": s it is held to, "end": s the avatar is at rest
    again, looking ahead}. From the direction, where it starts and its line's number alone (its random order and its
    stays' lengths are drawn from those), so both avatars of a chat time it the same and a plan made again is the
    same; `toward`: the gaze x of the other avatar (DIRECT_OTHER), which changes no time."""
    rng = random.Random(int(hashlib.sha1(
        f"{line_no}:direct:{json.dumps(direct, sort_keys=True, ensure_ascii=False)}".encode()).hexdigest()[:8], 16))
    feel, gaze = direct["feel"], direct["gaze"]
    on = t + EASE_IN if feel else None
    held_from = on if feel else t

    def round_of(last):  # the places of one round, with how long each is stayed on
        places = list(gaze["to"])
        if gaze["order"] == "random":
            rng.shuffle(places)
            if last is not None and len(places) > 1 and places[0] == last:
                places.append(places.pop(0))  # (never the place just left)
        return [(p, gaze["each"] * (rng.uniform(*DIRECT_VARY) if gaze["natural"] else 1.0)) for p in places]

    def moves(a, b):
        return a != b

    first = round_of(None) if gaze else []
    once, was = 0.0, None
    for p, stay in first:  # (how long one round takes: a place listed twice in a row is not moved to again)
        once += (DIRECT_SHIFT if was is None or moves(was, p) else 0.0) + stay
        was = p
    hold = direct["hold"] if direct["hold"] is not None else max(EMOJI_HOLD if feel else 0.0, once - (on - t if feel else 0.0))
    stop = held_from + hold
    stops, at, was, todo = [], t, None, first
    while gaze and todo:
        for p, stay in todo:
            arrive = at + (DIRECT_SHIFT if was is None or moves(was, p) else 0.0)
            if arrive >= stop - 1e-9:
                todo = None
                break
            leave = min(arrive + stay, stop)
            x, y = (toward or 0.0, 0.0) if p == DIRECT_OTHER else DIRECT_LOOKS[p] if isinstance(p, str) else p
            stops.append((x, y, arrive, leave))
            at, was = leave, p
        else:
            todo = round_of(was) if gaze["repeat"] else None
    return {"on": on, "stops": stops, "stop": stop, "end": stop + (EASE_IN if feel else DIRECT_SHIFT)}
```

`json.dumps`가 튜플을 목록으로 쓰므로 `direct`(감정이 튜플, 좌표가 튜플)를 그대로 줄 수 있다.

- [ ] **Step 4: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -4`
Expected: 모두 PASS

`test_the_gaze_lasts_as_long_as_the_hold`의 감정과 시선이 함께 있는 경우가 실패하면: 유지 시간은 「감정이 다 들어온 시각」부터 세고 시선은 `t`부터 움직이므로, 한 바퀴가 끝나는 시각은 `t + 2 × (0.25 + 1.0) = t + 2.5`이고 유지는 `max(1.6, 2.5 - 0.45)`초다. 시험의 기대값(`stop == t + 2.5`)은 이 계산과 같다. 구현을 이 정의에 맞춘다.

- [ ] **Step 5: 커밋**

```bash
git add pipeline/acting.py tests/test_direction.py
git commit -m "Acting: when a direction is acted, its places looked at in the order listed or at random, their stays as given or varied

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: 연기자가 지시를 연기한다

**Files:**
- Modify: `pipeline/acting.py` (`with_moods`의 줄 반복, `perform`의 줄 반복에서 `if speaker != "bot":` 바로 위)
- Test: `tests/test_direction.py`

**Interfaces:**
- Consumes: `clean_direction`, `direction_span` (Task 1, 2). `perform` 안의 기존 함수: `emotion_to(pose, at)`, `onset(mix, intensity, at)`, `mark(name, intensity, at, after, need=MARK_FROM)`, `gesture(name, at, size=1.0)`, 목록 `effects`, `gaze_shifts`, `beats`, `lines`, 계층 `look`, 상태 `feeling`.
- Produces: 대본의 줄 `{"who": 누구, "direct": {…}}`(대화) 또는 `{"speaker": "bot", "direct": {…}}`(혼자 연기). `Performance.lines`에 `{"speaker", "text": "", "t0", "t1", "cps": None, "line", "ends": [], "chars": [], "direct": True}` 항목이 들어간다(말한 아바타는 `"bot"`, 다른 아바타는 `"user"`).

- [ ] **Step 1: 시험을 쓴다**

`tests/test_direction.py`의 끝에 더한다.

```python
import face_channels as fc

FPS = acting.FPS
HELLO = {"who": "other", "text": "안녕! 오늘 뭐 했어?"}
BYE = {"who": "other", "text": "그래, 내일 봐."}


def acted(lines, who="me"):
    """The plan of one avatar of a chat of these lines."""
    return acting.perform(acting.chat_script({"lines": lines, "rate": None, "at_once": False}, who))


def told(perf, n=0):
    """The n-th direction of a plan, as its lines tell it."""
    return [l for l in perf.lines if l.get("direct")][n]


def feels(perf, t):
    """{feeling: how much of it is on the face at t}."""
    return {ch[len(fc.EXPR):]: v for ch, v in perf.pose(t).items() if ch.startswith(fc.EXPR) and "@" not in ch and abs(v) > 1e-6}


def mouth(perf, t):
    return sum(abs(v) for ch, v in perf.pose(t).items() if ch.startswith("mouth_"))


def looked(perf, t):
    """Where a direction has the eyes at t (the layer it lays: the small darts are another's)."""
    return tuple(perf.layers["look"].value(ch, t) for ch in ("gaze_x", "gaze_y"))


def blinks(perf):
    """s each blink shuts at."""
    keys = sorted(perf.layers["blink"].keys.get("blink", []))
    return [t for (t, v), (_, was) in zip(keys[1:], keys) if v >= 1.0 > was]


def test_a_feeling_comes_on_is_held_and_goes_back_to_rest():
    d = {"feel": {"name": "curious", "level": 0.8}, "hold": 2.0}
    perf = acted([HELLO, {"who": "me", "direct": d}, BYE])
    line = told(perf)
    on, stop, end = line["t0"] + acting.EASE_IN, line["t0"] + acting.EASE_IN + 2.0, line["t1"]
    assert line["speaker"] == "bot" and line["text"] == "" and line["chars"] == [] and end == pytest.approx(stop + acting.EASE_IN)
    want = acting.blend({"curious": 1.0}, 0.8)
    top = max(want, key=want.get)[len(fc.EXPR):] if max(want, key=want.get).startswith(fc.EXPR) else None
    assert top and feels(perf, on).get(top, 0) == pytest.approx(want[fc.EXPR + top], abs=0.02)
    assert feels(perf, (on + stop) / 2).get(top, 0) > 0.5 * want[fc.EXPR + top]
    assert not feels(perf, line["t0"] - 0.05) or feels(perf, line["t0"] - 0.05).get(top, 0) < 0.05
    assert feels(perf, end + 0.05).get(top, 0) < 0.02, "the face is not back at rest"
    assert max(mouth(perf, line["t0"] + k / FPS) for k in range(int((end - line["t0"]) * FPS))) < 1e-6, "the mouth moves"
    assert [m for _, m in perf.marks] == ["question"]  # (the feeling's own mark, its level over MARK_FROM)
    # the next message is said after the direction is over
    after = next(l for l in perf.lines if l["text"].startswith("그래"))
    assert after["t0"] >= end


def test_the_other_avatar_waits_and_both_plans_are_as_long():
    d = {"feel": {"name": "angry", "level": 0.9}, "gaze": {"to": ["up", "left"]}}
    lines = [HELLO, {"who": "me", "direct": d}, BYE]
    mine, others = acted(lines, "me"), acted(lines, "other")
    a, b = told(mine), told(others)
    assert (a["t0"], a["t1"]) == (b["t0"], b["t1"]) and a["speaker"] == "bot" and b["speaker"] == "user"
    assert [(l["t0"], l.get("t1")) for l in mine.lines] == [(l["t0"], l.get("t1")) for l in others.lines]
    mid = (a["t0"] + a["t1"]) / 2
    # (the other avatar may still wear the face of its own last line: it is the direction's feeling that it has not)
    angry = [ch[len(fc.EXPR):] for ch in acting.blend({"angry": 1.0}, 0.9) if ch.startswith(fc.EXPR)]
    assert angry and all(feels(mine, mid).get(ch, 0) > 0.1 for ch in angry[:1])
    assert all(feels(others, mid).get(ch, 0) < 0.02 for ch in angry), "the other avatar wears the direction's feeling"
    assert looked(others, mid) == (0.0, 0.0), "the other avatar looks where the direction says"
    assert not others.gestures or all(not a["t0"] <= at <= a["t1"] for at, _ in others.gestures)
    motions = acting.chat_motions({"lines": lines, "rate": None, "at_once": False})
    assert motions["me"][0].frames == motions["other"][0].frames


def test_the_parts_take_the_place_of_the_feelings_own():
    base = {"feel": {"name": "think", "level": 0.9}}  # (its own: the think gesture and a question mark)
    own = acted([HELLO, {"who": "me", "direct": base}])
    assert [g for _, g in own.gestures] == ["think"] and [m for _, m in own.marks] == ["question"]
    none = acted([HELLO, {"who": "me", "direct": {**base, "parts": {"gesture": "none", "mark": "none"}}}])
    assert none.gestures == [] and none.marks == []
    other = acted([HELLO, {"who": "me", "direct": {**base, "parts": {"gesture": "wave", "mark": "exclaim"}}}])
    assert [g for _, g in other.gestures] == ["wave"] and [m for _, m in other.marks] == ["exclaim"]
    # a mild feeling makes neither on its own; a part named is made whatever the level
    mild = {"feel": {"name": "think", "level": 0.3}}
    assert acted([HELLO, {"who": "me", "direct": mild}]).gestures == []
    named = acted([HELLO, {"who": "me", "direct": {**mild, "parts": {"gesture": "think", "mark": "question"}}}])
    assert [g for _, g in named.gestures] == ["think"] and [m for _, m in named.marks] == ["question"]
    # effects: the feeling's own from its level, or the ones named, for as long as it is held
    love = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "love", "level": 1.0}, "hold": 2.0}}])
    line = told(love)
    assert [(n, a <= line["t0"] + acting.EASE_IN, b >= line["t1"] - acting.EASE_IN) for a, b, n in love.effects] == [("heart_eyes", True, True)]
    assert acted([HELLO, {"who": "me", "direct": {"feel": {"name": "love", "level": 1.0}, "parts": {"effects": []}}}]).effects == []


def test_the_eyes_go_where_they_are_told():
    d = {"gaze": {"to": ["up", [0.4, -0.2], "other"], "each": 1.0, "natural": False}}
    perf = acted([HELLO, {"who": "me", "direct": d}, BYE])
    line = told(perf)
    stops = direction_span(clean_direction(d), line["t0"], line["line"], acting.CHAT_SIDES["me"] * acting.CHAT_LOOK)["stops"]
    assert [s[:2] for s in stops] == [(0.0, -0.7), (0.4, -0.2), (-acting.CHAT_LOOK, 0.0)]
    for x, y, arrive, leave in stops:
        for t in (arrive, (arrive + leave) / 2, leave):
            assert looked(perf, t) == pytest.approx((x, y), abs=1e-6)
    assert looked(perf, line["t0"]) == pytest.approx((0, 0)) and looked(perf, line["t1"]) == pytest.approx((0, 0), abs=1e-6)
    # never in one frame: no step of the look larger than a frame's share of the farthest move
    far = max(abs(a[i] - b[i]) for a, b in zip([(0, 0, 0, 0)] + stops, stops + [(0, 0, 0, 0)]) for i in (0, 1))
    frames = [looked(perf, line["t0"] + k / FPS) for k in range(int((line["t1"] - line["t0"]) * FPS) + 2)]
    step = max(abs(a[i] - b[i]) for a, b in zip(frames, frames[1:]) for i in (0, 1))
    assert step <= 2.0 * far / (acting.DIRECT_SHIFT * FPS), f"the eyes move {step:.3f} in a frame"
    # the head goes after the eyes (the actor's rule for every look), and the other avatar looks the other way
    turn = lambda p, t: p.pose(t).get("head_turn", 0.0)  # noqa: E731
    at = (stops[1][2] + stops[1][3]) / 2
    assert turn(perf, at) == pytest.approx(acting.HEAD_FOLLOW[0] * 0.4, abs=0.05)
    theirs = acted([HELLO, {"who": "other", "direct": d}, BYE], "other")
    assert looked(theirs, (stops[2][2] + stops[2][3]) / 2)[0] == pytest.approx(acting.CHAT_LOOK)


def test_a_natural_gaze_blinks_as_it_moves_far():
    d = {"gaze": {"to": ["left", "right"], "each": 1.5}}
    natural = acted([HELLO, {"who": "me", "direct": {"gaze": {**d["gaze"], "natural": True}}}, BYE])
    plain = acted([HELLO, {"who": "me", "direct": {"gaze": {**d["gaze"], "natural": False}}}, BYE])
    near = lambda perf, at: any(abs(b - at) < 0.2 for b in blinks(perf))  # noqa: E731
    for perf, want in ((natural, True), (plain, False)):
        line = told(perf)
        stops = direction_span(clean_direction(perf_direct(perf)), line["t0"], line["line"])["stops"]
        moves = [line["t0"], stops[0][3], stops[1][3]]  # to the left, across to the right, back to the front
        got = [near(perf, at + 0.1) for at in moves]
        assert (sum(got) >= 2) == want, f"natural {want}: blinks with the moves {got}"


def perf_direct(perf):
    """The direction a plan was given (kept on its line)."""
    return told(perf)["direction"]


def test_a_direction_changes_no_mood_and_nothing_before_it():
    lines = [HELLO, {"who": "me", "text": "시험 봤어. 망한 것 같아…", "emotion": "sad", "intensity": 0.8}, BYE]
    with_d = lines[:2] + [{"who": "me", "direct": {"feel": {"name": "joy", "level": 1.0}}}] + lines[2:]
    who_of = lambda line: line.get("who")  # noqa: E731
    plain, moody = acting.with_moods(lines, who_of), acting.with_moods(with_d, who_of)
    assert (moody[3]["mood"], moody[3]["moods"], moody[3]["asked"]) == (plain[2]["mood"], plain[2]["moods"], plain[2]["asked"])
    for who in ("me", "other"):
        a, b = acted(lines, who), acted(with_d, who)
        until = told(b)["t0"] - 1.0
        for k in range(int(until * FPS)):
            pa, pb = a.pose(k / FPS), b.pose(k / FPS)
            assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-9 for ch in pa.keys() | pb.keys()), f"{who}: frame {k} changed"


def test_two_directions_in_a_row_each_come_from_rest():
    """Review focus: a direction right after another: its face comes in once the first is back at rest."""
    perf = acted([HELLO, {"who": "me", "direct": {"feel": {"name": "joy", "level": 0.9}}},
                  {"who": "me", "direct": {"feel": {"name": "sad", "level": 0.9}}}])
    first, second = told(perf, 0), told(perf, 1)
    assert second["t0"] >= first["t1"]
    between = feels(perf, (first["t1"] + second["t0"]) / 2)
    assert all(v < 0.05 for v in between.values()), between
    frames = [perf.pose(first["t0"] + k / FPS) for k in range(int((second["t1"] - first["t0"]) * FPS) + 1)]
    step = max(abs(a.get(ch, 0.0) - b.get(ch, 0.0)) for a, b in zip(frames, frames[1:]) for ch in a.keys() | b.keys()
               if ch.startswith(fc.EXPR) and "@" not in ch)
    assert step < 0.2, f"a feeling changes by {step:.2f} in a frame"


def test_a_gesture_is_not_made_over_one_still_playing():
    """Review focus: the actor's rule for gestures holds: the same gesture is not made again while one plays."""
    wave = {"feel": {"name": "joy", "level": 0.9}, "parts": {"gesture": "wave"}, "hold": 0.5}
    perf = acted([HELLO, {"who": "me", "direct": wave}, {"who": "me", "direct": wave}])
    length = acting.gesture_motion("wave").frames / FPS
    starts = [at for at, g in perf.gestures if g == "wave"]
    assert len(starts) >= 1 and all(b - a >= length for a, b in zip(starts, starts[1:])), starts


def test_a_direction_first_in_the_chat_starts_from_rest():
    """Review focus: a chat that opens with a direction."""
    perf = acted([{"who": "me", "direct": {"feel": {"name": "surprise", "level": 0.9}, "gaze": {"to": ["up"]}}}, HELLO])
    assert not feels(perf, 0.0) and looked(perf, 0.0) == (0.0, 0.0) and told(perf)["t0"] > 0
    acting.chat_motions({"lines": [{"who": "me", "direct": {"gaze": {"to": ["left"]}}}], "rate": None, "at_once": False})


def test_a_script_of_one_avatar_takes_a_direction_too():
    perf = acting.perform({"lines": [{"speaker": "bot", "direct": {"feel": {"name": "think", "level": 0.8},
                                                                    "gaze": {"to": ["up", "other"], "natural": False}}}]})
    line = told(perf)
    assert line["speaker"] == "bot" and [g for _, g in perf.gestures] == ["think"]
    # (no other avatar to look at: the front)
    assert looked(perf, line["t0"] + acting.DIRECT_SHIFT + 0.5) == pytest.approx((0.0, -0.7), abs=1e-6)
    assert looked(perf, line["t0"] + 2 * acting.DIRECT_SHIFT + 1.5) == pytest.approx((0.0, 0.0), abs=1e-6)


def test_a_line_that_is_no_direction_is_refused():
    with pytest.raises(ValueError):
        acted([HELLO, {"who": "me", "direct": {"feel": {"name": "nowhere"}}}])
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -6`
Expected: 새 시험이 FAIL (`IndexError`: 지시의 줄이 계획에 없다)

- [ ] **Step 3: 분위기 계산에서 지시를 건너뛴다**

`pipeline/acting.py`의 `with_moods`에서 줄 반복의 첫 두 줄을 바꾼다.

```python
    for line in lines:
        who = who_of(line)
        if line.get("direct") is not None:  # a direction says nothing: the moods and who asked stay as they are
            out.append({**line, "mood": dict(moods.get(who, {})), "moods": {w: dict(m) for w, m in moods.items()},
                        "asked": False})
            continue
```

- [ ] **Step 4: 연기자에 지시의 줄을 더한다**

`perform`의 줄 반복에서, `rng = random.Random(seed_of(f"{line_no}:{speaker}:{text}"))` 줄 아래이고 `if speaker != "bot":` 줄 위에 더한다.

```python
        if line.get("direct") is not None:
            # a direction (clean_direction): no words. Its avatar wears the feeling a while, with what the feeling does
            # besides its face (or the parts named instead), and looks where it is told; the others wait. The times
            # are direction_span's, so every avatar of a chat goes on from the same moment
            direct = clean_direction(line["direct"])
            span = direction_span(direct, t, line_no, script.get("toward"))
            if speaker == "bot":
                if direct["feel"]:
                    top, level = direct["feel"]
                    parts, over = recipe(*SPLIT[top]), direct["parts"]
                    at, stop = span["on"], span["stop"]
                    emotion_to(blend({top: 1.0}, level), at)
                    onset({top: 1.0}, level, at)
                    name = over.get("mark", parts.get("mark"))
                    if name and name != "none":  # (one named is shown whatever the level)
                        mark(name, level, at + 0.05, stop, 0.0 if "mark" in over else MARK_FROM)
                    own = parts["gesture"][0] if parts.get("gesture") and level >= parts["gesture"][1] else None
                    move = over.get("gesture", own)
                    if move and move != "none":
                        gesture(move, at - GESTURE_LEAD)
                    shown = over["effects"] if "effects" in over else \
                        [n for n, need in parts.get("effects", ()) if level >= need]
                    effects.extend([max(0.3, at - LEAD), stop + EFFECT_AFTER, n] for n in shown)
                    emotion_to({}, span["end"])  # ...and back to the rest face: what comes next comes on anew
                    feeling[0], feeling[1] = None, 0.0
                    beats.append(Beat("bot", "", at, stop, top, round(level, 2)))
                if span["stops"]:  # the eyes from place to place, never in a frame (DIRECT_SHIFT), then ahead again
                    path = [(0.0, 0.0, t, t)] + span["stops"]
                    last = path[-1][3]
                    for i, ch in enumerate(("gaze_x", "gaze_y")):
                        keys = [(t, 0.0)]
                        for stay in span["stops"]:
                            keys += [(stay[2], stay[i]), (stay[3], stay[i])]
                        look.pulse(ch, 0.0, keys + [(last + DIRECT_SHIFT, 0.0)])
                    if direct["gaze"]["natural"]:  # a blink goes with a far move, the last one back ahead too
                        for a, b in zip(path, span["stops"] + [(0.0, 0.0, last + DIRECT_SHIFT, 0.0)]):
                            if math.hypot(b[0] - a[0], b[1] - a[1]) >= DIRECT_BLINK_FROM:
                                gaze_shifts.append(a[3] + 0.1)
            lines.append({"speaker": speaker, "text": "", "t0": t, "t1": span["end"], "cps": None, "line": line_no,
                          "ends": [], "chars": [], "direct": True, "direction": line["direct"]})
            t = span["end"] + 0.1
            continue
```

`look.pulse(ch, 0.0, keys)`는 `t0 = 0`에 절대 시각의 키를 준 것이다(펄스의 키는 `t0 + dt`로 놓인다).

- [ ] **Step 5: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_direction.py -q 2>&1 | tail -8`
Expected: 모두 PASS

실패했을 때:

- `test_a_feeling_comes_on_is_held_and_goes_back_to_rest`의 표정 채널 이름: `blend`가 돌려주는 키가 `expr:<이름>`이 아니면(`print(acting.blend({"curious": 1.0}, 0.8))`) 시험의 `feels`와 `top`을 그 키에 맞춘다. 무엇을 보는지(들어옴·유지·쉬는 얼굴)는 바꾸지 않는다.
- `test_a_natural_gaze_blinks_as_it_moves_far`: 깜빡임은 0.8초 안에 두 번 놓이지 않아서, 리듬 깜빡임이 바로 앞에 있으면 시선의 깜빡임이 밀려난다. 세 번의 이동 가운데 둘 이상을 보는 이유다. 「자연스럽게」에서 둘 미만이면 대화의 글(`HELLO`)을 바꾸지 말고, 어느 깜빡임이 막았는지(`blinks(natural)`) 찍어서 보고한다.
- `test_a_direction_changes_no_mood_and_nothing_before_it`의 프레임 비교가 지시 1초 앞보다 더 앞에서 어긋나면 구현이 지시 앞의 무엇을 바꾼 것이다. 어긋난 채널을 찍어 원인을 찾는다. 비교 구간을 줄이지 않는다.

- [ ] **Step 6: 지시가 없는 연기가 그대로인지 본다**

Run: `.venv/bin/python -m pytest tests/test_acting.py tests/test_chat_samples.py tests/test_chat_interrupt.py tests/test_engine_bundle.py -q 2>&1 | tail -3`
Expected: 모두 PASS

- [ ] **Step 7: 커밋**

```bash
git add pipeline/acting.py tests/test_direction.py
git commit -m "Acting: a line that is a direction is acted without words, its feeling worn a while and its places looked at, the others waiting

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: 서버가 지시가 든 대화를 받는다

**Files:**
- Modify: `tools/studio_server.py` (`clean_chat`, `chat`, 파일 머리의 API 설명, `do_GET`의 `/api/rig/options` 옆)
- Test: `tests/test_viewer.py`

**Interfaces:**
- Consumes: `acting.clean_direction`, 대본의 줄 `{"who", "direct"}` (Task 1, 3).
- Produces:
  - `POST /api/chat`의 `messages` 항목이 `{"who", "text"}` 또는 `{"who", "direct": {…}}`. 응답의 `lines`에서 지시는 `{"who", "direct": {…}, "text": "", "blocked": false, "label": null, "ruled": [], "t0", "t1"}`(`chars` 없음).
  - `GET /api/chat/options` → `{"feelings": {이름: 한글}, "looks": {이름: 한글}, "gestures": {이름: 한글}, "marks": {이름: 한글}}`

- [ ] **Step 1: 시험을 쓴다**

`tests/test_viewer.py`에서 `test_the_chat_api_interrupts_the_acting` 함수 위에 더한다.

```python
def test_the_chat_api_acts_a_direction_between_the_messages(server):
    """POST api/chat: a message that is a direction ({"who", "direct"}) is acted without words between the others,
    told with its times and never classified; one that is no direction is refused."""
    base = server.rsplit("/", 1)[0]
    direct = {"feel": {"name": "curious", "level": 0.8}, "gaze": {"to": ["up", "other"], "natural": False}}
    body = {"me": SELECTIONS["face2"], "other": SELECTIONS["face3"], "rate": 10,
            "messages": [{"who": "other", "text": "안녕! 오늘 뭐 했어?"}, {"who": "me", "direct": direct},
                         {"who": "me", "text": "시험 봤어."}]}

    def post(messages):
        req = urllib.request.Request(f"{base}/api/chat", data=json.dumps({**body, "messages": messages}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as res:
            return json.loads(res.read())

    got = post(body["messages"])
    said, told, after = got["lines"]
    assert told["who"] == "me" and told["direct"] == direct and told["text"] == "" and told["label"] is None
    assert "chars" not in told and not told["blocked"]
    assert said["t1"] <= told["t0"] < told["t1"] <= after["t0"]
    assert got["me"]["lottie"]["op"] == got["other"]["lottie"]["op"]
    plain = post([body["messages"][0], body["messages"][2]])
    assert got["duration"] > plain["duration"] and [l["label"]["source"] for l in plain["lines"]] == ["rule", "rule"]
    # a chat of a direction alone
    alone = post([{"who": "other", "direct": {"gaze": {"to": ["left", "right"]}}}])
    assert alone["me"]["lottie"] and alone["lines"][0]["t0"] > 0
    for bad in ({"who": "me", "direct": {"feel": {"name": "nowhere"}}}, {"who": "me", "direct": "wave"},
                {"who": "me", "direct": {"gaze": {"to": ["up"]}}, "text": "안녕"}, {"who": "them", "direct": direct}):
        with pytest.raises(urllib.error.HTTPError) as e:
            post([body["messages"][0], bad])
        assert e.value.code == 400, bad
    with urllib.request.urlopen(f"{base}/api/chat/options") as res:
        options = json.loads(res.read())
    assert options["feelings"]["curious"] == "궁금함" and "neutral" not in options["feelings"]
    assert options["looks"]["up_left"] == "왼쪽위" and options["looks"]["other"] == "상대" and len(options["looks"]) == 10
    assert options["gestures"]["wave"] and options["marks"]["question"]
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "direction_between" 2>&1 | grep -E "^E  |passed|failed" | head -4`
Expected: FAIL (`HTTP Error 400`: 지시 항목을 메시지로 받지 않는다)

- [ ] **Step 3: 메시지 검사를 고친다**

`tools/studio_server.py`의 `clean_chat`에서 메시지를 검사하는 반복을 바꾼다. 지금은 `(who, text)` 쌍의 목록을 돌려준다. 지시는 `(who, None, direct)`가 되도록 세 번째 값을 더한다.

```python
    clean = []
    for m in messages:
        if not isinstance(m, dict) or m.get("who") not in ("me", "other"):
            raise ValueError('each message: {"who": "me" | "other", "text": "..."} or {"who", "direct": {...}}')
        if "direct" in m:  # a direction: acted without words (acting.clean_direction says what it may be)
            import acting
            if "text" in m:
                raise ValueError("a message is a text or a direction, not both")
            acting.clean_direction(m["direct"])
            clean.append((m["who"], None, m["direct"]))
            continue
        if not isinstance(m.get("text"), str):
            raise ValueError('each message: {"who": "me" | "other", "text": "..."} or {"who", "direct": {...}}')
        clean.append((m["who"], m["text"][:MAX_TEXT], None))
```

`clean_chat`의 문서 주석의 `[(who, text)]`를 `[(who, text or None, direction or None)]`로 고친다. `clean_chat`을 부르는 다른 곳이 있으면(`grep -n "clean_chat(" tools/studio_server.py`) 세 값으로 받게 고친다.

- [ ] **Step 4: `chat`을 고친다**

`chat` 함수에서 메시지를 쓰는 곳을 고친다. 바뀌는 줄만 적는다.

대화를 가리는 키와 분류:

```python
    key = json.dumps([messages, rate, body.get("atOnce") is True], ensure_ascii=False)
    known = acting_state.get("chat")  # (the chat acted last: its labels and both avatars' motions)
    known = known if known and known["key"] == key else None
    # (each with the messages before it: the v2 model reads a plain "응." after a confession as it is meant; a
    # direction is not a message: never classified, and no message's context)
    spoken = [(who, text) for who, text, _ in messages if text is not None]
    labels = known["labels"] if known else [
        None if text is None else
        chat_classify.classify_message(text, context=[(w == who, t) for w, t in spoken[:sum(x is not None for _, x, _ in messages[:n])]])
        for n, (who, text, _) in enumerate(messages)]
    lines = [{"who": who, "direct": direct} if text is None else chat_classify.to_line(who, text, label)
             for (who, text, direct), label in zip(messages, labels)]
```

응답의 줄:

```python
    said = []
    for n, ((who, text, direct), label) in enumerate(zip(messages, labels)):
        line = timed.get(n, {}) if acted else {}
        if text is None:  # a direction: told with its times (no words to say: no "chars")
            said.append({"who": who, "direct": direct, "text": "", "blocked": False, "label": None, "ruled": [],
                         **{k: line[k] for k in ("t0", "t1") if k in line}})
            continue
        said.append({"who": who, "text": line.get("text", text.strip()), "blocked": bool(lines[n].get("blocked")),
                     "label": label, "ruled": acting.rule_gestures(text),  # (what the word rules would gesture)
                     **{k: line[k] for k in ("t0", "t1", "chars", "acted") if k in line}})
```

`timed`를 채우는 반복은 그대로 둔다(`line["speaker"] == "bot"`인 줄을 번호로 찾는다. 지시의 줄도 그 아바타에게는 `"bot"`이다).

`GET`에서 `/api/rig/options`를 다루는 줄 옆에 더한다.

```python
        if self.path == "/api/chat/options":
            return self.send_json(chat_options())
```

`chat` 함수 위에 더한다.

```python
LOOK_LABELS = {"front": "정면", "up": "위", "down": "아래", "left": "왼쪽", "right": "오른쪽", "up_left": "왼쪽위",
               "up_right": "오른쪽위", "down_left": "왼쪽아래", "down_right": "오른쪽아래", "other": "상대"}


def chat_options():
    """GET /api/chat/options: what a direction of the 채팅 tab is put together from, each with its Korean name."""
    import acting
    return {"feelings": {k: v for k, v in acting.LABELS.items() if k != "neutral"}, "looks": LOOK_LABELS,
            "gestures": gesture_names(), "marks": mark_names()}
```

파일 머리의 API 목록에 더한다: `POST /api/chat`의 메시지 설명에 `or {"who", "direct": {...}}: a direction, acted without words`, 그리고 새 줄 `GET  /api/chat/options       what a direction is put together from: {"feelings", "looks", "gestures", "marks"}, each {name: Korean}`.

- [ ] **Step 5: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "chat_api" 2>&1 | grep -E "^E  |passed|failed" | head -6`
Expected: 3 passed (기존 둘과 새 시험)

`gesture_names()`·`mark_names()`가 이름→한글의 딕셔너리가 아니면(`grep -n "^def gesture_names\|^def mark_names" -A6 tools/studio_server.py`) 그 모양에 맞춰 `chat_options`와 시험을 고친다(화면이 쓰는 것은 이름과 한글 이름이다).

- [ ] **Step 6: 커밋**

```bash
git add tools/studio_server.py tests/test_viewer.py
git commit -m "Studio server: a chat's message may be a direction, acted without words between the others

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: 채팅 탭의 「연기 지시」

**Files:**
- Modify: `catalog/viewer.html` (`chat-form` 아래의 새 폼, `renderChatLog`, `showChatAt`, 채팅 탭에 들어올 때의 준비)
- Create: `tests/viewer_chat_direct.js`
- Test: `tests/test_viewer.py`

**Interfaces:**
- Consumes: `GET /api/chat/options`, `POST /api/chat`의 지시 항목과 응답의 줄 (Task 4).
- Produces: 폼 `#chat-direct-form`(`#chat-direct-feel`, `#chat-direct-level`, `#chat-direct-gesture`, `#chat-direct-mark`, `#chat-direct-gaze`, `#chat-direct-order`, `#chat-direct-natural`, `#chat-direct-repeat`, `#chat-direct-each`, `#chat-direct-hold`), 목록의 줄 `li.direct`.

- [ ] **Step 1: 화면 시험을 쓴다**

`tests/viewer_chat_direct.js`를 만든다.

```js
// Open the studio's 채팅 tab, put a direction in (a feeling and where to look), then a message, and read what plays.
// usage: node tests/viewer_chat_direct.js <viewer url> <selection json>
const puppeteer = require('../tools/node_modules/puppeteer-core');

(async () => {
  const [url, selection] = process.argv.slice(2);
  const hash = Buffer.from(selection).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  const browser = await puppeteer.launch({
    executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: 'new' });
  try {
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.setViewport({ width: 1200, height: 1000 });
    await page.goto(`${url}#s=${hash}`, { waitUntil: 'networkidle0' });
    await page.click('#modes button[data-mode="chat"]');
    await page.waitForFunction(() => window.studioChatPrepared, { timeout: 300000 });
    await page.waitForFunction(() => document.querySelectorAll('#chat-direct-feel option').length > 5, { timeout: 20000 });
    const ready = (n) => page.waitForFunction((k) => (window.studioChatReady || 0) >= k || /못했/.test(document.getElementById('chat-need-text').textContent),
                                              { timeout: 300000 }, n);
    // nothing to act: refused on the page, nothing sent
    await page.click('#chat-direct-form button[type="submit"]');
    const empty = await page.$$eval('#chat-log li', (lis) => lis.length);
    // a direction alone: a feeling, where to look
    await page.click('#chat-who button[data-who="me"]');
    await page.select('#chat-direct-feel', 'curious');
    await page.select('#chat-direct-level', '0.8');
    await page.type('#chat-direct-gaze', '위, 0.4 -0.2, 상대');
    await page.click('#chat-direct-form button[type="submit"]');
    await ready(1);
    const alone = await page.evaluate(() => ({
      rows: [...document.querySelectorAll('#chat-log li')].map((li) => [li.className, li.textContent.trim(), li.dataset.t !== undefined]),
      chat: window.studioChat, sent: window.studioChatSent, gaze: document.getElementById('chat-direct-gaze').value,
      need: document.getElementById('chat-need-text').textContent }));
    // a place the page does not know: told, nothing sent
    await page.type('#chat-direct-gaze', '뒤');
    await page.click('#chat-direct-form button[type="submit"]');
    const unknown = await page.evaluate(() => ({ rows: document.querySelectorAll('#chat-log li').length,
                                                 toast: (document.querySelector('.toast') || {}).textContent || '' }));
    await page.$eval('#chat-direct-gaze', (x) => { x.value = ''; });
    // then a message: said after the direction
    await page.click('#chat-who button[data-who="other"]');
    await page.type('#chat-input', '뭘 그렇게 봐?');
    await page.click('#chat-form button[type="submit"]');
    await ready(2);
    await page.click('#chat-log li.direct .bubble');  // the direction's row: played from it
    await new Promise((r) => setTimeout(r, 400));
    const played = await page.evaluate(() => ({
      t: window.studioChat.t, now: [...document.querySelectorAll('#chat-log li.now')].map((li) => li.className),
      nowHidden: document.getElementById('chat-now').hidden,
      starts: [...document.querySelectorAll('#chat-log li')].map((li) => Number(li.dataset.t)),
      players: [...document.querySelectorAll('.chat-stage .frame')].map((f) => f.querySelectorAll('svg').length) }));
    process.stdout.write(JSON.stringify({ empty, alone, unknown, played, errors }));
  } finally {
    await browser.close();
  }
})();
```

`tests/test_viewer.py`에서 `test_the_chat_api_acts_a_direction_between_the_messages` 아래에 더한다.

```python
def test_the_chat_room_puts_a_direction_in(server):
    """채팅 「연기 지시」: a feeling and where to look put together on the page go in as a row of the chat (not a
    bubble), are acted without words, and a message after it is said once it is over."""
    out = subprocess.run(["node", str(ROOT / "tests" / "viewer_chat_direct.js"), server, json.dumps(SELECTIONS["face2"])],
                         check=True, capture_output=True, text=True, cwd=ROOT).stdout
    shown = json.loads(out)
    assert shown["errors"] == []
    assert shown["empty"] == 0, "a direction of nothing was put in"
    alone = shown["alone"]
    assert not alone["need"], alone["need"]
    assert alone["sent"] == {"who": "me", "direct": {"feel": {"name": "curious", "level": 0.8},
                                                      "gaze": {"to": ["up", [0.4, -0.2], "other"], "order": "listed",
                                                               "natural": True, "repeat": False}}}
    (cls, text, has_time), = alone["rows"]
    assert "direct" in cls.split() and "me" in cls.split() and has_time
    assert "연기 지시" in text and "궁금함" in text and "위" in text and "상대" in text
    assert alone["gaze"] == "", "the places stay typed in after the direction went in"
    assert alone["chat"]["said"] == [0] and alone["chat"]["lengths"] == [0]  # (a chat of no message plays)
    assert shown["unknown"]["rows"] == 1 and "뒤" in shown["unknown"]["toast"]
    played = shown["played"]
    direction, message = played["starts"]
    assert direction < message and direction - 0.25 <= played["t"] < message
    assert len(played["now"]) == 1 and "direct" in played["now"][0].split() and played["nowHidden"]
    assert all(n > 0 for n in played["players"])
```

- [ ] **Step 2: 실패를 확인한다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "puts_a_direction" 2>&1 | grep -E "passed|failed|Error" | head -3`
Expected: FAIL (`CalledProcessError`: `#chat-direct-feel`이 없어 스크립트가 시간 초과로 끝난다)

- [ ] **Step 3: 폼을 더한다**

`catalog/viewer.html`에서 `chat-form`이 끝난 `</form>` 아래에 더한다.

```html
          <form class="chat-send chat-direct" id="chat-direct-form" title="글 없이 연기를 시킵니다: 위에서 고른 쪽(상대 / 나)의 아바타가 감정을 잠깐 짓고, 적은 곳을 차례로 봅니다">
            <span class="acting-label">연기 지시</span>
            <select id="chat-direct-feel" aria-label="감정"><option value="">감정 없음</option></select>
            <select id="chat-direct-level" aria-label="세기">
              <option value="0.4">약하게</option><option value="0.6" selected>보통</option><option value="0.8">강하게</option><option value="1">아주 강하게</option></select>
            <select id="chat-direct-gesture" aria-label="몸짓"><option value="">몸짓: 감정대로</option><option value="none">몸짓 없음</option></select>
            <select id="chat-direct-mark" aria-label="기호"><option value="">기호: 감정대로</option><option value="none">기호 없음</option></select>
            <input type="text" id="chat-direct-gaze" placeholder="시선: 위, 왼쪽위, 상대 (쉼표로. 좌표는 0.4 -0.2)" aria-label="시선 목록">
            <select id="chat-direct-order" aria-label="순서"><option value="listed">적은 순서</option><option value="random">무작위</option></select>
            <label class="acting-label"><input type="checkbox" id="chat-direct-natural" checked> 자연스럽게</label>
            <label class="acting-label"><input type="checkbox" id="chat-direct-repeat"> 되풀이</label>
            <input type="number" id="chat-direct-each" min="0.3" max="60" step="0.1" placeholder="한 곳(초)" aria-label="한 곳에 머무는 시간(초)">
            <input type="number" id="chat-direct-hold" min="0.3" max="600" step="0.1" placeholder="유지(초)" aria-label="유지하는 시간(초)">
            <button type="submit">지시 넣기</button>
          </form>
```

`<style>`에서 `.chat-send`를 정의한 줄 아래에 더한다(`grep -n "\.chat-send" catalog/viewer.html`).

```css
  .chat-direct { flex-wrap: wrap; row-gap: 6px; }
  .chat-direct input[type="text"] { flex: 1 1 220px; }
  .chat-direct input[type="number"] { width: 84px; }
  .chat-log li.direct .bubble { background: none; border: 1px dashed var(--line); color: var(--muted); font-size: 12px; }
```

- [ ] **Step 4: 지시를 만들어 넣는 코드를 더한다**

`$("chat-form").onsubmit = (e) => {` 블록 아래에 더한다.

```js
  // 연기 지시: a direction put together here goes in as a row of the chat, acted without words (pipeline/acting.py:
  // clean_direction says what it may be; the server refuses what is not one)
  let chatOptions = null;  // api/chat/options: {feelings, looks, gestures, marks}, each {name: Korean}
  async function loadChatOptions() {
    if (chatOptions || !SERVER) return;
    try { chatOptions = await fetchJson("api/chat/options"); } catch { return; }
    const fill = (id, names) => Object.entries(names).forEach(([name, label]) => {
      const o = document.createElement("option");
      o.value = name; o.textContent = label;
      $(id).appendChild(o);
    });
    fill("chat-direct-feel", chatOptions.feelings);
    fill("chat-direct-gesture", chatOptions.gestures);
    fill("chat-direct-mark", chatOptions.marks);
  }
  // "위, 0.4 -0.2, 상대" -> ["up", [0.4, -0.2], "other"]; a place it does not know: {unknown: that place}
  function chatDirectPlaces(text) {
    const byLabel = Object.fromEntries(Object.entries(chatOptions.looks).map(([name, label]) => [label, name]));
    const out = [];
    for (const piece of text.split(",").map((s) => s.trim()).filter(Boolean)) {
      const xy = piece.split(/\s+/).map(Number);
      if (byLabel[piece]) out.push(byLabel[piece]);
      else if (chatOptions.looks[piece]) out.push(piece);
      else if (xy.length === 2 && xy.every((v) => Number.isFinite(v) && Math.abs(v) <= 1)) out.push(xy);
      else return { unknown: piece };
    }
    return out;
  }
  function chatDirectLabel(d) {  // a direction in a row of the log
    const o = chatOptions || { feelings: {}, looks: {}, gestures: {}, marks: {} }, rows = [];
    if (d.feel) {
      rows.push(`${o.feelings[d.feel.name] || d.feel.name} ${d.feel.level}`);
      const p = d.parts || {};
      if (p.gesture) rows.push(p.gesture === "none" ? "몸짓 없음" : `몸짓 ${o.gestures[p.gesture] || p.gesture}`);
      if (p.mark) rows.push(p.mark === "none" ? "기호 없음" : `기호 ${o.marks[p.mark] || p.mark}`);
    }
    if (d.gaze) {
      const places = d.gaze.to.map((p) => (Array.isArray(p) ? `(${p[0]}, ${p[1]})` : o.looks[p] || p));
      rows.push(`시선 ${places.join(" → ")}` + (d.gaze.order === "random" ? " · 무작위" : "") +
                (d.gaze.natural ? " · 자연스럽게" : " · 그대로") + (d.gaze.repeat ? " · 되풀이" : "") +
                (d.gaze.each ? ` · 한 곳 ${d.gaze.each}초` : ""));
    }
    if (d.hold) rows.push(`유지 ${d.hold}초`);
    return "연기 지시 · " + rows.join(" · ");
  }
  $("chat-direct-form").onsubmit = (e) => {
    e.preventDefault();
    if (!SERVER || !chatOptions) return;
    const direct = {}, feel = $("chat-direct-feel").value, gaze = $("chat-direct-gaze").value.trim();
    if (feel) {
      direct.feel = { name: feel, level: Number($("chat-direct-level").value) };
      const parts = {};
      if ($("chat-direct-gesture").value) parts.gesture = $("chat-direct-gesture").value;
      if ($("chat-direct-mark").value) parts.mark = $("chat-direct-mark").value;
      if (Object.keys(parts).length) direct.parts = parts;
    }
    if (gaze) {
      const to = chatDirectPlaces(gaze);
      if (to.unknown) { toast(`모르는 곳입니다: ${to.unknown} (정면, 위, 아래, 왼쪽, 오른쪽, 왼쪽위…, 상대, 또는 좌표 0.4 -0.2)`); return; }
      direct.gaze = { to, order: $("chat-direct-order").value, natural: $("chat-direct-natural").checked,
                      repeat: $("chat-direct-repeat").checked };
      if ($("chat-direct-each").value) direct.gaze.each = Number($("chat-direct-each").value);
    }
    if (!direct.feel && !direct.gaze) { toast("감정을 고르거나 시선을 적으세요"); return; }
    if ($("chat-direct-hold").value) direct.hold = Number($("chat-direct-hold").value);
    if (chatMessages.length >= 40) { toast("메시지는 40개까지입니다: 비우기로 새로 시작하세요"); return; }
    $("chat-direct-gaze").value = "";
    const message = { who: chatWho, direct };
    window.studioChatSent = message;  // tests/viewer_chat_direct.js
    chatMessages = [...chatMessages, message];
    renderChatLog();
    actChat(chatMessages.length - 1);
  };
```

채팅 탭에 들어올 때 선택지를 받는다. `renderChat` 함수의 첫 줄(`$("chat-offline").hidden = SERVER;`) 아래에:

```js
    loadChatOptions();
```

- [ ] **Step 5: 목록과 재생을 고친다**

`renderChatLog`를 바꾼다.

```js
  function renderChatLog() {
    const lines = chatMessages.map((m, i) => chatLines[i] || m);
    $("chat-log").innerHTML = lines.map((l, i) => {
      if (l.direct) {  // a direction: a row, not a bubble of words
        return `<li class="${l.who} direct" data-i="${i}"${l.t0 !== undefined ? ` data-t="${l.t0}" title="이 지시부터 재생"` : ""}>` +
          `<div class="bubble">${esc(chatDirectLabel(l.direct))}</div></li>`;
      }
      return `<li class="${l.who}${l.blocked ? " blocked" : ""}${l.chars ? "" : " done"}" data-i="${i}"` +
        `${l.t0 !== undefined && !l.blocked ? ` data-t="${l.t0}" title="이 대사부터 재생"` : ""}>` +
        `<div class="bubble">${l.blocked ? "가려진 메시지" : `<span class="said"></span><span class="rest">${esc(l.text)}</span>`}</div>` +
        chatLabel(l).map((row) => `<span class="label">${esc(row)}</span>`).join("") + `</li>`;
    }).join("");
    $("chat-log").scrollTop = $("chat-log").scrollHeight;
  }
```

`showChatAt`에서 줄마다 도는 부분의 첫머리를 바꾼다(지시의 줄은 글이 없다).

```js
      li.classList.toggle("now", i === now);
      if (l && l.direct) { said.push(0); return; }  // (a direction: no words to color)
      if (!l || l.blocked || !l.chars) return;
```

같은 함수에서 `if (now < 0) $("chat-now").hidden = true;` 줄을 바꾼다.

```js
    if (now < 0 || (chatLines[now] && chatLines[now].direct)) $("chat-now").hidden = true;  // (nothing is being said)
```

같은 함수 끝의 `lengths`는 지시의 줄에서 0이 되도록 바꾼다.

```js
    window.studioChat = { t, said, lengths: chatLines.map((l) => (l.direct ? 0 : l.text.length)) };  // tests/viewer_chat.js
```

`actChat`에서 가려진 메시지만 있을 때의 처리(`if (!res.me) { … }`)와 모델 표시(`res.lines.find((l) => l.label.source === "model")`)는 `label`이 없는 줄을 건너뛰게 바꾼다.

```js
      const model = res.lines.find((l) => l.label && l.label.source === "model");
```

샘플 대화를 싣는 곳(`chatMessages = s.messages.map((m) => ({ who: m.who, text: m.text }));`)은 그대로 둔다(샘플에는 지시가 없다).

- [ ] **Step 6: 시험이 통과하는지 본다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "chat" 2>&1 | grep -E "^E  |passed|failed" | head -6`
Expected: 채팅 시험 모두 PASS (기존 것 포함)

`toast`가 `.toast` 요소를 만들지 않으면(`grep -n "function toast" -A6 catalog/viewer.html`) 스크립트가 읽는 선택자를 그 함수가 쓰는 요소로 고친다. `chatLines[i]`의 글자 수를 읽는 다른 곳(`l.text.length`, `l.text.slice`)이 지시의 줄에서 오류를 내면 `l.direct`를 먼저 걸러 낸다. 스크립트가 모은 `errors`가 비어 있어야 한다.

- [ ] **Step 7: 커밋**

```bash
git add catalog/viewer.html tests/viewer_chat_direct.js tests/test_viewer.py
git commit -m "Studio 채팅: a direction is put together on the page, a feeling and where to look, and acted between the messages

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: 그려서 보는 점검, 문서, 전체 확인

**Files:**
- Modify: `tests/test_viewer.py`, `docs/face-acting.md`
- Verify: 전체 테스트, 엔진 시험

**Interfaces:**
- Consumes: Task 1~5.

- [ ] **Step 1: 그려서 보는 시험을 쓴다**

`tests/test_viewer.py`에서 `test_an_interrupted_chat_is_drawn_without_a_pop_or_a_jump` 위에 더한다.

```python
DIRECTED = [
    ("a feeling with its gesture", {"feel": {"name": "think", "level": 0.9}, "hold": 2.0}),
    ("a look around, natural", {"gaze": {"to": ["up", "left", "other", "down_right"], "each": 0.8}}),
    ("a look around, as given", {"gaze": {"to": ["left", "right", "up"], "each": 0.6, "natural": False}}),
    ("a feeling and a look", {"feel": {"name": "love", "level": 1.0}, "gaze": {"to": ["other", "up_left"]}, "hold": 3.0}),
]


@pytest.mark.parametrize("what, direct", DIRECTED, ids=[w for w, _ in DIRECTED])
def test_a_direction_is_drawn_without_a_pop_or_a_jump(store, catalog, head_box, what, direct):  # noqa: F811
    """A direction as drawn (pipeline/checks.py, as the studio's 점검): from a message, through the direction, into
    the next message."""
    import acting
    import checks
    chat = {"lines": [{"who": "other", "text": "안녕!"}, {"who": "me", "direct": direct}, {"who": "other", "text": "그래."}],
            "rate": None, "at_once": False}
    motion, perf = acting.chat_motions(chat)["me"]
    told = next(l for l in perf.lines if l.get("direct"))
    lottie, missing = catalog_rig.live_compose(catalog, SELECTIONS["face2"], motion, head_box, {})
    assert not missing
    fps = lottie["fr"]
    frames = list(range(max(0, round(told["t0"] * fps) - 10), min(lottie["op"], round(told["t1"] * fps) + 15)))
    found = checks.frame_issues(checks.render(lottie, frames), fps)
    assert not found, [{k: v for k, v in i.items() if k != "picture"} | {"frame": frames[i["frame"]]} for i in found]
```

- [ ] **Step 2: 시험을 돌린다**

Run: `.venv/bin/python -m pytest tests/test_viewer.py -q -k "direction_is_drawn" 2>&1 | grep -E "^E  |passed|failed" | cut -c1-400 | head -8`
Expected: 4 passed

급변이나 깜빡임이 나오면 한도를 고치지 않는다. 어느 지시의 몇 번째 프레임에서 무엇이 나왔는지 그대로 보고한다. 시선을 옮기는 시간이나 깜빡임을 놓는 자리를 다시 정해야 한다는 뜻이고, 그 결정은 사용자가 한다. (눈 효과가 깜빡임 아래에서 눈동자와 바뀌는 것처럼 기존 메시지 연기에도 있는 것은 그 사실과 함께 보고한다.)

- [ ] **Step 3: 문서를 고친다**

`docs/face-acting.md`에서 `## 연기 중단 (채팅)` 절 위에 새 절을 더한다.

```markdown
## 연기 지시 (채팅)

글 없이 시키는 연기다. 대본의 줄에 글 대신 `"direct"`를 적는다(`{"who": "me", "direct": {…}}`). 화면의 이벤트(상대가 입력 중,
알림, 특정 방향 보기)에 맞춰 앱이 감정과 시선을 조합해서 주는 용도이고, 메시지 연기(모델 판정·단어 규칙)는 그대로다. 지금은 파이썬
연기자와 스튜디오에만 있다. 엔진에는 아직 없다.

- **형식**(`acting.clean_direction`): `feel`(감정 이름과 세기), `parts`(몸짓·기호·효과를 다른 것으로 바꾸거나 `"none"`으로 뺀다),
  `gaze`(볼 곳의 목록 `to`, 한 곳에 머무는 시간 `each`, 순서 `order`: `listed`/`random`, `natural`, `repeat`), `hold`(유지하는 시간).
  볼 곳은 아홉 방향의 이름(`front`, `up`, `down`, `left`, `right`, `up_left`…: 크기 0.7), 좌표 `[가로, 세로]`, `"other"`(상대 아바타
  쪽: 듣는 연기가 보는 값 0.35)다.
- **연기**: 이모지만 있는 메시지처럼 한다. 감정이 `EASE_IN`에 걸쳐 들어오고, 유지한 뒤 쉬는 얼굴로 돌아간다. 몸짓과 기호는 들어올
  때 한 번, 효과는 유지하는 동안 켜져 있다. 입은 움직이지 않는다. 몸짓의 규칙(앞의 몸짓이 재생 중이면 하지 않는다, 한 줄에 하나)은
  그대로 따른다. 이름을 적어 준 몸짓과 기호는 세기와 상관없이 한다.
- **시선**: 적은 순서대로(또는 무작위로) 본다. 한 곳에서 다음 곳으로 0.25초(`DIRECT_SHIFT`)에 걸쳐 옮긴다. 목록이 끝나면 정면으로
  돌아오거나(`repeat` 끔) 처음부터 다시 본다. 머리는 눈을 0.1초 늦게 따라가고, 아래를 보면 윗눈꺼풀이 내려온다(모든 시선에 쓰는
  규칙).
- **자연스럽게**(`natural`): 머무는 시간이 곳마다 `each`의 70~130%로 달라지고, 0.5 이상 옮길 때 깜빡임이 함께 들어간다. 끄면 적은
  시간 그대로이고 깜빡임을 넣지 않는다(평소 리듬의 깜빡임은 그대로 있다).
- **시간은 한 곳에서 정한다**(`acting.direction_span`): 지시와 시작 시각과 줄 번호만으로 정해져서, 대화의 두 아바타가 같은 시간을
  쓰고 계획을 다시 만들어도 무작위 순서가 같다.
- **하지 않는 것**: 대화의 분위기를 바꾸지 않는다(`with_moods`가 지시를 건너뛴다). 상대 아바타는 반응하지 않고 기다린다.
- **스튜디오**: 채팅 탭의 「연기 지시」에서 감정·세기·몸짓·기호·시선 목록(`위, 왼쪽위, 상대`처럼 쉼표로, 좌표는 `0.4 -0.2`)·순서·
  자연스럽게·되풀이·시간을 넣으면 대화 목록에 한 줄로 들어간다. 그 줄을 누르면 그 지시부터 재생한다.
- **보고 정할 값**: 방향의 크기 0.7, 머무는 시간 1.0초, 옮기는 시간 0.25초, 변하는 폭 70~130%, 깜빡임을 넣는 거리 0.5, 감정만
  있을 때의 유지 1.6초.
```

- [ ] **Step 4: 전체 확인**

다른 작업과 겹치지 않게 차례로 돌린다.

Run: `.venv/bin/python -m pytest tests/ -q 2>&1 | tail -4`
Expected: 실패 0

Run: `engine/scripts/fixtures.sh > /dev/null 2>&1; (cd engine && cargo test 2>&1 | grep -c "^test result: ok"; cargo test 2>&1 | grep -E "FAILED|panicked" | head -5)`
Expected: `test result: ok`가 27줄, FAILED 없음. 엔진의 코드는 고치지 않았다. 엔진의 값 비교가 실패하면 지시가 없는 대화의 연기가 바뀐 것이다: 어긋난 대화와 채널을 보고 파이썬에서 원인을 찾는다.

- [ ] **Step 5: 커밋**

```bash
git add tests/test_viewer.py docs/face-acting.md
git commit -m "Docs and checks: a direction as the studio acts it, drawn from a message through it into the next

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 6: 사용자에게 넘긴다**

스튜디오를 다시 띄워(`./studio.sh --open`) 채팅 탭의 「연기 지시」로 다음을 보도록 안내한다: 같은 시선 목록을 「자연스럽게」를 켜고 끈 채로, 적은 순서와 무작위로, 감정과 시선을 함께 준 지시에서 눈·머리·표정·몸짓이 따로 놀지 않는지. 값(방향의 크기, 머무는 시간, 옮기는 시간, 깜빡임)은 사용자가 보고 정한다. 정해지면 계획 B(엔진으로 옮기기)를 쓴다.
