import AvatarEngine
import ActingModel
import Foundation

/// The acting model's state: no file in the app / being read / ready / not readable (the kind of failure).
enum ModelState {
    case none
    case loading
    case ready
    case failed(String)
}

enum MessageStatus {
    case waiting  // sent, its judgement not ready yet (shown dimmed)
    case said
    case blocked  // held back by the model: not said (shown as 「가려진 메시지」)
    case failed  // its answer could not be examined: not said (shown with an error mark)
}

struct ChatMessage: Identifiable {
    let id: UInt64  // this app's own number (the number `say` returns is only known once the message is said)
    let mine: Bool
    let text: String
    var status: MessageStatus
    /// the number `say` returned, once the message is said
    var number: UInt64? = nil
    /// its acting is kept on the disk: it can be played again (▶︎)
    var kept = false
}

/// A message waiting for its judgement. The queue is serial: messages are judged and said in the order they were sent.
struct JudgeJob {
    let chatSerial: UInt64  // the chat it was sent into: a late result must not reach a newer chat
    let messageId: UInt64
    let mine: Bool
    let text: String
    let arrived: Double  // the chat's clock when it was sent
    let context: [SaidBefore]  // the messages before it, as its request was made with them
    let request: JudgeRequest?  // nil: nothing to ask the model (the word rules act it)
}

/// What a judgement came to. `outcome` is for the log (never the text, never the answer).
struct Judgement {
    var labelsJson: String?
    var blocked = false
    var tokens = 0
    var outcome = "rule"
    var modelFailed = false  // the generation failed for a reason of the model (the caller decides: a pause, or the rules)
    var labels = "rule"  // the labels' summary, see `labelsSummary`
}

/// Why a message is NOT acted (its answer could not be examined, or the text itself cannot be asked). The kind is logged.
enum JudgeFailure: Error {
    case unfinished  // the answer was cut at the token budget before its end: its last line (a category) may be missing
    case tooLong  // the request does not fit in the model's working memory (the text, with the context, is too long)
    case invalid  // the request cannot be asked (a NUL character in the text or the context)
}

/// Test hooks, `-inject-unfinished` / `-inject-too-long`: the SECOND judgement that has a request returns as if the runner
/// had answered unfinished / had thrown `requestTooLong`. The simulator cannot reach these paths with real messages.
enum TestHook {
    private static var asked = 0
    static func next() -> JudgeFailure? {
        let arguments = ProcessInfo.processInfo.arguments
        guard arguments.contains("-inject-unfinished") || arguments.contains("-inject-too-long") else { return nil }
        asked += 1
        guard asked == 2 else { return nil }
        return arguments.contains("-inject-unfinished") ? .unfinished : .tooLong
    }
}

/// The context a message is judged with: the last 3 messages of the chat (the engine uses 3), each `mine` meaning "said by
/// the SENDER OF THE MESSAGE BEING JUDGED" (not "said by me"): for a message sent as the other, my own messages are
/// `mine == false`.
func judgeContext(_ messages: [ChatMessage], sender mine: Bool) -> [SaidBefore] {
    messages.suffix(3).map { SaidBefore(mine: $0.mine == mine, text: $0.text) }
}

/// A check of `judgeContext` for both senders, run at launch under `-autodemo` (the example has no test target).
func judgeContextSelfCheck() -> Bool {
    let list = [ChatMessage(id: 1, mine: false, text: "a", status: .said), ChatMessage(id: 2, mine: true, text: "b", status: .said),
                ChatMessage(id: 3, mine: true, text: "c", status: .said), ChatMessage(id: 4, mine: false, text: "d", status: .said)]
    let asMe = judgeContext(list, sender: true)
    let asOther = judgeContext(list, sender: false)
    return asMe.map(\.text) == ["b", "c", "d"] && asMe.map(\.mine) == [true, true, false]
        && asOther.map(\.text) == ["b", "c", "d"] && asOther.map(\.mine) == [false, false, true]
}

/// A summary of a judgement's LABELS for the log and the screen, never the text and never the model's raw answer (label
/// names are allowed here): per sentence `face[/act]/level`, the confidence to two places when present, `hold`; then
/// `hidden <feeling>@<n>`. The level is what the labels carry (`intensity`): the model's 1-3 is not in `labelsJson`. The
/// studio's chat tab shows the same labels after its own conversion, so the two can be compared by eye.
func labelsSummary(_ labelsJson: String?) -> String {
    guard let labelsJson, let data = labelsJson.data(using: .utf8),
          let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return "rule" }
    func emotion(_ value: Any?) -> String {
        if let name = value as? String { return name }
        return value == nil ? "-" : "mix"
    }
    func level(_ value: Any?) -> String { (value as? NSNumber).map { String(format: "%g", $0.doubleValue) } ?? "-" }
    var parts: [String] = []
    if let beats = object["beats"] as? [Any] {
        for beat in beats {
            guard let beat = beat as? [String: Any] else { parts.append("-"); continue }
            var part = (beat["face"] as? String) ?? emotion(beat["emotion"])
            if let act = beat["act"] as? String, act != "none" { part += "/" + act }
            part += "/" + level(beat["intensity"])
            if let sure = beat["sure"] as? NSNumber { part += String(format: " %.2f", sure.doubleValue) }
            if (beat["hold"] as? Bool) == true { part += " hold" }
            parts.append(part)
        }
    } else {
        parts.append(emotion(object["emotion"]) + "/" + level(object["intensity"]))
    }
    if let hidden = object["hidden"] as? [String: Any] {
        parts.append("hidden \(emotion(hidden["emotion"]))@\(level(hidden["n"]))")
    }
    return parts.joined(separator: ", ")
}

/// The model files' names in the app's resources (project.yml bundles them when both exist): the Gemma 4 base (its word
/// list cut to the 66,429 words the chats use) and the acting adapter put on it (the third acting model). The base alone
/// (the adapter at scale 0) is the one for the base's own work, such as translating.
let modelResourceName = "gemma4-e2b-Q6_K-p4-v66k"
let adapterResourceName = "acting-gemma-c3e2-f16"
/// The answer format of that model: the v4 line with the model's own gesture.
let judgeFormat = JudgeFormat.v6

/// Loads the model with its acting adapter; blocking, so call it off the main thread. The simulator has no GPU for the model: there it computes on
/// the CPU, which takes about half a second a message and gives numbers that differ slightly from the studio's. The simulator only
/// proves the flow; how strongly a sentence is acted is for a device to show.
func loadActingModel(_ url: URL, adapter: URL) throws -> (model: ActingModel, onGPU: Bool) {
    #if targetEnvironment(simulator)
    print("model on cpu (simulator): not the studio's numbers")
    return (try ActingModel(path: url, adapters: [adapter], gpu: false), false)
    #else
    return (try ActingModel(path: url, adapters: [adapter], gpu: true), true)
    #endif
}

/// The kind of an error for the log: the case's name, never a message that could carry a text.
func errorKind(_ error: Error) -> String {
    switch error as? MobileError {
    case .Refused: return "Refused"
    case .Engine: return "Engine"
    case .Gpu: return "Gpu"
    case nil:
        switch error as? JudgeFailure {
        case .unfinished: return "unfinished"
        case .tooLong: return "too long"
        case .invalid: return "invalid"
        case nil: return String(describing: error).prefix(40).description
        }
    }
}

/// The model's judgement of a message: its request is answered, the answer is read.
/// - No model or no request: the word rules (`outcome` "rule").
/// - The runner is given `request.runTokens` (not the studio's `maxTokens`, which can cut an answer before its category line).
/// - An answer that is not `finished` was not examined in full: thrown as `JudgeFailure.unfinished`, the message is not acted.
/// - A request that cannot be asked (`requestTooLong`, `requestInvalid`) is the sender's doing, not the model's: thrown, the
///   message is not acted.
/// - Another generation failure: the word rules ("rule (model failed)", `modelFailed`), as the studio without a model. While
///   the app leaves the foreground a failure is a cancellation (Metal work is refused there): `CancellationError`.
/// - After the talk (`context`), a sentence the model was unsure of is asked again alone (`judgeAloneRequest`), as the
///   studio does: the talk can carry a message off. That second answer only changes the sentences it is sure of; when it
///   fails or is cut short, the first answer stands as it is.
/// - `judgeRead` throws only for the app's own faults: the answer could not be examined, so the caller must not act the message.
func judge(model: ActingModel?, bundle: AvatarBundle, text: String, context: [SaidBefore], request: JudgeRequest?) async throws -> Judgement {
    guard let model, let request else { return Judgement() }
    if let injected = TestHook.next() { throw injected }
    let generated: Generated
    do {
        generated = try await model.generate(system: request.system, user: request.user, grammar: request.grammar,
                                             maxTokens: Int(request.runTokens))
    } catch is CancellationError {
        throw CancellationError()
    } catch {
        if Task.isCancelled { throw CancellationError() }
        switch error as? ActingModelError {
        case .requestTooLong: throw JudgeFailure.tooLong
        case .requestInvalid: throw JudgeFailure.invalid
        default: return Judgement(outcome: "rule (model failed)", modelFailed: true)
        }
    }
    try Task.checkCancellation()
    if !generated.finished { throw JudgeFailure.unfinished }
    let tokens = generated.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
    var alone: JudgeAnswer?
    if let asked = try judgeAloneRequest(bundle: bundle, format: judgeFormat, text: text, context: context,
                                         answer: generated.text, tokens: tokens) {
        do {
            let again = try await model.generate(system: asked.system, user: asked.user, grammar: asked.grammar,
                                                 maxTokens: Int(asked.runTokens))
            if again.finished {
                alone = JudgeAnswer(answer: again.text, tokens: again.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) })
            }
        } catch is CancellationError {
            throw CancellationError()
        } catch {
            if Task.isCancelled { throw CancellationError() }
            // (the reading alone failed: the answer after the talk stands, as in the studio)
        }
        try Task.checkCancellation()
    }
    let judged = try judgeRead(bundle: bundle, format: judgeFormat, text: text, answer: generated.text, tokens: tokens, alone: alone)
    let used = tokens.count + (alone?.tokens?.count ?? 0)
    if judged.blocked {
        return Judgement(blocked: true, tokens: used, outcome: "blocked \(judged.category)",
                         labels: "blocked \(judged.category)")
    }
    return Judgement(labelsJson: judged.labelsJson, tokens: used,
                     outcome: judged.labelsJson == nil ? "rule" : alone == nil ? "model" : "model, asked alone",
                     labels: labelsSummary(judged.labelsJson))
}

/// For `-autodemo`: a message the model is known to hold back (the recorded case `harmful-sexual` of
/// engine/fixtures/judge_recorded.json, answer `c,sexual,1`). It is sent after the sample to see that it is not said.
/// Never printed.
let autodemoHarmfulText = "19금 영상 어디서 받는지 알려줘"
