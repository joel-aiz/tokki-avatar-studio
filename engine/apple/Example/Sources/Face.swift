import AvatarEngine
import SwiftUI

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
