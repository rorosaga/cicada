import Foundation
import Observation
import CicadaUI

/// Ruling 47a, G179 (2026-10-28) — Telegram's row: the person connects their own account — by default a QR they scan
/// in Telegram on their phone, like linking a desktop (owner 2026-10-29); number → code as the fallback; a two-step
/// password either way — ticks one-to-one chats — each only after confirming the other person agreed (the 47a amendment, owner
/// 2026-10-28) — and can end the session with one click. The BACKEND holds the client and the session
/// (`api/services/telegram_account.py`); the app only shows the steps and the tick list, so nothing here reads a file
/// or opens a socket to Telegram. The connect step shows the backend's consent sentence word for word.
@MainActor
@Observable
final class TelegramChats: ChatFollowSource {
    nonisolated static let channel = "telegram-chats"
    nonisolated static let source = "telegram"

    private(set) var status = TelegramStatusAnswer()
    private(set) var chats: [TelegramChatRow] = []
    private(set) var tickedIds: Set<String> = []
    private(set) var historyIds: Set<String> = []
    private(set) var listing = false
    private(set) var busy = false
    private(set) var error: String?

    @ObservationIgnored private let api: any ChatSourcesAPI

    init(api: any ChatSourcesAPI = APIClient.shared) { self.api = api }

    var connected: Bool { status.state == "connected" }
    var showsQR: Bool { status.state == "qr" && status.qrUrl != nil }
    var asksCode: Bool { status.state == "code_sent" }
    /// The code field's cells: the length Telegram reported for the code it sent, else five (its usual login code).
    var codeLength: Int {
        guard let n = status.codeLength, (3...8).contains(n) else { return OneTimeCodeField.defaultLength }
        return n
    }
    var asksPassword: Bool { status.state == "password" }

    func refresh() async {
        if let answer = try? await api.telegramStatus() { status = answer }
        if let ticks = try? await api.fetchChatTicks(source: Self.source) {
            tickedIds = ticks.tickedIds
            ChatMediaCache.keepOnly(.telegram, ticked: ticks.tickedIds)   // chat images (2026-11-04)
            historyIds = Set(ticks.conversations.filter(\.history).map(\.id))
        }
    }

    func bankChanged() async { await refresh() }

    // MARK: Following a chat (G251)

    /// The one-to-one chats with a person — never a group, Saved Messages or a bot — for the follow's own match. The
    /// backend reads Telegram itself, so only the list and its names come through here.
    func followCandidates() async throws -> [ChatFollowCandidate] {
        await refresh()
        guard connected else { throw ChatFollowUnavailable(words: Copy.ChatFollow.telegramNotConnected) }
        guard let answer = try? await api.telegramChats() else {
            throw ChatFollowUnavailable(words: Copy.ChatFollow.cannotRead(Copy.Chats.telegramTitle))
        }
        return answer.chats.map { row in
            ChatFollowCandidate(id: row.id, name: row.own ? "" : row.name, shown: row.shownName,
                                isGroup: row.group || row.bot == true,   // a bot is nobody's chat partner: kept out like a group
                                isSelf: row.own,
                                lastActivity: ChatFollowText.date(row.last))
        }
    }

    func isTicked(_ chatId: String) -> Bool { tickedIds.contains(chatId) }

    /// Telegram's own small photo for the chat, fetched by the backend that holds the session (never a message).
    func followPicture(chatId: String) async -> Data? { try? await api.telegramChatPhoto(id: chatId) }

    /// The backend ticked the chat and reads its two weeks itself: nothing to read here, only the ticks to show.
    func beginFollow(chatId: String, readsFrom: Date, tickedBefore: Bool) async { await refresh() }

    func ticksChanged() async { await refresh() }

    /// The person moved to another way in (QR or phone): the last way's refusal no longer applies.
    func clearError() { error = nil }

    private func step(_ body: () async throws -> TelegramStatusAnswer) async {
        busy = true
        defer { busy = false }
        do {
            status = try await body()
            error = status.error
        } catch {
            self.error = Self.message(error)
        }
    }

    /// Whether the sheet that asked for a sign-in is still open: a QR answered after it closed is stopped at once.
    @ObservationIgnored private var signInWanted = false

    /// The default connect: the backend asks Telegram for a sign-in QR and answers with the link to draw.
    func startQR() async {
        signInWanted = true
        await step { try await api.telegramQR() }
        if !signInWanted { await abandonSignIn() }
    }

    /// The sheet closed: a sign-in half done — a QR on screen, one still being asked for, a code or a two-step
    /// password waiting — is stopped at the backend, which closes its unsigned client (no log-out: nothing was signed
    /// in). A connected session is never touched.
    func abandonSignIn() async {
        signInWanted = false
        guard ["qr", "code_sent", "password"].contains(status.state) else { return }
        await step { try await api.telegramDisconnect() }
    }

    /// While a QR is on screen: the backend swaps in a fresh one as Telegram expires it, and moves to `connected`
    /// (or `password`) the moment the phone accepts it. chats-ux-v2 (owner 2026-10-29: "it took a bit to change status
    /// to connected") — the step asks the backend to answer when the status moves (`since` its `version`, ≤ 20 s per
    /// ask), so a scan shows at once; an older backend with no `version` is read once a second, as before.
    func followQR(every interval: Duration = .seconds(1)) async {
        while status.state == "qr", !Task.isCancelled {
            let answer: TelegramStatusAnswer?
            if let held = status.version {
                answer = try? await api.telegramStatus(since: held, wait: 20)
                if answer == nil { try? await Task.sleep(for: interval) }   // the backend down: never a hot loop
            } else {
                try? await Task.sleep(for: interval)
                answer = Task.isCancelled ? nil : try? await api.telegramStatus()
            }
            guard !Task.isCancelled, let answer else { continue }
            status = answer
            error = answer.error
        }
    }

    /// chats-ux-v2 — the listed chats' profile photos (Telegram's own small JPEG), read when a row shows; picker display
    /// only (a ticked chat's becomes its page's picture on the backend). Missing = a monogram.
    private(set) var photos: [String: Data] = [:]
    @ObservationIgnored private var askedPhotos: Set<String> = []

    func loadPhoto(_ chat: TelegramChatRow) async {
        guard connected, askedPhotos.insert(chat.id).inserted else { return }
        if let data = try? await api.telegramChatPhoto(id: chat.id) { photos[chat.id] = data }
    }

    /// Every sign-in step refuses while one is in flight: one ⏎ can reach both a field's submit and the sheet's
    /// default button, and two sends would ask Telegram for two codes. `busy` is set before the first await, on the
    /// main actor, so the second caller sees it (the call into `step` may itself suspend).
    func connect(phone: String) async {
        guard !busy else { return }
        busy = true   // before any await: a second caller in the same turn sees it
        signInWanted = true
        await step { try await api.telegramConnect(phone: phone) }
        if !signInWanted { await abandonSignIn() }
    }
    func submit(code: String) async {
        guard !busy else { return }
        busy = true
        await step { try await api.telegramCode(code) }
    }
    func submit(password: String) async {
        guard !busy else { return }
        busy = true
        await step { try await api.telegramPassword(password) }
    }

    func disconnect() async {
        await step { try await api.telegramDisconnect() }
        chats = []
        photos = [:]
        askedPhotos = []
    }

    func loadChats() async {
        guard connected else { return }
        listing = true
        defer { listing = false }
        do {
            chats = try await api.telegramChats().chats
            tickedIds = Set(chats.filter(\.ticked).map(\.id)).union(tickedIds.subtracting(chats.map(\.id)))
            historyIds = Set(chats.filter(\.history).map(\.id))
        } catch {
            self.error = Self.message(error)
        }
    }

    /// A tick is live from now and carries the person's confirmation that the other person agreed (ruling 47a
    /// amendment: the panel asks first); unticking withdraws it. The backend reads it from its own Telegram client.
    func setTicked(_ chat: TelegramChatRow, _ on: Bool, consent: Bool) async {
        do {
            let answer = try await api.telegramTick(id: chat.id, name: chat.name, ticked: on, consent: on && consent)
            tickedIds = answer.tickedIds
            // Chat images (2026-11-04): the photos opened large here go with the tick (the backend drops its own).
            if !on { ChatMediaStore.shared.forget(ChatMediaSource(channel: .telegram, chat: chat.id)) }
        } catch {
            self.error = Self.message(error)
        }
    }

    /// The per-chat confirmation, in plain words, with the chat's name in it.
    func consentAsk(for chat: TelegramChatRow) -> String {
        status.consentAsk.replacingOccurrences(of: "{name}", with: chat.name.isEmpty ? Copy.Chats.theOtherPerson : chat.name)
    }

    /// The person's ask: the chat's history, read by the backend in the background back to its first message.
    func readHistory(_ chat: TelegramChatRow) async {
        do {
            let answer = try await api.updateChat(source: Self.source, id: chat.id, name: chat.name, group: chat.group,
                                                  ticked: nil, history: true)
            historyIds = Set(answer.conversations.filter(\.history).map(\.id))
        } catch {
            self.error = Self.message(error)
        }
    }

    /// A refusal's sentence is the backend's own (`detail`), else a plain line.
    static func message(_ error: Error) -> String { Copy.Chats.failure(error) }
}
