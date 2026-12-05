import Foundation
import Observation
import WebKit
import CicadaUI

/// Settings → Storage (owner 2026-12-05: "how much storage cicada is taking and a breakdown, snappy").
///
/// Not a Store domain: `GET /storage` is held here in memory with its ETag, for the app's life, so the page opens on the
/// last numbers at once and a 304 keeps them. The backend answers at once too (its own last numbers, kept on disk) and
/// measures again in the background; while it says `measuring`, the page reads again every second and the numbers
/// change in place. Never a spinner first.
///
/// The app measures its own folders in `~/Library` (the backend never reads there) and posts the two totals.
@MainActor
@Observable
final class StorageModel {
    static let shared = StorageModel()

    private(set) var usage: StorageUsage?
    private(set) var failed = false
    /// The row a Clear is running on.
    private(set) var clearing: String?
    /// One sentence after a Clear (freed or failed), cleared by the page.
    var note: String?

    @ObservationIgnored private var etag: String?
    @ObservationIgnored private let api: APIClient
    @ObservationIgnored private var polling = false

    /// How often the page reads again while the backend measures.
    static var pollInterval: Duration = .seconds(1)
    static let maxPolls = 120

    init(api: APIClient = .shared) {
        self.api = api
    }

    // MARK: Reading

    /// Read once (a 304 keeps what is held), then follow a running measure until it ends.
    func load() async {
        await readOnce()
        await followMeasure()
    }

    private func readOnce() async {
        do {
            let answer = try await api.fetchStorage(etag: etag)
            if let value = answer.value {
                usage = value
                etag = answer.etag
            }
            failed = false
        } catch {
            failed = usage == nil
        }
    }

    private func followMeasure() async {
        guard !polling else { return }
        polling = true
        defer { polling = false }
        var reads = 0
        while usage?.measuring == true, reads < Self.maxPolls, !Task.isCancelled {
            try? await Task.sleep(for: Self.pollInterval)
            guard !Task.isCancelled else { return }
            await readOnce()
            reads += 1
        }
    }

    // MARK: The app's own folders

    /// Measure the app's own folders and post the totals; then read again so the bar takes them in.
    func reportAppFolders() async {
        let sizes = await Task.detached(priority: .utility) { AppFolders.measure() }.value
        do {
            try await api.putAppStorage(caches: sizes.caches, support: sizes.support)
            etag = nil
            await readOnce()
        } catch {
            // The row stays as it was; the next open posts again.
        }
    }

    // MARK: Clear

    func clear(_ row: StorageUsage.Row) async {
        guard row.clearable, clearing == nil else { return }
        clearing = row.id
        defer { clearing = nil }
        if row.id == "app_caches" {
            let freed = await AppFolders.clearCaches()
            note = Copy.Storage.freed(Self.bytes(freed))
            await reportAppFolders()
            return
        }
        do {
            let answer = try await api.clearStorage(kind: row.id)
            note = Copy.Storage.freed(Self.bytes(answer.freedBytes))
        } catch {
            note = Copy.Storage.clearFailed
        }
        etag = nil
        await load()
    }

    // MARK: Words

    static func bytes(_ value: Int64) -> String {
        ByteCountFormatter.string(fromByteCount: max(0, value), countStyle: .file)
    }
}

/// The app's own folders in `~/Library`: its caches (the system's Caches, WebKit and URL storage for its bundle id, and
/// the logo and picture copies it keeps), and its settings and data (the rest of its Application Support folder, its
/// preferences). Sizes only; nothing is read.
enum AppFolders {
    struct Sizes: Sendable { var caches: Int64; var support: Int64 }

    static var bundleID: String { Bundle.main.bundleIdentifier ?? "com.rorosaga.cicada" }

    static func library() -> URL {
        FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask)[0]
    }

    static func cacheFolders(library: URL = library(), bundleID: String = bundleID) -> [URL] {
        [library.appendingPathComponent("Caches/\(bundleID)"),
         library.appendingPathComponent("WebKit/\(bundleID)"),
         library.appendingPathComponent("HTTPStorages/\(bundleID)")]
    }

    static func supportFolders(library: URL = library(), bundleID: String = bundleID) -> [URL] {
        [library.appendingPathComponent("Application Support/Cicada"),
         library.appendingPathComponent("Preferences/\(bundleID).plist")]
    }

    static func measure(library: URL = library(), bundleID: String = bundleID) -> Sizes {
        Sizes(caches: cacheFolders(library: library, bundleID: bundleID).reduce(0) { $0 + size($1) },
              support: supportFolders(library: library, bundleID: bundleID).reduce(0) { $0 + size($1) })
    }

    /// Allocated bytes under `url`, never following a link.
    static func size(_ url: URL) -> Int64 {
        let keys: [URLResourceKey] = [.totalFileAllocatedSizeKey, .isRegularFileKey, .isSymbolicLinkKey]
        let fm = FileManager.default
        var isDir: ObjCBool = false
        guard fm.fileExists(atPath: url.path, isDirectory: &isDir) else { return 0 }
        if !isDir.boolValue {
            return Int64((try? url.resourceValues(forKeys: Set(keys)).totalFileAllocatedSize) ?? 0)
        }
        guard let walker = fm.enumerator(at: url, includingPropertiesForKeys: keys, options: [], errorHandler: { _, _ in true })
        else { return 0 }
        var total: Int64 = 0
        for case let file as URL in walker {
            guard let values = try? file.resourceValues(forKeys: Set(keys)), values.isSymbolicLink != true,
                  values.isRegularFile == true else { continue }
            total += Int64(values.totalFileAllocatedSize ?? 0)
        }
        return total
    }

    /// Clear what the system's cache APIs own for this app: the URL cache and WebKit's caches, through their own calls
    /// (never a file removed under an open cache). Its settings, the Store's copy and every other file stay. Returns the
    /// bytes freed.
    @MainActor
    static func clearCaches() async -> Int64 {
        let before = await Task.detached(priority: .utility) { measure().caches }.value
        URLCache.shared.removeAllCachedResponses()
        let types: Set<String> = [WKWebsiteDataTypeDiskCache, WKWebsiteDataTypeMemoryCache,
                                  WKWebsiteDataTypeFetchCache]
        await WKWebsiteDataStore.default().removeData(ofTypes: types, modifiedSince: .distantPast)
        let after = await Task.detached(priority: .utility) { measure().caches }.value
        return max(0, before - after)
    }
}
