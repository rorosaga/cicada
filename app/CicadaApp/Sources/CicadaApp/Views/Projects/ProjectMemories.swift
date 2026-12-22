import CicadaUI
import SwiftUI

enum ProjectMemoryGroup: String, CaseIterable, Sendable {
    case people, pages, files, saves

    var title: String {
        switch self {
        case .people: Copy.ProjectPages.people
        case .pages: Copy.ProjectPages.pages
        case .files: Copy.ProjectPages.files
        case .saves: Copy.ProjectPages.saves
        }
    }
}

/// The memories that are part of a project (ruling 119), pure: who, what, which files, which saves, and why each.
enum ProjectMemories {
    /// A memory taken out holds its place with an Undo until the person moves on; taken back, it is drawn as before while
    /// the server answers.
    struct Taken: Equatable {
        let page: ProjectPageRow
        let at: Int
        var undone = false
    }

    struct Line: Equatable, Identifiable {
        let page: ProjectPageRow
        let taken: Bool
        var id: String { page.id }
    }

    /// DR-81: at most five in a group; six are shown rather than one hidden.
    static func shown(_ lines: [Line], whole: Bool) -> [Line] {
        whole || lines.count <= ProjectOpen.cap + 1 ? lines : Array(lines.prefix(ProjectOpen.cap))
    }

    /// `pages` with what was just taken out back in its place. A later read that still, or again, holds it draws it once.
    static func lines(_ pages: [ProjectPageRow], taken: [Taken]) -> [Line] {
        let held = Set(taken.map(\.page.id))
        var out = pages.filter { !held.contains($0.id) }.map { Line(page: $0, taken: false) }
        for t in taken.sorted(by: { $0.at < $1.at }) {
            out.insert(Line(page: t.page, taken: !t.undone), at: min(t.at, out.count))
        }
        return out
    }

    /// Origins that name no place a save came from: "From Link" would say nothing.
    private static let noPlace: Set<String> = ["url", "saved-link", "saved-image", "bookmark", "unknown", "mcp", SourceCatalog.filesOrigin]

    /// Why it is here, when that says something: a page they added themselves is the plain case and is not told so on every
    /// row (2026-12-22). Else where it came from, who put it there, or what the person said about it. A role of one bare
    /// word ("from") says nothing without its sentence.
    static func why(_ p: ProjectPageRow, full: Bool, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String? {
        let words = Copy.ProjectPages.self
        let day = ISODay(p.lastSeen)
        if let folder = p.folder {
            let when = day.map { ProjectWhen.inSentence($0, today: today, locale: locale) }
            return p.by.map { words.wrote($0, when) } ?? words.changed(when, in: folder)
        }
        let from = p.group == .saves ? p.origin.flatMap { noPlace.contains($0) ? nil : words.from(OriginIconography.label(for: $0)) } : nil
        switch p.tie {
        case "agent":
            return [from, words.addedBy(p.by, reason: p.reason, person: p.group == .people)].compactMap { $0 }.joined(separator: ". ")
        case "proposed": return Copy.ProjectsOpen.suggestedBy(p.by)
        default:
            // "this project uses" is half a sentence beside a name, so the whole one stands in for it.
            let said = p.rolePhrase == "this project uses" ? words.usedHere
                : p.rolePhrase.contains(" ") && !p.rolePhrase.hasPrefix("this project ") ? p.rolePhrase : p.fact
            let last = full ? day.map { words.last(RelativeDay.absolute($0, today: today, locale: locale)) } : nil
            let line = [from, said, last].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: ", ")
            // Our own words open the line with a capital; a page's fact ("example.com") is as it is written.
            return line.isEmpty ? nil : line == p.fact || line.hasPrefix(p.fact + ", ") && !p.fact.isEmpty ? line
                : line.prefix(1).uppercased() + line.dropFirst()
        }
    }
}

/// What stands where a memory was: its name, that it is out, and the way back.
struct ProjectTakenRow: View {
    let name: String
    let undo: (() -> Void)?

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Text(Copy.ProjectPages.takenOut(name)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                .padding(.leading, CicadaTheme.scaled(26) + CicadaTheme.spacingMD)
            Spacer(minLength: CicadaTheme.spacingSM)
            if let undo { TextButton(title: Copy.Projects.undo, help: Copy.ProjectPages.undoTakeOutHelp, inline: true, action: undo) }
        }
        .modifier(ProjectLineSurface(holdsButtons: true, open: nil))
        .accessibilityElement(children: .contain)
    }
}
