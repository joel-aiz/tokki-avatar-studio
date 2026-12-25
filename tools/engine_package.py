"""The studio's 패키지 tab: the engine built for iOS and Android and collected into one folder, to hand to an app.

usage: .venv/bin/python tools/engine_package.py [--platforms ios android] [--model [--no-model-file]] [--progress-json]
  -> build/engine_package/ (AVATAR_ENGINE_PACKAGE)
       ios/AvatarEngine/   the Swift package (Package.swift, AvatarFFI.xcframework, Sources): added to an app in Xcode
       ios/ActingModel/    with --model: the Swift package that runs the acting model (llama.xcframework)
       ios/models/         with --model: the model's own files, the Gemma 4 base (gemma4-e2b-Q6_K-p4-v82k.gguf, 2.09 GB)
                           and the acting adapter put on it (acting-gemma-c3e2-f16.gguf, 48 MB), from tokki-models'
                           output/ (the base) and output/lora/ (the adapter) (MODEL_PATH, else ../tokki-models; Git LFS there: `git lfs pull` in tokki-models
                           first). --no-model-file leaves them out, for an app that brings its own.
                           The model judges a message only with both: the package that runs it and its files
       ios/bundle/         the whole catalog's data the engine reads (pipeline/engine_bundle.py --all), and in v2/ the
                           kit and the items of parts v2 (tools/pose_rig_lab/v2_kit.js)
       android/jniLibs/    libavatar_ffi.so of arm64-v8a, armeabi-v7a and x86_64
       android/java/       the Kotlin bindings (uniffi/avatar_ffi/avatar_ffi.kt; they need net.java.dev.jna:jna)
       android/bundle/     the same data
       package.json        what was made: a platform's time, commit, item count and files with their sizes
       engine-app-guide.md how an app uses the engine and what an app does after a change (docs/engine-app-guide.md,
                           as it is when the package is made)

steps (the 패키지 tab's bar moves a step at a time, item by item within the bundle)
  bundle   pipeline/engine_bundle.py --all -> build/engine_bundle
  ios      engine/scripts/build-ios.sh (in place: engine/apple/AvatarEngine)
  llama    engine/scripts/build-llama-apple.sh (--model; nothing to do when the framework is there already)
  android  engine/scripts/build-android.sh --libs (the libraries and bindings alone: the example app is left alone)
  collect  the platforms' folders put together (the model's files copied here), then taken into the package
A platform's folder is replaced only when every step went through: a build that fails leaves the package of before.
A platform not asked for stays as it was made.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import user_motions  # noqa: E402  (the designer motions put into the release: the bundle holds them)

ENGINE = ROOT / "engine"
BUNDLE = ROOT / "build" / "engine_bundle"
OUT = Path(os.environ.get("AVATAR_ENGINE_PACKAGE") or ROOT / "build" / "engine_package")
# the model files the app and the studio use: tokki-models' output/ (Git LFS there)
OUTPUT = Path(os.environ.get("MODEL_PATH") or ROOT.parent / "tokki-models") / "output"
# the acting model the iOS example bundles: the base and the acting adapter put on it
MODELS = (OUTPUT / "gemma4-e2b-Q6_K-p4-v82k.gguf", OUTPUT / "lora" / "acting-gemma-c3e2-f16.gguf")
GUIDE = ROOT / "docs" / "engine-app-guide.md"  # how an app uses the engine and what changed: goes with the package

PLATFORMS = {"ios": "iOS", "android": "Android"}  # in the order they are built and shown
LABELS = {"bundle": "데이터 묶음 만들기", "ios": "iOS 엔진 빌드", "llama": "iOS 모델 실행기 빌드",
          "android": "Android 엔진 빌드", "collect": "모으기"}
# what the studio lists of a platform's folder (a folder: all that is in it)
LISTED = {"ios": ["AvatarEngine", "ActingModel", "models/*.gguf", "bundle"],
          "android": ["jniLibs/*/libavatar_ffi.so", "java/uniffi/avatar_ffi/avatar_ffi.kt", "bundle"]}
# not the app's: what Xcode and swift leave, and this repository's .gitignore (it names the built framework and the
# bindings: taken along, it would keep them out of the app's repository)
LEFT_OUT = shutil.ignore_patterns(".build", ".swiftpm", "xcuserdata", "DerivedData", ".DS_Store", ".gitignore")
BUNDLE_ITEM = re.compile(r"\s*(\d+)/(\d+) ")  # engine_bundle.py's line for an item: "  12/480 top/top003  3s"


def steps(platforms, model=False, model_file=False):
    """[(key, label)] of what a package of these platforms takes, in order; ValueError when it is no package.
    (The model's file adds no step: it is copied while collecting.)"""
    if not isinstance(platforms, (list, tuple)) or not platforms or not all(p in PLATFORMS for p in platforms):
        raise ValueError(f"platforms: some of {', '.join(PLATFORMS)}")
    if model and "ios" not in platforms:
        raise ValueError("the acting model is iOS's: --model needs ios")
    if model_file and not model:
        raise ValueError("the model's file goes with the model: it needs --model")
    keys = ["bundle"] + [key for key, on in (("ios", "ios" in platforms), ("llama", model),
                                              ("android", "android" in platforms)) if on] + ["collect"]
    return [(key, LABELS[key]) for key in keys]


def command(cmd, on_line, cwd=ROOT):
    """Run a build, each line it prints (errors too) given to on_line; RuntimeError with its last line when it fails."""
    proc = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, errors="replace", env={**os.environ, "PYTHONUNBUFFERED": "1"})
    last = ""
    for line in proc.stdout:
        line = line.rstrip()
        if line:
            last = line
            on_line(line)
    if proc.wait() != 0:
        raise RuntimeError(last or f"exit {proc.returncode}")


def size(path):
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file() and not p.is_symlink()) if path.is_dir() \
        else path.stat().st_size


def listed(folder, platform):
    return [{"path": path.relative_to(folder).as_posix(), "bytes": size(path)}
            for pattern in LISTED[platform] for path in sorted(folder.glob(pattern))]


def commit():
    proc = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT), capture_output=True, text=True)
    return proc.stdout.strip() if proc.returncode == 0 else ""


def check_model():
    """RuntimeError unless the model's files are there and are GGUF files (before `git lfs pull` each is a pointer, a
    few lines of text)."""
    for model in MODELS:
        try:
            with open(model, "rb") as f:
                gguf = f.read(4) == b"GGUF"
        except OSError:
            raise RuntimeError(f"연기 모델 파일이 없다: {model}. tokki-models(MODEL_PATH) 의 output/ 에 있다 — "
                               "tokki-models 를 옆에 받고 거기서 git lfs pull 을 돌린다.") from None
        if not gguf:
            raise RuntimeError(f"연기 모델 파일이 GGUF 가 아니다(Git LFS 포인터?): {model}. tokki-models 에서 git lfs pull 을 "
                               "돌린다.")


def copy_model(target):
    """The model's files into the folder: a clone (instant on APFS, no second 2 GB on the disk), else a plain copy."""
    target.mkdir(parents=True, exist_ok=True)
    for model in MODELS:
        if subprocess.run(["cp", "-cp", str(model), str(target / model.name)], capture_output=True).returncode != 0:
            shutil.copy2(model, target / model.name)


def info():
    """{"path", "platforms": {platform: {"at", "commit", "items", "seconds", "files", "userMotions", "model"?,
    "modelFile"?}}, "released", "leftOut"}: the package as it was last made (package.json), none made yet: no platforms;
    and the designer motions the next one would hold ("released": [{"name", "label"}]) and those marked for it that it
    would leave out ("leftOut": [{"name", "label", "why"}]), as user_motions.released says now."""
    try:
        made = json.loads((OUT / "package.json").read_text())
    except (OSError, ValueError):
        made = {"platforms": {}}
    motions, left = user_motions.released()
    labels = user_motions.labels()
    label = lambda name: labels.get(name, ("", name))[1]  # noqa: E731
    return {"path": str(OUT), **made, "released": [{"name": n, "label": label(n)} for n in motions],
            "leftOut": [{"name": n, "label": label(n), "why": why} for n, why in left.items()]}


def run(platforms, model=False, model_file=None, progress=None):
    """Build and collect the package -> what package.json says. model: the acting model on iOS, its runner and
    (model_file, when not said: as model) its file. progress(done, total, message, part, step): the steps done of
    all, a line of the step going, how far into it (0..1) and its name."""
    model_file = bool(model) if model_file is None else bool(model_file)
    plan = steps(platforms, model, model_file)
    platforms = [p for p in PLATFORMS if p in platforms]
    progress = progress or (lambda *a, **k: None)
    if model_file:
        check_model()  # (before the builds: not found out minutes later)
    started = time.time()
    work = OUT / ".making"  # (inside the package's folder: taking a platform in is a rename)
    shutil.rmtree(work, ignore_errors=True)

    def bundle(say):
        def item(line):
            at = BUNDLE_ITEM.match(line)
            say(line, int(at[1]) / int(at[2]) if at and int(at[2]) else 0.0)
        command([sys.executable, ROOT / "pipeline" / "engine_bundle.py", "--all", "--out", BUNDLE], item)
        say("파츠 v2 옷", 1.0)
        command(["node", ROOT / "tools" / "pose_rig_lab" / "v2_kit.js", BUNDLE / "v2"], lambda line: say(line, 1.0))

    def collect(say):
        for platform in platforms:
            stage = work / platform
            if platform == "ios":
                for name in ["AvatarEngine"] + (["ActingModel"] if model else []):
                    say(f"{PLATFORMS[platform]}: {name}")
                    shutil.copytree(ENGINE / "apple" / name, stage / name, symlinks=True, ignore=LEFT_OUT)
                if model_file:
                    say(f"{PLATFORMS[platform]}: 모델 파일 {', '.join(m.name for m in MODELS)}")
                    copy_model(stage / "models")
            say(f"{PLATFORMS[platform]}: 데이터 묶음")
            shutil.copytree(BUNDLE, stage / "bundle")
        for platform in platforms:  # every platform is whole: taken in
            shutil.rmtree(OUT / platform, ignore_errors=True)
            (work / platform).rename(OUT / platform)

    build = {"bundle": bundle,
             "ios": lambda say: command([ENGINE / "scripts" / "build-ios.sh"], say),
             "llama": lambda say: command([ENGINE / "scripts" / "build-llama-apple.sh"], say),
             "android": lambda say: command([ENGINE / "scripts" / "build-android.sh", "--libs", work / "android"], say),
             "collect": collect}
    try:
        for n, (key, label) in enumerate(plan):
            def say(message, part=0.0, n=n, label=label):
                progress(n, len(plan), message, part, label)
            say(label)
            try:
                build[key](say)
            except (RuntimeError, OSError) as e:
                raise RuntimeError(f"{label}: {e}") from None
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if GUIDE.exists():  # (after every step went through: a failed build leaves the guide of the package before)
        shutil.copyfile(GUIDE, OUT / GUIDE.name)
    made = info()["platforms"]
    manifest = json.loads((BUNDLE / "manifest.json").read_text())
    items = len(manifest.get("items", {}))
    users = sorted(n for n, e in manifest.get("motions", {}).items() if e.get("source") == "user")
    for platform in platforms:
        made[platform] = {"at": int(time.time()), "commit": commit(), "items": items, "userMotions": users,
                          "seconds": round(time.time() - started), "files": listed(OUT / platform, platform)}
        if platform == "ios":
            made[platform].update(model=bool(model), modelFile=model_file)
    result = {"platforms": {p: made[p] for p in PLATFORMS if p in made}}
    tmp = OUT / "package.json.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    tmp.replace(OUT / "package.json")
    progress(len(plan), len(plan), "패키지 완료", 0.0, "")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--platforms", nargs="+", choices=list(PLATFORMS), default=list(PLATFORMS))
    ap.add_argument("--model", action="store_true",
                    help="with iOS: the acting model too, the Swift package that runs it and the model's file")
    ap.add_argument("--no-model-file", action="store_true", help="with --model: without the model's files (the base, 2.09 GB, and the acting adapter, 48 MB)")
    ap.add_argument("--progress-json", action="store_true")
    args = ap.parse_args(argv)

    def progress(done, total, message, part=0.0, step=""):
        line = {"done": done, "total": total, "part": round(part, 4), "step": step, "message": message}
        print(json.dumps(line, ensure_ascii=False) if args.progress_json else f"[{done}/{total} {step}] {message}", flush=True)
    try:
        result = run(args.platforms, args.model, args.model and not args.no_model_file, progress)
    except (RuntimeError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    if args.progress_json:
        print(json.dumps({"result": result}, ensure_ascii=False), flush=True)
        return 0
    for platform, made in result["platforms"].items():
        print(f"{PLATFORMS[platform]} -> {OUT / platform} ({made['items']} items, {made['commit']})")
        for f in made["files"]:
            print(f"  {f['bytes'] / 1e6:8.1f} MB  {f['path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
