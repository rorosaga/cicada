import Foundation
import CicadaUI

extension Copy {
    enum Intelligence {
        /// The retired Settings page's name: no row wears it since 2026-12-05 (it folded into Sleep); search still finds it.
        static let title = "Intelligence"
        /// Settings → Sleep's group headers (option A, 2026-12-05).
        static let readsWith = "Reads with"
        static let when = "When"
        /// The line under the engine in use: Ask reads on the same engine as Sleep.
        static let sleepAndAsk = "Sleep and Ask both read with this."
        /// The pay-per-use group (owner 2026-12-05): set apart from the plans, which bill against a subscription.
        static let apiGroup = "API (pay per use)"
        /// G237: the switch still being tried out, and what it costs, said before it is turned on (owner 2026-12-22).
        static let labs = "Labs"
        static let halfPriceTitle = "Half-price Sleep"
        static let halfPriceDetail = "Sleep can take hours; in one trial a night took 39. While it runs, agents can't change your memory's pages. Anthropic keeps the text it reads for up to 29 days."
        /// The `ant` sign-in row: the account type is named, and so is what it is not (the owner's own Console login).
        static let antName = "Anthropic API · signed in with Anthropic's CLI"
        static let antBilling = "Billed per use to your Anthropic Console account, not your Claude plan."
        static let inUse = "In use"
        static let auto = "Auto"
        static let useAuto = "Use Auto"
        static let plans = "Plans"
        /// G49/G50 — the person's own agent tools, each signed in through itself.
        static let ownTools = "Your agent tools"
        static let notInstalled = "Not installed"
        /// 2026-12-05 (G237): the Anthropic sign-in row while its one click works: installing `ant`, then the browser.
        static let antInstalling = "Installing Anthropic's `ant` tool from its signed release."
        static let antBrowser = "Finish signing in in your browser."

        static func antProblem(_ error: Error) -> String {
            switch error as? AntTool.Failure {
            case .checksum, .signature:
                "The download didn't match Anthropic's signed release, so nothing was installed."
            case .download, .noRelease:
                "Cicada couldn't download Anthropic's `ant` tool. Check the connection and try again."
            case .unpack, .place:
                "Cicada couldn't install `ant` in ~/.local/bin."
            case .signIn, .none:
                "The sign-in didn't finish. Try again."
            }
        }
        /// The line under a plan whose tool isn't on this Mac, beside the command to copy (backend `install_hints`).
        static let pasteInTerminal = "Paste this in Terminal."
        /// Home's First read: the plan cards say "Not installed"; this leads to the row that gives the line.
        static func installHint(_ names: [String]) -> String { "To use your \(names.joined(separator: " or ")), install it in" }
        /// ROR-52 — the app is here; the tool Sleep needs isn't, or is too old. The row's line says which.
        static let notReady = "Not ready"
        static let keys = "API keys"
        static let signIn = "Sign in"
        static let signOut = "Sign out"
        static let use = "Use"
        static let addKey = "Add key"
        static let pasteKey = "Paste the key"
        static let verify = "Verify"
        static let saveUnchecked = "Save without checking"
        static let remove = "Remove"
        static let cancel = "Cancel"
        static let local = "A model on this machine"
        static let pinned = "Fixed by this machine's setup."
        static let useHelp = "Read with this from the next cycle"

        /// "…a1b2 · secrets file · checked Oct 22" — the last four, where it lives, and when its provider accepted it.
        static func keyLine(hint: String?, store: String?, verifiedAt: String?) -> String {
            var parts: [String] = []
            if let hint, !hint.isEmpty { parts.append(hint.hasPrefix("…") ? hint : "…\(hint)") }
            switch store {
            case "environment": parts.append("environment")
            case "file": parts.append("secrets file")
            case "sealed": parts.append("sealed on this Mac")
            default: break
            }
            if let date = verifiedAt.flatMap(ISODate.parse) {
                parts.append("checked \(DayWords.day(date))")
            } else {
                parts.append("not checked")
            }
            return parts.joined(separator: " · ")
        }
    }
}
