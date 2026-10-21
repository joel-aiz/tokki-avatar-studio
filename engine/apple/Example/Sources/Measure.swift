import ActingModel
import AvatarEngine
import Foundation
import UIKit

// What the acting model costs on this device and whether it judges as the studio does. Nothing here keeps a message's
// text or the model's answer: the logs and the report hold times, counts, the device's state and yes/no comparisons.
// The files are in the app's Documents folder, which the Files app shows (「나의 iPhone」 > AvatarExample).

/// The memory the app takes (MB): what iOS counts against it (phys_footprint, as Xcode's memory gauge shows).
func memoryFootprintMB() -> Double {
    var info = task_vm_info_data_t()
    var count = mach_msg_type_number_t(MemoryLayout<task_vm_info_data_t>.size / MemoryLayout<natural_t>.size)
    let result = withUnsafeMutablePointer(to: &info) {
        $0.withMemoryRebound(to: integer_t.self, capacity: Int(count)) { task_info(mach_task_self_, task_flavor_t(TASK_VM_INFO), $0, &count) }
    }
    return result == KERN_SUCCESS ? Double(info.phys_footprint) / 1_048_576 : -1
}

func thermalName(_ state: ProcessInfo.ThermalState) -> String {
    switch state {
    case .nominal: return "nominal"
    case .fair: return "fair"
    case .serious: return "serious"
    case .critical: return "critical"
    @unknown default: return "unknown"
    }
}

/// The device's model identifier ("iPhone15,2" for an iPhone 14 Pro).
func deviceModel() -> String {
    var system = utsname()
    uname(&system)
    return withUnsafeBytes(of: &system.machine) { String(decoding: $0.prefix(while: { $0 != 0 }), as: UTF8.self) }
}

/// The device's state at a moment: memory, heat, battery.
struct DeviceState: Codable {
    let memoryMB: Double
    let thermal: String
    /// 0 to 1, nil when iOS does not say (the simulator)
    let battery: Double?
    let charging: Bool?

    @MainActor static func now() -> DeviceState {
        let device = UIDevice.current
        device.isBatteryMonitoringEnabled = true
        let level = device.batteryLevel
        var charging: Bool?
        switch device.batteryState {
        case .charging, .full: charging = true
        case .unplugged: charging = false
        default: charging = nil
        }
        return DeviceState(memoryMB: memoryFootprintMB(), thermal: thermalName(ProcessInfo.processInfo.thermalState),
                           battery: level < 0 ? nil : Double(level), charging: charging)
    }
}

func documentsFile(_ name: String) -> URL {
    FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0].appendingPathComponent(name)
}

private let stamp: ISO8601DateFormatter = {
    let format = ISO8601DateFormatter()
    format.formatOptions = [.withInternetDateTime]
    return format
}()

/// One line a judgement of the chat (Documents/acting-log.jsonl): when, how long, the tokens, what it came to, the
/// drawing, the device.
/// `drawing`: what drew the frames while it was judged ("cpu": the CPU, also on a GPU screen while the model ran on the
/// GPU; "gpu"); `screen`: what draws the screen otherwise; `frameMaxMs`: the longest frame (both avatars) while it was
/// judged.
@MainActor func logJudgement(ms: Double, tokens: Int, outcome: String, drawing: String, screen: String, frameMaxMs: Double) {
    let state = DeviceState.now()
    let line: [String: Any] = ["at": stamp.string(from: Date()), "ms": (ms * 10).rounded() / 10, "tokens": tokens, "outcome": outcome,
                               "drawing": drawing, "screen": screen, "frameMaxMs": (frameMaxMs * 10).rounded() / 10,
                               "memoryMB": state.memoryMB.rounded(), "thermal": state.thermal, "battery": state.battery as Any]
    guard let data = try? JSONSerialization.data(withJSONObject: line), var text = String(data: data, encoding: .utf8) else { return }
    text += "\n"
    let url = documentsFile("acting-log.jsonl")
    if let handle = try? FileHandle(forWritingTo: url) {
        handle.seekToEndOfFile()
        handle.write(Data(text.utf8))
        try? handle.close()
    } else {
        try? Data(text.utf8).write(to: url)
    }
}

/// A recorded answer of the studio's server (engine/fixtures/judge_recorded_v6.json, in the app's resources: the model the
/// app runs, the Gemma base with the acting adapter).
private struct Recorded: Decodable {
    struct Request: Decodable {
        let system: String
        let user: String
        let grammar: String
        let max_tokens: Int
    }
    struct Piece: Decodable {
        let piece: String
        let logprob: Double
        init(from decoder: Decoder) throws {
            var pair = try decoder.unkeyedContainer()
            piece = try pair.decode(String.self)
            logprob = try pair.decode(Double.self)
        }
    }
    /// a message of the talk before: [said by this message's sender?, text]
    struct Said: Decodable {
        let mine: Bool
        let text: String
        init(from decoder: Decoder) throws {
            var pair = try decoder.unkeyedContainer()
            mine = try pair.decode(Bool.self)
            text = try pair.decode(String.self)
        }
    }
    struct Case: Decodable {
        let id: String
        let text: String
        let context: [Said]
        let request: Request
        let answer: String
        let tokens: [Piece]
        let seconds: Double
    }
    let cases: [Case]
}

/// The labels as JSON with each beat's sureness taken out (sorted keys, so two read the same when they are), and the
/// sureness of each beat in order.
private func withoutSure(_ labelsJson: String) -> (labels: String, sure: [Double]) {
    guard let data = labelsJson.data(using: .utf8), var object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
        return (labelsJson, [])
    }
    var sure: [Double] = []
    if let beats = object["beats"] as? [Any] {
        object["beats"] = beats.map { beat -> Any in
            guard var beat = beat as? [String: Any] else { return beat }
            if let p = beat.removeValue(forKey: "sure") as? NSNumber { sure.append(p.doubleValue) }
            return beat
        }
    }
    let written = (try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys])).flatMap { String(data: $0, encoding: .utf8) }
    return (written ?? labelsJson, sure)
}

/// One recorded message judged here: how long it took and whether it came to the studio's answer.
struct MeasuredCase: Codable {
    let id: String
    let ms: Double
    /// ...of which the request read, up to the first token (the rest makes the answer's tokens)
    let promptMs: Double
    let tokens: Int
    let finished: Bool
    /// the answer's text is the studio's
    let sameAnswer: Bool
    /// what the engine reads of it (the labels, held back or not) is what it reads of the studio's, but for the sureness
    /// of each sentence, which is a number of the tokens' probabilities (`sureDiff`, `crossed`)
    let sameLabels: Bool
    /// the largest difference of a sentence's sureness from the studio's (nil: no sureness to compare)
    let sureDiff: Double?
    /// a sentence is sure enough here and not in the studio, or the other way round, for how it is judged and acted
    /// (asked again alone under 0.5: TALK_UNSURE; worn mildly under 0.6, angry and fear 0.7: FACE_MIN_P; its emotion
    /// motion whole, and a reading alone taken, from 0.9: WHOLE_MIN_P, ALONE_SURE)
    let crossed: Bool
    /// each sentence's sureness here and in the studio
    let sure: [Double]
    let studioSure: [Double]
    /// the largest difference of a token's log-probability from the studio's (nil: not the same tokens)
    let logprobDiff: Double?
    /// the studio's server took this long (s)
    let studioSeconds: Double
    /// the message asked again alone, as a chat asks it after the talk when a sentence is unsure (`judgeAloneRequest` on
    /// this answer): that generation's time (ms) and tokens; nil when it is not asked
    let aloneMs: Double?
    let aloneTokens: Int?
    /// the judgement as a chat makes it: the first generation and the one alone, if asked (ms)
    let totalMs: Double
    /// the talk before read ahead (`ActingModel.prepare`, as a chat does while it waits for the message): how long it took
    /// (ms, not in `ms`); nil without a talk. `promptKept`: the prompt's tokens that were in the model already.
    let aheadMs: Double?
    let promptKept: Int
    /// the model's computations for the answer and the drafted tokens taken (`ActingModel.generate`'s drafting)
    let steps: Int
    let draftsTaken: Int
    /// `-measure-compare`: the same request asked just before the way it was before (a token at a time, nothing read
    /// ahead): its time and its prompt's (ms); nil otherwise
    let plainMs: Double?
    let plainPromptMs: Double?
}

/// The report of a measurement (Documents/measure-<time>.json).
struct MeasureReport: Codable {
    let startedAt: String
    let device: String
    let system: String
    let gpu: Bool
    let before: DeviceState
    let after: DeviceState
    let peakMemoryMB: Double
    let worstThermal: String
    let seconds: Double
    let cases: [MeasuredCase]
    let summary: String
}

/// The recorded messages judged by the model one after another, `rounds` times over: the times, the device's state and
/// whether each answer is the studio's. `progress(done, all)` is called on the main actor after each.
@MainActor func measureModel(model: ActingModel, bundle: AvatarBundle, gpu: Bool, rounds: Int = 1, compare: Bool = false,
                             progress: @escaping (Int, Int) -> Void) async throws -> (MeasureReport, URL) {
    guard let url = Bundle.main.url(forResource: "judge_recorded_v6", withExtension: "json") else {
        throw NSError(domain: "AvatarExample", code: 2, userInfo: [NSLocalizedDescriptionKey: "judge_recorded_v6.json이 앱 리소스에 없다"])
    }
    let recorded = try JSONDecoder().decode(Recorded.self, from: Data(contentsOf: url))
    let started = Date()
    let before = DeviceState.now()
    var peak = before.memoryMB
    let order = ["nominal", "fair", "serious", "critical"]
    var worst = before.thermal
    var measured: [MeasuredCase] = []
    let all = recorded.cases.count * rounds
    for _ in 0..<rounds {
        for c in recorded.cases {
            try Task.checkCancellation()
            let context = c.context.map { SaidBefore(mine: $0.mine, text: $0.text) }
            let budget = 2 * c.request.max_tokens + 16   // (the bigger budget an app gives: JudgeRequest.runTokens)
            var plain: Generated?
            if compare {   // (the way it was before, just before: the same heat)
                plain = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                                 maxTokens: budget, drafting: false)
            }
            // the talk read ahead as a chat does while it waits, then the studio's request as it was recorded
            var aheadMs: Double?
            if let start = try? judgeTalkStart(bundle: bundle, format: judgeFormat, context: context) {
                let ta = CFAbsoluteTimeGetCurrent()
                try await model.prepare(system: start.system, userStart: start.userStart)
                aheadMs = ((CFAbsoluteTimeGetCurrent() - ta) * 10000).rounded() / 10
            }
            let t0 = CFAbsoluteTimeGetCurrent()
            let generated = try await model.generate(system: c.request.system, user: c.request.user, grammar: c.request.grammar,
                                                     maxTokens: budget)
            let ms = (CFAbsoluteTimeGetCurrent() - t0) * 1000
            let mine = generated.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
            let theirs = c.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
            let read = { (answer: String, tokens: [JudgeToken]) -> (labels: String, sure: [Double]) in
                guard let judged = try? judgeRead(bundle: bundle, format: judgeFormat, text: c.text, answer: answer, tokens: tokens, alone: nil)
                else { return ("error", []) }
                if judged.blocked { return ("blocked \(judged.category)", []) }
                return judged.labelsJson.map(withoutSure) ?? ("rule", [])
            }
            let (here, there) = (read(generated.text, mine), read(c.answer, theirs))
            let samePieces = mine.count == theirs.count && zip(mine, theirs).allSatisfy { $0.piece == $1.piece }
            let diff = samePieces ? zip(mine, theirs).map { abs($0.logprob - $1.logprob) }.max() ?? 0 : nil
            let sureDiff = here.sure.count == there.sure.count && !here.sure.isEmpty ? zip(here.sure, there.sure).map { abs($0 - $1) }.max() : nil
            let side = { (p: Double) -> Int in [0.5, 0.6, 0.7, 0.9].filter { p >= $0 }.count }
            let crossed = here.sure.count != there.sure.count || zip(here.sure, there.sure).contains { side($0) != side($1) }
            // the second generation a chat makes (judge): the message alone, when this answer is unsure of a sentence after the talk
            var aloneMs: Double?
            var aloneTokens: Int?
            if let asked = try? judgeAloneRequest(bundle: bundle, format: judgeFormat, text: c.text, context: context,
                                                  answer: generated.text, tokens: mine) {
                let t1 = CFAbsoluteTimeGetCurrent()
                let again = try await model.generate(system: asked.system, user: asked.user, grammar: asked.grammar,
                                                     maxTokens: Int(asked.runTokens))
                aloneMs = ((CFAbsoluteTimeGetCurrent() - t1) * 10000).rounded() / 10
                aloneTokens = again.tokens.count
            }
            measured.append(MeasuredCase(id: c.id, ms: (ms * 10).rounded() / 10, promptMs: (generated.promptSeconds * 10000).rounded() / 10,
                                         tokens: mine.count, finished: generated.finished,
                                         sameAnswer: generated.text == c.answer, sameLabels: here.labels == there.labels,
                                         sureDiff: sureDiff, crossed: crossed, sure: here.sure, studioSure: there.sure,
                                         logprobDiff: diff, studioSeconds: c.seconds, aloneMs: aloneMs, aloneTokens: aloneTokens,
                                         totalMs: ((ms + (aloneMs ?? 0)) * 10).rounded() / 10, aheadMs: aheadMs,
                                         promptKept: generated.promptKept, steps: generated.steps, draftsTaken: generated.draftsTaken,
                                         plainMs: plain.map { ($0.seconds * 10000).rounded() / 10 },
                                         plainPromptMs: plain.map { ($0.promptSeconds * 10000).rounded() / 10 }))
            let state = DeviceState.now()
            peak = max(peak, state.memoryMB)
            if (order.firstIndex(of: state.thermal) ?? 0) > (order.firstIndex(of: worst) ?? 0) { worst = state.thermal }
            progress(measured.count, all)
            await Task.yield()
        }
    }
    let after = DeviceState.now()
    let times = measured.map(\.ms).sorted()
    let mean = times.reduce(0, +) / Double(max(times.count, 1))
    let median = times.isEmpty ? 0 : times[times.count / 2]
    var battery: Double?
    if let b = before.battery, let a = after.battery { battery = (b - a) * 100 }
    let sureDiff = measured.compactMap(\.sureDiff).max() ?? 0
    let promptMean = measured.map(\.promptMs).reduce(0, +) / Double(max(measured.count, 1))
    #if DEBUG
    let build = "Debug"
    #else
    let build = "Release"
    #endif
    var summary = String(format: "측정 %d건 (%@) · 평균 %.0f ms (프롬프트 %.0f ms) · 중간값 %.0f ms · 최대 %.0f ms · 답 같음 %d/%d · 라벨 같음 %d/%d (확신 차이 최대 %.4f, 문턱 넘음 %d) · 메모리 최대 %.0f MB · 발열 %@→%@ (최악 %@)",
                         measured.count, build, mean, promptMean, median, times.last ?? 0, measured.filter(\.sameAnswer).count, measured.count,
                         measured.filter(\.sameLabels).count, measured.count, sureDiff, measured.filter(\.crossed).count,
                         peak, before.thermal, after.thermal, worst)
    // (a chat's judgement: the first generation and, for the unsure after the talk, the second alone)
    let alone = measured.compactMap(\.aloneMs)
    let totals = measured.map(\.totalMs).sorted()
    summary += String(format: " · 다시 묻기 %d건 (평균 %.0f ms) · 채팅 판정 평균 %.0f ms, 최대 %.0f ms",
                      alone.count, alone.reduce(0, +) / Double(max(alone.count, 1)),
                      totals.reduce(0, +) / Double(max(totals.count, 1)), totals.last ?? 0)
    let ahead = measured.compactMap(\.aheadMs)
    summary += String(format: " · 앞 대화 미리 읽기 %d건 (평균 %.0f ms) · 추측 토큰 평균 %.1f개",
                      ahead.count, ahead.reduce(0, +) / Double(max(ahead.count, 1)),
                      Double(measured.map(\.draftsTaken).reduce(0, +)) / Double(max(measured.count, 1)))
    let plain = measured.compactMap(\.plainMs)
    if !plain.isEmpty {   // (-measure-compare)
        let plainPrompt = measured.compactMap(\.plainPromptMs)
        summary += String(format: " · 비교: 전 방식 평균 %.0f ms (프롬프트 %.0f ms) → 지금 %.0f ms (프롬프트 %.0f ms)",
                          plain.reduce(0, +) / Double(plain.count), plainPrompt.reduce(0, +) / Double(max(plainPrompt.count, 1)),
                          mean, promptMean)
    }
    if let battery { summary += String(format: " · 배터리 %.0f%% 사용", battery) }
    let report = MeasureReport(startedAt: stamp.string(from: started), device: deviceModel(), system: UIDevice.current.systemVersion, gpu: gpu,
                               before: before, after: after, peakMemoryMB: peak, worstThermal: worst,
                               seconds: Date().timeIntervalSince(started), cases: measured, summary: summary)
    let name = "measure-" + stamp.string(from: started).replacingOccurrences(of: ":", with: "") + ".json"
    let file = documentsFile(name)
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
    try encoder.encode(report).write(to: file)
    return (report, file)
}
