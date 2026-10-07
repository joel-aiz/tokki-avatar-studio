import AvatarEngine
import SwiftUI

final class Avatar: ObservableObject {
    private(set) var engine: AvatarEngine?
    @Published var loadError: String?
    @Published var image: CGImage?
    @Published var ms: Double = 0
    var joy: Float = 0, gaze: Float = 0, arm: Float = 0
    private var last = Date()
    let width: UInt32 = 545, height: UInt32 = 763
    /// the frame's memory, allocated once: the engine draws straight into it (no copy, nothing allocated per frame)
    private let pixels: UnsafeMutableRawPointer
    private let canvas: CGContext?
    private var byteCount: Int { Int(width) * Int(height) * 4 }

    deinit { pixels.deallocate() }

    init() {
        let (w, h) = (Int(width), Int(height))
        let memory = UnsafeMutableRawPointer.allocate(byteCount: w * h * 4, alignment: 16)
        pixels = memory
        canvas = CGContext(data: memory, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                           space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        do {
            guard let root = Bundle.main.url(forResource: "bundle", withExtension: nil)
            else { throw NSError(domain: "AvatarExample", code: 1, userInfo: [NSLocalizedDescriptionKey: "bundle 폴더가 앱 리소스에 없다"]) }
            // paths relative to the folder, as the bundle names its files (no prefix to cut: on a device the same
            // folder is spelled both /var/… and /private/var/…)
            var files: [String: Data] = [:]
            for name in try FileManager.default.subpathsOfDirectory(atPath: root.path) where name.hasSuffix(".json") {
                files[name] = try Data(contentsOf: root.appendingPathComponent(name))
            }
            engine = try AvatarEngine(bundle: try AvatarBundle(files: files),
                                      selection: ["faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"])
            print("avatar loaded, missing:", engine?.missing() ?? [])
        } catch {
            loadError = "\(error)"
            print("avatar not loaded:", error)
        }
    }

    func frame() {
        guard let engine else { return }
        try? engine.setFeeling(name: "joy", value: joy)
        engine.setLook(x: gaze, y: 0, head: 1)
        engine.setArm(side: .right, fore: arm)
        let now = Date()
        let t = Date()
        engine.tick(dt: Float(now.timeIntervalSince(last)))
        last = now
        guard engine.renderInto(address: UInt64(UInt(bitPattern: pixels)), length: UInt64(byteCount), width: width, height: height)
        else { return }
        ms = Date().timeIntervalSince(t) * 1000
        image = canvas?.makeImage()  // (the picture SwiftUI keeps: the one copy left, made by the system)
    }
}

struct ContentView: View {
    @StateObject var avatar = Avatar()
    @State var joy = 0.0
    @State var gaze = 0.0
    @State var arm = 0.0

    var body: some View {
        if let error = avatar.loadError {
            Text("아바타를 불러오지 못했다: \(error)").padding()
        } else {
            VStack {
                TimelineView(.animation) { context in
                    Group {
                        if let image = avatar.image { Image(decorative: image, scale: 2) } else { Color.white }
                    }
                    .onChange(of: context.date) { _ in avatar.frame() }
                }
                .frame(width: 272, height: 381)
                Slider(value: $joy, in: 0...1) { Text("기쁨") }.onChange(of: joy) { avatar.joy = Float($0) }
                Slider(value: $gaze, in: -1...1) { Text("시선") }.onChange(of: gaze) { avatar.gaze = Float($0) }
                Slider(value: $arm, in: 0...150) { Text("오른팔") }.onChange(of: arm) { avatar.arm = Float($0) }
                Text(String(format: "계산·그리기 %.1f ms", avatar.ms))
            }
            .padding()
        }
    }
}
