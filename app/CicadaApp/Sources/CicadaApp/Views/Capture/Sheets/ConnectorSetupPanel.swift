import AppKit
import SwiftUI
import UniformTypeIdentifiers
import CicadaUI

/// The pure copy decisions, hoisted so they are testable without SwiftUI.
enum ConnectorSetupState {

    /// The one thing a not-connected panel offers (owner 2026-11-05: nothing is asked for a token, a key or a
    /// password): a browser sign-in, or, when the backend has none for it, nothing but a line.
    enum Action: Equatable {
        case none, connect, signInAgain
    }

    static func action(_ status: ConnectorStatus) -> Action {
        guard !status.connected, status.appSignIn == true else { return .none }
        return status.reconnect == true || status.how == "reconnect" ? .signInAgain : .connect
    }

    /// G155: a sign-in on the person's own OAuth client takes a downloaded file first. The three steps, in order:
    /// open the page that makes it, choose the file, sign in. Only the current one is the primary action.
    /// Google names the download `client_secret_<id>.apps.googleusercontent.com.json` (a repeat gets ` (1)`): the only
    /// files the open panel lets the person pick, judged by name alone, so no file's contents or dates are read.
    static func isGoogleClientFile(_ name: String) -> Bool {
        let lower = name.lowercased()
        return lower.hasPrefix("client_secret") && lower.hasSuffix(".json")
    }

    enum FileStep: Equatable {
        case open, choose, signIn
    }

    /// The step a not-connected panel is on, or `nil` when the connector takes no file. `opened`: the person already
    /// pressed Open Google in this panel. `.signIn` is the ordinary sign-in action under Google's words.
    static func fileStep(_ status: ConnectorStatus, opened: Bool) -> FileStep? {
        // The backend sends `clientNeeded: false` for every connector, so the page that makes the file is what says this one
        // takes a file (Linear's, ClickUp's and Fireflies' sign-ins have none and read "Connect <name>").
        guard !status.connected, status.clientNeeded != nil, status.setupUrl != nil, status.appSignIn == true else { return nil }
        if status.clientNeeded == true { return opened ? .choose : .open }
        return .signIn
    }

    /// How many steps a sign-in on the person's own client walks: open Google, use the file, sign in.
    static let fileStepCount = 3

    /// The 1-based step the quiet "1 of 3" indicator is on, or `nil` when there is nothing to count: a connector that
    /// takes no file, or a lapsed sign-in whose file is already kept (that is one action, "Sign in again").
    static func progress(_ status: ConnectorStatus, opened: Bool) -> Int? {
        guard let step = fileStep(status, opened: opened) else { return nil }
        switch step {
        case .open: return 1
        case .choose: return 2
        case .signIn: return action(status) == .signInAgain ? nil : 3
        }
    }

    /// The panel's one primary action, in words: the file step it is on, else the sign-in (or its second try).
    static func primaryTitle(_ status: ConnectorStatus, opened: Bool) -> String? {
        let action = action(status)
        switch fileStep(status, opened: opened) {
        case .open?: return Copy.Connect.openGoogle
        case .choose?: return Copy.Connect.chooseFile
        case .signIn?: return action == .signInAgain ? Copy.SourceLayout.reconnect : Copy.Connect.signInGoogle
        case nil:
            switch action {
            case .none: return nil
            case .signInAgain: return Copy.SourceLayout.reconnect
            case .connect: return Copy.Connect.connect(status.label)
            }
        }
    }

    /// The failure the page behind the sheet does not already say: a lapsed sign-in is said by that page's status and by
    /// the sheet's own "Sign in again", so its error line is not said a third time (DR-38).
    static func shownLastError(_ status: ConnectorStatus) -> String? {
        guard action(status) != .signInAgain else { return nil }
        return status.lastError
    }

    /// The panel's first line: "Connected", or, with no sign-in to offer, where the source comes in instead.
    static func stepLabel(_ status: ConnectorStatus) -> String? {
        if status.connected { return "Connected" }
        return action(status) == .none ? Copy.Connect.noSignIn : nil
    }

    /// Ruling 47 tier 2's words, said once and before anything is connected (owner 2026-11-03): what it reads.
    static func readsLine(_ status: ConnectorStatus) -> String? {
        guard let reads = status.reads, !reads.isEmpty else { return nil }
        return reads
    }

    /// What a "Sync now" press actually did — never a bare "done".
    static func syncSummary(_ result: ConnectorSyncResult) -> String {
        switch result.status {
        case "ok":
            let newPart = result.new == 0 ? "Nothing new" : "\(result.new) new"
            var summary = "\(newPart) · \(result.seen) seen"
            // M1 (final review): X's pay-per-use billing must reach this
            // summary too — every other connector's response always carries
            // a literal 0, so this only ever appends for X.
            if result.resourcesRead > 0 {
                summary += " · \(result.resourcesRead) reads billed"
            }
            return summary
        case "skipped":
            return "Skipped: \(result.reason ?? "nothing to do")"
        default:
            return "Sync failed: \(result.error ?? "unknown error")"
        }
    }
}

/// Guided credential entry + status for one direct-API connector (G71 §2).
struct ConnectorSetupPanel: View {
    let connectorId: String
    /// Non-empty for Reddit, whose GDPR export backfills past the API's
    /// ~1,000-item listing cap; empty for Pinterest.
    let vendors: [WalkthroughVendor]
    @Binding var vendor: WalkthroughVendor

    @Environment(Store.self) private var store

    @State private var status: ConnectorStatus?
    @State private var busy = false
    @State private var message: String?
    @State private var error: String?
    /// True from the moment `authorize()` hands off to the browser until a
    /// check lands `connected == true` (or the panel is torn down). Gates the
    /// "Check status" affordance (fix round 1, M1) — the OAuth flow used to
    /// dead-end here with no way to see the result short of backing out to
    /// the tile grid and reopening.
    @State private var awaitingAuthorization = false
    /// The bounded auto-poll `authorize()` starts. Stored so `onDisappear`
    /// can cancel it — the same discipline `AddSourceSheet.importTask` uses
    /// for H1, so an abandoned poll never keeps running (or writing into
    /// @State) after the panel leaves the view tree.
    @State private var pollTask: Task<Void, Never>?
    /// "Change" opened the picker on a connection that already has a choice (a pending one opens it by itself).
    @State private var choosing = false
    /// G155: Open Google was pressed (the file step is next).
    @State private var openedSetup = false
    /// The client file just kept, so the person can send it to the Trash in one click (their choice).
    @State private var keptFile: URL?

    /// 3s between checks, for up to 2 minutes — long enough for a real
    /// browser round trip, bounded so a user who never finishes the OAuth
    /// screen doesn't leave a poll running forever.
    private static let pollIntervalNanoseconds: UInt64 = 3_000_000_000
    private static let maxPollAttempts = 40

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            if let status {
                // One calm column: what it reads, once; then the one thing to do. The connect sheets (Google's file
                // steps, Linear, ClickUp, Fireflies) are one family: a line, then a row whose primary sits trailing.
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    if let label = ConnectorSetupState.stepLabel(status) {
                        Text(label)
                            .font(CicadaTheme.font(size: 13, weight: .semibold))
                            .foregroundStyle(CicadaTheme.textPrimary)
                    }
                    if let detail = status.detail {
                        Text(detail)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                    }
                    // Ruling 47 tier 2: what it reads is said in words before anything is connected, and stays said.
                    if let reads = ConnectorSetupState.readsLine(status) {
                        Text(reads)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                    if let failure = ConnectorSetupState.shownLastError(status) {
                        Text(failure)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.warning)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                if status.connected {
                    connectedControls(status)
                } else {
                    signInControls(status)
                }
            } else {
                ProgressView().controlSize(.small)
            }

            if !vendors.isEmpty {
                Divider().background(CicadaTheme.border)
                Text(Copy.connectorExportBackfill)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                WalkthroughPanel(vendors: vendors, vendor: $vendor) {}
            }

            if let message {
                Text(message).font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if let error {
                Text(error).font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .task { await load() }
        .onDisappear {
            // H1 discipline: an abandoned poll must not keep running (or
            // write into this view's @State) once the panel is gone.
            pollTask?.cancel()
            pollTask = nil
        }
    }

    /// Connected: what is read (and Change), then the destructive one at the leading edge and the one primary trailing.
    @ViewBuilder
    private func connectedControls(_ status: ConnectorStatus) -> some View {
        // Right after the sign-in nothing is read until the person chooses (owner 2026-11-09); later the
        // choice is one line and a Change.
        if ConnectorScopeState.isPending(status) || choosing {
            ConnectorScopePicker(status: status,
                                 onCancel: ConnectorScopeState.isPending(status) ? nil : { choosing = false }) {
                choosing = false
                await load()
                await syncNow()
            }
        } else if let line = ConnectorScopeState.summaryLine(status) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Text(line)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                TextButton(title: Copy.Connect.chooseChange, inline: true) { choosing = true }
                    .accessibilityLabel("Change what \(status.label) is read for")
            }
        }
        HStack(spacing: CicadaTheme.spacingSM) {
            Button("Disconnect", role: .destructive) { Task { await disconnect() } }
                .borderedButton(standalone: true)
                .controlSize(.large)
                .disabled(busy)
            Spacer(minLength: CicadaTheme.spacingSM)
            if !ConnectorScopeState.isPending(status) {
                PrimaryActionButton(title: "Refresh", large: true) { Task { await syncNow() } }
                    .disabled(busy || choosing)
            }
        }
    }

    /// Not connected. The one action is the browser sign-in (DESIGN_RULES §9, 2026-10-29: one primary), and a quiet
    /// "Check status" while the browser finishes. No field is drawn: nothing here takes a secret. Google's file steps
    /// show one primary at a time under a quiet "1 of 3" (DR-5, DR-38).
    @ViewBuilder
    private func signInControls(_ status: ConnectorStatus) -> some View {
        let step = ConnectorSetupState.fileStep(status, opened: openedSetup)
        let progress = ConnectorSetupState.progress(status, opened: openedSetup)
        let title = ConnectorSetupState.primaryTitle(status, opened: openedSetup)
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            HStack(spacing: CicadaTheme.spacingMD) {
                if let progress {
                    ConnectStepDots(current: progress, total: ConnectorSetupState.fileStepCount)
                } else if awaitingAuthorization {
                    checkStatusButton(status)
                }
                Spacer(minLength: CicadaTheme.spacingSM)
                if progress != nil, awaitingAuthorization { checkStatusButton(status) }
                if let title {
                    // No return shortcut: this panel also sits inline on a source's detail, where it is the page's.
                    PrimaryActionButton(title: title, large: true) { primaryAction(step: step) }
                        .disabled(busy)
                        .accessibilityLabel(title)
                }
            }
            if step == .signIn, keptFile != nil {
                TextButton(title: Copy.Connect.moveToTrash, flushLeading: true) { trashKeptFile() }
                    .disabled(busy)
            }
        }
        .onDrop(of: [.fileURL], isTargeted: nil) { providers in
            step == .open || step == .choose ? dropClientFile(providers) : false
        }
    }

    private func checkStatusButton(_ status: ConnectorStatus) -> some View {
        TextButton(title: "Check status", flushLeading: true) { Task { await checkStatus() } }
            .disabled(busy)
            .accessibilityLabel("Check whether \(status.label) finished connecting")
    }

    private func primaryAction(step: ConnectorSetupState.FileStep?) {
        switch step {
        case .open?: openSetup()
        case .choose?: chooseFile()
        case .signIn?, nil: Task { await authorize() }
        }
    }

    private func openSetup() {
        if let raw = status?.setupUrl, let url = URL(string: raw) { NSWorkspace.shared.open(url) }
        openedSetup = true
    }

    /// The panel only ever offers Google's own download name, opened at Downloads. A panel is the system's own, so it
    /// needs no Downloads permission and no file is read until the person presses Use.
    private final class ClientFilePanelDelegate: NSObject, NSOpenSavePanelDelegate {
        func panel(_ sender: Any, shouldEnable url: URL) -> Bool {
            url.hasDirectoryPath || ConnectorSetupState.isGoogleClientFile(url.lastPathComponent)
        }
    }

    /// The file Google offered to download, its bytes posted to the backend, which checks and keeps it. The person
    /// never types or pastes it.
    private func chooseFile() {
        let panel = NSOpenPanel()
        let delegate = ClientFilePanelDelegate()
        panel.delegate = delegate
        panel.allowedContentTypes = [.json]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.directoryURL = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        panel.prompt = Copy.Connect.chooseFilePrompt
        guard panel.runModal() == .OK, let url = panel.url else { return }
        keep(url)
    }

    /// A file dropped on the steps.
    private func dropClientFile(_ providers: [NSItemProvider]) -> Bool {
        guard let provider = providers.first(where: { $0.hasItemConformingToTypeIdentifier(UTType.fileURL.identifier) })
        else { return false }
        _ = provider.loadObject(ofClass: URL.self) { url, _ in
            guard let url else { return }
            Task { @MainActor in keep(url) }
        }
        return true
    }

    private func keep(_ url: URL) {
        Task {
            busy = true
            defer { busy = false }
            do {
                let data = try Data(contentsOf: url)
                status = try await APIClient.shared.saveConnectorClientFile(connectorId, bytes: data)
                keptFile = url
                error = nil
                await store.refresh([.channels])
            } catch {
                self.error = AddSourceSheet.friendlyError(error)
            }
        }
    }

    private func trashKeptFile() {
        guard let url = keptFile else { return }
        keptFile = nil
        NSWorkspace.shared.recycle([url]) { _, error in
            if error != nil { Task { @MainActor in self.error = "Could not move the file to the Trash." } }
        }
    }

    private func load() async {
        do {
            let all = try await APIClient.shared.fetchConnectors()
            status = all.first { $0.id == connectorId }
        } catch {
            self.error = AddSourceSheet.friendlyError(error)
        }
    }

    private func authorize() async {
        busy = true
        defer { busy = false }
        do {
            let result = try await APIClient.shared.authorizeConnector(connectorId)
            if let url = URL(string: result.authorizeUrl) { NSWorkspace.shared.open(url) }
            message = Copy.connectorAuthorizeHint
            error = nil
            // Fix round 1, M1: the panel used to dead-end here — nothing
            // reloaded `status` after the browser round trip. Now it both
            // offers a manual "Check status" button (via
            // `awaitingAuthorization`) and starts a bounded auto-poll.
            awaitingAuthorization = true
            startPolling()
        } catch {
            self.error = AddSourceSheet.friendlyError(error)
        }
    }

    /// Manual "Check status" affordance (fix round 1, M1) — re-fetches this
    /// connector's status on demand, for a user who doesn't want to wait out
    /// the automatic poll (or came back after it timed out).
    private func checkStatus() async {
        busy = true
        defer { busy = false }
        await load()
        if status?.connected == true {
            await finishAuthorizing()
        }
    }

    /// Bounded auto-poll kicked off by `authorize()`: every 3s for up to 2
    /// minutes, re-checks whether the browser round trip finished. Cancelled
    /// (and its handle cleared) in `onDisappear`, mirroring
    /// `AddSourceSheet.importTask`'s H1 discipline, so a poll that outlives
    /// the panel can never land on state nobody is looking at anymore.
    private func startPolling() {
        pollTask?.cancel()
        pollTask = Task {
            for _ in 0..<Self.maxPollAttempts {
                try? await Task.sleep(nanoseconds: Self.pollIntervalNanoseconds)
                if Task.isCancelled { return }
                await load()
                if status?.connected == true {
                    await finishAuthorizing()
                    return
                }
            }
            // Timed out after ~2 minutes — leave `awaitingAuthorization`
            // true so "Check status" stays available for a manual retry.
        }
    }

    /// Shared by the poll loop and the manual "Check status" button: stop
    /// polling and pick up the freshly-connected channel state.
    private func finishAuthorizing() async {
        awaitingAuthorization = false
        pollTask?.cancel()
        pollTask = nil
        message = nil
        await store.refresh([.channels])
    }

    private func syncNow() async {
        busy = true
        defer { busy = false }
        do {
            message = ConnectorSetupState.syncSummary(
                try await APIClient.shared.syncConnector(connectorId))
            error = nil
            await load()
            await store.refresh([.channels])
        } catch {
            self.error = AddSourceSheet.friendlyError(error)
        }
    }

    private func disconnect() async {
        busy = true
        defer { busy = false }
        do {
            status = try await APIClient.shared.forgetConnector(connectorId)
            choosing = false
            message = "Disconnected."
            error = nil
            awaitingAuthorization = false
            pollTask?.cancel()
            pollTask = nil
            await store.refresh([.channels])
        } catch {
            self.error = AddSourceSheet.friendlyError(error)
        }
    }
}

/// The quiet "1 of 3" of a guided sign-in: a small mark per step, a check where it is done, a filled one where the person
/// is, a ring where it is still ahead. One accessible label says the same in words.
struct ConnectStepDots: View {
    let current: Int
    let total: Int

    var body: some View {
        HStack(spacing: CicadaTheme.scaled(6)) {
            ForEach(1...max(total, 1), id: \.self) { step in
                Image(systemName: symbol(step))
                    .font(CicadaTheme.font(size: 11, weight: .semibold))
                    .foregroundStyle(step < current ? CicadaTheme.success
                                     : step == current ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Step \(current) of \(total)")
    }

    private func symbol(_ step: Int) -> String {
        step < current ? "checkmark.circle.fill" : step == current ? "circle.fill" : "circle"
    }
}
