#!/usr/bin/env bash
# engine/scripts/build-android.sh: the engine for Android -> engine/android/app (jniLibs, Kotlin bindings, assets)
#   --libs DIR: the libraries and the Kotlin bindings alone -> DIR/jniLibs, DIR/java (DIR: a whole path). The example
#               app and its assets are left as they are and the fixtures are not needed (tools/engine_package.py).
set -euo pipefail
LIBS=""
case "${1:-}" in
  "") ;;
  --libs) LIBS="${2:-}"; [[ "$LIBS" == /* && $# -eq 2 ]] || { echo "usage: $0 [--libs /whole/path]" >&2; exit 2; } ;;
  *) echo "usage: $0 [--libs /whole/path]" >&2; exit 2 ;;
esac
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export ANDROID_NDK_HOME="${ANDROID_NDK_HOME:-$ANDROID_HOME/ndk/$(ls "$ANDROID_HOME/ndk" | sort -V | tail -1)}"
APP=android/app/src/main
DEST="${LIBS:-$APP}"
if [ -z "$LIBS" ]; then
  # the fixtures first: nothing is built or deleted when they are missing
  for f in fixtures/out/bundle fixtures/out/planner/chat_samples.json; do
    if [ ! -e "$f" ]; then
      echo "engine/$f 가 없다. 먼저 engine/scripts/fixtures.sh 를 돌린다." >&2
      exit 1
    fi
  done
fi
cargo ndk -t arm64-v8a -t armeabi-v7a -t x86_64 -o "$DEST/jniLibs" build -p avatar-ffi --release
cargo build -p avatar-ffi --release
cargo run -p avatar-ffi --bin uniffi-bindgen -- generate --library target/release/libavatar_ffi.dylib --language kotlin --out-dir "$DEST/java"
if [ -n "$LIBS" ]; then
  echo "android: $DEST"
  exit 0
fi
rm -rf "$APP/assets/bundle" && mkdir -p "$APP/assets" && cp -R fixtures/out/bundle "$APP/assets/bundle"
rm -rf "$APP/assets/performances"  # the example no longer plays Python's plans: it plans on the device
cp fixtures/out/planner/chat_samples.json "$APP/assets/chat_samples.json"
echo "android: $APP"
