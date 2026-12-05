import AppKit
import SwiftUI
import CicadaUI

/// The Skills page — a rail page at ⌘4 (DR-22). Managing skills, the owner's fourth take (2026-12-01): "actual good
/// design and easy management". One list: each skill's name and one muted line, the agents that have it as their
/// overlapping marks (the Agents page's own, DR-52), and a status cell that speaks only when there is something to do
/// (Update, Refresh, Updating…, Updated). The list is ordered by real use — the skills agents load most on top, the
/// ones not loaded in a month under *Not used lately* — with no counter anywhere. A skill opens beside the list: which
/// agents have it (a switch each), Update, Show in Finder, Archive, and its whole SKILL.md drawn by the app's one
/// markdown renderer. Archive takes a skill out of every agent and keeps every copy; the Archived tab puts it back.
/// Suggestions live in *Add a skill*; an agent's drafts sit on top of the list while they wait. Claude Code's plugins
/// fold under the list, read-only.
/// Applies DR-22, DR-25, DR-27, DR-28, DR-38, DR-40, DR-43, DR-45, DR-47, DR-48, DR-50, DR-52, DR-58, DR-60, DR-75.
///
/// The app decides nothing: the backend reads the folders, the usage record and upstream, and writes every file
/// (`api/services/skill_store.py`); a click here is one route (`SkillsPageModel`).
struct SkillsPage: View {
    @State private var model = SkillsPageModel()
    @State private var adding: SkillAddInput?
    @State private var publishing: SkillDraft?
    @State private var reading: SkillDraft?
    @State private var tab: SkillsTab?
    @State private var selected: String?
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(ProvenanceRouter.self) private var provenance: ProvenanceRouter?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        SkillsPageView(model: model, tab: $tab, selected: $selected,
                       onAdd: { adding = SkillAddInput(source: "", requestId: nil, agents: []) },
                       onReview: { request in
                           adding = SkillAddInput(source: request.source ?? "", requestId: request.id,
                                                  agents: request.agents)
                       },
                       onPublish: { publishing = $0 }, onRead: { reading = $0 })
            .background(CicadaTheme.bgBase)
            .task { await model.appeared() }
            // Say it once — Skills clicked again in the rail: Installed, nothing selected.
            .onRailReselect(.skills, router: router) {
                router?.popToRoot(reduceMotion: reduceMotion) {
                    provenance?.close()
                    tab = nil
                    selected = nil
                }
            }
            .sheet(item: $adding) { input in
                AddSkillSheet(model: model, input: input, agents: model.data?.agents ?? []) { adding = nil }
            }
            .sheet(item: $publishing) { draft in
                PublishDraftSheet(draft: draft, agents: model.data?.agents ?? []) { chosen in
                    publishing = nil
                    if let chosen { Task { await model.publish(draft.name, agents: chosen) } }
                }
            }
            .sheet(item: $reading) { draft in
                SkillTextSheet(title: draft.name, text: draft.text) { reading = nil }
            }
    }
}

/// Installed is the page's own view (`nil`, DR-45's "All"); Archived shows once something is archived.
enum SkillsTab: Hashable { case archived }

/// What the Add sheet opens with: empty, or an agent's request to review.
struct SkillAddInput: Identifiable {
    let id = UUID()
    let source: String
    let requestId: String?
    let agents: [String]
}

/// The list split by use (owner 2026-12-01): the backend sends the order; the page only draws the break.
enum SkillGroups {
    static func split(_ skills: [InstalledSkill]) -> (inUse: [InstalledSkill], quiet: [InstalledSkill]) {
        (skills.filter(\.usage.inUse), skills.filter { !$0.usage.inUse })
    }
}

/// The page, pure over the model's state, on the shared progressive columns (§5.3) like Sources and Projects: the list
/// full width with nothing open; a skill opens the triage list beside its detail; the Reader is the third column and
/// DR-27 hides the list first ("‹ N skills"). ↑/↓ move the open skill, ⏎ steps in, Esc closes the rightmost.
struct SkillsPageView: View {
    let model: SkillsPageModel
    @Binding var tab: SkillsTab?
    @Binding var selected: String?
    var onAdd: () -> Void = {}
    var onReview: (SkillRequest) -> Void = { _ in }
    var onPublish: (SkillDraft) -> Void = { _ in }
    var onRead: (SkillDraft) -> Void = { _ in }

    @Environment(ProvenanceRouter.self) private var provenance: ProvenanceRouter?
    @AppStorage(ShellMetrics.labelledKey) private var labelledSidebar = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @FocusState private var focus: ListFocus?
    @State private var pluginsOpen = false

    private var data: SkillsPageData? { model.data }
    private var selectedSkill: InstalledSkill? {
        tab == nil ? selected.flatMap { name in data?.installed.first { $0.name == name } } : nil
    }
    private var readerOpen: Bool { provenance?.isPresented ?? false }

    var body: some View {
        let open = selectedSkill
        ProgressiveColumns(panel: "skills", hasDetail: open != nil, hasTrailing: readerOpen,
                           navWidth: ShellMetrics.navWidth(labelled: labelledSidebar)) { _ in
            header
        } list: { plan in
            content(plan)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                .listKeys(move: { move($0) }, enter: { enterDetail() }, escape: { escape() })
                .focused($focus, equals: .list)
        } detail: { plan in
            if let skill = open {
                SkillDetailColumn(skill: skill, model: model,
                                  backLabel: plan.listHidden ? Copy.Skills.skillsBack(data?.installed.count ?? 0) : nil,
                                  onShowList: { showList() },
                                  onClose: { close() },
                                  onArchive: {
                                      Instant.run { selected = nil }
                                      Task { await model.archive(skill.name) }
                                  })
                    .id(skill.name)
                    .columnEdge()   // DR-11: the one permitted rule, from the theme
                    .listKeys(move: { move($0) }, enter: { false }, escape: { escape() })
                    .focused($focus, equals: .detail)
            }
        } trailing: { _ in
            ReaderColumn().focused($focus, equals: .reader)
        }
    }

    /// The top row: Installed (and Archived once anything is), Check for updates, *Add a skill* (DR-75, ⌘N); then an
    /// agent's requests and a message.
    private var header: some View {
        VStack(alignment: .leading, spacing: 0) {
            EyebrowRow(eyebrow: Copy.Skills.page) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    if !(data?.archived.isEmpty ?? true) || tab == .archived {
                        TextTabs(tabs: [TextTab(id: nil, label: Copy.Skills.installed, count: data?.installed.count),
                                        TextTab(id: .archived, label: Copy.Skills.archived,
                                                count: data?.archived.count)],
                                 selection: $tab)
                    }
                    IconButton(systemName: "arrow.clockwise", help: Copy.Skills.checkHelp,
                               accessibilityLabel: Copy.Skills.check) { Task { await model.checkNow() } }
                        .disabled(model.checking)
                        .padding(.leading, CicadaTheme.spacingSM)
                    PageAddButton(title: Copy.Skills.add, help: Copy.Skills.addHelp,
                                  shortcut: KeyboardShortcut("n", modifiers: .command), action: onAdd)
                }
            }
            ForEach(data?.requests ?? []) { request in
                SkillRequestLine(request: request, agents: data?.agents ?? [], busy: model.busy.contains(request.id),
                                 onReview: { onReview(request) },
                                 onApprove: { Task { await model.approve(request) } },
                                 onDismiss: { Task { await model.dismiss(request) } })
                    .padding(.horizontal, CicadaTheme.spacingGutter)
                    .padding(.bottom, CicadaTheme.spacingSM)
            }
            if let message = model.message {
                Label(message, systemImage: "exclamationmark.circle")
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .padding(.horizontal, CicadaTheme.spacingGutter).padding(.bottom, CicadaTheme.spacingSM)
            }
            // An install's progress; an update's shows on its own row.
            ForEach(model.jobs.filter { $0.kind != "update" }) { job in
                HStack(spacing: CicadaTheme.spacingSM) {
                    ProgressView().controlSize(.small)
                    Text(Copy.Skills.jobRunning(job.step ?? job.label))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                .padding(.horizontal, CicadaTheme.spacingGutter).padding(.bottom, CicadaTheme.spacingSM)
            }
        }
    }

    // MARK: Paths (R-DL8, DR-28, DR-60)

    /// A click from the list opens the columns on their curve; a swap, and every key, is instant (DR-60).
    private func select(_ name: String) {
        let change = {
            selected = selected == name ? nil : name
            if readerOpen { provenance?.close() }
        }
        if selected == nil {
            withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) { change() }
        } else {
            Instant.run { change() }
        }
        DispatchQueue.main.async { focus = .list }
    }

    private func move(_ delta: Int) {
        guard tab == nil, let names = data?.installed.map(\.name) else { return }
        Instant.run {
            var columns = ListColumns<String>()
            if let selected { columns.open(selected) }
            guard let next = columns.neighbour(delta, in: names) else { return }
            selected = next
            if readerOpen { provenance?.close() }
        }
    }

    private func enterDetail() -> Bool {
        guard selectedSkill != nil else { return false }
        focus = .detail
        return true
    }

    /// DR-28 — the Reader, then the skill.
    private func escape() {
        Instant.run {
            if readerOpen { provenance?.close() } else if selected != nil { selected = nil }
        }
    }

    private func close() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            provenance?.close()
            selected = nil
        }
    }

    /// "‹ N skills" — the list comes back by closing the Reader that hid it (DR-27).
    private func showList() {
        withAnimation(CicadaMotion.columns(reduceMotion: reduceMotion)) {
            if readerOpen { provenance?.close() } else { selected = nil }
        }
    }

    @ViewBuilder
    private func content(_ plan: ColumnPlan) -> some View {
        switch (model.phase, data) {
        // DR-43 — the list pages' one first-read pair: words over a still skeleton, then why it failed and Retry.
        case (.failed(let why), nil):
            ListErrorCard(title: Copy.Skills.loadFailedTitle, message: why) { Task { await model.load() } }
        case (_, nil):
            ListSkeleton(message: Copy.Skills.loading)
                .padding(.horizontal, CicadaTheme.scaled(30))
        case (_, let data?):
            ScrollView {
                Group {
                    switch tab {
                    case nil: installed(data, style: plan.listStyle)
                    case .archived?: archived(data)
                    }
                }
                .padding(plan.listStyle == .wide ? EdgeInsets(top: 0, leading: CicadaTheme.spacingGutter,
                                                              bottom: CicadaTheme.scaled(72),
                                                              trailing: CicadaTheme.spacingGutter)
                                                 : ListInsets.of(plan.listStyle))
            }
        }
    }

    // MARK: Installed

    @ViewBuilder
    private func installed(_ data: SkillsPageData, style: ColumnPlan.ListStyle) -> some View {
        let groups = SkillGroups.split(data.installed)
        if data.installed.isEmpty && data.plugins.isEmpty && data.drafts.isEmpty {
            // DR-50 — the one empty state, with the rail's glyph.
            EmptyStateView(systemImage: "puzzlepiece.extension", title: Copy.Skills.emptyInstalledTitle,
                           message: Copy.Skills.emptyInstalledMessage)
        } else if style == .wide {
            VStack(alignment: .leading, spacing: 0) {
                if !data.drafts.isEmpty {
                    SectionLabel(Copy.Skills.fromYourAgents)
                        .padding(.horizontal, CicadaTheme.spacingSM).padding(.bottom, CicadaTheme.spacingXS)
                    ForEach(data.drafts) { draft in
                        DraftSkillRow(draft: draft, busy: model.busy.contains(draft.name), onRead: { onRead(draft) },
                                      onPublish: { onPublish(draft) },
                                      onDiscard: { Task { await model.discard(draft.name) } })
                    }
                    Color.clear.frame(height: CicadaTheme.spacingLG)
                }
                ForEach(groups.inUse) { skill in tableRow(skill) }
                if !groups.quiet.isEmpty {
                    SectionLabel(Copy.Skills.notUsedLately)
                        .padding(.horizontal, CicadaTheme.spacingSM)
                        .padding(.top, groups.inUse.isEmpty ? 0 : CicadaTheme.spacingLG)
                        .padding(.bottom, CicadaTheme.spacingXS)
                    ForEach(groups.quiet) { skill in tableRow(skill) }
                }
                if !data.plugins.isEmpty {
                    SkillPluginsGroup(plugins: data.plugins, open: $pluginsOpen)
                        .padding(.top, CicadaTheme.spacingLG)
                }
            }
        } else {
            // §5.3 — beside a skill the list narrows to the list pages' rows (DR-34, DR-48), the same break kept.
            VStack(alignment: .leading, spacing: 0) {
                ForEach(groups.inUse) { skill in listRow(skill, style: style) }
                if !groups.quiet.isEmpty {
                    SectionLabel(Copy.Skills.notUsedLately)
                        .padding(.horizontal, CicadaTheme.spacingSM)
                        .padding(.top, groups.inUse.isEmpty ? 0 : CicadaTheme.spacingMD)
                        .padding(.bottom, CicadaTheme.spacingXS)
                    ForEach(groups.quiet) { skill in listRow(skill, style: style) }
                }
            }
        }
    }

    private func tableRow(_ skill: InstalledSkill) -> some View {
        SkillTableRow(skill: skill, selected: skill.name == selected,
                      busy: model.busy.contains(skill.name),
                      updating: model.updating(skill.name),
                      justUpdated: model.updated.contains(skill.name),
                      onSelect: { select(skill.name) },
                      onToggle: { agent in Task { await model.toggle(skill, agent: agent) } },
                      onUpdate: { Task { await model.update(skill.name) } },
                      onRefresh: { Task { await model.refresh(skill.name) } })
    }

    private func listRow(_ skill: InstalledSkill, style: ColumnPlan.ListStyle) -> some View {
        SkillListRow(skill: skill, style: style, selected: skill.name == selected) { select(skill.name) }
    }

    // MARK: Archived

    @ViewBuilder
    private func archived(_ data: SkillsPageData) -> some View {
        if data.archived.isEmpty {
            Text(Copy.Skills.archivedEmpty).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                .padding(.horizontal, CicadaTheme.spacingSM).padding(.vertical, CicadaTheme.spacingSM)
        } else {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(data.archived) { item in
                    ArchivedSkillRow(item: item, busy: model.busy.contains(item.id)) {
                        Task { await model.restore(item) }
                    }
                }
            }
        }
    }
}

// MARK: - The list

enum SkillsTableLayout {
    static let agentsWidth: CGFloat = 132
    static let statusWidth: CGFloat = 104
}

/// One skill: its name and one muted line, the agents that have it as overlapping marks (a click lets the person
/// give or take it away), and a status that speaks only when there is something to do. DR-48: the shared row fill.
struct SkillTableRow: View {
    let skill: InstalledSkill
    let selected: Bool
    let busy: Bool
    var updating = false
    var justUpdated = false
    var onSelect: () -> Void = {}
    var onToggle: (SkillAgentState) -> Void = { _ in }
    var onUpdate: () -> Void = {}
    var onRefresh: () -> Void = {}
    @State private var hovering = false

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Button(action: onSelect) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(skill.name).font(CicadaTheme.rowFont).lineLimit(1)
                        .foregroundStyle(skill.usage.inUse ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                    if !skill.description.isEmpty {
                        Text(skill.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .accessibilityLabel(skill.name)
            SkillAgentsPullDown(agents: skill.agents, busy: busy, onToggle: onToggle)
                .frame(width: CicadaTheme.scaled(SkillsTableLayout.agentsWidth), alignment: .leading)
            SkillStatusCell(skill: skill, updating: updating, justUpdated: justUpdated, onUpdate: onUpdate,
                            onRefresh: onRefresh)
                .frame(width: CicadaTheme.scaled(SkillsTableLayout.statusWidth), alignment: .trailing)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .rowHover($hovering, selected: selected)
        .opacity(busy && !updating ? NeutralButton.disabledOpacity : 1)
        .accessibilityElement(children: .contain)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}

/// A skill in the narrowed list beside its detail (§5.3): its name, and its one line in the triage column.
struct SkillListRow: View {
    let skill: InstalledSkill
    let style: ColumnPlan.ListStyle
    let selected: Bool
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(RowMetrics.twoLineGap)) {
                Text(skill.name)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(skill.usage.inUse ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                    .lineLimit(1)
                if style == .triage, !skill.description.isEmpty {
                    Text(skill.description)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(1)
                }
            }
            .listRowSurface(height: ListRowSurface.height(style), selected: selected)
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel(skill.name)
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }
}

/// The agents that have a skill as their own marks, overlapping (owner 2026-12-01: "the agents should be logos"). An
/// agent that reads it from another agent's folder is drawn too, fainter. Their names are the hover text, since the
/// marks carry no label.
struct AgentMarkStack: View {
    let agents: [SkillAgentState]
    var size: CGFloat = 18

    var body: some View {
        let shown = agents.filter { $0.state != "off" }
        HStack(spacing: -CicadaTheme.scaled(size * 0.3)) {
            ForEach(Array(shown.enumerated()), id: \.element.id) { index, agent in
                SkillAgentMark(id: agent.id, label: agent.label, size: size)
                    .padding(CicadaTheme.scaled(1.5))
                    .background(CicadaTheme.shape(CicadaTheme.scaled(size * 0.3)).fill(CicadaTheme.bgBase))
                    .opacity(agent.state == "through" ? 0.55 : 1)
                    .zIndex(Double(shown.count - index))
            }
        }
        .help(shown.map(\.label).joined(separator: ", "))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(shown.map(\.label).joined(separator: ", "))
    }
}

/// One agent's mark by its id, the Agents page's (`AgentMark`); an agent the catalog doesn't know gets its initial.
struct SkillAgentMark: View {
    let id: String
    let label: String
    var size: CGFloat = 18

    var body: some View {
        if let entry = AgentCatalog.entry(for: id) {
            AgentMark(entry: entry, size: size)
        } else {
            Text(String(label.prefix(1)))
                .font(CicadaTheme.font(size: size * 0.55, weight: .semibold))
                .foregroundStyle(CicadaTheme.textSecondary)
                .frame(width: CicadaTheme.scaled(size), height: CicadaTheme.scaled(size))
                .background(CicadaTheme.shape(CicadaTheme.scaled(size * 0.22)).fill(CicadaTheme.surface))
        }
    }
}

/// The marks, and a click on them opens the agents to tick: give the skill to one, or take it away.
struct SkillAgentsPullDown: View {
    let agents: [SkillAgentState]
    let busy: Bool
    var onToggle: (SkillAgentState) -> Void = { _ in }
    @State private var open = false

    var body: some View {
        Button { open.toggle() } label: {
            Group {
                if agents.contains(where: { $0.state != "off" }) {
                    AgentMarkStack(agents: agents)
                } else {
                    Text(Copy.Skills.noAgents).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .frame(height: CicadaTheme.scaled(24))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .disabled(busy || agents.isEmpty)
        .popover(isPresented: $open, arrowEdge: .bottom) {
            SkillAgentSwitches(agents: agents, busy: busy, onToggle: onToggle)
                .padding(CicadaTheme.spacingSM)
                .frame(width: CicadaTheme.scaled(260))
        }
    }
}

/// One line per agent on this Mac: its mark, its name, and a switch. An agent that already reads the skill from
/// another agent's folder says so, and its switch rests on.
struct SkillAgentSwitches: View {
    let agents: [SkillAgentState]
    let busy: Bool
    var onToggle: (SkillAgentState) -> Void = { _ in }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            ForEach(agents) { agent in
                HStack(spacing: CicadaTheme.spacingSM) {
                    SkillAgentMark(id: agent.id, label: agent.label, size: 18)
                    Text(agent.label).font(CicadaTheme.bodyFont)
                    if let through = SkillAgentWords.through(agent) {
                        Text(through).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                    }
                    Spacer(minLength: CicadaTheme.spacingSM)
                    Toggle("", isOn: Binding(get: { agent.isOn || agent.state == "through" },
                                             set: { _ in if agent.canToggle { onToggle(agent) } }))
                        .toggleStyle(.switch).controlSize(.mini).labelsHidden()
                        .disabled(busy || !agent.canToggle)
                        .accessibilityLabel(agent.label)
                }
                .frame(height: CicadaTheme.scaled(30))
                .help(agent.canToggle ? "" : (agent.note ?? ""))
            }
        }
    }
}

/// The agents' words, pure.
enum SkillAgentWords {
    /// "Claude Code, Codex +1", "Claude Code", or "None" (the accessibility summary; the row draws marks).
    static func summary(_ agents: [SkillAgentState]) -> String {
        let on = agents.filter(\.isOn).map(\.label)
        guard !on.isEmpty else { return Copy.Skills.noAgents }
        let head = on.prefix(2).joined(separator: ", ")
        return on.count > 2 ? "\(head) +\(on.count - 2)" : head
    }

    /// "through Claude Code" for an agent that sees the skill in another agent's folder.
    static func through(_ agent: SkillAgentState) -> String? {
        guard agent.state == "through", let note = agent.note else { return nil }
        // The backend's note reads "Has it through Claude Code's folder." — the switch keeps the agent's name.
        let name = note.replacingOccurrences(of: "Has it through ", with: "")
            .replacingOccurrences(of: "'s folder.", with: "").replacingOccurrences(of: ".", with: "")
        return Copy.Skills.through(name)
    }
}

/// The status says something only when there is something to do (owner 2026-12-01: "the status is shit"): an Update
/// chip whose popover lists the changes, ⚠ Refresh, "Updating…" while it runs, "Updated" once it has. Up to date,
/// local and not-yet-checked all say nothing.
struct SkillStatusCell: View {
    let skill: InstalledSkill
    var updating = false
    var justUpdated = false
    var onUpdate: () -> Void = {}
    var onRefresh: () -> Void = {}
    @State private var showChanges = false

    var body: some View {
        if updating {
            HStack(spacing: CicadaTheme.scaled(6)) {
                ProgressView().controlSize(.mini)
                Text(Copy.Skills.updating).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
            }
        } else {
            switch skill.status {
            case "update":
                NeutralButton(title: Copy.Skills.update, size: .compact) { showChanges = true }
                    .popover(isPresented: $showChanges, arrowEdge: .bottom) {
                        SkillChangesPopover(update: skill.update) {
                            showChanges = false
                            onUpdate()
                        }
                        .frame(width: CicadaTheme.scaled(360))
                    }
            case "refresh":
                TextButton(title: "⚠ " + Copy.Skills.refresh, help: Copy.Skills.refreshHelp, inline: true,
                           action: onRefresh)
            default:
                if justUpdated {
                    Text(Copy.Skills.updated).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                }
            }
        }
    }
}

// MARK: - The detail

/// A selected skill, managed in place: where it comes from and when it was last used, its actions (Update, Show in
/// Finder, Archive), which agents have it (a switch each), and its whole instructions drawn by the app's one markdown
/// renderer.
struct SkillDetailColumn: View {
    let skill: InstalledSkill
    let model: SkillsPageModel
    /// "‹ N skills" when DR-27 hid the list.
    var backLabel: String? = nil
    var onShowList: () -> Void = {}
    var onClose: () -> Void = {}
    var onArchive: () -> Void = {}
    @State private var confirmArchive = false
    @State private var showChanges = false

    private var busy: Bool { model.busy.contains(skill.name) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    DetailHeader(title: skill.name, backLabel: backLabel, onShowList: onShowList,
                                 closeHelp: Copy.Skills.closeHelp, onClose: onClose)
                    meta
                }
                actions
                if let tool = skill.tool, tool.text == "older" {
                    Label(Copy.Skills.olderLine(tool: tool.version, text: tool.textVersion),
                          systemImage: "exclamationmark.triangle")
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.warning)
                        .fixedSize(horizontal: false, vertical: true)
                }
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    SectionLabel(Copy.Skills.agentsSection)
                    SkillAgentSwitches(agents: skill.agents, busy: busy) { agent in
                        Task { await model.toggle(skill, agent: agent) }
                    }
                }
                if let line = skill.permissions?.line {
                    VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                        Text(Copy.Skills.checkedForCicada + " · " + line).font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        Text(Copy.Skills.otherAppsDiffer).font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textTertiary).fixedSize(horizontal: false, vertical: true)
                    }
                }
                Divider().overlay(CicadaTheme.border)
                instructions
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingXL)
            // DR-36 — the detail takes the columns' remainder; its text keeps the focus card's measure.
            .frame(maxWidth: CicadaTheme.scaled(ColumnLayout.questionMaxWidth + 64), alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task(id: skill.name) { await model.loadText(skill.name) }
    }

    /// One line: where it comes from (a link when it has one), its version, when it was last used.
    private var meta: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if let url = skill.source.url.flatMap(URL.init(string:)) {
                Link(skill.source.label + " ↗", destination: url).font(CicadaTheme.metaFont)
            } else {
                Text(skill.source.kind == "cicada" ? Copy.Skills.madeByCicada
                     : (skill.source.kind == "local" ? Copy.Skills.onThisMac : skill.source.label))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            ForEach(SkillDetailWords.facts(skill), id: \.self) { fact in
                Text("·").font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                Text(fact).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
            }
        }
    }

    private var actions: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if model.updating(skill.name) {
                ProgressView().controlSize(.small)
                Text(Copy.Skills.updating).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
            } else if skill.status == "update" {
                NeutralButton(title: Copy.Skills.update, size: .compact, isDisabled: busy) { showChanges = true }
                    .popover(isPresented: $showChanges, arrowEdge: .bottom) {
                        SkillChangesPopover(update: skill.update) {
                            showChanges = false
                            Task { await model.update(skill.name) }
                        }
                        .frame(width: CicadaTheme.scaled(360))
                    }
            } else if skill.status == "refresh" {
                NeutralButton(title: Copy.Skills.refreshInstructions, size: .compact, isDisabled: busy,
                              help: Copy.Skills.refreshHelp) { Task { await model.refresh(skill.name) } }
            }
            if let folder = SkillDetailWords.localFolder(skill) {
                NeutralButton(title: Copy.Skills.showInFinder, size: .compact) {
                    NSWorkspace.shared.activateFileViewerSelecting([folder])
                }
            }
            NeutralButton(title: Copy.Skills.archiveEllipsis, size: .compact, isDisabled: busy) {
                confirmArchive = true
            }
            .confirmationDialog(Copy.Skills.archiveTitle(skill.name), isPresented: $confirmArchive) {
                Button(Copy.Skills.archive, action: onArchive)
            } message: {
                Text(Copy.Skills.archiveMessage)
            }
        }
    }

    @ViewBuilder
    private var instructions: some View {
        if let text = model.texts[skill.name] {
            MarkdownBody(text: text)
        } else if let excerpt = skill.details.excerpt, !excerpt.isEmpty {
            Text(excerpt).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// The detail's words, pure.
enum SkillDetailWords {
    /// "v0.1.15", "Last used yesterday" — what follows the source on the detail's one meta line.
    static func facts(_ skill: InstalledSkill, today: ISODay = .today()) -> [String] {
        var out: [String] = []
        if !skill.version.label.isEmpty { out.append(skill.version.label) }
        if let day = ISODay(skill.usage.lastUsedAt) {
            out.append(Copy.Skills.lastUsed(RelativeDay.phrase(day, today: today)))
        }
        return out
    }

    /// The skill's folder on this Mac, for Show in Finder: its own copy before a link; nil when none is here (a
    /// backend on another computer).
    static func localFolder(_ skill: InstalledSkill) -> URL? {
        let folders = skill.details.folders.sorted { !$0.linked && $1.linked }
        for folder in folders {
            let path = (folder.path as NSString).expandingTildeInPath
            if FileManager.default.fileExists(atPath: path) { return URL(fileURLWithPath: path) }
        }
        return nil
    }
}

/// What an update brings: "0.1.13 → 0.2.0", each change (a commit that touched the skill, or a release and its
/// notes), the link to the whole story, and the one Update.
struct SkillChangesPopover: View {
    let update: SkillUpdate
    let onUpdate: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text(Copy.Skills.changesTitle(from: update.from, to: update.latest))
                .font(CicadaTheme.rowFont)
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    ForEach(Array((update.changes ?? []).enumerated()), id: \.offset) { _, change in
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                                Text(change.title).font(CicadaTheme.bodyFont)
                                Spacer(minLength: CicadaTheme.spacingSM)
                                if let date = change.date {
                                    Text(date).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                                        .monospacedDigit()
                                }
                            }
                            if let detail = change.detail, !detail.isEmpty {
                                Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
            }
            .frame(maxHeight: CicadaTheme.scaled(260))
            HStack {
                if let link = update.link.flatMap(URL.init(string:)) {
                    Link(update.linkLabel ?? Copy.Skills.whatChanged, destination: link).font(CicadaTheme.metaFont)
                }
                Spacer()
                NeutralButton(title: Copy.Skills.update, size: .compact, action: onUpdate)
            }
        }
        .padding(CicadaTheme.spacingMD)
    }
}

/// An agent's ask, one line above the table: "Claude Code wants to add pdf-forms · Review".
struct SkillRequestLine: View {
    let request: SkillRequest
    let agents: [SkillAgentInfo]
    let busy: Bool
    var onReview: () -> Void = {}
    var onApprove: () -> Void = {}
    var onDismiss: () -> Void = {}

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(SkillRequestWords.line(request, agents: agents)).font(CicadaTheme.bodyFont).lineLimit(1)
                .help(request.reason)
            Spacer(minLength: CicadaTheme.spacingSM)
            TextButton(title: Copy.Skills.dismiss, inline: true, action: onDismiss)
            if request.action == "install" {
                NeutralButton(title: Copy.Skills.review, size: .compact, action: onReview)
            } else {
                NeutralButton(title: Copy.Skills.approve, size: .compact, isDisabled: busy, action: onApprove)
            }
        }
    }
}

// MARK: - Other rows

/// An archived skill: its name and line, the day it was archived, and Restore.
struct ArchivedSkillRow: View {
    let item: ArchivedSkill
    let busy: Bool
    var onRestore: () -> Void = {}
    @State private var hovering = false

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(item.name).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
                if !item.description.isEmpty {
                    Text(item.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(1)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            if let day = ISODay(item.archivedAt) {
                Text(Copy.Skills.archivedOn(RelativeDay.phrase(day, today: .today())))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            NeutralButton(title: Copy.Skills.restore, size: .compact, isDisabled: busy, action: onRestore)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .rowHover($hovering, selected: false)
    }
}

/// A skill an agent drafted, waiting on top of the list until the person publishes or discards it.
struct DraftSkillRow: View {
    let draft: SkillDraft
    let busy: Bool
    var onRead: () -> Void = {}
    var onPublish: () -> Void = {}
    var onDiscard: () -> Void = {}
    @State private var hovering = false

    var body: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                    Text(draft.name).font(CicadaTheme.rowFont)
                    Text(Copy.Skills.madeBy(draft.authorLabel)).font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
                Text(draft.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .onTapGesture(perform: onRead)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction(named: Copy.Skills.readIt, onRead)
            TextButton(title: Copy.Skills.discard, inline: true, action: onDiscard)
            NeutralButton(title: Copy.Skills.publish, size: .compact, isDisabled: busy,
                          help: Copy.Skills.publishHelp, action: onPublish)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .rowHover($hovering, selected: false)
    }
}

// MARK: - Plugins (G201 slice (a), read-only)

/// Claude Code's plugins, folded under the list: each plugin and the skills it brings, read-only — the line under the
/// label says where the person turns one on or off (DR-38: said once).
struct SkillPluginsGroup: View {
    let plugins: [SkillPlugin]
    @Binding var open: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: CicadaTheme.spacingXS) {
                SectionLabel(Copy.Skills.pluginsTitle)
                Text("\(plugins.count)").font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .monospacedDigit()
                DisclosureButton(isOpen: open, help: Copy.Skills.pluginsLine) { open.toggle() }
                Spacer()
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .contentShape(Rectangle())
            .onTapGesture { open.toggle() }
            if open {
                Text(Copy.Skills.pluginsLine).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .padding(.horizontal, CicadaTheme.spacingSM).padding(.bottom, CicadaTheme.spacingSM)
                ForEach(plugins) { plugin in
                    SkillPluginRow(plugin: plugin)
                    ForEach(plugin.skills) { skill in SkillPluginSkillRow(skill: skill) }
                }
            }
        }
    }
}

struct SkillPluginRow: View {
    let plugin: SkillPlugin

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(plugin.name).font(CicadaTheme.rowFont).lineLimit(1)
                Text(plugin.skills.isEmpty ? [SkillPluginWords.meta(plugin), Copy.Skills.pluginNoSkills]
                        .filter { !$0.isEmpty }.joined(separator: " · ") : SkillPluginWords.meta(plugin))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                    .monospacedDigit()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Text(SkillPluginWords.state(plugin)).font(CicadaTheme.metaFont)
                .foregroundStyle(plugin.enabled == true ? CicadaTheme.textSecondary : CicadaTheme.textTertiary)
                .help(plugin.note ?? "")
                .frame(width: CicadaTheme.scaled(SkillsTableLayout.statusWidth), alignment: .trailing)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .opacity(plugin.enabled == false ? 0.6 : 1)
        .accessibilityElement(children: .combine)
    }
}

struct SkillPluginSkillRow: View {
    let skill: SkillPlugin.Skill

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Text(skill.name).font(CicadaTheme.bodyFont).lineLimit(1)
            Text(skill.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                .lineLimit(1)
            Spacer(minLength: CicadaTheme.spacingSM)
            if skill.userOnly {
                Text(Copy.Skills.userOnly).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .help(Copy.Skills.userOnlyHelp)
            }
        }
        .padding(.leading, CicadaTheme.spacingLG)
        .padding(.vertical, CicadaTheme.scaled(4))
        .padding(.horizontal, CicadaTheme.spacingSM)
    }
}
