import AppKit
import SwiftUI
import CicadaUI

// Drop anything (owner 2026-12-05): the upload's look. Cicada's own ordered dither, written for this app from the
// textbook technique (a Bayer threshold matrix, built below by its recursive rule). The look was inspired by chatcn's
// dither-upload component; none of its code is used (its licence does not allow redistribution, and this repo is
// public). Every rate and step is in `CicadaMotion` (DR-61); Reduce Motion stops all of them (DR-66).

/// The 8 × 8 Bayer matrix, from its rule: M(2n) = [[4M, 4M+2], [4M+3, 4M+1]], starting from [[0]].
enum Bayer {
    static let size = 8
    static let matrix: [[Int]] = {
        var m = [[0]]
        while m.count < size {
            let n = m.count
            var next = Array(repeating: Array(repeating: 0, count: n * 2), count: n * 2)
            for y in 0..<n {
                for x in 0..<n {
                    let v = 4 * m[y][x]
                    next[y][x] = v
                    next[y][x + n] = v + 2
                    next[y + n][x] = v + 3
                    next[y + n][x + n] = v + 1
                }
            }
            m = next
        }
        return m
    }()

    /// The cell's threshold in 0 < t < 1.
    static func threshold(_ x: Int, _ y: Int) -> Double {
        let s = size
        return (Double(matrix[((y % s) + s) % s][((x % s) + s) % s]) + 0.5) / Double(s * s)
    }
}

/// A picture as the steps it resolves through: two one-bit dithers (8 and 4 pt cells), a three-tone (3 pt), a
/// colour dither of four levels a channel (2 pt; pictures only), then the picture. One-bit and three-tone steps are
/// masks drawn in the ink colour, so they follow light and dark.
struct DitherLevels: @unchecked Sendable {
    struct Level {
        let image: CGImage
        /// A mask, drawn in the ink colour; otherwise drawn as it is.
        let tinted: Bool
    }
    let levels: [Level]
    let final: Level

    var steps: Int { levels.count + 1 }
    func level(_ index: Int) -> Level { index < levels.count ? levels[index] : final }

    /// `art` is a mask already (black on clear: a link's or words' card), so ink is its coverage; a picture's ink is
    /// its darkness on a light page and its lightness on a dark one, so the dither reads as the picture in both.
    static func make(from source: CGImage, size: CGSize, art: Bool, dark: Bool) -> DitherLevels? {
        guard size.width >= 8, size.height >= 8 else { return nil }
        var levels: [Level] = []
        for (cell, tones) in [(8.0, 1), (4.0, 1), (3.0, 2)] {
            guard let image = mask(source, cell: cell, size: size, tones: tones, art: art, dark: dark) else { return nil }
            levels.append(Level(image: image, tinted: true))
        }
        if !art, let colour = colour(source, cell: 2, size: size) { levels.append(Level(image: colour, tinted: false)) }
        return DitherLevels(levels: levels, final: Level(image: source, tinted: art))
    }

    /// The source drawn into a grid of `w × h` cells, RGBA, premultiplied.
    private static func pixels(_ source: CGImage, w: Int, h: Int) -> [UInt8]? {
        var data = [UInt8](repeating: 0, count: w * h * 4)
        let ok = data.withUnsafeMutableBytes { raw -> Bool in
            guard let ctx = CGContext(data: raw.baseAddress, width: w, height: h, bitsPerComponent: 8,
                                      bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                                      bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { return false }
            ctx.interpolationQuality = .high
            ctx.draw(source, in: CGRect(x: 0, y: 0, width: w, height: h))
            return true
        }
        return ok ? data : nil
    }

    private static func image(_ data: [UInt8], w: Int, h: Int) -> CGImage? {
        guard let provider = CGDataProvider(data: Data(data) as CFData) else { return nil }
        return CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: w * 4,
                       space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
    }

    private static func grid(_ size: CGSize, cell: Double) -> (Int, Int) {
        (max(1, Int((size.width / cell).rounded())), max(1, Int((size.height / cell).rounded())))
    }

    /// One-bit (`tones` 1) or three-tone (`tones` 2) ink coverage, ordered-dithered.
    static func mask(_ source: CGImage, cell: Double, size: CGSize, tones: Int, art: Bool, dark: Bool) -> CGImage? {
        let (w, h) = grid(size, cell: cell)
        guard let px = pixels(source, w: w, h: h) else { return nil }
        var out = [UInt8](repeating: 0, count: w * h * 4)
        for y in 0..<h {
            for x in 0..<w {
                let i = (y * w + x) * 4
                let a = Double(px[i + 3]) / 255
                var ink: Double
                if art {
                    ink = a
                } else {
                    // Un-premultiply, then Rec. 709 luma.
                    let r = a > 0 ? Double(px[i]) / 255 / a : 0
                    let g = a > 0 ? Double(px[i + 1]) / 255 / a : 0
                    let b = a > 0 ? Double(px[i + 2]) / 255 / a : 0
                    let luma = 0.2126 * r + 0.7152 * g + 0.0722 * b
                    ink = (dark ? luma : 1 - luma) * a
                }
                // CGContext rows run bottom-up; the matrix is read in screen order so the pattern is stable.
                let t = Bayer.threshold(x, h - 1 - y)
                let level = min(Double(tones), (ink * Double(tones) + t).rounded(.down)) / Double(tones)
                let alpha = UInt8((level * 255).rounded())
                out[i + 3] = alpha   // ink drawn black; tinted when drawn
            }
        }
        return image(out, w: w, h: h)
    }

    /// Four levels a channel, ordered-dithered.
    static func colour(_ source: CGImage, cell: Double, size: CGSize) -> CGImage? {
        let (w, h) = grid(size, cell: cell)
        guard var px = pixels(source, w: w, h: h) else { return nil }
        let steps = 3.0
        for y in 0..<h {
            for x in 0..<w {
                let i = (y * w + x) * 4
                let a = Double(px[i + 3]) / 255
                guard a > 0 else { continue }
                let t = Bayer.threshold(x, h - 1 - y)
                for c in 0..<3 {
                    let v = Double(px[i + c]) / 255 / a
                    let q = min(steps, (v * steps + t).rounded(.down)) / steps
                    px[i + c] = UInt8((q * a * 255).rounded())
                }
            }
        }
        return image(px, w: w, h: h)
    }
}

/// A dropped thing's picture, resolving from coarse dither to itself when it appears, then still. During a send a
/// thin line marks how far the send has got; nothing covers the picture once it has resolved, so the content is
/// never held back by the animation.
struct DitherPicture: View {
    let source: CGImage?
    /// A mask (a link's or words' card), drawn in the ink colour.
    var art = false
    /// 0...1 while a send runs; nil otherwise.
    var scan: Double? = nil

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var built: DitherLevels?
    @State private var startedAt: Date?
    @State private var revealed = false

    var body: some View {
        GeometryReader { geo in
            let size = geo.size
            ZStack {
                CicadaTheme.bgOption
                if let built, let startedAt, !revealed, !reduceMotion {
                    TimelineView(.animation(minimumInterval: CicadaMotion.ditherFrameInterval)) { timeline in
                        let elapsed = timeline.date.timeIntervalSince(startedAt)
                        let step = min(built.steps - 1,
                                       Int(elapsed / CicadaMotion.ditherRevealDuration * Double(built.steps)))
                        canvas(built.level(step), size: size)
                    }
                } else if let source {
                    canvas(DitherLevels.Level(image: source, tinted: art), size: size)
                }
                if let scan {
                    // The line under the picture's own pixels' first unsent row: where the send has got to.
                    Rectangle()
                        .fill(CicadaTheme.textPrimary.opacity(0.55))
                        .frame(height: 1)
                        .position(x: size.width / 2, y: max(0.5, min(size.height - 0.5, size.height * scan)))
                }
            }
            .task(id: source.map(ObjectIdentifier.init)) { await build(size: size) }
        }
        .accessibilityHidden(true)
    }

    private func canvas(_ level: DitherLevels.Level, size: CGSize) -> some View {
        Canvas { ctx, canvasSize in
            var image = ctx.resolve(Image(decorative: level.image, scale: 1).interpolation(.none))
            if level.tinted { image.shading = .color(CicadaTheme.textPrimary) }
            ctx.draw(image, in: Self.fill(CGSize(width: level.image.width, height: level.image.height), into: canvasSize))
        }
        .frame(width: size.width, height: size.height)
        .clipped()
    }

    /// Aspect fill, centred (a picture), or the art at its own aspect (it was rendered to this size).
    static func fill(_ image: CGSize, into box: CGSize) -> CGRect {
        guard image.width > 0, image.height > 0 else { return CGRect(origin: .zero, size: box) }
        let scale = max(box.width / image.width, box.height / image.height)
        let size = CGSize(width: image.width * scale, height: image.height * scale)
        return CGRect(x: (box.width - size.width) / 2, y: (box.height - size.height) / 2,
                      width: size.width, height: size.height)
    }

    private func build(size: CGSize) async {
        guard let source, !reduceMotion else { built = nil; return }
        // The grid is drawn at the picture's own aspect inside the box, so a cell stays square on screen.
        let fitted = Self.fill(CGSize(width: source.width, height: source.height), into: size).size
        let dark = CicadaTheme.mode == .dark
        let art = self.art
        let levels = await Task.detached(priority: .userInitiated) {
            DitherLevels.make(from: source, size: fitted, art: art, dark: dark)
        }.value
        revealed = false
        built = levels
        startedAt = Date()
        try? await Task.sleep(for: .seconds(CicadaMotion.ditherRevealDuration))
        revealed = true
    }
}

/// The send's progress as a dither: solid up to the head, which dissolves over a few cells into the track; the
/// pattern crawls while the send runs. The head follows the real progress with an ease, so a send that lands at once
/// still reads as filling. Under Reduce Motion it is drawn at the real progress, still.
struct DitherBar: View {
    /// 0...1: saves landed.
    let progress: Double
    let running: Bool
    static let height: CGFloat = 8
    static let cell: CGFloat = 2
    /// How many cells the head dissolves over.
    static let headCells: Double = 14

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var follow = Follower()

    var body: some View {
        Group {
            if reduceMotion {
                bar(shown: progress, crawl: 0)
            } else {
                TimelineView(.animation(minimumInterval: CicadaMotion.ditherFrameInterval,
                                        paused: !running && follow.settled(at: progress))) { timeline in
                    let shown = follow.step(toward: progress, at: timeline.date)
                    let crawl = running ? Int(timeline.date.timeIntervalSinceReferenceDate
                                              * CicadaMotion.ditherCrawlCellsPerSecond) : 0
                    bar(shown: shown, crawl: crawl)
                }
            }
        }
        .frame(height: Self.height)
        .accessibilityElement()
        .accessibilityLabel(Copy.Drop.progressLabel)
        .accessibilityValue(Text("\(Int((progress * 100).rounded())) %"))
    }

    private func bar(shown: Double, crawl: Int) -> some View {
        Canvas { ctx, size in
            let shape = Path(roundedRect: CGRect(origin: .zero, size: size), cornerRadius: Self.height / 2)
            ctx.clip(to: shape)
            ctx.fill(shape, with: .color(CicadaTheme.bgOption))
            let columns = Int((size.width / Self.cell).rounded(.up))
            let rows = Int(Self.height / Self.cell)
            let head = Double(columns) * shown
            var ink = Path()
            for x in 0..<columns {
                let coverage = Self.coverage(column: Double(x), head: head, full: shown >= 1)
                guard coverage > 0 else { continue }
                for y in 0..<rows where coverage >= 1 || coverage > Bayer.threshold(x - crawl, y) {
                    ink.addRect(CGRect(x: CGFloat(x) * Self.cell, y: CGFloat(y) * Self.cell,
                                       width: Self.cell, height: Self.cell))
                }
            }
            ctx.fill(ink, with: .color(CicadaTheme.textPrimary))
        }
    }

    /// 1 well behind the head, falling to 0 over the last `headCells` before it, so the edge dissolves. Pure.
    static func coverage(column: Double, head: Double, full: Bool) -> Double {
        if full { return 1 }
        return max(0, min(1, (head - column) / headCells))
    }

    /// The eased head, held outside SwiftUI's state so a frame can advance it without a redraw loop.
    final class Follower {
        private var value: Double = 0
        private var last: Date?

        func step(toward target: Double, at now: Date) -> Double {
            let dt = min(0.05, last.map { now.timeIntervalSince($0) } ?? 0)
            last = now
            value += (target - value) * (1 - exp(-CicadaMotion.ditherFollowRate * dt))
            if abs(target - value) < 0.002 { value = target }
            return value
        }

        func settled(at target: Double) -> Bool { abs(target - value) < 0.002 }
    }
}

/// The veil's field while something is dragged over the window: a quiet grid of dots, and around the pointer the
/// dots lit as ink, thresholded by the same matrix so the light falls off in dither.
struct DitherSpotlight: View {
    /// The pointer, in this view's space; nil before the drag has moved.
    let point: CGPoint?
    static let cell: CGFloat = 4
    static let radius: CGFloat = 120

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var eased = Eased()

    var body: some View {
        ZStack {
            // The resting grid: drawn once for the window's size, never per frame.
            Canvas { ctx, size in
                var dots = Path()
                let step = Self.cell * 2
                var y = step / 2
                while y < size.height {
                    var x = step / 2
                    while x < size.width {
                        dots.addRect(CGRect(x: x - 0.5, y: y - 0.5, width: 1, height: 1))
                        x += step
                    }
                    y += step
                }
                ctx.fill(dots, with: .color(CicadaTheme.border))
            }
            TimelineView(.animation(minimumInterval: CicadaMotion.ditherFrameInterval,
                                    paused: reduceMotion || eased.settled(at: point))) { timeline in
                let centre = reduceMotion ? point : eased.step(toward: point, at: timeline.date)
                Canvas { ctx, _ in
                    guard let c = centre else { return }
                    let cell = Self.cell
                    let r = Self.radius
                    var lit = Path()
                    let x0 = Int(((c.x - r) / cell).rounded(.down)), x1 = Int(((c.x + r) / cell).rounded(.up))
                    let y0 = Int(((c.y - r) / cell).rounded(.down)), y1 = Int(((c.y + r) / cell).rounded(.up))
                    for y in max(0, y0)...max(0, y1) {
                        for x in max(0, x0)...max(0, x1) {
                            let dx = CGFloat(x) * cell - c.x
                            let dy = CGFloat(y) * cell - c.y
                            let glow = 1 - sqrt(dx * dx + dy * dy) / r
                            if glow > Bayer.threshold(x, y) {
                                lit.addRect(CGRect(x: CGFloat(x) * cell, y: CGFloat(y) * cell,
                                                   width: cell - 1, height: cell - 1))
                            }
                        }
                    }
                    ctx.fill(lit, with: .color(CicadaTheme.textPrimary.opacity(0.35)))
                }
            }
        }
        .allowsHitTesting(false)
        .accessibilityHidden(true)
    }

    final class Eased {
        private var value: CGPoint?
        private var last: Date?

        func step(toward target: CGPoint?, at now: Date) -> CGPoint? {
            guard let target else { return value }
            guard let current = value else { value = target; last = now; return target }
            let dt = min(0.05, last.map { now.timeIntervalSince($0) } ?? 0)
            last = now
            let k = 1 - exp(-CicadaMotion.ditherSpotlightRate * dt)
            value = CGPoint(x: current.x + (target.x - current.x) * k, y: current.y + (target.y - current.y) * k)
            return value
        }

        func settled(at target: CGPoint?) -> Bool {
            guard let target, let value else { return target == nil }
            return abs(target.x - value.x) < 0.5 && abs(target.y - value.y) < 0.5
        }
    }
}
