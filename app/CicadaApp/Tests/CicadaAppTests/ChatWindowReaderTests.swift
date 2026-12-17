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

    func read(_ name: String, layout: ChatLayout = .claude) throws -> ChatTranscriptRead {
        ChatTranscriptParser.parse(window: try tree(name), layout: layout)
    }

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

    // MARK: gemini.google.com (G255, 2026-12-09)

    func testGeminiTurnsComeApartByTheirOwnClassesAndTheReadIsPartial() throws {
        let read = ChatTranscriptParser.parse(window: try tree("gemini-turns"), layout: .gemini)
        XCTAssertEqual(read.conversation, "4f1c2a9b8d7e6f50")
        XCTAssertTrue(read.partial, "a Gemini read is what is on screen, never the whole chat")
        XCTAssertEqual(read.turns.map(\.speaker), [.user, .assistant, .user, .assistant])
        XCTAssertEqual(read.turns[0].text, "Suggest two names for a synthetic garden robot.\nShort ones, please.")
        XCTAssertTrue(read.turns[1].text.hasPrefix("Here are two synthetic names:\n\n1. Sprout: friendly and short\n2. Trellis"))
        XCTAssertTrue(read.turns[1].text.contains("```\ngreeting = \"hello, synthetic garden\"\nprint(greeting)\n```"))
        XCTAssertTrue(read.turns[1].finished, "its action row follows its words")
        XCTAssertEqual(read.turns[3].text, "Trellis climbs, synthetically.")
        XCTAssertFalse(read.turns[3].finished, "no action row yet and no later question: still coming")
        let all = read.turns.map(\.text).joined()
        for hidden in ["You said", "Synthetic thinking", "Synthetic draft in the composer", "Synthetic sidebar",
                       "Another synthetic chat"] {
            XCTAssertFalse(all.contains(hidden), hidden)
        }
        XCTAssertTrue(ChatTranscriptParser.parse(window: try tree("plain")).partial == false)
    }

    func testAGeminiExchangeOffScreenBetweenDrawnOnesLeavesOnlyTheLaterStretch() throws {
        let read = ChatTranscriptParser.parse(window: try tree("gemini-gap"), layout: .gemini)
        XCTAssertEqual(read.turns.map(\.text), ["Synthetic question B", "Synthetic answer B", "Synthetic question C",
                                                "Synthetic answer C"])
        XCTAssertTrue(read.turns[1].finished)
        XCTAssertFalse(read.turns[3].finished)
    }

    func testAGeminiQueryBeingEditedIsNoTurnAndHalfDrawnExchangesKeepTheirSpeakers() throws {
        let read = ChatTranscriptParser.parse(window: try tree("gemini-edges"), layout: .gemini)
        XCTAssertEqual(read.turns.map(\.speaker), [.assistant, .assistant, .user])
        XCTAssertEqual(read.turns.map(\.text), ["Synthetic answer whose question is off screen", "Synthetic answer D",
                                                "Synthetic question E"])
        XCTAssertFalse(read.turns.map(\.text).joined().contains("being edited"))
        var ledger = ChatCaptureLedger()
        XCTAssertTrue(step(&ledger, read, fresh: true).map(\.user) == ["Synthetic question E"],
                      "an answer with no question above it is never sent on its own")
    }

    func testGeminiAddressesNameTheConversationAndATemporaryChatIsPrivate() throws {
        let new = ChatTranscriptParser.parse(window: try tree("gemini-new"), layout: .gemini)
        XCTAssertNil(new.conversation)
        XCTAssertTrue(new.newChat)
        XCTAssertEqual(ChatTranscriptParser.conversation("https://gemini.google.com/app/4f1c2a9b8d7e6f50").0, "4f1c2a9b8d7e6f50")
        XCTAssertEqual(ChatTranscriptParser.conversation("https://gemini.google.com/u/1/app/4f1c2a9b8d7e6f50?hl=en").0,
                       "4f1c2a9b8d7e6f50")
        XCTAssertEqual(ChatTranscriptParser.conversation("https://gemini.google.com/gem/synthetic-gem/4f1c2a9b8d7e6f53").0,
                       "4f1c2a9b8d7e6f53")
        XCTAssertTrue(ChatTranscriptParser.conversation("https://gemini.google.com/gem/synthetic-gem").1)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://gemini.google.com/u/2/app").1)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://gemini.google.com/app/temp/4f1c2a9b8d7e6f50").2)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://gemini.google.com/app?temporary-chat=1").2)
        for other in ["https://gemini.google.com/share/4f1c2a9b8d7e6f50", "https://gemini.google.com/saved-info",
                      "https://gemini.google.com/app/4f1c2a9b8d7e6f50/extra"] {
            let (id, new, _) = ChatTranscriptParser.conversation(other)
            XCTAssertNil(id, other)
            XCTAssertFalse(new, other)
        }
    }

    func partial(_ pairs: [(String, String?)], lastFinished: Bool = true) -> ChatTranscriptRead {
        var read = turns(pairs, conversation: "4f1c2a9b8d7e6f50", lastFinished: lastFinished)
        read.partial = true
        return read
    }

    func testAPartialReadIsNeverTakenForAChatsStart() {
        var ledger = ChatCaptureLedger()
        XCTAssertTrue(step(&ledger, partial([("The last synthetic question of a long chat", "Still coming")],
                                            lastFinished: false)).isEmpty,
                      "one turn on screen may be the end of a long chat: history")
        var full = ChatCaptureLedger()
        XCTAssertEqual(step(&full, turns([("A synthetic first question", "Still coming")], lastFinished: false)).count, 1,
                       "a full page's one turn whose reply is coming is a chat's start")
        var fresh = ChatCaptureLedger()
        XCTAssertEqual(step(&fresh, partial([("A synthetic first question", "Coming")], lastFinished: false),
                            fresh: true).count, 1, "a chat started in the window is live, partial or not")
    }

    func testAfterHistoryAPartialPageSendsATurnOnlyOnceItWatchedItBeingAnswered() {
        var ledger = ChatCaptureLedger()
        _ = step(&ledger, partial([("Old synthetic question", "Old synthetic answer")]))          // history
        // Scrolled down: a turn below, finished and still. Never sent; after a second look it is history too.
        let below = partial([("Old synthetic question", "Old synthetic answer"), ("Older synthetic tail", "Done long ago")])
        XCTAssertTrue(step(&ledger, below, at: 1).isEmpty)
        XCTAssertTrue(step(&ledger, below, at: 2).isEmpty)
        // A question asked now: seen while its answer grows, sent once the answer changed, after what is known.
        let asking = [("Old synthetic question", "Old synthetic answer"), ("Older synthetic tail", "Done long ago")]
        XCTAssertTrue(step(&ledger, partial(asking + [("New synthetic question", "Par")], lastFinished: false), at: 3)
            .isEmpty, "seen once: not yet known to be new")
        let sent = step(&ledger, partial(asking + [("New synthetic question", "Partial ans")], lastFinished: false), at: 4)
        XCTAssertEqual(sent.map(\.user), ["New synthetic question"])
        XCTAssertNil(sent[0].reply)
        let done = step(&ledger, partial(asking + [("New synthetic question", "Partial answer, done")]), at: 5)
        XCTAssertEqual(done.map(\.reply), ["Partial answer, done"])
        XCTAssertEqual(done[0].turnId, sent[0].turnId)
        XCTAssertTrue(step(&ledger, partial(asking + [("New synthetic question", "Partial answer, done")]), at: 6).isEmpty)
        // What follows a sent turn is new at once, as on a full page.
        let next = step(&ledger, partial([("New synthetic question", "Partial answer, done"), ("Follow-up", nil)]), at: 7)
        XCTAssertEqual(next.map(\.user), ["Follow-up"])
    }

    func testAPartialPageShowingNothingKnownSendsOnlyATurnBeingAnsweredAndAfterWhatIsKnown() {
        var ledger = ChatCaptureLedger()
        let started = step(&ledger, partial([("First synthetic question", "First synthetic answer")]), fresh: true)
        XCTAssertEqual(started.count, 1)
        // Scrolled up past what the reader ever saw: an older turn, still. Never sent.
        let older = partial([("A synthetic turn the reader missed", "Its old answer")])
        for t in 1...3 { XCTAssertTrue(step(&ledger, older, at: TimeInterval(t)).isEmpty) }
        // The newest turn, its question above off screen: sent once its answer is seen growing, after the known turn.
        XCTAssertTrue(step(&ledger, partial([("Newest synthetic question", "Gro")], lastFinished: false), at: 4).isEmpty)
        let sent = step(&ledger, partial([("Newest synthetic question", "Growing")], lastFinished: false), at: 5)
        XCTAssertEqual(sent.map(\.user), ["Newest synthetic question"])
        XCTAssertEqual(sent[0].turnId, ChatCaptureLedger.turnId(conversation: "4f1c2a9b8d7e6f50",
                                                               previous: started[0].turnId,
                                                               words: ChatCaptureLedger.hash("words", "Newest synthetic question")))
    }

    func testAPartialPageNeverSendsAKnownTurnAgainAcrossTurnsOffScreen() {
        var ledger = ChatCaptureLedger()
        let sent = step(&ledger, partial([("Synthetic A", "a"), ("Synthetic B", "b"), ("Synthetic C", "c")]), fresh: true)
        XCTAssertEqual(sent.count, 3)
        XCTAssertTrue(step(&ledger, partial([("Synthetic A", "a"), ("Synthetic C", "c")])).isEmpty,
                      "B off screen between them: C is not a new turn after A")
        XCTAssertTrue(step(&ledger, partial([("Synthetic B", "b")])).isEmpty)
    }

    func testAnOlderLedgerWithoutTheWatchStillReads() throws {
        let old = #"{"conversations":{"k":{"turns":[],"seen":0,"live":false,"pending":{}}}}"#
        let ledger = try JSONDecoder().decode(ChatCaptureLedger.self, from: Data(old.utf8))
        XCTAssertNil(ledger.conversations["k"]?.watch)
    }
}

/// G255 (2026-12-06): claude.ai and chatgpt.com in Chrome. The ChatGPT fixtures keep the structure measured on the
/// site's page tree (roles, the classes the rule reads, nesting) with every word replaced by synthetic text.
final class ChatWindowSiteTests: XCTestCase {
    func tree(_ name: String) throws -> ChatNode {
        try JSONDecoder().decode(ChatNode.self, from: Data(contentsOf: ChatWindowReaderTests.fixtures
            .appendingPathComponent("\(name).json")))
    }

    /// The numbers of the synthetic words a text holds.
    func words(_ text: String) -> Set<Int> {
        let pattern = try! NSRegularExpression(pattern: #"Synthetic words (\d+)"#)
        return Set(pattern.matches(in: text, range: NSRange(text.startIndex..., in: text))
            .map { Int(text[Range($0.range(at: 1), in: text)!])! })
    }

    func testClaudeAiIsTheClaudeAppsPage() throws {
        var window = try tree("plain")
        func readdress(_ node: inout ChatNode) {
            if node.role == "AXWebArea" { node.url = "https://claude.ai/chat/0123abcd-0000-4000-8000-00000000abcd" }
            for i in node.kids.indices { readdress(&node.children![i]) }
        }
        readdress(&window)
        let site = ChatTranscriptParser.parse(window: window, layout: ChatWindowApps.app(key: "claude-web")!.layout)
        XCTAssertEqual(site.conversation, "0123abcd-0000-4000-8000-00000000abcd")
        XCTAssertEqual(site.turns, ChatTranscriptParser.parse(window: try tree("plain")).turns)
    }

    func testChatGPTTurnsComeApartByStructureAndTheComposerIsNoTurn() throws {
        let read = ChatTranscriptParser.parse(window: try tree("chatgpt-turns"), layout: .chatgpt)
        XCTAssertEqual(read.conversation, "6a0f0000-0000-4000-8000-000000000002")
        XCTAssertFalse(read.newChat)
        XCTAssertEqual(read.turns.map(\.speaker), [.user, .assistant, .user, .assistant, .user, .assistant, .user,
                                                   .assistant, .user, .assistant])
        XCTAssertEqual(read.turns.filter { $0.speaker == .user }.map(\.text),
                       ["Synthetic words 7", "Synthetic words 46", "Synthetic words 52", "Synthetic words 59",
                        "Synthetic words 70"])
        XCTAssertTrue(read.turns.allSatisfy(\.finished))
        // A turn's hidden heading is never words, and no reply holds the person's own.
        let replies = words(read.turns.filter { $0.speaker == .assistant }.map(\.text).joined(separator: "\n"))
        XCTAssertTrue(replies.isDisjoint(with: [6, 7, 8, 45, 46, 47, 51, 52, 53, 58, 59, 60, 69, 70, 71, 79]), "\(replies.sorted())")
    }

    func testAChatGPTReplyKeepsItsListsAndRowsAndTheWordsBeforeTheThreadAreLeftOut() throws {
        let read = ChatTranscriptParser.parse(window: try tree("chatgpt-lists"), layout: .chatgpt)
        // The first reply is a generated picture with no words: no reply turn, and the person's next turn follows.
        XCTAssertEqual(read.turns.map(\.speaker), [.user, .user, .assistant])
        XCTAssertEqual(read.turns.map(\.text).prefix(2), ["Synthetic words 6", "Synthetic words 10"])
        let reply = read.turns[2].text
        XCTAssertTrue(reply.contains("- Synthetic words 17 Synthetic words 18Synthetic words 19"), reply)
        XCTAssertTrue(reply.contains("1. "), reply)
        let all = words(read.turns.map(\.text).joined(separator: "\n"))
        XCTAssertTrue(all.isDisjoint(with: [1, 2, 3, 4, 5, 7, 9, 11, 121]), "the page's header, the date and the headings: \(all.sorted())")
    }

    func testAChatGPTReplyStillComingIsNotFinished() throws {
        var window = try tree("chatgpt-turns")
        // Drop what follows the last reply's words (its action buttons): what the page shows while the reply streams.
        func words(_ node: ChatNode) -> Bool {
            (node.role == "AXStaticText" && !(node.value ?? "").isEmpty) || node.kids.contains(where: words)
        }
        func strip(_ node: inout ChatNode) -> Bool {
            for i in node.kids.indices.reversed() where strip(&node.children![i]) { return true }
            guard node.kids.filter(ChatTranscriptParser.isTurnHeading).count >= 2 else { return false }
            while let tail = node.children?.last, !words(tail) { node.children!.removeLast() }
            return true
        }
        _ = strip(&window)
        let read = ChatTranscriptParser.parse(window: window, layout: .chatgpt)
        XCTAssertEqual(read.turns.last?.speaker, .assistant)
        XCTAssertFalse(read.turns.last!.finished)
        XCTAssertTrue(read.turns.dropLast().allSatisfy(\.finished))
    }

    func testANewChatGPTChatAndATemporaryOneAreNotConversations() throws {
        let new = ChatTranscriptParser.parse(window: try tree("chatgpt-new"), layout: .chatgpt)
        XCTAssertNil(new.conversation)
        XCTAssertTrue(new.newChat)
        XCTAssertTrue(new.turns.isEmpty)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://chatgpt.com/?temporary-chat=true").2)
        XCTAssertTrue(ChatTranscriptParser.conversation("https://chatgpt.com/c/6a0f0000-0000-4000-8000-000000000001?temporary-chat=true").2)
        XCTAssertEqual(ChatTranscriptParser.conversation("https://chatgpt.com/c/6a0f0000-0000-4000-8000-000000000001").0,
                       "6a0f0000-0000-4000-8000-000000000001")
        XCTAssertEqual(ChatTranscriptParser.conversation("https://chatgpt.com/g/g-p-synthetic01/c/6a0f0000-0000-4000-8000-000000000003").0,
                       "6a0f0000-0000-4000-8000-000000000003")
        XCTAssertTrue(ChatTranscriptParser.conversation("https://chatgpt.com/g/g-synthetic01").1)
        XCTAssertNil(ChatTranscriptParser.conversation("https://chatgpt.com/library").0)
        XCTAssertFalse(ChatTranscriptParser.conversation("https://chatgpt.com/library").1)
    }

    func testABrowserWindowIsReadOnlyWhenTheBrowserSaysItIsNormalAndShowsThatPage() {
        XCTAssertEqual(ChatTreeReader.parseFront("normal\nhttps://chatgpt.com/c/abc\n"),
                       .init(isPrivate: false, url: "https://chatgpt.com/c/abc"))
        XCTAssertEqual(ChatTreeReader.parseFront("incognito\nhttps://chatgpt.com/c/abc")?.isPrivate, true)
        XCTAssertEqual(ChatTreeReader.parseFront("guest\nhttps://chatgpt.com/c/abc")?.isPrivate, true)
        XCTAssertNil(ChatTreeReader.parseFront(""))
        XCTAssertNil(ChatTreeReader.parseFront("normal"))
        XCTAssertTrue(ChatWindowWatcher.samePage("https://chatgpt.com/c/abc#x", "https://chatgpt.com/c/abc"))
        XCTAssertFalse(ChatWindowWatcher.samePage("https://chatgpt.com/c/abc", "https://chatgpt.com/c/def"))
        XCTAssertFalse(ChatWindowWatcher.samePage("https://claude.ai/c/abc", "https://chatgpt.com/c/abc"))
    }

    func testASiteIsFoundByItsExactHostInItsBrowserOnly() {
        let chrome = ChatWindowApps.chrome
        XCTAssertEqual(ChatWindowApps.site(host: "chatgpt.com", in: chrome)?.key, "chatgpt-web")
        XCTAssertEqual(ChatWindowApps.site(host: "Claude.ai", in: chrome)?.key, "claude-web")
        XCTAssertNil(ChatWindowApps.site(host: "chatgpt.com.example.org", in: chrome))
        XCTAssertNil(ChatWindowApps.site(host: "evil-chatgpt.com", in: chrome))
        XCTAssertEqual(ChatWindowApps.site(host: "gemini.google.com", in: chrome)?.key, "gemini-web")
        XCTAssertNil(ChatWindowApps.site(host: "google.com", in: chrome))
        XCTAssertNil(ChatWindowApps.site(host: "aistudio.google.com", in: chrome))
        XCTAssertNil(ChatWindowApps.site(host: "chatgpt.com", in: "com.apple.Safari"))
        XCTAssertNil(ChatWindowApps.app(bundleId: chrome), "a browser is never read whole")
        XCTAssertNil(ChatWindowApps.app(bundleId: "com.openai.codex"), "the ChatGPT app's window is not readable")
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
        for app in ChatWindowApps.reading {
            XCTAssertTrue(ChatWindowApps.allowedBundleIds.contains(app.bundleId))
            if let host = app.host { XCTAssertTrue(ChatWindowApps.allowedHosts.contains(host)) }
        }
    }

    func testOnlyTheWatcherReadsAWindowAndTheReaderRefusesAnyOtherApp() throws {
        for file in SourceWalk.files(under: Self.sources) where file.pathExtension == "swift" {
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
        XCTAssertTrue(reader.contains("guard ChatWindowApps.targets(bundleId: app.bundleIdentifier).contains(where: \\.isSite)"))
    }
}
