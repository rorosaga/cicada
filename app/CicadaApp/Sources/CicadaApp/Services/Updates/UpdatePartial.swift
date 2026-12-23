import Foundation

/// G182 — the one update being downloaded, `<CICADA_HOME>/updates/Cicada.zip`, with a note beside it saying whose bytes
/// they are: the manifest they were promised by and the ETag (or date) the server gave them. Bytes are added only to a
/// file whose note matches both, so two different files are never joined. The folder is the person's alone (0700, the
/// files 0600) and out of Time Machine. It empties when the update is staged, when the file fails its check, and when
/// what is left is stale (`tidy`).
struct UpdatePartial: Sendable {
    struct Note: Codable, Equatable, Sendable {
        let manifest: UpdateManifest
        let validator: String?
        /// The second go at a file whose first failed its check; a second failure is final.
        var again: Bool?
    }

    /// What is on disk, for the updater's line.
    struct Kept: Equatable, Sendable {
        let manifest: UpdateManifest
        let bytes: Int64
    }

    static let keepFor: TimeInterval = 14 * 24 * 60 * 60

    let folder: URL
    var again = false

    init(home: URL) { folder = home.appendingPathComponent("updates") }

    /// Always this name, never the URL's last path component, which the manifest controls.
    var file: URL { folder.appendingPathComponent(UpdateInstaller.downloadName) }
    var noteFile: URL { folder.appendingPathComponent(UpdateInstaller.downloadName + ".json") }

    var note: Note? {
        FileManager.default.contents(atPath: noteFile.path).flatMap { try? JSONDecoder().decode(Note.self, from: $0) }
    }

    /// Nothing without a validator: with no way to tell the server's file is still the same one, it starts over.
    var kept: Kept? {
        guard let note, note.validator != nil,
              let size = (try? FileManager.default.attributesOfItem(atPath: file.path))?[.size] as? Int64,
              size > 0, size <= note.manifest.size else { return nil }
        return Kept(manifest: note.manifest, bytes: size)
    }

    /// How much of `manifest`'s file is already here.
    func bytes(of manifest: UpdateManifest) -> Int64 {
        guard let kept, kept.manifest.sha256 == manifest.sha256, kept.manifest.size == manifest.size else { return 0 }
        return kept.bytes
    }

    /// An empty file for `manifest`. The old bytes go before the new note is written, so a crash between the two can't
    /// leave one file's bytes under another's note.
    func begin(_ manifest: UpdateManifest, validator: String?) throws -> FileHandle {
        let fm = FileManager.default
        discard()
        try prepare()
        let data = try JSONEncoder().encode(Note(manifest: manifest, validator: validator, again: again))
        for (url, contents) in [(noteFile, data), (file, Data())] {
            guard fm.createFile(atPath: url.path, contents: contents, attributes: [.posixPermissions: 0o600]) else {
                throw POSIXError(POSIXErrorCode(rawValue: errno) ?? .EIO)
            }
        }
        return try FileHandle(forWritingTo: file)
    }

    func append() throws -> FileHandle {
        let handle = try FileHandle(forWritingTo: file)
        try handle.seekToEnd()
        return handle
    }

    func prepare() throws {
        let fm = FileManager.default
        try fm.createDirectory(at: folder, withIntermediateDirectories: true)
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: folder.path)
        var url = folder, values = URLResourceValues()
        values.isExcludedFromBackup = true
        try? url.setResourceValues(values)
    }

    func discard() {
        try? FileManager.default.removeItem(at: file)
        try? FileManager.default.removeItem(at: noteFile)
    }

    /// At launch: only a part of a version newer than this one, touched in the last two weeks, is worth keeping.
    func tidy(currentVersion: String?, now: Date = Date()) {
        guard let kept, let offered = SemVer(kept.manifest.version), let current = currentVersion.flatMap(SemVer.init),
              offered > current,
              let touched = (try? FileManager.default.attributesOfItem(atPath: file.path))?[.modificationDate] as? Date,
              now.timeIntervalSince(touched) < Self.keepFor else { return discard() }
    }

    /// What tells one file on the server from another: its strong ETag, else its date.
    static func validator(of response: HTTPURLResponse) -> String? {
        if let etag = response.value(forHTTPHeaderField: "ETag"), !etag.isEmpty, !etag.hasPrefix("W/") { return etag }
        return response.value(forHTTPHeaderField: "Last-Modified").flatMap { $0.isEmpty ? nil : $0 }
    }
}
