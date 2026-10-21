import AvatarEngine
import SwiftUI

struct ContentView: View {
    @StateObject var stage = Stage()
    @Environment(\.scenePhase) private var scenePhase
    // The text is read only when a send button is pressed, never on each change (a Korean IME is still composing).
    @State private var draft = ""
    @FocusState private var typing: Bool

    /// Send buttons: the keyboard closes first (a Korean syllable still being composed is committed then), and the text
    /// is read and sent on the next run loop turn; the field is cleared when the message got into the chat (it stays
    /// when `say` did not take it). Return only closes the keyboard (it does not say who sends).
    private func send(mine: Bool) {
        typing = false
        DispatchQueue.main.async {
            if stage.send(mine: mine, text: draft) { draft = "" }
        }
    }

    // While typing, the avatars keep the height: only the avatars, the line being said, the field, the buttons and the
    // status line stay (about 216 pt of fixed height incl. spacing and padding; an iPhone 6.1" portrait with the keyboard
    // up has about 427 pt left, so the avatars get about 210 pt, near 50%).
    var body: some View {
        if let error = stage.loadError {
            Text("아바타를 불러오지 못했다: \(error)").padding()
        } else {
            VStack(spacing: 8) {
                AvatarsView(stage: stage, screen: stage.screen)
                    .contentShape(Rectangle())
                    .onTapGesture { typing = false }
                BubbleView(screen: stage.screen)
                if !typing { MessagesView(messages: stage.messages, replaying: stage.replaying, playAgain: stage.playAgain) }
                TextField("메시지", text: $draft)
                    .textFieldStyle(.roundedBorder)
                    .submitLabel(.done)
                    .focused($typing)
                    .onSubmit { typing = false }
                HStack {
                    Button("상대로 보내기") { send(mine: false) }
                    Spacer()
                    Button("나로 보내기") { send(mine: true) }
                }
                .buttonStyle(.bordered)
                if !typing {
                    HStack {
                        Picker("샘플", selection: Binding(get: { stage.sampleId }, set: { stage.choose($0) })) {
                            Text("샘플 고르기").tag("")
                            ForEach(stage.samples, id: \.id) { Text($0.title).tag($0.id) }
                        }
                        .pickerStyle(.menu)
                        Button("다시") { stage.replay() }
                            .buttonStyle(.bordered)
                            .disabled(stage.sampleId.isEmpty)
                        Spacer()
                        Toggle("한꺼번에 표시", isOn: Binding(get: { stage.atOnce }, set: { stage.setAtOnce($0) }))
                            .fixedSize()
                    }
                    HStack {
                        Toggle("모델로 판정", isOn: $stage.useModel)
                            .disabled(!stage.modelReady)
                        Button("측정") { stage.measure() }
                            .buttonStyle(.bordered)
                            .disabled(!stage.modelReady || stage.measureRunning)
                    }
                    Toggle("CPU로 그리기", isOn: $stage.preferCPU)
                        .disabled(!stage.gpuReady)
                    // without the model nothing is held back (the word rules act every message)
                    Text("끄면 유해 표현을 거르지 않음").font(.caption2).foregroundColor(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                if let error = stage.sendError {
                    Text(error).foregroundColor(.red).font(.caption).frame(maxWidth: .infinity, alignment: .leading)
                }
                StatusView(stage: stage, screen: stage.screen)
            }
            .padding()
            .onAppear {
                stage.frame()
                stage.startAutodemoIfAsked()
            }
            .onChange(of: scenePhase) { if $0 == .active { stage.resume() } else { stage.pause() } }
        }
    }
}

/// The two avatars (other left, me right); the clock ticks with every frame of the display. On the GPU each is a
/// Metal layer the engine draws on; on the CPU a picture of the engine's frame.
struct AvatarsView: View {
    let stage: Stage
    @ObservedObject var screen: FrameState

    var body: some View {
        TimelineView(.animation) { context in
            HStack(spacing: 0) {
                avatarView(.other, screen.otherImage)
                avatarView(.me, screen.meImage)
            }
            .onChange(of: context.date) { _ in stage.frame() }
        }
        .aspectRatio(CGFloat(545 * 2) / 763, contentMode: .fit)
    }

    @ViewBuilder func avatarView(_ who: Who, _ image: CGImage?) -> some View {
        Group {
            if screen.onGPU {
                ZStack {
                    MetalAvatarView(onSize: { layer, size in stage.attach(who, layer: layer, size: size) },
                                    onGone: { layer in stage.detach(who, layer: layer) })
                    // while the acting model runs on the GPU: the CPU's picture over the layer
                    if screen.cpuOver, let image { Image(decorative: image, scale: 1).resizable().scaledToFit() }
                }
                .aspectRatio(CGFloat(545) / 763, contentMode: .fit)
            } else if let image {
                Image(decorative: image, scale: 1).resizable().scaledToFit()
            } else {
                Color.white
            }
        }
        .frame(maxWidth: .infinity)
    }
}

/// the line being said
struct BubbleView: View {
    @ObservedObject var screen: FrameState

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(screen.speaker).font(.caption).foregroundColor(.secondary)
            Text(screen.said).font(.body).frame(maxWidth: .infinity, minHeight: 44, alignment: .topLeading)
            Text(screen.labels).font(.caption2).foregroundColor(.secondary).lineLimit(2)
        }
    }
}

/// the last few messages; ▶︎ plays a message's acting again once it is kept
struct MessagesView: View {
    let messages: [ChatMessage]
    let replaying: UInt64?
    let playAgain: (UInt64) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            ForEach(messages.suffix(4)) { message in
                HStack(spacing: 4) {
                    if message.mine { Spacer(minLength: 0) }
                    if message.kept {
                        Button("▶︎") { playAgain(message.id) }
                            .font(.caption)
                            .disabled(replaying == message.id)
                    }
                    Text("\(message.mine ? "나" : "상대"): \(label(message))")
                        .font(.caption)
                        .lineLimit(2)
                        .opacity(message.status == .waiting ? 0.4 : 1)
                    if !message.mine { Spacer(minLength: 0) }
                }
            }
        }
        .frame(maxWidth: .infinity, minHeight: 60, alignment: .topLeading)
    }

    /// a held-back message is not shown; one whose answer could not be examined has an error mark
    private func label(_ message: ChatMessage) -> String {
        switch message.status {
        case .blocked: return "가려진 메시지"
        case .failed: return "⚠︎ \(message.text)"
        case .waiting, .said: return message.text
        }
    }
}

struct StatusView: View {
    @ObservedObject var stage: Stage
    @ObservedObject var screen: FrameState

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(line).font(.caption)
            if let note { Text(note).font(.caption2).foregroundColor(.secondary) }
            if let measuring = stage.measuring { Text(measuring).font(.caption2).foregroundColor(.secondary).lineLimit(3) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var line: String {
        let plan = String(format: "계획 %.1f ms · %@ 그리기 %.1f ms (두 명)", stage.planMs ?? 0, screen.onGPU ? "GPU" : "CPU", screen.frameMs)
        if case .loading = stage.modelState { return "모델 읽는 중 · " + plan }
        if stage.modelReady && stage.useModel {
            return String(format: "모델 · 판정 %.0f ms · ", stage.judgeMs ?? 0) + plan
        }
        return "규칙 · " + plan
    }

    private var note: String? {
        let model: String? = {
            switch stage.modelState {
            case .none: return "모델 없음 (유해 표현을 거르지 않음)"
            case .failed(let kind): return "모델을 읽지 못함 (\(kind)): 유해 표현을 거르지 않음"
            default: return nil
            }
        }()
        let notes = [model, stage.gpuNote].compactMap { $0 }
        return notes.isEmpty ? nil : notes.joined(separator: " · ")
    }
}
