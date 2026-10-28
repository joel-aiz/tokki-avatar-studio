"""Waiting: a line {"wait": s} of a script (no message for that long). Each avatar does, by itself and now and then,
one of the idle presets (catalog/direction_presets.json), and blinks a little more often than while it acts
(pipeline/acting.py: clean_wait, idle_picks, perform)."""
import pytest

import acting

FPS = acting.FPS
HELLO = {"who": "other", "text": "안녕! 오늘 뭐 했어?"}
BYE = {"who": "me", "text": "그래, 내일 봐."}
IDLE = {p["id"] for p in acting.DIRECT_PRESETS if p["group"] == "idle"}


def acted(lines, who="me"):
    return acting.perform(acting.chat_script({"lines": lines, "rate": None, "at_once": False}, who))


def waited(perf, n=0):
    return [l for l in perf.lines if l.get("wait")][n]


def blinks(perf):
    keys = sorted(perf.layers["blink"].keys.get("blink", []))
    return [t for (t, v), (_, was) in zip(keys[1:], keys) if v >= 1.0 > was]


def test_a_wait_is_seconds():
    assert acting.clean_wait(8) == 8.0 and acting.clean_wait(0.5) == 0.5
    for bad in (None, "8", True, 0, -1, 0.2, 121, float("nan"), 10 ** 400, [8]):
        with pytest.raises(ValueError):
            acting.clean_wait(bad)


def test_an_avatar_picks_things_to_do_while_it_waits():
    picks = acting.idle_picks("me", 3, 10.0, 70.0)
    assert len(picks) >= 8
    ids = [preset["id"] for _, preset, _ in picks]
    assert set(ids) <= IDLE and len(set(ids)) >= 6, "the same few again and again"
    # not one of its last few again
    for k, name in enumerate(ids):
        assert name not in ids[max(0, k - acting.IDLE_RECENT):k], f"{name} again at {k}: {ids}"
    # a moment of waiting first, a rest between two, and all over before the waiting ends
    starts, ends = [at for at, _, _ in picks], [span["end"] for _, _, span in picks]
    lo, hi = acting.IDLE_FIRST
    assert 10.0 + lo <= starts[0] <= 10.0 + hi
    lo, hi = acting.IDLE_GAP
    assert all(lo - 1e-9 <= b - a <= hi + 1e-9 for a, b in zip(ends, starts[1:]))
    assert ends[-1] <= 70.0 - acting.IDLE_END + 1e-9
    assert all(span["on"] is None for _, _, span in picks)  # (no feeling: the eyes and the head)
    # drawn from the avatar and the line: the same again, another for the other avatar and for another wait
    assert [(at, p["id"]) for at, p, _ in acting.idle_picks("me", 3, 10.0, 70.0)] == list(zip(starts, ids))
    assert [p["id"] for _, p, _ in acting.idle_picks("other", 3, 10.0, 70.0)] != ids
    assert [p["id"] for _, p, _ in acting.idle_picks("me", 4, 10.0, 70.0)] != ids
    assert acting.idle_picks("me", 3, 10.0, 11.0) == []  # (too short a wait for any)


def test_both_avatars_wait_each_in_its_own_way():
    lines = [HELLO, {"wait": 30}, BYE]
    mine, others = acted(lines, "me"), acted(lines, "other")
    a, b = waited(mine), waited(others)
    assert (a["t0"], a["t1"]) == (b["t0"], b["t1"]) and a["t1"] - a["t0"] == pytest.approx(30.0)
    assert [(l["t0"], l.get("t1")) for l in mine.lines] == [(l["t0"], l.get("t1")) for l in others.lines]
    assert a["idle"] and b["idle"] and [name for _, name in a["idle"]] != [name for _, name in b["idle"]]
    assert all(a["t0"] < at < a["t1"] and name in IDLE for at, name in a["idle"] + b["idle"])
    for perf, line in ((mine, a), (others, b)):
        ts = [line["t0"] + k / FPS for k in range(int(30 * FPS))]
        # the eyes go somewhere and the head moves; no feeling is worn, the mouth is still
        assert max(abs(perf.layers["look"].value("gaze_x", t)) + abs(perf.layers["look"].value("gaze_y", t)) for t in ts) > 0.3
        # (from a second in, the face of the line before gone, to the last moments: the face of the message that
        # comes next begins to come in its lead and its ease before the wait is over, when what it did is over)
        late = [t for t in ts if line["t0"] + 1.0 < t < line["t1"] - acting.LEAD - acting.EASE_IN - 0.05]
        assert acting.IDLE_END >= acting.LEAD + acting.EASE_IN
        assert all(abs(v) < 0.02 for t in late[::5] for ch, v in perf.pose(t).items() if ch.startswith("expr:") and "@" not in ch)
        assert max(sum(abs(v) for ch, v in perf.pose(t).items() if ch.startswith("mouth_")) for t in late[::3]) < 1e-6
        # never in a frame
        frames = [perf.pose(t) for t in ts]
        step = max(abs(x.get(ch, 0.0) - y.get(ch, 0.0)) for x, y in zip(frames, frames[1:])
                   for ch in ("gaze_x", "gaze_y", "head_turn", "head_tilt", "head_nod", "head_pitch"))
        assert step < 0.3, f"{step:.2f} in a frame"
    # the message after the wait is said when it is over, its face coming in from rest
    said = next(l for l in mine.lines if l["text"].startswith("그래"))
    assert said["t0"] >= a["t1"]
    motions = acting.chat_motions({"lines": lines, "rate": None, "at_once": False})
    assert motions["me"][0].frames == motions["other"][0].frames


def test_an_avatar_blinks_more_often_and_quicker_while_it_waits():
    """It stood too still: one blink every 2.5 to 5 s. While it waits: every IDLE_BLINK_EVERY s, each IDLE_BLINK_LEN
    of the usual length (1: a shorter blink was tried and flickered); while it acts, as before."""
    perf = acted([HELLO, {"wait": 90}])
    line = waited(perf)
    inside = [b for b in blinks(perf) if line["t0"] + 2 <= b <= line["t1"] - 2]
    gaps = [b - a for a, b in zip(inside, inside[1:])]
    lo, hi = acting.IDLE_BLINK_EVERY
    assert hi < acting.BEHAVIORS["neutral"].blink_every[1] and lo < acting.BEHAVIORS["neutral"].blink_every[0]
    mean = sum(gaps) / len(gaps)
    assert lo * 0.9 <= mean <= hi, f"a blink every {mean:.2f} s while it waits"
    assert len(inside) >= 86 / hi - 1
    assert min(gaps) >= 0.8 - 1e-6  # (never twice so soon: the actor's rule)
    # each blink a little shorter: the lids are shut for IDLE_BLINK_LEN of the usual time
    keys = sorted(perf.layers["blink"].keys.get("blink", []))
    shut = lambda at: next(t2 - t1 for (t1, v1), (t2, v2) in zip(keys, keys[1:]) if abs(t1 - at) < 1e-6 and v1 == v2 == 1.0)  # noqa: E731
    assert shut(inside[3]) == pytest.approx(0.04 * acting.IDLE_BLINK_LEN, abs=1e-6)
    before = [b for b in blinks(perf) if b < line["t0"] - 0.5]
    assert all(shut(b) == pytest.approx(0.04, abs=1e-6) for b in before)


def test_a_script_with_no_wait_blinks_as_it_did():
    plain = acted([HELLO, BYE])
    again = acted([HELLO, BYE, {"wait": 20}])
    until = waited(again)["t0"] - 1.0
    assert [b for b in blinks(plain) if b < until] == [b for b in blinks(again) if b < until]
    for k in range(int(until * FPS)):
        pa, pb = plain.pose(k / FPS), again.pose(k / FPS)
        assert all(abs(pa.get(ch, 0.0) - pb.get(ch, 0.0)) < 1e-9 for ch in pa.keys() | pb.keys()), f"frame {k} changed"


def test_a_wait_changes_no_mood():
    lines = [{"who": "me", "text": "시험 망했어. 진짜 속상해.", "emotion": "sad", "intensity": 0.9}, HELLO]
    with_wait = lines[:1] + [{"wait": 5}] + lines[1:]
    who_of = lambda line: line.get("who")  # noqa: E731
    plain, moody = acting.with_moods(lines, who_of), acting.with_moods(with_wait, who_of)
    assert (moody[2]["mood"], moody[2]["moods"], moody[2]["asked"]) == (plain[1]["mood"], plain[1]["moods"], plain[1]["asked"])


def test_a_chat_ends_and_the_waiting_begins_and_ends_on_the_same_pose():
    """The studio plays, once a chat has played through, both avatars waiting, again and again (catalog/studio/chat.js:
    waitAfterChat). Nothing is seen where they join: the chat's last frame, the waiting's first and its last are the
    rest pose (a bone within 0.2 px or degrees, a shape within 0.02)."""
    from chat_interrupt import frames_of
    from test_chat_interrupt import apart_by
    chat = acting.chat_motions({"lines": [HELLO, BYE], "rate": None, "at_once": False})
    idle = acting.chat_motions({"lines": [{"wait": 30}], "rate": None, "at_once": False})
    for who in ("me", "other"):
        end = frames_of(chat[who][0], [chat[who][0].frames])[0]
        first, last = frames_of(idle[who][0], [0, idle[who][0].frames])
        for what, a, b in (("the chat's end and the waiting's start", end, first), ("the waiting's end and its start", last, first)):
            far = apart_by(a, b)
            # (not the opacities: the lids are "on" from the first blink, drawn open, which is the picture of them
            # off. tests/test_viewer.py draws the three frames and compares the pictures)
            assert far["bone"] < 0.2 and far["shape"] < 0.02 and far["tint"] < 0.02, f"{who}: {what}: {far}"


def test_a_chat_that_only_waits_is_acted():
    perf = acted([{"wait": 12}])
    line = waited(perf)
    assert line["t1"] - line["t0"] == pytest.approx(12.0) and perf.duration >= line["t1"]
    assert not any(ch.startswith("expr:") and abs(v) > 1e-6 for ch, v in perf.pose(0.0).items())
    solo = acting.perform({"lines": [{"speaker": "bot", "text": "안녕!"}, {"wait": 10}]})  # (a script of one avatar)
    assert waited(solo)["idle"]
    with pytest.raises(ValueError):
        acted([{"wait": 0}])
