import AvatarEngine
import QuartzCore
import SwiftUI

/// One avatar: its engine, drawn on the GPU (a `GpuSurface` on its view's CAMetalLayer) or on the CPU (straight into
/// frame memory, shown as a CGImage). The CPU's memory is always there: a GPU that fails hands over to it at the next
/// frame, and the CPU draws while the acting model has the GPU. On a GPU screen the CPU draws at the layer's size, so
/// that the two pictures are as sharp as each other when one takes over from the other.
final class Face {
    let engine: AvatarEngine
    private(set) var width: UInt32 = 545, height: UInt32 = 763
    private var pixels: UnsafeMutableRawPointer
    private var canvas: CGContext?
    private var byteCount: Int { Int(width) * Int(height) * 4 }
    /// the GPU surface on the view's layer while the view shows (nil: the CPU draws), and that layer
    private(set) var surface: GpuSurface?
    private weak var surfaceLayer: CAMetalLayer?

    init(engine: AvatarEngine) {
        self.engine = engine
        (pixels, canvas) = Face.memory(Int(width), Int(height))
    }

    deinit { pixels.deallocate() }

    private static func memory(_ w: Int, _ h: Int) -> (UnsafeMutableRawPointer, CGContext?) {
        let memory = UnsafeMutableRawPointer.allocate(byteCount: w * h * 4, alignment: 16)
        let canvas = CGContext(data: memory, width: w, height: h, bitsPerComponent: 8, bytesPerRow: w * 4,
                               space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
        return (memory, canvas)
    }

    /// The CPU draws at `w` x `h` from now on (the engine's limit is 4096 x 4096).
    private func setCPUSize(_ w: UInt32, _ h: UInt32) {
        let (w, h) = (min(max(w, 1), 4096), min(max(h, 1), 4096))
        guard (w, h) != (width, height) else { return }
        let old = pixels
        (pixels, canvas) = Face.memory(Int(w), Int(h))
        (width, height) = (w, h)
        old.deallocate()
    }

    /// The GPU draws on `layer` from now on (its drawable `size` in pixels), or the size changed. Throws when the GPU
    /// cannot use the layer: the CPU goes on drawing.
    func attach(_ gpu: GpuContext, layer: CAMetalLayer, size: CGSize) throws {
        let (w, h) = (UInt32(max(size.width, 1)), UInt32(max(size.height, 1)))
        if let surface, surfaceLayer === layer {
            try surface.resize(width: w, height: h)
        } else {
            // a new view (the switch was turned, the view was made again): a surface of its own
            surface = nil
            let address = UInt64(UInt(bitPattern: Unmanaged.passUnretained(layer).toOpaque()))
            surface = try GpuSurface(context: gpu, layer: address, width: w, height: h)
            surfaceLayer = layer
        }
        setCPUSize(w, h)
    }

    /// The GPU no longer draws (the CPU does): the surface (which keeps the layer) goes.
    func detach() {
        surface = nil
        surfaceLayer = nil
    }

    /// The view of `layer` is gone: its surface goes, unless a newer view's surface took its place.
    func detach(_ layer: CAMetalLayer) {
        if surfaceLayer === layer { detach() }
    }

    func seek(_ seconds: Double) { engine.seek(seconds: seconds) }

    /// draws on the CPU; false when the engine did not draw
    func drawOnCPU() -> Bool {
        engine.renderInto(address: UInt64(UInt(bitPattern: pixels)), length: UInt64(byteCount), width: width, height: height)
    }

    /// draws on the GPU surface: true shown, false skipped (the layer could not take a frame now). Throws when the
    /// GPU or the layer failed for good.
    func drawOnGPU() throws -> Bool {
        guard let surface else { return false }
        return try surface.draw(engine: engine)
    }

    func picture() -> CGImage? { canvas?.makeImage() }
}

/// A view whose layer is a CAMetalLayer the GPU draws an avatar on. It tells `onSize` the drawable's size in pixels
/// whenever its layout changes, and `onGone` when it leaves the screen.
struct MetalAvatarView: UIViewRepresentable {
    let onSize: (CAMetalLayer, CGSize) -> Void
    let onGone: (CAMetalLayer) -> Void

    final class LayerView: UIView {
        override class var layerClass: AnyClass { CAMetalLayer.self }
        var metalLayer: CAMetalLayer { layer as! CAMetalLayer }
        var onSize: ((CAMetalLayer, CGSize) -> Void)?
        private var lastSize = CGSize.zero

        override func layoutSubviews() {
            super.layoutSubviews()
            let scale = window?.screen.scale ?? UIScreen.main.scale
            metalLayer.contentsScale = scale
            let size = CGSize(width: (bounds.width * scale).rounded(), height: (bounds.height * scale).rounded())
            guard size.width >= 1, size.height >= 1, size != lastSize else { return }
            lastSize = size
            metalLayer.drawableSize = size
            onSize?(metalLayer, size)
        }
    }

    func makeUIView(context: Context) -> LayerView {
        let view = LayerView()
        view.isOpaque = true
        view.backgroundColor = .white
        view.onSize = onSize
        return view
    }

    func updateUIView(_ view: LayerView, context: Context) { view.onSize = onSize }

    static func dismantleUIView(_ view: LayerView, coordinator: Coordinator) { coordinator.onGone(view.metalLayer) }

    func makeCoordinator() -> Coordinator { Coordinator(onGone: onGone) }

    final class Coordinator {
        let onGone: (CAMetalLayer) -> Void
        init(onGone: @escaping (CAMetalLayer) -> Void) { self.onGone = onGone }
    }
}
