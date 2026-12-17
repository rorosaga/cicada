import Foundation
import CicadaUI

/// G155 — what the app sends `POST /sources/apple-mail/screen` and `/sync`. The app reads Mail through its own AppleScript
/// (the `~/Library` rail: never a file under `~/Library/Mail`); the backend decides what is worth remembering
/// (`mail_importance`, no model), strips the quoted text and stages one episode per thread. Only the account's own id,
/// name and addresses leave with a message; no password, no attachment.

/// One Mail account on this Mac, as Mail names it.
struct MailAccountInfo: Equatable, Hashable, Sendable, Identifiable {
    let id: String
    let name: String
    /// The addresses it receives at: what makes a message "his own" on the backend.
    let addresses: [String]
    /// Every mailbox's path (`Inbox`, `Archive/2026`), as Mail lists them.
    var mailboxes: [String] = []
}

struct MailWireAccount: Encodable, Equatable, Sendable {
    let id: String
    let name: String
    let addresses: [String]
}

/// Which mailboxes are read, by what they are called: the inbox, the sent mail, and an archive. Junk, trash, drafts and
/// every other folder are left alone.
enum MailboxKind: String, Equatable, Sendable {
    case inbox, sent, other
    /// Gmail's own `[Gmail]/Important` folder: never posted, only read for which messages Gmail marked important.
    case important
}

struct MailWireMessage: Encodable, Equatable, Sendable {
    let key: String
    let account: String
    let mailboxKind: String
    let messageId: String
    let inReplyTo: String
    let references: String
    let sender: String
    let to: [String]
    let cc: [String]
    let subject: String
    let date: String
    let junk: Bool
    let flagged: Bool
    let headers: [String: String]
    var body: String?
    /// Gmail's `[Gmail]/Important` holds this message: the backend reads it as `IMPORTANT`.
    var important = false
}

struct MailRequest: Encodable, Equatable, Sendable {
    let accounts: [MailWireAccount]
    let messages: [MailWireMessage]
}

/// The headers pass's answer; lenient, so a backend one field ahead or behind never fails the read.
struct MailScreenResult: Decodable, Equatable, Sendable {
    var keep: [String] = []
    var already: [String] = []
    var skipped: [String: Int] = [:]
    var seen = 0

    init(keep: [String] = [], already: [String] = [], skipped: [String: Int] = [:], seen: Int = 0) {
        self.keep = keep; self.already = already; self.skipped = skipped; self.seen = seen
    }

    enum CodingKeys: String, CodingKey { case keep, already, skipped, seen }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        keep = c.lenient(.keep, [String]())
        already = c.lenient(.already, [String]())
        skipped = c.lenient(.skipped, [String: Int]())
        seen = c.lenient(.seen, 0)
    }
}

struct MailSyncResult: Decodable, Equatable, Sendable {
    var threads = 0
    var created = 0
    var updated = 0
    var unchanged = 0
    var empty = 0

    init(threads: Int = 0, created: Int = 0, updated: Int = 0, unchanged: Int = 0, empty: Int = 0) {
        self.threads = threads; self.created = created; self.updated = updated
        self.unchanged = unchanged; self.empty = empty
    }

    enum CodingKeys: String, CodingKey { case threads, created, updated, unchanged, empty }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        threads = c.lenient(.threads, 0)
        created = c.lenient(.created, 0)
        updated = c.lenient(.updated, 0)
        unchanged = c.lenient(.unchanged, 0)
        empty = c.lenient(.empty, 0)
    }
}

protocol MailSyncAPI: Sendable {
    func screenMail(_ request: MailRequest) async throws -> MailScreenResult
    func syncMail(_ request: MailRequest) async throws -> MailSyncResult
}

/// One message's headers as the script read them, before they are shaped for the wire.
struct MailHeaderRecord: Equatable, Sendable {
    let mailId: String
    let sender: String
    let subject: String
    /// Mail's `date received` as a locale-free local ISO time (`yyyy-MM-dd'T'HH:mm:ss`).
    let localISO: String
    let junk: Bool
    let flagged: Bool
    let allHeaders: String
}

/// What one mailbox read gave: the records, or "too many" (the window is narrowed and read again).
struct MailHeadersRead: Equatable, Sendable {
    var records: [MailHeaderRecord] = []
    var total = 0
    var over = false
    /// The ids changed while the lists were read: nothing is trusted, the read is tried again later.
    var changed = false
}

enum MailReadError: LocalizedError, Equatable {
    case notAllowed
    case timedOut
    case failed

    var errorDescription: String? {
        switch self {
        case .notAllowed: Copy.mailDenied
        case .timedOut: Copy.mailTimedOut
        case .failed: Copy.mailFailed
        }
    }
}

/// The seam over Mail's AppleScript, so a test never raises the Automation prompt (`AppleNotesReader.Runner`'s precedent).
protocol MailStore: Sendable {
    func accounts() async throws -> [MailAccountInfo]
    func headers(account: MailAccountInfo, mailbox: String, secondsBack: Int, cap: Int) async throws -> MailHeadersRead
    /// The words of some messages of one mailbox, by Mail's own id.
    func bodies(account: MailAccountInfo, mailbox: String, ids: [String]) async throws -> [String: String]
}
