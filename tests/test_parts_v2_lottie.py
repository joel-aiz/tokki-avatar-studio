"""The 리깅 테스트's frames made one Lottie (pipeline/parts_v2_lottie.py) and written by the studio's Lottie 내보내기."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "pipeline")]
import lottie_compat  # noqa: E402
import parts_v2_lottie as v2  # noqa: E402
import studio_server  # noqa: E402
from test_motion_create_server import _raw, server  # noqa: E402,F401  (the studio in this process)

BACK = '<path d="M0 20C0 9 9 0 20 0L180 0Z" fill="#616161"/>'


def groups(frames):
    made = v2.build(frames, "시험")
    assert lottie_compat.problems(made) == []
    return made["layers"][0]["shapes"], made


def box(group):
    v = next(i for i in group["it"] if i["ty"] == "sh")["ks"]["k"]["v"]
    return [round((f(c) - o) / v2.SCALE, 1) for f in (min, max) for c, o in zip(zip(*v), v2.OFFSET)]


def test_a_piece_that_turns_is_one_group_turning():
    """No backdrop of the lab in it, and the frame the motion starts again on is not played."""
    frames = [f'{BACK}<g transform="rotate({a} 50 50)"><path d="M40 40H60V80H40Z" fill="#f00"/></g>' for a in (0, 10, 20, 10, 0)]
    (g,), made = groups(frames)
    tr = g["it"][-1]
    assert (made["op"], made["fr"], made["w"], made["h"]) == (4, 30, 545, 763)
    assert box(g) == [40, 40, 60, 80]
    assert [k["s"][0] for k in tr["r"]["k"]] == [0, 20, 0] and tr["s"]["a"] == 0
    assert g["it"][1]["c"]["k"] == [1, 0, 0, 1]


def test_clips_masks_and_the_outline_filter_are_worked_out():
    clip = '<defs><clipPath id="c"><path d="M0 0H50V100H0Z"/></clipPath></defs><g clip-path="url(#c)"><path d="M40 40H60V80H40Z" fill="#123456"/></g>'
    (g,), _ = groups([clip] * 2)
    assert box(g) == [40, 40, 50, 80]
    mask = ('<defs><mask id="m"><path d="M0 0H100V100H0Z" fill="#fff"/><path d="M0 0H100V60H0Z" fill="#000"/></mask></defs>'
            '<g mask="url(#m)"><path d="M40 40H60V80H40Z"/></g>')
    (g,), _ = groups([mask] * 2)
    assert box(g) == [40, 60, 60, 80]
    # a mask fading in along a line: plain bands, each stronger than the one before it
    fade = ('<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="40" x2="0" y2="60"/><mask id="m">'
            '<path d="M0 0H100V100H0Z" fill="url(#g)"/></mask></defs><g mask="url(#m)"><path d="M40 30H60V80H40Z"/></g>')
    bands, _ = groups([fade] * 2)
    assert [box(g)[1::2] for g in bands[::-1]] == [[40, 44], [44, 48], [48, 52], [52, 56], [56, 80]]
    assert [g["it"][1]["o"]["k"] for g in bands[::-1]] == [10, 30, 50, 70, 90]


def test_an_outline_skia_gives_up_on_is_worked_out_turned():
    """What setup054's skin mask leaves in a squat: its outline 1.6 wide could not be simplified as it lies."""
    d = ("M94.65705871582031 144.52560424804688L95.27400207519531 144.52503967285156L95.27400207519531 140.7260284423828"
         "L104.57099914550781 140.7260284423828L104.57099914550781 144.52503967285156L105.10851287841797 144.52503967285156"
         "L104.69347381591797 142.94024658203125L104.76961517333984 142.92355346679688L104.77059173583984 142.928466796875"
         "C109.01461029052734 142.08309936523438 113.26844787597656 143.84202575683594 115.36222076416016 147.30682373046875"
         "L116.86053466796875 151.30337524414062L116.85044860839844 151.39012145996094L116.70967864990234 151.03057861328125"
         "L116.7159194946289 150.9689483642578L115.87506103515625 148.82199096679688C114.68880462646484 145.7994384765625 "
         "112.03478240966797 143.7518768310547 108.93677520751953 143.08856201171875L109.12725067138672 144.39700317382812"
         "L107.1259994506836 144.24000549316406C107.01799774169922 144.2310028076172 106.9219970703125 144.31100463867188 "
         "106.91100311279297 144.41900634765625C106.90779876708984 144.45437622070312 106.90453338623047 144.4897003173828 "
         "106.90119934082031 144.52499389648438L105.11799621582031 144.52499389648438C104.8219985961914 147.6199951171875 "
         "102.60600280761719 150.01300048828125 99.88400268554688 150.01300048828125C97.16818237304688 150.01300048828125 "
         "94.956298828125 147.62030029296875 94.65705871582031 144.52560424804688Z")
    p = v2.to_path(d, v2.IDENTITY)
    x0, y0, x1, y1 = p.bounds
    got = v2.stroked(p, 1.6).bounds
    assert got == pytest.approx((x0 - 0.8, y0 - 0.8, x1 + 0.8, y1 + 0.8), abs=0.1)


def test_every_shape_the_page_draws_with_is_read():
    """An ellipse a knee is clipped by was passed over in silence once, the knee's top gone; S a curve on from the last."""
    for d, size in (('<rect x="10" y="20" width="30" height="8" rx="4"/>', [10, 20, 40, 28]),
                    ('<circle cx="30" cy="30" r="5"/>', [25, 25, 35, 35]),
                    ('<ellipse cx="30" cy="30" rx="5" ry="2"/>', [25, 28, 35, 32]),
                    ('<path d="M10 20C10 10 20 10 20 20S30 30 30 20Z"/>', [10, 12.5, 30, 27.5])):
        (leaf,) = v2.Frame(d).leaves
        assert [round(x, 1) for x in leaf["p"].bounds] == size, d
    clip = ('<defs><clipPath id="c"><path d="M0 50H99V99H0Z"/><ellipse cx="50" cy="50" rx="10" ry="6"/></clipPath></defs>'
            '<g clip-path="url(#c)"><path d="M40 0H60V80H40Z"/></g>')
    (g,), _ = groups([clip] * 2)
    assert box(g) == [40, 44, 60, 80]


def test_a_group_fading_shows_nothing_of_what_lies_under_in_it():
    """Each player lays a group's opacity on its shapes one by one: an arm fading in showed the skin under its sleeve."""
    arm = '<path d="M0 0H20V9H0Z" fill="#f00"/><path d="M10 0H30V9H10Z" fill="#0f0"/>'
    (over, under), _ = groups([f'<g opacity="0.5">{arm}</g>'] * 2)
    assert box(under) == [0, 0, 10, 9] and box(over) == [10, 0, 30, 9]
    assert over["it"][1]["o"]["k"] == under["it"][1]["o"]["k"] == 50


def test_a_shape_seen_for_some_frames_is_shown_for_them_only():
    a = '<g id="a"><path d="M0 0H9V9H0Z"/></g>'
    b = '<g id="b"><path d="M20 0H29V9H20Z" fill="#fff"/></g>'
    (top, under), _ = groups([a, a + b, a, a])
    assert under["it"][-1]["o"] == {"a": 0, "k": 100}
    assert [(k["t"], k["s"]) for k in top["it"][-1]["o"]["k"]] == [(0, [0]), (1, [100]), (2, [0])]


def test_what_cannot_be_read_is_refused_in_korean():
    for bad in ("<path d='M0 0", '<!DOCTYPE x><path d="M0 0H9V9Z"/>', '<g transform="skewX(3)"><path d="M0 0H9V9Z"/></g>',
                '<g clip-path="url(#gone)"><path d="M0 0H9V9Z"/></g>', '<path d="m0 0h9v9z"/>', '<rect width="3" mask="url(#r)"/>',
                '<path d="M0 0H9V9Z" fill="var(--x)"/>'):
        with pytest.raises(ValueError, match="바꾸지 못했습니다"):
            v2.build([bad] * 2, "x")


def test_the_page_exports_the_motion_picked(server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    done = subprocess.run(["node", str(ROOT / "tests" / "viewer_rig_test_export.js"), f"{server.base}/rig_test/index.html"],
                          check=True, capture_output=True, text=True, cwd=ROOT)
    got = json.loads(done.stdout)
    out = got["out"]
    assert got["errors"] == [] and out["start"]["off"] and not out["picked"]["off"], got
    assert out["done"]["note"].startswith("저장함"), out
    data, file = sorted((tmp_path / "output").rglob("*.*"), key=lambda f: "_data" not in f.name)
    assert data.name == "v2_st_wave_data.json" and out["data"]["note"].startswith("저장함"), out
    told = json.loads(data.read_text())
    motion = told["motions"]["st_wave"]
    frames = motion["frames"]
    assert (told["format"], told["version"], motion["face"], len(frames)) == ("avatar-v2-body", 1, ["wave", 1], 61)
    assert len({tuple(f["s"]) for f in frames}) > 5 and frames[0]["s"] == frames[-1]["s"]  # (it moves, from its rest to its rest)
    assert len({tuple(f["at"][0]) for f in frames}) > 5 and all(f["back"] <= f["head"] <= len(f["s"]) for f in frames)
    assert max(i for f in frames for i in f["s"]) == len(told["shapes"]) - 1 and "skin" in [o["c"] for o in told["outlines"]]
    assert len(told["outlines"]) < len(told["shapes"]) / 3  # (most of its shapes are one moved)
    assert file.name == "v2_st_wave.json" and f"output/{file.parent.name}/v2_st_wave.json" in out["done"]["note"], out
    assert out["bones"] and not out["done"]["off"], out  # (the page as it was)
    made = json.loads(file.read_text())
    assert made["nm"] == "v2_st_wave" and "meta" not in made and made["op"] == 60 and lottie_compat.problems(made) == []
    import rlottie_python
    drawn = rlottie_python.LottieAnimation.from_data(file.read_text()).render_pillow_frame(frame_num=0)
    x0, y0, x1, y1 = drawn.getbbox()  # (an avatar standing on the canvas, no backdrop round it)
    assert 0 < x0 and x1 < 545 and 0 < y0 < 200 and 600 < y1 < 763, drawn.getbbox()


def test_only_the_studios_own_page_and_a_motions_frames_are_taken(server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    assert "/api/rig-test/export" in studio_server.MOTION_POSTS

    def send(body, kind="application/json"):
        return _raw(server, "POST", "/api/rig-test/export", json.dumps(body).encode(), {"Content-Type": kind})
    good = {"motion": "x", "frames": ['<path d="M0 0H9V9Z"/>'] * 2}
    for bad in ({**good, "motion": "../x"}, {**good, "frames": good["frames"][:1]}, {**good, "frames": [1, 2]},
                {**good, "frames": good["frames"] * 200}, {**good, "frames": ["<g>"] * 2}, []):
        code, said = send(bad)
        assert code == 400, said
    assert send(good, "text/plain")[0] == 415
    assert not (tmp_path / "output").exists()
    code, said = send(good)
    assert code == 200 and said["path"].endswith("/v2_x.json"), said


def test_an_eased_turn_with_a_bend_is_a_few_keys():
    """(straight keys alone, its turn in its points: a key every other frame, half of a file)"""
    import numpy as np
    frames, drawn = 31, []
    for t in range(frames):
        k = t / (frames - 1)
        k = k * k * (3 - 2 * k)
        at = lambda x, y: (100 + x * np.cos(k) - y * np.sin(k), 140 + x * np.sin(k) + y * np.cos(k))  # noqa: B023,E731
        points = [at(-30, -10), at(30, -10), at(30 + 8 * k, 12), at(-30, 10)]
        drawn.append(BACK + '<path fill="#123456" d="M' + "L".join(f"{x:.4f} {y:.4f}" for x, y in points) + 'Z"/>')
    (group,), _ = groups(drawn)
    tr = group["it"][-1]
    keys = [len(p["k"]) for p in [group["it"][0]["ks"], tr["r"], tr["p"]] if p["a"]]
    assert tr["r"]["a"] and max(keys) <= 10, keys  # (31 before; the middle goes round an arc, in a few straight ways)


def test_an_eased_key_keeps_every_frame_within_its_tolerance():
    import numpy as np
    t = np.linspace(0, 1, 41)
    x = np.stack([100 * t ** 3, -40 * t ** 3], 1)
    how = v2.eased(x, 0, 40, 0.5)
    assert how and how != (0, 0, 1, 1)
    assert v2.eased(np.stack([100 * np.sin(6 * t), t], 1), 0, 40, 0.5) is None


def test_a_union_lying_over_itself_is_put_right():
    """setup037's stripes: a clip came back with one stripe in it twice, and every cut of it was refused."""
    twice = v2.to_path("M0 0H30V30H0ZM5 5H15V7H5Z", v2.IDENTITY)
    assert abs(twice.area) == 920 and v2.area(twice) == 900
    got = v2.combine(twice, v2.to_path("M20 20H40V40H20Z", v2.IDENTITY), v2.PathOp.UNION)
    assert abs(got.area) == pytest.approx(1200, abs=0.5)


def test_a_motions_data_is_written_beside_the_lottie(server, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    path = "/api/rig-test/export-data"
    assert path in studio_server.MOTION_POSTS

    def send(body, kind="application/json"):
        return _raw(server, "POST", path, json.dumps(body).encode(), {"Content-Type": kind})
    one = [1, 0, 0, 1, 0, 0]
    mark = '<path data-v2="live:{}" d="M0 0H1V1Z"/>'.format
    frame = {"svg": mark("back") + '<path d="M0 0H9V9Z" fill="#F39F8D"/>' + mark("head") + '<path d="M0 0H5V9Z" fill="#fff"/>', "head": one, "face": one, "chest": one}
    told = lambda frames, **more: {"motion": "x", "data": {"xform": one, "motions": {"x": {"label": "x", "face": None, "frames": frames, **more}}}}  # noqa: E731
    good = told([frame, frame])
    for bad in ({**good, "motion": "../x"}, {**good, "data": {"frames": [frame] * 2}}, {**good, "data": []}, [], told([frame]), told([frame] * 999),
                told([frame, {**frame, "svg": "<path d='M0 0H9V9Z'/>"}]), told([frame, {**frame, "head": [1, 0]}]), told([frame] * 2, face=["wave", -1]),
                told([frame, {**frame, "svg": mark("head") + mark("back")}])):
        code, said = send(bad)
        assert code == 400, said
    assert send(good, "text/plain")[0] == 415 and not (tmp_path / "output").exists()
    code, said = send(good)
    assert code == 200 and said["path"].endswith("/v2_x_data.json"), said
    made = json.loads(next((tmp_path / "output").rglob("v2_x_data.json")).read_text())
    assert [(f["s"], f["back"], f["head"]) for f in made["motions"]["x"]["frames"]] == [([0, 1], 0, 1)] * 2
    assert [made["outlines"][s[0]]["c"] for s in made["shapes"]] == ["skin", [1, 1, 1]]  # (each shape once; the hand in front of the head after it)


def test_a_shape_moved_or_turned_is_written_once_and_lies_where_it_was_drawn():
    import math
    import random

    import parts_v2_body
    rnd = random.Random(1)
    first = [[round(rnd.uniform(0, 90), 2) for _ in range(6 * n)] for n in (5, 3)]
    def turned(deg, x, y):
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        return [[round(v, 2) for a, b in zip(q[::2], q[1::2]) for v in (c * a - s * b + x, s * a + c * b + y)] for q in first]
    drawn = [first, turned(20, 7, -30), turned(-65, 100, 4), [[v + (k == 8) for k, v in enumerate(q)] for q in first]]  # (the last: a corner off)
    told = parts_v2_body.once({"shapes": [{"p": [[q, True] for q in p], "c": "skin", "o": 1, "w": None, "e": False} for p in drawn]})
    assert [s[0] for s in told["shapes"]] == [0, 0, 0, 1] and len(told["outlines"]) == 2
    for p, (outline, a, b, c, d, x, y) in zip(drawn, told["shapes"]):
        for q, (sub, _) in zip(p, told["outlines"][outline]["p"]):  # (read as the engine reads it)
            at, got = [0, 0], []
            for k in range(0, len(sub), 6):
                at = [at[0] + sub[k], at[1] + sub[k + 1]]
                for u, v in (at, [at[0] + sub[k + 2], at[1] + sub[k + 3]], [at[0] + sub[k + 4], at[1] + sub[k + 5]]):
                    got += [(a * u + c * v) / 100 + x, (b * u + d * v) / 100 + y]
            assert max(abs(m - n) for m, n in zip(got, q)) <= parts_v2_body.NEAR + 1e-9
