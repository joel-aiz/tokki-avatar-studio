import copy

import lottie_compat


def path(n, closed=True):
    return {"v": [[i, i] for i in range(n)], "i": [[0, 0]] * n, "o": [[0, 0]] * n, "c": closed}


def lottie(*shapes, layer=None):
    """A bone and a shape layer parented to it, drawing the shapes as the studio's do."""
    group = {"ty": "gr", "nm": "g", "it": [*shapes, {"ty": "tr", "p": {"a": 0, "k": [0, 0]}, "a": {"a": 0, "k": [0, 0]},
                                                    "s": {"a": 0, "k": [100, 100]}, "r": {"a": 0, "k": 0},
                                                    "o": {"a": 0, "k": 100}}]}
    ks = {"o": {"a": 0, "k": 100}, "r": {"a": 1, "k": [{"t": 0, "s": [0]}, {"t": 30, "s": [5]}]},
          "p": {"a": 0, "k": [0, 0, 0]}, "a": {"a": 0, "k": [0, 0, 0]}, "s": {"a": 0, "k": [100, 100, 100]}}
    base = {"ddd": 0, "ip": 0, "op": 60, "st": 0, "sr": 1, "ao": 0, "bm": 0}
    return {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 545, "h": 763, "ddd": 0, "assets": [],
            "layers": [{**base, "ty": 4, "ind": 2, "nm": "part", "parent": 1, "ks": copy.deepcopy(ks), "shapes": [group],
                        **(layer or {})},
                       {**base, "ty": 3, "ind": 1, "nm": "bone", "ks": ks}]}


FILL = {"ty": "fl", "c": {"a": 0, "k": [1, 0.5, 0, 1]}, "o": {"a": 0, "k": 100}, "r": 1}
STROKE = {"ty": "st", "c": {"a": 0, "k": [0, 0, 0, 1]}, "o": {"a": 0, "k": 100}, "w": {"a": 0, "k": 2},
          "lc": 2, "lj": 2, "ml": 4}
MOVING = {"ty": "sh", "ks": {"a": 1, "k": [{"t": 0, "s": [path(4)]}, {"t": 30, "s": [path(4)]}]}}


def test_what_the_studio_draws_plays_alike_on_ios_and_android():
    assert lottie_compat.problems(lottie(MOVING, {"ty": "sh", "ks": {"a": 0, "k": path(3)}}, FILL, STROKE)) == []


def test_what_the_mobile_players_take_otherwise_is_named():
    def said(lot):
        return " ".join(lottie_compat.problems(lot))
    torn = {"ty": "sh", "ks": {"a": 1, "k": [{"t": 0, "s": [path(4)]}, {"t": 30, "s": [path(5)]}]}}
    assert "점 수나 닫힘" in said(lottie(torn, FILL))
    opened = {"ty": "sh", "ks": {"a": 1, "k": [{"t": 0, "s": [path(4)]}, {"t": 30, "s": [path(4, closed=False)]}]}}
    assert "점 수나 닫힘" in said(lottie(opened, FILL))
    assert "레이어 효과" in said(lottie(MOVING, FILL, layer={"ef": [{"ty": 5}]}))
    assert "마스크" in said(lottie(MOVING, FILL, layer={"masksProperties": [{"mode": "a"}]}))
    assert "혼합 모드" in said(lottie(MOVING, FILL, layer={"bm": 3}))
    assert "경로 병합" in said(lottie(MOVING, {"ty": "mm", "mm": 1}, FILL))
    assert "끝·이음" in said(lottie(MOVING, {k: v for k, v in STROKE.items() if k != "lc"}))
    assert "0~1" in said(lottie(MOVING, {**FILL, "c": {"a": 0, "k": [255, 128, 0]}}))
    expr = lottie(MOVING, FILL)
    expr["layers"][1]["ks"]["r"]["x"] = "wiggle(1, 5)"
    assert "표현식" in said(expr)
    uneven = lottie(MOVING, STROKE)
    uneven["layers"][0]["shapes"][0]["it"][-1]["s"]["k"] = [100, 50]
    assert "x·y 배율" in said(uneven)
    assert "x·y 배율" not in said(lottie(MOVING, FILL))  # (a fill under it is drawn alike)
    orphan = lottie(MOVING, FILL, layer={"parent": 9})
    assert "부모 레이어 9" in said(orphan)
    no_start = lottie(MOVING, FILL)
    del no_start["layers"][0]["st"]
    assert "st가 없습니다" in said(no_start)
