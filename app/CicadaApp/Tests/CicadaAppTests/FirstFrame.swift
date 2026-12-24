import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// A screen's first frame against a plain list of the same rows, timed in turns in the same test (G185, 2026-12-24). A
/// limit in milliseconds judged the machine: on GitHub's Macs the healthy inbox list needed 334 of its 400 ms and went
/// red at 443. The plain list is every row built as one bare `Text`, the least that building every row can cost, so a
/// slow machine slows both and a screen that builds every row costs several times it.
@MainActor
enum FirstFrame {
    struct Cost {
        var screen: Double
        var plain: Double
        var ratio: Double { screen / plain }
    }

    /// `view` laid out and drawn once in a never-shown window, in milliseconds.
    static func ms<V: View>(_ view: V, size: CGSize) -> Double {
        _ = NSApplication.shared
        let start = DispatchTime.now().uptimeNanoseconds
        let host = NSHostingView(rootView: view.frame(width: size.width, height: size.height, alignment: .topLeading))
        host.frame = CGRect(origin: .zero, size: size)
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: false)
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        host.displayIfNeeded()
        window.contentView = nil
        return Double(DispatchTime.now().uptimeNanoseconds - start) / 1_000_000
    }

    /// Every one of `rows` built, each as one bare line of text.
    static func plainList(_ rows: [String]) -> some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(rows.indices, id: \.self) { Text(rows[$0]).font(CicadaTheme.bodyFont) }
            }
        }
    }

    /// The best of `runs` frames of each, one after the other, so a busy moment falls on both. The first frame of each is
    /// left out: it pays for fonts and symbols once per process.
    static func cost<V: View>(_ label: String, _ view: V, against rows: [String], size: CGSize, runs: Int = 3) -> Cost {
        let plain = plainList(rows)
        _ = ms(view, size: size)
        _ = ms(plain, size: size)
        var cost = Cost(screen: .infinity, plain: .infinity)
        for _ in 0..<runs {
            cost.screen = min(cost.screen, ms(view, size: size))
            cost.plain = min(cost.plain, ms(plain, size: size))
        }
        print(String(format: "BENCH %-40@ %8.2f ms, plain list %8.2f ms, ratio %6.3f",
                     label as NSString, cost.screen, cost.plain, cost.ratio))
        return cost
    }
}
