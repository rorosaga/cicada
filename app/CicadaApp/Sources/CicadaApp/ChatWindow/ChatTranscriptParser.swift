import Foundation

// Ruling 96: what a chat app's window shows, as plain values, and the pure rule that turns it into turns. No word of
// the app's interface is matched, in any language: a turn is told by the page's structure alone (measured on the
// Claude app 2026-12-03 and on claude.ai and chatgpt.com 2026-12-06, read-only, counts and shapes only; `app.md`, "Chat
// text from the window"). gemini.google.com (2026-12-09) is read by its page's own class names, not yet measured on a
// live window: a page that does not match reads nothing.

/// One node of a window's Accessibility tree, as the reader keeps it: its role, the page's own class names that mean
/// something to the rule (`ChatTranscriptParser.keptClass`), its text when it is text, its address when it is the page,
/// and its children. Fixtures are written in this shape by hand, from synthetic conversations only.
struct ChatNode: Codable, Equatable, Sendable {
    var role: String
    var subrole: String? = nil
    var classes: [String]? = nil
    var value: String? = nil
    var url: String? = nil
    var children: [ChatNode]? = nil

    var kids: [ChatNode] { children ?? [] }
    func has(_ name: String) -> Bool { classes?.contains(name) ?? false }
}

/// One turn as the window shows it.
struct ChatTurnRead: Equatable, Sendable {
    enum Speaker: String, Sendable { case user, assistant }
    var speaker: Speaker
    var text: String
    /// A reply the page shows as finished (its action bar is there, or a later turn of the person's follows). A
    /// person's turn is finished once shown.
    var finished: Bool
}

/// What one window shows.
struct ChatTranscriptRead: Equatable, Sendable {
    /// The conversation the window names (from its address), or nil when it names none.
    var conversation: String?
    /// The window shows a new chat, not yet a conversation.
    var newChat: Bool
    /// A private (incognito) chat: never read.
    var privateChat: Bool
    var turns: [ChatTurnRead]
    /// The page leaves turns that are off screen out of its tree (gemini.google.com): these are the turns on screen,
    /// never the whole chat. The ledger never takes such a read for a conversation's start, nor a turn it shows for a
    /// live one before it has watched that turn be answered (`ChatCaptureLedger.plan`).
    var partial = false
}

enum ChatTranscriptParser {
    /// The page's class names the rule reads; every other class is dropped when the tree is read.
    static let rowClass = "group/message-row"
    static let bubbleClass = "group/bubble"
    static let statusClass = "group/status"
    static let promptTextClasses = ["whitespace-pre-wrap", "text-prose"]
    static let hiddenClass = "sr-only"
    /// chatgpt.com: the thread (the composer sits inside it too) and the person's bubble. Each turn opens with a
    /// heading only a screen reader shows (`hiddenClass`), whatever words it says.
    static let threadClass = "thread-scroll-container"
    static let userBubbleClass = "bg-user-message"
    /// gemini.google.com: one exchange (the person's query and Gemini's answer), the person's words, Gemini's answer,
    /// and what the page keeps for a screen reader only or folds away (its thinking).
    static let exchangeClass = "conversation-container"
    static let queryClass = "query-text"
    static let responseClass = "model-response-text"
    static let geminiHiddenClasses: Set<String> = ["cdk-visually-hidden", "model-thoughts"]
    static func keptClass(_ name: String) -> Bool {
        name == rowClass || name == bubbleClass || name.hasPrefix(statusClass) || promptTextClasses.contains(name)
            || name == hiddenClass || name == threadClass || name == userBubbleClass
            || name == exchangeClass || name == queryClass || name == responseClass || geminiHiddenClasses.contains(name)
    }

    /// Roles a person types into: the composer, never a turn.
    static let editableRoles: Set<String> = ["AXTextArea", "AXTextField", "AXComboBox"]

    /// Roles that are the page's controls, never the conversation's words.
    static let controlRoles: Set<String> = ["AXButton", "AXToolbar", "AXCheckBox", "AXPopUpButton", "AXMenuButton",
                                            "AXMenu", "AXMenuItem", "AXRadioButton", "AXTextField", "AXTextArea",
                                            "AXComboBox", "AXSlider", "AXImage"]

    static func parse(window: ChatNode, layout: ChatLayout = .claude) -> ChatTranscriptRead {
        let address = webArea(window)?.url
        let (conversation, newChat, privateChat) = Self.conversation(address)
        guard !privateChat else { return ChatTranscriptRead(conversation: nil, newChat: false, privateChat: true, turns: []) }
        let turns: [ChatTurnRead]
        switch layout {
        case .claude: turns = claudeTurns(window)
        case .chatgpt: turns = chatgptTurns(window)
        case .gemini: turns = geminiTurns(window)
        }
        return ChatTranscriptRead(conversation: conversation, newChat: newChat && turns.isEmpty, privateChat: false,
                                  turns: turns, partial: layout.isPartial)
    }

    /// gemini.google.com (2026-12-09, from the page's own class names; not yet measured on a live window): each
    /// exchange is one container holding the person's query and Gemini's answer, each told by its own class, never by
    /// a word. A query being edited (an editable box inside it) is no turn. The page draws a turn only while it is on
    /// screen: an exchange off screen is in the tree empty or not at all, and one partly off screen may show only its
    /// query or only its answer. What is on screen is one stretch, so when an empty exchange sits between two drawn
    /// ones only the later stretch is read (the tail is what the ledger needs). An answer is finished once a control
    /// follows its words in its exchange (its action row) or a later query of the person's follows; otherwise the
    /// ledger's quiet wait decides. A page with no exchange container is read by the two classes alone, in order.
    static func geminiTurns(_ window: ChatNode) -> [ChatTurnRead] {
        var exchanges: [ChatNode] = []
        collectOutermost(window, where: { $0.has(exchangeClass) }, into: &exchanges)
        var runs: [[ChatTurnRead]] = [[]]
        if exchanges.isEmpty {
            var parts: [ChatNode] = []
            collectOutermost(window, where: { $0.has(queryClass) || $0.has(responseClass) }, into: &parts)
            for part in parts {
                if let turn = geminiTurn(part, finished: false) { runs[0].append(turn) }
            }
        } else {
            for exchange in exchanges {
                var drawn: [ChatTurnRead] = []
                var queries: [ChatNode] = []
                collectOutermost(exchange, where: { $0.has(queryClass) }, into: &queries)
                var answers: [ChatNode] = []
                collectOutermost(exchange, where: { $0.has(responseClass) }, into: &answers)
                if let query = queries.first, let turn = geminiTurn(query, finished: true) { drawn.append(turn) }
                if let answer = answers.last {
                    let done = controlFollows(answer, in: exchange)
                    if let turn = geminiTurn(answer, finished: done) { drawn.append(turn) }
                }
                if queries.isEmpty && answers.isEmpty {
                    if !(runs.last ?? []).isEmpty { runs.append([]) }       // an exchange off screen: a gap
                } else {
                    runs[runs.count - 1] += drawn
                }
            }
        }
        var turns = runs.last(where: { !$0.isEmpty }) ?? []
        for i in turns.indices where turns[i].speaker == .assistant
            && turns[(i + 1)...].contains(where: { $0.speaker == .user }) {
            turns[i].finished = true
        }
        return turns
    }

    /// One part of an exchange as a turn: the person's query (unless it is being edited) or Gemini's answer.
    static func geminiTurn(_ part: ChatNode, finished: Bool) -> ChatTurnRead? {
        if part.has(queryClass) {
            guard !containsAny(part, roles: editableRoles) else { return nil }
            let text = promptText(part)
            return text.isEmpty ? nil : ChatTurnRead(speaker: .user, text: text, finished: true)
        }
        let text = blocks(part).joined(separator: "\n\n")
        return text.isEmpty ? nil : ChatTurnRead(speaker: .assistant, text: text, finished: finished)
    }

    /// A control comes after `part` in reading order inside `scope` (not inside `part` itself).
    static func controlFollows(_ part: ChatNode, in scope: ChatNode) -> Bool {
        var passed = false
        func walk(_ node: ChatNode) -> Bool {
            if node == part { passed = true; return false }
            if passed && node.role == "AXButton" { return true }
            return node.kids.contains(where: walk)
        }
        return walk(scope)
    }

    /// The outermost nodes that pass `test`, in reading order.
    static func collectOutermost(_ node: ChatNode, where test: (ChatNode) -> Bool, into out: inout [ChatNode]) {
        for kid in node.kids {
            if test(kid) { out.append(kid) } else { collectOutermost(kid, where: test, into: &out) }
        }
    }

    /// The Claude app and claude.ai: every turn is a message row; the person's holds a bubble.
    static func claudeTurns(_ window: ChatNode) -> [ChatTurnRead] {
        var rows: [ChatNode] = []
        collectRows(window, into: &rows)
        var turns: [ChatTurnRead] = []
        var replyParts: [String] = []
        var replyFinished = false
        var inReply = false
        func closeReply(finished: Bool) {
            guard inReply else { return }
            let text = replyParts.filter { !$0.isEmpty }.joined(separator: "\n\n")
            if !text.isEmpty { turns.append(ChatTurnRead(speaker: .assistant, text: text, finished: finished || replyFinished)) }
            replyParts = []
            replyFinished = false
            inReply = false
        }
        for row in rows {
            if row.has(bubbleClass) {
                closeReply(finished: true)
                let text = promptText(row)
                if !text.isEmpty { turns.append(ChatTurnRead(speaker: .user, text: text, finished: true)) }
            } else {
                inReply = true
                replyParts.append(blocks(row).joined(separator: "\n\n"))
                if contains(row, role: "AXToolbar") { replyFinished = true }
            }
        }
        closeReply(finished: false)
        return turns
    }

    /// chatgpt.com (measured 2026-12-06): inside the thread, each turn opens with a hidden heading and runs to the next
    /// one; the person's turn holds their bubble, any other is a reply. The composer opens with such a heading too and
    /// holds the box the person types in, so a stretch holding an editable box is never a turn. A reply is finished
    /// once a later turn of the person's follows or its action buttons come after its words; otherwise the ledger's
    /// quiet wait decides. The thread is virtualised: a turn scrolled far away leaves the tree, as in the Claude app.
    static func chatgptTurns(_ window: ChatNode) -> [ChatTurnRead] {
        guard let thread = window.has(threadClass) ? window : firstDescendant(window, where: { $0.has(threadClass) })
        else { return [] }
        var stretches: [[ChatNode]] = []
        collectStretches(thread, into: &stretches)
        var turns: [ChatTurnRead] = []
        for stretch in stretches where !stretch.contains(where: { containsAny($0, roles: editableRoles) }) {
            if let bubble = stretch.lazy.compactMap({ $0.has(userBubbleClass) ? $0
                : firstDescendant($0, where: { $0.has(userBubbleClass) }) }).first {
                let text = promptText(bubble)
                if !text.isEmpty { turns.append(ChatTurnRead(speaker: .user, text: text, finished: true)) }
                continue
            }
            let parts = stretch.map { blocks($0).joined(separator: "\n\n") }
            let text = parts.filter { !$0.isEmpty }.joined(separator: "\n\n")
            guard !text.isEmpty else { continue }
            let lastWords = parts.lastIndex { !$0.isEmpty } ?? 0
            let actions = stretch[(lastWords + 1)...].contains { contains($0, role: "AXButton") }
            turns.append(ChatTurnRead(speaker: .assistant, text: text, finished: actions))
        }
        // A reply a later turn of the person's follows is finished, whatever it shows.
        for i in turns.indices where turns[i].speaker == .assistant
            && turns[(i + 1)...].contains(where: { $0.speaker == .user }) {
            turns[i].finished = true
        }
        return turns
    }

    static func isTurnHeading(_ node: ChatNode) -> Bool { node.role == "AXHeading" && node.has(hiddenClass) }

    static func holdsTurnHeading(_ node: ChatNode) -> Bool {
        isTurnHeading(node) || node.kids.contains(where: holdsTurnHeading)
    }

    /// The thread cut at each turn heading, in reading order: what comes before the first heading is not a turn.
    static func collectStretches(_ node: ChatNode, into stretches: inout [[ChatNode]]) {
        for kid in node.kids {
            if isTurnHeading(kid) {
                stretches.append([])
            } else if holdsTurnHeading(kid) {
                collectStretches(kid, into: &stretches)
            } else if !stretches.isEmpty {
                stretches[stretches.count - 1].append(kid)
            }
        }
    }

    static func containsAny(_ node: ChatNode, roles: Set<String>) -> Bool {
        roles.contains(node.role) || node.kids.contains { containsAny($0, roles: roles) }
    }

    // MARK: the address

    /// The conversation an address names, whether it is a new chat, and whether it is a private one. Claude's app
    /// shows `claude.ai/epitaxy/<session>` (and the web `claude.ai/chat/<id>`); ChatGPT shows `chatgpt.com/c/<id>`,
    /// also under a GPT or a project (`/g/<gpt>/c/<id>`); a new chat names no id. An address that says incognito or a
    /// temporary chat anywhere is private.
    static func conversation(_ address: String?) -> (String?, Bool, Bool) {
        guard let address, let url = URL(string: address) else { return (nil, false, false) }
        let lowered = address.lowercased()
        if lowered.contains("incognito") || lowered.contains("temporary-chat") { return (nil, false, true) }
        let parts = url.path.split(separator: "/").map(String.init)
        guard let kind = parts.first else { return (nil, true, false) }
        if url.host?.lowercased() == "gemini.google.com" { return gemini(parts) }
        if url.host?.lowercased() == "chatgpt.com" {
            if let c = parts.firstIndex(of: "c"), parts.indices.contains(c + 1), isId(parts[c + 1]) {
                return (parts[c + 1], false, false)
            }
            return (nil, kind == "g" && parts.count == 2, false)
        }
        if ["epitaxy", "chat"].contains(kind), parts.count >= 2, isId(parts[1]) { return (parts[1], false, false) }
        if ["new", "epitaxy", "chat"].contains(kind) { return (nil, true, false) }
        return (nil, false, false)
    }

    /// gemini.google.com: `/app/<id>`, under a Gem `/gem/<gem>/<id>`, either after an account's `/u/<n>`; `/app` alone
    /// (or a Gem with no id) is a new chat. A temporary chat is private, and so is anything else this rule does not
    /// know (a shared page is someone's, not the person's chat).
    static func gemini(_ path: [String]) -> (String?, Bool, Bool) {
        var parts = path
        if parts.first == "u", parts.count >= 2, Int(parts[1]) != nil { parts.removeFirst(2) }
        if parts.contains(where: { $0.lowercased().contains("temp") }) { return (nil, false, true) }
        switch parts.first {
        case "app":
            if parts.count == 1 { return (nil, true, false) }
            return parts.count == 2 && isId(parts[1]) ? (parts[1], false, false) : (nil, false, false)
        case "gem":
            if parts.count == 2 { return (nil, true, false) }
            return parts.count == 3 && isId(parts[2]) ? (parts[2], false, false) : (nil, false, false)
        default:
            return (nil, false, false)
        }
    }

    static func isId(_ s: String) -> Bool {
        s.count >= 8 && s.count <= 128 && s.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-") }
    }

    // MARK: the rows

    static func webArea(_ node: ChatNode) -> ChatNode? {
        if node.role == "AXWebArea" { return node }
        for kid in node.kids { if let found = webArea(kid) { return found } }
        return nil
    }

    /// The transcript's rows in reading order: the outermost node that is a message row or a person's bubble.
    static func collectRows(_ node: ChatNode, into rows: inout [ChatNode]) {
        if node.has(rowClass) || node.has(bubbleClass) {
            rows.append(node)
            return
        }
        for kid in node.kids { collectRows(kid, into: &rows) }
    }

    static func contains(_ node: ChatNode, role: String) -> Bool {
        node.role == role || node.kids.contains { contains($0, role: role) }
    }

    // MARK: the person's words

    /// The words of a person's bubble: the text block inside it (the page keeps what they typed in a pre-wrapped text
    /// group), else every word of the bubble that is not a control.
    static func promptText(_ bubble: ChatNode) -> String {
        let block = firstDescendant(bubble) { $0.has("whitespace-pre-wrap") } ?? bubble
        var parts: [String] = []
        plainText(block, into: &parts)
        return clean(parts.joined(separator: "\n"))
    }

    static func firstDescendant(_ node: ChatNode, where test: (ChatNode) -> Bool) -> ChatNode? {
        for kid in node.kids {
            if test(kid) { return kid }
            if let found = firstDescendant(kid, where: test) { return found }
        }
        return nil
    }

    static func skipped(_ node: ChatNode) -> Bool {
        controlRoles.contains(node.role) || node.has(hiddenClass)
            || (node.classes ?? []).contains { $0.hasPrefix(statusClass) || geminiHiddenClasses.contains($0) }
    }

    static func plainText(_ node: ChatNode, into parts: inout [String]) {
        if skipped(node) { return }
        if node.role == "AXStaticText" {
            if let v = node.value, !v.isEmpty { parts.append(v) }
            return
        }
        for kid in node.kids { plainText(kid, into: &parts) }
    }

    // MARK: a reply's words

    /// Roles that sit inside a line of text rather than starting a block.
    static let inlineRoles: Set<String> = ["AXStaticText", "AXLink"]
    static let inlineSubroles: Set<String> = ["AXStrongStyleGroup", "AXEmphasisStyleGroup", "AXCodeStyleGroup",
                                              "AXDeleteStyleGroup", "AXInsertStyleGroup", "AXSubscriptStyleGroup",
                                              "AXSuperscriptStyleGroup", "AXHighlightStyleGroup"]

    static func isInline(_ node: ChatNode) -> Bool {
        if skipped(node) { return true }
        if inlineRoles.contains(node.role) { return true }
        if let sub = node.subrole, inlineSubroles.contains(sub), !isCodeBlock(node) { return true }
        return false
    }

    /// A block of code: a code-styled group whose text runs over more than one line.
    static func isCodeBlock(_ node: ChatNode) -> Bool {
        guard node.subrole == "AXCodeStyleGroup" else { return false }
        var parts: [String] = []
        plainText(node, into: &parts)
        return parts.joined().contains("\n") || parts.count > 1 && node.kids.allSatisfy { !inlineRoles.contains($0.role) }
    }

    /// The node's text read as one line: its words in order, controls and hidden labels left out.
    static func inlineText(_ node: ChatNode) -> String {
        if skipped(node) { return "" }
        if node.role == "AXStaticText" { return node.value ?? "" }
        return node.kids.map(inlineText).joined()
    }

    /// The blocks of a reply in reading order: paragraphs, headings, list items (with their markers), code fenced as
    /// a transcript would hold it, so the backend cleans it the same way.
    static func blocks(_ node: ChatNode, depth: Int = 0) -> [String] {
        if skipped(node) { return [] }
        if isCodeBlock(node) {
            var parts: [String] = []
            plainText(node, into: &parts)
            let code = parts.joined(separator: parts.contains { $0.hasSuffix("\n") } ? "" : "\n")
            return ["```\n" + code.trimmingCharacters(in: .newlines) + "\n```"]
        }
        if node.role == "AXList" {
            let items = node.kids.compactMap { item -> String? in
                let marker = item.kids.first { $0.role == "AXListMarker" }?.value?.trimmingCharacters(in: .whitespaces)
                let lead = String(repeating: "  ", count: depth) + (marker.flatMap { m in
                    m.isEmpty || m == "•" || m == "◦" || m == "▪" ? nil : m } ?? "-") + " "
                let inner = blocks(item, depth: depth + 1)
                guard let first = inner.first else { return nil }
                return ([lead + first] + inner.dropFirst()).joined(separator: "\n")
            }
            // One list is one block: its items on their own lines, a nested list under its item.
            return items.isEmpty ? [] : [items.joined(separator: "\n")]
        }
        if node.role == "AXListMarker" { return [] }
        // A table row is one line, its cells apart.
        if node.role == "AXRow" {
            let cells = node.kids.map { clean(blocks($0, depth: depth).joined(separator: " ")) }.filter { !$0.isEmpty }
            return cells.isEmpty ? [] : [cells.joined(separator: " | ")]
        }
        if node.role == "AXTable" {
            // A table's columns hold its cells a second time: only the rows are read.
            let rows = node.kids.filter { $0.role != "AXColumn" }.flatMap { blocks($0, depth: depth) }
            return rows.isEmpty ? [] : [rows.joined(separator: "\n")]
        }
        if node.role == "AXStaticText" { return [clean(node.value ?? "")].filter { !$0.isEmpty } }
        if node.kids.allSatisfy(isInline) {
            let line = clean(inlineText(node))
            return line.isEmpty ? [] : [line]
        }
        // Mixed: a run of inline children is one line, every block child its own.
        var out: [String] = []
        var run = ""
        for kid in node.kids {
            if isInline(kid) {
                run += inlineText(kid)
            } else {
                if !clean(run).isEmpty { out.append(clean(run)) }
                run = ""
                out += blocks(kid, depth: depth)
            }
        }
        if !clean(run).isEmpty { out.append(clean(run)) }
        return out
    }

    static func clean(_ s: String) -> String {
        s.replacingOccurrences(of: "\u{00A0}", with: " ").trimmingCharacters(in: .whitespacesAndNewlines)
    }
}
