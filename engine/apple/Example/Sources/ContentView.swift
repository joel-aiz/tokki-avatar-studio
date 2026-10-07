import AvatarEngine
import SwiftUI

struct Sample: Decodable, Hashable {
    let id: String
    let title: String
}

private struct Index: Decodable {
    let samples: [Sample]
    let combos: [String: [String: String]]
}

/// One avatar's frame memory (allocated once, the engine draws straight into it) and its engine.
final class Face {
    let engine: AvatarEngine
    let width: UInt32 = 545, height: UInt32 = 763
    private let pixels: UnsafeMutableRawPointer
    private let canvas: CGContext?
    private var byteCount: Int { Int(width) * Int(height) * 4 }

    init(engine: AvatarEngine) {
        self.engine = engine
        let (w, h) = (Int(width), Int(height))
        let memory = UnsafeMutableRawPointer.allocate(byteCount: w * h * 4, alignment: 16)
        pixels = memory
        canvas = CGContext(data: memory, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                           space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    }

    deinit { pixels.deallocate() }

    /// seeks and draws; returns false when the engine did not draw
    func draw(at seconds: Double) -> Bool {
        engine.seek(seconds: seconds)
        return engine.renderInto(address: UInt64(UInt(bitPattern: pixels)), length: UInt64(byteCount), width: width, height: height)
    }

    func picture() -> CGImage? { canvas?.makeImage() }
}

/// Two avatars (other, me), their buffers and the clock.
final class Stage: ObservableObject {
    @Published var loadError: String?
    @Published var playError: String?
    @Published var samples: [Sample] = []
    @Published var sample: Sample?
    @Published var otherImage: CGImage?
    @Published var meImage: CGImage?
    @Published var time = 0.0
    @Published var duration = 0.0
    @Published var isPlaying = false
    @Published var speaker = ""
    @Published var said = ""
    @Published var ms = 0.0

    private var me: Face?
    private var other: Face?
    private var mePlan: Performance?
    private var meLines: [SpokenLine] = []  // read once when a sample is chosen, not every frame
    private var performancesRoot: URL?
    private var last = Date()
    private var costs: [Double] = []
    private var costsSince = Date()

    init() {
        do {
            let bundleRoot = try folder("bundle")
            var files: [String: Data] = [:]
            // paths relative to the folder, as the bundle names its files (no prefix to cut: on a device the same
            // folder is spelled both /var/… and /private/var/…)
            for name in try FileManager.default.subpathsOfDirectory(atPath: bundleRoot.path) where name.hasSuffix(".json") {
                files[name] = try Data(contentsOf: bundleRoot.appendingPathComponent(name))
            }
            let bundle = try AvatarBundle(files: files)
            let root = try folder("performances")
            performancesRoot = root
            let index = try JSONDecoder().decode(Index.self, from: Data(contentsOf: root.appendingPathComponent("index.json")))
            guard let meCombo = index.combos["me"], let otherCombo = index.combos["other"], let first = index.samples.first
            else { throw NSError(domain: "AvatarExample", code: 2, userInfo: [NSLocalizedDescriptionKey: "index.json에 combos 또는 samples가 없다"]) }
            let meEngine = try AvatarEngine(bundle: bundle, selection: meCombo)
            let otherEngine = try AvatarEngine(bundle: bundle, selection: otherCombo)
            me = Face(engine: meEngine)
            other = Face(engine: otherEngine)
            samples = index.samples
            print("avatars loaded, missing: me", meEngine.missing(), "other", otherEngine.missing())
            choose(first)
        } catch {
            loadError = "\(error)"
            print("avatars not loaded:", error)
        }
    }

    private func folder(_ name: String) throws -> URL {
        guard let url = Bundle.main.url(forResource: name, withExtension: nil)
        else { throw NSError(domain: "AvatarExample", code: 1, userInfo: [NSLocalizedDescriptionKey: "\(name) 폴더가 앱 리소스에 없다"]) }
        return url
    }

    /// loads the sample's two plans, plays both from 0
    func choose(_ next: Sample) {
        guard let me, let other, let root = performancesRoot else { return }
        playError = nil
        do {
            let mePlan = try Performance(json: Data(contentsOf: root.appendingPathComponent("\(next.id)__me.json")))
            let otherPlan = try Performance(json: Data(contentsOf: root.appendingPathComponent("\(next.id)__other.json")))
            try me.engine.play(performance: mePlan)
            do {
                try other.engine.play(performance: otherPlan)
            } catch {
                // the engines stay on the same sample: the one already moved goes back to its old plan
                if let old = self.mePlan { try? me.engine.play(performance: old) }
                throw error
            }
            sample = next
            self.mePlan = mePlan
            meLines = mePlan.lines()
            duration = max(mePlan.duration(), otherPlan.duration())
            time = 0
            last = Date()
            isPlaying = true
        } catch {
            playError = "\(error)"
            isPlaying = false
            print("play failed:", error)
        }
    }

    /// the scene is active again: the time away is not counted
    func resume() { last = Date() }

    func restart() { if let sample { choose(sample) } }

    func toggle() {
        if isPlaying { isPlaying = false; return }
        if time >= duration { time = 0 }
        last = Date()
        isPlaying = true
    }

    /// dragging the slider: pause and show that moment
    func scrub(_ seconds: Double) {
        isPlaying = false
        time = min(max(seconds, 0), duration)
    }

    func frame() {
        guard let me, let other else { return }
        let now = Date()
        if isPlaying {
            // a step is at most 0.1 s: after a pause in the background the chat goes on where it was
            time += min(now.timeIntervalSince(last), 0.1)
            if time >= duration { time = duration; isPlaying = false }
        }
        last = now
        let started = Date()
        let drewOther = other.draw(at: time)
        let drewMe = me.draw(at: time)
        let cost = Date().timeIntervalSince(started) * 1000
        if drewOther { otherImage = other.picture() }
        if drewMe { meImage = me.picture() }
        if let plan = mePlan, let said = plan.said(seconds: time) {
            if Int(said.line) < meLines.count {
                let line = meLines[Int(said.line)]
                // in a plan "bot" is the avatar the plan belongs to (here: me), "user" is its partner
                speaker = line.speaker == "bot" ? "나" : "상대"
                // the engine counts characters as Unicode scalars (as Python does)
                self.said = String(String.UnicodeScalarView(line.text.unicodeScalars.prefix(Int(said.chars))))
            }
        } else {
            speaker = ""
            said = ""
        }
        if isPlaying {
            costs.append(cost)
            if now.timeIntervalSince(costsSince) >= 1 {
                ms = costs.reduce(0, +) / Double(costs.count)
                print(String(format: "frame ms %.1f (two avatars)", ms))
                costs.removeAll()
                costsSince = now
            }
        } else {
            costs.removeAll()
            costsSince = now
        }
    }
}

struct ContentView: View {
    @StateObject var stage = Stage()
    @Environment(\.scenePhase) private var scenePhase

    var body: some View {
        if let error = stage.loadError {
            Text("아바타를 불러오지 못했다: \(error)").padding()
        } else {
            VStack(spacing: 8) {
                TimelineView(.animation) { context in
                    HStack(spacing: 0) {
                        avatarView(stage.otherImage)
                        avatarView(stage.meImage)
                    }
                    .onChange(of: context.date) { _ in stage.frame() }
                }
                .aspectRatio(CGFloat(545 * 2) / 763, contentMode: .fit)
                VStack(alignment: .leading, spacing: 2) {
                    Text(stage.speaker).font(.caption).foregroundColor(.secondary)
                    Text(stage.said).font(.body).frame(maxWidth: .infinity, minHeight: 44, alignment: .topLeading)
                }
                Picker("샘플", selection: Binding(get: { stage.sample ?? Sample(id: "", title: "") },
                                                  set: { stage.choose($0) })) {
                    ForEach(stage.samples, id: \.self) { Text($0.title).tag($0) }
                }
                .pickerStyle(.menu)
                HStack {
                    Button(stage.isPlaying ? "멈춤" : "재생") { stage.toggle() }
                    Button("다시") { stage.restart() }
                }
                Slider(value: Binding(get: { stage.time }, set: { stage.scrub($0) }), in: 0...max(stage.duration, 0.01))
                Text(String(format: "%.1f / %.1f초", stage.time, stage.duration)).font(.caption)
                if let error = stage.playError { Text("재생 실패: \(error)").foregroundColor(.red).font(.caption) }
                Text(String(format: "계산·그리기 %.1f ms (두 명)", stage.ms)).font(.caption)
            }
            .padding()
            .onAppear { stage.frame() }
            .onChange(of: scenePhase) { if $0 == .active { stage.resume() } }
        }
    }

    @ViewBuilder func avatarView(_ image: CGImage?) -> some View {
        Group {
            if let image { Image(decorative: image, scale: 1).resizable().scaledToFit() } else { Color.white }
        }
        .frame(maxWidth: .infinity)
    }
}
