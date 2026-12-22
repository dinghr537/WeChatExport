// Draw the disk image background in points. Finder supplies the live icons.
import AppKit

let output = URL(fileURLWithPath: CommandLine.arguments[1])
let width = 640, height = 376
func color(_ rgb: Int) -> NSColor {
    NSColor(srgbRed: CGFloat(rgb >> 16) / 255, green: CGFloat((rgb >> 8) & 255) / 255,
            blue: CGFloat(rgb & 255) / 255, alpha: 1)
}
func render(_ factor: Int) -> NSBitmapImageRep {
    let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: width * factor,
        pixelsHigh: height * factor, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true,
        isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    defer { NSGraphicsContext.restoreGraphicsState() }
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: image)
    let context = NSGraphicsContext.current!.cgContext
    context.scaleBy(x: CGFloat(factor), y: CGFloat(factor))
    let bounds = NSRect(x: 0, y: 0, width: width, height: height)
    NSGradient(starting: color(0xF9FCFB), ending: color(0xEAF6F2))!.draw(in: bounds, angle: -90)
    func line(_ s: String, centerY: CGFloat, size: CGFloat, weight: NSFont.Weight, ink: Int) {
        let attributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: size, weight: weight), .foregroundColor: color(ink)
        ]
        let measure = s.size(withAttributes: attributes)
        let origin = NSPoint(x: round((CGFloat(width) - measure.width) / 2),
                             y: round(CGFloat(height) - centerY - measure.height / 2))
        s.draw(at: origin, withAttributes: attributes)
    }
    line("WeChatExport", centerY: 36, size: 26, weight: .semibold, ink: 0x153C32)
    line("微信聊天导出  ·  微信聊天匯出", centerY: 69, size: 17, weight: .medium, ink: 0x34574C)
    line("Drag the app to Applications, then open it from there.", centerY: 99, size: 15, weight: .regular, ink: 0x405F56)
    let y = CGFloat(height) - 190
    color(0x0B896A).setStroke()
    let arrow = NSBezierPath()
    arrow.lineWidth = 5
    arrow.lineCapStyle = .round
    arrow.lineJoinStyle = .round
    arrow.move(to: NSPoint(x: 286, y: y))
    arrow.line(to: NSPoint(x: 354, y: y))
    arrow.move(to: NSPoint(x: 337, y: y+17))
    arrow.line(to: NSPoint(x: 354, y: y))
    arrow.line(to: NSPoint(x: 337, y: y-17))
    arrow.stroke()
    line("把左侧的应用拖到右侧的「应用程序」文件夹", centerY: 303, size: 14, weight: .medium, ink: 0x34574C)
    line("將左側的 App 拖至右側的「應用程式」資料夾", centerY: 325, size: 14, weight: .medium, ink: 0x34574C)
    line("Apple silicon  ·  macOS 14+", centerY: 352, size: 12, weight: .regular, ink: 0x557169)
    image.size = bounds.size
    return image
}
let reps = [render(1), render(2)]
try NSBitmapImageRep.representationOfImageReps(in: reps, using: .tiff, properties: [:])!
    .write(to: output, options: .withoutOverwriting)
