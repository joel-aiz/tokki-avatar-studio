"""tools/check_all.py and the studio's 점검 tab: runs kept, issues new or not against the last run, dismissible."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import catalog_rig

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_all  # noqa: E402

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
SEL = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(check_all, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(check_all, "KEPT", tmp_path / "kept")
    monkeypatch.setattr(check_all, "BASE", tmp_path / "base")
    monkeypatch.setattr(check_all, "IGNORES", tmp_path / "ignores.json")
    monkeypatch.setattr(check_all, "FIXED", tmp_path / "fixed.json")
    monkeypatch.setattr(check_all, "CHECKLIST", tmp_path / "checklist.md")  # (never the repo's docs)
    return tmp_path


def make_run(run_id, issues, groups=("motions",)):
    run = check_all.Run(list(groups), quick=False)
    run.id, run.dir = run_id, check_all.RUNS / run_id
    run.summary["id"] = run_id
    (run.dir / "images").mkdir(parents=True, exist_ok=True)
    for g in groups:
        run.summary["groups"][g] = {"checked": 1, "seconds": 0}
    for issue in issues:
        run.add(dict(issue))
    return run.finish()


def issue(frame, kind="pop", motion="wave", sel=SEL):
    return {"group": "motions", "target": "인상1 · 반팔", "kind": kind, "mode": "motion", "selection": sel,
            "motion": motion, "frame": frame, "message": "..."}


def test_an_issue_is_new_only_the_first_run_it_shows_and_dismissed_ones_stay_hidden(runs):
    first = make_run("20260101-000000", [issue(20)])
    assert [i["new"] for i in first["issues"]] == [False]  # no run before it: nothing to compare with
    second = make_run("20260102-000000", [issue(21), issue(40, "jump")])  # (21: the same one, moved a frame)
    assert [(i["frame"], i["new"]) for i in second["issues"]] == [(21, False), (40, True)]
    assert second["groups"]["motions"]["issues"] == 2 and second["groups"]["motions"]["new"] == 1
    check_all.save_ignores({second["issues"][1]["id"]: {"note": "", "at": 0}})
    third = make_run("20260103-000000", [issue(21), issue(40, "jump")])
    assert [i["ignored"] for i in third["issues"]] == [False, True] and third["groups"]["motions"]["issues"] == 1


def test_a_case_hidden_or_fixed_before_is_marked_when_it_comes_back_and_listed_in_the_checklist(runs):
    """Hidden in a run: hidden there only; the same case (any frame) in a later run is open again, marked hidden
    before with why. A case once fixed (check_fixed.json) coming back is marked too. Both in the checklist."""
    first = make_run("20260101-000000", [issue(20), issue(40, "jump")])
    pop = first["issues"][0]
    check_all.save_ignores({pop["id"]: {"note": "그림이 원래 그렇다", "at": 1, "run": "20260101-000000",
                                        "case": check_all.case_of(pop), "message": "..."}})
    check_all.FIXED.write_text(json.dumps({"fixed": [{"date": "2026-01-01", "cases": [check_all.case_of(issue(0, "jump"))],
                                                      "what": "급변", "cause": "원인", "fix": "고친 곳", "guard": "규칙"}]}))
    assert check_all.mark([dict(pop)], "20260101-000000")[0]["ignored"]  # (in the run it was hidden in)
    second = make_run("20260102-000000", [issue(33), issue(47, "jump")])  # (frames moved)
    hidden, jump = second["issues"]
    assert not hidden["ignored"] and hidden["hiddenBefore"] == {"at": 1, "note": "그림이 원래 그렇다"}
    assert jump["fixedBefore"]["fix"] == "고친 곳" and second["groups"]["motions"]["issues"] == 2  # both open
    text = check_all.CHECKLIST.read_text()
    assert "그림이 원래 그렇다" in text and "고친 곳" in text and "인상1 · 반팔" in text


def test_the_same_problem_on_other_targets_is_listed_once(runs):
    """A mouth trembling on a line shows on every face acting it, an arm copy covering a pocket on every color of the
    outfit: one issue, the other targets under it. Hidden once, the case of each target is hidden; new only when
    none of its targets had it."""
    def acting(face, frame=1594, message="입을 1초에 5.3번 여닫습니다"):
        return {"group": "acting", "target": f"{face} · 전체 감정 보기", "kind": "mouth", "mode": "acting",
                "selection": SEL, "sample": "all", "t": frame / 30, "frame": frame, "message": message}

    def arm(item, px, cells, side="R"):
        return {"group": "arm", "target": f"setup/{item}", "kind": "arm", "mode": "motion", "motion": "think", "frame": 1,
                "selection": SEL, "message": f"{px}px", "where": {"side": side, "cells": cells}}
    pocket = [[74, 105], [74, 106], [74, 107]]
    found = [acting("인상2"), acting("인상1"), acting("인상1", 1599, "입이 떨립니다"), acting("인상2", 1599, "입이 떨립니다"),
             arm("setup022", 69, pocket + [[80, 120], [80, 121]]), arm("setup021", 34, pocket),
             arm("setup030", 50, [[60, 90], [60, 91]]), arm("setup031", 40, pocket, side="L")]
    first = make_run("20260101-000000", found, groups=("arm", "acting"))
    assert [(i["target"], [a["target"] for a in i.get("also", [])]) for i in first["issues"]] == [
        ("인상1 · 전체 감정 보기", ["인상2 · 전체 감정 보기"]), ("인상1 · 전체 감정 보기", ["인상2 · 전체 감정 보기"]),
        ("setup/setup021", ["setup/setup022"]), ("setup/setup030", []), ("setup/setup031", [])]
    assert first["groups"]["acting"]["issues"] == 2 and first["groups"]["arm"]["issues"] == 3
    assert check_all.fold(first["issues"]) == first["issues"]  # (folded already: as it is)
    # the first target fixed: the others still have it, so it is not new; one more target is not a new problem either
    second = make_run("20260102-000000", [acting("인상2"), acting("인상3"), arm("setup022", 69, pocket)], groups=("arm", "acting"))
    assert [(i["target"], i["new"]) for i in second["issues"]] == [("인상2 · 전체 감정 보기", False), ("setup/setup022", False)]
    # hidden with the cases of all its targets: back on another of them, it is marked hidden before
    one = first["issues"][2]
    check_all.save_ignores({one["id"]: {"note": "주머니", "at": 1, "run": "20260101-000000", "case": check_all.case_of(one),
                                        "cases": [check_all.case_of(m) for m in check_all.members(one)]}})
    third = make_run("20260103-000000", [arm("setup022", 69, pocket)], groups=("arm",))
    assert third["issues"][0]["hiddenBefore"] == {"at": 1, "note": "주머니"}


def test_a_run_still_going_shows_its_groups_but_is_no_last_run(runs):
    """A run is saved after each group (the tab shows them as they finish); one not finished (still going, or
    stopped) is not what the next run compares with."""
    make_run("20260101-000000", [issue(20)])
    going = check_all.Run(["motions", "acting"], quick=False)
    going.id, going.dir = "20260102-000000", check_all.RUNS / "20260102-000000"
    going.summary["id"] = going.id
    (going.dir / "images").mkdir(parents=True, exist_ok=True)
    going.summary["groups"]["motions"] = {"checked": 1, "seconds": 0}
    going.add(issue(60, "jump"))
    saved = going.save()
    assert saved["finished"] is None and saved["groups"]["motions"]["issues"] == 1
    assert json.loads((going.dir / "summary.json").read_text())["finished"] is None
    third = make_run("20260103-000000", [issue(20), issue(60, "jump")])
    assert [i["new"] for i in third["issues"]] == [False, True]  # against the first (finished) run


def test_a_kept_run_is_a_copy_that_stays_when_the_runs_are_cleared(runs):
    """보관: the run's summary and pictures copied under a name; read from there once build/check_runs is gone;
    kept again: only named again; 보관 해제: the copy removed."""
    made = make_run("20260101-000000", [issue(20)])
    (check_all.RUNS / "20260101-000000" / "images" / "0.png").write_bytes(b"png")
    assert check_all.kept_info("20260101-000000") is None
    assert check_all.keep("20260101-000000", "  손 흔들기 고치기 전  ")["name"] == "손 흔들기 고치기 전"
    assert check_all.run_dir("20260101-000000") == check_all.RUNS / "20260101-000000"  # (the run itself, while there)
    shutil.rmtree(check_all.RUNS)
    folder = check_all.run_dir("20260101-000000")
    assert folder == check_all.KEPT / "20260101-000000" and (folder / "images" / "0.png").read_bytes() == b"png"
    assert json.loads((folder / "summary.json").read_text()) == made
    assert check_all.keep("20260101-000000", "다른 이름")["name"] == "다른 이름"  # (no run to copy: named again)
    assert check_all.kept_info("20260101-000000")["name"] == "다른 이름"
    with pytest.raises(ValueError):
        check_all.keep("20260102-000000")
    check_all.unkeep("20260101-000000")
    assert check_all.run_dir("20260101-000000") is None and check_all.kept_info("20260101-000000") is None
    with pytest.raises(ValueError):
        check_all.unkeep("20260101-000000")
    make_run("20260103-000000", [issue(20)]), make_run("20260104-000000", [])
    check_all.keep("20260103-000000", "하나"), check_all.keep("20260104-000000", "둘")
    assert check_all.unkeep_all() == 2 and not list(check_all.KEPT.glob("*/summary.json"))
    assert check_all.run_dir("20260103-000000") == check_all.RUNS / "20260103-000000"  # (the runs themselves stay)


def test_the_combinations_are_real_and_each_face_acts(catalog):
    combos = check_all.combos()
    assert len({c["id"] for c in combos}) == len(combos) >= 8
    for c in combos:
        assert all(catalog.item(slot, item) for slot, item in c["selection"].items()), c["id"]
    faces = {c["selection"]["faceexpression"][:17] for c in combos if c["id"] in check_all.ACTING_FACES}
    assert faces == {f"faceexpression00{k}" for k in range(1, 5)}
    assert any(c.get("quick") for c in combos) and check_all.combos(quick=True) != combos


def test_the_full_check_never_makes_or_checks_a_motion_designers_made(tmp_path, monkeypatch):
    """check_all makes the motions through catalog_rig.generate(items, None) = every motion of all_motions() and
    checks those the check store lists: the motions designers made on this Mac (user_motions) stay out of it."""
    import motion_edit
    import user_motions
    folder = tmp_path / "made"
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", folder)
    edit, _ = motion_edit.clean_edit({"frames": 30, "face_span": [4, 26], "keys": []}, None)
    user_motions.save("u_made", "만든 모션", "동작", motion_edit.build(edit, None, "u_made"), edit, "", None)
    listed = ("import json, sys; sys.path.insert(0, 'tools'); import check_all; {setup}; import catalog_rig; "
              "print(json.dumps([n for n in catalog_rig.store_info()['motions'] if n.startswith('u_')]))")
    env = {**os.environ, "AVATAR_USER_MOTIONS_DIR": str(folder), "AVATAR_CHECK_STORE": str(tmp_path / "store")}

    def motions_listed(setup):
        proc = subprocess.run([sys.executable, "-c", listed.format(setup=setup)], cwd=ROOT, env=env,
                              capture_output=True, text=True, check=True)
        return json.loads(proc.stdout)
    assert motions_listed("pass") == ["u_made"]  # (the studio's store has it)
    assert motions_listed("check_all.isolate_stores()") == []
    # main() sets the stores first, before any run is made
    monkeypatch.setattr(sys, "argv", ["check_all.py", "--groups", "parts"])
    monkeypatch.setattr(check_all, "isolate_stores", lambda: (_ for _ in ()).throw(RuntimeError("isolated")))
    with pytest.raises(RuntimeError, match="isolated"):
        check_all.main()


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_check_tab_lists_dismisses_and_opens(runs, catalog, tmp_path):
    """A run made beforehand: its issues listed as cards, one dismissed (to the ignores) and shown again, one opened
    in the motion tab stopped at its frame."""
    from test_viewer import run_server
    old = catalog_rig.RIGGED
    catalog_rig.RIGGED = tmp_path / "rigged"
    try:
        _, failures = catalog_rig.generate(catalog.selected_items(SEL), ["idle", "wave"], catalog=catalog)
        assert not failures
        make_run("20260101-000000", [issue(20)])
        make_run("20260102-000000", [issue(21), issue(40, "jump", sel={**SEL, "top": "top004"})])
        env = {"AVATAR_CHECK_RUNS": str(check_all.RUNS), "AVATAR_CHECK_KEPT": str(check_all.KEPT),
               "AVATAR_CHECK_IGNORES": str(check_all.IGNORES),
               "AVATAR_CHECK_FIXED": str(check_all.FIXED), "AVATAR_CHECKLIST": str(check_all.CHECKLIST)}
        for url in run_server(tmp_path / "rigged", env):
            out = subprocess.run(["node", str(ROOT / "tests" / "viewer_check_tab.js"), url], check=True,
                                 capture_output=True, text=True, cwd=ROOT, timeout=300).stdout
            shown = json.loads(out)
            break
    finally:
        catalog_rig.RIGGED = old
    assert shown["errors"] == [] and shown["listed"] == 2 and shown["fresh"] == 1 and "모션" in shown["summary"]
    assert shown["afterDismiss"] == 1 and shown["hidden"] == 1 and shown["back"] == 2
    assert shown["frame"] == "21"  # the first issue opened: wave stopped at its frame
    # 부위 · 의상 (several at once): 상의 of both; top003 alone its one; top003 and top004 both; 전체 back
    assert shown["picks"]["parts"][:1] == ["전체"] and "상의 2" in shown["picks"]["parts"], shown["picks"]
    assert shown["picks"]["outfits"] == ["전체", "top003 1", "top004 1"], shown["picks"]  # (상의 picked: its outfits only)
    assert shown["picks"]["top"] == 2 and shown["picks"]["one"] == 1 and shown["picks"]["two"] == 2 and shown["picks"]["all"] == 2, shown["picks"]
    assert json.loads(check_all.IGNORES.read_text()) == {}  # dismissed, then shown again
    # 기록: the latest shown first of the two; the older one picked shows its own issue, and is kept under a name
    assert shown["runs"] == 2 and shown["older"] == 1 and shown["keptButton"] == "보관 해제"
    assert any(re.fullmatch(r"\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d_전체점검_문제1", name) for name in shown["offered"])
    assert shown["keptOption"].startswith("★ 테스트용")
    # 전체삭제: the kept copy gone, the run itself still listed (no longer starred)
    assert "★" not in shown["cleared"] and shown["clearOff"] and not list(check_all.KEPT.glob("*/summary.json"))
    assert (check_all.RUNS / "20260101-000000" / "summary.json").exists()


def outline(item, pose, at, kind="kink"):
    return {"group": "outline", "target": item, "kind": kind, "mode": "pose", "pose": pose, "at": at,
            "message": "선이 7° 꺾임"}


def kept_picture(item, pose, kind="changed"):
    return {"group": "same", "target": item, "kind": kind, "mode": "pose", "pose": pose, "at": [100, 160], "message": "기준 그림과 다름"}


def now_picture(run_id, item, pose, data=b"now"):
    folder = check_all.RUNS / run_id / "now"
    folder.mkdir(exist_ok=True)
    (folder / check_all._picture_name(item, pose)).write_bytes(data)


def test_a_combination_problem_at_one_place_of_a_pose_is_listed_once_whatever_is_worn(runs):
    """The same sliver on many combinations is one problem (a rule of the page's draws them all); in another pose, of
    another kind or on the shoes, another. Every combination in it is a case of its own when it comes back."""
    def combo(item, bottom, pose, at, kind="top_out"):
        return {"group": "combo", "target": f"{item} · {bottom}", "items": [item, bottom], "kind": kind, "mode": "pose", "pose": pose, "at": at, "message": "x"}
    made = make_run("20260101-000000", [combo("top/top009", "bottom/bottom010", "베이직", [89, 180]), combo("top/top001", "bottom/bottom002", "베이직", [90, 182]),
                                        combo("top/top009", "bottom/bottom010", "동작01", [89, 180]), combo("top/top009", "bottom/bottom010", "베이직", [89, 180], "waist_gap"),
                                        combo("shoes/shoes003", "bottom/bottom005", "베이직", [89, 180])], groups=("combo",))
    assert [(i["target"], len(i.get("also", []))) for i in made["issues"] if i["pose"] == "베이직" and i["kind"] == "top_out"] == [
        ("top/top001 · bottom/bottom002", 1), ("shoes/shoes003 · bottom/bottom005", 0)]
    assert made["groups"]["combo"]["issues"] == 4
    assert check_all.case_of(made["issues"][0]) == "combo|top/top001 · bottom/bottom002|베이직|top_out"


def test_pictures_are_kept_as_right_only_when_asked_an_outfit_at_a_time_or_all(runs):
    """An outfit's changed poses are one issue; 기준으로 저장 keeps all of them and closes it in that run, the others
    left; with no issue named, every open one. Nothing left to keep, or no such run: refused."""
    made = make_run("20260101-000000", [kept_picture("top/top018", "대기"), kept_picture("top/top018", "뒷짐"),
                                        kept_picture("top/top013", "대기", "nobase")], groups=("same",))
    for item, pose in (("top/top018", "대기"), ("top/top018", "뒷짐"), ("top/top013", "대기")):
        now_picture("20260101-000000", item, pose)
    assert len(made["issues"]) == 2 and not check_all.BASE.exists()
    issue = next(i for i in made["issues"] if i["target"] == "top/top018")
    assert check_all.approve("20260101-000000", issue["id"]) == 1
    assert sorted(p.name for p in check_all.BASE.iterdir()) == ["top-top018-대기.png", "top-top018-뒷짐.png"]
    saved = json.loads((check_all.RUNS / "20260101-000000" / "summary.json").read_text())
    assert [i["target"] for i in check_all.mark(saved["issues"], "20260101-000000", {}, []) if not i["ignored"]] == ["top/top013"]
    assert check_all.approve("20260101-000000") == 1 and len(list(check_all.BASE.iterdir())) == 3
    for bad in (("20260101-000000", None), ("20260101-000000", "없음"), ("20260109-000000", None)):
        with pytest.raises(ValueError):
            check_all.approve(*bad)


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_an_outfit_changed_from_its_kept_pictures_is_found_and_one_with_none_is_not_passed(runs, monkeypatch):
    """No kept pictures: listed. Kept: nothing. A thin line drawn on one pose's kept picture: that pose, at the line."""
    import cv2
    monkeypatch.setattr(check_all, "v2_outfits", lambda: ["top/top018"])
    monkeypatch.setattr(check_all, "v2_setups", list)

    def check(run_id):
        run = check_all.Run(["same"], quick=False)
        run.id, run.dir = run_id, check_all.RUNS / run_id
        run.summary["id"] = run_id
        (run.dir / "images").mkdir(parents=True)
        assert check_all.run_same(run, 1, lambda *a: None) == 1
        run.summary["groups"]["same"] = {"checked": 1, "seconds": 0}
        out = run.finish()
        assert out["failed"] == []
        return [m for i in out["issues"] for m in check_all.members(i)]
    first = check("20260101-000000")
    assert len(first) >= 10 and {i["kind"] for i in first} == {"nobase"}
    check_all.approve("20260101-000000")
    assert check("20260102-000000") == []
    path = check_all.BASE / "top-top018-대기.png"
    k, im = check_all.SAME_SCALE, cv2.imdecode(__import__("numpy").fromfile(path, "uint8"), 1)
    im[165 * k:172 * k, 95 * k:95 * k + 4] = 200
    path.write_bytes(cv2.imencode(".png", im)[1].tobytes())
    (found,) = check("20260103-000000")
    assert (found["pose"], found["kind"]) == ("대기", "changed") and abs(found["at"][0] - 95.2) < 0.5 and abs(found["at"][1] - 168.5) < 0.5


def test_each_parts_system_has_its_own_checks():
    """v1's groups are of the items the pipeline rigs; the outline (parts v2) is of the 리깅 테스트's v2 outfits
    alone, in its poses: a v1 item is never checked there."""
    assert set(check_all.PARTS) == set(check_all.GROUPS)
    assert [g for g, p in check_all.PARTS.items() if p == "v2"] == ["outline", "combo", "same"]
    assert [g for g, p in check_all.PARTS.items() if p == "common"] == ["motions", "acting"]
    assert list(check_all.GROUPS) == [g for row in ("common", "v1", "v2") for g, p in check_all.PARTS.items() if p == row]
    path = list(sys.path)
    outfits = check_all.v2_outfits()
    assert sys.path == path  # (pipeline/build.py is still the `build` the checklist reads its names from)
    assert outfits and all(o.split("/")[0] in ("top", "bottom") for o in outfits)
    assert set(check_all.QUICK_OUTLINE) <= set(outfits)
    setups = check_all.v2_setups()
    assert "setup/setup045" in setups and not set(setups) & set(outfits)
    assert all(check_all.ALL_KINDS[k] == v for v, k in check_all.OUTLINE_KINDS.items())


def test_an_outfits_outline_problem_at_one_place_in_many_poses_is_listed_once(runs):
    """The same kink of an outfit in other poses is one problem, the poses under it; another place, another kind or
    another outfit is another. A fix moving it a little is still the same one in the next run."""
    found = [outline("bottom/bottom001", "베이직", [80.5, 195.9]), outline("bottom/bottom001", "팔짱", [81.2, 196.4]),
             outline("bottom/bottom001", "베이직", [119.2, 195.9]), outline("bottom/bottom001", "동작01", [80.5, 195.9], "step"),
             outline("bottom/bottom002", "베이직", [80.5, 195.9])]
    first = make_run("20260101-000000", found, groups=("outline",))
    assert [(i["target"], i["pose"], [a["pose"] for a in i.get("also", [])]) for i in first["issues"]] == [
        ("bottom/bottom001", "베이직", ["팔짱"]), ("bottom/bottom001", "베이직", []), ("bottom/bottom001", "동작01", []),
        ("bottom/bottom002", "베이직", [])]
    assert first["groups"]["outline"]["issues"] == 4
    ids = {i["id"] for i in first["issues"]}
    assert len(ids) == 4 and all("|베이직|" in i or "|동작01|" in i for i in ids)
    second = make_run("20260102-000000", [outline("bottom/bottom001", "베이직", [80.9, 195.7])], groups=("outline",))
    assert second["issues"][0]["new"] is False
    assert check_all.case_of(second["issues"][0]) == "outline|bottom/bottom001|베이직|kink"


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_outline_check_runs_on_the_v2_outfits(runs):
    """The quick outline check: a v2 top and bottom in every 리깅 테스트 pose, each finding with its pose, place,
    words and a picture round it."""
    run = check_all.Run(["outline"], quick=True)
    checked = check_all.run_outline(run, True, 2, lambda *a: None)
    assert checked == len(check_all.QUICK_OUTLINE) and run.summary["failed"] == []
    found = run.summary["issues"]
    assert found, "bottom001's waist kinks (as drawn) are found"
    for i in found:
        assert i["target"] in check_all.QUICK_OUTLINE and i["kind"] in check_all.OUTLINE_KINDS.values()
        assert i["pose"] and len(i["at"]) == 2 and i["message"]
        assert (run.dir / i["image"]).read_bytes()[:4] == b"\x89PNG"


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_check_tab_shows_the_checks_of_each_parts_system_and_the_outlines_poses(runs, tmp_path):
    """The groups to check in a row for each parts system; an outline problem names its pose and the other poses
    with it, and has no 열기 (no combination to open)."""
    from test_viewer import run_server
    make_run("20260101-000000", [outline("bottom/bottom001", "베이직", [80.5, 195.9]),
                                 outline("bottom/bottom001", "팔짱", [81.2, 196.4]),
                                 kept_picture("top/top018", "대기")], groups=("outline", "same"))
    now_picture("20260101-000000", "top/top018", "대기")
    env = {"AVATAR_CHECK_BASE": str(check_all.BASE), "AVATAR_CHECK_RUNS": str(check_all.RUNS), "AVATAR_CHECK_KEPT": str(check_all.KEPT),
           "AVATAR_CHECK_IGNORES": str(check_all.IGNORES),
           "AVATAR_CHECK_FIXED": str(check_all.FIXED), "AVATAR_CHECKLIST": str(check_all.CHECKLIST)}
    for url in run_server(tmp_path / "rigged", env):
        out = subprocess.run(["node", str(ROOT / "tests" / "viewer_check_outline.js"), url], check=True,
                             capture_output=True, text=True, cwd=ROOT, timeout=300).stdout
        shown = json.loads(out)
        break
    assert shown["errors"] == []
    assert shown["rows"] == {"common": ["motions", "acting"], "v1": ["parts", "arm"], "v2": ["outline", "combo", "same"]}
    # 확인된 그림: no 숨기기 on its card, 기준으로 저장 keeps the picture and closes it
    assert shown["base"] == {"dismiss": False, "all": True, "left": 0}, shown["base"]
    assert (check_all.BASE / "top-top018-대기.png").read_bytes() == b"now"
    assert shown["cards"] == 2 and "외곽선" in shown["summary"]
    assert "꺾임" in shown["tags"] and shown["where"] == "리깅 테스트 · 베이직 포즈"
    assert "팔짱 포즈" in shown["also"] and not shown["open"]
