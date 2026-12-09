#!/usr/bin/env bash
# engine/scripts/release.sh VERSION: the engine for apps to fetch, iOS and Android at one version.
#   iOS      AvatarFFI.xcframework.zip, its checksum and its bindings written into the root Package.swift and
#            engine/apple/Release (URURU-iOS: .remote(url: this repository, .exact(VERSION)))
#   Android  com.aiz.tokki:avatar-engine:VERSION (the AAR with its libraries and Kotlin bindings) in a Maven folder,
#            zipped as avatar-engine-maven-VERSION.zip (the app unzips it into its libs/ and reads libs/maven)
#   -> build/engine_release/VERSION, a commit "Engine release VERSION" and the tag VERSION.
# Nothing is pushed: the script ends with the commands, the push and then a GitHub Release of the tag carrying both
# zips (the tag's Package.swift points at the release's zip). No S3 upload right for now, so the files go to GitHub
# Releases. Later: Android apps keep a copy of the Maven folder in their repo; once we can upload to S3, serve the
# Maven folder there and apps change only their maven(url = ...) line (the dependency line stays).
# The data bundle is not part of it: an app fetches the bundle of the engine's format version (printed at the end).
set -euo pipefail
VERSION="${1:-}"
# a test release from a branch: MAJOR.MINOR.PATCH-test.N, a GitHub pre-release to delete after the test
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$ ]] || { echo "usage: $0 MAJOR.MINOR.PATCH[-test.N]" >&2; exit 2; }
PRE=""; [[ "$VERSION" == *-* ]] && PRE=" --prerelease"
ENGINE="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(dirname "$ENGINE")"
cd "$ROOT"
[ -z "$(git status --porcelain)" ] || { echo "커밋하지 않은 변경이 있다. 커밋하고 다시 돌린다." >&2; exit 1; }
! git rev-parse -q --verify "refs/tags/$VERSION" >/dev/null || { echo "태그 $VERSION 가 이미 있다." >&2; exit 1; }
REPO="aiz-platform/tokki-avatar-studio"
OUT="$ROOT/build/engine_release/$VERSION"
rm -rf "$OUT" && mkdir -p "$OUT/ios" "$OUT/android"

# iOS: the framework zipped (the zip holds AvatarFFI.xcframework at its top, as SwiftPM wants), the bindings kept
"$ENGINE/scripts/build-ios.sh"
ditto -c -k --sequesterRsrc --keepParent "$ENGINE/apple/AvatarEngine/AvatarFFI.xcframework" "$OUT/ios/AvatarFFI.xcframework.zip"
CHECKSUM="$(swift package compute-checksum "$OUT/ios/AvatarFFI.xcframework.zip")"
mkdir -p "$ENGINE/apple/Release/Sources/AvatarEngine"
cp "$ENGINE/apple/AvatarEngine/Sources/AvatarEngine/avatar_ffi.swift" "$ENGINE/apple/Release/Sources/AvatarEngine/"
sed -i '' -E "s#(url: \")[^\"]*(\")#\1https://github.com/$REPO/releases/download/$VERSION/AvatarFFI.xcframework.zip\2#; s#(checksum: \")[^\"]*(\")#\1$CHECKSUM\2#" Package.swift
grep -q "$CHECKSUM" Package.swift || { echo "Package.swift 에 checksum 을 쓰지 못했다." >&2; exit 1; }
swift package dump-package >/dev/null   # the manifest still reads

# Android: the libraries and bindings into the library module, then its AAR into a Maven folder
"$ENGINE/scripts/build-android.sh" --libs "$ENGINE/android/avatarengine/src/main"
# Gradle 8.11 runs on JDK 17-23 (not the newer default Java of a Mac or Android Studio's JBR 25)
export ANDROID_HOME="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
export JAVA_HOME="${AVATAR_GRADLE_JAVA:-$(/usr/libexec/java_home -v 21 2>/dev/null || /usr/libexec/java_home -v 17)}"
(cd "$ENGINE/android" && ./gradlew -q :avatarengine:publishReleasePublicationToReleaseRepository \
   -PengineVersion="$VERSION" -PreleaseRepo="$OUT/android/maven")
(cd "$OUT/android" && zip -qr "$OUT/avatar-engine-maven-$VERSION.zip" maven)

FORMAT="$(sed -n -E 's/.*FORMAT_VERSION: u32 = ([0-9]+);.*/\1/p' "$ENGINE/core/src/bundle.rs")"
printf '{"version": "%s", "commit": "%s", "formatVersion": %s, "checksum": "%s"}\n' \
  "$VERSION" "$(git rev-parse HEAD)" "$FORMAT" "$CHECKSUM" > "$OUT/release.json"
git add Package.swift engine/apple/Release
git commit -q -m "Engine release $VERSION"
git tag "$VERSION"

cat <<EOF
release $VERSION (bundle formatVersion $FORMAT): $OUT
1. push
   git push origin HEAD "$VERSION"
2. GitHub Release (right after the push: until then the tag's Package.swift points at a missing zip)
   gh release create "$VERSION" -R "$REPO"$PRE --title "Engine $VERSION" --notes "bundle formatVersion $FORMAT" \
     "$OUT/ios/AvatarFFI.xcframework.zip" "$OUT/avatar-engine-maven-$VERSION.zip" "$OUT/release.json"
EOF
if [ -n "$PRE" ]; then
  echo "3. after the test (apps on this version stop building)"
  echo "   gh release delete \"$VERSION\" -R \"$REPO\" --cleanup-tag --yes"
fi
