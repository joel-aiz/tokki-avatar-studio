"""The studio server's Lottie 릴리즈: POST /api/lottie-release/check answers which motions can be released, POST
/api/lottie-release queues the job (action "release") that makes the pieces and the release folder. A real server on a
free port (tests/test_viewer.run_server, no Chrome), the store the equivalence tests made, its output folder and the items
it releases (AVATAR_RELEASE_ITEMS: the items of the outfit selection) the test's own."""
import json
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import catalog_rig  # noqa: E402
import lottie_release as release  # noqa: E402
import studio_server  # noqa: E402
import user_motions  # noqa: E402
from rig_model import Motion  # noqa: E402
from test_equivalence import SELECTIONS, store  # noqa: E402,F401 - the generated store fixture
from test_viewer import run_server  # noqa: E402

CHECK, START = "/api/lottie-release/check", "/api/lottie-release"
RELEASE_PATH = re.compile(r"output/\d{4}-\d{2}-\d{2}_\d{2}/lottie-release")
FOLDER = re.compile(r"output/\d{4}-\d{2}-\d{2}_\d{2}")


class Client:
    def __init__(self, base, root):
        self.base, self.root = base, root  # (root: the folder holding the server's output/)
        self.port = int(base.rsplit(":", 1)[1])

    def call(self, method, path, body=None, headers=None, raw=None):
        data = raw if raw is not None else None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")

    def releases(self):
        """The release jobs the server lists."""
        status, jobs = self.call("GET", "/api/jobs")
        assert status == 200
        return [j for j in jobs if j["action"] == "release"]

    def wait(self, job_id, timeout=240):
        deadline = time.time() + timeout
        while time.time() < deadline:
            status, job = self.call("GET", f"/api/jobs/{job_id}")
            assert status == 200, job
            if job["state"] not in ("queued", "running"):
                return job
            time.sleep(0.2)
        raise AssertionError(f"job {job_id} still going after {timeout}s")

    def idle(self):
        """Wait till no release is going (a test that starts one is not met by another's)."""
        for job in self.releases():
            self.wait(job["id"])

    def release(self, motions):
        """A release made and waited for: the finished job."""
        self.idle()
        status, started = self.call("POST", START, {"motions": motions})
        assert status == 202, started
        return self.wait(started["id"])


@pytest.fixture(scope="module")
def outfit_items(catalog):
    return catalog.selected_items(SELECTIONS["outfit"])


@pytest.fixture(scope="module")
def server(store, catalog, outfit_items, tmp_path_factory):  # noqa: F811
    root = tmp_path_factory.mktemp("release_server")
    users = root / "user_motions"
    with pytest.MonkeyPatch.context() as patch:  # (a motion a designer made: unsupported; the server reads the folder)
        patch.setattr(user_motions, "USER_MOTIONS_DIR", users)
        user_motions.save("u_x", "엑스", "동작", Motion("u_x", 30, 30), {}, "", None)
    env = {"AVATAR_OUTPUT_DIR": str(root / "output"), "AVATAR_USER_MOTIONS_DIR": str(users),
           "AVATAR_RELEASE_ITEMS": ",".join(f"{slot}/{item}" for slot, item in outfit_items)}
    for url in run_server(store, env):
        yield Client(url.rsplit("/", 1)[0], root)


@pytest.fixture(scope="module")
def first_release(server):
    """The release of "smile", made once for the tests that look into it."""
    return server.release(["smile"])


def folder_of(server, job):
    return server.root / job["result"]["path"]


def test_check_lists_blocked_and_unsupported(server, catalog, outfit_items):
    status, got = server.call("POST", CHECK, {"motions": ["smile", "think", "u_x", "wave", "thanks"]})
    assert status == 200, got
    assert got["ok"] == ["smile", "wave"]
    assert got["blocked"] == [{"motion": "think", "reason": release.BLOCKED_ARM_FRONT},
                              {"motion": "thanks", "reason": release.BLOCKED_ARM_FRONT}]
    assert got["unsupported"] == [{"motion": "u_x", "reason": release.UNSUPPORTED_USER_MOTION}]
    made = sum(1 for slot, item in outfit_items if release.item_supported(catalog, slot, item)[0])
    assert made >= 2 and got["items"] == made  # (the items the server releases: here the outfit's, the base among them)
    assert got["unsupportedItems"] == len(outfit_items) - made
    assert set(got) == {"ok", "blocked", "unsupported", "items", "unsupportedItems", "toGenerate"}


def test_check_says_how_many_items_need_generating(server, outfit_items, catalog, store, tmp_path):  # noqa: F811
    """toGenerate: the items (each once) a release has pieces to make for, because one of the motions is not current in the
    store (what a generation skips). The store has every piece of the outfit's items, so none for this server; a second
    server that is also to release an item the store has made nothing of (hair002: the selections do not wear it) counts
    that one, and its verdict on the motions is the same one: what the store holds changes no verdict."""
    asked = {"motions": ["smile", "think"]}  # (think: blocked, in the store all the same; a verdict is no business of the store's)
    status, plain = server.call("POST", CHECK, asked)
    assert status == 200 and plain["toGenerate"] == 0, plain
    assert release.item_supported(catalog, "hair", "hair002")[0] and ("hair", "hair002") not in outfit_items
    listed = ",".join(f"{slot}/{item}" for slot, item in [*outfit_items, ("hair", "hair002")])
    for url in run_server(store, {"AVATAR_OUTPUT_DIR": str(tmp_path / "output"), "AVATAR_RELEASE_ITEMS": listed}):
        more = Client(url.rsplit("/", 1)[0], tmp_path)
        status, got = more.call("POST", CHECK, asked)
        assert status == 200, got
        assert got["toGenerate"] == 1 and got["items"] == plain["items"] + 1, got
        assert {key: got[key] for key in ("ok", "blocked", "unsupported")} == {key: plain[key] for key in ("ok", "blocked", "unsupported")}
        status, again = more.call("POST", CHECK, {"motions": ["smile"]})  # (the number is of the motions asked for)
        assert status == 200 and again["toGenerate"] == 1, again


def test_to_generate_counts_an_item_once_whatever_the_motions_that_are_not_current(store, outfit_items, catalog, monkeypatch):  # noqa: F811
    """An item with two of the motions not current is one item; one item not current in none of them is not counted; items
    that draw the same share one rig (shared_rigs) and are as current as it is. (The manifest is a copy of the store's with
    entries removed, in this process: the store's own files are not touched.)"""
    manifest = catalog_rig.load_manifest()
    items = {key: dict(entry, motions=dict(entry.get("motions") or {})) for key, entry in manifest["items"].items()}
    shared = catalog_rig.shared_rigs(catalog)
    made = [i for i in outfit_items if release.item_supported(catalog, *i)[0]]
    first, second = made[0], made[1]
    for item, motions in ((first, ("smile", "wave")), (second, ("wave",))):
        key = "/".join(catalog_rig.rig_source(shared, *item))
        for motion in motions:
            assert catalog_rig.is_current(manifest, key, motion), (key, motion)  # (current before: the pop is what makes it not)
            del items[key]["motions"][motion]
    monkeypatch.setattr(catalog_rig, "load_manifest", lambda: {**manifest, "items": items})
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", ",".join(f"{slot}/{item}" for slot, item in made))
    assert studio_server.release_check({"motions": ["smile", "wave"]})["toGenerate"] == 2  # (first: both, second: wave)
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == 1  # (first only)
    assert studio_server.release_check({"motions": ["wave"]})["toGenerate"] == 2
    assert studio_server.release_check({"motions": ["idle"]})["toGenerate"] == 0
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", ",".join(f"{slot}/{item}" for slot, item in [*made, first, second]))  # (listed twice)
    assert studio_server.release_check({"motions": ["smile", "wave"]})["toGenerate"] == 2


def test_to_generate_reads_a_coloring_by_the_rig_it_shares(store, catalog, monkeypatch):  # noqa: F811
    """A face's coloring that is drawn the same as the first one makes nothing of its own: its pieces are the first one's
    (shared_rigs), so it is as current as that, and not to be made when the first is not. (The store's own manifest.)"""
    shared = catalog_rig.shared_rigs(catalog)
    coloring, first = next((k, v) for k, v in shared.items() if v == "faceexpression/faceexpression001-01")
    assert coloring not in catalog_rig.load_manifest()["items"]  # (nothing of its own to be current)
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", f"{first},{coloring}")
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == 0
    whole = catalog_rig.load_manifest()
    gone = {**whole["items"], first: {**whole["items"][first], "motions": {}}}
    monkeypatch.setattr(catalog_rig, "load_manifest", lambda: {**whole, "items": gone})
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == 2  # (both, by the one rig)


def test_to_generate_counts_everything_when_the_store_cannot_be_read_or_lacks_the_motion(store, outfit_items, catalog, monkeypatch):  # noqa: F811
    """A manifest that cannot be read, or one that has no entry of the motion, leaves every item to be made: counted, never
    an error, and the verdict (ok / blocked) is as it was."""
    made = [i for i in outfit_items if release.item_supported(catalog, *i)[0]]
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", ",".join(f"{slot}/{item}" for slot, item in made))
    whole = catalog_rig.load_manifest()

    def unreadable():
        raise ValueError("Expecting value: line 1 column 1 (char 0)")
    monkeypatch.setattr(catalog_rig, "load_manifest", unreadable)
    got = studio_server.release_check({"motions": ["smile", "think"]})
    assert got["toGenerate"] == len(made) and got["ok"] == ["smile"] and [b["motion"] for b in got["blocked"]] == ["think"], got

    def forbidden():
        raise PermissionError("manifest.json")
    monkeypatch.setattr(catalog_rig, "load_manifest", forbidden)
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == len(made)
    monkeypatch.setattr(catalog_rig, "load_manifest", lambda: {"format": catalog_rig.FORMAT, "items": {}, "previousFormat": 1})
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == len(made)  # (an older store: nothing is current)
    monkeypatch.setattr(catalog_rig, "load_manifest", lambda: {**whole, "motions": {k: v for k, v in whole["motions"].items() if k != "smile"}})
    assert studio_server.release_check({"motions": ["smile"]})["toGenerate"] == len(made)  # (no motion of that name in the manifest)
    assert studio_server.release_check({"motions": ["wave"]})["toGenerate"] == 0  # (the others are as current as they were)


def test_check_starts_no_job(server):
    before = server.releases()
    assert server.call("POST", CHECK, {"motions": ["smile"]})[0] == 200
    assert server.releases() == before


BAD_BODIES = [{"motions": ["nope"]}, {"motions": ["smile", "nope"]}, {"motions": ["../smile"]}, {"motions": ["a b"]},
              {"motions": [""]}, {"motions": ["x" * 65]}, {"motions": []}, {"motions": "smile"}, {"motions": [1]},
              {"motions": [None]}, {"motions": ["smile", "smile"]}, {"motions": {"smile": 1}}, {}, ["smile"], "smile"]


@pytest.mark.parametrize("path", [CHECK, START])
def test_check_rejects_unknown_and_malformed_names(server, path):
    before = server.releases()
    for body in BAD_BODIES:
        status, got = server.call("POST", path, body)
        assert status == 400, (path, body, got)
        assert isinstance(got["error"], str) and got["error"], (path, body)
    status, got = server.call("POST", path, raw=b"{not json")
    assert status == 400, got
    assert server.releases() == before  # (not one of them started a release)


def test_release_refuses_a_blocked_motion_and_starts_nothing(server):
    server.idle()
    before, listed = server.releases(), sorted(p.name for p in (server.root / "output").glob("*"))
    status, got = server.call("POST", START, {"motions": ["smile", "think"]})
    assert status == 400, got
    lines = got["error"].splitlines()
    assert f"think: {release.BLOCKED_ARM_FRONT}" in lines and not any(line.startswith("smile") for line in lines)
    status, got = server.call("POST", START, {"motions": ["u_x"]})
    assert status == 400 and release.UNSUPPORTED_USER_MOTION in got["error"], got
    assert server.releases() == before  # (no job) and no folder made either
    assert sorted(p.name for p in (server.root / "output").glob("*")) == listed


def test_the_refusal_is_the_text_build_release_says(server, monkeypatch):
    """The 400 of a release asked for a motion that cannot be released says it in lottie_release's words (refusal), the
    ones build_release says it in: the two cannot drift apart."""
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", server.root / "user_motions")  # (u_x: the server's designer motion)
    for names in (["smile", "think"], ["u_x", "smile", "thanks", "think"]):
        status, got = server.call("POST", START, {"motions": names})
        assert status == 400, got
        assert got["error"] == release.refusal(names, release.check_motions(names)), got


def test_release_runs_and_writes_a_folder(server, first_release, outfit_items, catalog):
    job = first_release
    assert job["state"] == "done", job
    assert job["action"] == "release" and job["label"] == "Lottie 릴리즈: 1개 모션"
    result = job["result"]
    assert RELEASE_PATH.fullmatch(result["path"]) and FOLDER.fullmatch(result["folder"]), result
    assert result["path"] == f"{result['folder']}/lottie-release"
    out = folder_of(server, job)
    assert out.resolve().is_relative_to((server.root / "output").resolve())
    listing = json.loads((out / "release.json").read_text(encoding="utf-8"))
    assert [m["name"] for m in listing["motions"]] == ["smile"]
    assert {(r["slot"], r["item"]) for r in listing["items"]} == {release._face_target(catalog, *i) for i in outfit_items}  # (a face: its group)
    files = sorted((out / "lottie" / "smile").rglob("*.lottie"))
    assert files
    listed = {p["file"] for r in listing["items"] for p in r["parts"].get("smile", [])}
    assert listed == {f.relative_to(out).as_posix() for f in files}
    with zipfile.ZipFile(files[0]) as z:
        assert "manifest.json" in z.namelist() and any(n.startswith("animations/") for n in z.namelist())
    summary = result["summary"]
    assert summary["motions"] == ["smile"] and summary["parts"] == len(files) and summary["bytes"] > 0
    assert summary["failed"] == [], summary  # (every item's pieces were made current first)
    assert job["failures"] == []
    # the progress is said as 「생성 n/m」, then 「조립 n/m」
    log = job["log"]
    made = [i for i, line in enumerate(log) if line.startswith("생성 ")]
    built = [i for i, line in enumerate(log) if line.startswith("조립 ")]
    assert made and built and max(made) < min(built), log
    ok = sum(1 for r in listing["items"] if r["status"] == "ok")
    assert log[-1] == f"조립 {ok}/{ok}" and job["done"] == job["total"] == ok, (log[-1], job["done"], job["total"], ok)


def test_release_makes_the_pieces_that_are_missing(server):
    server.idle()
    status, deleting = server.call("POST", "/api/jobs", {"action": "delete", "motions": ["smile"],
                                                         "items": [["hair", "hair001"], ["top", "top002"]]})
    assert status == 202, deleting
    assert server.wait(deleting["id"])["state"] == "done"
    job = server.release(["smile"])
    assert job["state"] == "done", job
    assert "생성 2/2" in job["log"], job["log"]  # (the two items made again, the rest was current)
    assert job["failures"] == [] and job["result"]["summary"]["failed"] == []
    listing = json.loads((folder_of(server, job) / "release.json").read_text(encoding="utf-8"))
    got = {(r["slot"], r["item"]): r for r in listing["items"]}
    for key in (("hair", "hair001"), ("top", "top002")):
        assert got[key]["status"] == "ok" and got[key]["parts"]["smile"], key


def test_two_releases_in_a_row_go_into_fresh_folders(server, first_release):
    first = folder_of(server, first_release)
    kept = (first / "release.json").read_bytes()
    second = server.release(["smile"])
    assert second["state"] == "done", second
    other = folder_of(server, second)
    assert other != first and other.parent != first.parent
    assert (other / "release.json").is_file()
    assert (first / "release.json").read_bytes() == kept  # (the first one's list is as it was)


def test_a_second_release_while_one_runs_is_409(server):
    server.idle()
    status, started = server.call("POST", START, {"motions": ["smile"]})
    assert status == 202, started
    assert started["action"] == "release" and started["state"] in ("queued", "running")
    status, got = server.call("POST", START, {"motions": ["wave"]})
    assert status == 409 and got["error"], got
    assert len([j for j in server.releases() if j["id"] != started["id"] and j["state"] in ("queued", "running")]) == 0
    assert server.wait(started["id"])["state"] == "done"
    status, again = server.call("POST", START, {"motions": ["smile"]})  # (let go once the first one is done)
    assert status == 202, again
    assert server.wait(again["id"])["state"] == "done"


def test_release_endpoints_refuse_a_foreign_origin_and_non_json(server):
    server.idle()
    before, listed = server.releases(), sorted(p.name for p in (server.root / "output").glob("*"))
    for path in (CHECK, START):
        status, got = server.call("POST", path, {"motions": ["smile"]}, {"Origin": "http://evil.example"})
        assert status == 403 and got["error"], (path, got)
        status, got = server.call("POST", path, {"motions": ["smile"]}, {"Origin": f"http://localhost:{server.port + 1}"})
        assert status == 403, (path, got)
        status, got = server.call("POST", path, raw=b'{"motions": ["smile"]}', headers={"Content-Type": "text/plain"})
        assert status == 415 and got["error"], (path, got)
    status, got = server.call("POST", CHECK, {"motions": ["smile"]}, {"Origin": f"http://127.0.0.1:{server.port}"})
    assert status == 200, got  # (this server's own page is let in)
    assert server.releases() == before and sorted(p.name for p in (server.root / "output").glob("*")) == listed


def stub_generate(job, progress):
    """run_generate as the job runs it, with nothing to make (the store has the pieces): the job's "timing" set as it does."""
    job["timing"] = {}
    return []


def test_a_release_that_cannot_be_made_fails_in_words_and_leaves_no_empty_folder(tmp_path, monkeypatch):
    """The job's own failure (build_release's ValueError, Korean) is a JobFailed, the page's message with no traceback;
    the dated folder made for it is not left empty. (run_release in this process, the generation stubbed.)"""
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(studio_server, "run_generate", stub_generate)
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", "base/-")
    job = {"id": "x", "items": [], "motions": ["think"], "force": False}
    with pytest.raises(studio_server.JobFailed) as got:
        studio_server.run_release(job, lambda done, total, message: None)
    assert "think" in str(got.value) and release.BLOCKED_ARM_FRONT in str(got.value)
    assert list((tmp_path / "output").iterdir()) == []


def test_the_lists_marks_come_from_the_catalog_diff(store, tmp_path, monkeypatch):  # noqa: F811
    """An item the version added is 「신규」, one to look at again 「다시 맞춰야 함」, one in both has both (catalog_diff_info's
    keys), and the assembly says 「조립 n/m」. (run_release in this process, on the store, the generation stubbed.)"""
    diff = {"added": ["hair/hair001", "top/top002"], "realign": {"top/top002": "그림이 바뀌었습니다", "bottom/bottom001": "x"}}
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    monkeypatch.setattr(studio_server, "run_generate", stub_generate)
    monkeypatch.setattr(studio_server, "catalog_diff_info", lambda: diff)
    monkeypatch.setenv("AVATAR_RELEASE_ITEMS", "hair/hair001,top/top002,bottom/bottom001,shoes/shoes001")
    said = []
    job = {"id": "x", "items": [], "motions": ["smile"], "force": False}
    result = studio_server.run_release(job, lambda done, total, message: said.append(message))
    listing = json.loads((tmp_path / result["path"] / "release.json").read_text(encoding="utf-8"))
    assert {r["item"]: r["marks"] for r in listing["items"]} == {
        "hair001": ["신규"], "top002": ["신규", "다시 맞춰야 함"], "bottom001": ["다시 맞춰야 함"], "shoes001": []}
    assert said == [f"조립 {n}/4" for n in range(5)], said  # (the generation stubbed: it says nothing)
    assert job["items"] == [["hair", "hair001"], ["top", "top002"], ["bottom", "bottom001"], ["shoes", "shoes001"]]


def test_the_release_is_left_in_in_the_mac_app(monkeypatch):
    """The app has no Node or Chrome but a release needs neither: its endpoints and its job are not left out."""
    monkeypatch.setattr(studio_server, "APP_MODE", True)
    assert not any(studio_server.app_blocked(method, path) for method in ("GET", "POST") for path in (CHECK, START))
    assert "release" not in studio_server.APP_LEFT_OUT_ACTIONS and not studio_server.app_blocked_job({"action": "release"})
