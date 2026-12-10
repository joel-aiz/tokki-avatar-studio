"""Write the designer motions the engine's references are made with (tests/fixtures/user_motions).

usage: .venv/bin/python tools/user_motion_fixtures.py   -> tests/fixtures/user_motions/u_fixture_*.json

engine_bundle.write_fixtures (engine/scripts/fixtures.sh) reads this folder, never the Mac's user_motions/: the
motions marked for release go into the test bundle as the user's (user_motions.released), and the engine is tested on
them as on the code's motions. Three files, as the studio writes them (user_motions.save, the time made fixed):

u_fixture_hungry  the 「hungry」 example of 모션 만들기 (catalog/motion_create_examples.json), marked for release: in
u_fixture_flame   a motion that draws the flame (tests/motion_graphics_samples.flame), its file marked by hand
                  (set_release refuses it): left out, the engine cannot draw it yet
u_fixture_kept    the 「hungry」 example again, not marked: left out

Run it again only to change them (the same files come out of a run over them); then engine/scripts/fixtures.sh.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "tests" / "fixtures" / "user_motions"
CREATED = "2026-12-10T00:00:00+00:00"

if __name__ == "__main__":
    # (before the pipeline is imported: it reads these paths then) the tests' catalog, and this folder as the motions'
    sys.path.insert(0, str(ROOT / "pipeline"))
    sys.path.insert(0, str(ROOT / "tests"))
    import catalog_store  # noqa: E402
    os.environ.setdefault("AVATAR_CATALOG_DIR", str(catalog_store.FIXTURE))
    os.environ["AVATAR_USER_MOTIONS_DIR"] = str(OUT)


def _example(example_id):
    import motion_edit
    ex = next(e for e in json.loads((ROOT / "catalog" / "motion_create_examples.json").read_text())["examples"]
              if e["id"] == example_id)
    edit, _ = motion_edit.clean_edit(ex["edit"], None)
    return edit, ex["request"]


def _fix_time(name, release=None):
    path = OUT / f"{name}.json"
    data = json.loads(path.read_text())
    data["created"] = CREATED
    if release is not None:
        data["release"] = release
    # (sorted: the order a made motion lists its tracks in follows a set's, which differs from run to run)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True))


def main():
    import motion_edit
    import user_motions
    from motion_graphics_samples import flame, from_rest
    OUT.mkdir(parents=True, exist_ok=True)
    edit, request = _example("hungry")
    for name, label in (("u_fixture_hungry", "시험 배고픔"), ("u_fixture_kept", "시험 보관")):
        user_motions.save(name, label, "감정", motion_edit.build(edit, None, name), edit, request, None,
                          release=name == "u_fixture_hungry")
        _fix_time(name)
    drawn, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    name = "u_fixture_flame"
    user_motions.save(name, "시험 불꽃", "동작", motion_edit.build(drawn, None, name), drawn, "불꽃을 그려 줘", None)
    _fix_time(name, release=True)
    print(f"designer motions for the references -> {OUT}")


if __name__ == "__main__":
    main()
