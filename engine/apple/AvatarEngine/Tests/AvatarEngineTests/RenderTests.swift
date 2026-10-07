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

    /// Drawn into memory the app owns, the frame is the one `render` hands over by copy.
    func testAFrameIsDrawnIntoTheAppsOwnMemory() throws {
        let bundle = try AvatarBundle(files: bundleFiles())
        let engine = try AvatarEngine(bundle: bundle, selection: ["faceexpression": "faceexpression001-01", "hair": "hair001",
                                                                  "top": "top003", "bottom": "bottom001"])
        try engine.setFeeling(name: "joy", value: 0.8)
        engine.snap()
        let (width, height) = (UInt32(545), UInt32(763))
        let count = Int(width) * Int(height) * 4
        let copied = engine.render(width: width, height: height)
        let pixels = UnsafeMutableRawPointer.allocate(byteCount: count, alignment: 16)
        defer { pixels.deallocate() }
        let address = UInt64(UInt(bitPattern: pixels))
        XCTAssertTrue(engine.renderInto(address: address, length: UInt64(count), width: width, height: height))
        XCTAssertEqual(Data(bytes: pixels, count: count), copied)
        XCTAssertFalse(engine.renderInto(address: address, length: UInt64(count - 4), width: width, height: height))
        XCTAssertFalse(engine.renderInto(address: 0, length: UInt64(count), width: width, height: height))

        func mean(_ draw: () -> Void) -> Double {
            let start = Date()
            for _ in 0..<60 { draw() }
            return Date().timeIntervalSince(start) * 1000 / 60
        }
        print("render ms (copied out):", mean { _ = engine.render(width: width, height: height) })
        print("render ms (into the app's memory):", mean {
            _ = engine.renderInto(address: address, length: UInt64(count), width: width, height: height)
        })
    }
}
