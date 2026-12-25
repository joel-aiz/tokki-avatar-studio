"""tools/engine_package.py and the studio's 패키지 tab: the engine built for iOS and Android, collected into one
folder for an app's developers. Nothing is compiled here: the builds are stood in for by ones that write the files
the real ones write."""
import importlib
import io
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import engine_package  # noqa: E402
import studio_server  # noqa: E402

CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
BUILDS = ("engine_bundle.py", "v2_kit.js", "build-ios.sh", "build-llama-apple.sh", "build-android.sh")


def write(path, text="x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def built(tmp_path, monkeypatch):
    """The engine, the bundle and the package in a folder of the test's, and builds that write what the real ones do.
    -> {"ran": the builds run in order, "fails": the builds to fail, "out": the package's folder}"""
    engine, bundle, out = tmp_path / "engine", tmp_path / "bundle", tmp_path / "package"
    monkeypatch.setattr(engine_package, "ENGINE", engine)
    monkeypatch.setattr(engine_package, "BUNDLE", bundle)
    monkeypatch.setattr(engine_package, "OUT", out)
    monkeypatch.setattr(engine_package, "MODELS", (tmp_path / "models" / "base.gguf", tmp_path / "models" / "adapter.gguf"))
    write(engine_package.MODELS[0], "GGUF the base's weights")
    write(engine_package.MODELS[1], "GGUF the adapter's weights")
    monkeypatch.setattr(engine_package, "GUIDE", tmp_path / "docs" / "engine-app-guide.md")
    write(engine_package.GUIDE, "# how an app uses the engine")
    state = {"ran": [], "fails": set(), "out": out, "lib": "so"}

    def command(cmd, on_line, **_):
        what = next(n for n in BUILDS if any(str(c).endswith(n) for c in cmd))
        state["ran"].append(what)
        if what in state["fails"]:
            on_line("error: could not compile `avatar-ffi`")
            raise RuntimeError("error: could not compile `avatar-ffi`")
        if what == "engine_bundle.py":
            on_line("  1/2 top/top003  0s")
            on_line("  2/2 hair/hair001  0s")
            write(bundle / "manifest.json", json.dumps({"items": {"top/top003": {}, "hair/hair001": {}}}))
            write(bundle / "items" / "top" / "top003.json", "{}")
        if what == "v2_kit.js":
            write(bundle / "v2" / "kit.json", "{}")
        if what == "build-ios.sh":
            pkg = engine / "apple" / "AvatarEngine"
            write(pkg / "Package.swift")
            write(pkg / "AvatarFFI.xcframework" / "ios-arm64" / "libavatar_ffi.a", "a" * 100)
            write(pkg / "Sources" / "AvatarEngine" / "avatar_ffi.swift")
            write(pkg / "Tests" / "AvatarEngineTests" / "EngineTests.swift")
            write(pkg / ".build" / "debug" / "junk")  # (what Xcode and swift leave beside the package)
            write(pkg / ".swiftpm" / "xcode" / "junk")
            write(pkg / ".gitignore", "AvatarFFI.xcframework/\n")  # (this repository's: the built files are not committed)
        if what == "build-llama-apple.sh":
            pkg = engine / "apple" / "ActingModel"
            write(pkg / "Package.swift")
            write(pkg / "llama.xcframework" / "Info.plist")
            write(pkg / ".build" / "junk")
        if what == "build-android.sh":
            libs = Path(cmd[cmd.index("--libs") + 1])
            write(libs / "jniLibs" / "arm64-v8a" / "libavatar_ffi.so", state["lib"])
            write(libs / "java" / "uniffi" / "avatar_ffi" / "avatar_ffi.kt")
        on_line(f"{what} done")

    monkeypatch.setattr(engine_package, "command", command)
    return state


def test_the_steps_are_the_bundle_what_was_picked_and_the_collecting():
    keys = lambda *a: [key for key, _ in engine_package.steps(*a)]  # noqa: E731
    assert keys(["ios"], False) == ["bundle", "ios", "collect"]
    assert keys(["android"], False) == ["bundle", "android", "collect"]
    assert keys(["android", "ios"], True) == ["bundle", "ios", "llama", "android", "collect"]


@pytest.mark.parametrize("platforms, model", [([], False), (["windows"], False), ("ios", False), (["android"], True)])
def test_nothing_to_build_an_unknown_platform_or_a_model_without_ios_is_refused(platforms, model):
    with pytest.raises(ValueError):
        engine_package.steps(platforms, model)


def test_the_models_file_without_the_model_is_refused():
    with pytest.raises(ValueError):
        engine_package.steps(["ios"], False, True)
    assert engine_package.steps(["ios"], True, True) == engine_package.steps(["ios"], True, False)  # (a copy: no step)


def test_each_platform_is_collected_with_the_whole_bundle_and_listed(built):
    result = engine_package.run(["ios", "android"])
    out = built["out"]
    assert built["ran"] == ["engine_bundle.py", "v2_kit.js", "build-ios.sh", "build-android.sh"]
    ios = out / "ios" / "AvatarEngine"
    assert (ios / "Package.swift").exists() and (ios / "Sources" / "AvatarEngine" / "avatar_ffi.swift").exists()
    assert (ios / "AvatarFFI.xcframework" / "ios-arm64" / "libavatar_ffi.a").exists()
    assert (ios / "Tests" / "AvatarEngineTests" / "EngineTests.swift").exists()  # (Package.swift names the test target)
    assert not (ios / ".build").exists() and not (ios / ".swiftpm").exists()
    assert not (ios / ".gitignore").exists()  # (it would keep the framework out of the app's repository)
    assert not (out / "ios" / "ActingModel").exists() and not (out / "ios" / "models").exists()  # the model: only when asked
    assert (out / "android" / "jniLibs" / "arm64-v8a" / "libavatar_ffi.so").exists()
    assert (out / "android" / "java" / "uniffi" / "avatar_ffi" / "avatar_ffi.kt").exists()
    for platform in ("ios", "android"):
        assert (out / platform / "bundle" / "v2" / "kit.json").exists()
        assert json.loads((out / platform / "bundle" / "manifest.json").read_text())["items"].keys() == {"top/top003", "hair/hair001"}
    # what was made: written beside the package, and what the studio shows
    assert json.loads((out / "package.json").read_text()) == result
    assert engine_package.info() == {"path": str(out), **result, "released": [], "leftOut": []}  # (no designer motion)
    made = result["platforms"]
    assert set(made) == {"ios", "android"} and made["ios"]["items"] == made["android"]["items"] == 2
    assert made["ios"]["model"] is False and made["ios"]["modelFile"] is False and made["ios"]["at"] > 0
    sizes = {f["path"]: f["bytes"] for f in made["ios"]["files"]}
    assert set(sizes) == {"AvatarEngine", "bundle"} and sizes["AvatarEngine"] >= 100  # a folder: all that is in it
    assert [f["path"] for f in made["android"]["files"]] == [
        "jniLibs/arm64-v8a/libavatar_ffi.so", "java/uniffi/avatar_ffi/avatar_ffi.kt", "bundle"]
    assert not [p for p in out.iterdir() if p.name not in ("ios", "android", "package.json", "engine-app-guide.md")]  # nothing half made left


def test_the_package_tab_lists_the_released_designer_motions(tmp_path, monkeypatch):
    sys.path.insert(0, str(ROOT / "tests"))
    import motion_edit
    import user_motions
    from motion_graphics_samples import flame, from_rest
    monkeypatch.setattr(user_motions, "USER_MOTIONS_DIR", tmp_path / "user_motions")
    plain, _ = motion_edit.clean_edit(from_rest(60), None)
    user_motions.save("u_rest", "가만히", "동작", motion_edit.build(plain, None, "u_rest"), plain, "", None, release=True)
    user_motions.save("u_kept", "보관", "동작", motion_edit.build(plain, None, "u_kept"), plain, "", None)
    drawn, _ = motion_edit.clean_edit({**from_rest(60), "graphics": [flame()]}, None)
    user_motions.save("u_flame", "불꽃", "동작", motion_edit.build(drawn, None, "u_flame"), drawn, "", None)
    path = tmp_path / "user_motions" / "u_flame.json"
    path.write_text(json.dumps({**json.loads(path.read_text()), "release": True}))  # (marked by hand)
    got = engine_package.info()
    assert got["released"] == [{"name": "u_rest", "label": "가만히"}]
    assert got["leftOut"] == [{"name": "u_flame", "label": "불꽃", "why": user_motions.RELEASE_GRAPHICS}]


def test_the_package_notes_the_designer_motions_it_holds(built, monkeypatch):
    plain = engine_package.command

    def command(cmd, on_line, **kw):
        plain(cmd, on_line, **kw)
        if any(str(c).endswith("engine_bundle.py") for c in cmd):
            manifest = engine_package.BUNDLE / "manifest.json"
            manifest.write_text(json.dumps({**json.loads(manifest.read_text()), "motions": {
                "smile": {"source": "code"}, "u_rest": {"source": "user"}}}))
    monkeypatch.setattr(engine_package, "command", command)
    made = engine_package.run(["ios", "android"])["platforms"]
    assert made["ios"]["userMotions"] == made["android"]["userMotions"] == ["u_rest"]


def test_the_guide_for_an_apps_developers_comes_with_the_package_as_it_is_now(built):
    """Who gets the package reads how to use it and what changed (docs/engine-app-guide.md): beside the platforms,
    and the guide of now even when only one platform is made again."""
    engine_package.run(["ios"])
    assert (built["out"] / "engine-app-guide.md").read_text() == "# how an app uses the engine"
    engine_package.GUIDE.write_text("# how an app uses the engine, and what changed")
    engine_package.run(["android"])
    assert (built["out"] / "engine-app-guide.md").read_text() == "# how an app uses the engine, and what changed"


def test_a_failed_build_leaves_the_guide_of_the_package_before(built):
    engine_package.run(["ios"])
    engine_package.GUIDE.write_text("# newer than the package")
    built["fails"].add("build-ios.sh")
    with pytest.raises(RuntimeError):
        engine_package.run(["ios"])
    assert (built["out"] / "engine-app-guide.md").read_text() == "# how an app uses the engine"


def test_the_acting_model_comes_with_its_runner_and_its_file(built):
    """The model on an iPhone takes both: the Swift package that runs it and the model's own files, the base and the
    acting adapter put on it."""
    result = engine_package.run(["ios"], model=True)
    assert built["ran"] == ["engine_bundle.py", "v2_kit.js", "build-ios.sh", "build-llama-apple.sh"]
    runner = built["out"] / "ios" / "ActingModel"
    assert (runner / "llama.xcframework" / "Info.plist").exists() and not (runner / ".build").exists()
    assert (built["out"] / "ios" / "models" / "base.gguf").read_text() == "GGUF the base's weights"
    assert (built["out"] / "ios" / "models" / "adapter.gguf").read_text() == "GGUF the adapter's weights"
    made = result["platforms"]["ios"]
    assert made["model"] is True and made["modelFile"] is True
    assert [f["path"] for f in made["files"]] == ["AvatarEngine", "ActingModel", "models/adapter.gguf", "models/base.gguf", "bundle"]


def test_the_models_file_is_left_out_when_the_app_brings_its_own(built):
    result = engine_package.run(["ios"], model=True, model_file=False)
    assert (built["out"] / "ios" / "ActingModel" / "Package.swift").exists()
    assert not (built["out"] / "ios" / "models").exists()
    made = result["platforms"]["ios"]
    assert made["model"] is True and made["modelFile"] is False


def test_the_models_come_from_tokki_models_output(monkeypatch, tmp_path):
    """The model files are tokki-models' output/ (MODEL_PATH, else the folder next to this repository)."""
    monkeypatch.setenv("MODEL_PATH", str(tmp_path))
    try:
        importlib.reload(engine_package)
        assert engine_package.MODELS == (tmp_path / "output" / "gemma4-e2b-Q6_K-p4-v82k.gguf",
                                         tmp_path / "output" / "lora" / "acting-gemma-c3e2-f16.gguf")
        monkeypatch.delenv("MODEL_PATH")
        importlib.reload(engine_package)
        assert engine_package.MODELS[0] == ROOT.parent / "tokki-models" / "output" / "gemma4-e2b-Q6_K-p4-v82k.gguf"
    finally:
        monkeypatch.delenv("MODEL_PATH", raising=False)
        importlib.reload(engine_package)


@pytest.mark.parametrize("which", [0, 1])
@pytest.mark.parametrize("content", [None, "version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 1300000000\n"])
def test_a_models_file_that_is_missing_or_no_gguf_stops_the_package_before_any_build(built, which, content):
    engine_package.MODELS[which].unlink()
    if content:
        write(engine_package.MODELS[which], content)
    with pytest.raises(RuntimeError, match=engine_package.MODELS[which].name) as e:
        engine_package.run(["ios"], model=True)
    assert "tokki-models" in str(e.value) and "git lfs pull" in str(e.value)  # (where to get it)
    assert built["ran"] == [] and not (built["out"] / "ios").exists()
    engine_package.run(["ios"], model=True, model_file=False)  # (without the file: nothing to miss)


def test_a_failed_build_leaves_the_package_of_before_and_says_which_step(built):
    before = engine_package.run(["ios", "android"])
    built["fails"].add("build-android.sh")
    with pytest.raises(RuntimeError, match="Android") as e:
        engine_package.run(["ios", "android"])
    assert "could not compile" in str(e.value)
    out = built["out"]
    assert json.loads((out / "package.json").read_text()) == before  # (the iOS build went through: still not taken)
    assert (out / "android" / "jniLibs" / "arm64-v8a" / "libavatar_ffi.so").exists()
    assert not [p for p in out.iterdir() if p.name not in ("ios", "android", "package.json", "engine-app-guide.md")]


def test_one_platform_made_again_leaves_the_other_as_it_was(built):
    before = engine_package.run(["ios", "android"])
    built["lib"] = "a newer build"
    after = engine_package.run(["android"])
    assert built["ran"][-3:] == ["engine_bundle.py", "v2_kit.js", "build-android.sh"]
    assert after["platforms"]["ios"] == before["platforms"]["ios"]
    assert (built["out"] / "ios" / "AvatarEngine" / "Package.swift").exists()
    assert (built["out"] / "android" / "jniLibs" / "arm64-v8a" / "libavatar_ffi.so").read_text() == "a newer build"


def test_progress_names_the_step_and_moves_item_by_item_within_the_bundle(built):
    said = []
    engine_package.run(["ios"], progress=lambda done, total, message, part=0.0, step="": said.append(
        (done, total, round(part, 2), step, message)))
    assert {s[1] for s in said} == {3}  # the bundle, the iOS build, the collecting
    assert [s[0] for s in said] == sorted(s[0] for s in said) and said[-1][0] == 3  # never back, the last: all done
    labels = [label for _, label in engine_package.steps(["ios"], False)]
    assert [s[3] for s in said if s[0] < 3] == sorted((s[3] for s in said if s[0] < 3), key=labels.index)
    assert (0, 3, 0.5, labels[0], "  1/2 top/top003  0s") in said  # half the items: half the step
    assert (1, 3, 0.0, labels[1], "build-ios.sh done") in said  # a build's lines are passed on as they come


def test_the_command_line_prints_progress_and_the_result_as_json_lines(built, capsys):
    assert engine_package.main(["--platforms", "android", "--progress-json"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert lines[-1] == {"result": json.loads((built["out"] / "package.json").read_text())}
    assert all(set(line) == {"done", "total", "part", "step", "message"} for line in lines[:-1])
    built["fails"].add("engine_bundle.py")
    assert engine_package.main(["--platforms", "android", "--progress-json"]) == 1
    assert "could not compile" in capsys.readouterr().err


def test_the_command_lines_model_brings_its_file_unless_told_not_to(built, capsys):
    assert engine_package.main(["--platforms", "ios", "--model"]) == 0
    assert (built["out"] / "ios" / "models" / "base.gguf").exists()
    assert engine_package.main(["--platforms", "ios", "--model", "--no-model-file"]) == 0
    assert (built["out"] / "ios" / "ActingModel").exists() and not (built["out"] / "ios" / "models").exists()
    capsys.readouterr()


# ---------------------------------------------------------------------------------------------- the studio's server

def test_a_package_request_names_known_platforms_and_the_model_only_with_ios():
    # the model: with its file, unless the request says not
    assert studio_server.clean_package({"platforms": ["android", "ios"], "model": True}) == (
        {"platforms": ["ios", "android"], "model": True, "modelFile": True}, "엔진 패키지: iOS, Android, 연기 모델(파일 포함)")
    assert studio_server.clean_package({"platforms": ["ios"], "model": True, "modelFile": False}) == (
        {"platforms": ["ios"], "model": True, "modelFile": False}, "엔진 패키지: iOS, 연기 모델")
    assert studio_server.clean_package({"platforms": ["android"]}) == (
        {"platforms": ["android"], "model": False, "modelFile": False}, "엔진 패키지: Android")
    for body in (None, {}, {"platforms": []}, {"platforms": ["ios; rm -rf /"]}, {"platforms": "ios"},
                 {"platforms": ["android"], "model": True}, {"platforms": ["ios"], "modelFile": True}):
        with pytest.raises(ValueError):
            studio_server.clean_package(body)


class FakeProcess:
    def __init__(self, lines, code=0, err=""):
        self.stdout, self.stderr, self.returncode = iter(lines), io.StringIO(err), code

    def wait(self):
        return self.returncode


def test_the_server_follows_a_package_build_line_by_line():
    """The build's lines as the job's step, share done and log; its last line as the job's result."""
    job = {"check": {"platforms": ["ios"], "model": True, "modelFile": False}}
    seen, ran = [], []
    lines = [json.dumps({"done": 1, "total": 4, "part": 0.5, "step": "iOS 엔진 빌드", "message": "Compiling tiny-skia"}) + "\n",
             "not json\n", json.dumps({"result": {"platforms": {"ios": {}}}}) + "\n"]

    def popen(cmd, **_):
        ran.append(cmd)
        return FakeProcess(lines)

    result = studio_server.run_package(job, lambda done, total, message: seen.append((done, total, message)), popen=popen)
    assert result == {"platforms": {"ios": {}}}
    assert job["step"] == "iOS 엔진 빌드" and job["fraction"] == pytest.approx(1.5 / 4)
    assert seen == [(1, 4, "Compiling tiny-skia")]
    assert ran[0][1].endswith("engine_package.py")
    assert ran[0][2:] == ["--progress-json", "--platforms", "ios", "--model", "--no-model-file"]
    job["check"]["modelFile"] = True
    studio_server.run_package(job, lambda *a: None, popen=popen)
    assert ran[1][2:] == ["--progress-json", "--platforms", "ios", "--model"]


def test_a_package_build_that_fails_fails_the_job_with_its_last_words():
    job = {"check": {"platforms": ["android"], "model": False, "modelFile": False}}
    with pytest.raises(RuntimeError, match="Android 엔진 빌드: error: could not compile"):
        studio_server.run_package(job, lambda *a: None, popen=lambda cmd, **_: FakeProcess(
            [], code=1, err="Traceback ...\nAndroid 엔진 빌드: error: could not compile\n"))


@pytest.mark.skipif(not CHROME.exists() or not shutil.which("node"), reason="needs Chrome and node")
def test_the_package_tab_shows_the_build_going_and_what_was_made(built, tmp_path):
    """A package made beforehand is listed when the tab is opened; a build started there is followed step by step
    (the job's answers are the test's, nothing is built) and the package shown again when it ends."""
    from test_viewer import run_server
    import motion_edit
    import user_motions
    from motion_graphics_samples import from_rest
    made = tmp_path / "user_motions"  # (a designer motion put into the release: the tab lists it before a build)
    plain, _ = motion_edit.clean_edit(from_rest(60), None)
    old = user_motions.USER_MOTIONS_DIR
    user_motions.USER_MOTIONS_DIR = made
    try:
        user_motions.save("u_rest", "가만히", "동작", motion_edit.build(plain, None, "u_rest"), plain, "", None, release=True)
    finally:
        user_motions.USER_MOTIONS_DIR = old
    engine_package.run(["ios", "android"])
    for url in run_server(tmp_path / "rigged", {"AVATAR_ENGINE_PACKAGE": str(built["out"]), "AVATAR_ENGINE_BUILD": "1",
                                                "AVATAR_USER_MOTIONS_DIR": str(made)}):
        out = subprocess.run(["node", str(ROOT / "tests" / "viewer_package_tab.js"), url], check=True,
                             capture_output=True, text=True, cwd=ROOT, timeout=120).stdout
        shown = json.loads(out)
        break
    assert shown["errors"] == []
    assert shown["listed"] == ["iOS", "Android"] and str(built["out"]) in shown["path"]
    assert "jniLibs/arm64-v8a/libavatar_ffi.so" in shown["files"] and "AvatarEngine" in shown["files"]
    assert "디자이너 모션 0개" in shown["files"]  # (the package made: the fake bundle holds none)
    assert shown["userMotions"] == "엔진에 넣을 디자이너 모션 1개: 가만히", shown["userMotions"]
    # Android unticked, the model ticked: its file's box ticked with it
    assert shown["asked"] == {"platforms": ["ios"], "model": True, "modelFile": True}
    assert shown["modelOffWithoutIos"] is True  # the model's box: only with iOS
    assert shown["fileOffWithoutModel"] is True  # its file's box: only with the model
    assert shown["askedWithoutFile"] == {"platforms": ["ios"], "model": True, "modelFile": False}
    assert shown["going"]["disabled"] is True and shown["going"]["bar"] == "38%"  # 1.5 of 4 steps
    assert "iOS 엔진 빌드" in shown["going"]["message"] and "Compiling tiny-skia" in shown["going"]["log"]
    assert shown["done"]["disabled"] is False and shown["done"]["bar"] == "100%"
    assert "could not compile" in shown["failed"]["note"] and shown["failed"]["disabled"] is False
