#!/usr/bin/env bash
# engine/scripts/build-ios.sh: the engine for iOS -> engine/apple/AvatarEngine (AvatarFFI.xcframework + Swift)
set -euo pipefail
cd "$(dirname "$0")/.."
cargo build -p avatar-ffi --lib --release --features gpu --target aarch64-apple-ios
cargo build -p avatar-ffi --lib --release --features gpu --target aarch64-apple-ios-sim
cargo build -p avatar-ffi --lib --release --features gpu   # (the host library the bindings are read from)
OUT=apple/AvatarEngine
GEN=target/uniffi-swift
rm -rf "$GEN" "$OUT/AvatarFFI.xcframework" && mkdir -p "$GEN/include" "$OUT/Sources/AvatarEngine"
cargo run -p avatar-ffi --bin uniffi-bindgen -- generate --library target/release/libavatar_ffi.dylib --language swift --out-dir "$GEN"
cp "$GEN/avatar_ffiFFI.h" "$GEN/include/"
cp "$GEN/avatar_ffiFFI.modulemap" "$GEN/include/module.modulemap"
xcodebuild -create-xcframework \
  -library target/aarch64-apple-ios/release/libavatar_ffi.a -headers "$GEN/include" \
  -library target/aarch64-apple-ios-sim/release/libavatar_ffi.a -headers "$GEN/include" \
  -output "$OUT/AvatarFFI.xcframework"
cp "$GEN/avatar_ffi.swift" "$OUT/Sources/AvatarEngine/avatar_ffi.swift"
echo "ios: $OUT"
