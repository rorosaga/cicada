import SwiftUI
import CicadaUI

// G251 (owner 2026-11-30) — the Followed list on the WhatsApp, Messages and Telegram pages, and the allow-all switch.
//
// Applies DR-81 (a section with nothing in it is not drawn; at most five rows, then "All N" — here a sheet, as the
// chat pickers are), DR-34 (a row's height from `RowMetrics`), DR-40 (`NeutralButton` and `TextButton` only), DR-47
// (the section label), DR-59 (one line each, the whole of it on hover), DR-7 (a thing to fix in warning ink), DR-9
// (the switch's block is the ways' ringed card), DR-38 (said once: the source's page already names the source).

/// Which follow source a Sources page is, by its catalog entry's id; nil for every other source.
enum ChatFollowPage {
    static func source(forEntry id: String) -> String? {
        switch id {
        case WhatsAppWatcher.channel: "whatsapp"
        case MessagesWatcher.channel: "imessage"
        case TelegramChats.channel: "telegram"
        default: nil
        }
    }

    /// DR-81: a section holds at most this many rows before its "All N".
    static let visibleRows = 5
}

struct ChatFollowSection: View {
    let source: String
    @Environment(ChatFollowModel.self) private var model: ChatFollowModel?
    @Environment(ProvenanceRouter.self) private var provenance: ProvenanceRouter?
    @State private var picking: ChatFollowRow?
    @State private var showAll = false
    @State private var confirmAllowAll = false

    var body: some View {
        if let model {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXL) {
                let rows = model.rows(for: source)
                if !rows.isEmpty {
                    SourceSection(title: Copy.ChatFollow.sectionTitle, count: "\(rows.count)") {
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(rows.prefix(ChatFollowPage.visibleRows)) { row in rowView(row, model) }
                            if rows.count > ChatFollowPage.visibleRows {
                                TextButton(title: Copy.SourcePage.all(rows.count), flushLeading: true) { showAll = true }
                            }
                        }
                    }
                }
                allowAll(model)
            }
            .task { await model.refresh(gap: .seconds(5)) }
            .sheet(item: $picking) { row in ChatFollowPicker(row: row) { picking = nil } }
            .sheet(isPresented: $showAll) {
                SettingsSheet(title: Copy.ChatFollow.sectionTitle, onClose: { showAll = false }) {
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 0) {
                            ForEach(model.rows(for: source)) { row in rowView(row, model, closing: { showAll = false }) }
                        }
                    }
                    .frame(height: CicadaTheme.scaled(min(420, CGFloat(model.rows(for: source).count) * 76)))
                }
            }
            .confirmationDialog(Copy.ChatFollow.allowAllConfirmTitle, isPresented: $confirmAllowAll, titleVisibility: .visible) {
                Button(Copy.ChatFollow.allowAllConfirmButton, role: .destructive) {
                    Task { await model.setAllowAll(source: source, on: true) }
                }
                Button(Copy.ChatFollow.cancel, role: .cancel) {}
            } message: {
                Text(Copy.ChatFollow.allowAllConfirmMessage)
            }
        }
    }

    private func rowView(_ row: ChatFollowRow, _ model: ChatFollowModel, closing: (() -> Void)? = nil) -> some View {
        ChatFollowRowView(row: row, unavailable: model.unavailable[row.source], error: model.errors[row.key],
                          note: model.readNote(for: row),
                          busy: model.working.contains(row.key),
                          onStop: { Task { await model.stop(row) } },
                          onExtend: { length, day in Task { await model.extend(row, length, picked: day) } },
                          onPick: { closing?(); picking = row },
                          onEarlier: { Task { await model.readEarlier(row) } },
                          onOpen: row.episode.map { episode in
                              { closing?(); provenance?.open(ReaderTarget(episode: episode)) }
                          })
    }

    /// The dangerous switch (WhatsApp and Messages), or Telegram's one line saying why it has none.
    @ViewBuilder
    private func allowAll(_ model: ChatFollowModel) -> some View {
        if source == "telegram" {
            SourceConnectLine(text: Copy.ChatFollow.telegramAsksFirst)
        } else {
            let on = model.isOn(source)
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                SourceConnectArea(
                    line: on ? Copy.ChatFollow.allowAllOnLine : model.switchErrors[source],
                    lineIsAttention: on || model.switchErrors[source] != nil,
                    ways: [SourceWayIn(id: "allow-all", icon: .symbol("exclamationmark.triangle"),
                                       title: Copy.ChatFollow.allowAllTitle,
                                       control: .toggle(on) { wanted in
                                           // Turning it on asks first; turning it off is one tap.
                                           if wanted { confirmAllowAll = true }
                                           else { Task { await model.setAllowAll(source: source, on: false) } }
                                       }, help: Copy.ChatFollow.allowAllHelp)])
            }
        }
    }
}

/// One request: the person, where it stands, why Cicada follows, since when and what it has read — and the one act it
/// offers (Stop while it goes on, Pick the chat when none was found).
struct ChatFollowRowView: View {
    let row: ChatFollowRow
    var unavailable: String? = nil
    var error: String? = nil
    /// Why a followed chat has sent nothing.
    var note: ChatReadNote? = nil
    var busy = false
    let onStop: () -> Void
    var onExtend: (ChatFollowLength, Date?) -> Void = { _, _ in }
    let onPick: () -> Void
    var onEarlier: () -> Void = {}
    var onOpen: (() -> Void)? = nil

    var body: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: RowMetrics.twoLineGap) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    Text(row.shownName)
                        .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                    Text(state)
                        .font(CicadaTheme.captionFont).foregroundStyle(needsYou ? CicadaTheme.warning : CicadaTheme.textTertiary)
                        .lineLimit(1)
                }
                if let why = ChatFollowText.why(row) {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        Text(why).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary).lineLimit(1)
                            .help(why)
                        if let onOpen {
                            TextButton(title: Copy.ChatFollow.seeConversation, help: Copy.ChatFollow.seeConversationHelp,
                                       inline: true, action: onOpen)
                        }
                    }
                }
                if let detail = ChatFollowText.detail(row, explained: note != nil) {
                    Text(detail).font(CicadaTheme.captionFont).monospacedDigit()
                        .foregroundStyle(CicadaTheme.textTertiary).lineLimit(1).help(detail)
                }
                if let note {
                    HStack(spacing: CicadaTheme.spacingSM) {
                        Text(note.text).font(CicadaTheme.captionFont).monospacedDigit()
                            .foregroundStyle(note.attention ? CicadaTheme.warning : CicadaTheme.textSecondary)
                            .lineLimit(2).help(note.text)
                        if note.earlier, !busy {
                            TextButton(title: Copy.ChatFollow.readEarlier, help: Copy.ChatFollow.readEarlierHelp,
                                       inline: true, action: onEarlier)
                        }
                    }
                }
                if let error {
                    Text(error).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.warning).lineLimit(2)
                        .help(error)
                }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if ChatFollowText.canPick(row) {
                NeutralButton(title: Copy.ChatFollow.pick, size: .compact, isDisabled: busy, help: Copy.ChatFollow.pickHelp,
                              action: onPick)
            }
            if ChatFollowText.canExtend(row) {
                ChatFollowLengthButton(title: Copy.ChatFollow.extend, confirmTitle: Copy.ChatFollowAsk.extendUntil,
                                       isDisabled: busy, quiet: true, help: Copy.ChatFollow.extendHelp,
                                       choose: onExtend)
            }
            if ChatFollowText.canStop(row) {
                NeutralButton(title: Copy.ChatFollow.stop, size: .compact, isDisabled: busy, help: Copy.ChatFollow.stopHelp,
                              quiet: true, action: onStop)
            }
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.twoLine), alignment: .leading)
        .accessibilityElement(children: .contain)
    }

    private var state: String { ChatFollowText.state(row, unavailable: unavailable) }

    /// The request stands on something the person can fix: a chat to pick, or a source this Mac cannot read yet.
    private var needsYou: Bool {
        (row.state == "no_chat") || (unavailable != nil && (row.state == "approved" || row.state == "no_chat"))
    }
}

/// "Pick the chat": the chats that matched when several did, else every one-to-one chat the source lists.
struct ChatFollowPicker: View {
    let row: ChatFollowRow
    let onClose: () -> Void
    @Environment(ChatFollowModel.self) private var model: ChatFollowModel?
    @State private var chats: [ChatFollowCandidate]?
    @State private var problem: String?
    @State private var query = ""

    var body: some View {
        SettingsSheet(title: Copy.ChatFollow.pickTitle(row.shownName), onClose: onClose) {
            if let problem {
                Text(problem).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
            } else if let chats {
                if chats.isEmpty {
                    Text(Copy.ChatFollow.pickNoChats).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                } else {
                    Text(severalMatched(chats) ? Copy.ChatFollow.pickSeveral : Copy.ChatFollow.pickNone)
                        .font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
                    ChatSearchField(prompt: Copy.ChatFollow.pickSearch, query: $query)
                    let shown = ChatSearch.filter(chats, query: query, name: { $0.shown })
                    if shown.isEmpty { ChatNoMatches(query: query) }
                    ScrollView {
                        LazyVStack(alignment: .leading, spacing: 0) {
                            ForEach(shown) { chat in pickRow(chat) }
                        }
                    }
                    // A scroll view has no height of its own in a sheet: it is sized to its rows, up to a screenful.
                    .frame(height: CicadaTheme.scaled(min(360, CGFloat(shown.count) * RowMetrics.twoLine)))
                }
            } else {
                ChatSheetLoading()
            }
        }
        .task {
            guard let model else { return }
            switch await model.pickList(for: row) {
            case .success(let list): chats = list
            case .failure(let why): problem = why.words
            }
        }
    }

    /// The names matched more than one chat: the list is those, not everyone.
    private func severalMatched(_ list: [ChatFollowCandidate]) -> Bool {
        ChatFollowMatcher.matches(names: row.names, among: list).count > 1
    }

    private func pickRow(_ chat: ChatFollowCandidate) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: RowMetrics.twoLineGap) {
                Text(chat.shown).font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                if let last = MessagesRowText.lastActivity(chat.lastActivity) {
                    Text(last).font(CicadaTheme.captionFont).monospacedDigit().foregroundStyle(CicadaTheme.textSecondary)
                }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            NeutralButton(title: Copy.ChatFollow.choose, size: .compact) {
                Task {
                    await model?.pick(row, chat)
                    onClose()
                }
            }
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.twoLine), alignment: .leading)
    }
}
