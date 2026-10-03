import XCTest
@testable import AvatarEngine

final class RenderTests: XCTestCase {
    /// The bundle written by engine/scripts/fixtures.sh (the simulator reads the Mac's files).
    func bundleFiles() throws -> [String: Data] {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../fixtures/out/bundle").standardized
        var files: [String: Data] = [:]
        let walker = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)!
        for case let url as URL in walker where !url.hasDirectoryPath {
            let name = String(url.standardized.path.dropFirst(root.path.count + 1))
            files[name] = try Data(contentsOf: url)
        }
        return files
    }

    func testAPoseIsDrawn() throws {
        let bundle = try AvatarBundle(files: bundleFiles())
        let engine = try AvatarEngine(bundle: bundle, selection: ["faceexpression": "faceexpression001-01", "hair": "hair001",
                                                                  "top": "top003", "bottom": "bottom001"])
        try engine.setFeeling(name: "joy", value: 0.8)
        engine.setArm(side: .right, fore: 40)
        engine.snap()
        let start = Date()
        let frame = engine.render(width: 545, height: 763)
        print("render ms:", Date().timeIntervalSince(start) * 1000)
        XCTAssertEqual(frame.count, 545 * 763 * 4)
        XCTAssertTrue(engine.missing().isEmpty)
    }
}
