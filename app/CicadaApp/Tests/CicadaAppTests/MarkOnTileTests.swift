import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// Owner 2026-12-22: "fill logos like the chrome one that appear to be one inside another" (DR-52). A mark that is a
/// tile already fills Cicada's tile to the same corner; any other keeps its margin. Read from the picture, so these
/// tests draw every bundled mark and look at the pixels.
@MainActor
final class MarkOnTileTests: XCTestCase {

    private static let logos = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Sources/CicadaApp/Resources/logos")

    /// Every bundled mark by its base name: the theme picks the `-dark` file.
    static func names() throws -> [String] {
        try FileManager.default.contentsOfDirectory(at: logos, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "png" }.map { $0.deletingPathExtension().lastPathComponent }
            .filter { !$0.hasSuffix("-dark") }.sorted()
    }

    private func bitmap(_ view: some View, scale: CGFloat = 4) throws -> NSBitmapImageRep {
        let renderer = ImageRenderer(content: view)
        renderer.scale = scale
        return NSBitmapImageRep(cgImage: try XCTUnwrap(renderer.cgImage))
    }

    /// Points just inside the tile's own outline, as shares of its side.
    private func outline(radius: CGFloat) -> [CGPoint] {
        let path = CicadaTheme.shape(radius).path(in: CGRect(x: 0, y: 0, width: 1, height: 1))
        return (0..<180).map { step in
            let angle = CGFloat(step) / 180 * 2 * .pi
            var reach: CGFloat = 0.75
            while !path.contains(CGPoint(x: 0.5 + cos(angle) * reach, y: 0.5 + sin(angle) * reach)) { reach -= 0.002 }
            reach -= 0.012
            return CGPoint(x: 0.5 + cos(angle) * reach, y: 0.5 + sin(angle) * reach)
        }
    }

    func testEveryBundledMarkFillsItsTileOrKeepsItsMargin() throws {
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let names = try Self.names()
        XCTAssertGreaterThan(names.count, 60)
        let ring = outline(radius: 0.25)
        for mode in [CicadaTheme.Mode.light, .dark] {
            CicadaTheme.mode = mode
            for name in names {
                let picture = try XCTUnwrap(MarkPicture.bundled(name), name)
                for side: CGFloat in [24, 36, 48] {
                    let mark = (side * 26 / 36).rounded()
                    let drawn = try bitmap(MarkOnTile(picture: picture, tile: side, radius: side * 0.25, mark: mark)
                        .frame(width: side, height: side))
                    let n = CGFloat(drawn.pixelsWide)
                    let alphas = ring.map { drawn.colorAt(x: Int($0.x * n), y: Int($0.y * n))?.alphaComponent ?? 0 }
                    if picture.shape != nil {
                        XCTAssertGreaterThan(alphas.min() ?? 0, 0.9, "\(name) (\(mode), \(side) pt) leaves the tile showing round it")
                    } else {
                        XCTAssertEqual(alphas.max() ?? 1, 0, "\(name) (\(mode), \(side) pt) lost its margin")
                    }
                }
            }
        }
    }

    func testTheShapeIsReadFromThePicture() throws {
        for name in ["cursor", "perplexity", "x", "notion", "linkedin", "grok", "hermes", "opencode", "linear", "vivaldi",
                     "google-calendar"] {
            XCTAssertNotNil(try XCTUnwrap(MarkPicture.bundled(name), name).shape, "\(name) is an app icon")
        }
        // Circles, a wide pill, glyphs and a line drawing.
        for name in ["chrome", "spotify", "telegram", "youtube", "claude", "gemini", "openai", "github", "slack", "zed", "substack"] {
            XCTAssertNil(try XCTUnwrap(MarkPicture.bundled(name), name).shape, "\(name) is a bare mark")
        }
    }

    /// An installed Mac app's icon: the square is about 80% of the picture, over a soft shadow (the owner's picture was
    /// Chrome's).
    func testAMacAppIconFillsPastItsOwnMargin() throws {
        let icon = NSImage(size: NSSize(width: 256, height: 256), flipped: false) { _ in
            let square = NSBezierPath(roundedRect: NSRect(x: 25, y: 25, width: 206, height: 206), xRadius: 46, yRadius: 46)
            let shadow = NSShadow()
            shadow.shadowColor = .black.withAlphaComponent(0.3)
            shadow.shadowBlurRadius = 8
            shadow.set()
            NSColor.white.setFill()
            square.fill()
            return true
        }
        let shape = try XCTUnwrap(MarkShape.of(icon))
        XCTAssertEqual(shape.bounds.width, 206.0 / 256, accuracy: 0.03)
        let crop = shape.crop(radius: 0.25)
        XCTAssertLessThan(crop.width, shape.bounds.width)
        XCTAssertGreaterThan(crop.width, shape.bounds.width * 0.9, "it is drawn larger, not cut into")
    }

    func testNothingSolidIsNoTile() {
        XCTAssertNil(MarkShape.of(NSImage(size: NSSize(width: 64, height: 64), flipped: false) { _ in true }))
        XCTAssertNil(MarkShape.of(NSImage()))
    }
}
