import AppKit
import ApplicationServices
import OSLog

// Ruling 96: the one place the chat window reader asks macOS about another app. Read-only: it never clicks, types,
// presses or sets a value, except the `AXManualAccessibility` flag that asks a Chromium-based app to build its page
// tree (the G221 readers set the same). Only a process whose bundle id is in `ChatWindowApps.reading` is read.

enum ChatTreeReader {
    static let logger = Logger(subsystem: "com.cicada.app", category: "chat-window")
    /// The most nodes one read walks (a long thread is about 1,500).
    static let maxNodes = 5_000
    static let maxDepth = 80

    struct Window: Sendable {
        /// Stable for the life of the window (`CFHash` of its element), used only to tell this app's windows apart.
        var id: Int
        var minimized: Bool
        var tree: ChatNode
    }

    /// Ask the app to build its page tree. Safe to repeat.
    static func askForWebContent(pid: pid_t) {
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    }

    /// Every window of an allowlisted app, read. Empty for any other process, or when Accessibility is not granted.
    static func windows(of app: NSRunningApplication) -> [Window] {
        guard ChatWindowApps.app(bundleId: app.bundleIdentifier) != nil, AXIsProcessTrusted() else { return [] }
        let element = AXUIElementCreateApplication(app.processIdentifier)
        AXUIElementSetMessagingTimeout(element, 2.0)
        let windows = (copy(element, kAXWindowsAttribute) as? [AXUIElement]) ?? []
        return windows.map { w in
            let minimized = (copy(w, kAXMinimizedAttribute) as? Bool) ?? false
            var budget = maxNodes
            let tree = minimized ? ChatNode(role: "AXWindow") : node(w, depth: 0, budget: &budget)
            return Window(id: Int(CFHash(w)), minimized: minimized, tree: tree)
        }
    }

    static let attributes = [kAXRoleAttribute, kAXSubroleAttribute, "AXDOMClassList", kAXValueAttribute,
                             kAXURLAttribute, kAXChildrenAttribute] as CFArray

    static func node(_ e: AXUIElement, depth: Int, budget: inout Int) -> ChatNode {
        budget -= 1
        var values: CFArray?
        guard AXUIElementCopyMultipleAttributeValues(e, attributes, AXCopyMultipleAttributeOptions(rawValue: 0),
                                                     &values) == .success,
              let list = values as? [AnyObject], list.count == 6 else { return ChatNode(role: "?") }
        func text(_ i: Int) -> String? { list[i] as? String }
        let role = text(0) ?? "?"
        var out = ChatNode(role: role, subrole: text(1))
        let kept = (list[2] as? [String])?.filter(ChatTranscriptParser.keptClass) ?? []
        if !kept.isEmpty { out.classes = kept }
        if role == "AXStaticText" || role == "AXListMarker" { out.value = text(3) }
        if role == "AXWebArea" {
            let url = list[4]
            if CFGetTypeID(url) == CFURLGetTypeID() { out.url = (url as! URL).absoluteString }
        }
        if depth < maxDepth, budget > 0, let kids = list[5] as? [AXUIElement], !kids.isEmpty {
            var children: [ChatNode] = []
            for kid in kids {
                guard budget > 0 else { break }
                children.append(node(kid, depth: depth + 1, budget: &budget))
            }
            out.children = children
        }
        return out
    }

    static func copy(_ e: AXUIElement, _ name: String) -> CFTypeRef? {
        var v: CFTypeRef?
        return AXUIElementCopyAttributeValue(e, name as CFString, &v) == .success ? v : nil
    }
}
