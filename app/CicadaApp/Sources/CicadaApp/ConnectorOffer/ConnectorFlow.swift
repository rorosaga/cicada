import AppKit
import Foundation
import Observation
import OSLog

/// Owner 2026-12-02: "The notch should also appear when im in claude.ai and chatgpt to suggest connecting them to
/// cicada, with same not now, no, yes options, which the whole connection with putting the code and all can be done
/// through the notch." The offer itself is the connect offer's (`ConnectSuggestPolicy`, kind `connector`); this is
/// what its Yes runs, in the same notch, until the provider is connected:
///
/// 1. **Address.** The connector's public address must answer (`RemoteConnectFlow.ready`). When it does not, the
///    notch says so and opens Settings at the provider's own row, whose walkthrough sets it up: turning a public
///    address on is a step with its own words and its own consent (ruling 59), never run from a notch.
/// 2. **Add it.** The address is copied (the Yes was the person's own act) and the notch says where it goes, with the
///    provider's page one click away.
/// 3. **Approve.** The moment a sign-in waits, the shared approval (`SignInApprovalPanel`, ruling 32: the code from the
///    person's own browser page, typed or pasted here, never carried in) takes its place, and stays until it has
///    shown its check.
///
/// Pure: the step is a function of what the backend said, so every state is tested without a panel.
enum ConnectorFlow {
    enum Step: Equatable {
        /// Reading the connector's state.
        case checking
        /// The backend did not answer.
        case noBackend
        /// No public address answers yet: Settings finishes it.
        case needsAddress
        /// The address, copied; where to paste it; waiting for the provider's sign-in.
        case addIt(address: String)
        /// A sign-in waits: the approval, kept until it is done.
        case approve
        /// Connected: the approval's own check has shown, and the notch closes.
        case connected
    }

    /// What the backend said, as values.
    struct Snapshot {
        var status: RemoteStatus?
        var funnel: RemoteFunnel?
        var signInsWaiting: Int
    }

    /// The step for a snapshot. `approving`: a sign-in was seen in this flow, so the approval stays mounted until it
    /// reports back even after its sign-in leaves the waiting list (it leaves at the moment it is approved).
    static func step(_ snapshot: Snapshot?, approving: Bool) -> Step {
        if approving { return .approve }
        guard let snapshot else { return .noBackend }
        guard RemoteConnectFlow.ready(status: snapshot.status, funnel: snapshot.funnel),
              let address = RemoteConnectFlow.serverURL(status: snapshot.status, funnel: snapshot.funnel)
        else { return .needsAddress }
        return snapshot.signInsWaiting > 0 ? .approve : .addIt(address: address)
    }

    /// How often the waiting step looks for the sign-in, and for how long before the notch lets go (the provider's
    /// own page keeps the code; Settings finishes it).
    static let poll: TimeInterval = 2
    static let patience: TimeInterval = 15 * 60
}

/// What shows the flow. The live one is `ConnectorFlowPanelController`; tests record calls.
@MainActor
protocol ConnectorFlowPresenting: AnyObject {
    func show(_ center: ConnectorFlowCenter)
    func hide()
    /// The content changed height.
    func refit()
}

/// Runs one provider's connection in the notch. Every way the world reaches it is injected (`load`, `copy`, `open`,
/// `openSettings`, the clock), so the steps are tested with a fake backend. Logs the provider and the step's name only.
@MainActor
@Observable
final class ConnectorFlowCenter {
    static let logger = Logger(subsystem: "com.cicada.app", category: "connector-flow")

    private(set) var provider: ConnectProvider?
    private(set) var step: ConnectorFlow.Step = .checking
    private(set) var copied = false
    @ObservationIgnored private var approving = false
    @ObservationIgnored private var run: Task<Void, Never>?
    @ObservationIgnored private weak var presenter: ConnectorFlowPresenting?

    // The world.
    @ObservationIgnored var load: () async -> ConnectorFlow.Snapshot? = { nil }
    @ObservationIgnored var copy: (String) -> Void = { AppPasteboard.copy($0) }
    @ObservationIgnored var open: (URL) -> Void = { NSWorkspace.shared.open($0) }
    @ObservationIgnored var openSettings: (ConnectProvider) -> Void = { _ in }
    /// The provider is now connected: the offer's memory and Settings read it again.
    @ObservationIgnored var onConnected: (ConnectProvider) -> Void = { _ in }
    @ObservationIgnored private let wait: (TimeInterval) async -> Void
    @ObservationIgnored private let uptime: () -> TimeInterval

    init(wait: @escaping (TimeInterval) async -> Void = { try? await Task.sleep(for: .seconds($0)) },
         uptime: @escaping () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }) {
        self.wait = wait
        self.uptime = uptime
    }

    func attach(presenter: ConnectorFlowPresenting) { self.presenter = presenter }

    var isShowing: Bool { provider != nil }

    /// The offer's Yes: show the flow for `provider` and run it until it is connected, closed or out of patience.
    func start(_ provider: ConnectProvider) {
        run?.cancel()
        self.provider = provider
        step = .checking
        copied = false
        approving = false
        Self.logger.info("start \(provider.rawValue, privacy: .public)")
        presenter?.show(self)
        run = Task { [weak self] in await self?.drive() }
    }

    /// The whole run, awaitable (tests drive it with an instant `wait`).
    func drive() async {
        let began = uptime()
        while !Task.isCancelled, provider != nil {
            let snapshot = await load()
            guard !Task.isCancelled, provider != nil else { return }
            let next = ConnectorFlow.step(snapshot, approving: approving)
            if case .approve = next { approving = true }
            set(next)
            switch next {
            case .needsAddress, .noBackend, .connected:
                return    // the notch says it, and waits for the person's click
            case .approve:
                return    // the approval runs itself from here
            case .checking, .addIt:
                break
            }
            if uptime() - began >= ConnectorFlow.patience {
                close()
                return
            }
            await wait(ConnectorFlow.poll)
        }
    }

    private func set(_ next: ConnectorFlow.Step) {
        guard next != step else { return }
        step = next
        Self.logger.info("step \(self.provider?.rawValue ?? "-", privacy: .public) \(next.logName, privacy: .public)")
        // The address goes to the clipboard once, as the step that needs it shows: the Yes was the person's own act.
        if case .addIt(let address) = next, !copied, let provider {
            copy(provider.copyText(serverURL: address))
            copied = true
        }
        presenter?.refit()
    }

    /// The content changed height: the window follows.
    func refit() { presenter?.refit() }

    /// Copy again (the person copied something else meanwhile).
    func copyAgain() {
        guard case .addIt(let address) = step, let provider else { return }
        copy(provider.copyText(serverURL: address))
        copied = true
    }

    /// The provider's own page where a connector is added (for Muse, a new chat with the request filled in).
    func openProvider() {
        guard case .addIt(let address) = step, let url = provider?.openURL(serverURL: address) else { return }
        open(url)
    }

    /// Settings, at the provider's row: its walkthrough sets the address up.
    func finishInSettings() {
        guard let provider else { return }
        openSettings(provider)
        close()
    }

    /// The approval reported back, after its own green check: the provider is connected and the notch closes.
    func approved() {
        guard let provider else { return }
        set(.connected)
        onConnected(provider)
        close()
    }

    /// The person closed it, or the approval was cancelled.
    func close() {
        guard let provider else { return }
        Self.logger.info("close \(provider.rawValue, privacy: .public) \(self.step.logName, privacy: .public)")
        run?.cancel()
        run = nil
        self.provider = nil
        approving = false
        presenter?.hide()
    }
}

extension ConnectorFlow.Step {
    /// The log's name for it (an enum, never text).
    var logName: String {
        switch self {
        case .checking: "checking"
        case .noBackend: "no_backend"
        case .needsAddress: "needs_address"
        case .addIt: "add_it"
        case .approve: "approve"
        case .connected: "connected"
        }
    }
}

/// Which chat apps are connected, for the offer's synchronous decision: read from the backend when a provider's site
/// is in front, used while fresh. Unknown (nil) until read, which the offer treats as a refusal about the moment.
@MainActor
final class ConnectorPresence {
    static let fresh: TimeInterval = 60
    private var connectors: [RemoteConnector]?
    private var readAt: TimeInterval = 0
    private var reading = false
    var fetch: () async -> [RemoteConnector]? = { try? await APIClient.shared.fetchRemoteConnectors() }
    var uptime: () -> TimeInterval = { ProcessInfo.processInfo.systemUptime }

    /// Whether `provider` is connected, as last read; nil when never read or stale (a read starts).
    func connected(_ provider: ConnectProvider) -> Bool? {
        guard let connectors, uptime() - readAt < Self.fresh else {
            Task { await refresh() }
            return nil
        }
        return provider.isConnected(in: connectors)
    }

    func refresh() async {
        guard !reading else { return }
        reading = true
        defer { reading = false }
        if let list = await fetch() {
            connectors = list
            readAt = uptime()
        }
    }
}
