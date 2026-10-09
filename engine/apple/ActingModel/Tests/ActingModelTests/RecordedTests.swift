import XCTest
@testable import ActingModel

// The model on this Mac against the answers the studio's llama-server gave (engine/fixtures/judge_recorded.json, written by
// tools/record_judge.py): the same text, the same token list and the same probabilities, so a message is acted the same
// whether the studio or the device judged it. Needs the model file ($ACTING_MODEL, or models/qwen-acting-v5-Q4_K_M.gguf
// in a folder above the package); without it these tests are skipped and say so.

private struct Recorded: Decodable {
    struct Server: Decodable {
        let version: String   // "version: 0.4.0 (build 10809, commit 5266f24da) | built with …"
        /// The llama.cpp commit of the server that recorded the answers (the start of its hash), or "" when not stated.
        var commit: String {
            guard let mark = version.range(of: "commit ") else { return "" }
            return String(version[mark.upperBound...].prefix { $0.isHexDigit })
        }
    }
    struct Request: Decodable {
        let system: String
        let user: String
        let grammar: String
        let max_tokens: Int
    }
    struct Token: Decodable {
        let piece: String
        let logprob: Double
        init(from decoder: Decoder) throws {
            var pair = try decoder.unkeyedContainer()
            piece = try pair.decode(String.self)
            logprob = try pair.decode(Double.self)
        }
    }
    struct Case: Decodable {
        let id: String
        let source: String
        let request: Request
        let answer: String
        let tokens: [Token]
    }
    let server: Server
    let cases: [Case]
}

private let packageDir = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

private func recorded() throws -> Recorded {
    let url = packageDir.appendingPathComponent("../../fixtures/judge_recorded.json").standardizedFileURL
    return try JSONDecoder().decode(Recorded.self, from: Data(contentsOf: url))
}

/// The llama.cpp commit the framework in the package was built from (engine/scripts/build-llama-apple.sh writes it).
private func frameworkCommit() -> String {
    let file = packageDir.appendingPathComponent("llama.xcframework.commit")
    return ((try? String(contentsOf: file, encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
}

/// The model file, or a skip that says where it was looked for.
private func modelFile() throws -> URL {
    let name = "models/qwen-acting-v5-Q4_K_M.gguf"
    if let path = ProcessInfo.processInfo.environment["ACTING_MODEL"], !path.isEmpty {
        if FileManager.default.fileExists(atPath: path) { return URL(fileURLWithPath: path) }
        print("ActingModel: skipped, no model file at $ACTING_MODEL")
        throw XCTSkip("no model file at $ACTING_MODEL")
    }
    var dir = packageDir
    while dir.path != "/" {
        let file = dir.appendingPathComponent(name)
        if FileManager.default.fileExists(atPath: file.path) { return file }
        dir = dir.deletingLastPathComponent()
    }
    print("ActingModel: skipped, no \(name) above the package and no $ACTING_MODEL")
    throw XCTSkip("no model file (\(name) above the package, or $ACTING_MODEL)")
}

/// The face names of a request: the alternatives of its grammar's `face ::=` rule.
private func faces(ofGrammar grammar: String) -> Set<String> {
    guard let rule = grammar.components(separatedBy: "\n").first(where: { $0.hasPrefix("face ::=") }) else { return [] }
    let quoted = rule.components(separatedBy: "\"")
    return Set(stride(from: 1, to: quoted.count, by: 2).map { quoted[$0] })
}

/// The probability of each beat line's label (its face and act, not its level), in order: `chat_classify.v4_probs`.
private func confidences(_ tokens: [(piece: String, logprob: Double)], faces: Set<String>) -> [Double] {
    var text = ""
    var at = 0
    var spans: [(start: Int, end: Int, logprob: Double)] = []
    for token in tokens {
        let n = token.piece.unicodeScalars.count
        spans.append((at, at + n, token.logprob))
        at += n
        text += token.piece
    }
    var out: [Double] = []
    at = 0
    for line in text.components(separatedBy: "\n") {
        let parts = line.components(separatedBy: ",")
        if faces.contains(parts[0]), parts.count >= 2 {
            let isDigits = { (x: String) in !x.isEmpty && x.unicodeScalars.allSatisfy { ("0"..."9").contains($0) } }
            let level = parts.firstIndex(where: isDigits) ?? parts.count - 1
            let a = at
            let b = at + parts[..<level].joined(separator: ",").unicodeScalars.count
            out.append(exp(spans.filter { $0.start < b && $0.end > a }.reduce(0) { $0 + $1.logprob }))
        }
        at += line.unicodeScalars.count + 1
    }
    return out
}

private func seconds(_ work: () throws -> Void) rethrows -> Double {
    let t0 = DispatchTime.now().uptimeNanoseconds
    try work()
    return Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e9
}

/// Runs `work` with the process's stderr shut: llama.cpp writes a grammar it cannot parse there itself.
private func withoutStderr<T>(_ work: () async throws -> T) async rethrows -> T {
    fflush(stderr)
    let saved = dup(STDERR_FILENO)
    let null = open("/dev/null", O_WRONLY)
    dup2(null, STDERR_FILENO)
    close(null)
    defer {
        fflush(stderr)
        dup2(saved, STDERR_FILENO)
        close(saved)
    }
    return try await work()
}

final class RecordedTests: XCTestCase {
    /// All sixty: the text, the token list entry for entry (the end token's empty piece included) and each sentence's
    /// confidence within 0.02 of the server's and on the same side of 0.5 (below it a sentence is acted mildly).
    /// The framework is built from the llama.cpp commit of the server that recorded them (engine/scripts/
    /// build-llama-apple.sh pins it; the record's `server.version` and the file beside the framework say which), and then
    /// each token's log-probability is the server's too (measured: to the last bit on the Mac that recorded; held to 1e-3
    /// here). When the two commits are not the same the arithmetic inside llama.cpp differs in the third decimal: the test
    /// says so and holds only the sentences' bar.
    func testTheAnswersAreTheServers() async throws {
        let file = try modelFile()
        let reference = try recorded()
        let cases = reference.cases
        XCTAssertEqual(cases.count, 60)
        let serverCommit = reference.server.commit
        let sameLlama = serverCommit.count >= 7 && frameworkCommit().hasPrefix(serverCommit)
        if !sameLlama {
            print("ActingModel: NOT THE STUDIO'S llama.cpp: the framework is built from '\(frameworkCommit().prefix(9))', the answers "
                  + "were recorded by '\(serverCommit)'. The tokens' log-probabilities are NOT checked (only each sentence's "
                  + "confidence, within 0.02). Make them the same: engine/scripts/build-llama-apple.sh, tools/record_judge.py.")
        }
        var model: ActingModel!
        let load = try seconds { model = try ActingModel(path: file) }

        var times: [Double] = []
        var first: Generated?
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        var nearHalf: [String] = []
        for c in cases {
            let q = c.request
            let got = try await model.generate(system: q.system, user: q.user, grammar: q.grammar, maxTokens: q.max_tokens)
            times.append(got.seconds)
            first = first ?? got
            XCTAssertEqual(got.text, c.answer, "\(c.id): the answer")
            XCTAssertEqual(got.tokens.map(\.piece).joined(), got.text, "\(c.id): the pieces make the text")
            XCTAssertEqual(got.tokens.map(\.piece), c.tokens.map(\.piece), "\(c.id): the pieces")
            guard got.tokens.count == c.tokens.count else { continue }
            for (i, (mine, theirs)) in zip(got.tokens, c.tokens).enumerated() {
                let d = abs(mine.logprob - theirs.logprob)
                if sameLlama { XCTAssertLessThanOrEqual(d, 1e-3, "\(c.id): the log-probability of token \(i)") }
                if d > tokenDiff.value { tokenDiff = (d, "\(c.id) token \(i)") }
            }
            let names = faces(ofGrammar: q.grammar)
            let mine = confidences(got.tokens, faces: names)
            let theirs = confidences(c.tokens.map { ($0.piece, $0.logprob) }, faces: names)
            XCTAssertEqual(mine.count, theirs.count, "\(c.id): the beat lines")
            XCTAssertFalse(theirs.isEmpty, "\(c.id): the recorded answer has beat lines")
            for (i, (a, b)) in zip(mine, theirs).enumerated() {
                XCTAssertEqual(a, b, accuracy: 0.02, "\(c.id): the confidence of sentence \(i)")
                XCTAssertEqual(a < 0.5, b < 0.5, "\(c.id): sentence \(i) is on the server's side of 0.5 (\(b) there, \(a) here)")
                if abs(a - b) > confidenceDiff.value { confidenceDiff = (abs(a - b), "\(c.id) sentence \(i)") }
                if abs(b - 0.5) < 0.05 { nearHalf.append(String(format: "%@ %.4f/%.4f", c.id, b, a)) }
            }
        }
        // (the model's memory is cleared for every request: what was asked before changes nothing; and the model's
        //  template trims its messages: the server reads " text\n" as "text")
        if let q = cases.first?.request, let first {
            let again = try await model.generate(system: q.system, user: q.user, grammar: q.grammar, maxTokens: q.max_tokens)
            XCTAssertEqual(again.tokens.map(\.logprob), first.tokens.map(\.logprob), "the first request, asked again after the others")
            let padded = try await model.generate(system: " \n" + q.system + "\t", user: "\r\n" + q.user + " \n",
                                                  grammar: q.grammar, maxTokens: q.max_tokens)
            XCTAssertEqual(padded.tokens.map(\.logprob), first.tokens.map(\.logprob), "the first request with blanks around its texts")
        }
        print(String(format: "ActingModel: 60 answers, load %.2f s, per message mean %.3f s, max %.3f s",
                     load, times.reduce(0, +) / Double(max(1, times.count)), times.max() ?? 0))
        print(String(format: "ActingModel: largest log-probability difference %.2e (%@), largest confidence difference %.2e (%@)",
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at)
              + (sameLlama ? "; llama.cpp \(serverCommit) here and at the server" : "; NOT the server's llama.cpp"))
        print("ActingModel: confidences within 0.05 of 0.5 (server/here): " + nearHalf.joined(separator: ", "))
    }

    /// Without the GPU (as on the iOS simulator), the phone experiment's 21 messages: the same text. The probabilities are
    /// another backend's arithmetic, so their differences are printed, not held to the GPU's bar.
    func testTheAnswersWithoutTheGPU() async throws {
        let file = try modelFile()
        let cases = try recorded().cases.filter { $0.source.contains("spike") }
        XCTAssertEqual(cases.count, 21)
        var model: ActingModel!
        let load = try seconds { model = try ActingModel(path: file, gpu: false) }

        var times: [Double] = []
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        var otherSide: [String] = []
        for c in cases {
            let q = c.request
            let got = try await model.generate(system: q.system, user: q.user, grammar: q.grammar, maxTokens: q.max_tokens)
            times.append(got.seconds)
            XCTAssertEqual(got.text, c.answer, "\(c.id): the answer")
            XCTAssertEqual(got.tokens.map(\.piece), c.tokens.map(\.piece), "\(c.id): the pieces")
            guard got.tokens.count == c.tokens.count else { continue }
            for (i, (mine, theirs)) in zip(got.tokens, c.tokens).enumerated() where abs(mine.logprob - theirs.logprob) > tokenDiff.value {
                tokenDiff = (abs(mine.logprob - theirs.logprob), "\(c.id) token \(i)")
            }
            let names = faces(ofGrammar: q.grammar)
            let mine = confidences(got.tokens, faces: names)
            let theirs = confidences(c.tokens.map { ($0.piece, $0.logprob) }, faces: names)
            for (i, (a, b)) in zip(mine, theirs).enumerated() {
                if abs(a - b) > confidenceDiff.value { confidenceDiff = (abs(a - b), "\(c.id) sentence \(i)") }
                if (a < 0.5) != (b < 0.5) { otherSide.append(String(format: "%@ %.4f/%.4f", c.id, b, a)) }
            }
        }
        print(String(format: "ActingModel without the GPU: 21 answers, load %.2f s, per message mean %.3f s, max %.3f s",
                     load, times.reduce(0, +) / Double(max(1, times.count)), times.max() ?? 0))
        print(String(format: "ActingModel without the GPU: largest log-probability difference %.2e (%@), largest confidence difference %.2e (%@)",
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at))
        print("ActingModel without the GPU: on the other side of 0.5 (server/here): "
              + (otherSide.isEmpty ? "none" : otherSide.joined(separator: ", ")))
    }

    /// A generation that would run for many seconds (a grammar that never ends, 1500 tokens) stops between two tokens.
    func testACancelledGenerationStops() async throws {
        let model = try ActingModel(path: try modelFile())
        // (a first answer, so that the long one is among its tokens when it is cancelled, not still starting the GPU)
        _ = try await model.generate(system: "letters", user: "go", grammar: "root ::= \"a\"", maxTokens: 4)
        let work = Task {
            try await model.generate(system: "letters", user: "go", grammar: "root ::= \"a\" root", maxTokens: 1500)
        }
        try await Task.sleep(nanoseconds: 500_000_000)
        let cancelled = DispatchTime.now().uptimeNanoseconds
        work.cancel()
        do {
            let got = try await work.value
            XCTFail("the generation ran to its end (\(got.tokens.count) tokens)")
        } catch is CancellationError {
            XCTAssertLessThan(Double(DispatchTime.now().uptimeNanoseconds - cancelled) / 1e9, 1.0)
        }
    }

    /// What failed is in the error's kind: no file, a file that is not a model.
    func testAFileThatIsNotAModel() throws {
        let missing = FileManager.default.temporaryDirectory.appendingPathComponent("acting-model-\(UUID().uuidString).gguf")
        XCTAssertThrowsError(try ActingModel(path: missing)) { XCTAssertEqual($0 as? ActingModelError, .modelNotFound) }
        try Data("not a model".utf8).write(to: missing)
        defer { try? FileManager.default.removeItem(at: missing) }
        XCTAssertThrowsError(try ActingModel(path: missing)) { XCTAssertEqual($0 as? ActingModelError, .modelUnreadable) }
    }

    /// A grammar that does not parse and a request that cannot be asked are errors of their own kind, and the model
    /// answers the next request as before.
    func testARequestThatCannotBeAnswered() async throws {
        let model = try ActingModel(path: try modelFile())
        let c = try XCTUnwrap(try recorded().cases.first)
        let q = c.request
        func kind(_ system: String, _ user: String, _ grammar: String, _ maxTokens: Int) async -> ActingModelError? {
            do {
                _ = try await model.generate(system: system, user: user, grammar: grammar, maxTokens: maxTokens)
                return nil
            } catch {
                return error as? ActingModelError
            }
        }
        let grammar = await withoutStderr { await kind(q.system, q.user, "root ::= (\"a\"", q.max_tokens) }
        XCTAssertEqual(grammar, .grammarInvalid)
        let none = await kind(q.system, q.user, q.grammar, 0)
        XCTAssertEqual(none, .requestInvalid)
        let zero = await kind(q.system, "a\u{0}b", q.grammar, q.max_tokens)
        XCTAssertEqual(zero, .requestInvalid)
        let long = await kind(q.system, String(repeating: "가나다 ", count: 3000), q.grammar, q.max_tokens)
        XCTAssertEqual(long, .requestTooLong)
        let got = try await model.generate(system: q.system, user: q.user, grammar: q.grammar, maxTokens: q.max_tokens)
        XCTAssertEqual(got.text, c.answer)
    }

    /// The steps taken from the server that need no model: where its prompt batches end (the first recorded request is
    /// 60 tokens, its user message starts at 37: the server's log shows batches ending at 37, 56 and 60), what its
    /// template trims, and when it holds a token's bytes back.
    func testTheServersSteps() {
        XCTAssertEqual(ActingModel.batchEnds(count: 60, userStart: 37), [37, 56, 60])
        XCTAssertEqual(ActingModel.batchEnds(count: 600, userStart: 37), [37, 84, 596, 600])
        XCTAssertEqual(ActingModel.batchEnds(count: 60, userStart: nil), [56, 60])
        XCTAssertEqual(ActingModel.batchEnds(count: 4, userStart: 2), [2, 4])
        XCTAssertEqual(ActingModel.batchEnds(count: 1, userStart: nil), [1])

        XCTAssertEqual(ActingModel.trimmed(" \t\r\n\u{0B}\u{0C}1: 하이!\n2: 응 \n"), "1: 하이!\n2: 응")
        XCTAssertEqual(ActingModel.trimmed("\u{3000}가\u{A0}"), "\u{3000}가\u{A0}")
        XCTAssertEqual(ActingModel.trimmed(" \n "), "")

        let ga = Array("가".utf8), smile = Array("😀".utf8)
        XCTAssertFalse(ActingModel.endsInsideACharacter([]))
        XCTAssertFalse(ActingModel.endsInsideACharacter(Array("joy,2\n".utf8)))
        XCTAssertFalse(ActingModel.endsInsideACharacter(ga))
        XCTAssertTrue(ActingModel.endsInsideACharacter(Array(ga.prefix(1))))
        XCTAssertTrue(ActingModel.endsInsideACharacter(Array("a".utf8) + ga.prefix(2)))
        XCTAssertTrue(ActingModel.endsInsideACharacter(Array(smile.prefix(3))))
        XCTAssertFalse(ActingModel.endsInsideACharacter(smile))

        // (the softmax of two equal logits and of a far lower third)
        [Float(1), 1, -200].withUnsafeBufferPointer { XCTAssertEqual(ActingModel.share(of: 1, in: $0), 0.5) }
        [Float(0), -200].withUnsafeBufferPointer { XCTAssertEqual(ActingModel.share(of: 1, in: $0), 0) }
    }

    /// The share of a token is summed in the order the server's `std::partial_sort(first, first + 20, last)` leaves the
    /// values in: written out plainly here (the values moved as that sort moves them, then added one by one) and compared
    /// to the bit with the package's sum, which passes over what the sort does not touch.
    func testTheSumIsInTheServersOrder() {
        var state: UInt64 = 20261009
        func next() -> Float {   // (a fixed sequence: logits between -12 and 12, a few of them high like a likely token)
            state = state &* 6364136223846793005 &+ 1442695040888963407
            let unit = Float(state >> 40) / Float(1 << 24)
            return unit < 0.001 ? 20 + unit * 3000 : unit * 24 - 12
        }
        for count in [1, 5, 20, 21, 1023, 1024, 1025, 30_000] {
            let logits = (0..<count).map { _ in next() }
            var values = logits
            let top = min(20, count)
            for index in top..<count {
                let lowest = values[..<top].indices.min { values[$0] < values[$1] } ?? 0
                if values[index] > values[lowest] { values.swapAt(index, lowest) }
            }
            values[..<top].sort(by: >)
            var sum: Float = 0
            for value in values { sum += expf(value - values[0]) }
            for token in [0, count / 2, count - 1] {
                let plain = expf(logits[token] - values[0]) / sum
                logits.withUnsafeBufferPointer { XCTAssertEqual(ActingModel.share(of: token, in: $0), plain, "\(count) logits, token \(token)") }
            }
        }
    }
}
