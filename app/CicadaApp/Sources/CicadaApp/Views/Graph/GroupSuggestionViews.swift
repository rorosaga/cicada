import SwiftUI
import CicadaUI

// G260 S6 — Sleep's suggested groups in the app: the quiet line at the top of the groups column, the Inbox card, and the
// sheet ("Make these mine"). The sheet edits a draft; nothing is a group, and nothing is sorted, until his one click.
//
// Applies DR-5 (the accent only on "Make these mine", the sheet's one primary), DR-9 (rings, not borders), DR-38 (a
// count said once, beside the name; the lead says what the buttons do, once), DR-40 (Not now and Add a group are
// neutral/text buttons), DR-50 (the empty column says what to do in words), DR-76 (one text field, `cicadaField`),
// DR-34 (the rows' height comes from their content, never a hand-set padding on a list row).

/// The groups column's top line: "Sleep found 7 groups" opens the sheet; with none waiting, "Ask Sleep to suggest groups".
struct GroupSuggestionLine: View {
    @Environment(GroupSuggestionModel.self) private var model: GroupSuggestionModel?
    @Environment(SavedGroupsModel.self) private var groups

    var body: some View {
        if let model {
            Group {
                if let suggestion = model.suggestion {
                    TextButton(title: Copy.GroupSuggestion.found(suggestion.groups.count), help: Copy.GroupSuggestion.lead,
                               inline: true, flushLeading: true) { model.open() }
                } else if model.asked {
                    Text(Copy.GroupSuggestion.asked)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .fixedSize(horizontal: false, vertical: true)
                } else if model.loaded {
                    TextButton(title: Copy.GroupSuggestion.ask, help: Copy.GroupSuggestion.askHelp, inline: true,
                               flushLeading: true) { Task { await model.ask() } }
                }
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .padding(.bottom, CicadaTheme.spacingSM)
            // Keyed on his groups' revision: a bank switch's reset drops a read in flight, so read again after it.
            .task(id: groups.revision) { await model.refresh() }
        }
    }
}

/// The Inbox's one card while Sleep's groups wait: what it found, "Look at them" and "Not now".
struct GroupSuggestionCard: View {
    let item: InboxItem
    let answer: (InboxItem, QuestionResolution) -> Void

    @Environment(GroupSuggestionModel.self) private var model: GroupSuggestionModel?

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.scaled(12)) {
            Image(systemName: item.kind.icon)
                .font(CicadaTheme.icon(.inline))
                .foregroundStyle(CicadaTheme.textSecondary)
                .frame(width: CicadaTheme.scaled(24), height: CicadaTheme.scaled(24))
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
                Text(item.title)
                    .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
                Text(item.body)
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .lineLimit(2)
                HStack(spacing: CicadaTheme.spacingSM) {
                    NeutralButton(title: Copy.GroupSuggestion.look, size: .compact) {
                        Task {
                            await model?.refresh()
                            model?.open()
                        }
                    }
                    TextButton(title: Copy.GroupSuggestion.notNow) {
                        answer(item, QuestionResolution(action: "resolve", optionKey: "dismiss"))
                    }
                }
                .padding(.top, CicadaTheme.spacingXS)
            }
            Spacer(minLength: 0)
        }
        .padding(CicadaTheme.spacingMD)
        .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .accessibilityElement(children: .contain)
    }
}

/// The sheet: his draft of Sleep's groups, one row each (name field, its line, about how many saves, two examples), a menu
/// to merge or remove, "Add a group", then Not now and Make these mine.
struct GroupSuggestionSheet: View {
    @Bindable var model: GroupSuggestionModel
    let groups: SavedGroupsModel
    /// After a change that lands (made, or Not now): the Inbox card has gone, read it again.
    var onChanged: () -> Void = {}

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.GroupSuggestion.found(model.drafts.count))
                .font(CicadaTheme.font(size: 17, weight: .semibold))
                .foregroundStyle(CicadaTheme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            Text(Copy.GroupSuggestion.lead)
                .font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            ScrollView {
                VStack(spacing: CicadaTheme.spacingSM) {
                    ForEach($model.drafts) { $draft in
                        row($draft)
                    }
                }
                .padding(.vertical, CicadaTheme.scaled(2))
            }
            if let problem = model.problem {
                Text(problem)
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: CicadaTheme.spacingSM) {
                TextButton(title: Copy.GroupSuggestion.add, inline: true, flushLeading: true) { model.addBlank() }
                Spacer()
                NeutralButton(title: Copy.GroupSuggestion.notNow, size: .compact, shortcut: .cancelAction) {
                    Task {
                        await model.notNow()
                        onChanged()
                    }
                }
                PrimaryActionButton(title: Copy.GroupSuggestion.make) {
                    Task {
                        if await model.makeMine(into: groups) { onChanged() }
                    }
                }
                .disabled(!model.canMake)
            }
            .pillButtons()   // DR-85: a primary's action row
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(600), height: CicadaTheme.scaled(580))
        .background(CicadaTheme.bgBase)
    }

    private func row(_ draft: Binding<GroupDraft>) -> some View {
        let value = draft.wrappedValue
        let others = model.drafts.filter { $0.id != value.id }
        return HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(4)) {
                TextField("", text: draft.name)
                    .textFieldStyle(.plain)
                    .cicadaField(prompt: Copy.GroupSuggestion.namePrompt, isEmpty: value.name.isEmpty)
                    .accessibilityLabel(Copy.GroupSuggestion.namePrompt)
                if !value.description.isEmpty {
                    Text(value.description)
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !value.added, value.count > 0 {
                    Text(([Copy.GroupSuggestion.about(value.count)] + value.examples).joined(separator: " · "))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                        .lineLimit(2)
                }
            }
            Menu {
                if !others.isEmpty {
                    Menu(Copy.GroupSuggestion.mergeInto) {
                        ForEach(others) { other in
                            Button(other.name.isEmpty ? Copy.GroupSuggestion.namePrompt : other.name) {
                                model.merge(value.id, into: other.id)
                            }
                        }
                    }
                    Divider()
                }
                Button(Copy.GroupSuggestion.remove, role: .destructive) { model.remove(value.id) }
            } label: {
                Image(systemName: "ellipsis")
                    .font(CicadaTheme.icon(.inline))
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .frame(width: CicadaTheme.scaled(24), height: CicadaTheme.scaled(32))
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
            .accessibilityLabel(Copy.GroupSuggestion.more)
        }
        .padding(CicadaTheme.spacingSM)
        .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
    }
}
