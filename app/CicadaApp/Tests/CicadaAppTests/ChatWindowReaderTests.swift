import XCTest
@testable import CicadaApp

/// Ruling 96 (G255): the chat window reader, on hand-written synthetic trees (`Tests/fixtures/chat-window/`, never a
/// real conversation). The parser tells the person's turns from the reply by structure; the ledger sends each turn once,
/// replaces a regenerated reply, keeps an edited prompt as a new turn, never sends history or a private chat, and sends
/// again what the backend did not take.
final class ChatWindowReaderTests: XCTestCase {
    static let fixtures = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("fixtures/chat-window")

    func tree(_ name: String) throws -> ChatNode {
        try JSONDecoder().decode(ChatNode.self, from: Data(contentsOf: Self.fixtures.appendingPathComponent("\(name).json")))
    }

    func read(_ name: String) throws -> ChatTranscriptRead { ChatTranscriptParser.parse(window: try tree(name)) }

    // MARK: the parser

    func testThePersonsTurnsAndTheRepliesComeApartInOrderAndControlsAreLeftOut() throws {
        let read = try read("plain")
        XCTAssertEqual(read.conversation, "session_SYNTHETIC0000000000000001")
        XCTAssertFalse(read.newChat)
        XCTAssertEqual(read.turns.map(\.speaker), [.user, .assistant, .user, .assistant])
        XCTAssertEqual(read.turns[0].text, "Can you suggest three names for a synthetic garden robot?")
        XCTAssertEqual(read.turns[1].text, """
            Here are three synthetic names:

            1. Sprout: friendly and short
            2. Trellis: for a climber
            3. Mulch, if it likes the ground
            """)
        XCTAssertEqual(read.turns[3].text, "A synthetic answer\n\nMoss green would suit Trellis well.")
        XCTAssertTrue(read.turns.allSatisfy(\.finished))
        let all = read.turns.map(\.text).joined()
        for hidden in ["Edit", "Synthetic screen reader summary", "Synthetic status line", "9:41 AM", "Synthetic sidebar",
                       "Another synthetic chat"] {
            XCTAssertFalse(all.contains(hidden), hidden)
        }
    }

    func testACodeBlockIsFencedAndInlineCodeStaysInItsLine() throws {
        let reply = try read("code").turns[1].text
        XCTAssertTrue(reply.hasPrefix("Use print like this:"))
        XCTAssertTrue(reply.contains("```\ngreeting = \"hello, synthetic garden\"\nprint(greeting)\n```"))
        XCTAssertTrue(reply.hasSuffix("That prints one line."))
    }

    func testALongFoldedBubbleIsReadWholeAndItsShowMoreIsNotWords() throws {
        let read = try read("folded")
        let prompt = read.turns[0].text
        XCTAssertEqual(prompt.split(separator: "\n").count, 6)
        XCTAssertTrue(prompt.hasSuffix("Last line of the folded synthetic note: the end."))
        XCTAssertFalse(prompt.contains("Show more"))
        XCTAssertFalse(read.turns[1].finished, "a reply with no action bar and no later turn is still coming")
    }

    func testANewChatAndAPrivateChatAreNotConversations() throws {
        let new = try read("newchat")
        XCTAssertNil(new.conversation)
        XCTAssertTrue(new.newChat)
        let hidden = try read("incognito")
        XCTAssertTrue(hidden.privateChat)
        XCTAssertTrue(hidden.turns.isEmpty)
    }

    func testAddressesNameTheConversation() {
        XCTAssertEqual(ChatTranscriptParser.conversation("https://claude.ai/chat/0123abcd-0000-4000-8000-00000000abcd").0,
                       "0123abcd-0000-4000-8000-00000000abcd")
        XCTAssertTrue(ChatTranscriptParser.conversation("https://claude.ai/epitaxy").1)
        XCTAssertNil(ChatTranscriptParser.conversation("https://claude.ai/settings/profile").0)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://claude.ai/chat/abcdefgh12?mode=incognito").2)
    }

    // MARK: the ledger

    let now = Date(timeIntervalSince1970: 1_800_000_000)

    func step(_ ledger: inout ChatCaptureLedger, _ read: ChatTranscriptRead, fresh: Bool = false, at offset: TimeInterval = 0,
              accept: Bool = true) -> [ChatTurnPost] {
        let (posts, next) = ledger.plan(app: "claude", read: read, fresh: fresh, now: now.addingTimeInterval(offset))
        ledger = next
        if accept { for post in posts { ledger = ledger.confirm(app: "claude", post) } }
        return posts
    }

    func turns(_ pairs: [(String, String?)], conversation: String = "session_SYNTHETIC0000000000000009",
               lastFinished: Bool = true) -> ChatTranscriptRead {
        var out: [ChatTurnRead] = []
        for (i, (prompt, reply)) in pairs.enumerated() {
            out.append(ChatTurnRead(speaker: .user, text: prompt, finished: true))
            if let reply { out.append(ChatTurnRead(speaker: .assistant, text: reply,
                                                   finished: i < pairs.count - 1 || lastFinished)) }
        }
        return ChatTranscriptRead(conversation: conversation, newChat: false, privateChat: false, turns: out)
    }

    func testAConversationStartedInTheWindowIsSentOnceAndARereadSendsNothing() throws {
        var ledger = ChatCaptureLedger()
        XCTAssertTrue(step(&ledger, try read("newchat")).isEmpty)
        let first = step(&ledger, try read("plain"), fresh: true)
        XCTAssertEqual(first.map(\.user), ["Can you suggest three names for a synthetic garden robot?",
                                           "I like Trellis. What colour should it be?"])
        XCTAssertNotNil(first[0].reply)
        XCTAssertEqual(first[1].reply, "A synthetic answer\n\nMoss green would suit Trellis well.")
        XCTAssertNotEqual(first[0].turnId, first[1].turnId)
        for _ in 0..<3 { XCTAssertTrue(step(&ledger, try read("plain")).isEmpty) }
    }

    func testAConversationFirstSeenMidwayIsHistoryAndOnlyWhatComesNextIsSent() throws {
        var ledger = ChatCaptureLedger()
        XCTAssertTrue(step(&ledger, try read("windowed")).isEmpty, "turns shown at first sight are history")
        var tree = try tree("windowed")
        tree = Self.appending(to: tree, prompt: "A new synthetic question after opening the chat.",
                              reply: "A new synthetic answer.", finished: true)
        let posts = step(&ledger, ChatTranscriptParser.parse(window: tree))
        XCTAssertEqual(posts.map(\.user), ["A new synthetic question after opening the chat."])
        XCTAssertEqual(posts[0].reply, "A new synthetic answer.")
    }

    func testAReplyIsSentWhenFinishedAndAGrowingOneWaitsForQuiet() {
        var ledger = ChatCaptureLedger()
        _ = step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply")]))          // history
        let asked = step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply"),
                                         ("Fresh synthetic prompt", "Partial")], lastFinished: false), at: 1)
        XCTAssertEqual(asked.count, 1)
        XCTAssertNil(asked[0].reply, "the person's turn goes at once, the reply waits")
        XCTAssertTrue(step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply"),
                                           ("Fresh synthetic prompt", "Partial reply grows")], lastFinished: false),
                           at: 3).isEmpty)
        XCTAssertTrue(step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply"),
                                           ("Fresh synthetic prompt", "Partial reply grows")], lastFinished: false),
                           at: 6).isEmpty, "unchanged for 3 s is not quiet yet")
        let quiet = step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply"),
                                         ("Fresh synthetic prompt", "Partial reply grows")], lastFinished: false), at: 12)
        XCTAssertEqual(quiet.map(\.reply), ["Partial reply grows"])
        XCTAssertEqual(quiet[0].turnId, asked[0].turnId)
        XCTAssertTrue(step(&ledger, turns([("Old synthetic prompt", "Old synthetic reply"),
                                           ("Fresh synthetic prompt", "Partial reply grows")]), at: 13).isEmpty)
    }

    func testARegeneratedReplyIsSentAgainUnderTheSameTurn() {
        var ledger = ChatCaptureLedger()
        let first = step(&ledger, turns([("Name a synthetic colour", "Teal")]), fresh: true)
        let again = step(&ledger, turns([("Name a synthetic colour", "Ochre")]))
        XCTAssertEqual(again.count, 1)
        XCTAssertEqual(again[0].turnId, first[0].turnId)
        XCTAssertEqual(again[0].reply, "Ochre")
    }

    func testAnEditedPromptIsANewTurnAndTheOriginalIsNotSentAgain() {
        var ledger = ChatCaptureLedger()
        let first = step(&ledger, turns([("Plan a synthetic picnic", "Bring bread"), ("For four people", "Bring more")]),
                         fresh: true)
        XCTAssertEqual(first.count, 2)
        let edited = step(&ledger, turns([("Plan a synthetic picnic", "Bring bread"), ("For six people", "Bring lots")]))
        XCTAssertEqual(edited.map(\.user), ["For six people"])
        XCTAssertEqual(edited[0].reply, "Bring lots")
        XCTAssertNotEqual(edited[0].turnId, first[1].turnId)
        XCTAssertTrue(step(&ledger, turns([("Plan a synthetic picnic", "Bring bread"), ("For six people", "Bring lots")]))
            .isEmpty)
    }

    func testARepeatedPromptLandsInItsOwnPlace() {
        var ledger = ChatCaptureLedger()
        _ = step(&ledger, turns([("Continue", "Part one")]), fresh: true)
        let next = step(&ledger, turns([("Continue", "Part one"), ("Continue", "Part two")]))
        XCTAssertEqual(next.map(\.reply), ["Part two"])
        XCTAssertTrue(step(&ledger, turns([("Continue", "Part one"), ("Continue", "Part two")])).isEmpty)
    }

    func testWhatTheBackendDidNotTakeIsSentAgain() {
        var ledger = ChatCaptureLedger()
        let lost = step(&ledger, turns([("A synthetic prompt", "A synthetic reply")]), fresh: true, accept: false)
        XCTAssertEqual(lost.count, 1)
        let retried = step(&ledger, turns([("A synthetic prompt", "A synthetic reply")]))
        XCTAssertEqual(retried, lost)
        XCTAssertTrue(step(&ledger, turns([("A synthetic prompt", "A synthetic reply")])).isEmpty)
    }

    func testAPrivateChatSendsNothingAndTheLedgerKeepsNoWords() throws {
        var ledger = ChatCaptureLedger()
        XCTAssertTrue(step(&ledger, try read("incognito"), fresh: true).isEmpty)
        _ = step(&ledger, try read("plain"), fresh: true)
        let stored = String(data: try JSONEncoder().encode(ledger), encoding: .utf8) ?? ""
        for word in ["garden", "Trellis", "colour", "synthetic", "SYNTHETIC"] { XCTAssertFalse(stored.contains(word), word) }
    }

    // MARK: helpers

    /// The window with one more exchange at the end of its transcript.
    static func appending(to window: ChatNode, prompt: String, reply: String, finished: Bool) -> ChatNode {
        var window = window
        func text(_ s: String) -> ChatNode { ChatNode(role: "AXStaticText", value: s) }
        let bubble = ChatNode(role: "AXGroup", classes: ["group/bubble"], children: [
            ChatNode(role: "AXGroup", classes: ["whitespace-pre-wrap"], children: [text(prompt)])])
        var row = ChatNode(role: "AXGroup", classes: ["group/message-row"], children: [ChatNode(role: "AXGroup", children: [text(reply)])])
        if finished { row.children?.append(ChatNode(role: "AXToolbar", children: [ChatNode(role: "AXButton")])) }
        // The transcript is the web area's first group.
        window.children![0].children![0].children! += [bubble, row]
        return window
    }
}

/// Ruling 96: the reader reads only the apps and sites the ruling names. Every bundle id and host written in the
/// reader's folder is one of them, and only the reader's own files reach another app's tree for chat text.
final class ChatWindowAllowlistLintTests: XCTestCase {
    static let sources = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .deletingLastPathComponent().appendingPathComponent("Sources/CicadaApp")

    func testEveryBundleIdAndHostInTheReaderIsAllowlisted() throws {
        let folder = Self.sources.appendingPathComponent("ChatWindow")
        let files = try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "swift" }
        XCTAssertFalse(files.isEmpty)
        let bundle = try NSRegularExpression(pattern: #""((?:com|org|net|io)\.[A-Za-z0-9-]+\.[A-Za-z0-9.-]+)""#)
        let host = try NSRegularExpression(pattern: #""([a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:ai|com|org|net|io|app))""#)
        for file in files {
            let text = try String(contentsOf: file, encoding: .utf8)
            let range = NSRange(text.startIndex..., in: text)
            for m in bundle.matches(in: text, range: range) {
                let id = String(text[Range(m.range(at: 1), in: text)!])
                if id.hasPrefix("com.cicada.") { continue }           // the app's own log subsystem
                XCTAssertTrue(ChatWindowApps.allowedBundleIds.contains(id), "\(file.lastPathComponent): \(id)")
            }
            for m in host.matches(in: text, range: range) {
                let h = String(text[Range(m.range(at: 1), in: text)!])
                if h.hasPrefix("com.") { continue }                    // a bundle id, checked above
                XCTAssertTrue(ChatWindowApps.allowedHosts.contains(h), "\(file.lastPathComponent): \(h)")
            }
        }
        for app in ChatWindowApps.reading { XCTAssertTrue(ChatWindowApps.allowedBundleIds.contains(app.bundleId)) }
    }

    func testOnlyTheWatcherReadsAWindowAndTheReaderRefusesAnyOtherApp() throws {
        let enumerator = FileManager.default.enumerator(at: Self.sources, includingPropertiesForKeys: nil)!
        for case let file as URL in enumerator where file.pathExtension == "swift" {
            let text = try String(contentsOf: file, encoding: .utf8)
            if text.contains("ChatTreeReader.windows(") {
                XCTAssertEqual(file.lastPathComponent, "ChatWindowWatcher.swift")
            }
        }
        let reader = try String(contentsOf: Self.sources.appendingPathComponent("ChatWindow/ChatTreeReader.swift"),
                                encoding: .utf8)
        XCTAssertTrue(reader.contains("guard ChatWindowApps.app(bundleId: app.bundleIdentifier) != nil"))
        XCTAssertNil(ChatWindowApps.app(bundleId: "com.apple.Notes"))
        XCTAssertNil(ChatWindowApps.app(bundleId: "com.google.Chrome"))
    }
}
