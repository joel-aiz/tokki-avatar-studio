#!/usr/bin/env bash
# Builds the Mac app (Apple Silicon, macOS 14+): dist/Avatar Studio-<YYYYMMDD>-<git short hash>.dmg.
#
# usage: ./app/build.sh [--dirty] [--no-login]
#
#   --no-login  the app asks for no Google sign-in (for tests inside the company: anyone who gets that .dmg can use it).
#               Its version ends in -nologin (the window's About, the .dmg's name), app/auth.config.json is neither needed
#               nor put in it, and app/build-flags.json says {"login": false}, which is the only thing that turns the
#               sign-in off in a packaged app (auth.loginRequired). Without it the flags file says {"login": true}.
#
#   0. app/auth.config.json (the sign-in settings: clientId, clientSecret, domains; git-ignored, sample: app/auth.config.sample.json)
#      exists and passes the app's own check (auth.loadConfig), else it stops (checked after the Apple Silicon and node_modules
#      checks, before the working tree of 1.). Not checked with --no-login
#   1. the working tree has no uncommitted change to a file git keeps (else it stops; --dirty builds it, "-dirty" in the
#      version); files git does not keep do not count (none goes in the app but the sign-in settings of 0.)
#   2. the version: <YYYYMMDD>-<git short hash>[-dirty], written to app/version.json (the window's About and APP_VERSION)
#   3. the Python of app/python.lock (python-build-standalone), downloaded once into app/build/cache/, its sha256 checked
#   4. requirements.txt into that Python from PyPI, binary wheels only (a package with no arm64 wheel stops the build), every
#      package at the version of app/python-constraints.txt (the last tested app's, what requirements.txt pulls in too),
#      pip given none of this Mac's pip settings (no PIP_* variable, no pip.conf)
#   5. the sources the app's server runs, from what git keeps (SOURCES below), into app/build/package/studio
#   6. no bytecode (__pycache__, .pyc) in either
#   7. electron-builder: the arm64 .app (app/electron-builder.yml, with the sign-in settings app/auth.config.json and the flags
#      app/build-flags.json; with --no-login a copy of that config without the settings line), python/ and studio/ as its
#      extra resources
#   8. every Mach-O in its Python signed ad hoc, then the app (no Developer ID: the first open needs 그래도 열기 in the system settings)
#   9. the .dmg (the app and a link to Applications) in dist/, then app/verify.sh on the app
#
# Needs: Node and app/node_modules (cd app && npm install), and the network on every build: pip asks PyPI each time
# (only the Python's archive is kept, in app/build/cache/).
set -euo pipefail

DIRTY=0
LOGIN=1
for arg in "$@"; do
  case "$arg" in
    --dirty) DIRTY=1 ;;
    --no-login) LOGIN=0 ;;
    *) echo "usage: $0 [--dirty] [--no-login]" >&2; exit 2 ;;
  esac
done

REPO="$(cd "$(dirname "$0")/.." && pwd)"
APPDIR="$REPO/app"
CACHE="$APPDIR/build/cache"
WORK="$APPDIR/build/package"
PYDIR="$WORK/python"
STUDIO="$WORK/studio"
DIST="$REPO/dist"
cd "$REPO"

step() { echo; echo "== $*"; }
die() { echo "build: $*" >&2; exit 1; }

[ "$(uname -m)" = arm64 ] || die "Apple Silicon에서 빌드합니다 (지금: $(uname -m))"
[ -x "$APPDIR/node_modules/.bin/electron-builder" ] || die "app/node_modules가 없습니다: cd app && npm install"
# (the sign-in settings go into the app, which asks for the sign-in at every start: git does not keep them, so a build without
# them stops here. Their content is never printed: the secret is in it. A --no-login build asks for no sign-in and has
# none of it)
if [ "$LOGIN" = 1 ]; then
  [ -f "$APPDIR/auth.config.json" ] || die "app/auth.config.json이 없습니다 (로그인 설정: docs/studio-app.md 「로그인 설정」, 로그인 없이 만들려면 --no-login)"
  (cd "$APPDIR" && node -e "require('./auth').loadConfig('auth.config.json')") >/dev/null 2>&1 \
    || die "app/auth.config.json이 올바르지 않습니다 (clientId · clientSecret · domains)"
fi

# ---------------------------------------------------------------- 1. the working tree, 2. the version
step "작업 트리"
changed=$(git status --porcelain --untracked-files=no)
if [ -n "$changed" ]; then
  echo "$changed"
  [ "$DIRTY" = 1 ] || die "커밋하지 않은 변경이 있습니다. 커밋하거나 --dirty로 빌드하세요"
fi
VERSION="$(date +%Y%m%d)-$(git rev-parse --short HEAD)"
[ -n "$changed" ] && VERSION="$VERSION-dirty"
# (a build without the sign-in says so in its version, the window's About and the .dmg's name: it must not pass for the company's)
[ "$LOGIN" = 0 ] && VERSION="$VERSION-nologin"
echo "version $VERSION"
printf '{"version": "%s"}\n' "$VERSION" >"$APPDIR/version.json"
# The build flags the app reads (auth.readBuildFlags): written on every build, so one build's flag never stays for the next.
# A packaged app is without the sign-in only when this file says login false.
if [ "$LOGIN" = 1 ]; then
  printf '{"login": true}\n' >"$APPDIR/build-flags.json"
else
  printf '{"login": false}\n' >"$APPDIR/build-flags.json"
fi

# ---------------------------------------------------------------- 3. the Python
step "Python (app/python.lock)"
URL=$(sed -n 's/^url=//p' "$APPDIR/python.lock")
SHA=$(sed -n 's/^sha256=//p' "$APPDIR/python.lock")
[[ "$URL" == https://* && "$SHA" =~ ^[0-9a-f]{64}$ ]] || die "app/python.lock에 url과 sha256이 없습니다"
TARBALL="$CACHE/$(basename "${URL//%2B/+}")"
mkdir -p "$CACHE"
sha_of() { shasum -a 256 "$1" | cut -d' ' -f1; }
if [ -f "$TARBALL" ] && [ "$(sha_of "$TARBALL")" = "$SHA" ]; then
  echo "cached $(basename "$TARBALL")"
else
  rm -f "$TARBALL" "$TARBALL.part"
  echo "downloading $URL"
  curl -fL --retry 3 --proto '=https' -o "$TARBALL.part" "$URL"
  got=$(sha_of "$TARBALL.part")
  [ "$got" = "$SHA" ] || { rm -f "$TARBALL.part"; die "sha256이 다릅니다: $got (python.lock: $SHA)"; }
  mv "$TARBALL.part" "$TARBALL"
fi
rm -rf "$PYDIR"
mkdir -p "$WORK"
tar -xzf "$TARBALL" -C "$WORK"  # (the archive's top folder is python/)
PY="$PYDIR/bin/python3"
[ -x "$PY" ] || die "$PY가 없습니다"
"$PY" -c "import platform, sys; assert platform.machine() == 'arm64', platform.machine(); print('Python', sys.version.split()[0])"

# ---------------------------------------------------------------- 4. the packages
step "패키지 (requirements.txt, app/python-constraints.txt, arm64 휠만)"
bin_before=$(ls "$PYDIR/bin")
# (pip with none of this Mac's settings: no PIP_* variable or pip.conf adds an index or changes what is taken; PyPI
# only. A proxy of the environment is kept)
proxy=()
for v in HTTPS_PROXY https_proxy HTTP_PROXY http_proxy NO_PROXY no_proxy; do
  [ -n "${!v:-}" ] && proxy+=("$v=${!v}")
done
env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME="$HOME" TMPDIR="${TMPDIR:-/tmp/}" PIP_CONFIG_FILE=/dev/null \
  PYTHONNOUSERSITE=1 ${proxy[@]+"${proxy[@]}"} \
  "$PY" -m pip install --index-url https://pypi.org/simple --only-binary=:all: --no-compile --disable-pip-version-check \
  --no-warn-script-location -r "$REPO/requirements.txt" -c "$APPDIR/python-constraints.txt"
# (the commands pip wrote in bin/ start with this Mac's path to the Python: the app runs none of them)
for f in $(ls "$PYDIR/bin"); do
  grep -qxF "$f" <<<"$bin_before" || rm -f "$PYDIR/bin/$f"
done
PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 "$PY" -I -B -c \
  "import numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools, pathops, anthropic; print('import ok')"

# ---------------------------------------------------------------- 5. the sources
# What the app's server reads and runs, of what git keeps (as the working tree has it):
#   pipeline/                  every module (the server imports most, runs catalog_rig.py and catalog_store.py)
#   tools/*.py                 studio_server.py and the tools it imports or runs (check_all, engine_package,
#                              fetch_catalog, timing_report, ...; all the top-level ones: small, none left out by mistake)
#   catalog/                   the studio's page and scripts, the settings and the first-load settings
#   tools/pose_rig_lab/        draft.py (the page with an outfit in it: 포즈별 보기 · 메모) and the outfits' saved values (*.json)
# Left out: catalog/model_contract, catalog/judge_eval (the acting model's data: its tools only), tools/joint_split
# (모아보기, not in the app), tools/judgment_sim, tools/*.js and its package files (node), and engine/, tests/, docs/,
# training/, parts/, reference/, output/, sets/, app/, the scripts and the documents of the repository.
step "소스 (app/build/package/studio)"
keep() {
  case "$1" in
    catalog/model_contract/* | catalog/judge_eval/*) return 1 ;;
    pipeline/* | catalog/*) return 0 ;;
    tools/pose_rig_lab/draft.py | tools/pose_rig_lab/*.json) return 0 ;;
    tools/*/*) return 1 ;;
    tools/*.py) return 0 ;;
  esac
  return 1
}
rm -rf "$STUDIO"
mkdir -p "$STUDIO"
count=0
while IFS= read -r -d '' rel; do
  keep "$rel" || continue
  [ -f "$rel" ] || continue  # (listed and deleted in the working tree)
  mkdir -p "$STUDIO/$(dirname "$rel")"
  cp -p "$rel" "$STUDIO/$rel"
  count=$((count + 1))
done < <(git ls-files -z)
echo "$count files: $(cd "$STUDIO" && ls | tr '\n' ' ')"
[ -f "$STUDIO/tools/studio_server.py" ] || die "tools/studio_server.py가 복사되지 않았습니다"

# ---------------------------------------------------------------- 6. no bytecode
find "$WORK" -name __pycache__ -type d -prune -exec rm -rf {} +
find "$WORK" -name '*.pyc' -type f -delete

# ---------------------------------------------------------------- 7. the .app
step "electron-builder (arm64 .app)"
OUT="$APPDIR/build/electron"
rm -rf "$OUT"
BUILDER_CONFIG=electron-builder.yml
if [ "$LOGIN" = 0 ]; then
  # (a --no-login build has no sign-in settings in it, even when app/auth.config.json is there: the same config without
  # that one files line. electron-builder reads its paths from the app folder it is run in, not from the config's)
  BUILDER_CONFIG=build/electron-builder.no-login.yml
  mkdir -p "$APPDIR/build"
  grep -vxF '  - auth.config.json' "$APPDIR/electron-builder.yml" >"$APPDIR/$BUILDER_CONFIG"
  ! grep -qxF '  - auth.config.json' "$APPDIR/$BUILDER_CONFIG" || die "$BUILDER_CONFIG still lists auth.config.json"
  grep -qxF '  - build-flags.json' "$APPDIR/$BUILDER_CONFIG" || die "$BUILDER_CONFIG does not list build-flags.json"
  cmp -s "$APPDIR/electron-builder.yml" "$APPDIR/$BUILDER_CONFIG" && die "$BUILDER_CONFIG is the same as electron-builder.yml"
fi
(cd "$APPDIR" && ./node_modules/.bin/electron-builder --mac dir --arm64 --config "$BUILDER_CONFIG" --publish never)
BUNDLE="$OUT/mac-arm64/Avatar Studio.app"
[ -d "$BUNDLE" ] || die "$BUNDLE가 없습니다"
RES="$BUNDLE/Contents/Resources"
# (the extra resources as they were made: electron-builder leaves nothing out of them)
for part in python studio; do
  if ! diff <(cd "$WORK/$part" && find . | sort) <(cd "$RES/$part" && find . | sort) >/dev/null; then
    diff <(cd "$WORK/$part" && find . | sort) <(cd "$RES/$part" && find . | sort) | head -20
    die "Resources/$part가 app/build/package/$part와 다릅니다"
  fi
done
min=$(/usr/libexec/PlistBuddy -c "Print :LSMinimumSystemVersion" "$BUNDLE/Contents/Info.plist")
[ "$min" = 14.0 ] || die "LSMinimumSystemVersion이 14.0이 아닙니다: $min"
# (the sentence macOS shows when the first export asks for the Documents folder: electron-builder.yml mac.extendInfo)
docs=$(/usr/libexec/PlistBuddy -c "Print :NSDocumentsFolderUsageDescription" "$BUNDLE/Contents/Info.plist" 2>/dev/null) || docs=
[ -n "$docs" ] || die "Info.plist에 NSDocumentsFolderUsageDescription이 없습니다"

# ---------------------------------------------------------------- 8. ad hoc signatures
step "서명 (ad hoc)"
signed=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    out=$(codesign --force --sign - --timestamp=none "$f" 2>&1) || die "서명하지 못했습니다: $out"
    signed=$((signed + 1))
  fi
done < <(find "$RES/python" -type f -print0)
echo "$signed Mach-O files in Resources/python"
out=$(codesign --force --deep --sign - --timestamp=none "$BUNDLE" 2>&1) || die "앱을 서명하지 못했습니다: $out"
codesign --verify --deep --strict "$BUNDLE"
echo "app signed"

# ---------------------------------------------------------------- 9. the .dmg, the check
step ".dmg"
DMG="$DIST/Avatar Studio-$VERSION.dmg"
STAGE="$APPDIR/build/dmg"
rm -rf "$STAGE"
mkdir -p "$STAGE" "$DIST"
ditto "$BUNDLE" "$STAGE/Avatar Studio.app"
ln -s /Applications "$STAGE/Applications"
rm -f "$DMG"
hdiutil create -quiet -volname "Avatar Studio" -srcfolder "$STAGE" -fs HFS+ -format UDZO -ov "$DMG"
rm -rf "$STAGE"
hdiutil verify "$DMG" >/dev/null
echo "$DMG"

step "확인 (app/verify.sh)"
"$APPDIR/verify.sh" "$BUNDLE" || { rm -f "$DMG"; die "verify.sh가 실패해 .dmg를 지웠습니다"; }

echo
echo "app  $(du -sh "$BUNDLE" | cut -f1)  $BUNDLE"
echo "dmg  $(du -sh "$DMG" | cut -f1)  $DMG"
