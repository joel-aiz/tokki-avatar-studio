// swift-tools-version:5.9
import PackageDescription

// llama.xcframework is put here by engine/scripts/build-llama-apple.sh (not committed). Its lowest systems are
// iOS 16.4 and macOS 13.3 (llama.cpp's build-xcframework.sh), so the package's are the same.
let package = Package(
    name: "ActingModel",
    platforms: [.iOS("16.4"), .macOS("13.3")],
    products: [.library(name: "ActingModel", targets: ["ActingModel"])],
    targets: [
        .binaryTarget(name: "llama", path: "llama.xcframework"),
        .target(name: "ActingModel", dependencies: ["llama"]),
        .testTarget(name: "ActingModelTests", dependencies: ["ActingModel"]),
    ]
)
