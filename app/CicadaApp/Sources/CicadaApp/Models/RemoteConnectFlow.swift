import Foundation
import CicadaUI

/// Connect claude.ai and ChatGPT (owner 2026-12-01: "the simplest UI for the user to do it"): three steps, each with at
/// most one thing to press. Pure, so every state is tested (`RemoteConnectFlowTests`); the view only draws it.
///
/// 1. Tailscale on this Mac: get it, open it or sign in — the only steps that are Tailscale's own app.
/// 2. A public address: *Turn on* runs exactly the command the backend shows (ruling 59). If the tailnet has not
///    allowed Funnel yet, that click comes back with the approve link Tailscale itself printed; the person opens it,
///    approves, and the page finishes the same click once Tailscale says it is allowed.
/// 3. Add it to Claude or ChatGPT: the address to paste, the two places to paste it, then the code their sign-in shows.
enum RemoteConnectFlow {
    enum Phase: Equatable { case done, current, later }

    enum Action: Equatable {
        case getTailscale
        case openTailscale
        case updateTailscale
        case checkAgain
        /// Runs exactly this command, as `POST /remote/funnel` checks it against what it shows now.
        case turnOn(command: String)
        /// Tailscale's own approve page, as it printed it (only a Tailscale host, `RemoteFunnel.fixLink`).
        case approve(URL)
        case openApps
    }

    enum Tone: Equatable { case normal, warning }

    struct Step: Equatable, Identifiable {
        let id: Int
        let title: String
        let phase: Phase
        var detail: String? = nil
        var tone: Tone = .normal
        var action: Action? = nil
        /// Waiting on something the page cannot press: a check under way.
        var busy = false
    }

    /// The address apps reach, once it answered: the public address opened here, else the person's own.
    static func base(status: RemoteStatus?, funnel: RemoteFunnel?) -> String? {
        if let own = status?.publicBaseUrl { return status?.reachable == true ? own : nil }
        guard funnel?.isOpen == true, funnel?.answers == true else { return nil }
        return funnel?.url
    }

    /// What to paste into the app: the address plus `/mcp`.
    static func serverURL(status: RemoteStatus?, funnel: RemoteFunnel?) -> String? {
        base(status: status, funnel: funnel).map { $0.hasSuffix("/") ? "\($0)mcp" : "\($0)/mcp" }
    }

    static func ready(status: RemoteStatus?, funnel: RemoteFunnel?) -> Bool {
        status?.enabled == true && serverURL(status: status, funnel: funnel) != nil
    }

    /// The card's one word: Ready, else Off once an app was connected (it is set up, just not reachable now).
    static func statusWord(status: RemoteStatus?, funnel: RemoteFunnel?, connected: [String]) -> String {
        if ready(status: status, funnel: funnel) { return Copy.RemoteConnect.ready }
        return connected.isEmpty ? Copy.RemoteConnect.notSetUp : Copy.Status.off
    }

    /// The apps signed in and still connected, by name, in the order they first connected. An app that did not say
    /// who it is (`other`, an unverified registration) is never named: it is "An app".
    static func connectedApps(_ connectors: [RemoteConnector]) -> [String] {
        var names: [String] = []
        for c in connectors.sorted(by: { $0.createdAt < $1.createdAt }) where c.isActive && c.signedIn {
            let name = c.remoteApp == .other ? Copy.RemoteConnect.anApp : c.remoteApp.name
            if !names.contains(name) { names.append(name) }
        }
        if names.count > 1, let i = names.firstIndex(of: Copy.RemoteConnect.anApp) {
            names[i] = Copy.RemoteConnect.anotherApp
            names.append(names.remove(at: i))
        }
        return names
    }

    /// The steps for what the backend says now. `approveURL` is the link the last click came back with, kept until
    /// Tailscale says Funnel is allowed. `checking` is a click or a check under way.
    static func steps(status: RemoteStatus?, funnel: RemoteFunnel?, approveURL: URL?,
                      connected: [String]) -> [Step] {
        let words = Copy.RemoteConnect.self
        var out: [Step] = []
        let own = status?.publicBaseUrl
        var addressDone = false

        if let own {
            // An address of their own (ngrok, a domain): Tailscale is not part of it.
            switch status?.reachable {
            case .some(true):
                out.append(Step(id: 2, title: words.address, phase: .done, detail: own))
                addressDone = status?.enabled == true
            case .some(false):
                out.append(Step(id: 2, title: words.address, phase: .current, detail: words.ownSilent(own),
                                tone: .warning, action: .checkAgain))
            case .none:
                out.append(Step(id: 2, title: words.address, phase: .current, detail: words.checking, busy: true))
            }
        } else {
            let tailscale = tailscaleStep(funnel)
            out.append(tailscale)
            out.append(addressStep(funnel, enabled: status?.enabled == true, approveURL: approveURL,
                                   after: tailscale.phase == .done))
            addressDone = out.last?.phase == .done
        }

        if !addressDone {
            out.append(Step(id: 3, title: words.apps, phase: .later))
        } else if connected.isEmpty {
            out.append(Step(id: 3, title: words.apps, phase: .current, detail: words.appsHow, action: .openApps))
        } else {
            out.append(Step(id: 3, title: words.apps, phase: .done, detail: words.connected(connected),
                            action: .openApps))
        }
        return out
    }

    private static func tailscaleStep(_ funnel: RemoteFunnel?) -> Step {
        let words = Copy.RemoteConnect.self
        guard let funnel else {
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.checking, busy: true)
        }
        switch funnel.step {
        case "install":
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.install, action: .getTailscale)
        case "open", "turn-on":
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.open, action: .openTailscale)
        case "sign-in":
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.signIn, action: .openTailscale)
        case "update":
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.update, action: .updateTailscale)
        case "unknown":
            return Step(id: 1, title: words.tailscale, phase: .current, detail: words.noAnswer, tone: .warning,
                        action: .checkAgain)
        default:
            return Step(id: 1, title: words.tailscale, phase: .done, detail: words.signedIn)
        }
    }

    private static func addressStep(_ funnel: RemoteFunnel?, enabled: Bool, approveURL: URL?, after: Bool) -> Step {
        let words = Copy.RemoteConnect.self
        guard after, let funnel else { return Step(id: 2, title: words.address, phase: .later) }
        switch funnel.step {
        case "off":
            guard let command = funnel.command else {
                return Step(id: 2, title: words.address, phase: .current, detail: funnel.message, tone: .warning)
            }
            if let approveURL, funnel.allowed != true {
                return Step(id: 2, title: words.address, phase: .current, detail: words.approve,
                            action: .approve(approveURL))
            }
            return Step(id: 2, title: words.address, phase: .current,
                        detail: funnel.allowed == false ? words.askOnce
                            : funnel.namePublic == true ? nil : words.certificate,
                        action: .turnOn(command: command))
        case "on":
            if !enabled {
                // Open with the connector off: what answers there is said below the card, with its off.
                return Step(id: 2, title: words.address, phase: .current, detail: funnel.message, tone: .warning)
            }
            switch funnel.answers {
            case .some(true) where funnel.url != nil:
                return Step(id: 2, title: words.address, phase: .done, detail: funnel.url)
            case .some(false):
                return Step(id: 2, title: words.address, phase: .current, detail: funnel.message ?? words.notYet,
                            tone: .warning, action: .checkAgain)
            default:
                return Step(id: 2, title: words.address, phase: .current, detail: words.checking, busy: true)
            }
        default:
            // taken, port, terminal, address: the backend's own sentence, which names the fix.
            return Step(id: 2, title: words.address, phase: .current, detail: funnel.message, tone: .warning,
                        action: .checkAgain)
        }
    }
}
