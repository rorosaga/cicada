import AppKit
import Foundation
import Observation
import CicadaUI

// G50: provider connections — probe/connect/disconnect through the vendor CLIs.
/// Thin projection over `Store.connections` (§5.5), moved from a per-view
/// `@State` to an app-level, environment-injected VM in Task 7 so switching
/// away from and back to this tab renders instantly from the snapshot.
///
/// Mutations (`beginLogin`/`logout`/`saveKey`/…) need the *freshest* possible
/// probe (bypassing the backend's own TTL cache via `fresh: true`), which
/// `SyncAPI.fetchConnections(etag:)` — the conditional GET the Store polls —
/// doesn't support. Rather than keep a second, parallel copy of the
/// connections array, those paths write the fresh result straight into
/// `store.connections` (and its disk cache) via `setConnections`, so the
/// Store stays the single source of truth and every reader (this VM
/// included) sees the same value.
@Observable
@MainActor
final class ConnectionsViewModel {
    private let store: Store

    var errorMessage: String?
    /// Active device-code login (ChatGPT/Codex) being polled.
    var pendingLogin: LoginSession?
    /// Connection id whose Terminal hand-off is in progress (Claude).
    var awaitingTerminal: String?
    /// Connection id whose browser sign-in is in progress (OpenRouter, R-AG10).
    var awaitingBrowser: String?
    /// 2026-12-05 (G237): the Anthropic sign-in row's one click while it works, and why it stopped when it failed.
    var antStep: AntStep?
    var antProblem: String?
    enum AntStep: Equatable { case installing, browser }
    /// Not a poll: it waits on `ant auth login` itself, so leaving the page never cuts a sign-in short.
    private var antTask: Task<Void, Never>?

    /// The device-code or terminal-hand-off poll spawned by `beginLogin`.
    /// `stopPolling()` cancels an in-flight login poll on page exit, instead
    /// of letting it keep running for up to 5 minutes.
    private var loginTask: Task<Void, Never>?

    init(store: Store) {
        self.store = store
    }

    var connections: [ConnectionStatus] { store.connections.value ?? [] }

    var isLoading: Bool { store.connections.isEmpty && store.connections.isRefreshing }

    /// The gear's dot (owner 2026-10-16): only when the engine the person CHOSE is a plan that needs signing in.
    /// A plan that is merely available — its CLI on the PATH, never chosen — is not the person's problem: lighting
    /// the dot for it made the warning permanent for anyone with that CLI installed (QA 2026-10-16, a fresh install
    /// showed "a connection needs you" for a plan nobody picked). A key-based connection with no key is "not set up
    /// yet", not "expired", and a CLI that isn't installed can't have expired.
    func needsAttention(engine: SleepEngineResponse?) -> Bool {
        Self.needsAttention(connections: connections, engine: engine)
    }

    /// Pure, for `SidebarTabTests`: the chosen card (`selected`, the card the stored choice belongs to) through the
    /// one card → connection table (`EngineOption.connectionId`). No engine read yet, or an automatic choice that
    /// names no card, is no dot — never a guess.
    static func needsAttention(connections: [ConnectionStatus], engine: SleepEngineResponse?) -> Bool {
        guard let engine, let id = EngineOption.connectionId(for: engine.selected) else { return false }
        return connections.contains { $0.id == id && $0.billing == "subscription" && $0.available && !$0.connected }
    }

    /// Writes a freshly-probed connections array straight into the Store
    /// (value + cache), so this VM never holds a copy that can drift from
    /// what every other reader of `store.connections` sees.
    private func setConnections(_ result: [ConnectionStatus]) {
        store.connections.value = result
        store.connections.loadedAt = Date()
        let bank = store.bank
        let cache = store.cache
        Task { await cache.save(result, etag: nil, domain: .connections, bank: bank) }
    }

    func load(fresh: Bool = false) async {
        errorMessage = nil
        guard fresh else {
            await store.refresh([.connections])
            if store.connections.value == nil {
                errorMessage = store.toast
            }
            return
        }
        do {
            setConnections(try await APIClient.shared.fetchConnections(fresh: true))
        } catch {
            errorMessage = error.localizedDescription
        }
    }

    /// Cancelling a poll also clears what it was waiting for (Round 4 final review): the poll's own
    /// cancellation exits return early, so a page closed mid-sign-in used to leave `awaitingBrowser` set —
    /// the Sign in button disabled and "this card updates itself" shown for the rest of the session, with
    /// nothing polling.
    func stopPolling() {
        loginTask?.cancel(); loginTask = nil
        awaitingBrowser = nil
        awaitingTerminal = nil
    }

    /// Re-reads, fresh, only the rows a browser sign-in completes (`signsIn` — OpenRouter today), so a key
    /// the backend's callback saved while this page was closed shows on the next visit (Round 4 final
    /// review). `/connections` is not a sync component, and a whole-registry `fresh` re-probe would shell out
    /// to every plan's CLI on each visit; one key row is a secrets lookup. Never blanks: a failed read keeps
    /// the last-known row.
    func refreshBrowserSignInRows() async {
        guard let rows = store.connections.value else { return }
        for id in rows.filter(\.signsIn).map(\.id) where awaitingBrowser != id {
            guard let latest = try? await APIClient.shared.fetchConnection(id, fresh: true),
                  var current = store.connections.value,
                  let idx = current.firstIndex(where: { $0.id == id }),
                  current[idx] != latest else { continue }
            current[idx] = latest
            setConnections(current)
        }
    }

    func beginLogin(_ id: String) async -> LoginSession? {
        awaitingBrowser = nil
        awaitingTerminal = nil
        do {
            let session = try await APIClient.shared.beginLogin(id)
            loginTask?.cancel()
            switch session.mode {
            case "device-code":
                pendingLogin = session
                loginTask = Task { [weak self] in await self?.pollDeviceLogin(session) }
            case "ant":
                signInWithAnt(id)
            case "terminal":
                awaitingTerminal = id
                loginTask = Task { [weak self] in await self?.pollUntilConnected(id) }
            case "oauth":
                // R-AG10: only the provider's own https page opens; the backend's callback stores the key and
                // this poll sees the card turn connected.
                guard let url = ConnectionLogin.browserURL(for: session) else {
                    errorMessage = Copy.openRouterCouldNotOpen
                    break
                }
                NSWorkspace.shared.open(url)
                awaitingBrowser = id
                loginTask = Task { [weak self] in await self?.pollUntilConnected(id) }
            default: break
            }
            return session
        } catch {
            errorMessage = error.localizedDescription
            return nil
        }
    }

    private func pollDeviceLogin(_ session: LoginSession) async {
        for _ in 0..<150 { // 5 minutes at 2 s
            if Task.isCancelled { return }
            try? await Task.sleep(for: .seconds(2))
            if Task.isCancelled { return }
            guard let latest = try? await APIClient.shared.loginState(session.connectionId, sessionId: session.sessionId) else { continue }
            if Task.isCancelled { return }
            pendingLogin = latest
            if latest.state != "pending" {
                await load(fresh: true)
                if latest.state == "done" { pendingLogin = nil }
                return
            }
        }
    }

    private func pollUntilConnected(_ id: String) async {
        for _ in 0..<100 { // ~5 minutes at 3 s
            if Task.isCancelled { return }
            try? await Task.sleep(for: .seconds(3))
            if Task.isCancelled { return }
            guard let latest = try? await APIClient.shared.fetchConnection(id, fresh: true) else { continue }
            if Task.isCancelled { return }
            if var current = store.connections.value, let idx = current.firstIndex(where: { $0.id == id }) {
                current[idx] = latest
                setConnections(current)
            }
            if latest.connected {
                await load()
                awaitingTerminal = nil
                awaitingBrowser = nil
                return
            }
        }
        awaitingTerminal = nil
        awaitingBrowser = nil
    }

    /// The Anthropic sign-in row's click: `ant` installed from Anthropic's signed release if missing, then
    /// `ant auth login` in the person's browser (`AntTool`). A second click starts afresh.
    func signInWithAnt(_ id: String) {
        antProblem = nil
        AntTool.cancel()
        antTask?.cancel()
        antTask = Task { [weak self] in await self?.runAntSignIn(id) }
    }

    private func runAntSignIn(_ id: String) async {
        do {
            let binary: URL
            if let found = AntTool.find() {
                binary = found
            } else {
                antStep = .installing
                binary = try await AntTool.install()
            }
            if Task.isCancelled { return }
            antStep = .browser
            try await AntTool.signIn(with: binary)
        } catch {
            if Task.isCancelled { return }
            antProblem = Copy.Intelligence.antProblem(error)
        }
        if Task.isCancelled { return }
        antStep = nil
        if let latest = try? await APIClient.shared.fetchConnection(id, fresh: true),
           var current = store.connections.value, let idx = current.firstIndex(where: { $0.id == id }) {
            current[idx] = latest
            setConnections(current)
        }
    }

    /// 2026-12-05 (G237): which credential the Anthropic API engine uses, on the person's Use.
    func setAnthropicCredential(_ credential: String) async -> Bool {
        do {
            _ = try await APIClient.shared.setCredential("byok-anthropic", credential: credential)
            await load(fresh: true)
            return true
        } catch {
            errorMessage = error.localizedDescription
            return false
        }
    }

    // MARK: Mutations (§5.4)
    //
    // Each flips the row locally through `Store.perform` (instant card
    // update), then — on success only — re-probes with `fresh: true` so the
    // server's authoritative row (real account, real price note) replaces the
    // optimistic one. A failure rolls the row back and the Store's toast
    // explains why; `errorMessage` mirrors it for the inline banner.

    func logout(_ id: String) async {
        await mutate(LogoutConnection(id: id))
    }

    func saveKey(_ id: String, key: String) async {
        await mutate(SetConnectionKey(id: id, key: key))
    }

    func removeKey(_ id: String) async {
        await mutate(RemoveConnectionKey(id: id))
    }

    func setTier(_ id: String, tier: String?) async {
        await mutate(SetConnectionTier(id: id, tier: tier))
    }

    func setUseForSleep(_ id: String, on: Bool) async {
        await mutate(SetUseForSleep(id: id, on: on))
    }

    private func mutate(_ mutation: any Mutation) async {
        errorMessage = nil
        if await store.perform(mutation) {
            await load(fresh: true)
        } else {
            errorMessage = store.toast
        }
    }
}

/// R-AG10 — the one URL off the wire the app opens for a sign-in: https, on the provider's own host. A session
/// whose URL is anything else opens nothing.
enum ConnectionLogin {
    static let hosts: [String: String] = ["byok-openrouter": "openrouter.ai"]

    static func browserURL(for session: LoginSession) -> URL? {
        guard session.mode == "oauth", let raw = session.url, let url = URL(string: raw),
              url.scheme == "https", let host = hosts[session.connectionId], url.host == host else { return nil }
        return url
    }
}
