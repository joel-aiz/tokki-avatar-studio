"""The studio's 점검 tab: every check at once, kept as a run to look through and compare with the last.

usage: .venv/bin/python tools/check_all.py [--groups parts arm motions acting] [--quick] [--workers 4] [--progress-json]
  -> build/check_runs/<run id>/summary.json (+ images/): the issues found, each marked new (not in the last run
     that checked its group) or ignored (catalog/check_ignores.json: dismissed in the studio as no problem)

groups
  parts    every outfit's regions (tools/outfit_check.py: slivers riding an arm, cut lines, outfits dragged or left
           by the arm and leg motions)
  arm      the arm drawn in front (tools/arm_front_check.py): the rest pose as its copies switch on, every item
  motions  the representative combinations (catalog/check_combos.json) x every motion (pipeline/checks.py:
           flickers, jumps, not starting / ending at rest, the arm in front)
  acting   the sample scripts (catalog/acting_samples.json) x a combination of each face (pipeline/checks.py:
           flickers, jumps, a trembling mouth)
--quick: the items once fixed (arm: QUICK, parts: REGRESSIONS), the quick combinations, 3 scripts on one face.
The motions and the acting are made in a store of their own (build/check_store, AVATAR_CHECK_STORE): made once,
then only what changed, and never the studio's.
"""
import argparse
import base64
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (ROOT / "pipeline", ROOT / "tools"):  # (the workers import this file again: they need them too)
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
RUNS =Path(os.environ.get("AVATAR_CHECK_RUNS") or ROOT / "build" / "check_runs")
STORE = Path(os.environ.get("AVATAR_CHECK_STORE") or ROOT / "build" / "check_store")
COMBOS = ROOT / "catalog" / "check_combos.json"
IGNORES = Path(os.environ.get("AVATAR_CHECK_IGNORES") or ROOT / "catalog" / "check_ignores.json")
SAMPLES = ROOT / "catalog" / "acting_samples.json"
GROUPS = {"parts": "파츠", "arm": "몸 앞 팔", "motions": "모션", "acting": "액팅"}
QUICK_PARTS = ["top/top005", "top/top011", "top/top013", "top/top021", "top/top025", "top/top029", "top/top034",
               "setup/setup011", "setup/setup018", "setup/setup019", "setup/setup033"]
CHECKED_SAMPLE = "all"  # the full check's acting: 전체 감정 보기, every emotion tag in one script
QUICK_SCRIPTS = 3  # the quick check's: the first short samples (전체 감정 보기 alone takes a quarter of an hour)
ACTING_FACES = ("basic", "coat", "varsity", "sailor")  # a combination of each face (인상 1-4)
PART_LABELS = {"drag": "팔 모션에서 어긋난 픽셀", "poke": "다리 벌릴 때 옷 밖으로 나온 다리", "arm_sliver": "팔에 딸려 가는 가는 조각",
               "left_sliver": "몸통에 남는 가는 조각", "cut_line": "길이 방향으로 잘린 선", "arm_hem": "팔을 따라가는 하의·손 아래 조각",
               "skirt_move": "움직이는 치마 허리·가운데"}


def fingerprint(issue):
    """What makes an issue the same one in the next run (its frame in steps of 5: a fix may move it a little)."""
    frame = issue.get("frame")
    return "|".join(str(x) for x in (issue["group"], issue["target"], issue.get("motion") or "", issue["kind"],
                                     "" if frame is None else frame // 5))


def load_ignores():
    return json.loads(IGNORES.read_text()) if IGNORES.exists() else {}


def save_ignores(ignores):
    IGNORES.parent.mkdir(parents=True, exist_ok=True)
    tmp = IGNORES.with_suffix(".tmp")
    tmp.write_text(json.dumps(ignores, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
    tmp.replace(IGNORES)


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

    def __init__(self, groups, quick):
        self.id = time.strftime("%Y%m%d-%H%M%S")
        self.dir = RUNS / self.id
        (self.dir / "images").mkdir(parents=True, exist_ok=True)
        self.summary = {"id": self.id, "started": time.time(), "quick": quick, "groups": {}, "issues": [], "failed": []}
        self.groups = groups

    def add(self, issue, image=None):
        """image: a PNG data URL or base64."""
        if image:
            name = f"images/{len(self.summary['issues'])}.png"
            (self.dir / name).write_bytes(base64.b64decode(image.split(",", 1)[-1]))
            issue["image"] = name
        issue["id"] = fingerprint(issue)
        self.summary["issues"].append(issue)

    def save(self, final=False):
        """Mark each issue new / ignored against the last finished run checking its group, and write the summary:
        after each group (the 점검 tab shows a run's groups as they finish), then once more when all are done."""
        last = {}
        for path in sorted(RUNS.glob("*/summary.json"), reverse=True):
            if path.parent.name == self.id:
                continue
            old = json.loads(path.read_text())
            if not old.get("finished"):
                continue  # (a run still going, or stopped)
            for g in old.get("groups", {}):
                last.setdefault(g, {i["id"] for i in old["issues"] if i["group"] == g})
        ignores = load_ignores()
        for issue in self.summary["issues"]:
            seen = last.get(issue["group"])
            issue["new"] = seen is not None and issue["id"] not in seen
            issue["ignored"] = issue["id"] in ignores
        for g, info in self.summary["groups"].items():
            mine = [i for i in self.summary["issues"] if i["group"] == g and not i["ignored"]]
            info.update(issues=len(mine), new=sum(1 for i in mine if i["new"]))
        self.summary["finished"] = time.time() if final else None
        tmp = self.dir / "summary.json.tmp"
        tmp.write_text(json.dumps(self.summary, ensure_ascii=False, indent=1))
        tmp.replace(self.dir / "summary.json")
        return self.summary

    def finish(self):
        return self.save(final=True)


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
                _, changed, picture = job.result()
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "arm", "target": spec, "error": str(e)[:300]})
                continue
            if changed > afc.REST_LIMIT:
                slot, item = spec.split("/")
                run.add({"group": "arm", "target": spec, "kind": "arm", "mode": "motion", "motion": "think",
                         "frame": 1, "selection": afc.selection(slot, item),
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


def _make(combos_, motions, progress, what):
    """Make the combinations' motions in the check store, one after another (the store takes one writer)."""
    catalog_rig = _store()
    from catalog_model import Catalog
    catalog = Catalog()
    for k, combo in enumerate(combos_):
        progress(k, len(combos_), f"{what} {combo['name']}: 만들기(바뀐 것만)")
        catalog_rig.generate(catalog.selected_items(combo["selection"]), motions, catalog=catalog)


def run_motions(run, quick, workers, progress):
    todo = combos(quick)
    _make(todo, None, progress, "모션")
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
    _make(faces, list(catalog_rig.LIVE_REFERENCE) + ["idle"], progress, "액팅")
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--groups", nargs="+", choices=list(GROUPS), default=list(GROUPS))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    ap.add_argument("--progress-json", action="store_true")
    args = ap.parse_args()
    os.environ["AVATAR_RIGGED_DIR"] = str(STORE)  # (before catalog_rig is imported: never the studio's store)
    run = Run(args.groups, args.quick)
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
                   "acting": lambda: run_acting(run, args.quick, args.workers, progress)}[group]()
        run.summary["groups"][group] = {"checked": checked, "seconds": round(time.time() - started)}
        run.save()  # (the 점검 tab shows each group as it is done)
    summary = run.finish()
    result = {"run": run.id, "groups": summary["groups"], "failed": len(summary["failed"])}
    print(json.dumps({"result": result}, ensure_ascii=False) if args.progress_json else json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
