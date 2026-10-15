// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "AvatarEngine",
    platforms: [.iOS(.v15)],
    products: [.library(name: "AvatarEngine", targets: ["AvatarEngine"])],
    targets: [
        .binaryTarget(name: "avatar_ffiFFI", path: "AvatarFFI.xcframework"),
        // the GPU drawing (wgpu on Metal) needs these Apple frameworks
        .target(name: "AvatarEngine", dependencies: ["avatar_ffiFFI"],
                linkerSettings: [.linkedFramework("Metal"), .linkedFramework("QuartzCore"), .linkedFramework("CoreGraphics"),
                                 .linkedFramework("Foundation")]),
        .testTarget(name: "AvatarEngineTests", dependencies: ["AvatarEngine"]),
    ]
)
