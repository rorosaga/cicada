import AppKit
import CicadaUI

/// The backend calls a local source makes — `APIClient` in the app, a fake in
/// tests (the same injection `BrowserWatcher.performSync` uses).
protocol LocalSourcesAPI: Sendable {
    func fetchFolders() async throws -> [FolderRegistration]
    func registerFolder(label: String, path: String, projectName: String,
                        authorship: [FolderAuthorshipRule]) async throws -> FolderRegistration
    func registerMeetingFolder(label: String, path: String, recorder: String?) async throws -> FolderRegistration
    func updateFolder(id: String, authorship: [FolderAuthorshipRule]) async throws -> FolderRegistration
    func removeFolder(id: String) async throws
    func syncFolder(id: String, files: [FolderUpload], deleted: [String], preview: Bool,
                    resolve: Bool) async throws -> FolderSyncResult
    func fetchWisprSettings() async throws -> WisprFlowSettings
    func saveWisprSettings(_ settings: WisprFlowSettings) async throws -> WisprFlowSettings
    func postWisprFlow(_ json: Data) async throws -> WisprFlowSyncResult
}

enum FolderWatchError: Error, LocalizedError, Equatable {
    case permissionDenied
    case missing
    var errorDescription: String? {
        switch self {
        case .permissionDenied: LocalSourceCopy.folderPermissionFix
        case .missing: LocalSourceCopy.folderMissing
        }
    }
}

/// Plain, friendly copy for the two local sources (no jargon, no numbers baked in).
enum LocalSourceCopy {
    static let folderPermissionFix =
        "Cicada can't read this folder. Allow it under System Settings → Privacy & Security → Files and Folders, then try again."
    static let folderMissing = "This folder isn't on this Mac. It may live on another computer, or it moved."
    static let folderNotWatched =
        "Cicada couldn't start watching this folder. It will try again the next time it syncs."
    static let folderNotSetUpHere = Copy.SearchFiles.folderNotSetUpHere
    static let wisprTurnedOff = "Wispr Flow is turned off. Switch it on from the Sources page."
    static let alreadySyncing = "Already syncing. Anything new will follow right after."
    static let synced = "Synced"

    /// What the scan left out, in one line (nil when nothing): the file, and why — over `FolderScanner.maxFileBytes`
    /// or not openable. The first file is named; more are counted.
    static func skipped(tooLarge: [String], unreadable: [String]) -> String? {
        let limit = ByteCountFormatter.string(fromByteCount: FolderScanner.maxFileBytes, countStyle: .file)
        switch (tooLarge.count, unreadable.count) {
        case (0, 0): return nil
        case (1, 0): return "\(name(tooLarge[0])) is over \(limit), so Cicada skipped it."
        case (0, 1): return "Cicada couldn't open \(name(unreadable[0])), so it skipped it."
        default:
            let first = tooLarge.first ?? unreadable[0]
            return "Cicada skipped \(tooLarge.count + unreadable.count) files, starting with \(name(first)): over \(limit), or not openable."
        }
    }

    private static func name(_ relpath: String) -> String { (relpath as NSString).lastPathComponent }
}

/// A folder's watch, made by the watcher — `FSEventsWatch` in the app, a stand-in
/// in tests (review r1: a stream that failed to start must not read "Watching").
typealias FolderWatchFactory = @MainActor (_ path: String, _ onChange: @escaping @MainActor () -> Void) -> FSEventsWatch?

/// G133 / G134 — the local sources the APP reads (R-F1, R-N1): every watched
/// folder of the active memory and, when turned on, Wispr Flow.
///
/// Watches are FSEvents streams (recursive, file-level — `FSEventsWatch`),
/// debounced like `BrowserWatchPolicy` and floored per source so an app that
/// writes constantly (Wispr Flow's WAL during dictation) cannot become a
/// request loop. On launch and on every bank switch `reload()` catches up: a
/// folder posts only what moved since its manifest; Wispr Flow reads past its
/// cursors. Lights are published through `BrowserWatcher.publish` (R-LS26), so
/// the Sources cards, the channel page and Integrations read "Watching" through
/// the lookups they already make.
///
/// sync_watch (9 Dec, #1318): each `CatchUpPulse` beat (5 min, and wake) catches up too, for the events FSEvents
/// lost. A folder is walked by stat against its manifest and synced only when a readable file moved; Wispr Flow is
/// read only when its database or WAL moved since the last good pass.
@MainActor
@Observable
final class LocalSourceWatcher {
    static let wisprChannel = "wispr-flow"

    private(set) var folders: [FolderRegistration] = []
    /// The folder's last failure, in words the person can act on.
    private(set) var folderErrors: [String: String] = [:]
    /// 2026-11-06 — files the last scan left out (over the size limit, or not openable), by folder: one line the row
    /// shows beside "Watching". Nil when every file was read; the scan that follows a fix clears it.
    private(set) var folderSkipped: [String: String] = [:]
    private(set) var wisprSettings = WisprFlowSettings()
    private(set) var wisprError: BrowserFileError?
    /// The last Wispr Flow pass's non-file failure (the backend refused the
    /// post), in words — so a "Sync now" outside Integrations can say what
    /// went wrong instead of "Synced" (L final review, finding 1).
    private(set) var wisprFailure: String?
    private(set) var syncing: Set<String> = []

    private let lights: BrowserWatcher
    private let api: any LocalSourcesAPI
    private let defaults: UserDefaults
    private let manifests: FolderManifestStore
    private let bookmarks: FolderBookmarks
    private let wisprRoot: URL
    private let wisprOffered: Bool
    private let debounce: Duration
    private let minimumInterval: Duration
    private let wisprDebounce: Duration
    private let wisprMinimumInterval: Duration
    private let resolveRoot: (String) -> URL?
    private var store: Store?
    private var bank = "default"
    private var streams: [String: FSEventsWatch] = [:]
    private var wisprStream: FSEventsWatch?
    private var pending: [String: Task<Void, Never>] = [:]
    private var lastStarted: [String: ContinuousClock.Instant] = [:]
    /// A change that arrived while its channel was already syncing, and whether
    /// any of those asks wanted paper details. Re-run once the sync ends (review
    /// r1: a save that lands during a slow upload must not stay stale until the
    /// next edit — the promise `tooSoon` already keeps inside the floor).
    private var dirty: [String: Bool] = [:]
    /// The bank the current `folders` were fetched for. A failed fetch after a
    /// bank switch must not keep syncing the previous bank's folders into the new
    /// one (review r1).
    private var foldersBank: String?
    private let makeWatch: FolderWatchFactory
    private let retryBase: Duration
    private var retryDelay: Duration
    private var reloadRetry: Task<Void, Never>?
    /// sync_watch — Wispr Flow's database and WAL stat signature when the last good pass began. Nil until one succeeds.
    private var wisprSignature: [Double]?
    /// sync_watch — folder and Wispr Flow passes that began, for the tests that prove a quiet beat reads nothing.
    private(set) var passesStarted = 0

    init(lights: BrowserWatcher,
         api: any LocalSourcesAPI = APIClient.shared,
         defaults: UserDefaults = .standard,
         manifests: FolderManifestStore = .standard,
         wisprRoot: URL = WisprFlowReader.standardRoot,
         wisprOffered: Bool = SourceCatalog.wisprOffered,
         debounce: Duration = BrowserWatchPolicy.debounce,
         minimumInterval: Duration = BrowserWatchPolicy.minimumInterval,
         wisprDebounce: Duration = .seconds(30),
         wisprMinimumInterval: Duration = .seconds(300),
         retryDelay: Duration = .seconds(2),
         resolveRoot: ((String) -> URL?)? = nil,
         makeWatch: FolderWatchFactory? = nil,
         pulse: CatchUpPulse? = nil) {
        self.lights = lights
        self.api = api
        self.defaults = defaults
        self.manifests = manifests
        let bookmarks = FolderBookmarks(defaults: defaults)
        self.bookmarks = bookmarks
        self.wisprRoot = wisprRoot
        self.wisprOffered = wisprOffered
        self.debounce = debounce
        self.minimumInterval = minimumInterval
        self.wisprDebounce = wisprDebounce
        self.wisprMinimumInterval = wisprMinimumInterval
        self.retryBase = retryDelay
        self.retryDelay = retryDelay
        self.resolveRoot = resolveRoot ?? { bookmarks.resolve($0) }
        self.makeWatch = makeWatch ?? { path, onChange in FSEventsWatch(path: path, handler: onChange) }
        (pulse ?? .shared).subscribe(self) { [weak self] _ in
            guard let self else { return }
            Task { await self.catchUp() }
        }
    }

    /// sync_watch (9 Dec, #1318) — what FSEvents never reported is read on the next beat. Each folder of the memory on
    /// screen is walked by stat against its manifest, off the main actor, and synced only when a file it would read
    /// moved or one it holds is gone; nothing is opened otherwise. Wispr Flow is read only when its database moved.
    func catchUp() async {
        if foldersBank == bank {
            for folder in folders where !syncing.contains(folder.channelId) {
                guard let root = resolveRoot(folder.id) else { continue }
                let manifest = manifests.load("\(bank)-\(folder.id)")
                let rules = CompiledFolderRules(folder)
                let moved = await Task.detached(priority: .utility) {
                    Self.folderMoved(root: root, rules: rules, manifest: manifest)
                }.value
                if moved, let latest = folders.first(where: { $0.id == folder.id }) { await syncFolder(latest, resolve: false) }
            }
        }
        if wisprReads, !syncing.contains(Self.wisprChannel),
           FileStatSignature.sqlite(WisprFlowReader(root: wisprRoot).database) != wisprSignature {
            await syncWispr()
        }
    }

    /// Whether a folder holds a change its manifest has not seen: a readable file new or moved (size or modification
    /// time), or a file the manifest holds gone. Stat only. A file over the size limit is left out (a sync skips it
    /// and never records it, so counting it would sync on every beat); so is a root that cannot be listed (the next
    /// event or Sync now says why).
    nonisolated static func folderMoved(root: URL, rules: CompiledFolderRules,
                                        manifest: [String: FolderFileSignature]) -> Bool {
        let scoped = root.startAccessingSecurityScopedResource()
        defer { if scoped { root.stopAccessingSecurityScopedResource() } }
        let walk = FolderScanner.walk(root: root, rules: rules)
        if walk.rootError != nil { return false }
        let plan = FolderScanner.candidates(current: walk.files, manifest: manifest, unlisted: walk.unlisted)
        if !plan.deleted.isEmpty { return true }
        return plan.changed.contains { (walk.files[$0]?.size ?? 0) <= FolderScanner.maxFileBytes }
    }

    /// The reader runs only while Wispr Flow is on offer and turned on. Off the offer, a turned-on setting and the cursor
    /// stay as they are (`SourceCatalog.wisprOffered`), so nothing is read now and nothing is re-read if it returns.
    private var wisprReads: Bool { wisprOffered && wisprSettings.enabled }

    /// Wispr Flow is on this Mac — the Integrations row only offers what exists.
    var wisprInstalled: Bool { FileManager.default.fileExists(atPath: WisprFlowReader(root: wisprRoot).database.path) }

    /// G95 (2026-11-03) — Hex (anoma.ly/hex) is on this Mac: the Sources page offers its meeting folder then.
    nonisolated static let hexBundleId = "anomaly.hex"
    /// A LaunchServices lookup, so it is asked on each reload (launch, bank switch), never per view body.
    private(set) var hexInstalled = false
    /// 2026-11-04 (owner: "I deleted Whisperflow today, and the app should have detected that and say that it
    /// disconnected or that's off") — whether the Wispr Flow APP is on this Mac. `wisprInstalled` reads its database,
    /// which stays in `~/Library` after the app is removed, so it cannot tell. Asked of LaunchServices on each reload
    /// and each time the Sources page opens (`refreshInstalledApps`), never per view body. True until first asked, so a
    /// row never flashes "not installed" at launch.
    private(set) var wisprAppInstalled = true
    nonisolated static let wisprBundleId = "com.electron.wispr-flow"

    /// The catalogue entries whose app was removed from this Mac (`SourceCatalog.rows(notInstalled:)`): Wispr Flow
    /// once its app is gone. A Hex folder keeps being read without Hex, so Hex is never one.
    var missingApps: Set<String> { wisprAppInstalled ? [] : [SourceCatalog.wisprChannel] }

    /// Ask LaunchServices again which recorders' apps are here, off the main actor (a lookup can touch the disk).
    func refreshInstalledApps() async {
        let (wispr, hex) = await Task.detached(priority: .utility) {
            (NSWorkspace.shared.urlForApplication(withBundleIdentifier: Self.wisprBundleId) != nil,
             NSWorkspace.shared.urlForApplication(withBundleIdentifier: Self.hexBundleId) != nil)
        }.value
        if wisprAppInstalled != wispr { wisprAppInstalled = wispr }
        if hexInstalled != hex { hexInstalled = hex }
    }
    /// The Hex meetings folder: Hex's own `meetings.output_folder` setting when the person chose one in Hex, else Hex's
    /// default (Documents › Hex Meetings, its docs: "none uses ~/Documents/Hex Meetings"). The app reads that one key of
    /// Hex's settings file under `~/Library` (the app reads `~/Library`, never the backend); nothing else of it.
    static func hexMeetingsFolder(home: URL = FileManager.default.homeDirectoryForCurrentUser) -> URL {
        let settings = home.appendingPathComponent("Library/Application Support/hex/settings.json")
        if let data = try? Data(contentsOf: settings), data.count < 1_000_000,
           let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let meetings = root["meetings"] as? [String: Any],
           let chosen = (meetings["output_folder"] as? String)?.trimmingCharacters(in: .whitespaces), !chosen.isEmpty {
            let path = (chosen as NSString).expandingTildeInPath
            if path.hasPrefix("/") { return URL(fileURLWithPath: path, isDirectory: true) }
        }
        return home.appendingPathComponent("Documents/Hex Meetings", isDirectory: true)
    }

    /// Whether a registered folder can be reached from this Mac at all.
    func isOnThisMac(_ folder: FolderRegistration) -> Bool { resolveRoot(folder.id) != nil }

    /// Where a registered folder is on this Mac, for Manage's "Choose a subfolder…" (R-HS17).
    func root(of folder: FolderRegistration) -> URL? { resolveRoot(folder.id) }

    /// A watched folder's top-level subfolders, for Manage's checklist (R-HS17). The app reads the
    /// folder — the backend never opens it (G133) — through its security-scoped bookmark; names only.
    func subfolders(of folder: FolderRegistration) -> [String] {
        guard let root = resolveRoot(folder.id) else { return [] }
        let scoped = root.startAccessingSecurityScopedResource()
        defer { if scoped { root.stopAccessingSecurityScopedResource() } }
        return AgentFolders.subfolders(in: root)
    }

    // MARK: Lifecycle

    func start(store: Store) {
        self.store = store
        Task { await reload() }
    }

    /// Re-read the active memory's folders and Wispr Flow settings, re-arm every
    /// watch, and catch up on anything that changed while the app was closed.
    func reload() async {
        await reload(bank: store?.bank ?? bank)
    }

    /// `reload()` for a named bank — the seam a test switches banks through.
    func reload(bank newBank: String) async {
        bank = newBank
        hexInstalled = NSWorkspace.shared.urlForApplication(withBundleIdentifier: Self.hexBundleId) != nil
        wisprAppInstalled = NSWorkspace.shared.urlForApplication(withBundleIdentifier: Self.wisprBundleId) != nil
        do {
            folders = try await api.fetchFolders()
            foldersBank = newBank
            retryDelay = retryBase
        } catch {
            // The backend may still be starting (a spawned child takes seconds) or be
            // briefly down: ask again, backing off to a minute, instead of leaving every
            // folder unwatched until the next bank switch.
            scheduleReload()
            // Last-known-good is right for the SAME bank; after a switch it would arm
            // the old bank's folders and post them, under a fresh manifest key, into
            // the new one (review r1).
            if foldersBank != newBank {
                folders = []
                foldersBank = nil
            }
        }
        wisprSettings = (try? await api.fetchWisprSettings()) ?? wisprSettings
        arm()
        for folder in folders { await syncFolder(folder, resolve: false) }
        if wisprReads { await syncWispr() }
    }

    private func scheduleReload() {
        reloadRetry?.cancel()
        let delay = retryDelay
        retryDelay = min(retryDelay * 2, .seconds(60))
        reloadRetry = Task { [weak self] in
            try? await Task.sleep(for: delay)
            guard !Task.isCancelled else { return }
            await self?.reload()
        }
    }

    private func arm() {
        for (id, stream) in streams where !folders.contains(where: { $0.id == id }) {
            stream.stop()
            streams[id] = nil
            // A folder that left (removed, or another bank's) takes its light with it.
            lights.publish(nil, error: nil, for: "folder:\(id)")
            folderErrors[id] = nil
        }
        for folder in folders where streams[folder.id] == nil {
            guard let root = resolveRoot(folder.id) else {
                lights.publish(nil, error: nil, for: folder.channelId)
                continue
            }
            // Held for the process: a watch needs its folder for as long as it runs.
            let scoped = root.startAccessingSecurityScopedResource()
            let id = folder.id
            if let stream = makeWatch(root.path, { [weak self] in self?.folderChanged(id) }) {
                streams[id] = stream
                lights.publish(.watching, error: nil, for: folder.channelId)
            } else {
                // No stream, no "Watching" (review r1): `stale` is the light for a watch
                // that is not armed. The next sync or reload arms it again.
                if scoped { root.stopAccessingSecurityScopedResource() }
                folderErrors[id] = LocalSourceCopy.folderNotWatched
                lights.publish(.stale, error: nil, for: folder.channelId)
            }
        }
        if wisprReads, wisprStream == nil, FileManager.default.fileExists(atPath: wisprRoot.path) {
            wisprStream = FSEventsWatch(path: wisprRoot.path) { [weak self] in self?.wisprChanged() }
        } else if !wisprReads {
            wisprStream?.stop()
            wisprStream = nil
            lights.publish(nil, error: nil, for: Self.wisprChannel)
        }
    }

    private func folderChanged(_ id: String) {
        pending[id]?.cancel()
        pending[id] = Task { [weak self] in
            try? await Task.sleep(for: self?.debounce ?? .seconds(1))
            guard !Task.isCancelled, let self, let folder = self.folders.first(where: { $0.id == id }) else { return }
            await self.syncFolder(folder, resolve: false)
        }
    }

    private func wisprChanged() {
        pending[Self.wisprChannel]?.cancel()
        pending[Self.wisprChannel] = Task { [weak self] in
            try? await Task.sleep(for: self?.wisprDebounce ?? .seconds(30))
            guard !Task.isCancelled, let self else { return }
            await self.syncWispr()
        }
    }

    /// Inside the floor, the change is not dropped: it is re-tried when the floor
    /// ends (a save burst must not leave a file stale until the next edit).
    private func tooSoon(_ channel: String, floor: Duration, retry: @escaping @MainActor () async -> Void) -> Bool {
        guard let started = lastStarted[channel], ContinuousClock.now - started < floor else { return false }
        let wait = floor - (ContinuousClock.now - started)
        pending[channel]?.cancel()
        pending[channel] = Task {
            try? await Task.sleep(for: wait)
            guard !Task.isCancelled else { return }
            await retry()
        }
        return true
    }

    // MARK: Folders (G133)

    func syncFolder(_ folder: FolderRegistration, resolve: Bool) async {
        let channel = folder.channelId
        guard let root = resolveRoot(folder.id) else { return }
        if syncing.contains(channel) {
            dirty[channel] = (dirty[channel] ?? false) || resolve
            return
        }
        if tooSoon(channel, floor: minimumInterval, retry: { [weak self] in await self?.syncFolder(folder, resolve: resolve) }) {
            return
        }
        syncing.insert(channel)
        lastStarted[channel] = .now
        passesStarted += 1
        lights.publish(.syncing, error: nil, for: channel)
        // G183(d): every batch of this scan names the bank whose folders and manifest it read — a scan that outlives
        // a switch is refused by the server, never written into the other bank.
        let origin = bank
        await BankScope.bound(to: origin) { await runFolderSync(folder, root: root, resolve: resolve) }
        syncing.remove(channel)
        guard let again = dirty.removeValue(forKey: channel),
              let latest = folders.first(where: { $0.id == folder.id }) else { return }
        // A "Sync now" that landed mid-sync keeps its promise to skip the floor.
        if again { lastStarted[channel] = nil }
        await syncFolder(latest, resolve: again)
    }

    /// The light a folder settles on after a good sync: "Watching" only while a
    /// stream really runs (review r1).
    private func settle(_ folder: FolderRegistration) {
        if streams[folder.id] == nil { arm() }
        if streams[folder.id] != nil {
            folderErrors[folder.id] = nil
            lights.publish(.watching, error: nil, for: folder.channelId)
        } else if resolveRoot(folder.id) != nil {
            folderErrors[folder.id] = LocalSourceCopy.folderNotWatched
            lights.publish(.stale, error: nil, for: folder.channelId)
        }
    }

    private func runFolderSync(_ folder: FolderRegistration, root: URL, resolve: Bool) async {
        let channel = folder.channelId
        let key = "\(bank)-\(folder.id)"
        let manifest = manifests.load(key)
        let rules = CompiledFolderRules(folder)
        let (walkError, read, deleted) = await Task.detached(priority: .utility)
            { () -> (FolderWalkError?, FolderReadResult, [String]) in
            let walk = FolderScanner.walk(root: root, rules: rules)
            // A root the app cannot list proves nothing about its files: read and
            // post nothing, above all no deletions (review r1).
            if let error = walk.rootError { return (error, FolderReadResult(), []) }
            let plan = FolderScanner.candidates(current: walk.files, manifest: manifest, unlisted: walk.unlisted)
            return (nil, FolderScanner.readUploads(root: root, changed: plan.changed, current: walk.files,
                                                   manifest: manifest),
                    plan.deleted)
        }.value
        if walkError == .permissionDenied || read.permissionDenied {
            folderErrors[folder.id] = LocalSourceCopy.folderPermissionFix
            lights.publish(.failed, error: nil, for: channel)
            return
        }
        if walkError == .unreachable {
            folderErrors[folder.id] = LocalSourceCopy.folderMissing
            lights.publish(.failed, error: nil, for: channel)
            return
        }
        folderSkipped[folder.id] = LocalSourceCopy.skipped(tooLarge: read.tooLarge, unreadable: read.unreadable)
        var next = manifest
        for (rel, signature) in read.touched { next[rel] = signature }
        do {
            let batches = FolderScanner.batches(read.uploads)
            var resend: [String] = []
            if batches.isEmpty, !deleted.isEmpty || resolve {
                resend += try await api.syncFolder(id: folder.id, files: [], deleted: deleted, preview: false,
                                                   resolve: resolve).resend
            }
            for (i, batch) in batches.enumerated() {
                resend += try await api.syncFolder(id: folder.id, files: batch, deleted: i == 0 ? deleted : [],
                                                   preview: false, resolve: resolve && i == batches.count - 1).resend
                for upload in batch {
                    next[upload.relpath] = FolderFileSignature(size: upload.size, modified: upload.mtime, sha256: upload.sha256)
                }
                manifests.save(next, for: key)
            }
            for rel in deleted { next.removeValue(forKey: rel) }
            manifests.save(next, for: key)
            // G104 slice 3: a meeting whose held file was deleted while another copy remains asks for that copy again,
            // on this same pass (a path that cannot be read is named as deleted, never asked twice).
            if !resend.isEmpty {
                let id = folder.id, api = self.api
                try await FolderScanner.answerResends(resend, root: root, manifest: &next) { files, gone in
                    try await api.syncFolder(id: id, files: files, deleted: gone, preview: false, resolve: false).resend
                }
                manifests.save(next, for: key)
            }
            settle(folder)
            if !read.uploads.isEmpty || !deleted.isEmpty {
                await store?.refresh([.channels, .sourcesOverview, .sources, .status, .inbox])
            }
        } catch {
            folderErrors[folder.id] = AddSourceSheet.friendlyError(error)
            lights.publish(.failed, error: nil, for: channel)
        }
    }

    /// "Sync now": skip the floor, and ask the backend for paper details (R-LS18).
    func syncNow(_ folder: FolderRegistration) async {
        lastStarted[folder.channelId] = nil
        await syncFolder(folder, resolve: true)
    }

    /// "Sync now" from a surface that only knows the channel id — the Sources
    /// card, the source page, the Feed strip (L final review, finding 1). The
    /// same `syncNow(_:)` the Integrations row runs, plus an honest one-line
    /// result: the watcher records a failure rather than throwing it, so the
    /// recorded error is what this reports.
    func syncNow(folderId id: String) async throws -> String {
        guard let folder = folders.first(where: { $0.id == id }) else {
            throw BrowserImportActions.ImportActionError.failed(LocalSourceCopy.folderNotSetUpHere)
        }
        guard isOnThisMac(folder) else { throw FolderWatchError.missing }
        if syncing.contains(folder.channelId) {
            // `syncFolder` marks it dirty and re-runs once this pass ends.
            await syncNow(folder)
            return LocalSourceCopy.alreadySyncing
        }
        await syncNow(folder)
        switch folderErrors[folder.id] {
        case nil: return LocalSourceCopy.synced
        // `settle` records a watch that would not start AFTER a good sync: the
        // files went through, so this is a note, not a failure.
        case LocalSourceCopy.folderNotWatched?: return "\(LocalSourceCopy.synced). \(LocalSourceCopy.folderNotWatched)"
        case let error?: throw BrowserImportActions.ImportActionError.failed(error)
        }
    }

    /// Register a folder the person picked, and remember where it is on this Mac.
    func addFolder(url: URL, label: String, projectName: String, agentGlobs: [String]) async throws -> FolderRegistration {
        let rules = agentGlobs.map { FolderAuthorshipRule(glob: $0, authorship: "agent") }
        let folder = try await api.registerFolder(label: label, path: url.path, projectName: projectName,
                                                  authorship: rules)
        bookmarks.save(url, for: folder.id)
        folders = (try? await api.fetchFolders()) ?? (folders.filter { $0.id != folder.id } + [folder])
        return folder
    }

    /// G95 — register a folder of meeting transcripts the person picked (Hex's, or any recorder's), and remember it.
    func addMeetingFolder(url: URL, label: String, recorder: String?) async throws -> FolderRegistration {
        let folder = try await api.registerMeetingFolder(label: label, path: url.path, recorder: recorder)
        bookmarks.save(url, for: folder.id)
        folders = (try? await api.fetchFolders()) ?? (folders.filter { $0.id != folder.id } + [folder])
        return folder
    }

    /// 2026-11-04 (owner: "if we detect application and we press connect, we should be able to see what the folder for
    /// the transcriptions is and directly read that folder and have the view of meeting transcriptions there") — Hex's
    /// own meetings folder when it is on this Mac (`hexMeetingsFolder`: Hex's setting, else its default). Nil when no
    /// such folder exists yet. Only on the person's click: Hex's default is under Documents.
    private func hexFolderFound() -> URL? {
        let url = Self.hexMeetingsFolder()
        var isDir: ObjCBool = false
        return FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir) && isDir.boolValue ? url : nil
    }

    /// Connect Hex in one click: register the folder Hex saves meetings in and read it at once — one pass that posts
    /// each meeting once. The old way (pick the folder in an open panel, name it, *Look inside*, then *Start watching*)
    /// posted every file twice, the preview's pass and the first sync's, before the list could show a meeting.
    /// A folder already watched is read again, never registered twice (the backend answers its existing record).
    @discardableResult
    func connectHexFolder() async throws -> FolderRegistration {
        guard let url = hexFolderFound() else { throw FolderWatchError.missing }
        if let refusal = IntakeRouter.refusedRoot(of: [url]) {
            throw BrowserImportActions.ImportActionError.failed(refusal.panelText)
        }
        let folder = try await addMeetingFolder(url: url, label: url.lastPathComponent, recorder: SourceCatalog.hexId)
        await startWatching(folder)
        await store?.refresh([.channels, .sourcesOverview])
        return folder
    }

    /// What a first sync would stage — every included file, posted with `preview`.
    func preview(_ folder: FolderRegistration, root: URL) async throws -> FolderSyncResult {
        let rules = CompiledFolderRules(folder)
        let (walkError, read) = await Task.detached(priority: .userInitiated) { () -> (FolderWalkError?, FolderReadResult) in
            let walk = FolderScanner.walk(root: root, rules: rules)
            if let error = walk.rootError { return (error, FolderReadResult()) }
            return (nil, FolderScanner.readUploads(root: root, changed: walk.files.keys.sorted(), current: walk.files,
                                                   manifest: [:]))
        }.value
        if walkError == .permissionDenied || read.permissionDenied { throw FolderWatchError.permissionDenied }
        if walkError == .unreachable { throw FolderWatchError.missing }
        var total = FolderSyncResult()
        total.preview = true
        for batch in FolderScanner.batches(read.uploads) {
            total.add(try await api.syncFolder(id: folder.id, files: batch, deleted: [], preview: true, resolve: false))
        }
        return total
    }

    /// Arm the new folder's watch and run its first real sync, details included.
    func startWatching(_ folder: FolderRegistration) async {
        arm()
        await syncFolder(folder, resolve: true)
    }

    func removeFolder(_ folder: FolderRegistration) async throws {
        try await api.removeFolder(id: folder.id)
        streams[folder.id]?.stop()
        streams[folder.id] = nil
        bookmarks.remove(folder.id)
        manifests.remove("\(bank)-\(folder.id)")
        lights.publish(nil, error: nil, for: folder.channelId)
        folders.removeAll { $0.id == folder.id }
        folderErrors[folder.id] = nil
        folderSkipped[folder.id] = nil
        await store?.refresh([.channels, .sourcesOverview])
    }

    /// A changed "written by an agent" rule re-posts every file, so the backend can
    /// re-attribute them (R-LS10): the manifest is dropped, nothing else.
    ///
    /// Returns once the rule is saved; the re-read runs on its own (DS-3b final review, finding 1).
    /// Manage became a modal sheet, and a full walk-read-upload of a large vault can take minutes —
    /// awaiting it held the whole sheet, its × included, under `.disabled(busy)`. The row's light
    /// already says "syncing" while the re-read runs, and a failure lands on it as before.
    func updateAgentGlobs(_ folder: FolderRegistration, globs: [String]) async throws {
        let updated = try await api.updateFolder(
            id: folder.id, authorship: globs.map { FolderAuthorshipRule(glob: $0, authorship: "agent") })
        if let i = folders.firstIndex(where: { $0.id == folder.id }) { folders[i] = updated }
        manifests.remove("\(bank)-\(folder.id)")
        lastStarted[folder.channelId] = nil
        Task { await self.syncFolder(updated, resolve: false) }
    }

    // MARK: Wispr Flow (G134)

    private var cursorKey: String { ServerConnection.current.scoped("cicada.wisprFlow.cursor.\(bank)") }  // G181 phase 3

    private func loadCursor() -> WisprFlowCursor {
        guard let data = defaults.data(forKey: cursorKey) else { return WisprFlowCursor() }
        return (try? JSONDecoder().decode(WisprFlowCursor.self, from: data)) ?? WisprFlowCursor()
    }

    private func saveCursor(_ cursor: WisprFlowCursor) {
        if let data = try? JSONEncoder().encode(cursor) { defaults.set(data, forKey: cursorKey) }
    }

    /// Turn the source on or off, or change what it reads. A new "your name in
    /// meetings" list re-reads every meeting so past transcripts credit the
    /// person too (a one-time re-read, disclosed in G134).
    func setWispr(_ settings: WisprFlowSettings) async throws {
        let previous = wisprSettings
        wisprSettings = try await api.saveWisprSettings(settings)
        if wisprSettings.ownerSpeakerNames != previous.ownerSpeakerNames {
            var cursor = loadCursor()
            cursor.meetings = nil
            saveCursor(cursor)
        }
        arm()
        if wisprReads {
            lastStarted[Self.wisprChannel] = nil
            await syncWispr()
        }
        await store?.refresh([.channels, .sourcesOverview])
    }

    /// "Sync now" on the Wispr Flow row: skip the floor.
    func syncWisprNow() async {
        lastStarted[Self.wisprChannel] = nil
        await syncWispr()
    }

    /// `syncWisprNow()` for a surface outside Integrations, with the result in
    /// words (L final review, finding 1). A source that is turned off says so
    /// instead of reporting a sync that never ran.
    func syncWisprNowReporting() async throws -> String {
        guard wisprReads else {
            throw BrowserImportActions.ImportActionError.failed(LocalSourceCopy.wisprTurnedOff)
        }
        let wasSyncing = syncing.contains(Self.wisprChannel)
        await syncWisprNow()
        if wasSyncing { return LocalSourceCopy.alreadySyncing }
        if let error = wisprError { throw error }
        if let failure = wisprFailure { throw BrowserImportActions.ImportActionError.failed(failure) }
        return LocalSourceCopy.synced
    }

    func syncWispr() async {
        let channel = Self.wisprChannel
        guard wisprReads else { return }
        if syncing.contains(channel) {
            dirty[channel] = true
            return
        }
        if tooSoon(channel, floor: wisprMinimumInterval, retry: { [weak self] in await self?.syncWispr() }) { return }
        syncing.insert(channel)
        lastStarted[channel] = .now
        passesStarted += 1
        lights.publish(.syncing, error: nil, for: channel)
        let origin = bank   // G183(d): the cursor is this bank's
        await BankScope.bound(to: origin) { await runWisprSync() }
        syncing.remove(channel)
        // A write that landed mid-pass is read now, through the floor like any other
        // change, instead of waiting for Wispr Flow's next write (review r1).
        if dirty.removeValue(forKey: channel) != nil { await syncWispr() }
    }

    private func runWisprSync() async {
        let channel = Self.wisprChannel
        let reader = WisprFlowReader(root: wisprRoot)
        let includeDictation = wisprSettings.includeDictation
        var cursor = loadCursor()
        let signature = FileStatSignature.sqlite(reader.database)   // before the read: a later write runs the next beat
        wisprSignature = nil
        do {
            var posted = false
            var reachedEnd = false
            for _ in 0..<20 {  // bounded catch-up: at most 20 batches per pass
                let since = cursor
                let pass = try await Task.detached(priority: .utility) {
                    try reader.read(since: since, includeDictation: includeDictation)
                }.value
                if pass.isEmpty { reachedEnd = true; break }
                _ = try await api.postWisprFlow(pass.json)
                cursor = pass.cursor
                saveCursor(cursor)
                posted = true
                if !pass.hasMore { reachedEnd = true; break }
            }
            // A pass stopped at its batch bound leaves rows unread: the next beat reads on.
            if reachedEnd { wisprSignature = signature }
            wisprError = nil
            wisprFailure = nil
            lights.publish(.watching, error: nil, for: channel)
            if posted { await store?.refresh([.channels, .sourcesOverview, .status]) }
        } catch let error as BrowserFileError {
            wisprError = error
            wisprFailure = nil
            if case .notReadable = error {
                lights.publish(.blocked, error: error, for: channel)
            } else {
                lights.publish(.failed, error: error, for: channel)
            }
        } catch {
            wisprError = nil
            wisprFailure = AddSourceSheet.friendlyError(error)
            lights.publish(.failed, error: nil, for: channel)
        }
    }
}
