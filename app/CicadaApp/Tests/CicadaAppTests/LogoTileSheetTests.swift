import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// A sheet of every bundled mark, and a few installed apps' icons, on the app's tiles, light and dark. Skipped unless
/// `LOGO_TILES_RENDER_DIR` names a folder.
@MainActor
final class LogoTileSheetTests: XCTestCase {
    private static let apps = [
        ("Chrome", "com.google.Chrome"), ("Safari", "com.apple.Safari"), ("Notes", "com.apple.Notes"),
        ("Reminders", "com.apple.reminders"), ("Calendar", "com.apple.iCal"), ("Messages", "com.apple.MobileSMS"),
        ("Finder", "com.apple.finder"), ("ChatGPT", "com.openai.chat"), ("Claude", "com.anthropic.claudefordesktop"),
        ("Telegram", "ru.keepcoder.Telegram"), ("WhatsApp", "net.whatsapp.WhatsApp"),
    ]

    func testRenderTheSheet() throws {
        guard let dir = ProcessInfo.processInfo.environment["LOGO_TILES_RENDER_DIR"], !dir.isEmpty else {
            throw XCTSkip("set LOGO_TILES_RENDER_DIR to render the sheet of marks")
        }
        let held = CicadaTheme.mode
        defer { CicadaTheme.mode = held }
        let names = try MarkOnTileTests.names()
        for (suffix, mode, scheme) in [("light", CicadaTheme.Mode.light, ColorScheme.light), ("dark", .dark, .dark)] {
            CicadaTheme.mode = mode
            let cells = Self.apps.map { ("\($0.0) app", Optional($0.1), "") } + names.map { ($0, nil, $0) }
            let columns = Array(repeating: GridItem(.fixed(118), spacing: 0), count: 10)
            let sheet = LazyVGrid(columns: columns, spacing: 12) {
                ForEach(cells, id: \.0) { title, bundleId, logo in
                    VStack(spacing: 5) {
                        HStack(spacing: 6) {
                            LogoTile(logo: logo, name: title, bundleId: bundleId)
                            LogoImage.platformTile(name: logo, bundleId: bundleId, size: 28)
                            LogoTile(logo: logo, name: title, bundleId: bundleId, density: .dense)
                        }
                        Text(title).font(.system(size: 9)).foregroundStyle(CicadaTheme.textSecondary)
                    }
                }
            }
            .padding(14).frame(width: 1208).background(CicadaTheme.bgBase).environment(\.colorScheme, scheme)
            let renderer = ImageRenderer(content: sheet)
            renderer.scale = 2
            let rep = NSBitmapImageRep(cgImage: try XCTUnwrap(renderer.cgImage))
            let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
            try png.write(to: URL(fileURLWithPath: dir).appendingPathComponent("marks-\(suffix).png"))
        }
    }
}
