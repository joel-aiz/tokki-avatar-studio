#!/usr/bin/env bash
# engine/scripts/build-llama-apple.sh: llama.cpp for iOS, the iOS simulator and macOS
#   -> engine/apple/ActingModel/llama.xcframework (not committed; the Swift package ActingModel links it)
# Does nothing when the framework of the pinned commit is already there. Otherwise copies the one the phone experiment
# built (build/spike-model-ios/llama.cpp, when it is at the pinned commit), or clones llama.cpp into engine/build/llama.cpp
# and builds it with that repository's own build-xcframework.sh (a few minutes; needs Xcode, cmake and, the first time,
# the network).
#   --from-source   build from the clone even when the experiment's framework is there
set -euo pipefail
cd "$(dirname "$0")/.."

# the llama.cpp the package is written against (its C API and the server's way of answering were read at this commit)
COMMIT=36a73916ee0cb3b457f356066afabd47cce68884
REPO=https://github.com/ggml-org/llama.cpp
OUT=apple/ActingModel/llama.xcframework
STAMP=apple/ActingModel/llama.xcframework.commit   # which commit the framework in place was built from
SPIKE=../build/spike-model-ios/llama.cpp
SRC=build/llama.cpp

from_source=false
for arg in "$@"; do
  case "$arg" in
    --from-source) from_source=true ;;
    *) echo "usage: $0 [--from-source]" >&2; exit 2 ;;
  esac
done

if [ -f "$OUT/Info.plist" ] && [ "$(cat "$STAMP" 2>/dev/null)" = "$COMMIT" ]; then
  echo "llama: $OUT is already there (llama.cpp ${COMMIT:0:7}); delete it to make it again"
  exit 0
fi

place() {   # place <a built llama.xcframework>: a copy, never a link (the folder it comes from may be deleted)
  rm -rf "$OUT" "$STAMP"
  cp -R "$1" "$OUT"
  echo "$COMMIT" > "$STAMP"
  echo "llama: $OUT (llama.cpp ${COMMIT:0:7}, $2)"
}

if ! $from_source && [ -f "$SPIKE/build-apple/llama.xcframework/Info.plist" ] \
    && [ "$(git -C "$SPIKE" rev-parse HEAD 2>/dev/null)" = "$COMMIT" ]; then
  place "$SPIKE/build-apple/llama.xcframework" "copied from the phone experiment"
  exit 0
fi

for tool in git cmake xcodebuild; do
  command -v "$tool" >/dev/null || { echo "llama: '$tool' is needed to build llama.cpp (Xcode and 'brew install cmake')" >&2; exit 1; }
done
if ! git -C "$SRC" cat-file -e "$COMMIT^{commit}" 2>/dev/null; then
  mkdir -p "$SRC"
  [ -d "$SRC/.git" ] || { git init -q "$SRC" && git -C "$SRC" remote add origin "$REPO"; }
  git -C "$SRC" fetch -q --depth 1 origin "$COMMIT" || {
    echo "llama: could not download llama.cpp ${COMMIT:0:7} from $REPO." >&2
    echo "       The network is needed once, to put the sources in engine/$SRC; after that the build works offline." >&2
    echo "       Without the network: put a llama.xcframework built from that commit at engine/$OUT and write the" >&2
    echo "       full commit ($COMMIT) into engine/$STAMP." >&2
    exit 1
  }
fi
git -C "$SRC" checkout -q --detach "$COMMIT"
(cd "$SRC" && ./build-xcframework.sh ios-sim ios-device macos)
place "$SRC/build-apple/llama.xcframework" "built from source"
