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

    init() {
        do {
            guard let root = Bundle.main.url(forResource: "bundle", withExtension: nil),
                  let walker = FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)
            else { throw NSError(domain: "AvatarExample", code: 1, userInfo: [NSLocalizedDescriptionKey: "bundle 폴더가 앱 리소스에 없다"]) }
            var files: [String: Data] = [:]
            for case let url as URL in walker where !url.hasDirectoryPath {
                files[String(url.standardized.path.dropFirst(root.standardized.path.count + 1))] = try Data(contentsOf: url)
            }
            engine = try AvatarEngine(bundle: try AvatarBundle(files: files),
                                      selection: ["faceexpression": "faceexpression001-01", "hair": "hair001", "top": "top003", "bottom": "bottom001"])
        } catch {
            loadError = "\(error)"
        }
    }

    func frame() {
        guard let engine else { return }
        try? engine.setFeeling(name: "joy", value: joy)
        engine.setLook(x: gaze, y: 0, head: 1)
        engine.setArm(side: .right, fore: arm)
        let now = Date()
        engine.tick(dt: Float(now.timeIntervalSince(last)))
        last = now
        let t = Date()
        let data = engine.render(width: width, height: height)
        ms = Date().timeIntervalSince(t) * 1000
        let provider = CGDataProvider(data: data as CFData)!
        image = CGImage(width: Int(width), height: Int(height), bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: Int(width) * 4,
                        space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                        provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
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
