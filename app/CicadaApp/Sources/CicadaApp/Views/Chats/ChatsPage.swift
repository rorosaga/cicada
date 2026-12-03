import SwiftUI

/// G253 (owner 2026-12-01, ruling 92) — the person's chats from every provider in one list. The second way in: agents
/// raise what waits on the person in conversation first; here the same decisions sit on top as cards. Then the
/// person's own chats by day (pinned first), and agents' chats folded under one line, and the archived ones under
/// another. A row opens the chat where it lives; its menu pins, renames, archives or moves it between the two lists.
/// Minimal (owner's rule): one line per row with the provider's mark, the title and the time, the latest reply's first
/// line under it; nothing a glyph already says is written.
struct ChatsPage: View {
    @Environment(InboxViewModel.self) private var inboxVM
    @Environment(Store.self) private var store
    @State private var model = ChatsModel()
    @State private var showAgents = false
    @State private var showArchived = false
    @State private var showAllPeople = false
    static let peopleShown = 6
    @State private var renaming: ChatRow?
    @State private var deleting: ChatRow?
    @State private var newTitle = ""
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        ScrollView {
            PageHeader(title: Copy.ChatList.title)
                .frame(maxWidth: 820, alignment: .leading)
                .frame(maxWidth: .infinity, alignment: .center)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                if !inboxVM.decisions.isEmpty {
                    section(Copy.ChatList.waiting) {
                        ForEach(inboxVM.decisions) { item in
                            DecisionCard(item: item, answer: { _ = inboxVM.answer($0, $1) })
                        }
                    }
                }
                if !model.loaded {
                    ProgressView().controlSize(.small)
                        .frame(maxWidth: .infinity, minHeight: 160)
                } else if model.failed {
                    EmptyStateView(title: Copy.ChatList.unreachable, message: Copy.ChatList.unreachableLine,
                                   actionLabel: Copy.ChatList.retry, action: { Task { await model.load() } })
                } else if model.chats.isEmpty && model.counts.archived == 0 && inboxVM.decisions.isEmpty {
                    EmptyStateView(title: Copy.ChatList.emptyTitle, message: Copy.ChatList.empty)
                }
                ForEach(ChatsModel.grouped(model.mine), id: \.0) { day, rows in
                    section(Copy.ChatList.day(day)) { list(rows) }
                }
                // G253 slice 3: the chats with people Cicada reads (ticked or followed), the newest few, the rest a
                // click away.
                if !model.people.isEmpty {
                    section(Copy.ChatList.people) {
                        list(showAllPeople ? model.people : Array(model.people.prefix(ChatsPage.peopleShown)))
                        if model.people.count > ChatsPage.peopleShown {
                            TextButton(title: showAllPeople ? Copy.ChatList.showFewer
                                                            : Copy.ChatList.showAll(model.people.count)) {
                                showAllPeople.toggle()
                            }
                        }
                    }
                }
                if !model.agents.isEmpty {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        DisclosureHeader(title: Copy.ChatList.agentChats, summary: "\(model.agents.count)",
                                         summaryWhenOpen: true, isOpen: showAgents) { showAgents.toggle() }
                        if showAgents { list(ChatsModel.ordered(model.agents)) }
                    }
                }
                if model.counts.archived > 0 {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                        DisclosureHeader(title: Copy.ChatList.archived, summary: "\(model.counts.archived)",
                                         summaryWhenOpen: true, isOpen: showArchived) { showArchived.toggle() }
                        if showArchived { list(model.archived) }
                    }
                }
            }
            // The header's own inset, so the title and the sections share one left edge.
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingXL)
            .frame(maxWidth: 820, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .center)
        }
        .task { await model.load() }
        // The rail's second click: back to the root, folds closed and the rename gone (`popToRoot`, DR-60/61).
        .onRailReselect(.chats, router: router) {
            router?.popToRoot(reduceMotion: reduceMotion) {
                showAgents = false
                showArchived = false
                showAllPeople = false
                renaming = nil
                deleting = nil
            }
        }
        .onChange(of: showArchived) { _, open in if open { Task { await model.loadArchived() } } }
        .onChange(of: model.toast) { _, toast in
            if let toast { store.toast = toast; model.toast = nil }
        }
        .alert(Copy.ChatList.renameTitle, isPresented: Binding(get: { renaming != nil }, set: { if !$0 { renaming = nil } })) {
            TextField("", text: $newTitle)
            Button(Copy.ChatList.save) { if let row = renaming { model.rename(row, newTitle) }; renaming = nil }
            Button(Copy.ChatList.cancel, role: .cancel) { renaming = nil }
        }
        // Ruling 97: one confirm, then the chat's words leave the memory.
        .confirmationDialog(Copy.ChatList.deleteTitle, isPresented: Binding(get: { deleting != nil },
                                                                           set: { if !$0 { deleting = nil } })) {
            Button(Copy.ChatList.deleteConfirm, role: .destructive) { if let row = deleting { model.delete(row) }; deleting = nil }
            Button(Copy.ChatList.cancel, role: .cancel) { deleting = nil }
        } message: {
            Text(Copy.ChatList.deleteMessage)
        }
    }

    private func section<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel(title)
            content()
        }
    }

    private func list(_ rows: [ChatRow]) -> some View {
        VStack(spacing: 0) {
            ForEach(rows) { row in
                ChatRowView(row: row) {
                    Task { if let toast = await model.open(row) { store.toast = toast } }
                }
                .contextMenu { menu(row) }
                if row.id != rows.last?.id { Divider().opacity(0.5) }
            }
        }
        .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
    }

    @ViewBuilder
    private func menu(_ row: ChatRow) -> some View {
        Button(Copy.ChatList.open) { Task { if let toast = await model.open(row) { store.toast = toast } } }
        Divider()
        Button(row.pinned ? Copy.ChatList.unpin : Copy.ChatList.pin) { model.setPinned(row, !row.pinned) }
        Button(Copy.ChatList.rename) { newTitle = row.title; renaming = row }
        if !row.isPeople {
            Button(row.isAgents ? Copy.ChatList.markMine : Copy.ChatList.markAgents) { model.setRole(row, agents: !row.isAgents) }
        }
        Button(row.archived ? Copy.ChatList.unarchive : Copy.ChatList.archive) { model.setArchived(row, !row.archived) }
        Divider()
        Button(Copy.ChatList.delete, role: .destructive) { deleting = row }
    }
}

/// One chat: the provider's mark, the title, the time, and the first line of the latest reply.
struct ChatRowView: View {
    let row: ChatRow
    let open: () -> Void
    @State private var hovering = false

    var body: some View {
        Button(action: open) {
            HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
                // DR-52: the provider's own mark, bare, at row size; DR-48: nothing when it has none.
                if OriginMark.hasRealMark(row.provider) {
                    OriginMark(origin: row.provider, size: 16).padding(.top, 1)
                } else {
                    Color.clear.frame(width: 16, height: 16)
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: CicadaTheme.spacingXS) {
                        Text(row.title).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                        Spacer(minLength: CicadaTheme.spacingSM)
                        if let when = ChatRowView.when(row.lastDate) {
                            Text(when).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textTertiary)
                        }
                    }
                    if let preview = row.preview, !preview.isEmpty {
                        Text(preview).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
                    }
                }
            }
            .padding(.horizontal, CicadaTheme.spacingMD)
            .padding(.vertical, CicadaTheme.spacingSM)
            .rowHoverFill(hovering: hovering)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hovering = $0 }
        .accessibilityElement(children: .combine)
    }

    /// "14:32" today, else "Mon", else "3 Nov".
    static func when(_ date: Date?, now: Date = .now, calendar: Calendar = .current) -> String? {
        guard let date else { return nil }
        let f = DateFormatter()
        if calendar.isDate(date, inSameDayAs: now) {
            f.timeStyle = .short; f.dateStyle = .none
        } else if let w = calendar.date(byAdding: .day, value: -6, to: now), date > w {
            f.setLocalizedDateFormatFromTemplate("EEE")
        } else {
            f.setLocalizedDateFormatFromTemplate("d MMM")
        }
        return f.string(from: date)
    }
}
