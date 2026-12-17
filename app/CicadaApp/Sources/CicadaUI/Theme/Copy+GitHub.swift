import Foundation

/// G230 — repositories on the graph: connecting GitHub, the Sources panel, a repository page's card and a project's
/// repositories. Plain words; GitHub is named because it is the source the person connects, never as the one doing a
/// job of Cicada's.
extension Copy {
    public enum GitHub {
        // Connecting (owner 2026-11-03: "cant we just do oauth? like a connect?").
        public static let connect = "Connect GitHub"
        // G252 — what agents read of the person's GitHub through Cicada, and the clones kept for them.
        public static let accessTitle = "Read by agents"
        public static func accessEmpty(_ days: Int) -> String {
            "No agent has read your GitHub through Cicada in the last \(days) days."
        }
        public static func accessHelp(_ days: Int) -> String {
            "Each time an agent read your GitHub through Cicada: what it opened, never what it saw. Kept \(days) days."
        }
        public static func accessOp(_ op: String, target: String, repo: String) -> String {
            let name = repo.split(separator: "/").last.map(String.init) ?? repo
            switch op {
            case "repos": return "Listed your repositories"
            case "tree": return target.isEmpty ? "Listed \(name)" : "Listed \(target) in \(name)"
            case "file": return "Read \(target) in \(name)"
            case "issues": return "Listed issues of \(name)"
            case "issue": return "Read issue #\(target) of \(name)"
            case "pulls": return "Listed pull requests of \(name)"
            case "pull": return "Read pull request #\(target) of \(name)"
            case "clone": return "Cloned \(name)"
            default: return name.isEmpty ? op : "\(op) \(name)"
            }
        }
        public static func accessOutcome(_ outcome: String) -> String? {
            switch outcome {
            case "read", "": return nil
            case "not_found": return "not visible to Cicada"
            case "no_permission": return "needs a permission"
            case "rate_limited": return "GitHub asked to wait"
            case "signed_out": return "signed out"
            case "too_large": return "too large"
            case "bad_request": return "refused"
            default: return "didn't work"
            }
        }
        public static func clonesLine(_ count: Int, size: String) -> String {
            count == 1 ? "1 clone kept for agents · \(size)" : "\(count) clones kept for agents · \(size)"
        }
        public static func clonesHelp(_ days: Int) -> String {
            "Shallow copies agents work in, in Cicada's own folder. One unused for \(days) days is removed."
        }
        public static let removeClones = "Remove clones"
        public static let connectHelp = "Shows a code to enter on GitHub. Nothing to make or paste."
        public static let reads = "Read-only: your repositories, each with its README, and the ones you starred."
        public static let notSetUp = "Connecting with GitHub isn't set up in this build yet."
        public static let enterCode = "Enter this code on GitHub"
        public static let openGitHub = "Open GitHub"
        public static let copyCode = "Copy"
        public static let copied = "Copied"
        public static let waiting = "Waiting for you to approve on GitHub…"
        public static let cancel = "Cancel"
        public static func expiresIn(_ minutes: Int) -> String {
            minutes <= 1 ? "About a minute left" : "\(minutes) minutes left"
        }
        public static let connected = "Connected"
        public static let signedOut = "GitHub signed Cicada out"
        public static let signedOutWhy = "Its sign-in lapsed or was removed on GitHub. Connect again to keep your repositories "
            + "in sync; nothing in your memory changes."
        public static let reconnect = "Reconnect"
        public static let connectedByToken = "Connected with a token"
        /// 2026-11-04 — the install step, one quiet row: what it adds, the button, the why on hover.
        public static let installLine = "Add your own repositories"
        public static let installHelp = "Install Cicada on your GitHub account, read-only, for all your repositories or the "
            + "ones you pick. Your stars already come in."
        public static let enterCodeStatus = "enter the code on GitHub"
        public static func codeLabel(_ code: String) -> String { "Code to enter on GitHub: \(code)" }
        public static let disconnectDetail = "Cicada forgets its access; your repository pages stay. To remove the approval "
            + "on GitHub too, open your GitHub applications."
        public static let installTitle = "Install Cicada on your GitHub account"
        public static let installWhy = "It lets Cicada read your own repositories (all of them, or the ones you pick) "
            + "read-only. Your stars already come in."
        public static let install = "Install on GitHub"
        public static let installedCheck = "I installed it"
        public static let notInstalledYet = "GitHub doesn't show Cicada installed on your account yet."
        public static let refresh = "Refresh"
        public static let disconnect = "Disconnect"
        public static let disconnected = "Disconnected. Cicada forgot its access; your repository pages stay."
        public static let revokeOnGitHub = "To remove the approval on GitHub too, open your GitHub applications."
        public static let openApplications = "Your GitHub applications"
        public static let couldNotConnect = "Couldn't reach Cicada's backend to connect. Try again in a moment."

        // The Sources panel.
        public static let couldNotRead = "Couldn't read your repositories right now."
        public static let yoursTitle = "Your repositories"
        public static let yoursIntro = "Each has its page, made on sync."
        public static let yoursEmpty = "Connect GitHub above to bring in your repositories, each as a page."
        public static let starredTitle = "Starred"
        public static func starredCount(_ n: Int) -> String {
            n == 1 ? "1 starred repository, kept as a page." : "\(UsageFormat.count(n)) starred repositories, kept as pages."
        }
        public static let open = "Open"
        public static func inProject(_ name: String) -> String { "In \(name)" }
        public static func moreProjects(_ n: Int) -> String { "+\(n)" }

        // A repository's projects, from either page (owner 2026-11-03: "a project might reference several repos").
        public static let projectsTitle = "Projects"
        public static let linkToProject = "Link to a project"
        public static let linkToProjectHelp = "Say which of your projects this repository is part of."
        public static func suggested(_ name: String) -> String { "\(name), has its name" }
        public static func sameCheckout(_ name: String) -> String { "\(name), its checkout" }
        public static let newProject = "New project from this repository"
        public static let unlink = "Unlink"
        public static func linked(_ name: String) -> String { "Linked to \(name)." }
        public static func unlinked(_ name: String) -> String { "Unlinked from \(name). Nothing links it back on its own." }
        public static func started(_ name: String) -> String { "Started your project \(name)." }
        public static let failed = "Couldn't do that right now. Try again in a moment."
        public static let byCheckout = "Linked by the checkout you work in"
        /// Ruling 106: the agent by name (`AgentName`); a repo link's record keeps none, so "an unknown agent".
        public static func byAgent(_ agent: String) -> String { "Linked by \(agent)" }
        public static let repositoriesTitle = "Repositories"
        public static let repositoriesEmpty = "No repository linked yet."
        public static let linkRepository = "Link a repository"
        public static let linkRepositoryHelp = "Add one of your repositories to this project."

        // Flags, as `Tag`s.
        public static let isPrivate = "Private"
        public static let isArchived = "Archived"
        public static let isFork = "Fork"
        public static let isPublic = "Public"

        // A repository page's card.
        public static let openOnGitHub = "Open on GitHub"
        public static let readme = "README"
        public static func starredOn(_ day: String) -> String { "You starred it \(day)" }
        public static func unstarredOn(_ day: String) -> String { "No longer starred since \(day)" }
        public static let yours = "Your repository"
        public static let youAdded = "You added it"
        public static let readmeNone = "This repository has no README."
        public static let readmeMissing = "The README hasn't been read yet. Cicada reads it when this page opens, while "
            + "previews from the web are allowed."
        public static func readmeCut(_ chars: Int) -> String {
            "The preview stops at \(UsageFormat.count(chars)) characters; the rest is on GitHub."
        }
        public static func readmeAsOf(_ day: String) -> String { "Read \(day)" }
        public static func moreTopics(_ n: Int) -> String { "+\(n)" }
    }
}
