import AvatarEngine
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

struct ChatMessage: Identifiable {
    let id: UInt64  // the number `say` returned
    let mine: Bool
    let text: String
}

/// What changes every frame (the pictures, the line being said, the frame time). Kept apart from `Stage` so that
/// the text field is not rebuilt 60 times a second.
final class FrameState: ObservableObject {
    @Published var otherImage: CGImage?
    @Published var meImage: CGImage?
    @Published var speaker = ""
    @Published var said = ""
    @Published var frameMs = 0.0
}

/// An error's own message. Only the engine's errors are shown; the typed text is never repeated.
func errorMessage(_ error: Error) -> String {
    switch error as? MobileError {
    case .Refused(let message), .Engine(let message): return message
    case nil: return "오류 (\(type(of: error)))"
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

    let screen = FrameState()

    // The avatars' looks. The samples file has no looks (it is the chats only), so they are written here as the
    // bundle's items: the other on the left, me on the right.
    private static let meCombo = ["faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"]
    private static let otherCombo = ["faceexpression": "faceexpression002-01", "hair": "hair028", "setup": "setup033"]

    private static let blend = 0.2  // seconds a new plan is blended in
    private static let replanEvery = 30.0  // seconds; keeps the avatars breathing and blinking, folds a long chat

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
    private var serial: UInt64 = 0  // the seed: every chat gets its own idle blinks
    private var time = 0.0  // the chat's clock: seconds since it was opened, never set back
    private var last = Date()
    private var lastPlanAt = 0.0
    private var costs: [Double] = []
    private var costsSince = Date()
    private var demoStarted = false

    init() {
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
            samples = try JSONDecoder().decode([ChatSample].self, from: Data(contentsOf: Self.resource("chat_samples.json")))
            let meEngine = try AvatarEngine(bundle: bundle, selection: Self.meCombo)
            let otherEngine = try AvatarEngine(bundle: bundle, selection: Self.otherCombo)
            me = Face(engine: meEngine)
            other = Face(engine: otherEngine)
            print("avatars loaded, missing: me", meEngine.missing(), "other", otherEngine.missing())
            try openChat(lines: [], atOnce: true)
        } catch {
            loadError = "\(error)"
            print("avatars not loaded:", error)
        }
    }

    private static func resource(_ name: String) throws -> URL {
        guard let url = Bundle.main.url(forResource: name, withExtension: nil)
        else { throw NSError(domain: "AvatarExample", code: 1, userInfo: [NSLocalizedDescriptionKey: "\(name)이 앱 리소스에 없다"]) }
        return url
    }

    // MARK: the chat

    /// A new chat (clock back to 0, same avatars) with the lines said without a time ("a chat given at once"),
    /// planned from 0 and played from the start. When it fails the old chat, its messages and both old plans stay.
    private func openChat(lines: [SampleLine], atOnce: Bool) throws {
        guard let bundle else { return }
        let started = CFAbsoluteTimeGetCurrent()
        serial += 1
        let next = try Chat(bundle: bundle, rate: nil, atOnce: atOnce, seed: serial)
        var added: [ChatMessage] = []
        for line in lines {
            let mine = line.who == "me"
            let number = try next.say(who: mine ? .me : .other, text: line.text, at: nil, labelsJson: nil)
            added.append(ChatMessage(id: number, mine: mine, text: line.text))
        }
        let plans = try next.plans(now: 0)
        let ms = (CFAbsoluteTimeGetCurrent() - started) * 1000
        try swapPlans(plans, blended: false)
        chat = next
        messages = added
        spoken = nil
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
        do {
            try openChat(lines: sample?.lines ?? [], atOnce: atOnce)
            sampleId = id
        } catch {
            sendError = errorMessage(error)
            print("sample failed:", errorMessage(error))
        }
    }

    /// the 「다시」 button: the chosen sample again, a new chat through the same path as choosing it
    func replay() { if !sampleId.isEmpty { choose(sampleId) } }

    /// "all at once" changed: a new empty chat
    func setAtOnce(_ value: Bool) {
        do {
            try openChat(lines: [], atOnce: value)
            atOnce = value
            sampleId = ""
        } catch {
            sendError = errorMessage(error)
            print("new chat failed:", errorMessage(error))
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
    }

    /// A typed message: the text trimmed of surrounding whitespace (nothing else is touched), said at the clock's
    /// time, both plans made and taken up at the moment being played. Returns true when the message is in the chat
    /// (the field may be cleared), also when planning failed after that: the error is shown and the next re-plan
    /// or message plays it. Returns false when `say` did not take it (the text stays in the field): a refusal changes
    /// nothing, and so does any other failure of `say` as far as this app can tell. The shown time is `say` + `plans`.
    @discardableResult
    func send(mine: Bool, text typed: String) -> Bool {
        let text = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, let chat else { return false }
        let started = CFAbsoluteTimeGetCurrent()
        let number: UInt64
        do {
            number = try chat.say(who: mine ? .me : .other, text: text, at: time, labelsJson: nil)
        } catch {
            sendError = errorMessage(error)
            print(isRefused(error) ? "send refused:" : "send failed:", errorMessage(error))
            return false
        }
        let message = ChatMessage(id: number, mine: mine, text: text)
        messages.append(message)
        do {
            let plans = try chat.plans(now: time)
            let ms = (CFAbsoluteTimeGetCurrent() - started) * 1000
            lastPlanAt = time
            try swapPlans(plans, blended: true)
            planMs = ms
            sendError = nil
            print(String(format: "plan %.1f ms (say + plans, message %llu, %@, %d chars, clock %.1f s)", ms, number,
                         mine ? "me" : "other", text.unicodeScalars.count, time))
            return true
        } catch {
            sendError = errorMessage(error)
            print("planning failed after the message was said:", errorMessage(error))
            return true
        }
    }

    /// plans again from the clock's time and swaps them in (nothing visible changes)
    private func replan() {
        guard let chat else { return }
        lastPlanAt = time  // also after an error: no retry on every frame
        do {
            let started = CFAbsoluteTimeGetCurrent()
            let plans = try chat.plans(now: time)
            let ms = (CFAbsoluteTimeGetCurrent() - started) * 1000
            try swapPlans(plans, blended: true)
            planMs = ms
            print(String(format: "replan %.1f ms (clock %.1f s)", ms, time))
        } catch {
            sendError = errorMessage(error)
            print("replan failed:", errorMessage(error))
        }
    }

    // MARK: the clock and the frames

    /// the scene is active again: the time away is not counted
    func resume() { last = Date() }

    func frame() {
        guard let me, let other else { return }
        let now = Date()
        // a step is at most 0.1 s: after a pause in the background the chat goes on where it was (the clock only grows)
        time += min(max(now.timeIntervalSince(last), 0), 0.1)
        last = now
        if time - lastPlanAt >= Self.replanEvery { replan() }
        let started = CFAbsoluteTimeGetCurrent()
        let drewOther = other.draw(at: time)
        let drewMe = me.draw(at: time)
        let cost = (CFAbsoluteTimeGetCurrent() - started) * 1000
        if drewOther { screen.otherImage = other.picture() }
        if drewMe { screen.meImage = me.picture() }
        updateBubble()
        costs.append(cost)
        if now.timeIntervalSince(costsSince) >= 1 {
            screen.frameMs = costs.reduce(0, +) / Double(costs.count)
            print(String(format: "frame ms %.1f (two avatars)", screen.frameMs))
            costs.removeAll()
            costsSince = now
        }
    }

    private func updateBubble() {
        var speaker = "", said = ""
        if let chat, let now = chat.said(now: time) {
            if spoken?.number != now.line { spoken = chat.lines().first { $0.number == now.line } }
            if let line = spoken {
                speaker = line.mine ? "나" : "상대"
                // the engine counts characters as Unicode scalars (as Python does); with "all at once" the whole text shows
                said = atOnce ? line.text : String(String.UnicodeScalarView(line.text.unicodeScalars.prefix(Int(now.chars))))
            }
        }
        if screen.speaker != speaker { screen.speaker = speaker }
        if screen.said != said { screen.said = said }
    }

    // MARK: autodemo

    /// `-autodemo`: the first sample's lines are sent as typed messages, the first at once, the others 2 s apart; 35 s after
    /// the last one (one re-plan happens) `autodemo done`. For checking from the console, without looking at the screen.
    func startAutodemoIfAsked() {
        guard ProcessInfo.processInfo.arguments.contains("-autodemo"), !demoStarted, let sample = samples.first else { return }
        demoStarted = true
        Task { @MainActor in
            print("autodemo start (\(sample.id), \(sample.lines.count) messages)")
            for (index, line) in sample.lines.enumerated() {
                if index > 0 { try? await Task.sleep(nanoseconds: 2_000_000_000) }
                if !send(mine: line.who == "me", text: line.text) { print("autodemo: a message was refused") }
            }
            try? await Task.sleep(nanoseconds: 35_000_000_000)
            print("autodemo done")
        }
    }
}
