"""The references of the engine's worn bodies (engine/core/tests/worn.rs) -> engine/fixtures/out/worn: for each case the
outfit's body as 「데이터 내보내기」 writes it (<case>.json) and frames of its motions as the 리깅 테스트 page draws the same
avatar whole (<case>__<motion>__<frame>.png). And outfits/: the web example's, over every gesture of a chat. Run by engine/scripts/fixtures.sh, after engine_bundle.py (its combos)."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "pipeline"), str(ROOT / "tools" / "pose_rig_lab")]
import body_pack  # noqa: E402
import catalog_rig  # noqa: E402
import parts_v2_avatar  # noqa: E402
from catalog_scene import Catalog  # noqa: E402
from motions import ALL  # noqa: E402

# case: (the avatar: a combination of engine_bundle's, its clothes of parts v2, {motion: the studio's of its face, "idle": none})
CASES = {
    "plain": ("wind", {"top": "top/top001", "bottom": "bottom/bottom001", "shoes": "", "socks": ""}, {"st_wave": "wave", "auto_think": "think"}),
    "dress": ("gloves", "setup045", {"auto_celebrate": "celebrate"}),       # (gloves in its hands, glasses, confetti)
    "animal": ("sleeveless", "setup036", {"squat": "nervous", "auto_thanks": "thanks"}),  # (a hat; a face not as long as its motion)
}
FRAMES = (0, 11, 23, 34, 47)
OUTFITS = {"shirt": ("긴팔 티셔츠와 바지", '{"top": "top/top001", "bottom": "bottom/bottom001", "shoes": "", "socks": ""}'),
           "sport": ("운동복 (setup045)", "setup045"), "animal": ("동물 옷 (setup036)", "setup036")}


def main(out):
    folder, catalog, rigs = out / "worn", Catalog(), {}
    folder.mkdir(parents=True, exist_ok=True)
    box, told = catalog_rig.reference_head_box(catalog), {}
    studio = {m.name: m for m in (make() for make in ALL)}
    for case, (combo, outfit, motions) in CASES.items():
        selection = json.loads((out / "combos" / f"{combo}.json").read_text())["selection"]
        told[case] = {"outfit": outfit, "selection": selection, "motions": list(motions), "frames": FRAMES,
                      "avatars": {m: parts_v2_avatar.avatar(catalog, selection, studio[m], box, rigs) for m in {"idle", *motions.values()}}}
    (folder / "told.json").write_text(json.dumps(told))
    subprocess.run(["node", str(Path(__file__).with_suffix(".js")), str(folder)], check=True)
    for case in CASES:
        body = json.loads((folder / f"{case}.told.json").read_text())
        (folder / f"{case}.json").write_text(json.dumps(body_pack.packed(body), separators=(",", ":")))
    (folder / "picks.json").write_text(json.dumps([{"case": c, "combo": combo, "motion": m, "frame": f}
                                                   for c, (combo, _, motions) in CASES.items() for m in motions for f in FRAMES]))
    (folder / "outfits").mkdir(exist_ok=True)
    made = [subprocess.Popen([sys.executable, body_pack.__file__, str(folder / "outfits" / f"{name}.json"), outfit])
            for name, (_, outfit) in OUTFITS.items()]
    if any([p.wait() for p in made]):
        raise SystemExit("worn_reference: an outfit was not made")
    (folder / "outfits" / "index.json").write_text(json.dumps([{"file": f"{n}.json", "label": l} for n, (l, _) in OUTFITS.items()], ensure_ascii=False))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
