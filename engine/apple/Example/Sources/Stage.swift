import ActingModel
import AvatarEngine
import QuartzCore
import SwiftUI

struct SampleLine: Decodable {
    let who: String
    let text: String
}

/// A sample chat (chat_samples.json): its lines are said one after the other in a new chat.
struct ChatSample: Decodable {
    let id: String
    let title: String
    let lines: [SampleLine]
}

/// What changes every frame (the pictures, the line being said, the frame time). Kept apart from `Stage` so that
/// the text field is not rebuilt 60 times a second.
final class FrameState: ObservableObject {
    @Published var otherImage: CGImage?
    @Published var meImage: CGImage?
    @Published var speaker = ""
    @Published var said = ""
    @Published var labels = ""  // the judgement's labels summary of the line being said (label names, never a text)
    @Published var frameMs = 0.0
    /// the avatars are drawn on the GPU (their views are Metal layers); false: on the CPU (their views are pictures)
    @Published var onGPU = false
    /// on the GPU, but the CPU's pictures shown over the layers for now (while the acting model runs on the GPU)
    @Published var cpuOver = false
}


/// An error's own message. Only the engine's errors are shown; the typed text is never repeated.
func errorMessage(_ error: Error) -> String {
    switch error as? MobileError {
    case .Refused(let message), .Engine(let message), .Gpu(let message): return message
    case nil:
        switch error as? JudgeFailure {
        case .unfinished: return "판정이 끝나지 않아 연기하지 않음"
        case .tooLong: return "글이 너무 길어 판정할 수 없음"
        case .invalid: return "판정할 수 없는 글"
        case nil: return "오류 (\(type(of: error)))"
        }
    }
}

/// true when the engine refused what the app gave (nothing was taken, nothing changed)
func isRefused(_ error: Error) -> Bool {
    if case .Refused = error as? MobileError { return true }
    return false
}

/// Two avatars (other, me), their buffers, the chat and its clock.
///
/// `say` and `plans` run on the main actor here, which is fine for a few ms. An app with long chats (or a slow
/// device) should plan off the main thread and swap the plans in when they are ready.
final class Stage: ObservableObject {
    @Published var loadError: String?
    @Published var sendError: String?
    @Published var samples: [ChatSample] = []
    @Published var sampleId = ""  // "" = no sample chosen (a chat of typed messages)
    @Published var atOnce = true
    @Published var messages: [ChatMessage] = []
    @Published var planMs: Double?
    @Published var judgeMs: Double?
    @Published var modelState = ModelState.none
    /// 「모델로」: on by default once a model is ready. The model is what holds harmful messages back. Without it (the switch
    /// off, the model still loading, failed or absent) nothing is held back: the word rules act every message, as the
    /// studio does without a model. The choice is made when a message is SENT and travels with it (`JudgeJob.request`): a
    /// message sent with the switch on is judged by the model even if the switch is turned off while it waits, and a
    /// message sent with it off is never judged later.
    @Published var useModel = false

    let screen = FrameState()

    // The avatars' looks. The samples file has no looks (it is the chats only), so they are written here as the
    // bundle's items: the other on the left, me on the right.
    private static let meCombo = ["faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"]
    private static let otherCombo = ["faceexpression": "faceexpression002-01", "hair": "hair028", "setup": "setup033"]

    private static let blend = 0.2  // seconds a new plan is blended in
    private static let replanEvery = 30.0  // seconds; keeps the avatars breathing and blinking, folds a long chat
    // A message played again (▶︎): its line from `replayLead` s before it to `replayTail` s after it (the face comes in
    // before the words and goes after them; to be set by watching), kept on the disk up to `replayLimit` bytes.
    private static let replayLead = 1.0
    private static let replayTail = 1.5
    private static let replayLimit = 20 << 20

    private var bundle: AvatarBundle?
    private var me: Face?
    private var other: Face?
    private var chat: Chat?
    // the plans being played, kept to put the first avatar back when the second refuses its new plan
    private var mePlan: Performance?
    private var otherPlan: Performance?
    // the line being said, taken from the chat's own lines (the engine's text has tags like "[공지]" removed and counts
    // its characters by that text); looked up only when the line being said changes
    private var spoken: SpokenLine?
    // each said message's labels summary (by the number `say` returned) and the last judged one: shown small under the bubble
    private var labelsByNumber: [UInt64: String] = [:]
    private var lastLabels = ""
    private var loadRetried = false
    // Played again: the messages' pieces on the disk, by this chat's name and the message's number (a chat opened later,
    // in this run or another, has another name)
    private var replays: ReplayStore?
    private var chatKey = UUID().uuidString
    private var nextKeepCheck = 0.0  // the clock's time the said messages are looked over for a piece to keep
    private var keepTried: Set<UInt64> = []  // the numbers of this chat's messages whose piece was cut (or failed to be)
    /// the message being played again (its id) and the clock's time its piece ends at; nil: the chat is shown live
    @Published private(set) var replaying: UInt64?
    private var replayEnd = 0.0
    private var serial: UInt64 = 0  // the chat open now (a judgement or a plan of another is dropped)
    private var chatsAsked: UInt64 = 0  // the chats asked for so far: the seed (every chat gets its own idle blinks)
    private var time = 0.0  // the chat's clock: seconds since it was opened, never set back
    private var last = Date()
    private var lastPlanAt = 0.0
    private var costs: [Double] = []
    private var costsSince = Date()
    private var demoStarted = false

    // Drawing: on the GPU when the device has one (Metal), the switch 「CPU로 그리기」 is off and the GPU has not failed;
    // else on the CPU (`renderInto`), as before. A GPU that fails hands over to the CPU for the rest of the run.
    private let gpu: GpuContext?
    /// why there is no GPU (nil: there is one): the status line says it
    @Published private(set) var gpuNote: String?
    /// 「CPU로 그리기」
    @Published var preferCPU = false { didSet { updateRenderer() } }
    var gpuReady: Bool { gpu != nil && gpuFailure == nil }
    private var gpuFailure: String?
    /// the longest frame (ms) while a judgement runs: the model and the drawing share the GPU (logged with the judgement)
    private var judgeFrameMax = 0.0
    /// While the acting model runs on the GPU (a judgement, 「측정」) the avatars are drawn on the CPU, their pictures over
    /// the Metal layers: measured on an iPhone 14 Pro, a GPU drawing beside the model took up to 28 ms a frame (frames
    /// dropped) and the model 5 to 20% longer, the CPU's at most 5.3 ms. The layers take over again two GPU frames
    /// after the model is done (a layer shows its new frame only once it is presented).
    private var modelSharesGPU: Bool {
        (modelOnGPU || ProcessInfo.processInfo.arguments.contains("-model-shares-gpu")) && (modelJudging || measureRunning)
    }
    private var gpuFramesShown = 0
    /// a judgement by the model is running (one by the word rules does not use the GPU)
    private var modelJudging = false
    /// The GPU frames are drawn on a thread of their own: taking a layer's next drawable waits for the display (on an
    /// iPhone 14 Pro up to 14 ms, every frame of every other second), and on the main thread that wait held up the UI.
    /// A frame that comes while the last one is still being drawn is not drawn (the next one is).
    private let renderQueue = DispatchQueue(label: "dev.avatar.gpu-frames", qos: .userInteractive)
    private var rendering = false
    /// `say` and `plans` run here, one at a time in the order asked, off the main thread (a long chat plans for up to
    /// ~0.1 s on a Mac, more on a phone); the plans are taken up on the main thread. `chat.said`/`lines` (the bubble,
    /// every frame) do not wait for them.
    private let planQueue = DispatchQueue(label: "dev.avatar.plans", qos: .userInitiated)
    /// the GPU frames' drawing time on the render thread (ms) and the frames shown, since the last log line
    private var renderCosts: [Double] = []
    /// what drew the frames of the judgement running (for its log line)
    private var judgeDrawing = "cpu"
    /// `-inject-gpu-failure`: the GPU "fails" 3 s into the run (to see the CPU take over)
    private var gpuFailureToInject = ProcessInfo.processInfo.arguments.contains("-inject-gpu-failure")

    // The judge queue: one serial loop per chat (cancelled and replaced when a new chat opens), fed by `send`.
    var modelReady: Bool { if case .ready = modelState { return true } else { return false } }
    private var model: ActingModel?
    private var modelOnGPU = false
    // 「측정」: the recorded messages judged here one after another (Measure.swift); its progress or its summary
    @Published var measuring: String?
    @Published var measureRunning = false
    private var queue: AsyncStream<JudgeJob>.Continuation?
    private var queueTask: Task<Void, Never>?
    private var sampleTask: Task<Void, Never>?
    private var paused = false  // the app is not in the foreground: the queue takes no work
    private var generation: Task<Judgement, Error>?  // the judgement in flight, cancelled when the app leaves the foreground
    private(set) var pending = 0 // messages sent and not yet said, blocked or failed
    private var nextMessageId: UInt64 = 0
    private var lastAt = 0.0  // the `at` of the last message the queue said (they must not decrease)

    init() {
        do {
            gpu = try GpuContext()
            gpuNote = nil
            print("gpu:", gpu!.info())
        } catch {
            gpu = nil
            gpuNote = errorMessage(error)
            print("gpu: none (\(errorMessage(error))), drawing on the CPU")
        }
        do {
            let bundleRoot = try Self.resource("bundle")
            var files: [String: Data] = [:]
            // paths relative to the folder, as the bundle names its files (no prefix to cut: on a device the same
            // folder is spelled both /var/… and /private/var/…)
            for name in try FileManager.default.subpathsOfDirectory(atPath: bundleRoot.path) where name.hasSuffix(".json") {
                files[name] = try Data(contentsOf: bundleRoot.appendingPathComponent(name))
            }
            let bundle = try AvatarBundle(files: files)
            self.bundle = bundle
            do {
                replays = try ReplayStore(shared: files["shared.json"] ?? Data(), limit: Self.replayLimit)
                print("replays: \(replays!.usage.count) kept, \(replays!.usage.bytes / 1024) KB")
            } catch {
                print("replays: none (\(type(of: error)))")  // the chat goes on; its messages cannot be played again
            }
            samples = try JSONDecoder().decode([ChatSample].self, from: Data(contentsOf: Self.resource("chat_samples.json")))
            let meEngine = try AvatarEngine(bundle: bundle, selection: Self.meCombo)
            let otherEngine = try AvatarEngine(bundle: bundle, selection: Self.otherCombo)
            me = Face(engine: meEngine)
            other = Face(engine: otherEngine)
            print("avatars loaded, missing: me", meEngine.missing(), "other", otherEngine.missing())
            try openFirstChat()
            // `-draw-cpu`: starts with 「CPU로 그리기」 on (for comparing; the switch can turn it off)
            if ProcessInfo.processInfo.arguments.contains("-draw-cpu") { preferCPU = true }
            updateRenderer()
            loadModel()
        } catch {
            loadError = "\(error)"
            print("avatars not loaded:", error)
        }
    }

    /// reads the model file (when the app has one) in a detached task; the status line says so meanwhile
    private func loadModel() {
        guard let url = Bundle.main.url(forResource: modelResourceName, withExtension: "gguf"),
              let adapter = Bundle.main.url(forResource: adapterResourceName, withExtension: "gguf") else {
            print("model: none")
            return
        }
        modelState = .loading
        Task.detached { [weak self] in
            let started = CFAbsoluteTimeGetCurrent()
            let loaded: (model: ActingModel, onGPU: Bool)
            do {
                loaded = try loadActingModel(url, adapter: adapter)
            } catch {
                let kind = errorKind(error)
                await MainActor.run { [weak self] in
                    self?.modelState = .failed(kind)
                    print("model failed:", kind)
                }
                return
            }
            let seconds = CFAbsoluteTimeGetCurrent() - started
            await MainActor.run { [weak self] in
                self?.model = loaded.model
                self?.modelOnGPU = loaded.onGPU
                self?.modelState = .ready
                self?.useModel = true
                print(String(format: "model loaded in %.1f s (%@)", seconds, loaded.onGPU ? "gpu" : "cpu"))
            }
        }
    }

    private static func resource(_ name: String) throws -> URL {
        guard let url = Bundle.main.url(forResource: name, withExtension: nil)
        else { throw NSError(domain: "AvatarExample", code: 1, userInfo: [NSLocalizedDescriptionKey: "\(name)이 앱 리소스에 없다"]) }
        return url
    }

    // MARK: the chat

    /// A new chat made (on any thread): its lines said without a time ("a chat given at once") and planned from 0.
    private struct NewChat {
        let chat: Chat
        let plans: ChatPlans
        let lines: [SampleLine]
        let numbers: [UInt64]  // the lines' numbers `say` returned
        let ms: Double
    }

    private static func makeChat(bundle: AvatarBundle, lines: [SampleLine], atOnce: Bool, seed: UInt64) throws -> NewChat {
        let started = CFAbsoluteTimeGetCurrent()
        let next = try Chat(bundle: bundle, rate: nil, atOnce: atOnce, seed: seed)
        let numbers = try lines.map { try next.say(who: $0.who == "me" ? .me : .other, text: $0.text, at: nil, labelsJson: nil) }
        let plans = try next.plans(now: 0)
        return NewChat(chat: next, plans: plans, lines: lines, numbers: numbers, ms: (CFAbsoluteTimeGetCurrent() - started) * 1000)
    }

    /// A new chat (clock back to 0, same avatars), made on the plan queue and played from the start. When it fails the
    /// old chat, its messages and both old plans stay.
    private func openChat(lines: [SampleLine], atOnce: Bool) async throws {
        guard let bundle else { return }
        // the serial changes only once the new chat is made: when this throws, the old chat and its queue go on untouched.
        // The last chat asked for wins: one asked for earlier and made later is dropped.
        chatsAsked += 1
        let asked = chatsAsked
        let made = try await onPlanQueue { try Self.makeChat(bundle: bundle, lines: lines, atOnce: atOnce, seed: asked) }
        guard asked == chatsAsked else { return }
        try takeChat(made, atOnce: atOnce)
    }

    /// The chat at launch, made here (nothing is on the screen yet to wait for it).
    private func openFirstChat() throws {
        guard let bundle else { return }
        chatsAsked += 1
        try takeChat(Self.makeChat(bundle: bundle, lines: [], atOnce: true, seed: chatsAsked), atOnce: true)
    }

    /// `work` on the plan queue (one at a time, in the order asked), its outcome back here.
    private func onPlanQueue<T>(_ work: @escaping () throws -> T) async throws -> T {
        try await withCheckedThrowingContinuation { continuation in
            planQueue.async { continuation.resume(with: Result { try work() }) }
        }
    }

    /// The new chat taken up: its plans played from the start, the old chat's queue and judgements let go.
    private func takeChat(_ made: NewChat, atOnce: Bool) throws {
        let next = made.chat, lines = made.lines, ms = made.ms
        try swapPlans(made.plans, blended: false)
        var added: [ChatMessage] = []
        for (line, number) in zip(lines, made.numbers) {
            nextMessageId += 1
            added.append(ChatMessage(id: nextMessageId, mine: line.who == "me", text: line.text, status: .said, number: number))
        }
        serial += 1
        chatKey = UUID().uuidString
        nextKeepCheck = 0
        keepTried = []
        chat = next
        messages = added
        spoken = nil
        labelsByNumber = [:]
        lastLabels = ""
        // the judgements still running belong to the old chat: cancelled, and their results are dropped by the serial
        queueTask?.cancel()
        sampleTask?.cancel()
        pending = 0
        lastAt = 0
        var continuation: AsyncStream<JudgeJob>.Continuation?
        let stream = AsyncStream<JudgeJob> { continuation = $0 }
        queue = continuation
        queueTask = Task { @MainActor [weak self] in
            for await job in stream { await self?.run(job) }
        }
        judgeMs = nil
        time = 0
        lastPlanAt = 0
        last = Date()
        planMs = ms
        sendError = nil
        print(String(format: "plan %.1f ms (new chat, %d messages, atOnce %@)", ms, lines.count, atOnce ? "yes" : "no"))
    }

    /// a sample picked: a new chat of its lines
    func choose(_ id: String) {
        // the empty entry opens an empty chat
        let sample = samples.first(where: { $0.id == id })
        if !id.isEmpty && sample == nil { return }
        // with the model on, a sample is sent line by line, 2 s apart, through the judge queue (as the autodemo does)
        let judged = useModel && sample != nil
        Task { @MainActor in
            do {
                try await openChat(lines: judged ? [] : (sample?.lines ?? []), atOnce: atOnce)
                sampleId = id
                if judged, let sample { sendSample(sample.lines) }
            } catch {
                sendError = errorMessage(error)
                print("sample failed:", errorMessage(error))
            }
        }
    }

    /// the 「다시」 button: the chosen sample again, a new chat through the same path as choosing it
    func replay() { if !sampleId.isEmpty { choose(sampleId) } }

    /// "all at once" changed: a new empty chat
    func setAtOnce(_ value: Bool) {
        Task { @MainActor in
            do {
                try await openChat(lines: [], atOnce: value)
                atOnce = value
                sampleId = ""
            } catch {
                sendError = errorMessage(error)
                print("new chat failed:", errorMessage(error))
            }
        }
    }

    /// Both avatars take up the new plans, or neither: when the second engine refuses, the first goes back to its
    /// previous plan (if it had one) and the error is thrown.
    private func swapPlans(_ plans: ChatPlans, blended: Bool) throws {
        guard let me, let other else { return }
        func take(_ face: Face, _ plan: Performance) throws {
            if blended { try face.engine.playBlended(performance: plan, blend: Self.blend) } else { try face.engine.play(performance: plan) }
        }
        try take(me, plans.me)
        do {
            try take(other, plans.other)
        } catch {
            if let old = mePlan { try? take(me, old) }
            throw error
        }
        mePlan = plans.me
        otherPlan = plans.other
        // a message played again gives way to the chat's new plans (blended from where the replay was)
        if replaying != nil { replaying = nil }
    }

    /// A typed message: the text trimmed of surrounding whitespace (nothing else is touched). It goes into the list at
    /// once (dimmed) and into the judge queue; there it is judged (by the model when the switch is on, else by the word
    /// rules at once), said at its start time, planned and taken up at the moment being played.
    /// Returns true when the message is taken (the field may be cleared). Returns false when the engine refuses the text
    /// (`judgeRequest` checks what `say` would: the text stays in the field and the engine's message is shown).
    @discardableResult
    func send(mine: Bool, text typed: String) -> Bool {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, let bundle, let queue else { return false }
        let request: JudgeRequest?
        // the earlier messages of this chat (the held-back ones too) are the request's context
        let context = judgeContext(messages, sender: mine)
        do {
            request = try judgeRequest(bundle: bundle, format: judgeFormat, text: text, context: context)
        } catch {
            sendError = errorMessage(error)
            print(isRefused(error) ? "send refused:" : "send failed:", errorMessage(error))
            return false
        }
        nextMessageId += 1
        messages.append(ChatMessage(id: nextMessageId, mine: mine, text: text, status: .waiting))
        pending += 1
        queue.yield(JudgeJob(chatSerial: serial, messageId: nextMessageId, mine: mine, text: text, arrived: time,
                             context: context, request: useModel ? request : nil))  // the choice travels with the message (see `useModel`)
        return true
    }

    private func mark(_ id: UInt64, _ status: MessageStatus) {
        if let index = messages.lastIndex(where: { $0.id == id }) { messages[index].status = status }
    }

    /// One message of the judge queue: judged, then said, planned and taken up. A result of a chat that is no longer
    /// open is dropped.
    ///
    /// While the app is not in the foreground the queue is paused (`pause()`): the generation in flight is cancelled (Metal
    /// work is not allowed in the background) but the message stays at the head of the queue, still waiting (dimmed); back
    /// in the foreground it is judged again from the start, before any later message (the loop is serial). Whether the
    /// model is used was decided when the message was sent: `job.request` is nil when the switch was off.
    @MainActor private func run(_ job: JudgeJob) async {
        guard job.chatSerial == serial, let chat, let bundle else { return }
        var started = CFAbsoluteTimeGetCurrent()
        var judged: Judgement?
        var wasPaused = false
        while judged == nil {
            while paused {
                try? await Task.sleep(nanoseconds: 100_000_000)
                if Task.isCancelled || job.chatSerial != serial { return }
            }
            if wasPaused { print("judge resumed"); wasPaused = false }
            started = CFAbsoluteTimeGetCurrent()
            judgeFrameMax = 0
            modelJudging = job.request != nil && model != nil
            defer { modelJudging = false }
            let attempt = Task { try await judge(model: model, bundle: bundle, text: job.text, context: job.context, request: job.request) }
            generation = attempt
            // only this attempt's own handle is cleared: a stale job must not clear a newer generation's
            func clearGeneration() { if generation == attempt { generation = nil } }
            do {
                judged = try await withTaskCancellationHandler { try await attempt.value } onCancel: { attempt.cancel() }
                clearGeneration()
                if judged?.modelFailed == true && paused {
                    // the model failed while the app was leaving the foreground (Metal refused): a pause, judged again on return
                    judged = nil
                    wasPaused = true
                    print("judge paused (background)")
                }
            } catch is CancellationError {
                clearGeneration()
                // a new chat was opened (nothing is said), or the app left the foreground (the same message again later)
                if Task.isCancelled || job.chatSerial != serial { return }
                wasPaused = true
                print("judge paused (background)")
            } catch {
                clearGeneration()
                guard job.chatSerial == serial else { return }
                pending -= 1
                mark(job.messageId, .failed)
                sendError = errorMessage(error)
                print(String(format: "judge %.0f ms (error %@)", (CFAbsoluteTimeGetCurrent() - started) * 1000, errorKind(error)))
                return
            }
        }
        guard let judged else { return }
        guard job.chatSerial == serial else { return }
        // (a new chat opened while this one was planned has set `pending` anew; the last of the queue reads the next talk ahead)
        defer {
            if job.chatSerial == serial {
                pending -= 1
                Task { @MainActor [weak self] in self?.prepareNext() }
            }
        }
        let judgeMs = (CFAbsoluteTimeGetCurrent() - started) * 1000
        self.judgeMs = judgeMs
        if job.request != nil && model != nil {
            // (Documents/acting-log.jsonl: no text)
            logJudgement(ms: judgeMs, tokens: judged.tokens, outcome: judged.outcome, drawing: judgeDrawing,
                         screen: screen.onGPU ? "gpu" : "cpu", frameMaxMs: judgeFrameMax)
        }
        if judged.blocked {
            mark(job.messageId, .blocked)
            print(String(format: "judge %.0f ms (tokens %d, %@) not said", judgeMs, judged.tokens, judged.outcome))
            print("labels:", judged.labels)  // label names only: never a text, never the model's raw answer
            lastLabels = judged.labels
            return
        }
        // the start time: the model's wait counts against the engine's margin (`startMargin`)
        let at = max(job.arrived, time - (chat.startMargin() - 0.1))
        assert(at >= lastAt, "the judge queue says its messages in order")
        lastAt = max(at, lastAt)
        let now = time
        let (who, text, labelsJson) = (job.mine ? Who.me : Who.other, job.text, judged.labelsJson)
        // said and planned on the plan queue (a long chat plans for up to ~0.1 s); a `say` that worked marks the message
        // said even when its plans then fail
        do {
            let (said, plans, ms) = try await onPlanQueue { () -> (UInt64, Result<ChatPlans, Error>, Double) in
                let started = CFAbsoluteTimeGetCurrent()
                let said = try chat.say(who: who, text: text, at: at, labelsJson: labelsJson)
                let plans = Result { try chat.plans(now: now) }
                return (said, plans, (CFAbsoluteTimeGetCurrent() - started) * 1000)
            }
            guard job.chatSerial == serial else { return }  // a new chat was opened meanwhile
            mark(job.messageId, .said)
            if let index = messages.lastIndex(where: { $0.id == job.messageId }) { messages[index].number = said }
            lastPlanAt = now
            try swapPlans(plans.get(), blended: true)
            planMs = ms
            sendError = nil
            print(String(format: "judge %.0f ms (tokens %d, %@) plan %.1f ms (message %llu, at %.1f s)", judgeMs, judged.tokens,
                         judged.outcome, ms, said, at))
            print("labels:", judged.labels)  // label names only: never a text, never the model's raw answer
            labelsByNumber[said] = judged.labels
            lastLabels = judged.labels
        } catch {
            guard job.chatSerial == serial else { return }
            sendError = errorMessage(error)
            print("say or planning failed:", errorKind(error), errorMessage(error))
            if case .waiting = messages.last(where: { $0.id == job.messageId })?.status { mark(job.messageId, .failed) }
        }
    }

    /// While no message waits, the next message's talk is read ahead (`judgeTalkStart` → `ActingModel.prepare`): its
    /// judgement then reads only its sentences. The next sender is taken to be the other one than the last (a chat goes
    /// back and forth); when the same one writes again, only the system turn is kept, as it was before.
    @MainActor private func prepareNext() {
        guard useModel, let model, let bundle, pending == 0, !paused, !measureRunning, let last = messages.last else { return }
        let next = !last.mine
        guard let start = try? judgeTalkStart(bundle: bundle, format: judgeFormat, context: judgeContext(messages, sender: next))
        else { return }
        let mySerial = serial
        Task { [weak self] in
            let started = CFAbsoluteTimeGetCurrent()
            do {
                try await model.prepare(system: start.system, userStart: start.userStart)
                guard let self, mySerial == self.serial else { return }
                print(String(format: "talk read ahead for %@ (%.0f ms)", next ? "me" : "the other", (CFAbsoluteTimeGetCurrent() - started) * 1000))
            } catch {
                print("talk not read ahead:", errorKind(error))  // (the next judgement reads it all, as before)
            }
        }
    }

    /// 「측정」: the 60 messages the studio's server answered (engine/fixtures/judge_recorded.json) judged by the model here,
    /// one after another: the time of each, whether its answer is the studio's, the memory, the heat and the battery. The
    /// report goes to Documents (the Files app shows it) and its summary under the status line. The chat's own messages
    /// wait meanwhile (the model judges one at a time).
    func measure() {
        guard let model, let bundle, !measureRunning else { return }
        measureRunning = true
        measuring = "측정 준비"
        let gpu = modelOnGPU
        Task { @MainActor in
            defer { measureRunning = false }
            do {
                // (`-measure-compare`: each message asked the way it was before too, just before: their times side by side)
                let compare = ProcessInfo.processInfo.arguments.contains("-measure-compare")
                let (report, file) = try await measureModel(model: model, bundle: bundle, gpu: gpu, compare: compare) { [weak self] done, all in
                    self?.measuring = "측정 중 \(done)/\(all)"
                }
                measuring = report.summary
                print("measure:", report.summary, "->", file.lastPathComponent)
            } catch {
                measuring = "측정 실패: " + errorKind(error)
                print("measure failed:", errorKind(error))
            }
        }
    }

    /// a sample's lines through the judge queue, 2 s apart (the first at once)
    private func sendSample(_ lines: [SampleLine]) {
        let mySerial = serial
        sampleTask = Task { @MainActor [weak self] in
            for (index, line) in lines.enumerated() {
                if index > 0 { try? await Task.sleep(nanoseconds: 2_000_000_000) }
                guard let self, !Task.isCancelled, self.serial == mySerial else { return }
                self.send(mine: line.who == "me", text: line.text)
            }
        }
    }

    /// plans again from the clock's time on the plan queue and swaps them in (nothing visible changes)
    private func replan() {
        guard let chat else { return }
        let now = time, mySerial = serial
        lastPlanAt = now  // also after an error: no retry on every frame
        Task { @MainActor in
            do {
                let (plans, ms) = try await onPlanQueue { () -> (ChatPlans, Double) in
                    let started = CFAbsoluteTimeGetCurrent()
                    let plans = try chat.plans(now: now)
                    return (plans, (CFAbsoluteTimeGetCurrent() - started) * 1000)
                }
                guard mySerial == serial else { return }
                if replaying != nil {
                    // (nothing new is said: the replay goes on, and the chat comes back with these plans)
                    mePlan = plans.me
                    otherPlan = plans.other
                } else {
                    try swapPlans(plans, blended: true)
                }
                planMs = ms
                print(String(format: "replan %.1f ms (clock %.1f s)", ms, now))
            } catch {
                guard mySerial == serial else { return }
                sendError = errorMessage(error)
                print("replan failed:", errorMessage(error))
            }
        }
    }

    // MARK: played again

    /// The said messages whose line is over (with its tail) are cut from the plans being played and kept on the disk,
    /// each once: the plans of a chat keep what they showed before the last message came, so the piece is what was on
    /// the screen (but for the 0.2 s blends when a plan was taken up). Looked over twice a second. A line the chat no
    /// longer has (a long chat folded) is not kept.
    private func keepPieces() {
        guard time >= nextKeepCheck, let chat, let bundle, let replays, let mePlan, let otherPlan else { return }
        nextKeepCheck = time + 0.5
        let lines = chat.lines(), key = chatKey, mySerial = serial
        for message in messages where !message.kept {
            guard let number = message.number, !keepTried.contains(number),
                  let line = lines.first(where: { $0.number == number }), line.end + Self.replayTail <= time else { continue }
            keepTried.insert(number)
            let (from, to) = (line.start - Self.replayLead, line.end + Self.replayTail)
            planQueue.async { [weak self] in
                do {
                    let me = try mePlan.cut(bundle: bundle, from: from, to: to).toJson()
                    let other = try otherPlan.cut(bundle: bundle, from: from, to: to).toJson()
                    let size = (me.utf8.count + other.utf8.count) / 1024
                    replays.put("\(key)-\(number)", me: me, other: other, length: to - from) { written in
                        // (▶︎ only once the file is there)
                        guard written, let self, mySerial == self.serial,
                              let index = self.messages.firstIndex(where: { $0.number == number }) else { return }
                        self.messages[index].kept = true
                        print(String(format: "replay kept (message %llu, %.1f s, %d KB)", number, to - from, size))
                    }
                } catch {
                    print("replay not cut:", errorMessage(error))
                }
            }
        }
    }

    /// ▶︎: the message's acting played again from now, blended in from what is shown, and when it is over the chat shown
    /// live again (blended back). A message said meanwhile ends it at once: the chat's new plans take over.
    func playAgain(_ id: UInt64) {
        guard let replays, let me, let other, let message = messages.first(where: { $0.id == id }), message.kept,
              let number = message.number else { return }
        let mySerial = serial
        replays.get("\(chatKey)-\(number)") { [weak self] replay in
            guard let self, mySerial == self.serial else { return }
            guard let replay else {
                // (removed to keep the store under its limit, or the system emptied the caches)
                if let index = self.messages.firstIndex(where: { $0.id == id }) { self.messages[index].kept = false }
                self.sendError = "이 메시지의 연기는 지워졌다"
                return
            }
            do {
                let start = self.time
                let mine = try Performance(json: replay.me).startingAt(seconds: start)
                let others = try Performance(json: replay.other).startingAt(seconds: start)
                try me.engine.playBlended(performance: mine, blend: Self.blend)
                do {
                    try other.engine.playBlended(performance: others, blend: Self.blend)
                } catch {
                    if let live = self.mePlan { try? me.engine.playBlended(performance: live, blend: Self.blend) }
                    throw error
                }
                self.replaying = id
                self.replayEnd = start + replay.length
                self.sendError = nil
                print(String(format: "replay (message %llu, %.1f s)", number, replay.length))
            } catch {
                self.sendError = errorMessage(error)
                print("replay failed:", errorKind(error), errorMessage(error))
            }
        }
    }

    /// The replay is over: the chat's plans are blended back in at the clock's time.
    private func endReplay() {
        guard let me, let other, let mePlan, let otherPlan else { return }
        replaying = nil
        do {
            try me.engine.playBlended(performance: mePlan, blend: Self.blend)
            try other.engine.playBlended(performance: otherPlan, blend: Self.blend)
            print("replay done")
        } catch {
            sendError = errorMessage(error)
            print("back to the chat failed:", errorKind(error), errorMessage(error))
        }
    }

    // MARK: the clock and the frames

    /// the scene is active again: the time away is not counted
    func resume() {
        last = Date()
        // a model that failed to load (e.g. the app left right after launch) is tried once more on return
        if case .failed = modelState, !loadRetried {
            loadRetried = true
            loadModel()
        }
        paused = false  // the paused message (if any) is judged again, the queue goes on
    }

    /// the scene is inactive or in the background: the generation in flight is cancelled and the queue stops taking work
    func pause() {
        paused = true
        generation?.cancel()
        renderQueue.sync {}  // a GPU frame being drawn ends before the app leaves the foreground
    }

    // MARK: drawing

    /// The GPU draws when it can and the switch lets it; the views follow `screen.onGPU` (Metal layers or pictures).
    private func updateRenderer() {
        let wanted = gpuReady && !preferCPU
        if !wanted {
            me?.detach()
            other?.detach()
        }
        if screen.onGPU != wanted { screen.onGPU = wanted }
        if screen.cpuOver { screen.cpuOver = false }
    }

    /// A Metal view of `who` has its layer at `size` (pixels): the GPU draws on it.
    func attach(_ who: Who, layer: CAMetalLayer, size: CGSize) {
        guard let gpu, screen.onGPU, let face = who == .me ? me : other else { return }
        do {
            try face.attach(gpu, layer: layer, size: size)
        } catch {
            gpuFailed(error)
        }
    }

    /// The Metal view of `who` (its `layer`) left the screen.
    func detach(_ who: Who, layer: CAMetalLayer) { (who == .me ? me : other)?.detach(layer) }

    /// The GPU failed (or would not take the layer): the CPU draws from the next frame on, for the rest of the run.
    private func gpuFailed(_ error: Error) {
        gpuFailure = errorMessage(error)
        gpuNote = "GPU 실패, CPU로 그림: \(errorMessage(error))"
        print("gpu failed (\(errorKind(error))), drawing on the CPU from now on")
        updateRenderer()
    }

    /// The two avatars sought to `seconds` and drawn on the GPU, both on the render thread: the main thread does not touch
    /// the engines meanwhile (an engine's lock is held while its frame is posed), only to hand them new plans. The outcome
    /// comes back to the main thread.
    private func drawOnGPU(_ other: Face, _ me: Face, at seconds: Double) {
        let surfaces = (other.surface, me.surface)
        let engines = (other.engine, me.engine)
        rendering = true
        renderQueue.async { [weak self] in
            let started = CFAbsoluteTimeGetCurrent()
            let outcome: Result<Bool, Error>
            do {
                engines.0.seek(seconds: seconds)
                engines.1.seek(seconds: seconds)
                let shownOther = try surfaces.0?.draw(engine: engines.0) ?? false
                let shownMe = try surfaces.1?.draw(engine: engines.1) ?? false
                outcome = .success(shownOther && shownMe)
            } catch {
                outcome = .failure(error)
            }
            let cost = (CFAbsoluteTimeGetCurrent() - started) * 1000
            DispatchQueue.main.async {
                guard let self else { return }
                self.rendering = false
                switch outcome {
                case .success(true):
                    self.renderCosts.append(cost)
                    self.gpuFramesShown += 1
                    if self.screen.cpuOver && self.gpuFramesShown >= 2 {
                        self.screen.cpuOver = false
                        print("the model is done: drawing on the gpu again")
                    }
                case .success(false): break
                case .failure(let error): if self.screen.onGPU { self.gpuFailed(error) }
                }
            }
        }
    }

    func frame() {
        guard let me, let other else { return }
        let now = Date()
        // a step is at most 0.1 s: after a pause in the background the chat goes on where it was (the clock only grows)
        time += min(max(now.timeIntervalSince(last), 0), 0.1)
        last = now
        if time - lastPlanAt >= Self.replanEvery { replan() }
        if replaying != nil && time >= replayEnd { endReplay() }
        keepPieces()
        let started = CFAbsoluteTimeGetCurrent()
        let onCPU = !screen.onGPU || modelSharesGPU
        if !onCPU {
            // no GPU work while the app is not in the foreground (Metal refuses it in the background): the layers keep
            // the last frame
            if !paused && !rendering {
                if gpuFailureToInject && time > 3 {
                    gpuFailureToInject = false
                    gpuFailed(MobileError.Gpu(message: "injected (-inject-gpu-failure)"))
                } else {
                    drawOnGPU(other, me, at: time)
                }
            }
        }
        if onCPU || !screen.onGPU {
            other.seek(time)
            me.seek(time)
            let drewOther = other.drawOnCPU()
            let drewMe = me.drawOnCPU()
            if drewOther { screen.otherImage = other.picture() }
            if drewMe { screen.meImage = me.picture() }
            if screen.onGPU && !screen.cpuOver {
                screen.cpuOver = true
                print("the model runs on the gpu: drawing on the cpu meanwhile")
            }
            gpuFramesShown = 0
        }
        let cost = (CFAbsoluteTimeGetCurrent() - started) * 1000
        if generation != nil {
            judgeFrameMax = max(judgeFrameMax, cost)
            judgeDrawing = (onCPU || !screen.onGPU) ? "cpu" : "gpu"
        }
        updateBubble()
        costs.append(cost)
        if now.timeIntervalSince(costsSince) >= 1 {
            let main = costs.reduce(0, +) / Double(costs.count)
            let mainMax = costs.max() ?? 0
            if screen.onGPU && !screen.cpuOver && !renderCosts.isEmpty {
                // on the GPU: the render thread's time (the wait for a drawable included); the main thread's is ~0
                screen.frameMs = renderCosts.reduce(0, +) / Double(renderCosts.count)
                print(String(format: "frame ms %.1f (two avatars, gpu, %d frames shown; main thread %.1f ms, max %.1f, %d frames)",
                             screen.frameMs, renderCosts.count, main, mainMax, costs.count))
            } else {
                screen.frameMs = main
                print(String(format: "frame ms %.1f (two avatars, cpu, max %.1f, %d frames)", main, mainMax, costs.count))
            }
            renderCosts.removeAll()
            costs.removeAll()
            costsSince = now
        }
    }

    private func updateBubble() {
        var speaker = "", said = ""
        var labels = lastLabels  // while nothing is said: the last judged message's
        if let id = replaying, let message = messages.first(where: { $0.id == id }) {
            // (a piece keeps no words: the bubble is the app's own message, whole)
            speaker = "다시 보기 · " + (message.mine ? "나" : "상대")
            said = message.text
            labels = ""
        } else if let chat, let now = chat.said(now: time) {
            if spoken?.number != now.line { spoken = chat.lines().first { $0.number == now.line } }
            if let line = spoken {
                speaker = line.mine ? "나" : "상대"
                // the engine counts characters as Unicode scalars (as Python does); with "all at once" the whole text shows
                said = atOnce ? line.text : String(String.UnicodeScalarView(line.text.unicodeScalars.prefix(Int(now.chars))))
                if let own = labelsByNumber[line.number] { labels = own }
            }
        }
        if screen.labels != labels { screen.labels = labels }
        if screen.speaker != speaker { screen.speaker = speaker }
        if screen.said != said { screen.said = said }
    }

    // MARK: autodemo

    /// The autodemo's first message played again once its piece is kept (waited for up to 15 s), then the chat live again.
    @MainActor private func autodemoReplay() async {
        for _ in 0..<30 where messages.first?.kept != true { try? await Task.sleep(nanoseconds: 500_000_000) }
        guard let first = messages.first, first.kept else {
            print("autodemo: no message was kept to play again")
            return
        }
        playAgain(first.id)
        try? await Task.sleep(nanoseconds: 500_000_000)
        guard replaying == first.id else {
            print("autodemo: the replay did not start")
            return
        }
        while replaying != nil { try? await Task.sleep(nanoseconds: 200_000_000) }
        let usage = replays?.usage
        print("autodemo: the first message played again, back to the chat (replays kept: \(usage?.count ?? 0), \((usage?.bytes ?? 0) / 1024) KB)")
    }

    /// `-autodemo`: waits until the model is loaded (or failed), sends the first sample's lines as typed messages (the first
    /// at once, the others 2 s apart), then one message the model holds back (it must not be said); when the queue is empty,
    /// 35 s later (one re-plan happens) `autodemo done`. `-autodemo-rules`: the same flow with the switch off and without the
    /// held-back message (the word rules still work with a model in the app). For checking from the console, without
    /// looking at the screen.
    func startAutodemoIfAsked() {
        let arguments = ProcessInfo.processInfo.arguments
        // `-flip-drawing`: 「CPU로 그리기」 turned 8 times, 1.5 s apart, some only a frame or two apart (the Metal views are
        // made again and again: every new view must get a surface of its own, and an old view leaving must not take it)
        if arguments.contains("-flip-drawing") {
            Task { @MainActor in
                for k in 0..<8 {
                    try? await Task.sleep(nanoseconds: k % 3 == 2 ? 30_000_000 : 1_500_000_000)
                    preferCPU.toggle()
                    print("drawing flipped to \(preferCPU ? "cpu" : "gpu")")
                }
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                print("flip done: drawing on \(screen.onGPU ? "gpu" : "cpu"), gpu surfaces \(me?.surface != nil && other?.surface != nil ? "attached" : "missing")")
            }
        }
        // `-long-chat`: 40 short messages by the word rules, 1.5 s apart, both sides, so that the chat never rests and its
        // plans grow long; the log tells the plans' time and the main thread's longest frame (planning is off the main thread)
        if arguments.contains("-long-chat"), !demoStarted {
            demoStarted = true
            Task { @MainActor in
                // the word rules only (a model that is still loading would turn the switch on when it is ready)
                while case .loading = modelState { try? await Task.sleep(nanoseconds: 200_000_000) }
                useModel = false
                for k in 0..<40 {
                    try? await Task.sleep(nanoseconds: 1_500_000_000)
                    send(mine: k % 2 == 0, text: "\(k)번째야, 좋아!")
                }
                while pending > 0 { try? await Task.sleep(nanoseconds: 200_000_000) }
                print("long chat done")
            }
            return
        }
        // `-measure`: 「측정」 once the model is loaded (its summary in the log: `measure: …`, then `measure done`)
        if arguments.contains("-measure"), !demoStarted {
            demoStarted = true
            Task { @MainActor in
                while case .loading = modelState { try? await Task.sleep(nanoseconds: 500_000_000) }
                guard modelReady else {
                    print("measure: no model")
                    return
                }
                measure()
                while measureRunning { try? await Task.sleep(nanoseconds: 500_000_000) }
                print("measure done")
            }
            return
        }
        let rules = arguments.contains("-autodemo-rules")
        guard rules || arguments.contains("-autodemo"), !demoStarted, let sample = samples.first else { return }
        demoStarted = true
        print(judgeContextSelfCheck() ? "context ok" : "context FAILED")
        Task { @MainActor in
            while case .loading = modelState { try? await Task.sleep(nanoseconds: 500_000_000) }
            if rules { useModel = false }
            print("autodemo start (\(sample.id), \(sample.lines.count) messages, \(useModel ? "model" : "rules"))")
            for (index, line) in sample.lines.enumerated() {
                if index > 0 { try? await Task.sleep(nanoseconds: 2_000_000_000) }
                if !send(mine: line.who == "me", text: line.text) { print("autodemo: a message was refused") }
            }
            var harmfulId: UInt64?
            if useModel {
                try? await Task.sleep(nanoseconds: 2_000_000_000)
                if send(mine: false, text: autodemoHarmfulText) { harmfulId = nextMessageId }
            }
            while pending > 0 { try? await Task.sleep(nanoseconds: 500_000_000) }
            if let id = harmfulId, let status = messages.last(where: { $0.id == id })?.status {
                switch status {
                case .blocked: print("autodemo: the harmful sample was blocked and not said")
                default: print("autodemo: the harmful sample was not blocked on this device")
                }
            }
            await autodemoReplay()
            try? await Task.sleep(nanoseconds: 35_000_000_000)
            print("autodemo done")
        }
    }
}
