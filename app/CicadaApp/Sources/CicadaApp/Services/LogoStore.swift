import AppKit
import Foundation

/// Per-bank disk + memory cache for entity logos (G59).
///
/// Order: memory → `~/Library/Application Support/Cicada/logos/<bank>/<id>` →
/// `GET /entities/{id}/logo`. A 404 (no logo for this entity) is remembered in
/// memory as a negative result so a graph full of concept nodes doesn't
/// re-ask on every scroll; negatives are **not** written to disk. A graph
/// snapshot that says a page has a mark now drops its negative (`forgetMisses`).
///
/// The disk copy is capped (G258: the Storage page shows what Cicada takes): past `diskLimit` bytes the least recently
/// used files go first, down to 80% of the cap, across every bank under `root`. The default cap is 50 MB (a logo is
/// a few KB, so thousands fit); a removed logo is simply fetched again the next time it shows.
///
/// Concurrent callers for the same entity share one fetch: the actor suspends
/// across the network `await`, so without an in-flight map a second caller
/// (the inbox row and the detail card for the same entity render together)
/// would miss the memory cache and issue a second `GET`, running the server's
/// whole three-rung ladder twice.
actor LogoStore {
    static let shared = LogoStore()

    typealias Fetcher = @Sendable (String) async throws -> Data?

    private var memory: [String: NSImage] = [:]
    private var misses: Set<String> = []
    private var inFlight: [String: Task<NSImage?, Never>] = [:]
    private let root: URL
    private let fetch: Fetcher
    private let diskLimit: Int
    private var writesSinceTrim = 0

    /// A trim runs after the first write of a launch (the folder only grew until now) and then every this-many writes.
    private static let trimEvery = 50

    init(root: URL? = nil, diskLimit: Int = 50 * 1024 * 1024,
         fetch: @escaping Fetcher = { try await APIClient.shared.fetchEntityLogo(id: $0) }) {
        self.diskLimit = diskLimit
        self.writesSinceTrim = Self.trimEvery   // the first write of a launch trims
        self.root = root ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent(ServerConnection.current.scoped("Cicada/logos"), isDirectory: true)  // per connection
        self.fetch = fetch
    }

    nonisolated private func key(_ entityId: String, _ bank: String) -> String { "\(bank)/\(entityId)" }

    nonisolated private func fileURL(_ entityId: String, _ bank: String) -> URL {
        let safeBank = bank.replacingOccurrences(of: "/", with: "_")
        let safeId = entityId.replacingOccurrences(of: "/", with: "_")
        return root.appendingPathComponent(safeBank, isDirectory: true)
            .appendingPathComponent("\(safeId).img")
    }

    /// ROR snappy — the disk copy into `ImageMemory`, no network, no actor hop (`PictureStore.warm`).
    nonisolated func warm(entityId: String, bank: String) {
        guard !entityId.isEmpty else { return }
        let k = key(entityId, bank)
        guard ImageMemory.logos.image(k) == nil,
              let data = try? Data(contentsOf: fileURL(entityId, bank)), let image = NSImage(data: data) else { return }
        ImageMemory.logos.set(k, image)
    }

    func image(entityId: String, bank: String) async -> NSImage? {
        guard !entityId.isEmpty else { return nil }
        let k = key(entityId, bank)
        if let hit = memory[k] { return hit }
        if misses.contains(k) { return nil }

        let url = fileURL(entityId, bank)
        if let data = try? Data(contentsOf: url), let image = NSImage(data: data) {
            Self.touch(url)   // recently used: last to go
            memory[k] = image
            ImageMemory.logos.set(k, image)
            return image
        }

        if let running = inFlight[k] { return await running.value }
        let task = Task<NSImage?, Never> { await self.performFetch(key: k, entityId: entityId, url: url) }
        inFlight[k] = task
        let image = await task.value
        if inFlight[k] == task { inFlight[k] = nil }
        return image
    }

    private func performFetch(key k: String, entityId: String, url: URL) async -> NSImage? {
        let data: Data?
        do {
            data = try await fetch(entityId)
        } catch {
            return nil  // transient: don't poison the cache with a network blip
        }
        guard let data, let image = NSImage(data: data) else {
            misses.insert(k)
            return nil
        }
        try? FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? data.write(to: url, options: .atomic)
        writesSinceTrim += 1
        if writesSinceTrim >= Self.trimEvery {
            writesSinceTrim = 0
            trimDisk()
        }
        memory[k] = image
        ImageMemory.logos.set(k, image)
        return image
    }

    nonisolated private static func touch(_ url: URL) {
        try? FileManager.default.setAttributes([.modificationDate: Date()], ofItemAtPath: url.path)
    }

    /// Keep the folder under `diskLimit`: oldest-used files first, down to 80% of the cap. Returns how many went
    /// (the test reads it). A file that cannot be listed or removed is left; nothing here ever throws.
    @discardableResult
    func trimDisk() -> Int {
        let fm = FileManager.default
        let keys: [URLResourceKey] = [.fileSizeKey, .contentModificationDateKey, .isRegularFileKey]
        guard let walker = fm.enumerator(at: root, includingPropertiesForKeys: keys, options: [.skipsHiddenFiles])
        else { return 0 }
        var files: [(url: URL, size: Int, used: Date)] = []
        var total = 0
        for case let url as URL in walker {
            guard let v = try? url.resourceValues(forKeys: Set(keys)), v.isRegularFile == true else { continue }
            let size = v.fileSize ?? 0
            total += size
            files.append((url, size, v.contentModificationDate ?? .distantPast))
        }
        guard total > diskLimit else { return 0 }
        let target = diskLimit / 5 * 4
        var removed = 0
        for file in files.sorted(by: { $0.used < $1.used }) {
            if total <= target { break }
            if (try? fm.removeItem(at: file.url)) != nil {
                total -= file.size
                removed += 1
            }
        }
        return removed
    }

    /// Base64 `data:` URL for the graph canvas (Task 11), which cannot fetch
    /// through the bearer-authenticated API from inside the WKWebView.
    func dataURL(entityId: String, bank: String) async -> String? {
        guard let image = await image(entityId: entityId, bank: bank),
              let tiff = image.tiffRepresentation,
              let rep = NSBitmapImageRep(data: tiff),
              let png = rep.representation(using: .png, properties: [:])
        else { return nil }
        return "data:image/png;base64," + png.base64EncodedString()
    }

    /// The graph says these pages have a mark now: a "no logo" answer from before is out of date.
    func forgetMisses(_ entityIds: Set<String>, bank: String) {
        misses.subtract(entityIds.map { key($0, bank) })
    }

    /// Drop everything for one bank (bank switch, or a manual refresh).
    func clear(bank: String) {
        let prefix = "\(bank)/"
        memory = memory.filter { !$0.key.hasPrefix(prefix) }
        ImageMemory.logos.clear(prefix: prefix)
        misses = misses.filter { !$0.hasPrefix(prefix) }
        for (key, task) in inFlight where key.hasPrefix(prefix) {
            task.cancel()
            inFlight[key] = nil
        }
    }
}
