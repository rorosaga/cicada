import CicadaUI
import Foundation
import Observation

/// `POST /banks/{name}/export/for-someone/look` — every line the picked pages would give out (G279).
struct ShareLook: Decodable, Equatable {
    struct Line: Decodable, Equatable {
        enum State: String, Decodable { case go, others, unsourced, never }
        /// Empty for a secret: it is counted, and its words stay off the screen.
        var id: String
        /// `text` (a paragraph) or `fact`.
        var kind: String
        var text: String
        var date: String?
        var state: State
        /// For `never`: `said` (it repeats a conversation), `received`, `gone`, `password`, `card`, `number`, `locked`…
        var why: String?
        /// It never goes, and the person can read it: it is no secret.
        var staysShown: Bool { state == .never && !id.isEmpty }
    }

    struct Page: Decodable, Equatable, Identifiable {
        var id: String
        var name: String
        var type: String
        var ticked: Bool
        /// The page's name can't go, so nothing on it does.
        var nameStays: Bool?
        /// Lines past what anyone could read through: they stay.
        var more: Int
        var lines: [Line]
    }

    var title: String
    var pages: [Page]
    /// Pages past the most one file takes.
    var morePages: Int
    /// Words to use as the password.
    var password: String
}

/// What the sheet asks of the rest of the app, so its states can be tested and drawn without a backend.
struct ShareCalls {
    var look: ([String]) async throws -> ShareLook
    /// `of`: the pages the look was asked about, which the file is named after.
    var export: (_ to: String, _ of: [String], _ lines: [String: [String]], _ password: String?) async throws -> URL
    /// Where to save it, or nil when the person changed their mind.
    var destination: @MainActor (_ name: String) -> URL?
    /// The app lock's question.
    var confirm: () async -> Bool
}

/// Pages for someone else: what is ticked, and therefore exactly what the file holds. A line goes only when its page is
/// ticked and the line is; nothing else is ever sent.
@Observable
@MainActor
final class ShareModel {
    enum Phase: Equatable {
        case reading
        case failed(String)
        case ready
        case saving
        case saved(URL)
    }

    private(set) var phase: Phase
    private(set) var look: ShareLook?
    private(set) var pages: Set<String> = []
    private(set) var lines: [String: Set<String>] = [:]
    private(set) var problem: String?
    var to = ""
    var hasPassword = true

    private let asked: [String]
    private var started = false
    private let calls: ShareCalls

    init(pages: [String], calls: ShareCalls, phase: Phase = .reading) {
        asked = pages
        self.calls = calls
        self.phase = phase
    }

    func read() async {
        guard phase == .reading, !started else { return }    // once, however often the sheet appears
        started = true
        do {
            show(try await calls.look(asked))
        } catch {
            phase = .failed(BankExport.why(error))
        }
    }

    /// What the person may give by themselves is ticked. What others said, and what no conversation stands behind, waits.
    func show(_ look: ShareLook) {
        self.look = look
        pages = Set(look.pages.filter(\.ticked).map(\.id))
        lines = Dictionary(uniqueKeysWithValues: look.pages.map { page in
            (page.id, Set(page.lines.filter { $0.state == .go }.map(\.id)))
        })
        phase = .ready
    }

    func tryAgain() async {
        phase = .reading
        started = false
        await read()
    }

    // MARK: What is ticked

    func isOn(_ page: ShareLook.Page) -> Bool { pages.contains(page.id) }
    func set(_ page: ShareLook.Page, _ on: Bool) { if on { pages.insert(page.id) } else { pages.remove(page.id) } }
    func isOn(_ line: ShareLook.Line, in page: ShareLook.Page) -> Bool { lines[page.id]?.contains(line.id) == true }
    func set(_ line: ShareLook.Line, in page: ShareLook.Page, _ on: Bool) {
        guard line.state != .never else { return }
        if on { lines[page.id, default: []].insert(line.id) } else { lines[page.id]?.remove(line.id) }
    }

    /// What goes of a page, in the page's own order.
    func given(_ page: ShareLook.Page) -> [ShareLook.Line] {
        isOn(page) ? page.lines.filter { $0.state != .never && isOn($0, in: page) } : []
    }

    /// What the file is asked to hold: the pages with something to give, each with its lines.
    var picks: [String: [String]] {
        Dictionary(uniqueKeysWithValues: (look?.pages ?? []).map { ($0.id, given($0).map(\.id)) }).filter { !$0.value.isEmpty }
    }

    /// Lines of the ticked pages that stay, by why.
    func left(_ state: ShareLook.Line.State) -> Int {
        (look?.pages ?? []).filter(isOn).reduce(0) { sum, page in
            sum + page.lines.filter { $0.state == state && !isOn($0, in: page) }.count
        }
    }

    /// How many never go, by kind.
    var kept: [String: Int] { kept { _ in true } }
    /// The ones that are only counted.
    var secret: [String: Int] { kept { !$0.staysShown } }
    private func kept(_ counted: (ShareLook.Line) -> Bool) -> [String: Int] {
        (look?.pages ?? []).filter(isOn).flatMap(\.lines).filter { $0.state == .never && counted($0) }
            .reduce(into: [:]) { $0[$1.why ?? "", default: 0] += 1 }
    }

    var name: String { to.trimmingCharacters(in: .whitespacesAndNewlines) }
    var ready: Bool { phase == .ready && !name.isEmpty && !picks.isEmpty }
    var password: String? { hasPassword ? look?.password : nil }

    // MARK: The file

    func export() async {
        guard ready, let look, let destination = calls.destination(Self.fileName(look.title)) else { return }
        guard await calls.confirm() else { return }
        problem = nil
        phase = .saving
        do {
            let made = try await calls.export(name, asked, picks, password)
            // The save panel already asked "Replace?" for an existing file.
            if FileManager.default.fileExists(atPath: destination.path) { try FileManager.default.removeItem(at: destination) }
            try FileManager.default.moveItem(at: made, to: destination)
            phase = .saved(destination)
        } catch {
            problem = BankExport.why(error)
            phase = .ready
        }
    }

    static func fileName(_ title: String) -> String {
        let plain = title.components(separatedBy: CharacterSet(charactersIn: "/:\\").union(.controlCharacters)).joined(separator: " ")
        let kept = plain.trimmingCharacters(in: CharacterSet(charactersIn: " .")).prefix(80)
        return "\(kept.isEmpty ? "cicada" : String(kept)).\(MemoryFileCenter.fileExtension)"
    }
}
