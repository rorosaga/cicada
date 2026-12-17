// Window lookup and real clicks for ONE process id, so a verify run never touches another Cicada.
// Built once per run by `cv app build` (swiftc -O -o <run>/bin/winctl winctl.swift).
//   winctl windows <pid>             JSON list of on-screen windows owned by <pid>
//   winctl label <pid> <x> <y>       the accessibility text of the element at window-relative points and its parent
//   winctl click <pid> <x> <y>       a left click posted straight to that process at window-relative points (top-left
//                                    origin), refused outside the window. It never activates the app, raises its window
//                                    or moves the real cursor: an agent's window never takes the front (owner 2026-12-05)
import AppKit
import ApplicationServices
import CoreGraphics
import Foundation

func fail(_ message: String) -> Never {
    FileHandle.standardError.write((message + "\n").data(using: .utf8)!)
    exit(2)
}

func windows(of pid: pid_t) -> [[String: Any]] {
    let info = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID)
        as? [[String: Any]] ?? []
    return info.compactMap { w in
        guard (w[kCGWindowOwnerPID as String] as? Int).map({ pid_t($0) }) == pid,
              (w[kCGWindowLayer as String] as? Int) == 0,
              let id = w[kCGWindowNumber as String] as? Int,
              let b = w[kCGWindowBounds as String] as? [String: Double] else { return nil }
        return ["id": id, "title": w[kCGWindowName as String] as? String ?? "",
                "x": b["X"] ?? 0, "y": b["Y"] ?? 0, "width": b["Width"] ?? 0, "height": b["Height"] ?? 0]
    }
}

func axText(_ el: AXUIElement) -> [String] {
    [kAXRoleAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute, kAXHelpAttribute].compactMap {
        var v: CFTypeRef?
        guard AXUIElementCopyAttributeValue(el, $0 as CFString, &v) == .success, let s = v as? String, !s.isEmpty
        else { return nil }
        return s
    }
}

func windowPoint(_ pid: pid_t, _ args: [String]) -> CGPoint {
    guard args.count == 5, let x = Double(args[3]), let y = Double(args[4]) else { fail("usage: winctl \(args[1]) <pid> <x> <y>") }
    guard let w = windows(of: pid).max(by: { ($0["width"] as! Double) * ($0["height"] as! Double)
        < ($1["width"] as! Double) * ($1["height"] as! Double) }) else { fail("pid \(pid) has no on-screen window") }
    let width = w["width"] as! Double, height = w["height"] as! Double
    guard x >= 0, y >= 0, x < width, y < height else { fail("(\(x), \(y)) is outside the window (\(width) x \(height))") }
    return CGPoint(x: (w["x"] as! Double) + x, y: (w["y"] as! Double) + y)
}

let args = CommandLine.arguments
guard args.count >= 3, let pid = pid_t(args[2]) else { fail("usage: winctl windows|label|click <pid> [x y]") }
switch args[1] {
case "windows":
    let data = try! JSONSerialization.data(withJSONObject: windows(of: pid), options: [.sortedKeys])
    print(String(data: data, encoding: .utf8)!)
case "label":
    let point = windowPoint(pid, args)
    var hit: AXUIElement?
    guard AXUIElementCopyElementAtPosition(AXUIElementCreateApplication(pid), Float(point.x), Float(point.y), &hit)
        == .success, var el = hit else { fail("no accessibility element at that point (is Accessibility granted?)") }
    var parts: [String] = []
    for _ in 0..<2 {
        parts += axText(el)
        var parent: CFTypeRef?
        guard AXUIElementCopyAttributeValue(el, kAXParentAttribute as CFString, &parent) == .success,
              let p = parent, CFGetTypeID(p) == AXUIElementGetTypeID() else { break }
        el = p as! AXUIElement
    }
    print(parts.joined(separator: " | "))
case "click":
    let x = Double(args[3])!, y = Double(args[4])!
    let point = windowPoint(pid, args)
    let source = CGEventSource(stateID: .hidSystemState)
    for type in [CGEventType.mouseMoved, .leftMouseDown, .leftMouseUp] {
        let event = CGEvent(mouseEventSource: source, mouseType: type, mouseCursorPosition: point, mouseButton: .left)!
        event.postToPid(pid)
        usleep(60_000)
    }
    print("clicked pid \(pid) at (\(x), \(y))")
default:
    fail("unknown verb \(args[1])")
}
