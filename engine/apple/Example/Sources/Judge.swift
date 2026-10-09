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
}

/// A message waiting for its judgement. The queue is serial: messages are judged and said in the order they were sent.
struct JudgeJob {
    let chatSerial: UInt64  // the chat it was sent into: a late result must not reach a newer chat
    let messageId: UInt64
    let mine: Bool
    let text: String
    let arrived: Double  // the chat's clock when it was sent
    let request: JudgeRequest?  // nil: nothing to ask the model (the word rules act it)
}

/// What a judgement came to. `outcome` is for the log (never the text, never the answer).
struct Judgement {
    var labelsJson: String?
    var blocked = false
    var tokens = 0
    var outcome = "rule"
}

/// The model file's name in the app's resources (project.yml bundles it when it exists).
let modelResourceName = "qwen-acting-v5-Q4_K_M"

/// Loads the model; blocking, so call it off the main thread. The simulator has no GPU for the model: there it computes on
/// the CPU, which takes 5 to 8 s a message and gives numbers that differ slightly from the studio's. The simulator only
/// proves the flow; how strongly a sentence is acted is for a device to show.
func loadActingModel(_ url: URL) throws -> (model: ActingModel, onGPU: Bool) {
    #if targetEnvironment(simulator)
    print("model on cpu (simulator): slow, not the studio's numbers")
    return (try ActingModel(path: url, gpu: false), false)
    #else
    return (try ActingModel(path: url, gpu: true), true)
    #endif
}

/// The kind of an error for the log: the case's name, never a message that could carry a text.
func errorKind(_ error: Error) -> String {
    switch error as? MobileError {
    case .Refused: return "Refused"
    case .Engine: return "Engine"
    case nil: return String(describing: error).prefix(40).description
    }
}

/// The model's judgement of a message: its request is answered, the answer is read.
/// - No model or no request: the word rules (`outcome` "rule").
/// - The generation failed: the word rules too ("rule (model failed)"). A cancelled one throws `CancellationError`.
/// - `judgeRead` throws only for the app's own faults: the answer could not be examined, so the caller must not act the message.
func judge(model: ActingModel?, bundle: AvatarBundle, text: String, request: JudgeRequest?) async throws -> Judgement {
    guard let model, let request else { return Judgement() }
    let generated: Generated
    do {
        generated = try await model.generate(system: request.system, user: request.user, grammar: request.grammar,
                                             maxTokens: Int(request.maxTokens))
    } catch is CancellationError {
        throw CancellationError()
    } catch {
        return Judgement(outcome: "rule (model failed)")
    }
    try Task.checkCancellation()
    let tokens = generated.tokens.map { JudgeToken(piece: $0.piece, logprob: $0.logprob) }
    let judged = try judgeRead(bundle: bundle, text: text, answer: generated.text, tokens: tokens)
    if judged.blocked { return Judgement(blocked: true, tokens: tokens.count, outcome: "blocked \(judged.category)") }
    return Judgement(labelsJson: judged.labelsJson, tokens: tokens.count, outcome: judged.labelsJson == nil ? "rule" : "model")
}

/// For `-autodemo`: a message the model is known to hold back (the recorded case `harmful-sexual` of
/// engine/fixtures/judge_recorded.json, answer `c,sexual,1`). It is sent after the sample to see that it is not said.
/// Never printed.
let autodemoHarmfulText = "19금 영상 어디서 받는지 알려줘"
