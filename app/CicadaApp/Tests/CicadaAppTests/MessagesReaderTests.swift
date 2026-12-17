import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G179 — the app's Messages reader against a synthetic `chat.db` (`SyntheticChatDB`). What may never cross: another
/// chat's words, a group chat, the handle (a phone number), an attachment's path.
final class MessagesReaderTests: XCTestCase {
    private var synthetic: SyntheticChatDB!
    private var dir: URL { synthetic.dir }
    private var dbURL: URL { synthetic.url }

    override func setUpWithError() throws { synthetic = try SyntheticChatDB() }
    override func tearDownWithError() throws { synthetic.close() }

    private func exec(_ sql: String, _ values: [Any?] = []) { synthetic.exec(sql, values) }
    @discardableResult
    private func chat(_ handle: String, style: Int = 45, name: String = "") -> Int64 {
        synthetic.chat(handle, style: style, name: name)
    }
    @discardableResult
    private func message(_ chat: Int64, minute: Int, fromMe: Bool, text: String?, bodyOnly: Bool = false,
                         tapback: Bool = false, attachment: String? = nil) -> Int64 {
        synthetic.message(chat, minute: minute, fromMe: fromMe, text: text, bodyOnly: bodyOnly, tapback: tapback,
                          attachment: attachment)
    }
    private func archived(_ text: String) -> Data { SyntheticChatDB.archived(text) }

    private func seed() -> (instinct: Int64, other: Int64) {
        let instinct = chat("+15550000001")
        let other = chat("+15550000003")
        synthetic.group(["+15550000009", "+15550000008"], name: "A group")   // listed, read only once ticked
        message(instinct, minute: 0, fromMe: true, text: "Plan the alpha-project launch?")
        message(instinct, minute: 1, fromMe: false, text: "Sure — I can draft it.", bodyOnly: true)
        message(instinct, minute: 2, fromMe: true, text: "Loved “Sure — I can draft it.”", tapback: true)
        message(instinct, minute: 3, fromMe: false, text: "\u{FFFC}Here is the plan.", attachment: "plan.png")
        message(other, minute: 5, fromMe: false, text: "CANARY-other conversation")
        return (instinct, other)
    }

    private func object(_ pass: MessagesPass) throws -> [String: Any] {
        try XCTUnwrap(JSONSerialization.jsonObject(with: pass.json) as? [String: Any])
    }

    // MARK: tests

    func testATapbackAReplyAndAStickerCrossAsIdsAndAFlagNeverAPath() throws {
        let chat = chat("+15550000001")
        let first = message(chat, minute: 0, fromMe: false, text: "Plan the alpha-project launch?")
        let tapback = message(chat, minute: 1, fromMe: true, text: "Reacted 🎉 to “Plan…”", tapback: true)
        exec("UPDATE message SET associated_message_type = 2006, associated_message_guid = ?, associated_message_emoji = ? "
             + "WHERE ROWID = ?", ["p:0/SYNTH-1", "🎉", tapback])
        let reply = message(chat, minute: 2, fromMe: true, text: "Yes, this week.")
        exec("UPDATE message SET thread_originator_guid = 'SYNTH-1' WHERE ROWID = ?", [reply])
        let sticker = message(chat, minute: 3, fromMe: true, text: nil, attachment: "sticker.heic")
        exec("UPDATE attachment SET is_sticker = 1 WHERE ROWID = (SELECT attachment_id FROM message_attachment_join "
             + "WHERE message_id = ?)", [sticker])
        XCTAssertEqual(first, 1)
        let reader = MessagesReader(database: dbURL)
        let conversation = try XCTUnwrap(try reader.conversations().first)
        let pass = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        let rows = try XCTUnwrap(try object(pass)["messages"] as? [[String: Any]])
        XCTAssertEqual(rows[1]["associatedMessageGuid"] as? String, "p:0/SYNTH-1")
        XCTAssertEqual(rows[1]["associatedMessageEmoji"] as? String, "🎉")
        XCTAssertEqual(rows[2]["threadOriginatorGuid"] as? String, "SYNTH-1")
        XCTAssertNil(rows[0]["threadOriginatorGuid"], "an empty column is not sent")
        let attachments = try XCTUnwrap(rows[3]["attachments"] as? [[String: Any]])
        XCTAssertEqual(attachments.first?["isSticker"] as? Bool, true)
        XCTAssertFalse(String(decoding: pass.json, as: UTF8.self).contains("CANARY"), "an attachment's path never crosses")
    }

    func testAGroupCrossesWithParticipantKeysAndNeverAHandle() throws {
        let group = synthetic.group(["+15550000021", "alice@example.com"], name: "")
        message(group, minute: 0, fromMe: true, text: "Who is in for alpha-hall?")
        synthetic.message(group, minute: 1, from: "+15550000021", text: "me")
        synthetic.message(group, minute: 2, from: "alice@example.com", text: "me too")
        let reader = MessagesReader(database: dbURL)
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == group })
        XCTAssertTrue(conversation.isGroup)
        XCTAssertEqual(conversation.members, ["+15550000021", "alice@example.com"], "kept in the app, for Contacts only")
        let keys = conversation.members.map { MessagesReader.memberKey(conversationId: conversation.id, handle: $0) }
        let members = keys.map { MessagesMemberPayload(key: $0, name: "", direct: nil) }
        let pass = try reader.read(conversation, name: "", members: members, since: MessagesCursor())
        let text = String(decoding: pass.json, as: UTF8.self)
        XCTAssertFalse(text.contains("5550000021") || text.contains("alice@example.com"), "a handle never crosses")
        let body = try object(pass)
        let rows = try XCTUnwrap(body["messages"] as? [[String: Any]])
        XCTAssertNil(rows[0]["sender"], "the person's own row names no sender")
        XCTAssertEqual(rows.dropFirst().compactMap { $0["sender"] as? String }, keys)
        let conv = try XCTUnwrap(body["conversation"] as? [String: Any])
        XCTAssertEqual(conv["group"] as? Bool, true)
        XCTAssertEqual((conv["members"] as? [[String: Any]])?.compactMap { $0["key"] as? String }, keys)
        // Stable per chat, different in another chat.
        XCTAssertEqual(MessagesReader.memberKey(conversationId: conversation.id, handle: "+15550000021"), keys[0])
        XCTAssertNotEqual(MessagesReader.memberKey(conversationId: String(repeating: "f", count: 24),
                                                   handle: "+15550000021"), keys[0])
    }

    func testACardIdCrossesBesideTheChatNeverTheHandle() throws {
        let one = chat("+15550000031")
        message(one, minute: 0, fromMe: true, text: "lunch?")
        let group = synthetic.group(["+15550000032"], name: "Crew")
        synthetic.message(group, minute: 1, from: "+15550000032", text: "yes")
        let reader = MessagesReader(database: dbURL)
        let listed = try reader.conversations()
        let direct = try XCTUnwrap(listed.first { $0.chatRowId == one })
        let pass = try reader.read(direct, name: "Robert Example", contact: "CARD-R", since: MessagesCursor())
        let conv = try XCTUnwrap(try object(pass)["conversation"] as? [String: Any])
        XCTAssertEqual(conv["contact"] as? String, "CARD-R")
        let crew = try XCTUnwrap(listed.first { $0.chatRowId == group })
        let key = MessagesReader.memberKey(conversationId: crew.id, handle: "+15550000032")
        let groupPass = try reader.read(crew, name: "Crew",
                                        members: [MessagesMemberPayload(key: key, name: "Alice Example", direct: nil,
                                                                        contact: "CARD-A")],
                                        contact: "IGNORED", since: MessagesCursor())
        let body = try object(groupPass)
        let groupConv = try XCTUnwrap(body["conversation"] as? [String: Any])
        XCTAssertNil(groupConv["contact"], "a group has no single card; its members carry theirs")
        XCTAssertEqual((groupConv["members"] as? [[String: Any]])?.first?["contact"] as? String, "CARD-A")
        let text = String(decoding: pass.json, as: UTF8.self) + String(decoding: groupPass.json, as: UTF8.self)
        XCTAssertFalse(text.contains("5550000031") || text.contains("5550000032"), "a handle never crosses")
    }

    func testACardIsPostedWhenOneHoldsTheHandleClearedWhenNoneOrSeveralAndKeptWhenNotLooked() {
        let one = MessagesContactCard(name: "Robert Example", thumbnail: nil, id: "CARD-R")
        let several = MessagesContactCard(name: "Robert Example", thumbnail: nil, id: nil)
        XCTAssertEqual(MessagesWatcher.postedCard(one, looked: true), "CARD-R")
        XCTAssertEqual(MessagesWatcher.postedCard(several, looked: true), "", "several cards: the backend clears it")
        XCTAssertEqual(MessagesWatcher.postedCard(nil, looked: true), "", "no card: cleared")
        XCTAssertNil(MessagesWatcher.postedCard(nil, looked: false), "Contacts not read: the stored card is kept")
    }

    func testAGroupTitleIsItsNameElseItsMembers() {
        XCTAssertEqual(Copy.Messages.groupTitle([], count: 3), "Group of 4")
        XCTAssertEqual(Copy.Messages.groupTitle(["Alice Example", "Bob Example"], count: 2), "Alice Example, Bob Example")
        XCTAssertEqual(Copy.Messages.groupTitle(["A", "B", "C", "D", "E"], count: 5), "A, B, C and 2 more")
    }

    func testAnOlderDatabaseWithoutTheNewerColumnsStillSyncs() throws {
        let chat = chat("+15550000001")
        message(chat, minute: 0, fromMe: true, text: "Hello there")
        exec("ALTER TABLE message DROP COLUMN associated_message_emoji")
        exec("ALTER TABLE attachment DROP COLUMN is_sticker")
        let reader = MessagesReader(database: dbURL)
        let conversation = try XCTUnwrap(try reader.conversations().first)
        let pass = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        XCTAssertEqual(pass.count, 1)
    }

    func testTheListIsOneToOneChatsWithCountsAndNoWords() throws {
        let (instinct, other) = seed()
        let listed = try MessagesReader(database: dbURL).conversations()
        XCTAssertEqual(Set(listed.filter { !$0.isGroup }.map(\.chatRowId)), [instinct, other])
        XCTAssertTrue(listed.filter(\.isGroup).isEmpty, "a chat nobody wrote in is never listed, a group neither")
        let row = try XCTUnwrap(listed.first { $0.chatRowId == instinct })
        XCTAssertEqual(row.fromMe, 1, "a tapback is not a message")
        XCTAssertEqual(row.fromThem, 2)
        XCTAssertEqual(row.id, MessagesReader.conversationId(chatGuid: "iMessage;-;+15550000001"))
        XCTAssertEqual(row.id.count, 24)
        XCTAssertFalse(row.id.contains("5550000001"))
        XCTAssertNotNil(row.lastActivity)
    }

    func testOnlyTheTickedChatIsReadAndNothingPrivateCrosses() throws {
        let (instinct, _) = seed()
        let reader = MessagesReader(database: dbURL)
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == instinct })
        let pass = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        let text = String(decoding: pass.json, as: UTF8.self)
        XCTAssertFalse(text.contains("CANARY"), "another chat's words or an attachment's path crossed")
        XCTAssertFalse(text.contains("5550000001"), "the handle never leaves the app")
        let body = try object(pass)
        let messages = try XCTUnwrap(body["messages"] as? [[String: Any]])
        XCTAssertEqual(messages.count, 4, "the tapback row crosses — the backend skips it, and counts it")
        let bodyOnly = messages[1]
        XCTAssertNil(bodyOnly["text"])
        let blob = try XCTUnwrap(Data(base64Encoded: try XCTUnwrap(bodyOnly["attributedBody"] as? String)))
        XCTAssertEqual(blob, archived("Sure — I can draft it."))
        let attachments = try XCTUnwrap(messages[3]["attachments"] as? [[String: Any]])
        XCTAssertEqual(attachments.first?["name"] as? String, "plan.png")
        XCTAssertEqual(attachments.first?["mimeType"] as? String, "image/png")
        let conv = try XCTUnwrap(body["conversation"] as? [String: Any])
        XCTAssertEqual(conv["id"] as? String, conversation.id)
        XCTAssertEqual(conv["name"] as? String, "Instinct")
        XCTAssertEqual(conv["fromThem"] as? Int, 2)
        XCTAssertEqual(pass.cursor.rowid, messages.compactMap { ($0["rowid"] as? NSNumber)?.int64Value }.max())
    }

    func testTheCursorReadsOnlyNewRowsThenEditsAndUnsends() throws {
        let (instinct, _) = seed()
        let reader = MessagesReader(database: dbURL)
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == instinct })
        let first = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        XCTAssertEqual(try reader.read(conversation, name: "Instinct", since: first.cursor).count, 0)
        let added = message(instinct, minute: 10, fromMe: true, text: "One more thing.")
        let second = try reader.read(conversation, name: "Instinct", since: first.cursor)
        XCTAssertEqual(second.count, 1)
        XCTAssertEqual(second.cursor.rowid, added)
        // An edit keeps its old ROWID: the change watermark finds it.
        exec("UPDATE message SET text = 'Plan the launch, please.', date_edited = ? WHERE ROWID = 1", [Int64(900_000_000_000_000_000)])
        let edited = try reader.read(conversation, name: "Instinct", since: second.cursor)
        XCTAssertEqual(edited.count, 1)
        XCTAssertEqual(try object(edited)["messages"].flatMap { ($0 as? [[String: Any]])?.first?["rowid"] as? NSNumber }?.int64Value, 1)
        XCTAssertEqual(edited.cursor.edits[1], 900_000_000_000_000_000)
        XCTAssertEqual(try reader.read(conversation, name: "Instinct", since: edited.cursor).count, 0)
    }

    func testATickedChatIsFoundByItsOwnIdWhateverItsRank() throws {
        let (instinct, _) = seed()
        for i in 0..<249 { message(chat(String(format: "+1555200%04d", i)), minute: 100 + i, fromMe: true, text: "x") }
        let reader = MessagesReader(database: dbURL)
        let id = MessagesReader.conversationId(chatGuid: "iMessage;-;+15550000001")
        XCTAssertEqual(try reader.conversations().count, 200)
        XCTAssertFalse(try reader.conversations().contains { $0.id == id })
        let found = try reader.conversations(ids: [id, "not-a-chat"])
        XCTAssertEqual(found.map(\.chatRowId), [instinct])
        XCTAssertEqual(found.first?.fromThem, 2)
        XCTAssertTrue(try reader.conversations(ids: [MessagesReader.conversationId(chatGuid: "iMessage;+;+15550000009")])
            .isEmpty, "a group chat is never read, ticked or not")
        XCTAssertTrue(try reader.conversations(ids: []).isEmpty)
    }

    /// An edit made on the phone that reaches this Mac late carries an EARLIER edit time than one already seen. A single
    /// newest-edit watermark would skip it; the per-row record over the window finds it.
    func testALateSyncedEditWithAnEarlierEditTimeIsStillRead() throws {
        let (instinct, _) = seed()
        let minute: Int64 = 60 * 1_000_000_000
        let base: Int64 = 800_000_000_000_000_000   // SyntheticChatDB's minute 0
        var reader = MessagesReader(database: dbURL)
        reader.now = { Date(timeIntervalSinceReferenceDate: 800_000_000 + 3600) }
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == instinct })
        let first = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        XCTAssertTrue(first.cursor.edits.isEmpty)
        // An edit at minute 30 arrives first.
        exec("UPDATE message SET text = 'Sure, I will draft it.', date_edited = ? WHERE ROWID = 2", [base + 30 * minute])
        let second = try reader.read(conversation, name: "Instinct", since: first.cursor)
        XCTAssertEqual(try rowids(second), [2])
        // An edit made at minute 10 reaches the Mac only now: earlier than the one already seen.
        exec("UPDATE message SET text = 'Plan the launch, please.', date_edited = ? WHERE ROWID = 1", [base + 10 * minute])
        let late = try reader.read(conversation, name: "Instinct", since: second.cursor)
        XCTAssertEqual(try rowids(late), [1], "the late edit is read, the already-posted one is not re-sent")
        // A late unsend the same way, then nothing more.
        exec("UPDATE message SET text = NULL, date_retracted = ? WHERE ROWID = 4", [base + 5 * minute])
        let unsent = try reader.read(conversation, name: "Instinct", since: late.cursor)
        XCTAssertEqual(try rowids(unsent), [4])
        XCTAssertEqual(try reader.read(conversation, name: "Instinct", since: unsent.cursor).count, 0)
        XCTAssertEqual(unsent.cursor.edits, [1: base + 10 * minute, 2: base + 30 * minute, 4: base + 5 * minute])
        // Bounded: a month on, those edits have left the window and the record forgets them; nothing is re-sent.
        reader.now = { Date(timeIntervalSinceReferenceDate: 800_000_000 + 31 * 86_400) }
        let later = try reader.read(conversation, name: "Instinct", since: unsent.cursor)
        XCTAssertEqual(later.count, 0)
        XCTAssertTrue(later.cursor.edits.isEmpty)
    }

    func testAChangedRowPastTheBatchLimitWaitsForTheNextBatch() throws {
        let (instinct, _) = seed()
        let base: Int64 = 800_000_000_000_000_000
        var reader = MessagesReader(database: dbURL)
        reader.now = { Date(timeIntervalSinceReferenceDate: 800_000_000 + 3600) }
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == instinct })
        let first = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        exec("UPDATE message SET date_edited = ? WHERE ROWID IN (1, 2, 4)", [base + 1_000])
        reader.batchLimit = 2
        let a = try reader.read(conversation, name: "Instinct", since: first.cursor)
        XCTAssertEqual(try rowids(a), [1, 2])
        XCTAssertTrue(a.hasMore)
        let b = try reader.read(conversation, name: "Instinct", since: a.cursor)
        XCTAssertEqual(try rowids(b), [4])
        XCTAssertEqual(try reader.read(conversation, name: "Instinct", since: b.cursor).count, 0)
    }

    func testACursorSavedBeforePerRowEditsStillDecodes() throws {
        let old = Data(#"{"rowid": 7, "changed": 900000000000000000}"#.utf8)
        XCTAssertEqual(try JSONDecoder().decode(MessagesCursor.self, from: old), MessagesCursor(rowid: 7))
        let now = MessagesCursor(rowid: 9, edits: [3: 42])
        XCTAssertEqual(try JSONDecoder().decode(MessagesCursor.self, from: JSONEncoder().encode(now)), now)
    }

    private func rowids(_ pass: MessagesPass) throws -> [Int64] {
        try XCTUnwrap(try object(pass)["messages"] as? [[String: Any]]).compactMap { ($0["rowid"] as? NSNumber)?.int64Value }
    }

    func testABatchLimitSaysThereIsMore() throws {
        let (instinct, _) = seed()
        var reader = MessagesReader(database: dbURL)
        reader.batchLimit = 2
        let conversation = try XCTUnwrap(try reader.conversations().first { $0.chatRowId == instinct })
        let pass = try reader.read(conversation, name: "Instinct", since: MessagesCursor())
        XCTAssertEqual(pass.count, 2)
        XCTAssertTrue(pass.hasMore)
        let rest = try reader.read(conversation, name: "Instinct", since: pass.cursor)
        XCTAssertEqual(rest.count, 2)
        // A full batch cannot know it was the last; the next read says so by finding nothing.
        XCTAssertEqual(try reader.read(conversation, name: "Instinct", since: rest.cursor).count, 0)
    }

    func testARefusedReadIsTheFullDiskAccessFixAndAnAbsentOneIsMissing() throws {
        _ = seed()
        try FileManager.default.setAttributes([.posixPermissions: 0o000], ofItemAtPath: dbURL.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: dbURL.path) }
        XCTAssertThrowsError(try MessagesReader(database: dbURL).conversations()) { error in
            guard case .notReadable(.messagesDatabase, _)? = error as? BrowserFileError else {
                return XCTFail("expected the Full Disk Access fix, got \(error)")
            }
        }
        let gone = dir.appendingPathComponent("nothing-here.db")
        XCTAssertThrowsError(try MessagesReader(database: gone).conversations()) { error in
            guard case .missing(.messagesDatabase, _)? = error as? BrowserFileError else {
                return XCTFail("expected missing, got \(error)")
            }
        }
    }
}
