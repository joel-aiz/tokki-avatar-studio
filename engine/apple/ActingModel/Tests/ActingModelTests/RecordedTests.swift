import XCTest
@testable import ActingModel

// The model on this machine against the answers the studio's llama-server gave (engine/fixtures/judge_recorded.json,
// written by tools/record_judge.py): the same text, the same token list and the same probabilities, so a message is acted
// the same whether the studio or the device judged it. Needs the model file (ACTING_MODEL_FILE, else
// qwen-acting-v5-Q4_K_M.gguf in tokki-models' output/: $MODEL_PATH/output, or tokki-models/output in a folder above the
// package, after `git lfs pull` there; MODEL_PATH and the files from the environment or the repository's .env.local);
// without it these tests are skipped and say so.
//
// The record is the GPU's (the server ran with -ngl 99). What is held against it depends on where the model computes:
// - on the GPU (a Mac, a device): every answer is the record's, to the record's bars;
// - on the CPU (`gpu: false`, and always on the iOS simulator) the arithmetic is another one: an answer has the right
//   shape, is the same when asked twice, and leaves the record only where the record itself was unsure.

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
        let count: Int   // the message's sentences: the answer has a beat line for each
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

    /// Whether the framework in the package is built from the llama.cpp commit of the server that recorded the answers
    /// (engine/scripts/build-llama-apple.sh pins it and writes it beside the framework). Then each token's log-probability
    /// is the server's (measured: to the last bit on the Mac that recorded); from another commit it is off in the third decimal.
    var isTheFrameworksLlama: Bool { server.commit.count >= 7 && frameworkCommit().hasPrefix(server.commit) }
}

private typealias Tokens = [(piece: String, logprob: Double)]

private let packageDir = URL(fileURLWithPath: #filePath)
    .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()

private func recorded(_ name: String = "judge_recorded.json") throws -> Recorded {
    let url = packageDir.appendingPathComponent("../../fixtures/\(name)").standardizedFileURL
    return try JSONDecoder().decode(Recorded.self, from: Data(contentsOf: url))
}

private let repoDir = packageDir.appendingPathComponent("../../..").standardizedFileURL

/// The repository's .env.local (this machine's own settings), read as ./studio.sh reads it: KEY=value lines, the first
/// of a key kept, an empty value left out, spaces and quotes around a value dropped, a leading ~ is $HOME.
private let localSettings: [String: String] = {
    guard let text = try? String(contentsOf: repoDir.appendingPathComponent(".env.local"), encoding: .utf8) else { return [:] }
    var settings: [String: String] = [:]
    for line in text.components(separatedBy: "\n") {
        guard let eq = line.firstIndex(of: "=") else { continue }
        let key = String(line[..<eq])
        guard key.range(of: "^[A-Za-z_][A-Za-z0-9_]*$", options: .regularExpression) != nil, settings[key] == nil else { continue }
        var value = line[line.index(after: eq)...].trimmingCharacters(in: .whitespacesAndNewlines)
        if value.count >= 2, let quote = value.first, quote == "\"" || quote == "'", value.last == quote {
            value = String(value.dropFirst().dropLast())
        }
        if value.hasPrefix("~") { value = NSHomeDirectory() + value.dropFirst() }
        if !value.isEmpty { settings[key] = value }
    }
    return settings
}()

/// A path this machine sets: the environment's (not empty), else .env.local's; a relative one is from the repository.
private func pathSetting(_ key: String) -> URL? {
    let env = ProcessInfo.processInfo.environment[key].flatMap { $0.isEmpty ? nil : $0 }
    guard let path = env ?? localSettings[key] else { return nil }
    return path.hasPrefix("/") ? URL(fileURLWithPath: path) : repoDir.appendingPathComponent(path).standardizedFileURL
}

/// tokki-models' output/ (the models the app and the studio use, Git LFS there; the adapters in output/lora/): $MODEL_PATH/output, else
/// ../tokki-models/output beside this repository.
private let modelsDir = (pathSetting("MODEL_PATH") ?? repoDir.appendingPathComponent("../tokki-models").standardizedFileURL)
    .appendingPathComponent("output")

/// The Gemma base and its acting adapter (the v6 record's model: tools/record_judge.py --format v6), or a skip that
/// says where they were looked for: $ACTING_BASE_FILE and $ACTING_ADAPTER_FILE, else tokki-models' output/ (MODEL_PATH;
/// each from the environment or .env.local; a pointer of a few bytes before `git lfs pull` is no model).
private func gemmaFiles() throws -> (base: URL, adapter: URL) {
    let base = pathSetting("ACTING_BASE_FILE") ?? modelsDir.appendingPathComponent("gemma4-e2b-Q6_K-p4-v82k.gguf")
    let adapter = pathSetting("ACTING_ADAPTER_FILE") ?? modelsDir.appendingPathComponent("lora").appendingPathComponent("acting-gemma-c3e2-f16.gguf")
    for file in [base, adapter] {
        let size = (try? FileManager.default.attributesOfItem(atPath: file.path)[.size] as? Int) ?? nil
        if (size ?? 0) < 1_000_000 {
            print("ActingModel: skipped, no \(file.path) (tokki-models' output/ after git lfs pull there: MODEL_PATH, or ACTING_BASE_FILE, ACTING_ADAPTER_FILE, in .env.local or the environment)")
            throw XCTSkip("no \(file.lastPathComponent)")
        }
    }
    return (base, adapter)
}

/// The reaction-emoji adapter put on the same base, or a skip: $ACTING_REACTION_FILE (the environment or .env.local),
/// else tokki-models' output/ (MODEL_PATH).
private func reactionFile() throws -> URL {
    let file = pathSetting("ACTING_REACTION_FILE") ?? modelsDir.appendingPathComponent("lora").appendingPathComponent("reaction-gemma-emoji-v5-f16.gguf")
    let size = (try? FileManager.default.attributesOfItem(atPath: file.path)[.size] as? Int) ?? nil
    if (size ?? 0) < 1_000_000 {
        print("ActingModel: skipped, no \(file.path) (tokki-models' output/ after git lfs pull there: MODEL_PATH, or ACTING_REACTION_FILE, in .env.local or the environment)")
        throw XCTSkip("no \(file.lastPathComponent)")
    }
    return file
}

/// The llama.cpp commit the framework in the package was built from (engine/scripts/build-llama-apple.sh writes it).
private func frameworkCommit() -> String {
    let file = packageDir.appendingPathComponent("llama.xcframework.commit")
    return ((try? String(contentsOf: file, encoding: .utf8)) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
}

/// The model file, or a skip that says where it was looked for (a Git LFS pointer of a few bytes is no model).
private func modelFile() throws -> URL {
    let name = "tokki-models/output/qwen-acting-v5-Q4_K_M.gguf"
    func notAPointer(_ file: URL) throws -> URL {
        let size = (try? FileManager.default.attributesOfItem(atPath: file.path)[.size] as? Int) ?? nil
        if (size ?? 0) < 1_000_000 {
            print("ActingModel: skipped, \(file.path) is a Git LFS pointer (git lfs pull in tokki-models)")
            throw XCTSkip("\(file.lastPathComponent) is a Git LFS pointer")
        }
        return file
    }
    if let file = pathSetting("ACTING_MODEL_FILE") {
        if FileManager.default.fileExists(atPath: file.path) { return try notAPointer(file) }
        print("ActingModel: skipped, no model file at ACTING_MODEL_FILE (\(file.path))")
        throw XCTSkip("no model file at ACTING_MODEL_FILE")
    }
    let inModels = modelsDir.appendingPathComponent("qwen-acting-v5-Q4_K_M.gguf")
    if FileManager.default.fileExists(atPath: inModels.path) { return try notAPointer(inModels) }
    var dir = packageDir
    while dir.path != "/" {
        let file = dir.appendingPathComponent(name)
        if FileManager.default.fileExists(atPath: file.path) { return try notAPointer(file) }
        dir = dir.deletingLastPathComponent()
    }
    print("ActingModel: skipped, no \(inModels.path), no \(name) above the package and no ACTING_MODEL_FILE")
    throw XCTSkip("no model file (MODEL_PATH's output/, \(name) above the package, or ACTING_MODEL_FILE)")
}

/// The face names of a request: the alternatives of its grammar's `face ::=` rule.
private func faces(ofGrammar grammar: String) -> Set<String> {
    guard let rule = grammar.components(separatedBy: "\n").first(where: { $0.hasPrefix("face ::=") }) else { return [] }
    let quoted = rule.components(separatedBy: "\"")
    return Set(stride(from: 1, to: quoted.count, by: 2).map { quoted[$0] })
}

/// The probability of each beat line's label (its face and act, not its level), in order: `chat_classify.v4_probs`.
private func confidences(_ tokens: Tokens, faces: Set<String>) -> [Double] {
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

private func seconds(_ work: () async throws -> Void) async rethrows -> Double {
    let t0 = DispatchTime.now().uptimeNanoseconds
    try await work()
    return Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e9
}

/// The memory the process holds, in MB (its `phys_footprint`).
private func footprintMB() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<integer_t>.size)
    let result = withUnsafeMutablePointer(to: &info) {
        $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
    }
    return result == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : -1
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

private func ask(_ model: ActingModel, _ request: Recorded.Request, maxTokens: Int? = nil) async throws -> Generated {
    try await model.generate(system: request.system, user: request.user, grammar: request.grammar,
                             maxTokens: maxTokens ?? request.max_tokens)
}

/// What every answer is, wherever it was computed: its pieces make its text, every log-probability is one (finite, at
/// most 0), and — unless it was `cut` at `maxTokens` — the last entry is the end token's empty piece and no other is
/// empty, there is a beat line for each sentence, each starting with one of the grammar's faces, and after them at most
/// the hidden-feeling (`h,`) and category (`c,`) lines the grammar allows.
private func assertTheShape(_ got: Generated, of request: Recorded.Request, _ id: String, cut: Bool = false,
                            file: StaticString = #filePath, line: UInt = #line) {
    XCTAssertEqual(got.tokens.map(\.piece).joined(), got.text, "\(id): the pieces make the text", file: file, line: line)
    XCTAssertFalse(got.tokens.isEmpty, "\(id): there are tokens", file: file, line: line)
    for (i, token) in got.tokens.enumerated() {
        XCTAssertTrue(token.logprob.isFinite && token.logprob <= 0, "\(id): token \(i) has a log-probability", file: file, line: line)
    }
    let pieces = got.tokens.map(\.piece)
    guard !cut else {
        XCTAssertFalse(pieces.contains(""), "\(id): a cut answer has no end piece", file: file, line: line)
        return
    }
    XCTAssertEqual(pieces.last, "", "\(id): the last entry is the end token's empty piece", file: file, line: line)
    XCTAssertFalse(pieces.dropLast().contains(""), "\(id): only the last piece is empty", file: file, line: line)
    let names = faces(ofGrammar: request.grammar)
    let lines = got.text.components(separatedBy: "\n")
    XCTAssertGreaterThanOrEqual(lines.count, request.count, "\(id): a line for each sentence", file: file, line: line)
    XCTAssertLessThanOrEqual(lines.count, request.count + 2, "\(id): at most two lines after the beats", file: file, line: line)
    for (i, text) in lines.enumerated() {
        let first = text.components(separatedBy: ",")[0]
        if i < request.count {
            XCTAssertTrue(names.contains(first), "\(id): line \(i) starts with a face", file: file, line: line)
        } else {
            XCTAssertTrue(first == "h" || first == "c", "\(id): line \(i) is a hidden-feeling or category line", file: file, line: line)
        }
    }
}

/// On the GPU an answer is the record's: its text, its pieces entry for entry and — with the record's llama.cpp — each
/// token's log-probability within `within` (1e-3). `entries` compares only the first so many (an answer cut at
/// `maxTokens`). Returns the largest log-probability difference.
@discardableResult
private func assertIsTheRecord(_ got: Generated, _ c: Recorded.Case, sameLlama: Bool, entries: Int? = nil, within: Double = 1e-3,
                               file: StaticString = #filePath, line: UInt = #line) -> (value: Double, at: String) {
    let theirs = Array(c.tokens.prefix(entries ?? c.tokens.count))
    XCTAssertEqual(got.text, entries == nil ? c.answer : theirs.map(\.piece).joined(), "\(c.id): the answer", file: file, line: line)
    XCTAssertEqual(got.tokens.map(\.piece), theirs.map(\.piece), "\(c.id): the pieces", file: file, line: line)
    var worst = (value: 0.0, at: "-")
    guard got.tokens.count == theirs.count else { return worst }
    for (i, (mine, theirs)) in zip(got.tokens, theirs).enumerated() {
        let d = abs(mine.logprob - theirs.logprob)
        if sameLlama { XCTAssertLessThanOrEqual(d, within, "\(c.id): the log-probability of token \(i)", file: file, line: line) }
        if d > worst.value { worst = (d, "\(c.id) token \(i)") }
    }
    return worst
}

final class RecordedTests: XCTestCase {
    /// The Gemma base with the acting adapter on (v6, as the app runs it) on the GPU, all sixty of its record: the text,
    /// the token list entry for entry, each token's log-probability within 5e-3 and each sentence's confidence within
    /// 0.02 and on the server's side of 0.5. With the adapter off (scale 0) the base answers otherwise.
    ///
    /// The log-probabilities are not the server's to the last bit, as the Qwen model's are: on the Mac that recorded,
    /// up to 3.2e-3 apart (a sentence's confidence up to 1.7e-3), with every text and token the same. Feeding the prompt
    /// in one batch, without the user's checkpoint, or with the server's 10 threads changes nothing of that; why they
    /// differ is not known.
    func testTheGemmaAnswersAreTheServers() async throws {
        let files = try gemmaFiles()
        let reference = try recorded("judge_recorded_v6.json")
        XCTAssertEqual(reference.cases.count, 60)
        let before = footprintMB()
        var model: ActingModel!
        let load = try seconds { model = try ActingModel(path: files.base, adapters: [files.adapter]) }
        let after = footprintMB()
        let adapterCount = await model.adapterCount
        XCTAssertEqual(adapterCount, 1)
        guard model.usesGPU else { throw XCTSkip("no GPU here: the recorded answers are the GPU's") }
        let sameLlama = reference.isTheFrameworksLlama
        var times: [Double] = []
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        var firstAnswer: Generated?
        for c in reference.cases {
            let got = try await ask(model, c.request)
            firstAnswer = firstAnswer ?? got
            times.append(got.seconds)
            assertTheShape(got, of: c.request, c.id)
            XCTAssertTrue(got.finished, "\(c.id): the answer ends within the studio's budget")
            let worst = assertIsTheRecord(got, c, sameLlama: sameLlama, within: 5e-3)
            if worst.value > tokenDiff.value { tokenDiff = worst }
            let names = faces(ofGrammar: c.request.grammar)
            let mine = confidences(got.tokens, faces: names)
            let theirs = confidences(c.tokens.map { ($0.piece, $0.logprob) }, faces: names)
            XCTAssertEqual(mine.count, theirs.count, "\(c.id): the beat lines")
            for (i, (a, b)) in zip(mine, theirs).enumerated() {
                XCTAssertEqual(a, b, accuracy: 0.02, "\(c.id): the confidence of sentence \(i)")
                XCTAssertEqual(a < 0.5, b < 0.5, "\(c.id): sentence \(i) is on the server's side of 0.5 (\(b) there, \(a) here)")
                if abs(a - b) > confidenceDiff.value { confidenceDiff = (abs(a - b), "\(c.id) sentence \(i)") }
            }
        }
        // asked again after the others (the system turn kept from the request before): the same, to the bit
        let first = try XCTUnwrap(reference.cases.first)
        let again = try await ask(model, first.request)
        XCTAssertEqual(again.tokens.map(\.piece), firstAnswer?.tokens.map(\.piece), "the first request, asked again after the others")
        XCTAssertEqual(again.tokens.map(\.logprob), firstAnswer?.tokens.map(\.logprob), "the first request, asked again after the others")
        // the adapter taken off: the base alone, not the acting model (its answer to the first message differs)
        let off = try await model.generate(system: first.request.system, user: first.request.user, grammar: first.request.grammar,
                                           maxTokens: first.request.max_tokens, adapterScales: [0])
        XCTAssertNotEqual(off.tokens.map(\.logprob), first.tokens.map(\.logprob), "the base alone answers as the acting model")
        let on = try await ask(model, first.request)
        XCTAssertEqual(on.tokens.map(\.piece), firstAnswer?.tokens.map(\.piece), "the adapter on again after it was off")
        XCTAssertEqual(on.tokens.map(\.logprob), firstAnswer?.tokens.map(\.logprob), "the adapter on again after it was off")
        do {
            _ = try await model.generate(system: "a", user: "b", grammar: "", maxTokens: 1, adapterScales: [1, 1])
            XCTFail("two scales for one adapter")
        } catch let error as ActingModelError {
            XCTAssertEqual(error, .requestInvalid)
        }
        print(String(format: "ActingModel (Gemma + adapter): 60 answers, load %.2f s (memory %.0f -> %.0f MB), per message mean %.3f s, max %.3f s",
                     load, before, after, times.reduce(0, +) / Double(max(1, times.count)), times.max() ?? 0))
        print(String(format: "ActingModel (Gemma + adapter): largest log-probability difference %.2e (%@), largest confidence difference %.2e (%@)",
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at)
              + (sameLlama ? "; llama.cpp \(reference.server.commit) here and at the server" : "; NOT the server's llama.cpp"))
    }

    /// The two ways of answering faster, on the GPU, against the record and against the answer a token at a time: the
    /// talk before a message read ahead (`prepare`, as an app does before the message comes) and the rest of a word drafted
    /// (`drafting`). The same tokens as a token at a time, and the record's to the bars of the test above; the times of both,
    /// asked one after the other for each message, are printed.
    func testTheFasterAnswersAreTheServers() async throws {
        let files = try gemmaFiles()
        let reference = try recorded("judge_recorded_v6.json")
        let model = try ActingModel(path: files.base, adapters: [files.adapter])
        guard model.usesGPU else { throw XCTSkip("no GPU here: the recorded answers are the GPU's") }
        let sameLlama = reference.isTheFrameworksLlama
        var plain: [Generated] = []
        var fast: [Generated] = []
        var ahead: [Double] = []
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        let talkEnd = "이번 메시지:\n"
        for c in reference.cases {
            let slow = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                                maxTokens: c.request.max_tokens, drafting: false)
            if let end = c.request.user.range(of: talkEnd) {
                let t0 = DispatchTime.now().uptimeNanoseconds
                try await model.prepare(system: c.request.system, userStart: String(c.request.user[..<end.upperBound]))
                ahead.append(Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e9)
            }
            let got = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                               maxTokens: c.request.max_tokens, drafting: true)
            plain.append(slow)
            fast.append(got)
            XCTAssertEqual(got.tokens.map(\.piece), slow.tokens.map(\.piece), "\(c.id): the same tokens as a token at a time")
            assertTheShape(got, of: c.request, c.id)
            let worst = assertIsTheRecord(got, c, sameLlama: sameLlama, within: 5e-3)
            if worst.value > tokenDiff.value { tokenDiff = worst }
            let names = faces(ofGrammar: c.request.grammar)
            let mine = confidences(got.tokens, faces: names)
            let theirs = confidences(c.tokens.map { ($0.piece, $0.logprob) }, faces: names)
            for (i, (a, b)) in zip(mine, theirs).enumerated() {
                XCTAssertEqual(a, b, accuracy: 0.02, "\(c.id): the confidence of sentence \(i)")
                XCTAssertEqual(a < 0.5, b < 0.5, "\(c.id): sentence \(i) is on the server's side of 0.5 (\(b) there, \(a) here)")
                if abs(a - b) > confidenceDiff.value { confidenceDiff = (abs(a - b), "\(c.id) sentence \(i)") }
            }
        }
        let mean = { (xs: [Double]) in xs.reduce(0, +) / Double(max(1, xs.count)) }
        let talked = fast.filter { $0.promptKept > 0 }
        print(String(format: "ActingModel faster: a token at a time %.3f s a message (prompt %.3f s, %.1f steps); faster %.3f s (prompt %.3f s, %.1f steps, %.1f drafted tokens taken)",
                     mean(plain.map(\.seconds)), mean(plain.map(\.promptSeconds)), mean(plain.map { Double($0.tokens.count) }),
                     mean(fast.map(\.seconds)), mean(fast.map(\.promptSeconds)), mean(fast.map { Double($0.steps + 1) }),
                     mean(fast.map { Double($0.draftsTaken) })))
        print(String(format: "ActingModel faster: %d of %d messages had their talk read ahead (%.3f s ahead, %.0f prompt tokens kept); largest log-probability difference %.2e (%@), confidence %.2e (%@)",
                     talked.count, fast.count, mean(ahead), mean(talked.map { Double($0.promptKept) }),
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at))
    }

    /// How long each way of answering takes, on this machine's GPU: the sixty messages a pass at a time, the ways in the
    /// order a b c d d c b a after a warm-up (the GPU warms and cools as it works), the means of both passes printed. Set
    /// ACTING_BENCH=1 to run it (minutes).
    func testHowLongEachWayTakes() async throws {
        guard ProcessInfo.processInfo.environment["ACTING_BENCH"] == "1" else { throw XCTSkip("ACTING_BENCH=1 runs it") }
        let files = try gemmaFiles()
        let cases = try recorded("judge_recorded_v6.json").cases
        let model = try ActingModel(path: files.base, adapters: [files.adapter])
        guard model.usesGPU else { throw XCTSkip("no GPU here") }
        let talkEnd = "이번 메시지:\n"
        let ways: [(name: String, ahead: Bool, drafting: Bool)] = [("a token at a time", false, false), ("talk read ahead", true, false),
                                                                   ("drafted", false, true), ("both", true, true)]
        var aheadSeconds: [Double] = []
        func pass(_ way: (name: String, ahead: Bool, drafting: Bool)) async throws -> (all: Double, prompt: Double) {
            var all = 0.0, prompt = 0.0
            for c in cases {
                if way.ahead, let end = c.request.user.range(of: talkEnd) {
                    let t0 = DispatchTime.now().uptimeNanoseconds
                    try await model.prepare(system: c.request.system, userStart: String(c.request.user[..<end.upperBound]))
                    aheadSeconds.append(Double(DispatchTime.now().uptimeNanoseconds - t0) / 1e9)
                }
                let got = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                                   maxTokens: c.request.max_tokens, drafting: way.drafting)
                all += got.seconds
                prompt += got.promptSeconds
            }
            return (all / Double(cases.count), prompt / Double(cases.count))
        }
        _ = try await pass(ways[0])   // (warm-up)
        var times: [String: [(all: Double, prompt: Double)]] = [:]
        for way in ways + ways.reversed() { times[way.name, default: []].append(try await pass(way)) }
        for way in ways {
            let t = times[way.name] ?? []
            let all = t.map(\.all).reduce(0, +) / Double(t.count), prompt = t.map(\.prompt).reduce(0, +) / Double(t.count)
            print(String(format: "ActingModel bench: %@ %.3f s a message (prompt %.3f, answer %.3f; passes %@)", way.name, all, prompt,
                         all - prompt, t.map { String(format: "%.3f", $0.all) }.joined(separator: " ")))
        }
        print(String(format: "ActingModel bench: reading the talk ahead took %.3f s a message (before it came)",
                     aheadSeconds.reduce(0, +) / Double(max(1, aheadSeconds.count))))
    }

    /// An adapter that is not there, or not one of this model's, is refused when the model is read.
    func testAnAdapterThatCannotBeReadIsRefused() throws {
        let files = try gemmaFiles()
        XCTAssertThrowsError(try ActingModel(path: files.base, adapters: [URL(fileURLWithPath: "/nonexistent.gguf")], gpu: false)) {
            XCTAssertEqual($0 as? ActingModelError, .adapterNotFound)
        }
        XCTAssertThrowsError(try ActingModel(path: files.base, adapters: [files.base], gpu: false)) {
            XCTAssertEqual($0 as? ActingModelError, .adapterUnreadable)
        }
    }

    /// Adapters swapped on the model read once, on the GPU: the acting adapter swapped for the reaction adapter and back
    /// answers as the model read with the acting adapter, to the bit, both ways of swapping; both put on together answer
    /// as each alone at the scales that take the other off; what was read ahead with one adapter is not gone on from with
    /// another; a file that is not there or is no adapter leaves the base alone, answering as with the adapter off.
    func testAdaptersAreSwappedOnTheBase() async throws {
        let files = try gemmaFiles()
        let reaction = try reactionFile()
        let reference = try recorded("judge_recorded_v6.json")
        let model = try ActingModel(path: files.base, adapters: [files.adapter])
        guard model.usesGPU else { throw XCTSkip("no GPU here: the recorded answers are the GPU's") }
        let c = try XCTUnwrap(reference.cases.first)
        func same(_ a: Generated, _ b: Generated, _ what: String, file: StaticString = #filePath, line: UInt = #line) {
            XCTAssertEqual(a.tokens.map(\.piece), b.tokens.map(\.piece), what, file: file, line: line)
            XCTAssertEqual(a.tokens.map(\.logprob), b.tokens.map(\.logprob), what, file: file, line: line)
        }
        let acting = try await ask(model, c.request)
        assertIsTheRecord(acting, c, sameLlama: reference.isTheFrameworksLlama, within: 5e-3)
        let off = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                           maxTokens: c.request.max_tokens, adapterScales: [0])

        var swaps: [Double] = []
        for swap in [AdapterSwap.keepShared, .readAll] {
            swaps.append(try await seconds { try await model.replaceAdapters([reaction], swap) })
            let count = await model.adapterCount
            XCTAssertEqual(count, 1)
            let other = try await ask(model, c.request)
            XCTAssertNotEqual(other.tokens.map(\.logprob), acting.tokens.map(\.logprob), "\(swap): the reaction adapter answers as the acting one")
            swaps.append(try await seconds { try await model.replaceAdapters([files.adapter], swap) })
            same(try await ask(model, c.request), acting, "\(swap): the acting adapter swapped back")
        }

        // both on the base (the acting adapter stays read), each taken off by its scale
        try await model.replaceAdapters([files.adapter, reaction])
        let count = await model.adapterCount
        XCTAssertEqual(count, 2)
        let both = { (scales: [Float]) in
            try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                     maxTokens: c.request.max_tokens, adapterScales: scales)
        }
        same(try await both([1, 0]), acting, "both read, the acting adapter on")
        same(try await both([0, 0]), off, "both read, both off")

        // read ahead with the acting adapter, swapped away and back: read again, not gone on from
        if let end = c.request.user.range(of: "이번 메시지:\n") {
            try await model.replaceAdapters([files.adapter])
            try await model.prepare(system: c.request.system, userStart: String(c.request.user[..<end.upperBound]))
            try await model.replaceAdapters([reaction])
            try await model.replaceAdapters([files.adapter])
            let again = try await ask(model, c.request)
            XCTAssertEqual(again.promptKept, 0, "what was read ahead before the swap")
            same(again, acting, "asked after a swap that dropped what was read ahead")
        }

        // a file that cannot be put on: the base alone
        for (bad, error) in [(URL(fileURLWithPath: "/nonexistent.gguf"), ActingModelError.adapterNotFound), (files.base, .adapterUnreadable)] {
            try await model.replaceAdapters([files.adapter])
            do {
                try await model.replaceAdapters([reaction, bad])
                XCTFail("\(error): put on")
            } catch let thrown as ActingModelError {
                XCTAssertEqual(thrown, error)
            }
            let left = await model.adapterCount
            XCTAssertEqual(left, 0, "\(error): no adapter left")
            same(try await both([]), off, "\(error): the base alone")
        }
        try await model.replaceAdapters([])
        try await model.replaceAdapters([files.adapter])
        same(try await ask(model, c.request), acting, "the acting adapter after the failures")
        print(String(format: "ActingModel swap: an adapter swapped in %.3f s on average (max %.3f s)",
                     swaps.reduce(0, +) / Double(swaps.count), swaps.max() ?? 0))
    }

    /// On the GPU, all sixty: the text, the token list entry for entry (the end token's empty piece included), each token's
    /// log-probability within 1e-3 and each sentence's confidence within 0.02 of the server's and on the same side of 0.5
    /// (below it a sentence is acted mildly). The framework is built from the llama.cpp commit of the server that recorded
    /// them; when it is not, the test says so and holds only the sentences' bar. Where there is no GPU (the iOS simulator)
    /// the record is not this arithmetic's and the test is skipped, saying so: `testTheAnswersWithoutTheGPU` is the one there.
    func testTheAnswersAreTheServers() async throws {
        let file = try modelFile()
        let reference = try recorded()
        let cases = reference.cases
        XCTAssertEqual(cases.count, 60)
        let before = footprintMB()
        var model: ActingModel!
        let load = try seconds { model = try ActingModel(path: file) }
        let after = footprintMB()
        guard model.usesGPU else {
            print("ActingModel: skipped, no GPU here: the recorded answers are the GPU's and are not held against the CPU's arithmetic")
            throw XCTSkip("no GPU here: the recorded answers are the GPU's")
        }
        let sameLlama = reference.isTheFrameworksLlama
        if !sameLlama {
            print("ActingModel: NOT THE STUDIO'S llama.cpp: the framework is built from '\(frameworkCommit().prefix(9))', the answers "
                  + "were recorded by '\(reference.server.commit)'. The tokens' log-probabilities are NOT checked (only each sentence's "
                  + "confidence, within 0.02). Make them the same: engine/scripts/build-llama-apple.sh, tools/record_judge.py.")
        }

        var times: [Double] = []
        var first: Generated?
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        var nearHalf: [String] = []
        for c in cases {
            let got = try await ask(model, c.request)
            times.append(got.seconds)
            first = first ?? got
            assertTheShape(got, of: c.request, c.id)
            XCTAssertTrue(got.finished, "\(c.id): the answer ends within the studio's budget")
            let worst = assertIsTheRecord(got, c, sameLlama: sameLlama)
            if worst.value > tokenDiff.value { tokenDiff = worst }
            let names = faces(ofGrammar: c.request.grammar)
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
            let again = try await ask(model, q)
            XCTAssertEqual(again.tokens.map(\.piece), first.tokens.map(\.piece), "the first request, asked again after the others")
            XCTAssertEqual(again.tokens.map(\.logprob), first.tokens.map(\.logprob), "the first request, asked again after the others")
            let padded = try await model.generate(system: " \n" + q.system + "\t", user: "\r\n" + q.user + " \n",
                                                  grammar: q.grammar, maxTokens: q.max_tokens)
            XCTAssertEqual(padded.tokens.map(\.logprob), first.tokens.map(\.logprob), "the first request with blanks around its texts")
        }
        print(String(format: "ActingModel: 60 answers, load %.2f s (memory %.0f -> %.0f MB), per message mean %.3f s, max %.3f s",
                     load, before, after, times.reduce(0, +) / Double(max(1, times.count)), times.max() ?? 0))
        print(String(format: "ActingModel: largest log-probability difference %.2e (%@), largest confidence difference %.2e (%@)",
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at)
              + (sameLlama ? "; llama.cpp \(reference.server.commit) here and at the server" : "; NOT the server's llama.cpp"))
        print("ActingModel: confidences within 0.05 of 0.5 (server/here): " + nearHalf.joined(separator: ", "))
    }

    /// Without the GPU (`gpu: false`; the iOS simulator always), the phone experiment's 21 messages. The CPU's arithmetic is
    /// not the record's, so an answer is not held to the record's letter: it has the shape of an answer, is the same when
    /// asked twice, and where it leaves the record, the record itself was unsure of the token it leaves at. How many texts
    /// are equal, which sentences cross 0.5 and the largest differences are printed, not held.
    func testTheAnswersWithoutTheGPU() async throws {
        // An answer may leave the record only at a token the server gave less than this probability. The largest
        // log-probability difference seen on CPU runs that did not leave the record was 0.134; turning a token the server
        // was this sure of (0.75 against at most 0.25 for another) takes about 1.1 (ln 3). A wrong template, grammar or
        // formula leaves the record at tokens the server was sure of, and is caught.
        let unsureBelow = 0.75

        let file = try modelFile()
        let cases = try recorded().cases.filter { $0.source.contains("spike") }
        XCTAssertEqual(cases.count, 21)
        let before = footprintMB()
        var model: ActingModel!
        let load = try seconds { model = try ActingModel(path: file, gpu: false) }
        let after = footprintMB()
        XCTAssertFalse(model.usesGPU)

        var times: [Double] = []
        var first: Generated?
        var equalTexts = 0
        var left: [String] = []
        var tokenDiff = (value: 0.0, at: "-")
        var confidenceDiff = (value: 0.0, at: "-")
        var otherSide: [String] = []
        for c in cases {
            let got = try await ask(model, c.request)
            times.append(got.seconds)
            first = first ?? got
            assertTheShape(got, of: c.request, c.id)
            XCTAssertTrue(got.finished, "\(c.id): the answer ends within the studio's budget")
            if got.text == c.answer { equalTexts += 1 }

            let mine = got.tokens.map(\.piece), theirs = c.tokens.map(\.piece)
            if let at = zip(mine, theirs).enumerated().first(where: { $0.element.0 != $0.element.1 })?.offset
                ?? (mine.count == theirs.count ? nil : min(mine.count, theirs.count)) {
                guard at < c.tokens.count else {
                    XCTFail("\(c.id): the answer goes on after the record's end")
                    continue
                }
                let sure = exp(c.tokens[at].logprob)
                XCTAssertLessThan(sure, unsureBelow, "\(c.id): the answer leaves the record at token \(at), which the server was sure of")
                left.append(String(format: "%@ at token %d (the server's %.3f)", c.id, at, sure))
                continue
            }
            for (i, (a, b)) in zip(got.tokens, c.tokens).enumerated() where abs(a.logprob - b.logprob) > tokenDiff.value {
                tokenDiff = (abs(a.logprob - b.logprob), "\(c.id) token \(i)")
            }
            let names = faces(ofGrammar: c.request.grammar)
            let here = confidences(got.tokens, faces: names)
            let there = confidences(c.tokens.map { ($0.piece, $0.logprob) }, faces: names)
            for (i, (a, b)) in zip(here, there).enumerated() {
                if abs(a - b) > confidenceDiff.value { confidenceDiff = (abs(a - b), "\(c.id) sentence \(i)") }
                if (a < 0.5) != (b < 0.5) { otherSide.append(String(format: "%@ %.4f/%.4f", c.id, b, a)) }
            }
        }
        if let q = cases.first?.request, let first {
            let again = try await ask(model, q)
            XCTAssertEqual(again.tokens.map(\.piece), first.tokens.map(\.piece), "the first request, asked again after the others")
            XCTAssertEqual(again.tokens.map(\.logprob), first.tokens.map(\.logprob), "the first request, asked again after the others")
        }
        print(String(format: "ActingModel without the GPU: 21 answers, load %.2f s (memory %.0f -> %.0f MB), per message mean %.3f s, max %.3f s",
                     load, before, after, times.reduce(0, +) / Double(max(1, times.count)), times.max() ?? 0))
        print("ActingModel without the GPU: \(equalTexts) of 21 texts are the record's; leaving it: "
              + (left.isEmpty ? "none" : left.joined(separator: ", ")))
        print(String(format: "ActingModel without the GPU: among the others, largest log-probability difference %.2e (%@), largest confidence difference %.2e (%@)",
                     tokenDiff.value, tokenDiff.at, confidenceDiff.value, confidenceDiff.at))
        print("ActingModel without the GPU: on the other side of 0.5 (server/here): "
              + (otherSide.isEmpty ? "none" : otherSide.joined(separator: ", ")))
    }

    /// An answer cut at `maxTokens`: that many entries, no end piece, and it says that it is not finished; on the GPU the
    /// record's first entries. Cut exactly where the grammar allows nothing more, it is whole and says so.
    func testAnAnswerCutAtMaxTokens() async throws {
        let model = try ActingModel(path: try modelFile())
        let reference = try recorded()
        let c = try XCTUnwrap(reference.cases.first)
        let got = try await ask(model, c.request, maxTokens: 3)
        XCTAssertEqual(got.tokens.count, 3)
        XCTAssertFalse(got.finished)
        assertTheShape(got, of: c.request, c.id, cut: true)
        if model.usesGPU { assertIsTheRecord(got, c, sameLlama: reference.isTheFrameworksLlama, entries: 3) }

        let face = try XCTUnwrap(c.tokens.first?.piece)   // (one token of the model's: the first of the recorded answer)
        let whole = try await model.generate(system: c.request.system, user: c.request.user, grammar: "root ::= \"\(face)\"", maxTokens: 1)
        XCTAssertEqual(whole.tokens.map(\.piece), [face])
        XCTAssertTrue(whole.finished)
    }

    /// The grammar ends an answer by itself, so a larger budget than the studio's (the engine gives a runner
    /// `2 * max_tokens + 16`, so that no answer is cut before its last line, the one that holds a harmful message back)
    /// changes nothing of an answer that ends within the studio's: the same pieces and log-probabilities, finished.
    func testALargerBudgetChangesNothing() async throws {
        let model = try ActingModel(path: try modelFile())
        let cases = try recorded().cases
        let harmful = cases.filter { $0.source.hasPrefix("harmful") }
        XCTAssertEqual(harmful.count, 3)
        for c in cases.prefix(3) + harmful {
            let own = try await ask(model, c.request)
            let larger = try await ask(model, c.request, maxTokens: 2 * c.request.max_tokens + 16)
            XCTAssertTrue(own.finished, "\(c.id): finished within the studio's budget")
            XCTAssertTrue(larger.finished, "\(c.id): finished within the larger budget")
            XCTAssertEqual(larger.tokens.map(\.piece), own.tokens.map(\.piece), "\(c.id): the pieces with the larger budget")
            XCTAssertEqual(larger.tokens.map(\.logprob), own.tokens.map(\.logprob), "\(c.id): the log-probabilities with the larger budget")
            assertTheShape(larger, of: c.request, c.id)
        }
    }

    /// How many tokens the longest answer the acting grammar allows takes (measured and printed, for the budget a runner
    /// is given): the longest beat, hidden-feeling and category lines by the tokenizer, then the whole answer for one and
    /// for eight sentences, both as the tokenizer splits its text and as the model itself spells it when the grammar
    /// leaves it only that answer. The studio's budget is 12 + 8 for each sentence.
    func testTheLongestAnswerTheGrammarAllows() async throws {
        let model = try ActingModel(path: try modelFile())
        let q = try XCTUnwrap(try recorded().cases.first).request
        func words(ofRule name: String) -> [String] {
            guard let rule = q.grammar.components(separatedBy: "\n").first(where: { $0.hasPrefix(name + " ::=") }) else { return [] }
            let quoted = rule.components(separatedBy: "\"")
            return stride(from: 1, to: quoted.count, by: 2).map { quoted[$0] }
                .filter { $0.count > 1 && $0.allSatisfy { $0.isLetter || $0 == "_" } }
        }
        func longest(_ lines: [String]) async throws -> (line: String, tokens: Int) {
            var best = (line: "", tokens: 0)
            for line in lines {
                let count = try await model.tokens(ofPrompt: line).count
                if count > best.tokens { best = (line, count) }
            }
            return best
        }
        let faceNames = words(ofRule: "face"), acts = words(ofRule: "act"), categories = words(ofRule: "tail")
        XCTAssertEqual([faceNames.count, acts.count, categories.count], [19, 13, 3])
        let beat = try await longest(faceNames.flatMap { face in ([""] + acts.map { "," + $0 }).map { "\(face)\($0),3,hold" } })
        let hidden = try await longest(faceNames.map { "h,\($0),2" })
        let category = try await longest(categories.map { "c,\($0),3" })
        print("ActingModel: the longest lines the grammar allows, in tokens: beat '\(beat.line)' \(beat.tokens), "
              + "hidden feeling '\(hidden.line)' \(hidden.tokens), category '\(category.line)' \(category.tokens)")

        for sentences in [1, 8] {
            let answer = (Array(repeating: beat.line, count: sentences) + [hidden.line, category.line]).joined(separator: "\n")
            let asText = try await model.tokens(ofPrompt: answer).count
            let only = "root ::= \"" + answer.replacingOccurrences(of: "\n", with: "\\n") + "\""
            let spelled = try await model.generate(system: q.system, user: q.user, grammar: only, maxTokens: 400)
            XCTAssertEqual(spelled.text, answer)
            XCTAssertTrue(spelled.finished)
            print("ActingModel: the longest answer for \(sentences) sentence\(sentences == 1 ? "" : "s"): \(asText) tokens as the tokenizer "
                  + "splits it, \(spelled.tokens.count - 1) as the model spells it, and the end token; the studio's budget is "
                  + "\(12 + 8 * sentences), a runner's (2 x + 16) \(2 * (12 + 8 * sentences) + 16)")
        }
    }

    /// A generation that would run for many seconds (a grammar that never ends, 1500 tokens) stops between two tokens,
    /// and the next request is answered as if nothing had been asked before.
    func testACancelledGenerationStops() async throws {
        let model = try ActingModel(path: try modelFile())
        let reference = try recorded()
        let c = try XCTUnwrap(reference.cases.first)
        // (a first answer, so that the long one is among its tokens when it is cancelled, not still starting the GPU)
        let first = try await ask(model, c.request)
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
        let next = try await ask(model, c.request)
        assertTheShape(next, of: c.request, c.id)
        XCTAssertEqual(next.tokens.map(\.piece), first.tokens.map(\.piece), "the request after the cancelled one")
        XCTAssertEqual(next.tokens.map(\.logprob), first.tokens.map(\.logprob), "the request after the cancelled one")
        if model.usesGPU { assertIsTheRecord(next, c, sameLlama: reference.isTheFrameworksLlama) }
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
        let reference = try recorded()
        let c = try XCTUnwrap(reference.cases.first)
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
        // (more tokens than the working memory holds: refused after counting them; more bytes than a text may have:
        //  refused at once, whichever of the three texts it is)
        let long = await kind(q.system, String(repeating: "가나다 ", count: 3000), q.grammar, q.max_tokens)
        XCTAssertEqual(long, .requestTooLong)
        let huge = String(repeating: "a", count: ActingModel.textBytes + 1)
        for (system, user, grammar) in [(huge, q.user, q.grammar), (q.system, huge, q.grammar), (q.system, q.user, huge)] {
            let refused = await kind(system, user, grammar, q.max_tokens)
            XCTAssertEqual(refused, .requestTooLong)
        }
        let got = try await ask(model, q)
        assertTheShape(got, of: q, c.id)
        if model.usesGPU { assertIsTheRecord(got, c, sameLlama: reference.isTheFrameworksLlama) }
    }

    /// The steps taken from the server that need no model: where its prompt batches end (the first recorded request is
    /// 60 tokens, its user message starts at 37: the server's log shows batches ending at 37, 56 and 60; no batch is
    /// longer than 2048), what its template trims, and when it holds a token's bytes back.
    func testTheServersSteps() {
        XCTAssertEqual(ActingModel.batchEnds(count: 60, userStart: 37), [37, 56, 60])
        XCTAssertEqual(ActingModel.batchEnds(count: 600, userStart: 37), [37, 84, 596, 600])
        XCTAssertEqual(ActingModel.batchEnds(count: 3000, userStart: 37), [37, 2085, 2484, 2996, 3000])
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
