import AppKit
import SwiftUI
import CicadaUI

/// Whether a mark is already a tile of its own, read from the picture and never from a list of names (owner 2026-12-22:
/// "fill logos like the chrome one that appear to be one inside another"; DR-52).
///
/// A tile is one solid square with square or rounded corners: an app icon (Chrome's on this Mac, Cursor, Perplexity, X).
/// A circle (Spotify), a wide pill (YouTube), a glyph (Claude) and a line drawing (Zed) are not. A transparent margin
/// around the square does not matter: macOS app icons carry one.
struct MarkShape: Equatable {
    /// The square, in the picture's unit space from its top-left corner.
    let bounds: CGRect
    /// How far in from its corner, along the diagonal, the square starts, as a share of its side: 0 for a square corner,
    /// about 0.09 for the roundest app icon in the set. The largest of the four.
    let corner: CGFloat

    /// The grid the picture is read on.
    static let grid = 128

    static func of(_ image: NSImage) -> MarkShape? {
        guard let solid = solidGrid(image) else { return nil }
        let n = grid
        var minX = n, maxX = -1, minY = n, maxY = -1, filled = 0
        for y in 0..<n {
            for x in 0..<n where solid[y * n + x] {
                minX = min(minX, x); maxX = max(maxX, x); minY = min(minY, y); maxY = max(maxY, y)
                filled += 1
            }
        }
        let w = maxX - minX + 1, h = maxY - minY + 1
        // Big enough to be the picture itself, as wide as it is tall, and mostly solid.
        guard maxX >= 0, min(w, h) >= n * 7 / 10, abs(w - h) * 100 <= 6 * max(w, h),
              Double(filled) >= 0.65 * Double(w * h) else { return nil }
        func at(_ x: Int, _ y: Int) -> Bool { solid[(minY + y) * n + minX + x] }

        // Each side runs along the square's edge (a rounded square touches most of it, a circle a third).
        let k = max(1, w / 50)
        let sides = [
            Double((0..<w).filter { at($0, k) }.count) / Double(w),
            Double((0..<w).filter { at($0, h - 1 - k) }.count) / Double(w),
            Double((0..<h).filter { at(k, $0) }.count) / Double(h),
            Double((0..<h).filter { at(w - 1 - k, $0) }.count) / Double(h),
        ]
        guard sides.allSatisfy({ $0 >= 0.5 }) else { return nil }

        // Each corner is square or rounded, never cut as far in as a circle's (0.146).
        let side = min(w, h)
        let corners = [(false, false), (true, false), (false, true), (true, true)].map { right, bottom in
            (0..<side).first { at(right ? w - 1 - $0 : $0, bottom ? h - 1 - $0 : $0) } ?? side
        }
        let corner = CGFloat(corners.max() ?? side) / CGFloat(side)
        guard corner <= 0.125 else { return nil }
        let unit = CGFloat(n)
        return MarkShape(bounds: CGRect(x: CGFloat(minX) / unit, y: CGFloat(minY) / unit,
                                        width: CGFloat(w) / unit, height: CGFloat(h) / unit), corner: corner)
    }

    /// The part of the picture that covers a tile whose corner radius is `radius` of its side: the square, less a sliver
    /// when its own corners are rounder than the tile's, so the tile never shows behind them.
    func crop(radius: CGFloat) -> CGRect {
        let ours = radius * 0.27                                   // the tile's own corner, on the same diagonal
        let kept = min(1, (0.5 - corner) / (0.5 - ours)) * 0.98    // and the picture's soft outermost pixels
        let side = min(bounds.width, bounds.height) * kept
        return CGRect(x: bounds.midX - side / 2, y: bounds.midY - side / 2, width: side, height: side)
    }

    /// Which cells of the picture, fitted in a square, are solid. An app icon's soft shadow is not.
    private static func solidGrid(_ image: NSImage) -> [Bool]? {
        let n = grid
        guard image.size.width > 0, image.size.height > 0,
              let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n, bitsPerSample: 8,
                                         samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                                         bytesPerRow: n * 4, bitsPerPixel: 32),
              let context = NSGraphicsContext(bitmapImageRep: rep) else { return nil }
        NSGraphicsContext.saveGraphicsState()
        defer { NSGraphicsContext.restoreGraphicsState() }
        NSGraphicsContext.current = context
        context.imageInterpolation = .high
        let scale = CGFloat(n) / max(image.size.width, image.size.height)
        let size = NSSize(width: image.size.width * scale, height: image.size.height * scale)
        image.draw(in: NSRect(x: (CGFloat(n) - size.width) / 2, y: (CGFloat(n) - size.height) / 2,
                              width: size.width, height: size.height), from: .zero, operation: .sourceOver, fraction: 1)
        context.flushGraphics()
        guard let data = rep.bitmapData else { return nil }
        return (0..<(n * n)).map { data[$0 * 4 + 3] > 127 }
    }
}

/// A mark ready to sit on a tile: its picture, and its shape when it is a tile already. The shape is read once per
/// picture and kept, so a repaint is a dictionary hit.
@MainActor
struct MarkPicture {
    let image: NSImage
    let shape: MarkShape?

    private static var shapes: [String: MarkShape?] = [:]

    private init(_ image: NSImage, key: String) {
        self.image = image
        if let known = Self.shapes[key] {
            shape = known
        } else {
            shape = MarkShape.of(image)
            Self.shapes[key] = .some(shape)
        }
    }

    /// The icon of an app installed on this Mac, sized for a tile of `tile` points.
    static func app(_ bundleId: String, tile: CGFloat) -> MarkPicture? {
        // A filled tile draws the icon a little larger than itself (its margin falls outside), so ask for that much.
        InstalledAppIcon.image(bundleId: bundleId, size: tile * 1.3).map { MarkPicture($0, key: "app:\(bundleId)") }
    }

    /// The bundled mark under the active theme (`LogoImage.resolvedName`).
    static func bundled(_ name: String) -> MarkPicture? {
        guard let file = LogoImage.resolvedName(for: name), let image = LogoImage.bundledImageNow(for: name) else { return nil }
        return MarkPicture(image, key: "logo:\(file)")
    }

    /// DR-52's order: the installed app's icon, then the bundled mark.
    static func mark(bundleId: String?, logo: String?, tile: CGFloat) -> MarkPicture? {
        bundleId.flatMap { app($0, tile: tile) } ?? logo.flatMap { bundled($0) }
    }

    /// An origin's real mark (`OriginMark`'s rungs), or nil when it has only a symbol.
    static func origin(_ origin: String, tile: CGFloat) -> MarkPicture? {
        if origin == OriginIconography.cicada {
            return MarkPicture(NSApplication.shared.applicationIconImage, key: "cicada")
        }
        return mark(bundleId: OriginIconography.appBundleId(for: origin), logo: OriginIconography.logoName(for: origin),
                    tile: tile)
    }
}

/// The one place that decides how a mark sits on one of Cicada's tiles (DR-52). A mark that is a tile already fills ours
/// to the same corner, so there is never a tile inside a tile; any other keeps its margin. The caller draws the ground
/// behind it and the ring over it. The file is never changed.
struct MarkOnTile: View {
    let picture: MarkPicture
    let tile: CGFloat
    let radius: CGFloat
    /// The side of a mark that keeps its margin.
    let mark: CGFloat

    var body: some View {
        if let crop = picture.shape?.crop(radius: radius / tile) {
            let side = tile / crop.width
            drawn(side)
                .offset(x: (0.5 - crop.midX) * side, y: (0.5 - crop.midY) * side)
                .frame(width: tile, height: tile)
                .clipShape(CicadaTheme.shape(radius))
        } else {
            drawn(mark)
        }
    }

    private func drawn(_ side: CGFloat) -> some View {
        Image(nsImage: picture.image).resizable().interpolation(.high).scaledToFit().frame(width: side, height: side)
    }
}
