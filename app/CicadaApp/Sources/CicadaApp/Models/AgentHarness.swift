import Foundation
import CicadaUI

/// G92 (owner 2026-12-05) — `GET /agents/harness`: *Let agents use your computer* and *Let agents use your browser*,
/// each on or off, the browser's profile, and each harness's card (its GitHub repository, the reviewed tag and commit,
/// what is installed: the Skills catalog's entry, the one place it is kept). Decoded leniently, like `/agents/browser`:
/// a backend a field behind never blanks the choices. Not a Store domain (machine state read on the page's visit).
struct AgentHarnessStatus: Decodable, Equatable {
    struct Card: Decodable, Equatable {
        struct Reviewed: Decodable, Equatable {
            var ref: String?
            var commit: String?
        }

        struct Installed: Decodable, Equatable {
            var version: String?
        }

        var id = ""
        var name = ""
        var repo = ""
        var url = ""
        var reviewed = Reviewed()
        var installed: Installed?

        init(id: String = "", name: String = "", repo: String = "", url: String = "",
             reviewed: Reviewed = Reviewed(), installed: Installed? = nil) {
            self.id = id; self.name = name; self.repo = repo; self.url = url; self.reviewed = reviewed
            self.installed = installed
        }

        enum CodingKeys: String, CodingKey { case id, name, repo, url, reviewed, installed }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            id = (try? c.decode(String.self, forKey: .id)) ?? ""
            name = (try? c.decode(String.self, forKey: .name)) ?? ""
            repo = (try? c.decode(String.self, forKey: .repo)) ?? ""
            url = (try? c.decode(String.self, forKey: .url)) ?? ""
            reviewed = (try? c.decode(Reviewed.self, forKey: .reviewed)) ?? Reviewed()
            installed = try? c.decodeIfPresent(Installed.self, forKey: .installed)
        }

        /// The repository page, opened only on the person's click; never anything but github.com.
        var link: URL? {
            guard let url = URL(string: url), url.scheme == "https", url.host == "github.com" else { return nil }
            return url
        }
    }

    struct Choice: Decodable, Equatable {
        var on = false
        var card = Card()
        var profile: AgentBrowserProfile?

        init(on: Bool = false, card: Card = Card(), profile: AgentBrowserProfile? = nil) {
            self.on = on; self.card = card; self.profile = profile
        }

        enum CodingKeys: String, CodingKey { case on, card, profile }

        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            on = (try? c.decode(Bool.self, forKey: .on)) ?? false
            card = (try? c.decode(Card.self, forKey: .card)) ?? Card()
            profile = (try? c.decode(String.self, forKey: .profile)).flatMap(AgentBrowserProfile.init(rawValue:))
        }
    }

    var computer = Choice(card: Card(id: "macos-harness", name: "macos-harness", repo: "browser-use/macos-harness",
                                     url: "https://github.com/browser-use/macos-harness"))
    var browser = Choice(card: Card(id: "browser-harness", name: "browser-harness", repo: "browser-use/browser-harness",
                                    url: "https://github.com/browser-use/browser-harness"), profile: .separate)
    var job: SkillJob?

    init() {}

    enum CodingKeys: String, CodingKey { case computer, browser, job }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let fallback = AgentHarnessStatus()
        computer = (try? c.decode(Choice.self, forKey: .computer)) ?? fallback.computer
        browser = (try? c.decode(Choice.self, forKey: .browser)) ?? fallback.browser
        job = try? c.decodeIfPresent(SkillJob.self, forKey: .job)
    }

    func choice(_ kind: AgentHarnessKind) -> Choice { kind == .computer ? computer : browser }
    var profile: AgentBrowserProfile { browser.profile ?? .separate }
}

enum AgentHarnessKind: String, CaseIterable, Identifiable {
    case computer, browser
    var id: String { rawValue }
}

/// Owner ruling 2026-12-05: a separate profile kept for agents (the default, more secure) or full access to the
/// person's own profile. The backend keeps it as the agent browser's `for_agents` switch.
enum AgentBrowserProfile: String, CaseIterable, Hashable {
    case separate, own
}

/// One step of a choice's walk-through: a macOS permission (the shared rows), or Chrome's own remote-debugging switch
/// for the person's own profile.
enum AgentHarnessStep: Hashable {
    case permission(MacPermission)
    case chromeDebugging
}

/// The decisions, pure, so onboarding and Settings > Agents draw the same steps and the rules are tested without a window.
enum AgentHarnessRules {
    /// The permissions a choice needs, in the order it walks them, and only once it is on (nothing is shown, let alone
    /// asked, for a choice that is off).
    static func steps(_ kind: AgentHarnessKind, on: Bool, profile: AgentBrowserProfile) -> [AgentHarnessStep] {
        guard on else { return [] }
        switch kind {
        case .computer: return [.permission(.accessibility), .permission(.screenRecording), .permission(.systemEvents)]
        // The separate profile needs no macOS permission: its own Chrome starts with remote debugging on.
        case .browser: return profile == .own ? [.chromeDebugging] : []
        }
    }

    static func permissions(_ steps: [AgentHarnessStep]) -> [MacPermission] {
        steps.compactMap { if case .permission(let p) = $0 { p } else { nil } }
    }

    /// The app's own home (`HOME`), so a copy run on a scratch home never looks at, or starts anything from, the real one.
    static var home: URL {
        ProcessInfo.processInfo.environment["HOME"].map { URL(fileURLWithPath: $0) }
            ?? FileManager.default.homeDirectoryForCurrentUser
    }

    /// Chrome writes this file while its remote debugging listens: a look at whether it exists, never a read of it or
    /// of any other profile file.
    static func chromeDebuggingFile(home: URL = AgentHarnessRules.home) -> URL {
        home.appendingPathComponent("Library/Application Support/Google/Chrome/DevToolsActivePort")
    }

    static func chromeDebuggingOn(home: URL = AgentHarnessRules.home) -> Bool {
        FileManager.default.fileExists(atPath: chromeDebuggingFile(home: home).path)
    }

    static let chromeDebuggingPage = URL(string: "chrome://inspect/#remote-debugging")

    /// The card's version line: what is installed, else nothing (the card is then only the link).
    static func installedLine(_ card: AgentHarnessStatus.Card) -> String? {
        guard let installed = card.installed else { return nil }
        return Copy.AgentHarness.installed(installed.version, reviewed: card.reviewed.commit)
    }
}
