import AppKit
import ApplicationServices

/// One control on a page as the browser's accessibility tree reads it: its words, its role, where it is.
struct GuideNode: Equatable, Sendable {
    let role: String
    let words: [String]
    /// Top-left screen coordinates (the accessibility tree's own), in points.
    let frame: CGRect
}

/// Which node to point at for a step's labels (pure, `ConnectGuideTests`). The first label that matches anything wins,
/// so a step lists its labels most specific first. A label matches a node's words whole (case and spacing folded), or
/// as the start of a button's or a link's words ("Add custom connector" in "Add custom connector Beta"). A control wins
/// over text that only says the label; among equals, the one nearest the top of the page.
enum GuideMatch {
    static let controlRoles: Set<String> = ["AXButton", "AXLink", "AXTextField", "AXTextArea", "AXCheckBox",
                                             "AXRadioButton", "AXMenuItem", "AXPopUpButton", "AXComboBox", "AXTab"]

    static func fold(_ s: String) -> String {
        s.lowercased()
            .replacingOccurrences(of: "\u{2019}", with: "'")
            .split(whereSeparator: { $0.isWhitespace })
            .joined(separator: " ")
            .trimmingCharacters(in: CharacterSet(charactersIn: " .:…+"))
    }

    static func best(for labels: [String], in nodes: [GuideNode]) -> (label: String, node: GuideNode)? {
        let visible = nodes.filter { $0.frame.width >= 4 && $0.frame.height >= 4 }
        for label in labels {
            let want = fold(label)
            guard !want.isEmpty else { continue }
            let hits = visible.filter { node in
                let isControl = controlRoles.contains(node.role)
                return node.words.contains { raw in
                    let have = fold(raw)
                    return have == want || (isControl && have.hasPrefix(want + " "))
                }
            }
            // The label itself before one that only starts with it: a chat titled "Connect …" is not the Connect button.
            let exact = { (node: GuideNode) in node.words.contains { fold($0) == want } }
            let ranked = hits.sorted { a, b in
                let ax = exact(a), bx = exact(b)
                if ax != bx { return ax }
                let ac = controlRoles.contains(a.role), bc = controlRoles.contains(b.role)
                if ac != bc { return ac }
                return a.frame.minY < b.frame.minY
            }
            if let first = ranked.first { return (label, first) }
        }
        return nil
    }

    /// Accessibility frames are top-left based on the primary screen; AppKit's are bottom-left.
    static func appKitFrame(_ frame: CGRect, primaryHeight: CGFloat) -> CGRect {
        CGRect(x: frame.minX, y: primaryHeight - frame.maxY, width: frame.width, height: frame.height)
    }
}

/// Reads the provider's page in the browser in front, through the Accessibility permission the person already gave
/// Cicada (saves inside a site, G221). Reads only a page on the provider's own hosts, only words and frames, nothing
/// kept; never clicks, never types. Chromium builds its page tree only for an app that asks (`AXManualAccessibility`).
enum GuideTargetFinder {
    static let timeout: Float = 0.5
    /// The most nodes one read visits: a settings page is a few hundred; a long chat thousands, never read in full.
    static let nodeCap = 2500

    static var allowed: Bool { AXIsProcessTrusted() }

    /// A verify-cicada copy, and only one, may point the guide at a local mock of a provider's page, so the guide is
    /// proven without the real site: `defaults write <its bundle id> cicada.verify.guideHost 127.0.0.1`.
    static var verifyHost: String? {
        guard OnboardingSoundHost.live.verifyCopy else { return nil }
        return UserDefaults.standard.string(forKey: "cicada.verify.guideHost")
    }

    /// The front browser window showing one of `hosts`: its page's controls, and the window's frame (top-left based).
    static func read(hosts: [String]) -> (nodes: [GuideNode], window: CGRect)? {
        guard allowed, let front = NSWorkspace.shared.frontmostApplication else { return nil }
        let app = AXUIElementCreateApplication(front.processIdentifier)
        AXUIElementSetMessagingTimeout(app, timeout)
        AXUIElementSetAttributeValue(app, "AXManualAccessibility" as CFString, kCFBooleanTrue)
        guard let window: AXUIElement = attribute(app, kAXFocusedWindowAttribute) else { return nil }
        let windowFrame = frame(of: window) ?? .zero
        guard let area = webArea(in: window), let url: URL = attribute(area, "AXURL"),
              let host = url.host?.lowercased(),
              hosts.contains(where: { host == $0 || host.hasSuffix("." + $0) })
        else { return nil }
        return (collect(from: area, within: windowFrame), windowFrame)
    }

    private static func webArea(in root: AXUIElement) -> AXUIElement? {
        var queue: [AXUIElement] = [root]
        var seen = 0
        while !queue.isEmpty, seen < 400 {
            let node = queue.removeFirst()
            seen += 1
            if (attribute(node, kAXRoleAttribute) as String?) == "AXWebArea" { return node }
            queue.append(contentsOf: (attribute(node, kAXChildrenAttribute) as [AXUIElement]?) ?? [])
        }
        return nil
    }

    private static func collect(from area: AXUIElement, within window: CGRect) -> [GuideNode] {
        var out: [GuideNode] = []
        var queue: [AXUIElement] = [area]
        var visited = 0
        let names = [kAXRoleAttribute, kAXTitleAttribute, kAXDescriptionAttribute, kAXValueAttribute,
                     "AXPlaceholderValue", kAXPositionAttribute, kAXSizeAttribute, kAXChildrenAttribute] as CFArray
        while !queue.isEmpty, visited < nodeCap {
            let node = queue.removeFirst()
            visited += 1
            var values: CFArray?
            guard AXUIElementCopyMultipleAttributeValues(node, names, [], &values) == .success,
                  let list = values as? [AnyObject], list.count == 8 else { continue }
            let role = list[0] as? String ?? ""
            let words = [list[1], list[2], list[3], list[4]].compactMap { $0 as? String }.filter { !$0.isEmpty }
            if let rect = rect(position: list[5], size: list[6]), !words.isEmpty, rect.intersects(window) {
                out.append(GuideNode(role: role, words: words, frame: rect))
            }
            if let children = list[7] as? [AXUIElement] { queue.append(contentsOf: children) }
        }
        return out
    }

    private static func attribute<T>(_ element: AXUIElement, _ name: String) -> T? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, name as CFString, &value) == .success else { return nil }
        return value as? T
    }

    private static func frame(of element: AXUIElement) -> CGRect? {
        rect(position: attribute(element, kAXPositionAttribute) as AnyObject?,
             size: attribute(element, kAXSizeAttribute) as AnyObject?)
    }

    private static func rect(position: AnyObject?, size: AnyObject?) -> CGRect? {
        guard let position, let size, CFGetTypeID(position) == AXValueGetTypeID(),
              CFGetTypeID(size) == AXValueGetTypeID() else { return nil }
        var point = CGPoint.zero
        var extent = CGSize.zero
        // swiftlint:disable:next force_cast
        guard AXValueGetValue(position as! AXValue, .cgPoint, &point),
              AXValueGetValue(size as! AXValue, .cgSize, &extent) else { return nil }
        return CGRect(origin: point, size: extent)
    }
}
