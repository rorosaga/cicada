import Foundation
import CicadaUI

/// G179 (2026-10-28) — the backend's view of a WhatsApp or Telegram chat: the person's tick, and whether they asked
/// for its history. Lenient — a backend a field ahead or behind never fails the list.
struct ChatTickState: Decodable, Equatable, Sendable {
    var id: String
    var ticked = false
    var group = false
    var history = false
    /// The first moment the backend keeps this chat's messages from (ISO 8601); nil from an older backend.
    var readsFrom: String?

    enum CodingKeys: String, CodingKey { case id, ticked, group, history, readsFrom }

    init(id: String, ticked: Bool = false, group: Bool = false, history: Bool = false, readsFrom: String? = nil) {
        self.id = id
        self.readsFrom = readsFrom
        self.ticked = ticked
        self.group = group
        self.history = history
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        ticked = (try? c.decodeIfPresent(Bool.self, forKey: .ticked)) ?? false
        group = (try? c.decodeIfPresent(Bool.self, forKey: .group)) ?? false
        history = (try? c.decodeIfPresent(Bool.self, forKey: .history)) ?? false
        readsFrom = (try? c.decodeIfPresent(String.self, forKey: .readsFrom)) ?? nil
    }
}

/// 21 Dec 2026 — what the last pass did with one ticked chat, so a chat that sends nothing says why on its own row
/// (`ChatReadText`) instead of looking synced. In memory only.
enum ChatRead: Equatable, Sendable {
    /// Read to the end; `newest` is the newest message the app's own store holds for it.
    case read(newest: Date?)
    /// The chat could not be read or sent, in words.
    case failed(String)
    /// The app's store on this Mac holds no chat under the ticked id.
    case notFound
}

/// 2026-11-03 (live) — what a chat reader on this Mac (WhatsApp, Messages) is up to date *with*: when its last pass
/// finished reading every ticked chat, and the newest message among them as the app's own store lists it. The backend's
/// `last_sync` moves only when a pass posts rows, so a quiet chat read as a stopped reader: the owner's WhatsApp row
/// said "synced" four days back while the reader was checking on every WhatsApp write and its one ticked chat had
/// simply had nothing new since. The page says both instead (`SourcePageStatus.checked`, DR-58: relative words are
/// computed when read). In memory only, per memory: a bank switch clears it until that memory's own first pass.
struct ChatCheck: Equatable, Sendable {
    /// When the last successful pass finished.
    let at: Date
    /// The newest message in the ticked chats on this Mac; nil when the store lists none.
    let newest: Date?
}

/// 2026-11-03 (owner's WhatsApp picker: "29 Oct 9026" and "3 Nov 8026" beside a true "3 Nov") — a chat's last
/// activity as the apps show it. WhatsApp's session row keeps `ZLASTMESSAGEDATE` as the list's sort key, and some chats
/// carry a value thousands of years ahead (day and month kept); the newest message's own date is the true one. One
/// rule for every chat source's list: a date more than a day ahead of now is not a last activity (no clock skew
/// explains it), so it is never shown — the class, wherever a reader or a backend hands one over.
enum ChatDates {
    /// The most a Mac's clock or a time zone puts a real message ahead of now.
    static let futureSlack: TimeInterval = 86_400

    static func plausible(_ date: Date?, now: Date) -> Date? {
        guard let date, date.timeIntervalSince(now) <= futureSlack else { return nil }
        return date
    }

    /// WhatsApp: both values are Core Data seconds since 2001-01-01; the newest message wins, the session's value
    /// stands in only when no message is listed, and either is dropped when it lies in the future.
    static func whatsAppLastActivity(session: Double?, newest: Double?, now: Date) -> Date? {
        if let newest, let date = plausible(Date(timeIntervalSinceReferenceDate: newest), now: now) { return date }
        return plausible(session.map { Date(timeIntervalSinceReferenceDate: $0) }, now: now)
    }
}

struct ChatTickAnswer: Decodable, Equatable, Sendable {
    var conversations: [ChatTickState] = []
    var tickedIds: Set<String> { Set(conversations.filter(\.ticked).map(\.id)) }
}

struct ChatSyncAnswer: Decodable, Equatable, Sendable {
    var created = 0
    var updated = 0
    var kept = 0

    enum CodingKeys: String, CodingKey { case created, updated, kept }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        created = (try? c.decodeIfPresent(Int.self, forKey: .created)) ?? 0
        updated = (try? c.decodeIfPresent(Int.self, forKey: .updated)) ?? 0
        kept = (try? c.decodeIfPresent(Int.self, forKey: .kept)) ?? 0
    }
}

/// `GET /sources/telegram/status` — whether Telegram is connected (ruling 47a), and the consent sentence the connect
/// step shows word for word.
struct TelegramStatusAnswer: Decodable, Equatable, Sendable {
    var state = "off"
    var consent = ""
    /// What the person confirms per chat before it is read (ruling 47a amendment); `{name}` is the chat's name.
    var consentAsk = ""
    var credentials: String?
    var error: String?
    var listening = false
    /// While `state == "qr"`: the `tg://login` link the panel draws as a QR (owner 2026-10-29) — shown, never kept.
    var qrUrl: String?
    /// While `state == "code_sent"`: how many digits the code Telegram sent has (`sent.type.length`); nil = unknown.
    var codeLength: Int?
    /// chats-ux-v2 — changes whenever the status does; passed back as `since` to wait for the next change (nil from an
    /// older backend, which the QR step then reads once a second).
    var version: String?

    enum CodingKeys: String, CodingKey {
        case state, consent, consentAsk, credentials, error, listening, qrUrl, codeLength, version
    }

    init(state: String = "off", consent: String = "", credentials: String? = nil, error: String? = nil,
         qrUrl: String? = nil) {
        self.state = state
        self.consent = consent
        self.credentials = credentials
        self.error = error
        self.qrUrl = qrUrl
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        state = (try? c.decodeIfPresent(String.self, forKey: .state)) ?? "off"
        consent = (try? c.decodeIfPresent(String.self, forKey: .consent)) ?? ""
        consentAsk = (try? c.decodeIfPresent(String.self, forKey: .consentAsk)) ?? ""
        credentials = try? c.decodeIfPresent(String.self, forKey: .credentials)
        error = try? c.decodeIfPresent(String.self, forKey: .error)
        listening = (try? c.decodeIfPresent(Bool.self, forKey: .listening)) ?? false
        qrUrl = try? c.decodeIfPresent(String.self, forKey: .qrUrl)
        codeLength = try? c.decodeIfPresent(Int.self, forKey: .codeLength)
        version = try? c.decodeIfPresent(String.self, forKey: .version)
    }
}

/// One Telegram chat as the tick list shows it — names only; the backend never keeps an unticked one.
struct TelegramChatRow: Decodable, Equatable, Identifiable, Sendable {
    var id: String
    var name = ""
    var group = false
    var bot: Bool?
    var last: String?
    var ticked = false
    var history = false
    /// When the person confirmed the other person agreed (ruling 47a amendment).
    var consentedAt: String?
    /// Saved Messages, the person's chat with themselves: ticked with no consent question — there is no other person
    /// (ruling 47a amendment 2026-10-29; the backend decides it from Telegram's own dialog).
    var own = false

    enum CodingKeys: String, CodingKey { case id, name, group, bot, last, ticked, history, consentedAt, own }

    init(id: String, name: String = "", group: Bool = false, ticked: Bool = false, history: Bool = false,
         own: Bool = false) {
        self.id = id
        self.name = name
        self.group = group
        self.ticked = ticked
        self.history = history
        self.own = own
    }

    /// The name the picker shows: Saved Messages is named for what it is.
    var shownName: String { own ? Copy.Chats.selfChat : (name.isEmpty ? Copy.Chats.unnamed : name) }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        name = (try? c.decodeIfPresent(String.self, forKey: .name)) ?? ""
        group = (try? c.decodeIfPresent(Bool.self, forKey: .group)) ?? false
        bot = try? c.decodeIfPresent(Bool.self, forKey: .bot)
        last = try? c.decodeIfPresent(String.self, forKey: .last)
        ticked = (try? c.decodeIfPresent(Bool.self, forKey: .ticked)) ?? false
        history = (try? c.decodeIfPresent(Bool.self, forKey: .history)) ?? false
        consentedAt = try? c.decodeIfPresent(String.self, forKey: .consentedAt)
        own = (try? c.decodeIfPresent(Bool.self, forKey: .own)) ?? false
    }
}

struct TelegramChatsAnswer: Decodable, Equatable, Sendable {
    var chats: [TelegramChatRow] = []
}

/// The routes behind WhatsApp's and Telegram's rows. `source` is `whatsapp` or `telegram`.
protocol ChatSourcesAPI: Sendable {
    func fetchChatTicks(source: String) async throws -> ChatTickAnswer
    func describeChats(source: String, ids: [(id: String, group: Bool)]) async throws -> ChatTickAnswer
    func updateChat(source: String, id: String, name: String?, group: Bool?, ticked: Bool?, history: Bool?) async throws
        -> ChatTickAnswer
    func postWhatsApp(_ json: Data) async throws -> ChatSyncAnswer
    func telegramStatus() async throws -> TelegramStatusAnswer
    func telegramQR() async throws -> TelegramStatusAnswer
    func telegramConnect(phone: String) async throws -> TelegramStatusAnswer
    func telegramCode(_ code: String) async throws -> TelegramStatusAnswer
    func telegramPassword(_ password: String) async throws -> TelegramStatusAnswer
    func telegramDisconnect() async throws -> TelegramStatusAnswer
    func telegramChats() async throws -> TelegramChatsAnswer
    /// Tick a one-to-one Telegram chat with the person's confirmation that the other person agreed, or untick it
    /// (which withdraws that confirmation) — ruling 47a amendment.
    func telegramTick(id: String, name: String, ticked: Bool, consent: Bool) async throws -> ChatTickAnswer
    /// chats-ux-v2 — the status as soon as it moves past `since` (or after `wait` seconds): the QR step's way to see a
    /// scan land at once.
    func telegramStatus(since: String, wait: Int) async throws -> TelegramStatusAnswer
    /// chats-ux-v2 — a listed Telegram chat's small profile photo (JPEG), nil when it has none.
    func telegramChatPhoto(id: String) async throws -> Data?
    /// chats-ux-v2 — ticked WhatsApp chats' pictures, into the one chat-photo store (`PUT /sources/messages/photos`).
    func putChatPhotos(_ photos: [MessagesPhotoPayload]) async throws
}

extension ChatSourcesAPI {
    func telegramStatus(since: String, wait: Int) async throws -> TelegramStatusAnswer { try await telegramStatus() }
    func telegramChatPhoto(id: String) async throws -> Data? { nil }
    func putChatPhotos(_ photos: [MessagesPhotoPayload]) async throws {}
}

extension APIClient: ChatSourcesAPI {
    func putChatPhotos(_ photos: [MessagesPhotoPayload]) async throws { _ = try await putMessagesPhotos(photos) }
}

/// chats-ux-v2 (owner 2026-10-29: "why I can't search my chats like I can inside WhatsApp and Telegram") — the chat
/// pickers' one search: a name fragment, case and accents ignored, or digits matched against a number the app holds
/// (never sent anywhere). The list keeps its own order — most recent first, as the apps list them.
enum ChatSearch {
    static func filter<T>(_ items: [T], query: String, name: (T) -> String, digits: (T) -> String = { _ in "" }) -> [T] {
        let words = query.split(whereSeparator: \.isWhitespace).map(String.init)
        guard !words.isEmpty else { return items }
        let typedDigits = query.filter(\.isNumber)
        return items.filter { item in
            let folded = fold(name(item))
            if words.allSatisfy({ folded.contains(fold($0)) }) { return true }
            return typedDigits.count >= 3 && typedDigits.count == query.filter({ !$0.isWhitespace && $0 != "+" && $0 != "-" }).count
                && digits(item).contains(typedDigits)
        }
    }

    static func fold(_ text: String) -> String {
        text.folding(options: [.caseInsensitive, .diacriticInsensitive, .widthInsensitive], locale: nil)
    }
}
