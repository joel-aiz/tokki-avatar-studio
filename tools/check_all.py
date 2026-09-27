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
QUICK_SCRIPTS = 3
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

    def finish(self):
        """Mark each issue new / ignored against the last run checking its group, and write the summary."""
        last = {}
        for path in sorted(RUNS.glob("*/summary.json"), reverse=True):
            if path.parent.name == self.id:
                continue
            old = json.loads(path.read_text())
            for g in old.get("groups", {}):
                last.setdefault(g, {i["id"] for i in old["issues"] if i["group"] == g} if old.get("finished") else None)
        ignores = load_ignores()
        for issue in self.summary["issues"]:
            seen = last.get(issue["group"])
            issue["new"] = seen is not None and issue["id"] not in seen
            issue["ignored"] = issue["id"] in ignores
        for g, info in self.summary["groups"].items():
            mine = [i for i in self.summary["issues"] if i["group"] == g and not i["ignored"]]
            info.update(issues=len(mine), new=sum(1 for i in mine if i["new"]))
        self.summary["finished"] = time.time()
        (self.dir / "summary.json").write_text(json.dumps(self.summary, ensure_ascii=False, indent=1))
        return self.summary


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
    """The check store for the motions and the acting (set up before catalog_rig is imported)."""
    sys.path.insert(0, str(ROOT / "pipeline"))
    import catalog_rig
    catalog_rig.WORK = STORE.parent / "check_items"
    return catalog_rig


def run_motions(run, quick, progress):
    catalog_rig = _store()
    import checks
    from catalog_model import Catalog
    catalog = Catalog()
    todo = combos(quick)
    for k, combo in enumerate(todo):
        sel = combo["selection"]
        progress(k, len(todo), f"모션 {combo['name']}: 만들기")
        catalog_rig.generate(catalog.selected_items(sel), None, catalog=catalog)

        def step(done, total, message, name=combo["name"], k=k):
            progress(k, len(todo), f"모션 {name}: {message}")
        result = checks.check_motions(sel, None, step)
        for issue in result["issues"]:
            run.add({"group": "motions", "target": combo["name"], "kind": issue["kind"], "mode": "motion",
                     "selection": sel, "motion": issue["motion"], "frame": issue["frame"],
                     "message": issue["message"]}, issue.get("image"))
        for name in result["missing"]:
            run.summary["failed"].append({"group": "motions", "target": combo["name"], "error": f"{name}: 만들지 못함"})
    return len(todo)


def run_acting(run, quick, progress):
    catalog_rig = _store()
    import checks
    from catalog_model import Catalog
    catalog = Catalog()
    samples = json.loads(SAMPLES.read_text())["samples"]
    samples = samples[:QUICK_SCRIPTS] if quick else samples
    faces = [c for c in combos() if c["id"] in (ACTING_FACES[:1] if quick else ACTING_FACES)]
    total, k = len(samples) * len(faces), 0
    for combo in faces:
        sel = combo["selection"]
        catalog_rig.generate(catalog.selected_items(sel), list(catalog_rig.LIVE_REFERENCE) + ["idle"], catalog=catalog)
        for sample in samples:
            progress(k, total, f"액팅 {combo['name']} · {sample['title']}")
            k += 1
            script = {"lines": sample["lines"]}
            try:
                result = checks.check_acting(sel, script)
            except Exception as e:  # noqa: BLE001
                run.summary["failed"].append({"group": "acting", "target": f"{combo['name']} · {sample['title']}",
                                              "error": str(e)[:300]})
                continue
            for issue in result["issues"]:
                run.add({"group": "acting", "target": f"{combo['name']} · {sample['title']}", "kind": issue["kind"],
                         "mode": "acting", "selection": sel, "sample": sample["id"], "t": issue["t"],
                         "frame": issue["frame"], "message": issue["message"]}, issue.get("image"))
    return total


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--groups", nargs="+", choices=list(GROUPS), default=list(GROUPS))
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) - 2)))
    ap.add_argument("--progress-json", action="store_true")
    args = ap.parse_args()
    os.environ["AVATAR_RIGGED_DIR"] = str(STORE)  # (before catalog_rig is imported: never the studio's store)
    run = Run(args.groups, args.quick)
    order = [g for g in GROUPS if g in args.groups]

    for n, group in enumerate(order):
        started = time.time()

        def progress(done, total, message, n=n):
            line = {"done": n, "total": len(order), "message": f"[{GROUPS[order[n]]} {done}/{total}] {message}",
                    "run": run.id}
            print(json.dumps(line, ensure_ascii=False) if args.progress_json else line["message"], flush=True)
        checked = {"parts": lambda: run_parts(run, args.quick, args.workers, progress),
                   "arm": lambda: run_arm(run, args.quick, args.workers, progress),
                   "motions": lambda: run_motions(run, args.quick, progress),
                   "acting": lambda: run_acting(run, args.quick, progress)}[group]()
        run.summary["groups"][group] = {"checked": checked, "seconds": round(time.time() - started)}
    summary = run.finish()
    result = {"run": run.id, "groups": summary["groups"], "failed": len(summary["failed"])}
    print(json.dumps({"result": result}, ensure_ascii=False) if args.progress_json else json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
