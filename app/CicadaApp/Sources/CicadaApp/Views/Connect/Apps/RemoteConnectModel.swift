import AppKit
import Foundation
import CicadaUI

/// What Settings → Devices → Connected apps, the Connect sheet and the guide all read: the connector's status, the
/// public address as Tailscale says it is now (ruling 59), the connectors, and the sign-ins waiting for a code. One
/// instance for the app's life, so a sheet and the page it sits on never disagree. Not a sync domain (R-R33): it
/// fetches when a view appears, after every change, every 30 s while the connector is on, and the waiting sign-ins
/// every 3 s while a Connect sheet or the guide is open (an app's sign-in page is waiting on them).
@MainActor @Observable
final class RemoteConnectModel {
    static let shared = RemoteConnectModel()

    var status: RemoteStatus?
    var connectors: [RemoteConnector] = []
    var signIns: [RemoteSignInWaiting] = []
    var problem: String?
    var switching = false
    /// Ruling 59: nil for an older backend without the route.
    var funnel: RemoteFunnel?
    var funnelRunning = false
    var funnelFailure: String?
    var funnelFix: URL?
    /// Tailscale's approve page, as the last *Turn on* got it back; cleared once Tailscale says Funnel is allowed.
    var approveURL: URL?
    /// What became of the public address when the connector was turned off.
    var switchNote: String?
    /// The last link connector a Rotate made: shown once.
    var rotated: RemoteConnectorCreated?

    /// A sign-in approved in the notch while a Connect sheet waited for it: the sheet shows it as done.
    var approvedInNotch: RemoteConnector?

    private var finishTask: Task<Void, Never>?

    // MARK: Derived

    var serverURL: String? { RemoteConnectFlow.serverURL(status: status, funnel: funnel) }
    var ready: Bool { RemoteConnectFlow.ready(status: status, funnel: funnel) }

    /// The two steps that make this Mac reachable (Tailscale, the public address), or the address of the person's own.
    var reachSteps: [RemoteConnectFlow.Step] {
        RemoteConnectFlow.steps(status: status, funnel: funnel, approveURL: approveURL, connected: [])
            .filter { $0.id != 3 }
    }

    /// Something answers on the address with the connector down, or another public mapping is open: said in sight.
    var needsExposureNote: Bool {
        guard let funnel else { return false }
        let ownOpen = (funnel.isOpen || funnel.step == "terminal")
            && (funnel.otherProgram == true || status?.enabled != true)
        return ownOpen || !(funnel.others ?? []).isEmpty
    }

    // MARK: Reads

    func refresh(probe: Bool) async {
        await refreshFunnel(check: probe)
        do {
            let fresh = try await APIClient.shared.fetchRemoteStatus(probe: probe)
            var merged = fresh
            // A plain poll must not flip a known answer back to "Checking…".
            if !probe, fresh.reachable == nil, let old = status, old.effectiveUrl == fresh.effectiveUrl {
                merged.reachable = old.reachable
            }
            status = merged
            problem = nil
        } catch {
            problem = Copy.ConnectApps.backendDown
        }
        await refreshConnectors()
    }

    func refreshFunnel(check: Bool) async {
        do {
            let fresh = try await APIClient.shared.fetchRemoteFunnel(check: check)
            funnel = fresh.keepingAnswer(of: funnel)
        } catch {
            if let detail = ConnectionModelText.detail(error), detail.code == 404 { funnel = nil }
        }
    }

    func refreshConnectors() async {
        if let list = try? await APIClient.shared.fetchRemoteConnectors() { connectors = list }
        await refreshSignIns()
    }

    func refreshSignIns() async {
        if let list = try? await APIClient.shared.fetchRemoteSignIns() { signIns = list }
    }

    /// While on: the waiting sign-ins every 3 s when `fast`, everything every 30 s.
    func poll(fast: Bool) async {
        guard status?.enabled == true || fast else { return }
        var ticks = 0
        while !Task.isCancelled {
            try? await Task.sleep(for: .seconds(3))
            if Task.isCancelled { return }
            ticks += 1
            if ticks % 10 == 0 { await refresh(probe: false) } else if fast { await refreshSignIns() }
        }
    }

    // MARK: Actions

    /// Ruling 59: the click, then what Tailscale says now.
    func runFunnel(_ action: String, shown: String?) async {
        funnelRunning = true
        funnelFailure = nil
        funnelFix = nil
        defer { funnelRunning = false }
        do {
            let answer = try await APIClient.shared.runRemoteFunnel(action: action, shown: shown)
            funnel = answer.funnel
            if answer.ok {
                approveURL = nil
            } else if action == "on", answer.funnel.allowed == false, let link = RemoteFunnel.fixLink(answer.fixUrl) {
                // Funnel not yet allowed on the tailnet: Tailscale's own approve page is the next step, and this
                // finishes the same click once Tailscale says it is allowed.
                approveURL = link
                finishWhenAllowed()
            } else {
                approveURL = nil
                let message = answer.message ?? Copy.remoteFunnelFailed
                funnelFailure = message == answer.funnel.message ? nil : message
                funnelFix = RemoteFunnel.fixLink(answer.fixUrl)
            }
            status = (try? await APIClient.shared.fetchRemoteStatus(probe: false)) ?? status
        } catch {
            funnelFailure = RemoteFunnel.refusal(ConnectionModelText.detail(error)?.text,
                                                 stopCommand: action == "off" ? funnel?.stopCommand : nil)
        }
    }

    /// After the approve page opened: Tailscale's own read every 3 s, for at most ten minutes. Once it says Funnel is
    /// allowed, the click the person already made runs again, exactly the command shown now (ruling 59).
    private func finishWhenAllowed() {
        finishTask?.cancel()
        finishTask = Task { [weak self] in
            let until = Date().addingTimeInterval(600)
            while !Task.isCancelled, Date() < until {
                try? await Task.sleep(for: .seconds(3))
                guard let self, !Task.isCancelled, self.approveURL != nil else { return }
                await self.refreshFunnel(check: false)
                guard let now = self.funnel else { continue }
                if now.isOpen {
                    self.approveURL = nil
                    await self.refresh(probe: true)
                    return
                }
                if now.step == "off", now.allowed == true, let command = now.command {
                    await self.runFunnel("on", shown: command)
                    return
                }
            }
        }
    }

    func openTailscale() {
        let ids = ["io.tailscale.ipn.macos", "io.tailscale.ipn.macsys"]
        if let app = ids.lazy.compactMap({ NSWorkspace.shared.urlForApplication(withBundleIdentifier: $0) }).first {
            NSWorkspace.shared.openApplication(at: app, configuration: NSWorkspace.OpenConfiguration())
        } else {
            NSWorkspace.shared.open(Copy.RemoteConnect.tailscaleStore)
        }
        Task {
            // Signing in happens in Tailscale's window: look again a few times while the person is there.
            for _ in 0..<20 {
                try? await Task.sleep(for: .seconds(3))
                await refreshFunnel(check: false)
                if funnel?.step == "off" || funnel?.isOpen == true { return }
            }
        }
    }

    func setEnabled(_ on: Bool) async {
        switching = true
        defer { switching = false }
        do {
            let fresh = try await APIClient.shared.updateRemoteSettings(enabled: on)
            status = fresh
            switchNote = fresh.funnelNote
            if on { await refresh(probe: true) } else { await refreshFunnel(check: false) }
        } catch {
            problem = Copy.ConnectApps.couldNotChange(error.localizedDescription)
        }
    }

    /// The connector answers on the address the person gave from now on. Empty clears it.
    @discardableResult
    func saveOwnAddress(_ value: String) async -> Bool {
        do {
            let own = value.trimmingCharacters(in: .whitespaces)
            status = try await APIClient.shared.updateRemoteSettings(publicBaseURL: own)
            if !own.isEmpty, status?.enabled != true {
                status = try await APIClient.shared.updateRemoteSettings(enabled: true)
            }
            await refresh(probe: true)
            return true
        } catch {
            problem = Copy.ConnectApps.ownAddressFailed
            return false
        }
    }

    /// What the connector needs to be on before an app can reach it: the address answers, but the switch is off.
    func turnOnIfReachable() async {
        guard status?.enabled != true, funnel?.isOpen == true || status?.publicBaseUrl != nil else { return }
        await setEnabled(true)
    }

    func rotate(_ connector: RemoteConnector) async {
        do {
            rotated = try await APIClient.shared.rotateRemoteConnector(id: connector.id)
            await refreshConnectors()
        } catch {
            problem = Copy.ConnectApps.couldNotRotate(connector.label, error.localizedDescription)
        }
    }

    func revoke(_ connector: RemoteConnector) async {
        do {
            _ = try await APIClient.shared.revokeRemoteConnector(id: connector.id)
            await refreshConnectors()
        } catch {
            problem = Copy.ConnectApps.couldNotRevoke(connector.label, error.localizedDescription)
        }
    }

    func denyAll() async {
        do {
            try await APIClient.shared.denyAllRemoteSignIns()
        } catch {
            problem = Copy.ConnectApps.couldNotDeny(error.localizedDescription)
        }
        await refreshSignIns()
    }
}
