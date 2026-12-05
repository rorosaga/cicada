import AppKit
import Foundation
import Observation
import CicadaUI

/// G155 — Apple Mail, read by the APP through Mail's own AppleScript and posted to the backend, which keeps what is worth
/// remembering (`mail_importance`, no model) as one episode per thread. `RemindersReader`'s rules: never read before the
/// person clicks Connect (the one Automation prompt) and ticks an account — none is ticked for them; then on launch, after
/// a bank switch, every two hours while Mail is already open (a read would launch Mail otherwise), and on Refresh.
/// Disconnect stops all of it and deletes nothing.
///
/// A read is bounded: the first looks back 14 days, a later one starts where the last began; a mailbox with more than
/// `cap` messages in the window is read again over half the window (down to a day), so Mail's slow `whose` over a big
/// mailbox is never asked for thousands at once. Headers go first; the backend says which messages to read the words of.
///
/// The Disconnect race (`RemindersReader`'s): a read in flight when Disconnect lands never posts and never turns the row
/// back on; every await re-checks a generation Disconnect bumps.
@MainActor
@Observable
final class MailReader {
    enum Status: Equatable {
        case off, denied
        /// Connected, but no account is ticked: nothing is read.
        case noAccounts
        /// Connected with an account ticked, between reads (a launch while Mail is closed).
        case idle
        /// Connected, but Mail has no account: the person adds one in System Settings → Internet Accounts.
        case noneOnMac
        case syncing
        case synced(at: Date, threads: Int)
        case failed(String)
    }

    nonisolated static let channel = "apple-mail"
    nonisolated static let enabledKey = "cicada.mail.enabled"
    nonisolated static let accountsKey = "cicada.mail.accounts"
    /// Every account the reader has ever listed: a new one is ticked once, and a tick the person took off stays off.
    nonisolated static let seenKey = "cicada.mail.seen"
    nonisolated static let sinceKeyPrefix = "cicada.mail.since."
    nonisolated static let mailBundleId = "com.apple.mail"

    /// The app's one reader (the Sources rows, Refresh and the catalogue share it); tests make their own.
    static let shared = MailReader()

    private(set) var status: Status = .off
    /// Every account on this Mac, for the picker — read only after Connect.
    private(set) var available: [MailAccountInfo] = []
    private(set) var ticked: Set<String>
    private(set) var enabled: Bool

    var isEnabled: Bool { enabled }
    /// On for the catalogue: connected and at least one account ticked — otherwise nothing will arrive.
    var isOn: Bool { enabled && !ticked.isEmpty && status != .denied }

    /// A mailbox's most messages in one read before the window narrows.
    nonisolated static let cap = 250
    nonisolated static let screenChunk = 500
    nonisolated static let syncChunk = 60
    nonisolated static let bodyChunk = 40

    @ObservationIgnored private let store: MailStore
    @ObservationIgnored private let api: MailSyncAPI
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let now: () -> Date
    @ObservationIgnored private let period: Duration
    @ObservationIgnored private let mailRunning: () -> Bool
    @ObservationIgnored private let timeZone: TimeZone
    @ObservationIgnored private var periodic: Task<Void, Never>?
    @ObservationIgnored private var inFlight = false
    @ObservationIgnored private var again = false
    /// Bumped by Disconnect: a read that began under an older generation never posts or sets a status.
    @ObservationIgnored private var generation = 0

    init(store: MailStore = AppleScriptMailStore(), api: MailSyncAPI = APIClient.shared,
         defaults: UserDefaults = .standard, now: @escaping () -> Date = Date.init,
         period: Duration = .seconds(2 * 60 * 60), timeZone: TimeZone = .current,
         mailRunning: @escaping () -> Bool = MailReader.isMailRunning) {
        self.store = store; self.api = api; self.defaults = defaults; self.now = now
        self.period = period; self.timeZone = timeZone; self.mailRunning = mailRunning
        enabled = defaults.bool(forKey: Self.enabledKey)
        ticked = Set(defaults.stringArray(forKey: Self.accountsKey) ?? [])
    }

    nonisolated static func isMailRunning() -> Bool {
        NSWorkspace.shared.runningApplications.contains { $0.bundleIdentifier == mailBundleId }
    }

    /// On launch: arm and catch up, only if the person connected before — and only while Mail is open.
    func start() {
        guard enabled else { status = .off; return }
        status = ticked.isEmpty ? .noAccounts : .idle
        arm()
        if mailRunning() { Task { await syncNow() } }
    }

    /// The person's Connect: asks Mail for its accounts (the one Automation prompt) and lists them. Nothing is read until
    /// an account is ticked.
    func connect() async {
        let gen = generation
        status = .syncing
        do {
            let accounts = try await store.accounts()
            guard gen == generation else { return }
            available = Self.sorted(accounts)
            adopt(accounts)
            setEnabled(true)
            arm()
            status = accounts.isEmpty ? .noneOnMac : ticked.isEmpty ? .noAccounts : .idle
            if !ticked.isEmpty { await sync() }
        } catch {
            guard gen == generation else { return }
            setEnabled(false)
            status = (error as? MailReadError) == .notAllowed ? .denied : .failed(error.localizedDescription)
        }
    }

    func disconnect() {
        generation += 1
        setEnabled(false)
        periodic?.cancel(); periodic = nil
        again = false
        status = .off
    }

    /// The person's Refresh: reads now even with Mail closed (they asked).
    func syncNow() async { guard enabled else { return }; await sync() }

    /// A bank switch: the new memory gets the mail too (a demo bank answers 409, said in words).
    func bankChanged() async { if enabled, mailRunning() { await sync() } }

    /// The picker's tick. Ticking reads at once; unticking stops reading that account and deletes nothing.
    func setTicked(_ id: String, _ on: Bool) async {
        if on { ticked.insert(id) } else { ticked.remove(id) }
        defaults.set(ticked.sorted(), forKey: Self.accountsKey)
        if on { await syncNow() } else if ticked.isEmpty, enabled, status != .syncing { status = .noAccounts }
    }

    func refreshAccounts() async {
        guard enabled, status != .denied else { return }
        let gen = generation
        guard let accounts = try? await store.accounts(), gen == generation else { return }
        available = Self.sorted(accounts)
        adopt(accounts)
        if accounts.isEmpty {
            status = .noneOnMac
        } else if status == .noneOnMac {
            status = ticked.isEmpty ? .noAccounts : .idle
        }
    }

    /// Every account on this Mac is ticked the first time the reader sees it (one click turns Mail on); the person unticks
    /// what they do not want, and that stays.
    private func adopt(_ accounts: [MailAccountInfo]) {
        var seen = Set(defaults.stringArray(forKey: Self.seenKey) ?? [])
        let fresh = accounts.map(\.id).filter { !seen.contains($0) }
        guard !fresh.isEmpty else { return }
        seen.formUnion(fresh)
        ticked.formUnion(fresh)
        defaults.set(seen.sorted(), forKey: Self.seenKey)
        defaults.set(ticked.sorted(), forKey: Self.accountsKey)
    }

    static func sorted(_ accounts: [MailAccountInfo]) -> [MailAccountInfo] {
        accounts.sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    private func setEnabled(_ value: Bool) {
        enabled = value
        defaults.set(value, forKey: Self.enabledKey)
    }

    private func arm() {
        guard periodic == nil else { return }
        periodic = Task { [weak self, period] in
            while !Task.isCancelled {
                try? await Task.sleep(for: period)
                guard !Task.isCancelled else { return }
                if await self?.mailRunning() == true { await self?.syncNow() }
            }
        }
    }

    private func current(_ gen: Int) -> Bool { gen == generation && enabled }

    private func sinceKey(_ id: String) -> String { Self.sinceKeyPrefix + id }

    private func since(_ id: String) -> Date? {
        let t = defaults.double(forKey: sinceKey(id))
        return t > 0 ? Date(timeIntervalSince1970: t) : nil
    }

    private func sync() async {
        guard !inFlight else { again = true; return }
        inFlight = true
        defer { inFlight = false }
        let gen = generation
        repeat {
            again = false
            guard current(gen) else { return }
            guard !ticked.isEmpty else { status = .noAccounts; return }
            status = .syncing
            do {
                let threads = try await readAndPost(gen)
                guard current(gen) else { return }
                status = .synced(at: now(), threads: threads)
            } catch {
                guard current(gen) else { return }
                if (error as? MailReadError) == .notAllowed { status = .denied; return }
                status = .failed(Self.failureMessage(error))
                return
            }
        } while again && current(gen)
    }

    /// One whole read: accounts, then each ticked account's mailboxes' headers, the backend's pick, the words of the picks,
    /// and the post. Returns the threads written. The cursor of an account moves only when every one of its mailboxes read.
    private func readAndPost(_ gen: Int) async throws -> Int {
        let started = now()
        let accounts = Self.sorted(try await store.accounts())
        guard current(gen) else { return 0 }
        available = accounts
        adopt(accounts)
        let mine = accounts.filter { ticked.contains($0.id) }
        // A ticked account Mail no longer lists says nothing: it is neither read nor forgotten.
        guard !mine.isEmpty else { status = accounts.isEmpty ? .noneOnMac : .noAccounts; return 0 }
        var headers: [MailWireMessage] = []
        var place: [String: (account: MailAccountInfo, mailbox: String, mailId: String)] = [:]
        var clean: Set<String> = []
        var failure: Error?
        // Gmail's `[Gmail]/Important`: the Message-IDs it holds, read for the mark only (its messages are not posted).
        var important: Set<String> = []
        for account in mine {
            var all = true
            let back = MailMapper.secondsBack(since: since(account.id), now: started)
            for box in MailMapper.readable(account) {
                guard current(gen) else { return 0 }
                do {
                    let read = try await readMailbox(account, box.path, back: back)
                    guard current(gen) else { return 0 }
                    for record in read.records {
                        if box.kind == .important {
                            if let id = MailMapper.messageId(of: record) { important.insert(id) }
                            continue
                        }
                        guard let wire = MailMapper.wire(record, account: account, mailbox: box.path, kind: box.kind,
                                                         timeZone: timeZone) else { continue }
                        headers.append(wire)
                        place[wire.key] = (account, box.path, record.mailId)
                    }
                    if read.changed { all = false }
                } catch {
                    if (error as? MailReadError) == .notAllowed { throw error }
                    all = false
                    failure = error
                }
            }
            if all { clean.insert(account.id) }
        }
        if !important.isEmpty {
            headers = headers.map { message in
                var marked = message
                marked.important = important.contains(MailMapper.normalisedId(message.messageId))
                return marked
            }
        }
        let wireAccounts = mine.map { MailWireAccount(id: $0.id, name: $0.name, addresses: $0.addresses) }
        var keep: [String] = []
        for chunk in MailMapper.chunks(MailMapper.ordered(headers), size: Self.screenChunk) {
            let screened = try await api.screenMail(MailRequest(accounts: wireAccounts, messages: chunk))
            guard current(gen) else { return 0 }
            keep += screened.keep
        }
        let wanted = Set(keep)
        let bodies = try await fetchBodies(for: headers.filter { wanted.contains($0.key) }, place: place, gen: gen)
        guard current(gen) else { return 0 }
        var threads = 0
        for chunk in MailMapper.chunks(bodies, size: Self.syncChunk) {
            let result = try await api.syncMail(MailRequest(accounts: wireAccounts, messages: chunk))
            guard current(gen) else { return 0 }
            threads += result.created + result.updated
        }
        for id in clean { defaults.set(started.timeIntervalSince1970, forKey: sinceKey(id)) }
        if clean.isEmpty, let failure { throw failure }
        return threads
    }

    /// A mailbox's headers over `back` seconds; over the cap the window halves (down to a day), and a last read at a day takes
    /// as many as Mail holds.
    private func readMailbox(_ account: MailAccountInfo, _ path: String, back: Int) async throws -> MailHeadersRead {
        var window = back
        while true {
            let read = try await store.headers(account: account, mailbox: path, secondsBack: window, cap: Self.cap)
            guard read.over else { return read }
            if window <= 86_400 {
                return try await store.headers(account: account, mailbox: path, secondsBack: window, cap: 1000)
            }
            window = max(86_400, window / 2)
        }
    }

    /// The kept messages with their words, mailbox by mailbox. A message whose words Mail could not give is left out.
    private func fetchBodies(for kept: [MailWireMessage],
                             place: [String: (account: MailAccountInfo, mailbox: String, mailId: String)],
                             gen: Int) async throws -> [MailWireMessage] {
        var byBox: [String: [MailWireMessage]] = [:]
        var order: [String] = []
        for message in kept {
            guard let spot = place[message.key] else { continue }
            let id = spot.account.id + "|" + spot.mailbox
            if byBox[id] == nil { order.append(id) }
            byBox[id, default: []].append(message)
        }
        var out: [MailWireMessage] = []
        for id in order {
            guard let messages = byBox[id], let first = messages.first, let spot = place[first.key] else { continue }
            for chunk in MailMapper.chunks(messages, size: Self.bodyChunk) {
                guard current(gen) else { return [] }
                let ids = chunk.compactMap { place[$0.key]?.mailId }
                let texts = try await store.bodies(account: spot.account, mailbox: spot.mailbox, ids: ids)
                for message in chunk {
                    guard let mailId = place[message.key]?.mailId, let text = texts[mailId] else { continue }
                    var withBody = message
                    withBody.body = text
                    out.append(withBody)
                }
            }
        }
        return MailMapper.ordered(out)
    }

    static func failureMessage(_ error: Error) -> String {
        if error is URLError { return Copy.calendarBackendDown }
        if let read = error as? MailReadError { return read.errorDescription ?? Copy.mailFailed }
        guard let api = error as? APIError else { return Copy.mailSyncFailed }
        switch api {
        case .httpError(409, let body): return ProjectWriteFailure.detail(body) ?? Copy.mailSyncFailed
        case .httpError(404, _), .httpError(405, _): return Copy.mailNeedsUpdate
        case .serverUnreachable: return Copy.calendarBackendDown
        default: return Copy.mailSyncFailed
        }
    }
}

/// The routes on the one API client, so the reader's default talks to the live backend.
extension APIClient: MailSyncAPI {}
