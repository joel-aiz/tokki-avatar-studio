// swift-tools-version:5.9
// The avatar engine for apps through SwiftPM: .remote(url: <this repository: aiz-platform/tokki-avatar-studio>,
// requirement: .exact("<version>")). engine/scripts/release.sh writes the url and checksum below and the bindings in
// engine/apple/Release (the bindings must be the ones built with that framework). Working on the engine locally,
// use engine/apple/AvatarEngine instead (its framework is built in place by build-ios.sh).
import PackageDescription

let package = Package(
    name: "AvatarEngine",
    platforms: [.iOS(.v15)],
    products: [.library(name: "AvatarEngine", targets: ["AvatarEngine"])],
    targets: [
        .binaryTarget(
            name: "avatar_ffiFFI",
            url: "https://github.com/aiz-platform/tokki-avatar-studio/releases/download/0.1.0-test.1/AvatarFFI.xcframework.zip",
            checksum: "afe2bf20e86e2039842fd3d7b56bef6f60123361347df78578b07ce4597b1503"
        ),
        // the GPU drawing (wgpu on Metal) needs these Apple frameworks
        .target(name: "AvatarEngine", dependencies: ["avatar_ffiFFI"], path: "engine/apple/Release/Sources/AvatarEngine",
                linkerSettings: [.linkedFramework("Metal"), .linkedFramework("QuartzCore"), .linkedFramework("CoreGraphics"),
                                 .linkedFramework("Foundation")]),
    ]
)
