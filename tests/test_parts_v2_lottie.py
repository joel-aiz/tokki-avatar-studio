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
    (file,) = (tmp_path / "output").rglob("*.*")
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
