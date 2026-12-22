import Foundation
import Observation
import OSLog

/// Owner 2026-12-21, with the code in hand: "i dont see where to paste that code, its a bit tricky". So Cicada comes to
/// the person: while a sign-in waits, the notch drops with the one box the code goes in (`SignInApprovalPanel`), and the
/// sign-in page's own button (`SignInLink`) opens the same box.
///
/// Anyone who knows the connector's address can make a sign-in wait, so what a stranger can do here is bounded:
/// 1. The notice is one for every waiting sign-in. Its title names an app only when the person just started one from
///    Cicada, and only the title: whoever's code is typed there is still shown as unknown until the person says.
/// 2. It shows by itself once per sign-in, longer apart each time it is closed or left (`quiet`), and after three in a
///    row not at all, until the person opens the box, connects an app or starts to. Every close counts, also while an
///    app they started is expected.
/// 3. It never takes the keyboard by itself, and approves nothing: only the code from the person's own page does.
/// The box always opens when the person asks for it (the page's button, Settings), so quiet costs them nothing.
enum SignInPromptPolicy {
    /// How long the notice stays away after the first and the second time it was closed or left; then until asked for.
    static let quiet: [TimeInterval] = [10 * 60, 60 * 60]
    /// How long an app the person started connecting from Cicada is expected to sign in.
    static let expects: TimeInterval = 15 * 60

    /// What is remembered between launches: how many notices in a row led nowhere, and when the last one closed.
    struct Memory: Codable, Equatable {
        var ignored = 0
        var closedAt: Date?

        func isQuiet(now: Date) -> Bool {
            guard ignored > 0 else { return false }
            guard ignored <= quiet.count, let closedAt else { return true }
            return now.timeIntervalSince(closedAt) < quiet[ignored - 1]
        }
    }

    /// Whether the notice may show by itself: a sign-in waits that no notice has shown for, and it is not being quiet.
    static func shows(waiting: [String], shown: Set<String>, memory: Memory, now: Date) -> Bool {
        waiting.contains { !shown.contains($0) } && !memory.isQuiet(now: now)
    }
}

/// `cicada://sign-in`, the sign-in page's button. It only says "show the box": whatever else a link carries is ignored,
/// so one somebody sends can neither fill in a code nor choose or approve a sign-in (ruling 32).
enum SignInLink {
    static func isScheme(_ url: URL) -> Bool { url.scheme?.lowercased() == "cicada" }
    static func opensTheBox(_ url: URL) -> Bool { isScheme(url) && url.host()?.lowercased() == "sign-in" }
}

@MainActor
protocol SignInPromptPresenting: AnyObject {
    /// `keyboard`: the person asked for the box, so typing goes to it at once.
    func show(_ center: SignInPromptCenter, keyboard: Bool)
    func hide()
    func refit()
}

@MainActor
@Observable
final class SignInPromptCenter {
    static let shared = SignInPromptCenter()
    static let logger = Logger(subsystem: "com.cicada.app", category: "sign-in-prompt")
    static let memoryKey = "signInPrompt.memory"
    static let poll: TimeInterval = 10

    private(set) var isShowing = false
    /// The app the person started connecting from Cicada, while it is expected; nil is the neutral notice.
    private(set) var expected: ConnectProvider?

    @ObservationIgnored private weak var presenter: SignInPromptPresenting?
    @ObservationIgnored private var openWhenAttached = false
    /// The person opened this one: its close is not an ignored notice.
    @ObservationIgnored private var asked = false
    @ObservationIgnored private var shown: Set<String> = []
    @ObservationIgnored private var startedAt: Date?
    @ObservationIgnored private var started: ConnectProvider?
    @ObservationIgnored private var run: Task<Void, Never>?

    // The world.
    /// The waiting sign-ins' refs; nil when the backend did not answer.
    @ObservationIgnored var load: () async -> [String]? = {
        (try? await APIClient.shared.fetchRemoteSignIns())?.map(\.ref)
    }
    /// Whether the connector is on: with it off no sign-in can wait, so nothing is asked.
    @ObservationIgnored var isOn: () async -> Bool = {
        (try? await APIClient.shared.fetchRemoteStatus(probe: false))?.enabled == true
    }
    /// Another voice has the notch, or Cicada is locked: the notice waits its turn.
    @ObservationIgnored var busy: () -> Bool = { false }
    /// The person asked for the box: another voice in the notch gives way.
    @ObservationIgnored var makeWay: () -> Void = {}
    @ObservationIgnored var onConnected: (RemoteConnector) -> Void = { _ in }
    @ObservationIgnored var now: () -> Date = Date.init
    @ObservationIgnored private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) { self.defaults = defaults }

    private var memory: SignInPromptPolicy.Memory {
        get {
            defaults.data(forKey: Self.memoryKey)
                .flatMap { try? JSONDecoder().decode(SignInPromptPolicy.Memory.self, from: $0) } ?? .init()
        }
        set { defaults.set(try? JSONEncoder().encode(newValue), forKey: Self.memoryKey) }
    }

    func attach(presenter: SignInPromptPresenting) {
        self.presenter = presenter
        if openWhenAttached { open() }
    }

    /// Looks for a waiting sign-in for as long as the app runs; the connector's switch is read every five minutes.
    func start() {
        guard run == nil else { return }
        run = Task { [weak self] in
            var tick = 0
            var on = false
            while !Task.isCancelled {
                guard let self else { return }
                if tick % 30 == 0 { on = await self.isOn() }
                if on || self.provider(now: self.now()) != nil { await self.check() }
                tick += 1
                try? await Task.sleep(for: .seconds(Self.poll), tolerance: .seconds(2))
            }
        }
    }

    /// The person started connecting `provider` from Cicada: the box's title may say so, and a notice that had gone
    /// quiet may show again. From here every close counts as ever, so a flood gets three, not one every look.
    func expect(_ provider: ConnectProvider) {
        memory = .init()
        started = provider == .custom ? nil : provider
        startedAt = provider == .custom ? nil : now()
    }

    private func provider(now: Date) -> ConnectProvider? {
        guard let started, let startedAt, now.timeIntervalSince(startedAt) < SignInPromptPolicy.expects else { return nil }
        return started
    }

    func check() async {
        guard let waiting = await load() else { return }
        if isShowing {
            // Nothing waits any more (answered elsewhere, or it ran out) and the person never asked for the box.
            if waiting.isEmpty, !asked { close() }
            shown.formUnion(waiting)
            return
        }
        let moment = now()
        let app = provider(now: moment)
        guard !busy(), SignInPromptPolicy.shows(waiting: waiting, shown: shown, memory: memory, now: moment) else { return }
        shown = Set(waiting)
        show(expected: app, asked: false)
    }

    /// The person asked for the box: the sign-in page's button, or Settings.
    func open() {
        guard presenter != nil else {
            openWhenAttached = true
            return
        }
        openWhenAttached = false
        memory = .init()
        makeWay()
        show(expected: provider(now: now()), asked: true)
        Task { if let waiting = await load() { shown.formUnion(waiting) } }
    }

    private func show(expected: ConnectProvider?, asked: Bool) {
        self.asked = asked
        self.expected = expected
        isShowing = true
        Self.logger.info("show asked=\(asked, privacy: .public) named=\(expected != nil, privacy: .public)")
        presenter?.show(self, keyboard: asked)
    }

    func refit() { presenter?.refit() }

    func approved(_ connector: RemoteConnector) {
        memory = .init()
        started = nil
        startedAt = nil
        onConnected(connector)
        dismiss()
    }

    /// Closed, or left until its sign-in ran out: the next notice waits longer.
    func close() {
        guard isShowing else { return }
        if !asked {
            var next = memory
            next.ignored = min(next.ignored + 1, SignInPromptPolicy.quiet.count + 1)
            next.closedAt = now()
            memory = next
        }
        dismiss()
    }

    private func dismiss() {
        isShowing = false
        asked = false
        presenter?.hide()
    }
}
