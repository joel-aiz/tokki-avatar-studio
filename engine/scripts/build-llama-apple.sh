#!/usr/bin/env bash
# engine/scripts/build-llama-apple.sh: llama.cpp for iOS, the iOS simulator and macOS
#   -> engine/apple/ActingModel/llama.xcframework (not committed; the Swift package ActingModel links it)
# Does nothing when the framework of the pinned commit is already there. Otherwise downloads that one commit of llama.cpp
# into engine/build/llama.cpp (git fetch from GitHub; once: later builds work offline) and builds it with that repository's
# own build-xcframework.sh (a few minutes; needs Xcode and cmake).
set -euo pipefail
cd "$(dirname "$0")/.."

# the version of the studio's llama-server that recorded engine/fixtures/judge_recorded.json — keep the two the same;
# the record's `server.version` says which (Homebrew's llama.cpp 0.4.0: build 10809, commit 5266f24da, tag b10809).
# Built from the same commit, the device computes a token's probability to the last bit as the studio does; another
# commit's arithmetic moves it in the third decimal (the package's test says which of the two it found).
STUDIO_LLAMA_COMMIT=5266f24da75dc449bd56cbed7addb9c8e4a6a73e
REPO=https://github.com/ggml-org/llama.cpp
OUT=apple/ActingModel/llama.xcframework
STAMP=apple/ActingModel/llama.xcframework.commit   # which commit the framework in place was built from (the test reads it)
SRC=build/llama.cpp

[ $# -eq 0 ] || { echo "usage: $0" >&2; exit 2; }

# (a framework whose simulator slice is still arm64 + x86_64, as this script made it before, is made again: see below)
if [ -f "$OUT/Info.plist" ] && [ -d "$OUT/ios-arm64-simulator" ] && [ "$(cat "$STAMP" 2>/dev/null)" = "$STUDIO_LLAMA_COMMIT" ]; then
  echo "llama: $OUT is already there (llama.cpp ${STUDIO_LLAMA_COMMIT:0:7}); delete it to make it again"
  exit 0
fi

for tool in git cmake xcodebuild; do
  command -v "$tool" >/dev/null || { echo "llama: '$tool' is needed to build llama.cpp (Xcode and 'brew install cmake')" >&2; exit 1; }
done
# (git on the clone and nothing else: a plain `git -C` would work on this repository when the clone's .git is missing or broken)
llama_git() { git --git-dir="$SRC/.git" --work-tree="$SRC" "$@"; }
if ! llama_git cat-file -e "$STUDIO_LLAMA_COMMIT^{commit}" 2>/dev/null; then
  mkdir -p "$SRC"
  [ -d "$SRC/.git" ] || { git init -q "$SRC" && llama_git remote add origin "$REPO"; }
  echo "llama: downloading llama.cpp $STUDIO_LLAMA_COMMIT from $REPO into engine/$SRC ..."
  llama_git fetch -q --depth 1 origin "$STUDIO_LLAMA_COMMIT" || {
    echo "llama: could not download llama.cpp ${STUDIO_LLAMA_COMMIT:0:7} from $REPO." >&2
    echo "       The network is needed once, to put the sources in engine/$SRC; after that the build works offline." >&2
    echo "       Without the network: put a llama.xcframework built from that commit at engine/$OUT and write the" >&2
    echo "       full commit ($STUDIO_LLAMA_COMMIT) into engine/$STAMP." >&2
    exit 1
  }
fi
llama_git checkout -q --detach "$STUDIO_LLAMA_COMMIT"

# The simulator's slice is built for arm64 alone. llama.cpp's script builds it for arm64 and x86_64 at once, and its CPU
# code then cannot tell which processor it is for and is compiled without NEON ("Unknown CPU architecture. Falling back to
# generic implementations"): a message took 5 to 8 s on the simulator, which has no GPU for the model, instead of half a
# second. So the script's two lines for the simulator are rewritten (the device's slice is arm64 alone already; the Mac's
# stays as it is, it computes on the GPU). The simulator of a Mac with an Intel processor cannot link this framework.
llama_git checkout -q -- build-xcframework.sh
sed -i '' \
  -e '/^build_ios_sim() {/,/^}/ s/-DCMAKE_OSX_ARCHITECTURES="arm64;x86_64"/-DCMAKE_OSX_ARCHITECTURES="arm64"/' \
  -e '/sdk="iphonesimulator"/{n;s/archs="arm64 x86_64"/archs="arm64"/;}' \
  "$SRC/build-xcframework.sh"
[ "$(llama_git diff --numstat -- build-xcframework.sh | cut -f1,2 | tr '\t' ' ')" = "2 2" ] || {
  echo "llama: llama.cpp's build-xcframework.sh is not as expected: its simulator lines were not rewritten" >&2; exit 1
}
rm -rf "$SRC/build-ios-sim"   # (a build folder configured for both processors keeps the generic code)
(cd "$SRC" && ./build-xcframework.sh ios-sim ios-device macos)
[ -d "$SRC/build-apple/llama.xcframework/ios-arm64-simulator" ] || {
  echo "llama: the framework has no arm64 simulator slice" >&2; exit 1
}

# a copy, never a link (engine/build may be deleted)
rm -rf "$OUT" "$STAMP"
cp -R "$SRC/build-apple/llama.xcframework" "$OUT"
echo "$STUDIO_LLAMA_COMMIT" > "$STAMP"
echo "llama: $OUT (llama.cpp ${STUDIO_LLAMA_COMMIT:0:7})"
