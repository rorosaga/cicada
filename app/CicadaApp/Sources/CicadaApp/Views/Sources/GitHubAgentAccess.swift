import SwiftUI
import CicadaUI

// G252 — what agents read of the person's GitHub through Cicada, on GitHub's source page: every read in the last 30 days
// (which harness, what it opened, how it ended; never what it saw) and the clones Cicada keeps for agents, with one
// Remove. Not a Store domain: `GET /sources/github/access` is read when the page opens and after Remove, kept here in
// memory (CLAUDE.md, Sync).
//
// DR-40 (Remove is a `TextButton`, never a second primary), DR-47 (`SectionLabel` through `SourceSection`), DR-50 (the
// empty log said in words), DR-54 (a harness by the name a person uses), DR-58 (relative times computed when drawn),
// DR-71 (theme tokens only).

/// The pure decisions: what a line says.
enum GitHubAccessLogic {
    /// "Claude Code" for `claude-code`; the door when no harness was named.
    static func who(_ entry: GitHubAccessEntry) -> String {
        if !entry.harness.isEmpty { return ReadWords.harnessName(entry.harness) }
        return entry.door.isEmpty ? Copy.Reading.anAgent : ReadWords.harnessName(entry.door)
    }

    /// "Read src/main.py in alpha-project", with how it ended when it did not read.
    static func what(_ entry: GitHubAccessEntry) -> String {
        let op = Copy.GitHub.accessOp(entry.op, target: entry.target, repo: entry.repo)
        guard let outcome = Copy.GitHub.accessOutcome(entry.outcome) else { return op }
        return "\(op) · \(outcome)"
    }

    static func date(_ entry: GitHubAccessEntry) -> Date? {
        ISO8601DateFormatter().date(from: entry.at)
    }

    static func clonesSize(_ clones: [GitHubClone]) -> String {
        ByteCountFormatter.string(fromByteCount: Int64(clones.reduce(0) { $0 + $1.sizeBytes }), countStyle: .file)
    }
}

@MainActor
@Observable
final class GitHubAccessModel {
    struct Deps {
        var fetch: @MainActor () async throws -> GitHubAccessLog
        var removeClones: @MainActor () async throws -> GitHubClonesRemoved

        @MainActor static var live: Deps {
            Deps(fetch: { try await APIClient.shared.fetchGitHubAccess() },
                 removeClones: { try await APIClient.shared.removeGitHubClones() })
        }
    }

    private(set) var log = GitHubAccessLog()
    private(set) var loaded = false
    private(set) var busy = false
    @ObservationIgnored private let deps: Deps

    init(deps: Deps) { self.deps = deps }
    convenience init() { self.init(deps: .live) }

    func load() async {
        guard let log = try? await deps.fetch() else { return }   // the section keeps what it had
        self.log = log
        loaded = true
    }

    func removeClones() async {
        busy = true
        defer { busy = false }
        _ = try? await deps.removeClones()
        await load()
    }
}

struct GitHubAgentAccessSection: View {
    let model: GitHubAccessModel
    var cap: Int? = SourceItemsRules.cap

    var body: some View {
        let entries = model.log.entries
        let shown = cap.map { Array(entries.prefix($0)) } ?? entries
        SourceSection(title: Copy.GitHub.accessTitle,
                      count: entries.isEmpty ? nil : UsageFormat.count(entries.count)) {
            if entries.isEmpty {
                Text(Copy.GitHub.accessEmpty(model.log.keepDays))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            } else {
                LazyVStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    ForEach(Array(shown.enumerated()), id: \.offset) { _, entry in
                        GitHubAccessRow(entry: entry)
                    }
                }
            }
            if !model.log.clones.isEmpty {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(Copy.GitHub.clonesLine(model.log.clones.count,
                                                size: GitHubAccessLogic.clonesSize(model.log.clones)))
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                        .help(Copy.GitHub.clonesHelp(model.log.idleDays))
                    Spacer(minLength: CicadaTheme.spacingSM)
                    TextButton(title: Copy.GitHub.removeClones, help: Copy.GitHub.clonesHelp(model.log.idleDays)) {
                        Task { await model.removeClones() }
                    }
                    .disabled(model.busy)
                }
                .padding(.top, CicadaTheme.spacingXS)
                .padding(.horizontal, CicadaTheme.scaled(10))
            }
        }
        .help(Copy.GitHub.accessHelp(model.log.keepDays))
    }
}

struct GitHubAccessRow: View {
    let entry: GitHubAccessEntry

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Text(GitHubAccessLogic.who(entry))
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .lineLimit(1)
                .fixedSize()
            Text(GitHubAccessLogic.what(entry))
                .font(CicadaTheme.rowFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .lineLimit(1)
                .truncationMode(.middle)
            Spacer(minLength: CicadaTheme.spacingSM)
            if let date = GitHubAccessLogic.date(entry) {
                Text(SourceCatalog.ago(date, now: Date()))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .fixedSize()
            }
        }
        .padding(.horizontal, CicadaTheme.scaled(10))
        .accessibilityElement(children: .combine)
    }
}
