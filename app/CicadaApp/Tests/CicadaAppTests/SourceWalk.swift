import Foundation

/// The lints that read Swift source walk both the app and the `CicadaUI` kit it was split from (CicadaUI PR 4, 5 Dec):
/// a walk that stopped at `Sources/CicadaApp` would pass vacuously over every moved file.
enum SourceWalk {
    /// `url` and, when it is the app's source folder, its sibling `Sources/CicadaUI`, enumerated together.
    static func files(under url: URL) -> [URL] {
        var roots = [url]
        if url.lastPathComponent == "CicadaApp" && url.deletingLastPathComponent().lastPathComponent == "Sources" {
            roots.append(url.deletingLastPathComponent().appendingPathComponent("CicadaUI"))
        }
        return roots.flatMap { root in
            (FileManager.default.enumerator(at: root, includingPropertiesForKeys: nil)?.compactMap { $0 as? URL }) ?? []
        }
    }

    /// A source file in the app, or the kit when the app has no such file: `Views/Common/X.swift` and `Theme/X.swift`
    /// moved to `CicadaUI/Common/X.swift` and `CicadaUI/Theme/X.swift`.
    static func resolve(_ appRoot: URL, _ relative: String) -> URL {
        let direct = appRoot.appendingPathComponent(relative)
        if FileManager.default.fileExists(atPath: direct.path) { return direct }
        let kit = appRoot.deletingLastPathComponent().appendingPathComponent("CicadaUI")
        let mapped = relative.hasPrefix("Views/Common/") ? "Common/" + relative.dropFirst("Views/Common/".count) : relative
        let candidate = kit.appendingPathComponent(String(mapped))
        return FileManager.default.fileExists(atPath: candidate.path) ? candidate : direct
    }
}
