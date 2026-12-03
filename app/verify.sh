#!/usr/bin/env bash
# Checks a built Avatar Studio.app: its signature, its Python's packages, its server started from its own Python and
# sources as the app starts it, what must not be in it, its size. Exit 0 when all pass, else 1.
#
# usage: ./app/verify.sh "dist/Avatar Studio.app"     (build.sh runs it on the .app it made)
#
# Nothing is written in the bundle: the server writes into a temporary data folder, and Python writes no bytecode.
set -u

if [ $# -ne 1 ] || [ ! -d "$1" ]; then
  echo "usage: $0 <path to Avatar Studio.app>" >&2
  exit 1
fi
APP="$(cd "$1" && pwd)"
RES="$APP/Contents/Resources"
PY="$RES/python/bin/python3"
STUDIO="$RES/studio"
FAILED=0

pass() { echo "  ok    $*"; }
fail() { echo "  FAIL  $*"; FAILED=1; }

# The app's Python with nothing of this shell's: no bytecode written, no user site-packages, no PYTHON* of here.
py() {
  env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME="${VERIFY_HOME:-$HOME}" PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
    "$PY" -I -B "$@"
}

echo "== $APP"

# (a) the signature: every executable and library, the app last (ad hoc)
echo "-- signature"
if out=$(codesign --verify --deep --strict "$APP" 2>&1); then
  pass "codesign --verify --deep --strict"
else
  fail "codesign --verify --deep --strict: $out"
fi
unsigned=0
while IFS= read -r -d '' f; do
  if file -b "$f" | grep -q "Mach-O"; then
    codesign --verify --strict "$f" >/dev/null 2>&1 || { fail "not signed: ${f#"$APP"/}"; unsigned=$((unsigned + 1)); }
  fi
done < <(find "$RES/python" -type f \( -perm -u+x -o -name '*.so' -o -name '*.dylib' \) -print0 2>/dev/null)
[ "$unsigned" -eq 0 ] && [ -d "$RES/python" ] && pass "every Mach-O in Resources/python is signed"

# (b) the packages the studio needs, imported by the app's Python
echo "-- python"
if [ ! -x "$PY" ]; then
  fail "no Python: ${PY#"$APP"/}"
else
  if out=$(py -c "import sys, numpy, scipy, cv2, PIL, resvg_py, rlottie_python, svgpathtools, pathops, anthropic; print(sys.version.split()[0])" 2>&1); then
    pass "Python $out: numpy scipy cv2 PIL resvg_py rlottie_python svgpathtools pathops anthropic"
  else
    fail "import: $out"
  fi
  # (the catalog's download is https through urllib: the app's OpenSSL must find certificates without the network)
  if out=$(py -c "import ssl; n = ssl.create_default_context().cert_store_stats()['x509_ca']; assert n > 0, n; print(n)" 2>&1); then
    pass "https certificates: $out"
  else
    fail "https certificates: $out"
  fi
fi

# The version the build wrote (app.asar/version.json: what the window's main.js reads and gives the server).
VERSION=$(py - "$RES/app.asar" <<'EOF' 2>/dev/null
import json, struct, sys
with open(sys.argv[1], "rb") as f:
    head = f.read(16)
    size = struct.unpack("<I", head[4:8])[0]          # the header's pickle
    length = struct.unpack("<I", head[12:16])[0]      # its JSON string
    header = json.loads(f.read(length))
    entry = header["files"]["version.json"]
    f.seek(8 + size + int(entry["offset"]))
    print(json.loads(f.read(entry["size"]))["version"])
EOF
)
if [[ "$VERSION" =~ ^[0-9]{8}-[0-9a-f]{7,}(-dirty)?(-nologin)?$ ]]; then
  pass "version $VERSION (app.asar/version.json)"
else
  fail "no version in app.asar/version.json: '$VERSION'"
fi

# (c) the server from the app's Python and sources, as the app starts it (AVATAR_APP=1, a data and an export folder
# of its own, the environment of an app opened from Finder), answering the pages the window opens first
echo "-- server"
TMP=$(mktemp -d "${TMPDIR:-/tmp}/avatar-verify.XXXXXX")
SERVER=""
cleanup() {
  if [ -n "$SERVER" ] && kill -0 "$SERVER" 2>/dev/null; then
    kill -TERM -- "-$SERVER" 2>/dev/null || kill -TERM "$SERVER" 2>/dev/null
    for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$SERVER" 2>/dev/null || break; sleep 0.3; done
    kill -KILL -- "-$SERVER" 2>/dev/null || kill -KILL "$SERVER" 2>/dev/null
  fi
  rm -rf "$TMP"
}
trap cleanup EXIT
DATA="$TMP/Application Support/Avatar Studio"
EXPORTS="$TMP/Documents/Avatar Studio/Exports"
VERIFY_HOME="$TMP/home"
mkdir -p "$DATA" "$EXPORTS" "$VERIFY_HOME"
PORT=$(py -c "import socket; s = socket.socket(); s.bind(('127.0.0.1', 0)); print(s.getsockname()[1])")
LOG="$TMP/server.log"
if [ -x "$PY" ] && [ -f "$STUDIO/tools/studio_server.py" ]; then
  set -m  # (its own process group: stopped with what it started)
  (cd "$STUDIO" && exec env -i PATH=/usr/bin:/bin:/usr/sbin:/sbin HOME="$VERIFY_HOME" TMPDIR="$TMP/" \
    AVATAR_APP=1 AVATAR_DATA_DIR="$DATA" AVATAR_OUTPUT_DIR="$EXPORTS" APP_VERSION="$VERSION" \
    PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 PYTHONUNBUFFERED=1 \
    "$PY" "$STUDIO/tools/studio_server.py" --port "$PORT") >"$LOG" 2>&1 &
  SERVER=$!
  disown "$SERVER"  # (its end, by cleanup, is not a job to report)
  set +m
  started=$(date +%s)
  up=0
  for _ in $(seq 1 300); do
    kill -0 "$SERVER" 2>/dev/null || break
    if [ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/api/catalogs")" = 200 ]; then up=1; break; fi
    sleep 0.3
  done
  if [ "$up" = 1 ]; then
    pass "server answered in $(( $(date +%s) - started )) s"
    for path in /viewer.html /app-mode.js /api/catalogs; do
      code=$(curl -s -o "$TMP/answer" -w '%{http_code}' "http://127.0.0.1:$PORT$path")
      [ "$code" = 200 ] && pass "GET $path 200" || fail "GET $path $code"
      [ "$path" = /app-mode.js ] && cp "$TMP/answer" "$TMP/app-mode.js"
    done
    if [ -n "$VERSION" ] && grep -qF "\"version\": \"$VERSION\"" "$TMP/app-mode.js" 2>/dev/null; then
      pass "/app-mode.js: $(tr -d '\n' <"$TMP/app-mode.js")"
    else
      fail "/app-mode.js has not the version '$VERSION': $(cat "$TMP/app-mode.js" 2>/dev/null)"
    fi
  else
    fail "the server did not answer /api/catalogs; its log:"
    tail -30 "$LOG" | sed 's/^/        /'
  fi
  if grep -qE "Traceback|PermissionError|Read-only" "$LOG"; then
    fail "the server's log has an error:"
    tail -30 "$LOG" | sed 's/^/        /'
  fi
else
  fail "no server to start: ${STUDIO#"$APP"/}/tools/studio_server.py"
fi
cleanup
SERVER=""
trap - EXIT

# (d) what must not be in the bundle: this Mac's work and settings, bytecode, the tools' Chrome
echo "-- contents"
found=$( {
  find "$APP" \( -name '.env.local' -o -name '__pycache__' -o -name '*.pyc' -o -path '*/node_modules/puppeteer*' \) -print
  for name in catalogs build user_motions sets output catalog/rigged; do
    [ -e "$STUDIO/$name" ] && echo "$STUDIO/$name"
  done
} 2>/dev/null)
asar_found=$(py - "$RES/app.asar" <<'EOF' 2>&1
import json, struct, sys
with open(sys.argv[1], "rb") as f:
    head = f.read(16)
    header = json.loads(f.read(struct.unpack("<I", head[12:16])[0]))
def walk(node, prefix):
    for name, entry in node.get("files", {}).items():
        path = f"{prefix}{name}"
        if name == ".env.local" or name == "node_modules":
            print(f"app.asar/{path}")
        walk(entry, path + "/")
walk(header, "")
EOF
)
if [ -z "$found$asar_found" ]; then
  pass "no .env.local, catalogs/, build/, user_motions/, sets/, output/, __pycache__, node_modules in the bundle"
else
  while IFS= read -r line; do [ -n "$line" ] && fail "in the bundle: ${line#"$APP"/}"; done <<<"$found"$'\n'"$asar_found"
fi
# (the server run above left the bundle as it was: its seal still holds)
if out=$(codesign --verify --deep --strict "$APP" 2>&1); then
  pass "the bundle is as signed after the server ran"
else
  fail "the bundle changed after the server ran: $out"
fi

# (f) the sign-in: the build flags say whether the app asks for it ({"login": true}, or {"login": false} in a --no-login build,
# whose version ends in -nologin), and the files it needs are inside app.asar (the names only: the settings file holds the
# company's secret and is never read here; a --no-login build must not have it)
echo "-- login"
asar_info=$(py - "$RES/app.asar" <<'EOF' 2>&1
import json, struct, sys
with open(sys.argv[1], "rb") as f:
    head = f.read(16)
    size = struct.unpack("<I", head[4:8])[0]          # the header's pickle
    length = struct.unpack("<I", head[12:16])[0]      # its JSON string
    header = json.loads(f.read(length))
    entry = header.get("files", {}).get("build-flags.json")
    flags = ""
    if entry is not None and "files" not in entry:
        f.seek(8 + size + int(entry["offset"]))
        flags = f.read(int(entry["size"])).decode("utf-8", "replace").strip()
print("flags " + flags.replace("\n", " "))
def walk(node, prefix):
    for name, entry in node.get("files", {}).items():
        path = f"{prefix}{name}"
        if "files" not in entry:
            print(path)
        walk(entry, path + "/")
walk(header, "")
EOF
)
flags=$(sed -n 's/^flags //p' <<<"$asar_info")
asar_files=$(grep -v '^flags ' <<<"$asar_info")
case "$flags" in
  '{"login": true}') login_mode=login ;;
  '{"login": false}') login_mode=nologin ;;
  *) login_mode=; fail "app.asar/build-flags.json is missing or is not {\"login\": true} or {\"login\": false}: '$flags'" ;;
esac
if [ -n "$login_mode" ]; then
  version_mode=login
  [[ "$VERSION" == *-nologin ]] && version_mode=nologin
  if [ "$login_mode" = "$version_mode" ]; then
    pass "build flags $flags (version $VERSION)"
  else
    fail "build flags $flags do not go with the version '$VERSION' (-nologin goes with {\"login\": false})"
  fi
  login_missing=0
  for name in auth.js gate.js pages/login.html; do
    if ! grep -qxF "$name" <<<"$asar_files"; then
      fail "app.asar has no $name"
      login_missing=1
    fi
  done
  if [ "$login_mode" = login ]; then
    grep -qxF auth.config.json <<<"$asar_files" || { fail "app.asar has no auth.config.json"; login_missing=1; }
  else
    grep -qxF auth.config.json <<<"$asar_files" && { fail "a --no-login build has the sign-in settings auth.config.json in app.asar"; login_missing=1; }
  fi
  [ "$login_missing" -eq 0 ] && pass "app.asar has auth.js gate.js pages/login.html$([ "$login_mode" = login ] && echo ' auth.config.json' || echo ' and no auth.config.json')"
fi

# (e) the size
echo "-- size"
echo "  app        $(du -sh "$APP" | cut -f1)"
echo "  python     $(du -sh "$RES/python" 2>/dev/null | cut -f1)"
echo "  studio     $(du -sh "$STUDIO" 2>/dev/null | cut -f1)"

if [ "$FAILED" = 0 ]; then
  echo "== verify: all passed"
else
  echo "== verify: FAILED"
fi
exit "$FAILED"
