import datetime
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))

import catalog_rig
import studio_server
from test_motion_create_server import server  # noqa: E402,F401  (the studio in this process)

ROOT = Path(__file__).resolve().parent.parent


def test_store_info_cli_matches_in_process_store_info():
    """pipeline/catalog_rig.py --store-info prints exactly what store_info() returns in-process
    (a JSON round trip), with no --set/--items/--reference required."""
    proc = subprocess.run([sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--store-info"],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    from_cli = json.loads(proc.stdout)
    assert from_cli == json.loads(json.dumps(catalog_rig.store_info()))


def test_get_store_info_caches_until_pipeline_mtime_changes():
    """The server's helper only re-runs the subprocess when the pipeline's mtime changes,
    so a plain /api/manifest poll does not re-run the pipeline each time."""
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"format": 4, "motions": {}}), stderr="")

    mtimes = iter([1.0, 1.0, 2.0])
    fake_mtime = lambda: next(mtimes)  # noqa: E731

    info1 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    info2 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    assert info1 == info2 == {"format": 4, "motions": {}}
    assert len(calls) == 1  # same mtime both times: the subprocess ran once

    info3 = studio_server.get_store_info(run=fake_run, mtime_fn=fake_mtime)
    assert info3 == {"format": 4, "motions": {}}
    assert len(calls) == 2  # mtime moved on: a rerun


def test_store_info_is_made_again_after_a_user_motion_is_saved(monkeypatch):
    """A motion made in the studio is kept in the user_motions folder, not in pipeline/: the helper also re-runs
    the subprocess when that folder's time moves, so the motion list has it without restarting the server."""
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps({"format": 4, "motions": {}}), stderr="")

    folder_times = iter([0.0, 0.0, 5.0, 5.0, 7.0])
    monkeypatch.setattr(studio_server.user_motions, "dir_mtime", lambda: next(folder_times))
    same_pipeline = lambda: 1.0  # noqa: E731

    for expected_runs in (1, 1, 2, 2, 3):  # no folder; the same; a motion saved; the same; another one saved
        studio_server.get_store_info(run=fake_run, mtime_fn=same_pipeline)
        assert len(calls) == expected_runs


def test_an_unreadable_user_motion_file_does_not_break_the_manifest(tmp_path, monkeypatch):
    """The real path: get_store_info runs pipeline/catalog_rig.py --store-info in a subprocess and reads its stdout as
    JSON. A designer motion file that cannot be read is named on stderr and left out; the good one is listed."""
    import motion_edit
    import user_motions
    folder = tmp_path / "made"
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", folder)
    monkeypatch.setenv("AVATAR_USER_MOTIONS_DIR", str(folder))  # (what the subprocess reads)
    edit, _ = motion_edit.clean_edit({"frames": 30, "face_span": [4, 26], "keys": []}, None)
    user_motions.save("u_good", "멀쩡한 모션", "동작", motion_edit.build(edit, None, "u_good"), edit, "", None)
    (folder / "u_broken.json").write_text("{not json")
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None
    try:
        info = studio_server.get_store_info()
    finally:
        studio_server._store_info_cache["mtime"] = None
        studio_server._store_info_cache["data"] = None
    assert info["motions"]["u_good"]["label"] == ["동작", "멀쩡한 모션"] and "u_broken" not in info["motions"]
    proc = subprocess.run([sys.executable, str(ROOT / "pipeline" / "catalog_rig.py"), "--store-info"],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    assert json.loads(proc.stdout) == info and "u_broken.json" in proc.stderr


def test_get_store_info_propagates_subprocess_failure():
    studio_server._store_info_cache["mtime"] = None
    studio_server._store_info_cache["data"] = None

    def failing_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom\ntraceback\nValueError: boom")

    try:
        studio_server.get_store_info(run=failing_run, mtime_fn=lambda: 1.0)
        assert False, "expected RuntimeError"
    except RuntimeError as e:
        assert "boom" in str(e)


def test_sets_are_one_file_each_in_the_sets_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "SETS_DIR", tmp_path / "sets")
    assert studio_server.list_sets() == []
    a = {"id": "a1", "name": "첫 세트", "createdAt": 2, "catalogVersion": "0.52.5",
         "selection": {"hair": "hair001", "spitem": None}}
    assert studio_server.save_set("a1", a) == a
    studio_server.save_set("b2", {**a, "id": "b2", "name": "둘째", "createdAt": 1})
    assert json.loads((tmp_path / "sets" / "a1.json").read_text()) == a
    assert [s["id"] for s in studio_server.list_sets()] == ["b2", "a1"]  # oldest first
    studio_server.save_set("a1", {**a, "name": "이름 바꿈"})
    assert studio_server.list_sets()[1]["name"] == "이름 바꿈"
    assert studio_server.delete_set("a1") is True and studio_server.delete_set("a1") is False
    assert [s["id"] for s in studio_server.list_sets()] == ["b2"]


def test_sets_reject_bad_ids_and_selections(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "SETS_DIR", tmp_path / "sets")
    good = {"name": "x", "createdAt": 1, "selection": {"hair": "hair001"}}
    for bad_id in ("../evil", "a/b", "", "x" * 65):
        try:
            studio_server.save_set(bad_id, good)
            assert False, bad_id
        except ValueError:
            pass
    for bad in ({"selection": ["hair001"]}, {"selection": {"hair": 3}}, "not an object"):
        try:
            studio_server.save_set("ok", bad)
            assert False, bad
        except ValueError:
            pass
    assert not (tmp_path / "sets").exists() or not list((tmp_path / "sets").iterdir())
    # a broken file on disk is skipped, not fatal
    (tmp_path / "sets").mkdir(exist_ok=True)
    (tmp_path / "sets" / "broken.json").write_text("{nope")
    assert studio_server.list_sets() == []



def test_motion_type_api_validates_and_writes(tmp_path, monkeypatch):
    import motion_types
    path = tmp_path / "motion_types.json"
    monkeypatch.setattr(motion_types, "MOTION_TYPES", path)
    info = studio_server.motion_types_info()
    assert info["types"] == {"human": "사람", "tub": "통형", "animal": "동물형", "cat": "고양이(spitem003 전용)",
                             "suit": "팔 고정 옷(동물 옷·기모노)", "legfix": "꼭짓점 많은 옷(다리 고정)"}
    assert info["legFixed"] == ["bottom/bottom012"]  # (found by its points: regions.HEAVY_POINTS)
    assert info["default"] == "tub" and "setup037" in info["suits"]  # (the animal suits: catalog/fixes.json)
    assert studio_server.save_motion_type("spitem001", {"type": "suit"})[0] == 400  # an outfit's type, not picked here
    assert studio_server.save_motion_type("spitem001", {"type": "legfix"})[0] == 400
    assert studio_server.save_motion_type("spitem001", {"type": "cat"})[0] == 400  # the cat's own
    assert studio_server.save_motion_type("spitem003", {"type": "cat"})[0] == 200
    assert studio_server.save_motion_type("spitem003", {"type": "animal"})[0] == 200
    assert motion_types.load(path) == {"spitem003": "animal"}
    assert studio_server.save_motion_type("spitem003", {"type": "human"})[0] == 400
    assert studio_server.save_motion_type("hair001", {"type": "tub"})[0] == 404
    assert studio_server.save_motion_type("spitem001", "tub")[0] == 400
    assert studio_server.motion_types_info()["assigned"] == {"spitem003": "animal"}


def test_a_motion_is_exported_as_a_lottie_into_a_dated_folder(tmp_path, monkeypatch):
    """The 모션 tab's 내보내기: the Lottie it composed, written to output/<YYYY-MM-DD_NN>/<motion>.json named for the
    motion. The first motion of a 내보내기 makes the day's next folder; the rest of it name that folder."""
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    day = datetime.date.today().isoformat()
    lottie = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 545, "h": 763, "nm": "x", "assets": [],
              "layers": [{"ty": 3, "ind": 1, "ip": 0, "op": 60, "st": 0, "ks": {}}]}
    out = studio_server.export_lottie({"motion": "happy", "lottie": lottie})
    assert out["path"] == f"output/{day}_01/happy.json" and out["folder"] == f"output/{day}_01"
    assert out["folderName"] == f"{day}_01"
    written = tmp_path / "output" / f"{day}_01" / "happy.json"
    assert json.loads(written.read_text()) == {**lottie, "nm": "happy"} and out["bytes"] == written.stat().st_size
    # the rest of the same 내보내기 into its folder; the next 내보내기 into the day's next number
    assert studio_server.export_lottie({"motion": "idle", "lottie": lottie, "folder": f"{day}_01"})["folder"] \
        == f"output/{day}_01"
    assert studio_server.export_lottie({"motion": "idle", "lottie": lottie})["folderName"] == f"{day}_02"
    # (an avatar's name, sent by an older page, does not name the folder)
    assert studio_server.export_lottie({"avatar": "내 아바타", "motion": "idle", "lottie": lottie})["folderName"] \
        == f"{day}_03"
    for bad in ({"motion": "../x", "lottie": lottie},
                {"motion": "idle", "lottie": {**lottie, "layers": []}},
                {"motion": "idle", "lottie": {**lottie, "fr": "30"}},
                # what iOS / Android would play otherwise (lottie_compat): an effect on a layer
                {"motion": "idle", "lottie": {**lottie, "layers": [{**lottie["layers"][0], "ef": [{}]}]}},
                {"motion": "idle"}, ["idle"],
                # a folder that is not one made before: no way out of output/, no new name
                {"motion": "idle", "lottie": lottie, "folder": "../x"},
                {"motion": "idle", "lottie": lottie, "folder": "내 아바타"},
                {"motion": "idle", "lottie": lottie, "folder": f"{day}_09"},
                {"motion": "idle", "lottie": lottie, "folder": ["x"]}):
        try:
            studio_server.export_lottie(bad)
            assert False, f"expected ValueError for {bad}"
        except ValueError:
            pass
    assert sorted(p.relative_to(tmp_path / "output").as_posix() for p in (tmp_path / "output").rglob("*")) == [
        f"{day}_01", f"{day}_01/happy.json", f"{day}_01/idle.json", f"{day}_02", f"{day}_02/idle.json",
        f"{day}_03", f"{day}_03/idle.json"]


def test_an_export_that_cannot_be_written_leaves_no_empty_folder_and_says_so_in_korean(tmp_path, monkeypatch):
    import pathlib
    import pytest
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    day = datetime.date.today().isoformat()
    lottie = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 545, "h": 763, "nm": "x", "assets": [],
              "layers": [{"ty": 3, "ind": 1, "ip": 0, "op": 60, "st": 0, "ks": {}}]}
    with pytest.raises(ValueError, match="이번 내보내기에서 먼저 만든 폴더"):
        studio_server.export_lottie({"motion": "idle", "lottie": lottie, "folder": f"{day}_09"})
    studio_server.export_lottie({"motion": "happy", "lottie": lottie})  # (made {day}_01)

    def full(self, *a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(pathlib.Path, "write_text", full)
    with pytest.raises(ValueError, match="idle.json을 output/.*에 쓰지 못했습니다"):
        studio_server.export_lottie({"motion": "idle", "lottie": lottie})          # a new folder: removed again
    with pytest.raises(ValueError, match="쓰지 못했습니다"):
        studio_server.export_lottie({"motion": "idle", "lottie": lottie, "folder": f"{day}_01"})  # (kept: not empty)
    assert sorted(p.relative_to(tmp_path / "output").as_posix() for p in (tmp_path / "output").rglob("*")) == [
        f"{day}_01", f"{day}_01/happy.json"]


def test_the_export_folder_takes_the_day_s_next_number(tmp_path, monkeypatch):
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", tmp_path / "output")
    (tmp_path / "output" / "2026-04-22_01").mkdir(parents=True)
    (tmp_path / "output" / "2026-04-21_05").mkdir()
    assert studio_server.export_folder(today=datetime.date(2026, 4, 22)) == "2026-04-22_02"
    assert studio_server.export_folder(today=datetime.date(2026, 4, 23)) == "2026-04-23_01"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(port):
    return subprocess.Popen([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=ROOT)


def listening(port, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def test_the_acting_script_is_one_avatars_and_refuses_the_other_side():
    """액팅 is the character alone: a line said to it (the other side of a talk) is the 채팅's, not a script's."""
    import pytest
    selection = {"face": "face2"}
    _, script = studio_server.clean_script({"selection": selection, "script": {"lines": [{"text": "안녕!"}]}})
    assert script["lines"] == [{"speaker": "bot", "text": "안녕!"}]
    with pytest.raises(ValueError, match="one avatar"):
        studio_server.clean_script({"selection": selection, "script": {"lines": [
            {"speaker": "user", "text": "나 합격했어!"}, {"speaker": "bot", "text": "헉!"}]}})


def test_a_new_server_replaces_the_one_already_on_its_port():
    port = free_port()
    old = start_server(port)
    new = None
    try:
        assert listening(port)
        new = start_server(port)
        old.wait(timeout=30)  # the earlier server was stopped (it ran the pipeline as it was then)
        assert listening(port) and new.poll() is None  # the new one serves in its place
    finally:
        for proc in (old, new):
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait()


def test_the_server_holds_the_many_requests_a_page_opens_with():
    """The viewer opens with dozens of requests at once (the thumbnails, an avatar's parts): they wait in the server's
    queue till it takes them. With the queue as small as Python's own (5) the ones over it were reset, and the parts
    they were for went missing (tests/test_viewer.py)."""
    server = studio_server.bind(free_port())  # (not serving: every connection stays in the queue)
    conns = []
    try:
        for _ in range(64):
            conns.append(socket.create_connection(server.server_address, timeout=2))
    except OSError as e:
        raise AssertionError(f"the connection after {len(conns)} was refused: {e}") from e
    finally:
        for c in conns:
            c.close()
        server.server_close()


def test_a_port_held_by_another_program_is_left_alone():
    port = free_port()
    with socket.socket() as holder:  # this test process holds it: not a studio server, never stopped
        holder.bind(("127.0.0.1", port))
        holder.listen()
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "studio_server.py"), "--port", str(port)],
                              capture_output=True, text=True, timeout=30, cwd=ROOT)
    assert proc.returncode != 0
    assert f"port {port}" in proc.stderr and "Traceback" not in proc.stderr


def test_the_acting_reads_its_lines_with_the_acting_model(monkeypatch):
    """With the acting model on (ACTING_URL) the 액팅 tab's lines get its labels, each
    asked with the lines before it as what the same one said; a line with its emotion given keeps it; without the model
    the lines are as they were (the word rules)."""
    import chat_classify
    import fake_llm
    lines = [{"speaker": "bot", "text": "안녕! 나 생일 까먹었어…"}, {"speaker": "bot", "text": "괜찮아.", "emotion": "calm"},
             {"speaker": "bot", "text": "[윙크] 진짜야."}]
    monkeypatch.delenv("ACTING_URL", raising=False)
    assert studio_server.model_lines(lines) == (lines, False)
    url, seen, stop = fake_llm.start()
    try:
        chat_classify._cache.clear()
        monkeypatch.setenv("ACTING_URL", url)
        monkeypatch.setenv("ACTING_FORMAT", "v3")
        got, used = studio_server.model_lines(lines)
    finally:
        stop()
    assert used and [b["emotion"] for b in got[0]["beats"]] == ["joy", "sad"] and "beats" not in got[1]
    assert got[2]["text"] == "[윙크] 진짜야." and got[2]["beats"][0]["emotion"] == "joy"  # (asked without its tags)
    assert seen[1]["messages"][1]["content"].startswith("앞 대화:\n나: 안녕! 나 생일 까먹었어…\n나: 괜찮아.\n이번 메시지:\n1: 진짜야.")


def test_the_studio_says_which_models_act(tmp_path, monkeypatch):
    """GET /api/models: the acting model (ACTING_URL, its format) and the writer (WRITER_URL): none without a
    URL, down when it does not answer, else its file as the llama-server says (/props "model_path"): its name, its
    path in the repository or outside, its size; a server without /props: no name."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    model = tmp_path / "acting.gguf"
    model.write_bytes(b"x" * 1234)

    def serve(props):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                found = self.path == "/health" or (self.path == "/props" and props is not None)
                body = json.dumps(props if self.path == "/props" else {"status": "ok"}).encode()
                self.send_response(200 if found else 404)
                self.end_headers()
                self.wfile.write(body if found else b"")

            def log_message(self, *args):
                pass
        httpd = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{httpd.server_port}", httpd.shutdown

    monkeypatch.delenv("ACTING_URL", raising=False)
    monkeypatch.delenv("WRITER_URL", raising=False)
    none = studio_server.models_info()  # (and "load": 엔진 불러오기's, the files this Mac has: test_model_loader.py)
    assert {k: v for k, v in none.items() if k != "load"} == {"acting": {"state": "none"}, "writer": {"state": "none"}}
    assert "found" in none["load"]
    url, stop = serve({"model_path": str(model)})
    nameless, stop_nameless = serve(None)
    try:
        monkeypatch.setenv("ACTING_URL", url)
        monkeypatch.setenv("ACTING_FORMAT", "v4")
        monkeypatch.setenv("WRITER_URL", "http://127.0.0.1:9")
        got = studio_server.models_info()
        assert got["writer"] == {"state": "down", "url": "http://127.0.0.1:9"}
        acting = got["acting"]
        assert (acting["state"], acting["format"], acting["name"], acting["where"], acting["size"]) == \
            ("on", "v4", "acting.gguf", "outside", 1234) and acting["path"] == str(model)
        assert studio_server.model_info(nameless, "v2") == {"state": "on", "url": nameless, "format": "v2"}
    finally:
        stop()
        stop_nameless()


def test_an_export_the_mac_does_not_let_the_studio_write_says_where_to_allow_it(tmp_path, monkeypatch):
    """The app writes its exports in ~/Documents, which macOS asks the user to allow (EPERM till then): making the export
    folder, the day's folder or writing a Lottie or a GIF there answers what to turn on, naming the folder only."""
    import pathlib
    import pytest
    from PIL import Image
    out = tmp_path / "Avatar Studio" / "Exports"
    monkeypatch.setattr(studio_server, "OUTPUT_DIR", out)
    said = f"내보내기 폴더({out})에 쓸 수 없습니다. 시스템 설정 → 개인정보 보호 및 보안 → 파일 및 폴더에서 Avatar Studio의 '문서 폴더'를 켜 주세요."
    assert studio_server.export_denied() == said
    lottie = {"v": "5.7.0", "fr": 30, "ip": 0, "op": 60, "w": 545, "h": 763, "nm": "x", "assets": [],
              "layers": [{"ty": 3, "ind": 1, "ip": 0, "op": 60, "st": 0, "ks": {}}]}
    real_mkdir = pathlib.Path.mkdir

    def denied(*args, **kwargs):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(pathlib.Path, "mkdir", denied)  # (the export folder itself, then the day's)
    for ask in (studio_server.export_folder, lambda: studio_server.export_lottie({"motion": "idle", "lottie": lottie})):
        with pytest.raises(ValueError) as refused:
            ask()
        assert str(refused.value) == said
    real_mkdir(out.parent)  # (Documents' own folder there: the export folder is made, the day's is refused)
    monkeypatch.setattr(pathlib.Path, "mkdir", lambda self, *a, **k: real_mkdir(self, *a, **k)
                        if self == out else denied())
    with pytest.raises(ValueError) as refused:
        studio_server.export_folder()
    assert str(refused.value) == said and out.is_dir() and list(out.iterdir()) == []
    monkeypatch.setattr(pathlib.Path, "mkdir", real_mkdir)

    monkeypatch.setattr(pathlib.Path, "write_text", denied)  # (the Lottie's file)
    with pytest.raises(ValueError) as refused:
        studio_server.export_lottie({"motion": "idle", "lottie": lottie})
    assert str(refused.value) == said and list(out.iterdir()) == []  # (no empty dated folder)
    monkeypatch.setattr(studio_server, "gif_frames", lambda data: [Image.new("P", (4, 4))] * 2)
    monkeypatch.setattr(Image.Image, "save", denied)  # (the GIF's file)
    with pytest.raises(ValueError) as refused:
        studio_server.export_gif({"motion": "idle", "lottie": lottie})
    assert str(refused.value) == said and list(out.iterdir()) == []
    # (a write that fails for another reason says so as before)
    monkeypatch.setattr(pathlib.Path, "mkdir", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    with pytest.raises(ValueError, match="내보내기 폴더.*를 만들지 못했습니다"):
        studio_server.export_folder()


def test_the_rig_test_pages_hip_widths_are_kept_for_each_bottom(tmp_path, monkeypatch):
    """리깅 테스트's 엉덩이 폭: the mode a designer picks for a parts v2 bottom is written to the lab's file ("" takes it out)."""
    monkeypatch.setattr(studio_server, "HIP_WIDTHS", tmp_path / "hip_widths.json")
    assert studio_server.hip_widths() == {}
    assert studio_server.save_hip_width({"item": "bottom/bottom024", "mode": "orig"}) == {"bottom/bottom024": "orig"}
    studio_server.save_hip_width({"item": "bottom/bottom004", "mode": "half"})
    studio_server.save_hip_width({"item": "bottom/bottom024", "mode": ""})
    assert studio_server.hip_widths() == {"bottom/bottom004": "half"}
    # (as converted is a choice of its own: none written is the page's default, half)
    assert studio_server.save_hip_width({"item": "bottom/bottom001", "mode": "now"})["bottom/bottom001"] == "now"
    for bad in ({"item": "top/top001", "mode": "half"}, {"item": "bottom/bottom004", "mode": "wide"},
                {"item": "bottom/../x", "mode": "half"}, "half"):
        with pytest.raises(ValueError):
            studio_server.save_hip_width(bad)
    (tmp_path / "hip_widths.json").write_text('{"bottom/bottom001": "wide", "x": "half"')
    assert studio_server.hip_widths() == {}


def test_the_rig_test_page_saves_a_hip_width_over_http(server, tmp_path, monkeypatch):  # noqa: F811
    """The page's PUT and GET /api/rig-test/hips; a page of another site cannot write the file."""
    from test_motion_create_server import _raw
    monkeypatch.setattr(studio_server, "HIP_WIDTHS", tmp_path / "hip_widths.json")
    body = json.dumps({"item": "bottom/bottom024", "mode": "orig"}).encode()
    assert _raw(server, "PUT", "/api/rig-test/hips", body, {"Content-Type": "application/json",
                                                            "Origin": "http://evil.example"})[0] == 403
    assert not (tmp_path / "hip_widths.json").exists()
    assert _raw(server, "PUT", "/api/rig-test/hips", body, {"Content-Type": "application/json"}) == \
        (200, {"bottom/bottom024": "orig"})
    assert _raw(server, "GET", "/api/rig-test/hips") == (200, {"saved": {"bottom/bottom024": "orig"}, "canSave": True})
    assert _raw(server, "PUT", "/api/rig-test/hips", b'{"item": "bottom/x", "mode": "wide"}',
                {"Content-Type": "application/json"})[0] == 400
