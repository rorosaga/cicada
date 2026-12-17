import Darwin
import Foundation
import SQLite3
import CicadaUI

/// G250 (owner 2026-12-01: "when i allow, it should see if any logged in cookies … already exist and use that") — carries
/// the person's sign-ins to the sites agents read over from their everyday Google Chrome into the browser kept for agents,
/// on their *Allow*, so they sign in nowhere twice.
///
/// **Rows, never values.** Chrome encrypts each cookie with the "Chrome Safe Storage" Keychain key; this copies the
/// encrypted rows inside SQLite (`INSERT … SELECT`) and never decrypts, reads or holds a value, so there is no Keychain
/// prompt. The browser kept for agents opens them because every start, once allowed, turns off Chrome's per-folder key
/// (`agent_browser.CARRY_FEATURE`); started without it, Chrome deletes them.
///
/// **Only the sites agents read** (`AgentBrowserStatus.Site.domains`, from the backend: YouTube as `youtube.com`, never
/// `google.com`). A site with a known session cookie is replaced as a whole only when the everyday Chrome holds that
/// session (so a sign-in made in the agent browser alone is kept); a site with none is added row by row.
///
/// The app reads `~/Library` (the capture rail), on the person's click: the everyday store is read from a copy in a
/// private temporary folder, removed at once; the agent profile is written only while its browser is closed.
enum AgentBrowserCarry {
    enum Failure: Error, Equatable {
        /// No everyday Chrome profile with a cookie store on this Mac.
        case noChrome
        /// The two stores are at different Chrome versions (Chrome updated since one of them last ran).
        case versionsDiffer
        /// A store could not be opened, read or written.
        case store(String)
    }

    // MARK: Where

    /// The everyday Chrome's folder.
    static var chromeRoot: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/Google/Chrome")
    }

    /// The everyday Chrome profile's cookie store: the profile it used last (`Local State`'s `profile.last_used`), else
    /// `Default`. Nil when there is none.
    static func everydayStore(root: URL = chromeRoot) -> URL? {
        var name = "Default"
        if let data = try? Data(contentsOf: root.appendingPathComponent("Local State")),
           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let profile = json["profile"] as? [String: Any], let last = profile["last_used"] as? String,
           !last.isEmpty, !last.contains("/"), last != "..", last != "." {
            name = last
        }
        return AgentBrowserSessions.store(profile: root, profileName: name)
    }

    /// Can the browser kept for agents open what the everyday Chrome holds? Only when it is Google Chrome itself (the
    /// launcher's first choice, `agent_browser.find_browser`), the one whose Keychain key the rows are under.
    static func agentBrowserIsChrome(environment: [String: String] = ProcessInfo.processInfo.environment,
                                     exists: (String) -> Bool = { FileManager.default.fileExists(atPath: $0) }) -> Bool {
        if let chosen = environment["CICADA_AGENT_BROWSER_APP"]?.trimmingCharacters(in: .whitespaces), !chosen.isEmpty,
           chosen.hasSuffix(".app"), exists(chosen) {
            return (chosen as NSString).lastPathComponent == "Google Chrome.app"
        }
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        return exists("/Applications/Google Chrome.app") || exists(home + "/Applications/Google Chrome.app")
    }

    // MARK: The copy

    /// Copies the sites' rows from `source` (the everyday store, read from a private copy) into `target` (the agent
    /// profile's store, its browser closed). Returns the sites whose session was carried; a site with no known session
    /// cookie is never in it (nothing to check).
    static func carry(from source: URL, into target: URL, sites: [AgentBrowserStatus.Site]) throws -> Set<String> {
        let fm = FileManager.default
        let scratch = fm.temporaryDirectory.appendingPathComponent("cicada-carry-" + UUID().uuidString)
        try fm.createDirectory(at: scratch, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? fm.removeItem(at: scratch) }
        let snapshot = scratch.appendingPathComponent("Cookies")
        for suffix in ["", "-wal", "-journal"] {
            let from = URL(fileURLWithPath: source.path + suffix)
            guard fm.fileExists(atPath: from.path) else { continue }
            do { try fm.copyItem(at: from, to: URL(fileURLWithPath: snapshot.path + suffix)) } catch {
                throw Failure.store("Chrome's sign-ins could not be read")
            }
        }

        var db: OpaquePointer?
        guard sqlite3_open_v2(target.path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOMUTEX, nil) == SQLITE_OK else {
            sqlite3_close(db)
            throw Failure.store("the agent browser's sign-ins could not be opened")
        }
        defer { sqlite3_close(db) }
        sqlite3_busy_timeout(db, 3000)
        let sql = SQL(db: db)
        try sql.run("ATTACH DATABASE ? AS src", [snapshot.path])
        defer { try? sql.run("DETACH DATABASE src") }
        guard let ours = sql.text("SELECT value FROM main.meta WHERE key = 'version'"),
              let theirs = sql.text("SELECT value FROM src.meta WHERE key = 'version'") else {
            throw Failure.store("Chrome's sign-ins could not be read")
        }
        guard ours == theirs, sql.columns("main") == sql.columns("src"), !sql.columns("main").isEmpty else {
            throw Failure.versionsDiffer
        }

        var carried: Set<String> = []
        try sql.run("BEGIN IMMEDIATE")
        do {
            for site in sites where !site.domains.isEmpty {
                let (match, args) = Self.hostMatch(site.domains)
                if let session = site.session, !session.names.isEmpty {
                    let marks = Array(repeating: "?", count: session.names.count).joined(separator: ",")
                    guard sql.exists("SELECT 1 FROM src.cookies WHERE (\(match)) AND name IN (\(marks)) LIMIT 1",
                                     args + session.names) else { continue }
                    try sql.run("DELETE FROM main.cookies WHERE \(match)", args)
                    try sql.run("INSERT INTO main.cookies SELECT * FROM src.cookies WHERE \(match)", args)
                    carried.insert(site.site)
                } else {
                    try sql.run("INSERT OR REPLACE INTO main.cookies SELECT * FROM src.cookies WHERE \(match)", args)
                }
            }
            try sql.run("COMMIT")
        } catch {
            try? sql.run("ROLLBACK")
            throw error
        }
        return carried
    }

    /// Removes the sites' rows from the agent profile's store (its browser closed): the person's *Stop*.
    static func forget(in target: URL, sites: [AgentBrowserStatus.Site]) throws {
        var db: OpaquePointer?
        guard sqlite3_open_v2(target.path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOMUTEX, nil) == SQLITE_OK else {
            sqlite3_close(db)
            throw Failure.store("the agent browser's sign-ins could not be opened")
        }
        defer { sqlite3_close(db) }
        sqlite3_busy_timeout(db, 3000)
        let sql = SQL(db: db)
        for site in sites where !site.domains.isEmpty {
            let (match, args) = Self.hostMatch(site.domains)
            try sql.run("DELETE FROM main.cookies WHERE \(match)", args)
        }
    }

    /// Pure (tested): a row's `host_key` is the domain, the domain with Chrome's leading dot, or a subdomain of it.
    static func hostMatch(_ domains: [String]) -> (String, [String]) {
        let clauses = domains.map { _ in "(host_key = ? OR host_key = ? OR host_key LIKE ? ESCAPE '\\')" }
        let args = domains.flatMap { domain -> [String] in
            let escaped = domain.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "%", with: "\\%")
                .replacingOccurrences(of: "_", with: "\\_")
            return [domain, "." + domain, "%." + escaped]
        }
        return (clauses.joined(separator: " OR "), args)
    }

    // MARK: Closing the browser kept for agents

    /// The pid holding the agent profile (its `SingletonLock` names `<host>-<pid>`), when alive.
    static func profilePid(_ profile: URL) -> pid_t? {
        guard let link = try? FileManager.default.destinationOfSymbolicLink(
            atPath: profile.appendingPathComponent("SingletonLock").path),
              let last = link.split(separator: "-").last, let pid = pid_t(last) else { return nil }
        return kill(pid, 0) == 0 || errno == EPERM ? pid : nil
    }

    /// Closes the browser kept for agents through its own loopback DevTools endpoint (`Browser.close`, a clean quit that
    /// writes its cookies out) and waits for its profile to be free. True once it is (or was never) running.
    static func close(address: String, profile: URL, wait: TimeInterval = 15) async -> Bool {
        guard profilePid(profile) != nil else { return true }
        if let version = URL(string: address + "/json/version"),
           let (data, _) = try? await URLSession.shared.data(from: version),
           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let socket = (json["webSocketDebuggerUrl"] as? String).flatMap(URL.init(string:)),
           socket.host == "127.0.0.1" || socket.host == "localhost" {
            let task = URLSession.shared.webSocketTask(with: socket)
            task.resume()
            try? await task.send(.string(#"{"id":1,"method":"Browser.close"}"#))
            task.cancel(with: .normalClosure, reason: nil)
        } else if let pid = profilePid(profile) {
            kill(pid, SIGTERM)
        }
        let deadline = Date().addingTimeInterval(wait)
        while Date() < deadline {
            if profilePid(profile) == nil { return true }
            try? await Task.sleep(for: .milliseconds(250))
        }
        return profilePid(profile) == nil
    }
}

/// A few statements on one open SQLite handle, every argument bound as text.
private struct SQL {
    let db: OpaquePointer?

    private func prepare(_ text: String, _ args: [String]) throws -> OpaquePointer? {
        var statement: OpaquePointer?
        guard sqlite3_prepare_v2(db, text, -1, &statement, nil) == SQLITE_OK else {
            sqlite3_finalize(statement)
            throw AgentBrowserCarry.Failure.store("the sign-ins could not be copied")
        }
        let transient = unsafeBitCast(-1, to: sqlite3_destructor_type.self)
        for (index, arg) in args.enumerated() { sqlite3_bind_text(statement, Int32(index + 1), arg, -1, transient) }
        return statement
    }

    func run(_ text: String, _ args: [String] = []) throws {
        let statement = try prepare(text, args)
        defer { sqlite3_finalize(statement) }
        let code = sqlite3_step(statement)
        guard code == SQLITE_DONE || code == SQLITE_ROW else {
            throw AgentBrowserCarry.Failure.store("the sign-ins could not be copied")
        }
    }

    func exists(_ text: String, _ args: [String]) -> Bool {
        guard let statement = try? prepare(text, args) else { return false }
        defer { sqlite3_finalize(statement) }
        return sqlite3_step(statement) == SQLITE_ROW
    }

    func text(_ query: String) -> String? {
        guard let statement = try? prepare(query, []) else { return nil }
        defer { sqlite3_finalize(statement) }
        guard sqlite3_step(statement) == SQLITE_ROW, let value = sqlite3_column_text(statement, 0) else { return nil }
        return String(cString: value)
    }

    /// The `cookies` table's column names and types, in order, in `schema` (`main` or `src`).
    func columns(_ schema: String) -> [String] {
        guard let statement = try? prepare("PRAGMA \(schema).table_info(cookies)", []) else { return [] }
        defer { sqlite3_finalize(statement) }
        var out: [String] = []
        while sqlite3_step(statement) == SQLITE_ROW {
            let name = sqlite3_column_text(statement, 1).map { String(cString: $0) } ?? ""
            let type = sqlite3_column_text(statement, 2).map { String(cString: $0) } ?? ""
            out.append(name + " " + type)
        }
        return out
    }
}

extension AgentBrowserCarry {
    /// The whole *Allow* / *Sync again* / *Open* (once allowed) sequence, on the person's click: close the browser kept for
    /// agents if it runs, make its store exist (one start on a fresh profile), copy, start it again to show the result.
    /// `start` runs the launcher as the app's own child. Returns the sites carried, or the problem in words.
    static func sync(sites: [AgentBrowserStatus.Site], address: String, profile: URL, source: URL? = everydayStore(),
                     start: () async -> ChildProcess.Output) async -> Result<Set<String>, Failure> {
        guard let source else { return .failure(.noChrome) }
        guard await close(address: address, profile: profile) else {
            return .failure(.store("the agent browser did not close"))
        }
        func freshStart() async -> Bool {
            let out = await start()
            guard out.status == 0, !out.launchFailed, !out.timedOut else { return false }
            return await close(address: address, profile: profile)
        }
        if AgentBrowserSessions.store(profile: profile) == nil, !(await freshStart()) {
            return .failure(.store("the agent browser did not start"))
        }
        guard let target = AgentBrowserSessions.store(profile: profile) else {
            return .failure(.store("the agent browser has no sign-ins store yet"))
        }
        var outcome: Result<Set<String>, Failure>
        do { outcome = .success(try carry(from: source, into: target, sites: sites)) } catch let failure as Failure {
            outcome = .failure(failure)
        } catch { outcome = .failure(.store("the sign-ins could not be copied")) }
        if case .failure(.versionsDiffer) = outcome, await freshStart() {
            // Chrome updated since the agent browser last ran: one start brings its store up to date.
            do { outcome = .success(try carry(from: source, into: target, sites: sites)) } catch let failure as Failure {
                outcome = .failure(failure)
            } catch { outcome = .failure(.store("the sign-ins could not be copied")) }
        }
        _ = await start()
        return outcome
    }

    /// The person's *Stop*: the carried sign-ins leave the browser kept for agents; it starts again only if it was running.
    static func stop(sites: [AgentBrowserStatus.Site], address: String, profile: URL,
                     start: () async -> ChildProcess.Output) async -> Failure? {
        let wasRunning = profilePid(profile) != nil
        guard await close(address: address, profile: profile) else { return .store("the agent browser did not close") }
        var failure: Failure?
        if let target = AgentBrowserSessions.store(profile: profile) {
            do { try forget(in: target, sites: sites) } catch let error as Failure { failure = error } catch {
                failure = .store("the sign-ins could not be removed")
            }
        }
        if wasRunning { _ = await start() }
        return failure
    }

    /// The problem in words, pure (tested).
    static func why(_ failure: Failure) -> String {
        switch failure {
        case .noChrome: return Copy.AgentBrowser.noChrome
        case .versionsDiffer: return Copy.AgentBrowser.chromeUpdated
        case .store(let why): return why
        }
    }
}
