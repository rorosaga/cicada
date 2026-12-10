import SwiftUI
import CicadaUI

/// Ruling 98 (owner 2026-12-04) — Recently Deleted, as Photos has it: every conversation the person deleted, newest
/// first, each with the days left before it goes for good, Restore and Delete Now; Delete All at the head; an agent's
/// request to delete waits on top for their OK (Delete or Dismiss). A footnote says plainly what Cicada cannot reach.
/// Reachable without Chats: the sidebar's foot, above the gear, and Settings → Privacy.
///
/// Applies DR-9/DR-12 (one soft container with a resting ring, no shadow), DR-34/DR-48 (rows read from tokens, one
/// fill), DR-40 (text buttons for the row's moves, a neutral button for Delete All), DR-50 (the plain empty state),
/// DR-47 (section labels), DR-60 (no keyboard action animates).
struct RecentlyDeletedPage: View {
    @Environment(Store.self) private var store
    @State private var model = RecentlyDeletedModel()
    @State private var confirmingNow: RecentlyDeletedEntry?
    @State private var confirmingAll = false

    var body: some View {
        ScrollView {
            PageHeader(title: Copy.RecentlyDeleted.title) {
                if model.canDeleteAll {
                    NeutralButton(title: Copy.RecentlyDeleted.deleteAll, size: .compact) { confirmingAll = true }
                        .pillButtons()   // DR-85: the page header's own action
                }
            }
            .frame(maxWidth: 820, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .center)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                if let emptying = model.emptying {
                    Text(Copy.RecentlyDeleted.emptying(emptying.step, entries: emptying.entries))
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .accessibilityAddTraits(.updatesFrequently)
                }
                if let problem = model.list.problem, model.emptying == nil {
                    Text(problem).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.danger)
                }
                content
                if model.loaded, !model.failed {
                    Text(Copy.RecentlyDeleted.footnote)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, CicadaTheme.spacingXL)
            .padding(.bottom, CicadaTheme.spacingXL)
            .frame(maxWidth: 820, alignment: .leading)
            .frame(maxWidth: .infinity, alignment: .center)
        }
        .task { await model.load() }
        // An emptying runs in the background: read the list again until it is done.
        .task(id: model.emptying != nil) { await model.pollWhileEmptying() }
        .onChange(of: model.toast) { _, toast in
            if let toast { store.toast = toast; model.toast = nil }
        }
        .confirmationDialog(Copy.RecentlyDeleted.deleteNowTitle,
                            isPresented: Binding(get: { confirmingNow != nil }, set: { if !$0 { confirmingNow = nil } }),
                            presenting: confirmingNow) { entry in
            Button(Copy.RecentlyDeleted.deleteNow, role: .destructive) {
                Task { if await AppLock.shared.confirm(Copy.AppLock.deleteReason) { await model.deleteNow(entry) } }
            }
            Button(Copy.RecentlyDeleted.cancel, role: .cancel) {}
        } message: { _ in
            Text(Copy.RecentlyDeleted.cantUndo)
        }
        .confirmationDialog(Copy.RecentlyDeleted.deleteAllTitle(model.deletions.count), isPresented: $confirmingAll) {
            Button(Copy.RecentlyDeleted.deleteAll, role: .destructive) {
                Task { if await AppLock.shared.confirm(Copy.AppLock.deleteReason) { await model.deleteAll() } }
            }
            Button(Copy.RecentlyDeleted.cancel, role: .cancel) {}
        } message: {
            Text(Copy.RecentlyDeleted.cantUndo)
        }
    }

    @ViewBuilder
    private var content: some View {
        if !model.loaded {
            ProgressView().controlSize(.small).frame(maxWidth: .infinity, minHeight: 160)
        } else if model.failed {
            EmptyStateView(title: Copy.RecentlyDeleted.unreachable, message: Copy.RecentlyDeleted.unreachableLine,
                           actionLabel: Copy.RecentlyDeleted.retry, action: { Task { await model.load() } })
        } else if model.isEmpty {
            EmptyStateView(title: Copy.RecentlyDeleted.empty, message: "")
        } else {
            if !model.requests.isEmpty {
                section(Copy.RecentlyDeleted.waitingSection) {
                    list(model.requests) { entry in
                        TextButton(title: Copy.RecentlyDeleted.confirmRequest, inline: true) { Task { await model.confirm(entry) } }
                        TextButton(title: Copy.RecentlyDeleted.dismiss, inline: true) { Task { await model.dismiss(entry) } }
                    }
                }
            }
            if !model.deletions.isEmpty {
                section(Copy.RecentlyDeleted.deletedSection) {
                    list(model.deletions) { entry in
                        if !entry.isBank {
                            TextButton(title: Copy.RecentlyDeleted.restore, help: Copy.RecentlyDeleted.rowRestoreHelp, inline: true) { Task { await model.restore(entry) } }
                        }
                        TextButton(title: Copy.RecentlyDeleted.deleteNow, help: Copy.RecentlyDeleted.rowDeleteNowHelp, inline: true) { confirmingNow = entry }
                    }
                }
            }
        }
    }

    private func section<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel(title)
            content()
        }
    }

    private func list<Moves: View>(_ rows: [RecentlyDeletedEntry], @ViewBuilder moves: @escaping (RecentlyDeletedEntry) -> Moves) -> some View {
        VStack(spacing: 0) {
            ForEach(rows) { entry in
                RecentlyDeletedRow(entry: entry, busy: model.working.contains(entry.id) || model.working.contains("all")) {
                    moves(entry)
                }
                if entry.id != rows.last?.id { Divider().opacity(0.5) }
            }
        }
        .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
    }
}

/// One deletion: its title, one quiet line (what it was and from when), the days left, and the row's moves.
private struct RecentlyDeletedRow<Moves: View>: View {
    let entry: RecentlyDeletedEntry
    let busy: Bool
    @ViewBuilder var moves: () -> Moves

    var body: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(RecentlyDeletedRowText.title(entry))
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                Text(RecentlyDeletedRowText.meta(entry))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .lineLimit(1)
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if let left = Copy.RecentlyDeleted.daysLeft(entry.daysLeft) {
                Text(left)
                    .font(CicadaTheme.captionFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize()
            }
            HStack(spacing: CicadaTheme.spacingXS) { moves() }
                .disabled(busy)
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .padding(.vertical, CicadaTheme.spacingSM)
        .opacity(busy ? NeutralButton.disabledOpacity : 1)
        .accessibilityElement(children: .contain)
    }
}
