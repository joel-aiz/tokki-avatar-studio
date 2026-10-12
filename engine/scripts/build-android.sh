#!/usr/bin/env bash
# engine/scripts/build-android.sh: the engine for Android -> engine/android/app (jniLibs, Kotlin bindings, assets)
set -euo pipefail
cd "$(dirname "$0")/.."
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export ANDROID_NDK_HOME="${ANDROID_NDK_HOME:-$ANDROID_HOME/ndk/$(ls "$ANDROID_HOME/ndk" | sort -V | tail -1)}"
APP=android/app/src/main
# the fixtures first: nothing is built or deleted when they are missing
for f in fixtures/out/bundle fixtures/out/planner/chat_samples.json; do
  if [ ! -e "$f" ]; then
    echo "engine/$f 가 없다. 먼저 engine/scripts/fixtures.sh 를 돌린다." >&2
    exit 1
  fi
done
cargo ndk -t arm64-v8a -t armeabi-v7a -t x86_64 -o "$APP/jniLibs" build -p avatar-ffi --release
cargo build -p avatar-ffi --release
cargo run -p avatar-ffi --bin uniffi-bindgen -- generate --library target/release/libavatar_ffi.dylib --language kotlin --out-dir "$APP/java"
rm -rf "$APP/assets/bundle" && mkdir -p "$APP/assets" && cp -R fixtures/out/bundle "$APP/assets/bundle"
rm -rf "$APP/assets/performances"  # the example no longer plays Python's plans: it plans on the device
cp fixtures/out/planner/chat_samples.json "$APP/assets/chat_samples.json"
echo "android: $APP"
