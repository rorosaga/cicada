import SwiftUI
import CicadaUI

/// G48 §4 — "open the conversation that wrote this", from an entity-history
/// row or a contributor commit.
///
/// DEVIATION FROM THE SPEC (recorded deliberately): the spec described landing
/// on Activity ▸ Conversations with the row selected. `selectedTab` is `@State`
/// in `ContentView` threaded by `@Binding`, and both `ContentView.swift` and
/// `SidebarView.swift` were being rewritten by the UI round when this shipped,
/// so the conversation is shown IN PLACE instead — same row, same Resume menu,
/// no edits to files under concurrent rewrite. Cross-tab focus is a later
/// refinement, not a missing capability.
struct ConversationPopover: View {
    let sessionIds: [String]
    /// G118 slice 2 (A10) — conversation id → an episode the Reader can open.
    /// Only a caller that holds the entity's `/provenance` can fill it (the
    /// conversation payload carries no episode id, plan R-PU5); an id missing
    /// here simply has no "Open conversation", as before.
    var openEpisode: [String: String] = [:]

    @Environment(ProvenanceRouter.self) private var router: ProvenanceRouter?
    @Environment(\.dismiss) private var dismiss

    @State private var viewModel = ConversationsViewModel()
    @State private var loadedOnce = false
    @Environment(Store.self) private var store

    private var known: [ConversationSummary] {
        sessionIds.compactMap { viewModel.conversation(id: $0) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text("Written by")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(CicadaTheme.textSecondary)

            if let error = viewModel.errorMessage {
                caption(error)
            } else if !viewModel.hasLoaded {
                ProgressView().controlSize(.small)
            } else if known.isEmpty {
                // Only reachable after a real 404 per id, now that the ids are
                // resolved against the whole bank instead of a capped page.
                caption("This memory holds nothing from that conversation.")
            } else {
                ForEach(known) { conversation in
                    // No `onSelectEntity`: a popover has no page to navigate,
                    // so the entity chips render as plain capsules.
                    ConversationRow(
                        conversation: conversation,
                        onResume: { Task { await act(await viewModel.resume(conversation.id)) } },
                        onCopy: { Task { await act(await viewModel.copyCommand(for: conversation.id)) } }
                    )
                    if let episode = openEpisode[conversation.id], let router {
                        Button {
                            dismiss()
                            router.open(ReaderTarget(episode: episode, knownTitle: conversation.title,
                                                     knownHarness: conversation.harness))
                        } label: {
                            Label(Copy.Provenance.openConversation, systemImage: "text.book.closed")
                                .labelStyle(.titleAndIcon)
                        }
                        .buttonStyle(.cicadaPlain)
                        .font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.accent)
                    }
                }
            }
        }
        .padding(CicadaTheme.spacingMD)
        .frame(width: 420)
        .task {
            guard !loadedOnce else { return }
            loadedOnce = true
            // BY ID, never inside `/conversations/recent`: that page is capped
            // (the live bank already exceeds it), so a lookup there would call
            // an aged conversation missing.
            await viewModel.load(ids: sessionIds)
        }
    }

    private func caption(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.captionFont)
            .foregroundStyle(CicadaTheme.textSecondary)
    }

    private func act(_ outcome: ResumeOutcome) async {
        switch outcome {
        case .launched(let app): store.toast = "Reopening in \(app)…"
        case .copied(let command): store.toast = "Copied “\(command)”"
        case .gone: store.toast = "That conversation's transcript is gone, so there's nothing to resume"
        case .failed(let message): store.toast = message
        }
    }
}

/// The row-level trigger. Renders NOTHING when there is no conversation behind
/// the commit, so every pre-G48 row looks exactly as it did.
struct FromConversationButton: View {
    let sessionIds: [String]
    var openEpisode: [String: String] = [:]

    @State private var isPresented = false

    /// Pure predicate, unit-tested — the view body is a thin wrapper over it.
    static func shouldRender(sessionIds: [String]) -> Bool { !sessionIds.isEmpty }

    var body: some View {
        if Self.shouldRender(sessionIds: sessionIds) {
            Button {
                isPresented = true
            } label: {
                Label("from conversation", systemImage: "bubble.left.and.bubble.right")
                    .font(CicadaTheme.captionFont)
                    .labelStyle(.titleAndIcon)
            }
            .buttonStyle(.cicadaPlain)
            .foregroundStyle(CicadaTheme.textSecondary)
            .help("Show the conversation that wrote this, and reopen it")
            .accessibilityLabel("Show the conversation that wrote this")
            .popover(isPresented: $isPresented, arrowEdge: .bottom) {
                ConversationPopover(sessionIds: sessionIds, openEpisode: openEpisode)
            }
        }
    }
}
