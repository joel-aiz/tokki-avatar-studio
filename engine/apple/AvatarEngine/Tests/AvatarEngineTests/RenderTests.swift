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

    /// A performance read from the Mac's plan files, played, sought and drawn through the Swift API.
    func testAPerformanceIsPlayedAndSought() throws {
        let fixtures = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .appendingPathComponent("../../../../fixtures/out/performances").standardized
        let index = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtures.appendingPathComponent("index.json"))) as! [String: Any]
        let selection = (index["combos"] as! [String: Any])["me"] as! [String: String]
        let bundle = try AvatarBundle(files: bundleFiles())
        let engine = try AvatarEngine(bundle: bundle, selection: selection)
        let performance = try Performance(json: Data(contentsOf: fixtures.appendingPathComponent("greeting__me.json")))
        XCTAssertGreaterThan(performance.duration(), 1)
        XCTAssertFalse(engine.playing())
        try engine.play(performance: performance)
        XCTAssertTrue(engine.playing())

        let (width, height) = (UInt32(545), UInt32(763))
        let count = Int(width) * Int(height) * 4
        let pixels = UnsafeMutableRawPointer.allocate(byteCount: count, alignment: 16)
        defer { pixels.deallocate() }
        let address = UInt64(UInt(bitPattern: pixels))
        engine.seek(seconds: 1.0)
        XCTAssertTrue(engine.renderInto(address: address, length: UInt64(count), width: width, height: height))
        let frame = Data(bytes: pixels, count: count)
        XCTAssertTrue(frame.count == count && Set(stride(from: 0, to: count, by: 4 * 97).map { frame[$0..<$0 + 4] }).count > 1,
                      "the frame is only the background")

        let lines = performance.lines()
        XCTAssertFalse(lines.isEmpty)
        let said = try XCTUnwrap(performance.said(seconds: lines[0].start))
        XCTAssertEqual(said.line, 0)

        func mean(_ draw: (Double) -> Void) -> Double {
            let start = Date()
            for i in 0..<60 { draw(Double(i) / 30) }
            return Date().timeIntervalSince(start) * 1000 / 60
        }
        print("seek + render ms (into the app's memory):", mean { t in
            engine.seek(seconds: t)
            _ = engine.renderInto(address: address, length: UInt64(count), width: width, height: height)
        })

        engine.stop()
        XCTAssertFalse(engine.playing())
        XCTAssertThrowsError(try Performance(json: Data("{ broken".utf8)))
    }
}
