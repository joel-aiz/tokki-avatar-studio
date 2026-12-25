"""An outfit's body over the motions a chat needs, as one file for the engine (parts_v2_body): what 「데이터 내보내기」 writes
for one motion, for every gesture of the acting. The web example's (engine/scripts/serve-web.sh) are made with it.
usage: body_pack.py <out.json> <setupNNN | '{"top": "top/top001", "bottom": "bottom/bottom001", "shoes": "", "socks": ""}'> [motion ...]"""
import json
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "pipeline"))
import parts_v2_body  # noqa: E402

# the acting's gestures (engine_bundle's acting.gestures; `chest` has no v2 motion: the body stays at rest)
GESTURES = ["st_angry", "st_dizzy", "st_surprised", "st_wave"] + [f"auto_{n}" for n in (
    "awkward bored celebrate cry curious doubt expect hop love nervous realize relief scared shy smile sorry sulky tease "
    "thanks think tired touched unamused").split()]


def one(told):
    return parts_v2_body.drawn(told)


def joined(packs):
    """The packs of one motion each as one, a shape in several of them once."""
    out, shapes = {**packs[0], "motions": {}}, {}
    for pack in packs:
        at = [shapes.setdefault(repr(s), (len(shapes), s))[0] for s in pack["shapes"]]
        for name, m in pack["motions"].items():
            out["motions"][name] = {**m, "frames": [{**f, "s": [at[i] for i in f["s"]]} for f in m["frames"]]}
    return {**out, "shapes": [s for _, s in shapes.values()]}


def packed(told):
    """parts_v2_body.build, a motion a process."""
    with Pool(8) as pool:
        return parts_v2_body.once(joined(pool.map(one, [{"xform": told["xform"], "motions": {n: m}} for n, m in told["motions"].items()], 1)))


def pack(outfit, names=GESTURES):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["node", str(Path(__file__).with_name("body_pack.js")), f"{tmp}/told.json", outfit, ",".join(names)], check=True)
        return packed(json.loads(Path(tmp, "told.json").read_text()))


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(json.dumps(pack(sys.argv[2], sys.argv[3:] or GESTURES), ensure_ascii=False, separators=(",", ":")))
