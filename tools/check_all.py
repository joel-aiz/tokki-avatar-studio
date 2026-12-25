"""The studio's 점검 tab: every check at once, kept as a run to look through and compare with the last.

usage: .venv/bin/python tools/check_all.py [--groups motions acting parts arm outline same] [--quick] [--workers 4] [--progress-json]
  -> build/check_runs/<run id>/summary.json (+ images/): the issues found, each marked new (not in the last run
     that checked its group) or ignored (catalog/check_ignores.json: dismissed in the studio as no problem), and
     against the checklist (mark): the same case hidden in an earlier run, or once fixed (catalog/check_fixed.json)
     The same problem found again on other targets is listed once (fold): the others under it ("also").
     A run picked in the 점검 tab (보관) is copied to check_kept/<run id>/ (keep), to load after build/ is cleared.
       .venv/bin/python tools/check_all.py --checklist   # docs/check-checklist.md from the two, nothing checked

groups (in the 점검 tab's rows: 공통, then 파츠 v1's, then 파츠 v2's)
  motions  (common) the representative combinations (catalog/check_combos.json) x every motion (pipeline/checks.py:
           flickers, jumps, not starting / ending at rest, the arm in front)
  acting   (common) the sample scripts (catalog/acting_samples.json) x a combination of each face (pipeline/checks.py:
           flickers, jumps, a trembling mouth)
  parts    (v1, 의상 영역) every outfit's regions (tools/outfit_check.py: slivers riding an arm, cut lines, outfits dragged or left
           by the arm and leg motions)
  arm      (v1) the arm drawn in front (tools/arm_front_check.py): the rest pose as its copies switch on, every item
  outline  (v2) the outfits worn as parts v2 x the 리깅 테스트 poses (tools/pose_rig_lab/outline_check.py: kinks,
           steps, gaps, specks and curves drawn as polygons in the outline, as a person tracing it with a pen finds
           them; and at rest a paint of the asset the outfit lost much of, 무늬 빠짐)
  combo    (v2, 조합) every top and every pair of shoes worn with every bottom in those poses, where the two meet, and
           every one-piece outfit worn whole
           (tools/pose_rig_lab/combo_check.py: the backdrop through the waist or over a shoe, slivers of a garment past the other)
  same     (v2, 확인된 그림) the same outfits (and the one-piece ones) and poses against the pictures of them looked at and kept (check_base/, git
           ignores it; approve): whatever changed since, in any way. One with none kept is listed too, never passed by itself
Each group is of a parts system (PARTS): v1's are of the items as the pipeline rigs them, v2's of the outfits converted
for the 리깅 테스트 (a v1 item is not checked in v2's poses); the common ones look at what any parts system draws (a
frame flickering, the face) and are run on v1's combinations till v2 is in the pipeline.
--quick: the items once fixed (arm: QUICK, parts: REGRESSIONS), the quick combinations, 3 scripts on one face, a top
and a bottom of v2, and three of its items with every bottom.
The motions and the acting are made in a store of their own (build/check_store, AVATAR_CHECK_STORE): made once,
then only what changed, and never the studio's.
"""
import argparse
import base64
import json
import math
import os
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "pipeline", ROOT / "tools"):  # (the workers import this file again: they need them too)
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import catalog_store  # noqa: E402

# env: a separate folder (tests); else the version in use keeps its own (a plain folder: where they were before)
RUNS = Path(os.environ.get("AVATAR_CHECK_RUNS") or catalog_store.work_path("check_runs", ROOT / "build" / "check_runs"))
KEPT = Path(os.environ.get("AVATAR_CHECK_KEPT")  # the runs picked to keep (the 점검 tab's 보관)
            or catalog_store.work_path("check_kept", ROOT / "check_kept"))
BASE = Path(os.environ.get("AVATAR_CHECK_BASE") or ROOT / "check_base")  # the v2 outfits' pictures kept as right (approve)
STORE = Path(os.environ.get("AVATAR_CHECK_STORE") or catalog_store.work_path("check_store", ROOT / "build" / "check_store"))
COMBOS = ROOT / "catalog" / "check_combos.json"
IGNORES = Path(os.environ.get("AVATAR_CHECK_IGNORES") or ROOT / "catalog" / "check_ignores.json")
FIXED = Path(os.environ.get("AVATAR_CHECK_FIXED") or ROOT / "catalog" / "check_fixed.json")  # written as they are fixed
CHECKLIST = Path(os.environ.get("AVATAR_CHECKLIST") or ROOT / "docs" / "check-checklist.md")  # made from the two
SAMPLES = ROOT / "catalog" / "acting_samples.json"
GROUPS = {"motions": "모션", "acting": "액팅", "parts": "의상 영역", "arm": "몸 앞 팔", "outline": "외곽선", "combo": "조합", "same": "확인된 그림"}  # (run in this order)
PARTS = {"motions": "common", "acting": "common", "parts": "v1", "arm": "v1", "outline": "v2", "combo": "v2", "same": "v2"}  # each group's row
OUTLINE_KINDS = {"꺾임": "kink", "턱": "step", "틈": "gap", "조각": "speck", "각진 곡선": "facet", "끊김": "apart", "맨살 선": "seam", "안쪽 꺾임": "inner", "무늬 빠짐": "lost", "피부 비침": "skin", "맨다리 틈": "legslit"}  # (outline_check's)
ALL_KINDS = {"pop": "깜빡임", "jump": "급변", "rest": "시작·끝 자세", "arm": "몸 앞 팔", "mouth": "입 떨림",
             "parts": "의상 영역", "waist_gap": "허리 틈", "shoe_gap": "신발 틈", "top_out": "상의 조각", "bottom_out": "하의 조각", "shoe_out": "신발 조각", "skin_out": "살 조각", "belly_out": "배 위 하의", "arm_out": "팔 비침", "side_step": "옆선 턱",
             "changed": "기준과 다름", "nobase": "기준 없음", **{k: v for v, k in OUTLINE_KINDS.items()}}  # (as the 점검 tab names them)
QUICK_PARTS = ["top/top005", "top/top011", "top/top013", "top/top021", "top/top025", "top/top029", "top/top034",
               "setup/setup011", "setup/setup018", "setup/setup019", "setup/setup033"]
CHECKED_SAMPLE = "all"  # the full check's acting: 전체 감정 보기, every emotion tag in one script
QUICK_SCRIPTS = 3  # the quick check's: the first short samples (전체 감정 보기 alone takes a quarter of an hour)
ACTING_FACES = ("basic", "coat", "varsity", "sailor")  # a combination of each face (인상 1-4)
PART_LABELS = {"drag": "팔 모션에서 어긋난 픽셀", "poke": "다리 벌릴 때 옷 밖으로 나온 다리", "arm_sliver": "팔에 딸려 가는 가는 조각",
               "left_sliver": "몸통에 남는 가는 조각", "cut_line": "길이 방향으로 잘린 선", "arm_hem": "팔을 따라가는 하의·손 아래 조각",
               "skirt_move": "움직이는 치마 허리·가운데"}
SAME_PLACE = 0.6  # the arm in front: two items' changes are one problem when this share of the smaller is in the other
OUTLINE_SAME = 2.0  # lab units (the asset's 200 x 280): an outfit's finding this near another pose's is the same one
OUTLINE_CELL = 2.0  # lab: where an outline finding is, in cells this big (a fix may move it a little)
OUTLINE_SHOT = 10.0  # lab each way of a finding: its picture
QUICK_OUTLINE = ["top/top001", "bottom/bottom001"]
QUICK_COMBO = ["top/top009", "top/top028", "shoes/shoes003"]  # a wide top, a short one, a boot: what the rules were made on
COMBO_SAME = 5.0  # lab: a combination's finding this near another's in the same pose is the same one
SAME_SCALE = 8  # px per lab unit the kept pictures are drawn at
SAME_DIFF = 8  # how far (0-255, any channel) a pixel changed is (a line 15% black on dark cloth: 11)
SAME_THIN = 2  # px: a change thinner than this (0.25 lab) is an edge's soft pixels, a shift nobody sees


def fingerprint(issue):
    """What makes an issue the same one in the next run (its frame in steps of 5, an outline's place in cells of
    OUTLINE_CELL: a fix may move it a little)."""
    frame, at = issue.get("frame"), issue.get("at")
    place = "" if frame is None else frame // 5
    if at is not None:
        place = f"{int(at[0] // OUTLINE_CELL)},{int(at[1] // OUTLINE_CELL)}"
    return "|".join(str(x) for x in (issue["group"], issue["target"], _motion(issue), issue["kind"], place))


def _motion(issue):
    """The motion an issue is in, or the pose (the outline's)."""
    return issue.get("motion") or issue.get("pose") or ""


def case_of(issue):
    """The case an issue is, whatever its frame: the same group, target, motion (or pose) and kind (a hidden or fixed
    case coming back is the same one even when a later change moved its frame)."""
    return "|".join(str(x) for x in (issue["group"], issue["target"], _motion(issue), issue["kind"]))


def _same(a, b):
    """Is b the problem a is, found on another target? A motion or an acting: the same motion (or script), frame and
    words (the face is the same under any outfit: a mouth trembling on a line shows on every combination acting it).
    The arm in front: the rest pose changing at the same place (items alike but for their colors: "where", the
    canvas cells changed by that arm's copies)."""
    if (a["group"], a["kind"]) != (b["group"], b["kind"]):
        return False
    if a["group"] in ("motions", "acting"):
        return all(a.get(k) == b.get(k) for k in ("motion", "sample", "frame", "message"))
    if a["group"] == "same":  # one outfit's, in all its poses: looked at and kept together
        return a["target"] == b["target"]
    if a["group"] == "combo":  # one place of a pose, whatever is worn: a rule of the page's draws them all
        return a["pose"] == b["pose"] and a["target"][:3] == b["target"][:3] and math.dist(a["at"], b["at"]) <= COMBO_SAME
    if a["group"] == "outline":  # one outfit's, at the same place in other poses
        return a["target"] == b["target"] and math.dist(a["at"], b["at"]) <= OUTLINE_SAME
    wa, wb = a.get("where"), b.get("where")
    if not wa or not wb or wa["side"] != wb["side"] or not wa["cells"] or not wb["cells"]:
        return False
    ca, cb = ({tuple(c) for c in w["cells"]} for w in (wa, wb))
    return len(ca & cb) >= SAME_PLACE * min(len(ca), len(cb))


def members(issue):
    """An issue and the ones folded under it."""
    return [issue, *issue.get("also", [])]


def fold(issues):
    """The issues with each problem once: the same one on other targets (_same) goes under the first by target
    ("also": the others as they were), where the first of them stood. Folded already: the same list."""
    groups = []
    for issue in (m for i in issues for m in members(i)):
        issue = {k: v for k, v in issue.items() if k != "also"}
        for group in groups:
            if _same(group[0], issue):
                group.append(issue)
                break
        else:
            groups.append([issue])
    out = []
    for group in groups:
        first, *rest = sorted(group, key=lambda i: (i["target"], i.get("frame") or 0))  # (the same one each run)
        if rest:
            first["also"] = rest
            if all("new" in m for m in group):
                first["new"] = all(m["new"] for m in group)
        out.append(first)
    return out


def tally(summary):
    """Each group's open issues and new ones counted, as its issues are now (folded, marked)."""
    for g, info in summary.get("groups", {}).items():
        mine = [i for i in summary["issues"] if i["group"] == g and not i.get("ignored")]
        info.update(issues=len(mine), new=sum(1 for i in mine if i.get("new")))
    return summary


def load_ignores():
    return json.loads(IGNORES.read_text()) if IGNORES.exists() else {}


def load_fixed():
    return json.loads(FIXED.read_text())["fixed"] if FIXED.exists() else []


def mark(issues, run_id, ignores=None, fixed=None):
    """Each issue against the checklist: "ignored" when hidden in this run (an entry of before the runs were
    recorded: in any), "hiddenBefore" {at, note} when the same case was hidden in an earlier run (shown again, with
    it: the studio lists it among the open ones), "fixedBefore" {date, what, fix} when it is a case once fixed."""
    ignores = load_ignores() if ignores is None else ignores
    fixed = load_fixed() if fixed is None else fixed
    hidden = {}
    for fid, entry in ignores.items():
        for case in entry.get("cases") or [entry.get("case") or fid.rsplit("|", 1)[0]]:
            hidden.setdefault(case, entry)
    fixed_cases = {case: f for f in fixed for case in f["cases"]}
    for issue in issues:
        entry = ignores.get(issue["id"])
        issue["ignored"] = bool(issue.get("approved")) or (bool(entry) and entry.get("run") in (None, run_id))
        cases = [case_of(m) for m in members(issue)]  # (one folded: any of its targets' cases)
        before = None if issue["ignored"] else next((hidden[c] for c in cases if c in hidden), None)
        issue["hiddenBefore"] = {"at": before["at"], "note": before.get("note", "")} if before else None
        was = next((fixed_cases[c] for c in cases if c in fixed_cases), None)
        issue["fixedBefore"] = {k: was[k] for k in ("date", "what", "fix")} if was else None
    return issues


def write_checklist():
    """docs/check-checklist.md: the cases once fixed (catalog/check_fixed.json) and the ones hidden as no problem
    (catalog/check_ignores.json), what to keep from coming back."""
    cell = lambda s: str(s or "").replace("|", "/").replace("\n", " ")  # noqa: E731
    try:
        from build import LABELS  # (kind, Korean label) per motion
    except Exception:  # noqa: BLE001 - the names are cosmetic
        LABELS = {}
    motion = lambda m: LABELS.get(m, ("", m))[1] if m else ""  # noqa: E731

    def case_text(case):  # "motions|인상3 · 원피스 · 바벨|thanks|jump" -> 모션 · 인상3 · 원피스 · 바벨 · 감사 · 급변
        group, target, name, kind = case.split("|")[:4]
        return " · ".join(x for x in (GROUPS.get(group, group), target, motion(name), ALL_KINDS.get(kind, kind)) if x)
    lines = ["# 점검 체크리스트", "",
             "점검 탭에서 나온 문제 중 고친 것과 문제 아님으로 숨긴 것. 다시 나오지 않게 주의할 항목이다.",
             "이 문서는 `tools/check_all.py --checklist`가 만든다(숨기기를 누를 때와 점검이 끝날 때도). 직접 고치지 않는다:",
             "고친 문제는 `catalog/check_fixed.json`에, 숨긴 것은 스튜디오 점검 탭의 **문제 아님 (숨기기)**로 남긴다.",
             "", "## 고친 문제", "",
             "같은 경우(묶음·대상·모션·문제 종류)가 다시 나오면 점검 결과 맨 위에 **전에 고친 문제가 다시 생김**으로 나온다.", "",
             "| 고친 날 | 경우 | 무엇이 | 원인 | 고친 곳 | 다시 안 생기게 |", "|---|---|---|---|---|---|"]
    for f in sorted(load_fixed(), key=lambda f: f["date"], reverse=True):
        cases = "<br>".join(cell(case_text(c)) for c in f["cases"])
        lines.append(f"| {f['date']} | {cases} | {cell(f['what'])} | {cell(f['cause'])} | {cell(f['fix'])} | {cell(f['guard'])} |")
    lines += ["", "## 문제 아님으로 숨긴 것", "",
              "같은 경우가 다시 나오면 점검 결과의 열린 문제 맨 아래에 **이전에 숨김**으로 나온다.", "",
              "| 숨긴 날 | 묶음 | 대상 | 모션 | 문제 | 내용 | 이유 |", "|---|---|---|---|---|---|---|"]
    rows = sorted(load_ignores().items(), key=lambda kv: kv[1].get("at", 0), reverse=True)
    for fid, e in rows:
        group, target, name, kind = (e.get("case") or fid.rsplit("|", 1)[0]).split("|")[:4]
        day = time.strftime("%Y-%m-%d", time.localtime(e.get("at", 0)))
        lines.append(f"| {day} | {cell(GROUPS.get(group, group))} | {cell(target)} | {cell(motion(name))} | "
                     f"{cell(ALL_KINDS.get(kind, kind))} | {cell(e.get('message'))} | {cell(e.get('note'))} |")
    CHECKLIST.parent.mkdir(parents=True, exist_ok=True)
    CHECKLIST.write_text("\n".join(lines) + "\n")


def save_ignores(ignores):
    IGNORES.parent.mkdir(parents=True, exist_ok=True)
    tmp = IGNORES.with_suffix(".tmp")
    tmp.write_text(json.dumps(ignores, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    tmp.replace(IGNORES)


def run_dir(run_id):
    """A run's folder: among the runs, else among the kept ones (None: in neither)."""
    for folder in (RUNS / run_id, KEPT / run_id):
        if (folder / "summary.json").exists():
            return folder
    return None


def kept_info(run_id):
    """{"name", "at"} of a run kept (None: not kept)."""
    path = KEPT / run_id / "kept.json"
    try:
        return json.loads(path.read_text()) if (KEPT / run_id / "summary.json").exists() else None
    except (OSError, ValueError):
        return {"name": "", "at": 0}


def keep(run_id, name=""):
    """A run copied to the kept ones (its summary and pictures as they are, with the name it is given in kept.json):
    there after build/ is cleared. One kept already: named again."""
    target = KEPT / run_id
    if not (target / "summary.json").exists():
        source = RUNS / run_id
        if not (source / "summary.json").exists():
            raise ValueError(f"no such run: {run_id}")
        tmp = KEPT / f".{run_id}.tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(source, tmp)
        shutil.rmtree(target, ignore_errors=True)
        tmp.replace(target)
    info = {"name": str(name or "").strip()[:60], "at": int(time.time())}
    (target / "kept.json").write_text(json.dumps(info, ensure_ascii=False) + "\n")
    return info


def unkeep(run_id):
    """A kept run's copy removed (the run itself stays while build/check_runs has it)."""
    if not (KEPT / run_id / "summary.json").exists():
        raise ValueError(f"not kept: {run_id}")
    shutil.rmtree(KEPT / run_id)


def unkeep_all():
    """Every kept run's copy removed (the 점검 tab's 전체삭제): how many."""
    kept = [p.parent for p in KEPT.glob("*/summary.json")]
    for folder in kept:
        shutil.rmtree(folder)
    return len(kept)


def combos(quick=False):
    return [c for c in json.loads(COMBOS.read_text())["combos"] if c.get("quick") or not quick]


def base_selection(slot, item):
    sel = {"faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"}
    if slot == "setup":
        sel.pop("top"), sel.pop("bottom")
    sel[slot] = item
    return sel


class Run:
    """A run being made: its folder, its issues, and its pictures written as files."""

    def __init__(self, groups, quick, items=None):  # items: only these v2 outfits
        self.id = time.strftime("%Y%m%d-%H%M%S")
        self.dir = RUNS / self.id
        (self.dir / "images").mkdir(parents=True, exist_ok=True)
        self.summary = {"id": self.id, "started": time.time(), "quick": quick, **({"items": items} if items else {}), "groups": {}, "issues": [], "failed": []}
        self.groups = groups

    def add(self, issue, image=None):
        """image: a PNG data URL or base64."""
        if image:
            name = f"images/{sum(len(members(i)) for i in self.summary['issues'])}.png"
            (self.dir / name).write_bytes(base64.b64decode(image.split(",", 1)[-1]))
            issue["image"] = name
        issue["id"] = fingerprint(issue)
        self.summary["issues"].append(issue)

    def save(self, final=False):
        """Fold the same problems into one, mark each issue new / ignored against the last finished run checking its
        group, and write the summary: after each group (the 점검 tab shows a run's groups as they finish), then once more when all are done."""
        last = {}
        for path in sorted(RUNS.glob("*/summary.json"), reverse=True):
            if path.parent.name == self.id:
                continue
            old = json.loads(path.read_text())
            if not old.get("finished") or old.get("items"):
                continue  # (a run still going, or stopped; or of a few outfits only: --items)
            for g in old.get("groups", {}):
                last.setdefault(g, {m["id"] for i in old["issues"] if i["group"] == g for m in members(i)})
        self.summary["issues"] = fold(self.summary["issues"])
        for issue in self.summary["issues"]:
            seen = last.get(issue["group"])  # (one folded is new when none of its targets had it)
            issue["new"] = seen is not None and not any(m["id"] in seen for m in members(issue))
        mark(self.summary["issues"], self.id)  # (ignored, hidden before, fixed before)
        tally(self.summary)
        self.summary["finished"] = time.time() if final else None
        tmp = self.dir / "summary.json.tmp"
        tmp.write_text(json.dumps(self.summary, ensure_ascii=False, indent=1))
        tmp.replace(self.dir / "summary.json")
        return self.summary

    def finish(self):
        summary = self.save(final=True)
        write_checklist()  # (the checklist kept as it is after each run)
        return summary


def run_parts(run, quick, workers, progress):
    sys.path.insert(0, str(ROOT / "tools"))
    import catalog_rig
    import outfit_check
    from catalog_model import Catalog
    catalog = Catalog()
    todo = [tuple(s.split("/")) for s in QUICK_PARTS] if quick else \
        [(slot, it["id"]) for slot in outfit_check.SLOTS for it in catalog.slots[slot]["items"]
         if catalog.item_layers(slot, it["id"])]
    head_box = catalog_rig.reference_head_box(catalog)
    done = 0
    with ProcessPoolExecutor(workers, initializer=outfit_check._init, initargs=(head_box,)) as pool:
        jobs = {pool.submit(outfit_check.check, slot, item): (slot, item) for slot, item in todo}
        for job in as_completed(jobs):
            slot, item = jobs[job]
            done += 1
            progress(done, len(todo), f"파츠 {slot}/{item}")
            try:
                row = job.result()
            except Exception as e:  # noqa: BLE001 - listed, the rest go on
                run.summary["failed"].append({"group": "parts", "target": f"{slot}/{item}", "error": str(e)[:300]})
                continue
            if row and row["over"]:
                what = ", ".join(f"{PART_LABELS.get(k, k)} {v}" for k, v in row["over"].items())
                run.add({"group": "parts", "target": f"{slot}/{item}", "kind": "parts", "mode": "motion",
                         "selection": base_selection(slot, item), "motion": "wave",
                         "message": f"{what} (왼쪽: 손 흔들기 0프레임의 조각, 가운데: 가장 어긋난 팔 프레임, 오른쪽: 다리 벌림)"},
                        row.get("png"))
    return len(todo)


def run_arm(run, quick, workers, progress):
    sys.path.insert(0, str(ROOT / "tools"))
    import arm_front_check as afc
    from catalog_model import Catalog
    catalog = Catalog()
    specs = afc.QUICK if quick else [f"{s}/{i['id']}" for s in afc.SLOTS for i in catalog.slots[s]["items"]]
    done = 0
    with ProcessPoolExecutor(workers, initializer=afc._worker_init) as pool:
        jobs = {pool.submit(afc.rest_check, spec): spec for spec in specs}
        for job in as_completed(jobs):
            spec = jobs[job]
            done += 1
            progress(done, len(specs), f"몸 앞 팔 {spec}")
            try:
                _, changed, picture, where = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "arm", "target": spec, "error": str(e)[:300]})
                continue
            if changed > afc.REST_LIMIT:
                slot, item = spec.split("/")
                run.add({"group": "arm", "target": spec, "kind": "arm", "mode": "motion", "motion": "think",
                         "frame": 1, "selection": afc.selection(slot, item), "where": where,
                         "message": f"몸 앞 팔을 켜면 쉬는 자세가 {changed}px 바뀝니다(생각 중에 손이 올라가기 시작할 때 깜빡임)"},
                        picture)
    return len(specs)


def _store():
    """The check store for the motions and the acting (AVATAR_RIGGED_DIR is set before catalog_rig is imported)."""
    import catalog_rig
    catalog_rig.WORK = STORE.parent / "check_items"
    return catalog_rig


def _check_worker():
    """A worker checking stored motions or acting: its own folder for the rigs it makes live (live_compose writes
    the items' scenes; two workers writing the same file raced)."""
    import tempfile
    import catalog_rig
    catalog_rig.WORK = Path(tempfile.mkdtemp(prefix="check_items_"))


def _motions_job(selection):
    import checks
    return checks.check_motions(selection)


def _acting_job(selection, script):
    import checks
    return checks.check_acting(selection, script)


def _make(combos_, motions, progress, what, workers=1):
    """Make the combinations' motions in the check store: every item of theirs once, in processes side by side (the
    manifest is written by this one alone: catalog_rig.generate)."""
    catalog_rig = _store()
    from catalog_model import Catalog
    catalog = Catalog()
    items = list(dict.fromkeys(i for combo in combos_ for i in catalog.selected_items(combo["selection"])))
    progress(0, len(items), f"{what} 조합 {len(combos_)}개: 만들기(바뀐 것만)")
    catalog_rig.generate(items, motions, catalog=catalog, workers=workers,
                         # (the group's share done is its checks': the making says where it is, not how far)
                         progress=lambda done, total, msg: progress(0, 1, f"{what} 만들기 {done}/{total}: {msg}"))


def run_motions(run, quick, workers, progress):
    todo = combos(quick)
    _make(todo, None, progress, "모션", workers)
    done = 0
    with ProcessPoolExecutor(workers, initializer=_check_worker) as pool:
        jobs = {pool.submit(_motions_job, c["selection"]): c for c in todo}
        for job in as_completed(jobs):
            combo = jobs[job]
            done += 1
            progress(done, len(todo), f"모션 {combo['name']}")
            try:
                result = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "motions", "target": combo["name"], "error": str(e)[:300]})
                continue
            for issue in result["issues"]:
                run.add({"group": "motions", "target": combo["name"], "kind": issue["kind"], "mode": "motion",
                         "selection": combo["selection"], "motion": issue["motion"], "frame": issue["frame"],
                         "message": issue["message"]}, issue.get("image"))
            for name in result["missing"]:
                run.summary["failed"].append({"group": "motions", "target": combo["name"], "error": f"{name}: 만들지 못함"})
    return len(todo)


def checked_samples(quick=False):
    """The acting samples the check acts: 전체 감정 보기 only, every emotion tag in one script (all 13 short samples x
    each face took 30 of the check's 42 minutes); the quick check, the first short ones. The rest (and the 드라마·연극
    대본) are to watch in the 액팅 tab."""
    samples = json.loads(SAMPLES.read_text())["samples"]
    if quick:
        return [s for s in samples if not s.get("group") and s["id"] != CHECKED_SAMPLE][:QUICK_SCRIPTS]
    return [s for s in samples if s["id"] == CHECKED_SAMPLE]


def run_acting(run, quick, workers, progress):
    catalog_rig = _store()
    samples = checked_samples(quick)
    faces = [c for c in combos() if c["id"] in (ACTING_FACES[:1] if quick else ACTING_FACES)]
    _make(faces, list(catalog_rig.LIVE_REFERENCE) + ["idle"], progress, "액팅", workers)
    todo = [(combo, sample) for combo in faces for sample in samples]
    done = 0
    with ProcessPoolExecutor(workers, initializer=_check_worker) as pool:
        jobs = {pool.submit(_acting_job, c["selection"], {"lines": s["lines"]}): (c, s) for c, s in todo}
        for job in as_completed(jobs):
            combo, sample = jobs[job]
            target = f"{combo['name']} · {sample['title']}"
            done += 1
            progress(done, len(todo), f"액팅 {target}")
            try:
                result = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "acting", "target": target, "error": str(e)[:300]})
                continue
            for issue in result["issues"]:
                run.add({"group": "acting", "target": target, "kind": issue["kind"], "mode": "acting",
                         "selection": combo["selection"], "sample": sample["id"], "t": issue["t"],
                         "frame": issue["frame"], "message": issue["message"]}, issue.get("image"))
    return len(todo)


def v2_outfits():
    """The outfits worn as parts v2 (the 리깅 테스트's, tools/pose_rig_lab/build.py V2_ITEMS)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rig_test_build", ROOT / "tools" / "pose_rig_lab" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    path = list(sys.path)
    spec.loader.exec_module(mod)
    sys.path[:] = path  # (it puts its folder first: its build.py was then read for pipeline/build.py, write_checklist's names)
    return list(mod.V2_ITEMS)


def v2_setups():
    """The one-piece outfits worn as parts v2, whole (조합, 확인된 그림). Not in 외곽선 (--items setup/setup045 does
    one): 3 to 5 minutes an outfit, and nearly all it finds is corners the outfit is drawn with (2026-12-25)."""
    return sorted(f"setup/{f.stem}" for f in (ROOT / "tools" / "pose_rig_lab" / "setups_v2").glob("*.svg"))


def outline_message(f):
    """A finding of outline_check in words (lengths in the asset's units)."""
    return {"꺾임": lambda: f"선이 {f.get('deg')}° 꺾임 (매끄러운 선에서 {f.get('off')} 벗어남)",
            "각진 곡선": lambda: f"곡선이 꺾인 점 {f.get('corners')}개로 그려짐 ({f['deg'][0]}~{f['deg'][1]}°)",
            "턱": lambda: f"꺾인 점 둘이 {f.get('length')} 사이로 붙어 턱이나 혹이 됨",
            "틈": lambda: f"조각 사이로 바탕이 보임 (넓이 {f.get('area')})",
            "조각": lambda: f"옷에서 떨어진 작은 조각 (넓이 {f.get('area')})",
            "끊김": lambda: (f"팔 가운데로 바탕이 보임 (길이 {f.get('length')})" if "length" in f else
                             f"몸에서 떨어져 보이는 부분 (넓이 {f.get('area')}, {f.get('gap')} 떨어짐)"),
            "맨살 선": lambda: "맨살 위에 그림에 없는 선이 보임",
            "맨다리 틈": lambda: f"맨다리에 바탕이 비치는 가는 틈 (길이 {f.get('length')})",
            "피부 비침": lambda: f"옷 밑 몸 피부가 옷 가장자리로 가늘게 보임 (길이 {f.get('length')})",
            "안쪽 꺾임": lambda: f"옷 안쪽 선이 {f.get('deg')}° 꺾임 (베이직에는 없는 꺾임, {f.get('off')} 벗어남)",
            "무늬 빠짐": lambda: (f"원본의 {f.get('colour')} 무늬가 기본 대기에서 줄어듦 "
                                  f"(원본 {f['share'][0]:.1%} → v2 {f['share'][1]:.1%})")}[f["kind"]]()


def _outline_job(item):
    """An outfit in every pose of the 리깅 테스트 page: its findings, each with a picture round it (PNG, base64)."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import cv2
    import outline_check as oc
    found = []
    poses = oc.poses_of(oc.DEFAULT_PAGE, item)
    for pose, figs in poses.items():
        checked = oc.check_pose(figs, poses.get(oc.REST_POSE), item.startswith("bottom/"))
        if checked is None:
            continue
        res, box = checked
        if pose == oc.REST_POSE:  # (무늬 빠짐: at rest, shown with the pose the outfit is drawn in)
            res["found"] += oc.item_pattern_lost(item, poses)
        svg = oc.overlay_svg(figs["drawn"], res, box)
        for f in res["found"]:
            x, y = f["at"]
            r = OUTLINE_SHOT
            here = f'<circle cx="{x}" cy="{y}" r="2.4" fill="none" stroke="#ff00c8" stroke-width="0.4"/>'
            png = cv2.imencode(".png", oc.render_color(svg + here, (x - r, y - r, 2 * r, 2 * r), 12))[1]
            found.append({"pose": pose, "finding": f,
                          "image": base64.b64encode(png.tobytes()).decode()})
    return found


def run_outline(run, quick, workers, progress):
    todo = run.summary.get("items") or (QUICK_OUTLINE if quick else v2_outfits())
    done = 0
    progress(0, len(todo), f"외곽선: v2 옷 {len(todo)}벌 × 리깅 테스트 포즈")
    with ProcessPoolExecutor(min(workers, len(todo))) as pool:
        jobs = {pool.submit(_outline_job, item): item for item in todo}
        for job in as_completed(jobs):
            item = jobs[job]
            done += 1
            progress(done, len(todo), f"외곽선 {item}")
            try:
                found = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "outline", "target": item, "error": str(e)[:300]})
                continue
            for x in found:
                f = x["finding"]
                run.add({"group": "outline", "target": item, "kind": OUTLINE_KINDS[f["kind"]], "mode": "pose",
                         "pose": x["pose"], "at": f["at"], "message": outline_message(f)}, x["image"])
    return len(todo)


COMBO_WORDS = {"waist_gap": "상의 밑단과 하의 사이로 바탕이 보임", "shoe_gap": "신발과 바지·다리 사이로 바탕이 보임",
               "top_out": "상의가 하의·다리 옆으로 가늘게 나옴", "bottom_out": "하의가 상의·다리 옆으로 가늘게 나옴",
               "shoe_out": "신발이 하의·다리 옆으로 가늘게 나옴", "skin_out": "살이 하의 옆으로 가늘게 나옴",
               "belly_out": "하의가 맨 배 위로 뾰족하게 올라옴", "arm_out": "뒤에 있는 팔이 하의 사이로 보임",
               "side_step": "상의나 하의의 옆선이 계단처럼 꺾임"}


def _combo_job(item, bottoms):
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import combo_check
    return combo_check.check_item(item, bottoms)


def _combo_pictures(item, places):
    """A picture round each finding: places [(bottom, pose, at)] -> [PNG, base64]."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import cv2
    import combo_check
    import outline_check as oc
    figs, r, out = combo_check.drawn(item, {(b, p) for b, p, _ in places}), OUTLINE_SHOT * 1.6, []
    for bottom, pose, (x, y) in places:
        here = f'<circle cx="{x}" cy="{y}" r="3" fill="none" stroke="#ff00c8" stroke-width="0.4"/>'
        out.append(base64.b64encode(cv2.imencode(".png", oc.render_color(figs[bottom, pose] + here, (x - r, y - r, 2 * r, 2 * r), 8))[1].tobytes()).decode())
    return out


def run_combo(run, quick, workers, progress):
    """조합: the tops and the shoes with every bottom (--items: a top or shoes with every bottom, a bottom with every
    top and pair of shoes). A picture for each problem once, not for each combination it shows on."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import combo_check
    tops, bottoms, shoes = combo_check.items()
    picked = run.summary.get("items")
    if picked:
        mine = [i for i in picked if i in bottoms]
        todo = {i: bottoms if i in picked else mine for i in tops + shoes if i in picked or mine}
    else:
        todo = {i: bottoms for i in (QUICK_COMBO if quick else tops + shoes)}
    todo.update({i: [i.replace("setup/", "bottom/")] for i in v2_setups() if (i in picked if picked else not quick)})
    if not todo:
        return 0
    progress(0, len(todo), f"조합: 상의·신발·일체형 {len(todo)}개 × 하의")
    found = []
    with ProcessPoolExecutor(min(workers, len(todo))) as pool:
        jobs = {pool.submit(_combo_job, item, wear): item for item, wear in todo.items()}
        for done, job in enumerate(as_completed(jobs), 1):
            item = jobs[job]
            progress(done, len(todo), f"조합 {item}")
            try:
                found += [{"group": "combo", "target": item if item.startswith("setup/") else f"{item} · {f['bottom']}", "kind": f["kind"], "mode": "pose", "pose": f["pose"],
                           "at": f["at"], "items": [item] if item.startswith("setup/") else [item, f["bottom"]], "bottom": f["bottom"],
                           "message": f"{COMBO_WORDS[f['kind']]} (길이 {f['length']}, 폭 {f['thick']})"} for f in job.result()]
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "combo", "target": item, "error": str(e)[:300]})
        found.sort(key=lambda i: i["target"])  # (fold shows the first by target: the one given the picture)
        shown, by_item = [], {}
        for issue in found:
            if not any(_same(s, issue) for s in shown):
                shown.append(issue)
                by_item.setdefault(issue["items"][0], []).append(issue)
        shots = {item: pool.submit(_combo_pictures, item, [(i["bottom"], i["pose"], i["at"]) for i in mine]) for item, mine in by_item.items()}
        images = {id(i): png for item, mine in by_item.items() for i, png in zip(mine, shots[item].result())}
    for issue in found:
        run.add(issue, images.get(id(issue)))
    return sum(map(len, todo.values()))


def _picture_name(item, pose):
    return f"{item.replace('/', '-')}-{pose}.png"


def _same_job(item, base):
    """An outfit's poses against its kept pictures: [{"pose", "kind", "at", "area", "picture" (as it is now), "image"
    (both, the change circled)}], PNG bytes; the poses the same as kept are left out."""
    sys.path.insert(0, str(ROOT / "tools" / "pose_rig_lab"))
    import cv2
    import numpy as np
    import outline_check as oc
    out = []
    for pose, figs in oc.poses_of(oc.DEFAULT_PAGE, item).items():
        box = oc.bbox(figs["alone"])
        if box is None:
            continue
        rgb = oc.render_color(figs["drawn"], (0, 0, 200, 280), SAME_SCALE)
        x, y, w, h = box
        x0, y0, x1, y1 = (max(0, round(v * SAME_SCALE)) for v in (x, y, x + w, y + h))
        path = Path(base) / _picture_name(item, pose)
        kept = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR) if path.exists() else None
        at, area = [round(x + w / 2, 2), round(y + h / 2, 2)], None
        # (the figure whole, so an outfit larger than it was is compared where it was not too)
        if kept is not None and kept.shape == rgb.shape:
            diff = (np.abs(kept.astype(int) - rgb).max(axis=2) > SAME_DIFF).astype(np.uint8)
            diff = cv2.erode(diff, np.ones((SAME_THIN, SAME_THIN), np.uint8))
            if not diff.any():
                continue
            n, _, stats, cen = cv2.connectedComponentsWithStats(cv2.dilate(diff, np.ones((9, 9), np.uint8)))
            k = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())  # (the largest change: circled)
            at, area = [round(float(v) / SAME_SCALE, 2) for v in cen[k]], round(int(diff.sum()) / SAME_SCALE ** 2, 2)
            r = int(max(stats[k, 2:4]) / 2 + 10)
            pair = []
            for im in (kept, rgb):
                im = im.copy()
                cv2.circle(im, tuple(int(v) for v in cen[k]), r, (200, 0, 255), 3)
                pair.append(im[y0:y1, x0:x1])
            shot = np.hstack([pair[0], np.full((y1 - y0, 12, 3), 255, np.uint8), pair[1]])
        else:
            shot = rgb[y0:y1, x0:x1]
        png = lambda im: cv2.imencode(".png", im)[1].tobytes()  # noqa: E731
        out.append({"pose": pose, "kind": "changed" if area is not None else "nobase", "at": at, "area": area,
                    "picture": png(rgb), "image": png(shot)})
    return out


def run_same(run, workers, progress):
    """확인된 그림: every v2 outfit (the quick check's too: a change to one is found on it alone)."""
    todo = run.summary.get("items") or v2_outfits() + v2_setups()
    progress(0, len(todo), f"확인된 그림: v2 옷 {len(todo)}벌 × 리깅 테스트 포즈")
    (run.dir / "now").mkdir(exist_ok=True)
    with ProcessPoolExecutor(min(workers, len(todo))) as pool:
        jobs = {pool.submit(_same_job, item, str(BASE)): item for item in todo}
        for done, job in enumerate(as_completed(jobs), 1):
            item = jobs[job]
            progress(done, len(todo), f"확인된 그림 {item}")
            try:
                found = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "same", "target": item, "error": str(e)[:300]})
                continue
            for f in found:
                (run.dir / "now" / _picture_name(item, f["pose"])).write_bytes(f["picture"])
                message = (f"기준 그림과 다름 (바뀐 넓이 {f['area']}, 왼쪽 기준 · 오른쪽 지금)" if f["kind"] == "changed"
                           else "기준 그림이 없음: 보고 맞으면 기준으로 저장하세요")
                run.add({"group": "same", "target": item, "kind": f["kind"], "mode": "pose", "pose": f["pose"],
                         "at": f["at"], "message": message}, base64.b64encode(f["image"]).decode())
    return len(todo)


def approve(run_id, issue_id=None):
    """기준으로 저장: the pictures a run drew of an outfit (its 확인된 그림 issue; None: all still open) kept as right
    in BASE, the issue marked so in the run -> how many outfits."""
    folder = run_dir(run_id)
    if folder is None:
        raise ValueError(f"no such run: {run_id}")
    data = json.loads((folder / "summary.json").read_text())
    if not data.get("finished"):
        raise ValueError("점검이 끝난 뒤에 저장할 수 있습니다")
    ignored = {i["id"] for i in mark([dict(i) for i in data["issues"]], run_id) if i["ignored"]}
    picked = [i for i in data["issues"] if i["group"] == "same" and (i["id"] == issue_id if issue_id else i["id"] not in ignored)]
    if not picked:
        raise ValueError("기준으로 저장할 그림이 없습니다")
    BASE.mkdir(parents=True, exist_ok=True)
    for issue in picked:
        for m in members(issue):
            name = _picture_name(m["target"], m["pose"])
            tmp = BASE / f".{name}.tmp"
            shutil.copyfile(folder / "now" / name, tmp)
            tmp.replace(BASE / name)
        issue["approved"] = True
    tmp = folder / "summary.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(folder / "summary.json")
    return len(picked)


_no_user_motions = None  # the empty folder isolate_stores points the designers' motions at (removed when we exit)


def isolate_stores():
    """The stores a check run makes and reads, set before catalog_rig is imported: the check store for the rigs
    (never the studio's) and an empty folder for the motions designers made on this Mac (user_motions): the full
    check is of the code's motions, and catalog_rig.generate(items, None) makes every one all_motions() lists."""
    global _no_user_motions
    os.environ["AVATAR_RIGGED_DIR"] = str(STORE)
    _no_user_motions = tempfile.TemporaryDirectory(prefix="check_user_motions_")
    os.environ["AVATAR_USER_MOTIONS_DIR"] = _no_user_motions.name


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--groups", nargs="+", choices=list(GROUPS), default=list(GROUPS))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    ap.add_argument("--items", nargs="+", help="only these v2 outfits (outline, combo, same), e.g. bottom/bottom001")
    ap.add_argument("--progress-json", action="store_true")
    ap.add_argument("--checklist", action="store_true", help="only write docs/check-checklist.md")
    args = ap.parse_args()
    if args.checklist:
        write_checklist()
        print(CHECKLIST)
        return 0
    isolate_stores()  # (before catalog_rig is imported)
    run = Run(args.groups, args.quick, args.items)
    run.save()  # (listed as going from the start)
    order = [g for g in GROUPS if g in args.groups]

    for n, group in enumerate(order):
        started = time.time()

        def progress(done, total, message, n=n):
            line = {"done": n, "total": len(order), "message": f"[{GROUPS[order[n]]} {done}/{total}] {message}",
                    "run": run.id, "part": round(done / total, 4) if total else 0}  # (how far into this group)
            print(json.dumps(line, ensure_ascii=False) if args.progress_json else line["message"], flush=True)
        checked = {"parts": lambda: run_parts(run, args.quick, args.workers, progress),
                   "arm": lambda: run_arm(run, args.quick, args.workers, progress),
                   "motions": lambda: run_motions(run, args.quick, args.workers, progress),
                   "acting": lambda: run_acting(run, args.quick, args.workers, progress),
                   "outline": lambda: run_outline(run, args.quick, args.workers, progress),
                   "combo": lambda: run_combo(run, args.quick, args.workers, progress),
                   "same": lambda: run_same(run, args.workers, progress)}[group]()
        run.summary["groups"][group] = {"checked": checked, "seconds": round(time.time() - started),
                                        "parts": PARTS[group]}
        run.save()  # (the 점검 tab shows each group as it is done)
    summary = run.finish()
    result = {"run": run.id, "groups": summary["groups"], "failed": len(summary["failed"])}
    print(json.dumps({"result": result}, ensure_ascii=False) if args.progress_json else json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
