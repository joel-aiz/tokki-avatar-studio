"""The references of the engine's worn bodies (engine/core/tests/worn.rs) -> engine/fixtures/out/worn: for each case the
outfit's body as 「데이터 내보내기」 writes it (<case>.json) and frames of its motions as the 리깅 테스트 page draws the same
avatar whole (<case>__<motion>__<frame>.png). v2/: the kit and every item, for the engine to bend (tools/pose_rig_lab/v2_kit.js),
and pages.jsonl: outfits as the page's markup, for core/src/v2 to be compared with. And outfits/: the web example's, over every gesture of a chat. Run by engine/scripts/fixtures.sh, after engine_bundle.py (its combos)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "tools" / "pose_rig_lab")]
import body_pack  # noqa: E402
import catalog_rig  # noqa: E402
import engine_bundle  # noqa: E402
import parts_v2_avatar  # noqa: E402
from catalog_scene import Catalog  # noqa: E402
from motions import ALL  # noqa: E402

# case: (the avatar: a combination of engine_bundle's, its clothes of parts v2, {motion: the studio's of its face, "idle": none})
CASES = {
    "plain": ("wind", {"top": "top/top001", "bottom": "bottom/bottom001", "shoes": "", "socks": ""}, {"st_wave": "wave", "auto_think": "think"}),
    "dress": ("gloves", "setup045", {"auto_celebrate": "celebrate"}),       # (gloves in its hands, glasses, confetti)
    "animal": ("sleeveless", "setup036", {"squat": "nervous", "auto_thanks": "thanks"}),  # (a hat; a face not as long as its motion)
}
# (what it carries besides, by case: a swaying tail on the back and a water gun in the left hand; a barbell in both)
CARRIED = {"back": {"bditem": "backitem019", "bddeco": "item024"}, "barbell": {"bddeco": "item013"}}
# (no motion whose face runs slower than it for the tail: the page sways it with the face, the engine by the app's clock)
CASES |= {c: ("wind", {"top": "top/top002", "bottom": "bottom/bottom001", "shoes": "shoes/shoes001", "socks": ""}, {"st_wave": "wave", "auto_smile": "smile"} | more)
          for c, more in (("back", {}), ("barbell", {"lunge": "nervous"}))}
FRAMES = (0, 3, 11, 23, 34, 47)  # (3: an arm on its way up, what it holds half gone)
OUTFITS = {"shirt": ("긴팔 티셔츠와 바지", '{"top": "top/top001", "bottom": "bottom/bottom001", "shoes": "", "socks": ""}'),
           "sport": ("운동복 (setup045)", "setup045"), "animal": ("동물 옷 (setup036)", "setup036")}


def main(out):
    folder, catalog, rigs = out / "worn", Catalog(), {}
    folder.mkdir(parents=True, exist_ok=True)
    box, told = catalog_rig.reference_head_box(catalog), {}
    studio = {m.name: m for m in (make() for make in ALL)}
    for case, (combo, outfit, motions) in CASES.items():
        selection = json.loads((out / "combos" / f"{combo}.json").read_text())["selection"] | CARRIED.get(case, {})
        told[case] = {"outfit": outfit, "selection": selection, "motions": list(motions), "frames": FRAMES,
                      "avatars": {m: parts_v2_avatar.avatar(catalog, selection, studio[m], box, rigs) for m in {"idle", *motions.values()}}}
    (folder / "told.json").write_text(json.dumps(told))
    subprocess.run(["node", str(ROOT / "tools" / "pose_rig_lab" / "v2_kit.js"), str(folder / "v2")], check=True)
    subprocess.run(["node", str(Path(__file__).with_suffix(".js")), str(folder)], check=True)
    for case in CASES:
        body = json.loads((folder / f"{case}.told.json").read_text())
        (folder / f"{case}.json").write_text(json.dumps(body_pack.packed(body), separators=(",", ":")))
    (folder / "picks.json").write_text(json.dumps([{"case": c, "combo": combo, "carried": CARRIED.get(c, {}), "motion": m, "frame": f,
                                                    "items": [outfit] if isinstance(outfit, str) else [v for v in outfit.values() if v]}
                                                   for c, (combo, outfit, motions) in CASES.items() for m in motions for f in FRAMES]))
    engine_bundle.write_bundle(catalog, {f"{slot}/{item}" for c in CARRIED.values() for slot, item in c.items()}, folder / "carried", hair=False)
    (folder / "outfits").mkdir(exist_ok=True)
    made = [subprocess.Popen([sys.executable, body_pack.__file__, str(folder / "outfits" / f"{name}.json"), outfit])
            for name, (_, outfit) in OUTFITS.items()]
    if any([p.wait() for p in made]):
        raise SystemExit("worn_reference: an outfit was not made")
    (folder / "outfits" / "index.json").write_text(json.dumps([{"file": f"{n}.json", "label": l} for n, (l, _) in OUTFITS.items()], ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
