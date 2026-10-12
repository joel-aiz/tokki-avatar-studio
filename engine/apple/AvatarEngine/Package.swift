// swift-tools-version:5.9
import PackageDescription

let package = Package(
    name: "AvatarEngine",
    platforms: [.iOS(.v15)],
    products: [.library(name: "AvatarEngine", targets: ["AvatarEngine"])],
    targets: [
        .binaryTarget(name: "avatar_ffiFFI", path: "AvatarFFI.xcframework"),
        .target(name: "AvatarEngine", dependencies: ["avatar_ffiFFI"]),
        .testTarget(name: "AvatarEngineTests", dependencies: ["AvatarEngine"]),
    ]
)
