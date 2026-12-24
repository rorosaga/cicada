import SwiftUI
import CicadaUI

// G260 S5 — his groups of saves in the app: the groups column at the left of Graph › Grid, the Group menu on
// Sources › Saved, the Move-to-group menu on a tile, and the Group row on a
// save's card. Every write is his click through `SavedGroupsModel`; nothing is sorted into a group he did not make.
//
// The quiet line after a night's sort (G260 S7) applies DR-5, DR-38 and DR-60.
//
// Applies DR-34/48 (one row height from tokens, the hover and selected fills), DR-38 (a count said once, beside the
// name), DR-45 (a row is a filter; a tap on the chosen one is All), DR-5 (no accent: nothing here is the page's primary
// action), DR-50 (the empty column says what to do in words), DR-60 (keys never animate).

/// The groups column: All saves, each of his groups with its count, Other, Not in a group, then New group and Undo.
/// Picking a row is the group filter; a group's context menu renames, merges or deletes it.
struct SavedGroupsColumn: View {
    /// His groups with their counts under the filter (the saves routes' `groups`), else none read yet.
    let counts: [SavedGroupCount]
    let all: Int?
    @Binding var selection: String?

    @Environment(SavedGroupsModel.self) private var groups
    @State private var naming: Naming?
    @State private var typed = ""

    private enum Naming: Identifiable, Equatable {
        case new
        case rename(SavedGroup)
        var id: String {
            switch self {
            case .new: "new"
            case .rename(let g): "rename|\(g.id)"
            }
        }
    }

    private func count(_ id: String) -> Int? { counts.first { $0.id == id }?.count }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                GroupSuggestionLine()
                sortingLine
                row(id: nil, label: Copy.SavedGroups.allSaves, count: all, systemImage: "square.grid.2x2")
                ForEach(groups.groups) { group in
                    row(id: group.id, label: group.name, count: count(group.id) ?? 0, systemImage: "folder")
                        .contextMenu { menu(group) }
                }
                row(id: SavedGroupIds.other, label: Copy.SavedGroups.other, count: count(SavedGroupIds.other) ?? 0,
                    systemImage: "tray")
                if let none = count(SavedGroupIds.none), none > 0 {
                    row(id: SavedGroupIds.none, label: Copy.SavedGroups.notInAGroup, count: none,
                        systemImage: "circle.dashed")
                }
                TextButton(title: Copy.SavedGroups.newGroup, help: Copy.SavedGroups.newGroupHelp, inline: true,
                           flushLeading: true) {
                    typed = ""
                    naming = .new
                }
                .padding(.top, CicadaTheme.spacingSM)
                .padding(.horizontal, CicadaTheme.spacingSM)
                footer
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .padding(.bottom, CicadaTheme.spacingLG)
        }
        .accessibilityLabel(Copy.SavedGroups.columnLabel)
        // Keyed on the revision: a bank switch's reset (at launch too) drops a read in flight, so read again after it.
        .task(id: groups.revision) { await groups.refresh() }   // each time it shows: Sleep may have sorted overnight
        .alert(naming == .new ? Copy.SavedGroups.newGroup : Copy.SavedGroups.renameTitle,
               isPresented: Binding(get: { naming != nil }, set: { if !$0 { naming = nil } })) {
            TextField(Copy.SavedGroups.namePrompt, text: $typed)
            Button(naming == .new ? Copy.SavedGroups.make : Copy.SavedGroups.save) { commit() }
            Button(Copy.SavedGroups.cancel, role: .cancel) { naming = nil }
        }
    }

    /// Sleep's night of sorting, said once with its own Undo (DR-38: the count is the only number, DR-5: no accent).
    @ViewBuilder
    private var sortingLine: some View {
        if let sort = groups.sortingToShow() {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Copy.SavedGroups.sleepPlaced(sort.placed))
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
                TextButton(title: Copy.SavedGroups.undo, help: Copy.SavedGroups.sleepPlacedHelp, inline: true,
                           flushLeading: true) {
                    Task { await groups.takeBackSorting() }
                }
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .padding(.bottom, CicadaTheme.spacingSM)
        }
    }

    @ViewBuilder
    private var footer: some View {
        if let problem = groups.problem {
            Text(problem)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, CicadaTheme.spacingSM)
        } else if groups.loaded, groups.groups.isEmpty {
            Text(Copy.SavedGroups.noGroupsYet)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, CicadaTheme.spacingSM)
        }
        if let undo = groups.undo {
            TextButton(title: Copy.SavedGroups.undo, help: Copy.SavedGroups.undoHelp(undo.action), inline: true,
                       flushLeading: true) {
                Task { await groups.takeBack() }
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
        }
    }

    @ViewBuilder
    private func menu(_ group: SavedGroup) -> some View {
        Button(Copy.SavedGroups.rename) {
            typed = group.name
            naming = .rename(group)
        }
        Menu(Copy.SavedGroups.mergeInto) {
            ForEach(groups.groups.filter { $0.id != group.id }) { other in
                Button(other.name) { Task { await groups.merge(group.id, into: other.id) } }
            }
            Button(Copy.SavedGroups.other) { Task { await groups.merge(group.id, into: SavedGroupIds.other) } }
        }
        Divider()
        Button(Copy.SavedGroups.delete, role: .destructive) {
            if selection == group.id { selection = nil }
            Task { await groups.delete(group.id) }
        }
    }

    private func commit() {
        let name = typed.trimmingCharacters(in: .whitespacesAndNewlines)
        let asked = naming
        naming = nil
        guard !name.isEmpty, let asked else { return }
        Task {
            switch asked {
            case .new: await groups.create(name)
            case .rename(let group): await groups.rename(group.id, to: name)
            }
        }
    }

    private func row(id: String?, label: String, count: Int?, systemImage: String) -> some View {
        let selected = selection == id
        return Button {
            Instant.run { selection = selected ? nil : id }
        } label: {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: systemImage)
                    .font(CicadaTheme.icon(.inline))
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .frame(width: CicadaTheme.scaled(24), height: CicadaTheme.scaled(24))
                Text(label)
                    .font(CicadaTheme.rowFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(1)
                Spacer(minLength: CicadaTheme.spacingSM)
                if let count {
                    Text(UsageFormat.count(count))
                        .font(CicadaTheme.metaFont)
                        .monospacedDigit()
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .listRowSurface(height: RowMetrics.oneLine, selected: selected)
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel(count.map { "\(label), \(UsageFormat.count($0))" } ?? label)
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

/// Sources › Saved's Group menu: Any, or one of his groups (with its count under the source), Other, Not in a group.
struct SavedGroupFilterMenu: View {
    let model: SavedItemsModel
    let counts: [SavedGroupCount]

    @Environment(SavedGroupsModel.self) private var groups

    private var title: String {
        guard let id = model.filter.group else { return Copy.SavedGroups.groupLabel }
        if id == SavedGroupIds.none { return Copy.SavedGroups.notInAGroup }
        return groups.name(of: id) ?? Copy.SavedGroups.groupLabel
    }

    var body: some View {
        Menu {
            choice(nil, Copy.SavedGroups.any)
            Divider()
            ForEach(groups.groups) { group in choice(group.id, group.name) }
            choice(SavedGroupIds.other, Copy.SavedGroups.other)
            choice(SavedGroupIds.none, Copy.SavedGroups.notInAGroup)
        } label: {
            Text(title)
                .font(CicadaTheme.metaMediumFont)
                .foregroundStyle(CicadaTheme.textSecondary)
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help(Copy.SavedGroups.groupHelp)
        .accessibilityLabel(Copy.SavedGroups.groupLabel)
        .accessibilityValue(title)
        // Keyed on the revision: a bank switch's reset (at launch too) drops a read in flight, so read again after it.
        .task(id: groups.revision) { await groups.refresh() }   // each time it shows: Sleep may have sorted overnight
    }

    private func choice(_ id: String?, _ label: String) -> some View {
        let n = id.flatMap { id in counts.first { $0.id == id }?.count }
        let text = n.map { "\(label)  \(UsageFormat.count($0))" } ?? label
        return Button {
            Instant.run {
                model.filter.group = id
                model.selected = nil
            }
        } label: {
            if model.filter.group == id { Label(text, systemImage: "checkmark") } else { Text(text) }
        }
    }
}

/// The items of "Move to group" (a tile's context menu, the card's Group row): his groups, Other, and Not in a group.
struct SavedMoveItems: View {
    let saves: [String]
    let current: String?

    @Environment(SavedGroupsModel.self) private var groups

    var body: some View {
        ForEach(groups.groups) { group in item(group.id, group.name) }
        item(SavedGroupIds.other, Copy.SavedGroups.other)
        Divider()
        item(nil, Copy.SavedGroups.takeOut)
    }

    private func item(_ id: String?, _ label: String) -> some View {
        Button {
            Task { await groups.move(saves, to: id) }
        } label: {
            if current == id { Label(label, systemImage: "checkmark") } else { Text(label) }
        }
        .disabled(current == id)
    }
}

/// G245: what a save's own page says about it: who posted it, the site's folders it is in, and one day (the day it was
/// saved when that is known, else the day it was posted, else none).
enum SaveFacts {
    struct Row: Equatable, Identifiable { let label: String; let value: String; var id: String { label } }

    static func rows(_ media: MediaBlock, today: ISODay = .today(), locale: Locale = .autoupdatingCurrent) -> [Row] {
        var rows: [Row] = []
        // A video's block names its channel under the player already (DR-38).
        if let author = media.channel, !author.isEmpty, VideoRef.resolve(media.url) == nil {
            rows.append(Row(label: Copy.Saved.postedBy, value: author))
        }
        if !media.folders.isEmpty {
            rows.append(Row(label: Copy.Saved.inFolders(media.folders.count), value: media.folders.joined(separator: ", ")))
        }
        if !media.savedFrom.isEmpty {
            rows.append(Row(label: Copy.Accounts.savedFrom, value: media.savedFrom.joined(separator: ", ")))
        }
        if let day = ISODay(media.savedDay) {
            rows.append(Row(label: Copy.Saved.savedOn, value: RelativeDay.phrase(day, today: today, locale: locale)))
        } else if let day = ISODay(media.posted) {
            rows.append(Row(label: Copy.Saved.postedOn, value: RelativeDay.phrase(day, today: today, locale: locale)))
        }
        return rows
    }
}

/// Those facts as the Group row draws its own: a label, then the words.
struct SaveFactsRows: View {
    let facts: [SaveFacts.Row]

    var body: some View {
        ForEach(facts) { fact in
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                Text(fact.label)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                Text(fact.value)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .lineLimit(2)
                    .textSelection(.enabled)
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
        }
    }
}

/// A save's card: its Group row, a menu that moves it. Reads the save's group on its own (`GET /saved/groups/of/{id}`),
/// and again after each change to his groups.
struct SavedGroupRow: View {
    let entityId: String
    var api: any SavedGroupOfAPI = APIClient.shared

    @Environment(SavedGroupsModel.self) private var groups: SavedGroupsModel?
    @State private var current: String?

    var body: some View {
        if let groups {
            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                Text(Copy.SavedGroups.cardRow)
                    .font(CicadaTheme.metaMediumFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                Menu {
                    SavedMoveItems(saves: [entityId], current: current)
                } label: {
                    Text(groups.name(of: current) ?? Copy.SavedGroups.notInAGroup)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                }
                .menuStyle(.borderlessButton)
                .fixedSize()
                .help(Copy.SavedGroups.cardHelp)
                .accessibilityLabel(Copy.SavedGroups.cardRow)
                .accessibilityValue(groups.name(of: current) ?? Copy.SavedGroups.notInAGroup)
                Spacer(minLength: 0)
            }
            .task(id: "\(entityId)|\(groups.revision)") {
                if !groups.loaded { await groups.refresh() }
                current = try? await api.fetchGroup(of: entityId)
            }
        }
    }
}

/// One save's group (`GET /saved/groups/of/{id}`): its id, `other`, or nil.
protocol SavedGroupOfAPI: Sendable {
    func fetchGroup(of id: String) async throws -> String?
}
