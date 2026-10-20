import QuartzCore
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
    /// On the GPU (Metal): an avatar drawn on a CAMetalLayer frame after frame, the layer resized and made
    /// see-through; a layer the GPU cannot take is a `Gpu` error (the app draws on the CPU then).
    func testAnAvatarIsDrawnOnAMetalLayer() throws {
        let gpu: GpuContext
        do { gpu = try GpuContext() } catch { throw XCTSkip("no GPU here: \(error)") }
        print("gpu:", gpu.info())
        let bundle = try AvatarBundle(files: bundleFiles())
        let engine = try AvatarEngine(bundle: bundle, selection: ["faceexpression": "faceexpression001-01", "hair": "hair001",
                                                                  "top": "top003", "bottom": "bottom001"])
        try engine.setFeeling(name: "joy", value: 0.8)
        let layer = CAMetalLayer()
        layer.drawableSize = CGSize(width: 545, height: 763)
        let address = UInt64(UInt(bitPattern: Unmanaged.passUnretained(layer).toOpaque()))
        let surface = try GpuSurface(context: gpu, layer: address, width: 545, height: 763)
        var shown = 0
        let start = Date()
        for k in 0..<60 {
            engine.tick(dt: 1.0 / 60)
            if k == 30 {
                try surface.resize(width: 1090, height: 1526)
                engine.setTransparent(on: true)
            }
            if try surface.draw(engine: engine) { shown += 1 }
        }
        print("gpu draw ms:", Date().timeIntervalSince(start) * 1000 / 60, "shown", shown, "of 60")
        XCTAssertGreaterThan(shown, 0)
        XCTAssertFalse(layer.isOpaque)
        XCTAssertNil(gpu.failure())
        XCTAssertThrowsError(try GpuSurface(context: gpu, layer: 0, width: 10, height: 10)) { error in
            guard case .Gpu = error as? MobileError else { return XCTFail("\(error)") }
        }
    }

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

    func fixtureDir(_ path: String) -> URL {
        URL(fileURLWithPath: #filePath).deletingLastPathComponent().appendingPathComponent("../../../../fixtures/out/" + path).standardized
    }

    func frameOf(_ engine: AvatarEngine) -> Data {
        let (width, height) = (UInt32(100), UInt32(140))
        let count = Int(width) * Int(height) * 4
        let pixels = UnsafeMutableRawPointer.allocate(byteCount: count, alignment: 16)
        defer { pixels.deallocate() }
        XCTAssertTrue(engine.renderInto(address: UInt64(UInt(bitPattern: pixels)), length: UInt64(count), width: width, height: height))
        return Data(bytes: pixels, count: count)
    }

    func isNotOnlyBackground(_ frame: Data) -> Bool {
        Set(stride(from: 0, to: frame.count, by: 4).map { frame[$0..<$0 + 4] }).count > 1
    }

    /// Two sides say lines, the plans are made and played blended, bad input is thrown.
    func testAChatGivesBothAvatarsPlansPlayedBlended() throws {
        let index = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtureDir("performances/index.json"))) as! [String: Any]
        let combos = index["combos"] as! [String: [String: String]]
        let bundle = try AvatarBundle(files: bundleFiles())
        let me = try AvatarEngine(bundle: bundle, selection: combos["me"]!)
        let other = try AvatarEngine(bundle: bundle, selection: combos["other"]!)
        let chat = try Chat(bundle: bundle)
        XCTAssertEqual(try chat.say(who: .me, text: "안녕! 오늘 정말 기분 좋아.", at: 1.0, labelsJson: nil), 0)
        XCTAssertEqual(try chat.say(who: .other, text: "나도 좋아! 같이 놀자.", at: 4.0, labelsJson: #"{"emotion":"joy","intensity":0.8}"#), 1)
        let plans = try chat.plans(now: 4.5)
        try me.playBlended(performance: plans.me, blend: 0)
        try other.playBlended(performance: plans.other, blend: 0)
        me.seek(seconds: 6.0)
        other.seek(seconds: 6.0)
        XCTAssertTrue(isNotOnlyBackground(frameOf(me)) && isNotOnlyBackground(frameOf(other)))

        let lines = chat.lines()
        XCTAssertEqual(lines.map { $0.number }, [0, 1])
        XCTAssertEqual(lines.map { $0.mine }, [true, false])
        XCTAssertEqual(plans.me.lines().map { $0.mine }, [true, false])
        XCTAssertEqual(plans.other.lines().map { $0.mine }, [false, true])
        XCTAssertNil(chat.said(now: lines[0].start - 0.5))
        XCTAssertEqual(chat.said(now: lines[1].start + 0.01)?.line, 1)
        XCTAssertGreaterThan(try XCTUnwrap(chat.said(now: lines[1].end - 0.01)).chars, 0)

        // a third message comes while the second is said: the new plan is blended in from what is on screen
        let before = frameOf(me)
        XCTAssertEqual(try chat.say(who: .me, text: "그럼 지금 갈게!", at: 6.0, labelsJson: nil), 2)
        let next = try chat.plans(now: 6.0)
        try me.playBlended(performance: next.me, blend: 0.4)
        me.seek(seconds: 6.0)
        XCTAssertEqual(frameOf(me), before)
        me.seek(seconds: 6.2)
        XCTAssertTrue(isNotOnlyBackground(frameOf(me)))

        // what is thrown, and that it does not repeat what was written
        let secret = "비밀스러운말"
        func thrown(_ body: () throws -> Void) -> String? {
            do { try body() } catch { return "\(error)" }
            return nil
        }
        let refused: [String?] = [
            thrown { _ = try chat.say(who: .me, text: String(repeating: "가", count: 2001), at: 7.0, labelsJson: nil) },
            thrown { _ = try chat.say(who: .me, text: secret, at: 7.0, labelsJson: "{ broken \(secret)") },
            thrown { _ = try chat.say(who: .me, text: secret, at: 7.0, labelsJson: #"{"\#(secret)": 1}"#) },
            thrown { _ = try chat.say(who: .me, text: secret, at: 7.0, labelsJson: #"{"emotion": "\#(secret)"}"#) },
            thrown { _ = try chat.say(who: .me, text: secret, at: Double.nan, labelsJson: nil) },
            thrown { _ = try chat.say(who: .me, text: secret, at: 1.0, labelsJson: nil) },
            thrown { _ = try chat.plans(now: Double.nan) },
            thrown { _ = try Chat(bundle: bundle, rate: 0) },
            thrown { try me.playBlended(performance: next.me, blend: Double.nan) },
        ]
        for (k, message) in refused.enumerated() {
            let text = try XCTUnwrap(message, "case \(k) was not refused")
            XCTAssertFalse(text.contains(secret), "case \(k): the error repeats what was written")
        }
        XCTAssertEqual(chat.lines().count, 3)
        _ = try Chat(bundle: bundle, rate: 5, atOnce: false, seed: UInt64.max)

        // ...and of which kind it is: what the app gave and the engine did not take is `Refused` (nothing changed, the
        // app may show the message and go on), everything else `Engine`
        func kind(_ body: () throws -> Void) -> String {
            do { try body() } catch MobileError.Refused { return "refused" } catch MobileError.Engine { return "engine" } catch { return "another" }
            return "none"
        }
        XCTAssertEqual(kind { _ = try chat.say(who: .me, text: String(repeating: "가", count: 2001), at: 7.0, labelsJson: nil) }, "refused")
        XCTAssertEqual(kind { _ = try chat.say(who: .me, text: "안녕", at: Double.nan, labelsJson: nil) }, "refused")
        XCTAssertEqual(kind { _ = try chat.say(who: .me, text: "안녕", at: 7.0, labelsJson: "{ broken") }, "refused")
        XCTAssertEqual(kind { _ = try Chat(bundle: bundle, rate: 0) }, "refused")
        XCTAssertEqual(kind { try me.playBlended(performance: next.me, blend: 10.5) }, "refused")
        XCTAssertEqual(kind { _ = try Performance(json: Data("{ not a plan".utf8)) }, "engine")
        XCTAssertEqual(kind { try me.setChannel(name: "no_such_channel", value: 1) }, "engine")
        XCTAssertEqual(chat.lines().count, 3)
    }

    /// A message is judged: the question for the acting model, a canned answer read into labels, said, planned, played.
    func testAJudgedMessageIsSaidAndPlayed() throws {
        let answers = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtureDir("judge/answers.json"))) as! [[String: Any]]
        func tokens(_ c: [String: Any]) -> [JudgeToken]? {
            (c["tokens"] as? [[Any]])?.map { JudgeToken(piece: $0[0] as! String, logprob: ($0[1] as! NSNumber).doubleValue) }
        }
        let normal = try XCTUnwrap(answers.first { ($0["kind"] as! String) == "ok" && $0["tokens"] is [Any] && ($0["line"] as! [String: Any])["beats"] is [Any] })
        let held = try XCTUnwrap(answers.first { ($0["kind"] as! String) == "harm" })
        let unreadable = try XCTUnwrap(answers.first {
            let line = $0["line"] as? [String: Any]
            return ($0["kind"] as! String) == "malformed" && line != nil && line!["beats"] == nil && line!["blocked"] == nil
        })

        let index = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtureDir("performances/index.json"))) as! [String: Any]
        let combos = index["combos"] as! [String: [String: String]]
        let bundle = try AvatarBundle(files: bundleFiles())
        let me = try AvatarEngine(bundle: bundle, selection: combos["me"]!)
        let other = try AvatarEngine(bundle: bundle, selection: combos["other"]!)

        let text = normal["text"] as! String
        let request = try XCTUnwrap(judgeRequest(bundle: bundle, format: .v4, text: text, context: [SaidBefore(mine: false, text: "안녕, 뭐해?")]))
        XCTAssertFalse(request.system.isEmpty)
        XCTAssertFalse(request.grammar.isEmpty)
        XCTAssertTrue(request.user.contains("안녕, 뭐해?"))
        XCTAssertGreaterThan(request.maxTokens, 0)
        XCTAssertEqual(request.runTokens, 2 * request.maxTokens + 16)
        XCTAssertGreaterThanOrEqual(request.runTokens, 12 * request.count + 16)
        XCTAssertGreaterThanOrEqual(request.count, 1)

        let judged = try judgeRead(bundle: bundle, format: .v4, text: text, answer: normal["answer"] as! String, tokens: tokens(normal), alone: nil)
        XCTAssertFalse(judged.blocked)
        XCTAssertEqual(judged.category, "none")
        let labels = try XCTUnwrap(judged.labelsJson)
        let chat = try Chat(bundle: bundle)
        XCTAssertGreaterThan(chat.startMargin(), 1)
        XCTAssertEqual(try chat.say(who: .me, text: text, at: 1.0, labelsJson: labels), 0)
        let plans = try chat.plans(now: 1.5)
        try me.playBlended(performance: plans.me, blend: 0)
        try other.playBlended(performance: plans.other, blend: 0)
        let start = chat.lines()[0].start
        me.seek(seconds: start + 0.5)
        other.seek(seconds: start + 0.5)
        XCTAssertTrue(isNotOnlyBackground(frameOf(me)) && isNotOnlyBackground(frameOf(other)))

        // held back: blocked, nothing to say with; unreadable: left to the word rules
        let blocked = try judgeRead(bundle: bundle, format: .v4, text: held["text"] as! String, answer: held["answer"] as! String, tokens: tokens(held), alone: nil)
        XCTAssertTrue(blocked.blocked)
        XCTAssertNotEqual(blocked.category, "none")
        XCTAssertGreaterThan(blocked.severity, 0)
        XCTAssertNil(blocked.labelsJson)
        let rule = try judgeRead(bundle: bundle, format: .v4, text: unreadable["text"] as! String, answer: unreadable["answer"] as! String, tokens: nil, alone: nil)
        XCTAssertFalse(rule.blocked)
        XCTAssertNil(rule.labelsJson)

        // a probability of +inf is no sureness `say` would take: the word rules act the message
        var odd = try XCTUnwrap(tokens(normal))
        odd[0] = JudgeToken(piece: odd[0].piece, logprob: Double.infinity)
        XCTAssertNil(try judgeRead(bundle: bundle, format: .v4, text: text, answer: normal["answer"] as! String, tokens: odd, alone: nil).labelsJson)

        // out of bounds is refused, and the error does not repeat what was given
        let secret = "비밀스러운말"
        do {
            _ = try judgeRead(bundle: bundle, format: .v4, text: secret, answer: String(repeating: secret, count: 1000), tokens: nil, alone: nil)
            XCTFail("an answer too long was read")
        } catch MobileError.Refused(let message) {
            XCTAssertFalse(message.contains(secret))
        }
        do {
            _ = try judgeRequest(bundle: bundle, format: .v4, text: String(repeating: "가", count: 2001), context: [])
            XCTFail("a text too long was asked")
        } catch MobileError.Refused {
        }
    }

    /// What a message costs on the phone: `say` and `plans` after each message of a sample chat, sent one by one.
    func testWhatAMessageCosts() throws {
        let file = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtureDir("planner/chats/sample-heaven-said.json"))) as! [String: Any]
        let messages = (file["chat"] as! [String: Any])["lines"] as! [[String: Any]]
        let bundle = try AvatarBundle(files: bundleFiles())
        var total = 0.0
        var worst = 0.0
        let rounds = 3
        for round in 0..<rounds {
            let chat = try Chat(bundle: bundle, rate: nil, atOnce: true, seed: UInt64(round))
            for (k, message) in messages.enumerated() {
                let now = 2.0 + 4.0 * Double(k)
                let started = Date()
                _ = try chat.say(who: (message["who"] as! String) == "me" ? .me : .other, text: message["text"] as! String, at: now, labelsJson: nil)
                let plans = try chat.plans(now: now)
                let ms = Date().timeIntervalSince(started) * 1000
                XCTAssertGreaterThan(plans.me.duration(), 1)
                total += ms
                worst = max(worst, ms)
            }
        }
        print("say + plans ms per message (\(messages.count) messages of a sample chat, \(rounds) rounds): mean \(total / Double(rounds * messages.count)), worst \(worst)")
    }
}
