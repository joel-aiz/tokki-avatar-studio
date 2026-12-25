"""The combination check (tools/pose_rig_lab/combo_check.py): what it finds on a map, and the combinations once fixed."""
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
import combo_check as cc  # noqa: E402

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
RED, BLUE, WHITE, PINK, YELLOW = (255, 0, 0), (0, 0, 255), (255, 255, 255), (255, 0, 255), (255, 255, 0)


def figure(*rects):
    """A map of rectangles (paint, x0, y0, x1, y1; lab), the later over the earlier."""
    im = np.zeros((280 * cc.SCALE, 200 * cc.SCALE, 3), np.uint8)
    for paint, *box in rects:
        x0, y0, x1, y1 = (round(v * cc.SCALE) for v in box)
        cv2.rectangle(im, (x0, y0), (x1 - 1, y1 - 1), paint, -1)
    return im


def kinds(*rects):
    return [f["kind"] for f in cc.check(figure(*rects))]


def test_what_is_found_on_a_map():
    top, legs, shoe = (RED, 88, 135, 112, 180), (BLUE, 88, 180, 112, 226), (PINK, 86, 226, 114, 238)
    assert kinds(top, legs, shoe) == []  # (as they should meet: a shoe a little wider than the hem too)
    assert kinds(top, (BLUE, 88, 181, 112, 226), shoe) == ["waist_gap"]
    assert kinds(top, (BLUE, 88, 182.5, 112, 226), shoe) == ["waist_gap"]  # (wider than a sliver)
    assert kinds((RED, 88, 135, 112, 170), ((0, 255, 0), 88, 170, 112, 178), (BLUE, 88, 180, 112, 226), shoe) == ["waist_gap"]  # (a bare belly)
    assert kinds(top, legs, (PINK, 86, 226.75, 114, 238)) == ["shoe_gap"]
    assert kinds((RED, 88, 135, 113, 186), (BLUE, 88, 180, 112, 226), shoe) == ["top_out"]
    assert kinds(top, legs, (BLUE, 112, 174, 113, 180), shoe) == ["bottom_out"]
    belly = ((RED, 88, 135, 112, 170), ((0, 255, 0), 88, 170, 112, 180), legs, shoe)
    assert kinds(*belly) == [] and kinds(*belly, (BLUE, 100, 178, 101, 180)) == ["belly_out"]  # (a thorn on a bare belly)
    assert kinds(top, legs, (PINK, 112, 218, 113, 226), shoe) == ["shoe_out"]
    assert kinds(top, legs, (WHITE, 112, 190, 113, 200), shoe) == ["skin_out"]
    # a crumb off the rest of its garment is found shorter; an arm over the clothes cuts them into slivers: not read
    assert kinds(top, legs, shoe, (WHITE, 100, 180, 112, 226), (RED, 112, 190, 113, 191.5)) == ["top_out"]
    assert kinds((RED, 88, 135, 113, 186), (BLUE, 88, 180, 112, 226), (YELLOW, 113, 170, 118, 190), shoe) == []
    assert kinds(top, legs, shoe, (YELLOW, 99, 190, 101, 192)) == ["arm_out"]
    # a side in at once, on over and under it
    assert kinds(top, (BLUE, 87, 180, 113, 190), (BLUE, 88, 190, 112, 226), shoe) == ["side_step"] * 2
    assert kinds(top, (BLUE, 88, 180, 114, 226), ((0, 0, 0), 112, 178, 113, 184), shoe) == ["side_step"]  # (a notch down into it)
    # a clip's soft edge between two paints is no backdrop between them
    im = figure(top, legs, shoe)
    im[180 * cc.SCALE, 88 * cc.SCALE:112 * cc.SCALE] = (127, 0, 127)
    assert cc.check(im) == []


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_combinations_once_fixed_stay_right():
    """The ones the page's rules were made on (docs/parts-v2.md 조합 점검), in every pose."""
    tops, bottoms, shoes = cc.items()
    assert len(tops) == 37 and len(bottoms) == 34 and len(shoes) == 26 and cc.SAMPLE_SHOES in shoes
    wear = {"top/top009": ["010", "018", "020"], "top/top011": ["008", "029", "033"], "top/top028": ["013", "017"], "top/top016": ["020"], "top/top002": ["013", "016", "021"], "top/top034": ["001", "011", "019", "020", "027"], "top/top008": ["021"], "top/top014": ["013"],
            "top/top023": ["017"], "top/top033": ["003", "008", "013", "017"], "top/top019": ["001", "016", "028", "030"], "shoes/shoes003": ["005", "006", "011"]}
    with ThreadPoolExecutor(4) as pool:
        found = dict(zip(wear, pool.map(lambda i: cc.check_item(i, [f"bottom/bottom{b}" for b in wear[i]]), wear)))
    assert {i: f for i, f in found.items() if f} == {}


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_trousers_bend_whole_as_a_knee_goes_up_and_out():
    """No knee laid over the thigh on the way (its cap): the stripes broke there and the side stepped, which no map shows."""
    way, up = ["동작 이어 보기@24", "동작 이어 보기@58"], "동작 이어 보기@30"
    drawn = cc.drawn("top/top001", {(b, p) for b in ("bottom/bottom024", "bottom/bottom002") for p in [*way, up]})
    assert {k for k, svg in drawn.items() if "v2-cap-calf" in svg} == {(b, up) for b, _ in drawn}


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_a_boot_as_high_as_the_hem_lies_over_the_trousers():
    """Under them, only its end stood out beside the bent leg."""
    assert cc.check_item("shoes/shoes003", ["bottom/bottom015"], poses=["제자리 걷기@12"]) == []


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_no_notch_under_the_corner_of_a_sloping_hem():
    """The hip's cut beside a hem read the side's top for a height below its end: a notch 3px in, open to the side."""
    assert cc.check_item("top/top011", ["bottom/bottom013"], poses=["춤 이어 추기@90"]) == []


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_a_one_piece_outfit_is_worn_whole():
    """Each in the page's list, worn with its own bottom and its own shoes: both its waist and its ankles are read."""
    setups = cc.setup_items()
    assert "setup/setup045" in setups and len(setups) == len(set(setups)) and not set(setups) & set(sum(cc.items(), []))
    (svg,) = cc.drawn("setup/setup045", {("bottom/setup045", "베이직")}).values()
    (sample,) = cc.drawn("top/top001", {("", "베이직")}).values()
    assert svg != sample
    assert cc.check_item("setup/setup045", ["bottom/setup045"], poses=["베이직"]) == []
    assert cc.check_item("setup/setup029", ["bottom/setup029"], poses=["베이직"]) == []  # (its tiers' steps, as drawn)


def test_no_gap_by_a_round_belly_with_the_legs_folded(monkeypatch):
    """양반다리 in an animal suit: its belly, a thigh and the ankle met short of each other, the backdrop between."""
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    for i in ("setup036", "setup040"):
        assert cc.check_item(f"setup/{i}", [f"bottom/{i}"], poses=["양반다리"]) == []


def test_no_step_down_a_side():
    """The hip's corner over a thigh gone in behind its lifted calf; a top cut level by the knee; a hip
    wider than its cut beside a hem."""
    poses = ["동작06", "동작 이어 보기@27", "동작 이어 보기@28", "동작 이어 보기@30"]
    for top, bottoms in {"top/top014": ["001", "013", "018", "022"], "top/top011": ["001"]}.items():
        found = cc.check_item(top, [f"bottom/bottom{b}" for b in bottoms], poses=poses)
        assert [f for f in found if f["kind"] == "side_step"] == [], top


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_a_map_drawn_the_same_is_read_once(tmp_path, monkeypatch):
    """The second look at a combination reads no map and finds the same; a page drawing it otherwise is read again."""
    monkeypatch.setenv("AVATAR_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("AVATAR_CHECK_CACHE", raising=False)
    read, check = [], cc.check
    monkeypatch.setattr(cc, "check", lambda im: read.append(1) or [*check(im), {"kind": "waist_gap", "at": [1, 1], "length": 3.0, "thick": 1.0}])
    look = lambda page: cc.check_item("top/top001", ["bottom/bottom001"], page, ["베이직", "동작01"])  # noqa: E731
    first = look(cc.PAGE)
    assert len(read) == 2 and len(first) == 2 and look(cc.PAGE) == first and len(read) == 2
    page, text = tmp_path / "page.html", cc.PAGE.read_text()
    page.write_text(text.replace("function rigSvg(", "function rigSvg(...a) { return rigSvg0(...a) + '<path d=\"M0 0H1V1Z\"/>'; }\nfunction rigSvg0(", 1))
    assert len(look(page)) == 2 and len(read) == 4


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("shoes", ["shoes/shoes002", "shoes/shoes010", "shoes/shoes014"])
def test_a_shoe_stands_under_its_hem(shoes, monkeypatch):
    """Under long trousers a shoe's middle is under the hem's, out with the leg's lean (010's wide hem, the dog's ears):
    in the same place under them all it looked in from the leg."""
    maps = []
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    monkeypatch.setattr(cc, "check", lambda im: maps.append(cc.labels(im)) or [])
    cc.check_item(shoes, ["bottom/bottom002", "bottom/bottom010"], poses=["대기"])
    mid = lambda m: (np.nonzero(m)[0].min() + np.nonzero(m)[0].max() + 1) / 2 / cc.SCALE  # noqa: E731
    for lab in maps:
        for side, out in ((slice(0, 400), -1), (slice(400, 800), 1)):
            hem = lab[:, side] == cc.BOTTOM
            low = np.nonzero(hem.any(axis=1))[0].max() - cc.SCALE  # (over its round corners)
            lean = out * (mid((lab[:, side] == cc.SHOE).any(axis=0)) - mid(hem[low]))
            assert 0.4 < lean < 1.3, (shoes, side, lean)


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_dogs_face_lies_over_long_trousers(monkeypatch):
    """shoes014's face over the hem of long trousers, whole (another shoe is cut at the hem)."""
    maps = {}
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    monkeypatch.setattr(cc, "check", lambda im: tops.append(np.nonzero((cc.labels(im) == cc.SHOE).any(axis=1))[0].min()) or [])
    for shoes in ("shoes/shoes014", "shoes/shoes016"):
        tops = maps[shoes] = []
        cc.check_item(shoes, ["bottom/bottom002", "bottom/bottom010"], poses=["대기"])
    assert len(maps["shoes/shoes014"]) == 2
    assert all(d < s - cc.SCALE for d, s in zip(maps["shoes/shoes014"], maps["shoes/shoes016"])), maps


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_shoes_folded_in_front_lie_over_the_pelvis(tmp_path, monkeypatch):
    """양반다리 folded further (thighs 75, knees 160): the shoes whole in front of the trousers, the pelvis covered their tops."""
    page = tmp_path / "page.html"
    html = cc.PAGE.read_text()
    pose = "{ thighL: 65, calfL: -135, thighR: -65, calfR: 135,"
    assert html.count(pose) == 1
    page.write_text(html.replace(pose, "{ thighL: 75, calfL: -160, thighR: -75, calfR: 160,"))
    seen = []
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    monkeypatch.setattr(cc, "check", lambda im: seen.append((cc.labels(im) == cc.SHOE).sum() / cc.SCALE ** 2) or [])
    cc.check_item("shoes/shoes010", ["bottom/bottom001", "bottom/bottom010"], page, ["양반다리"])
    assert len(seen) == 2 and min(seen) > 300, seen  # (the pelvis over them: 295 and 269)


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("top", ["top/top001", "top/top013", "top/top029"])
def test_an_arm_by_the_body_comes_over_it_without_a_step(top, tmp_path, monkeypatch):
    """양반다리 with the hands together in front: the body narrows down to the elbows evenly, its edge does not jump where
    the arm comes over it (the forearm alone in front: 6 at the elbow)."""
    page = tmp_path / "page.html"
    html = cc.PAGE.read_text()
    pose = "upperL: -48, foreL: -14, upperR: 48, foreR: 14 }"
    assert html.count(pose) == 1
    page.write_text(html.replace(pose, "upperL: -85, foreL: -20, upperR: 85, foreR: 20 }"))
    maps = []
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    monkeypatch.setattr(cc, "check", lambda im: maps.append(cc.labels(im)) or [])
    cc.check_item(top, ["bottom/bottom010"], page, ["양반다리"])
    body = maps[0] == cc.TOP
    rows = np.nonzero(body.any(axis=1))[0]
    rows = rows[rows > (160 + 24 - cc.FROM) * cc.SCALE]  # (below the armpit, as the pose sits down)
    left = np.array([np.nonzero(body[y])[0].min() for y in rows]) / cc.SCALE
    assert len(rows) > 10 * cc.SCALE and np.abs(left[2:] - left[:-2]).max() < 1.5, (top, np.abs(left[2:] - left[:-2]).max())


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_a_forearms_line_in_front_is_thin_and_off_its_own_sleeve():
    """팔짱: the forearm's line goes over the body, not on past the fold into its own upper arm, where it turned at its end;
    folded far up (동작03) it shows there. As thick as the body's side line."""
    poses = cc.drawn("top/top013", {("bottom/bottom002", "팔짱"), ("bottom/bottom002", "동작03")})
    folded, up = poses["bottom/bottom002", "팔짱"], poses["bottom/bottom002", "동작03"]
    assert "v2-over-foreL-" in folded and "-own" not in folded and "-own" in up
    import parts_v2
    assert f"BEHIND_LINE_WIDTH = {parts_v2.FRONT_LINE_WIDTH}" in cc.PAGE.read_text()


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("setup", ["setup005", "setup006", "setup044"])
def test_no_hip_stands_out_beside_a_long_jacket(setup):
    """The trousers' hip, wider than the jacket hanging far over it, is cut beside it up to the waist, not only 6 over the hem."""
    assert cc.check_item(f"setup/{setup}", [f"bottom/{setup}"], poses=["베이직", "동작01", "팔짱", "축하 · 만세@17"]) == []


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_a_coat_over_trousers_keeps_its_hem_as_the_legs_part():
    """setup044's legs turn 10 degrees at most (item_rules.json): further, the coat's hem was cut in steps beside them."""
    assert cc.check_item("setup/setup044", ["bottom/setup044"], poses=["동작03", "춤 이어 추기@24", "동작 이어 보기@56", "사이드 런지@40"]) == []


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
@pytest.mark.parametrize("top", ["top/top011", "top/top013", "top/top034"])
def test_a_tops_side_runs_straight_down_to_a_lifted_knee(top, monkeypatch):
    """동작01: the side over the lifted knee goes in behind it from the armpit; turned in just over it, it bent there
    (0.42 to 0.52 off a straight line, now 0.14) as if pulled up."""
    maps = []
    monkeypatch.setenv("AVATAR_CHECK_CACHE", "off")
    monkeypatch.setattr(cc, "check", lambda im: maps.append(cc.labels(im)) or [])
    cc.check_item(top, ["bottom/bottom024"], poses=["동작01"])
    ys = np.arange(int((160 - cc.FROM) * cc.SCALE), int((171 - cc.FROM) * cc.SCALE))
    side = np.array([np.nonzero(maps[0][y] == cc.TOP)[0].max() for y in ys]) / cc.SCALE
    off = np.abs(side - np.polyval(np.polyfit(ys, side, 1), ys)).max()
    assert off < 0.25, (top, off)
