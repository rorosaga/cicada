import SwiftUI
import CicadaUI

/// Settings → Storage (owner 2026-12-05: "how much storage cicada is taking and a breakdown, snappy").
///
/// A total and a stacked bar like the system's own Storage, then the breakdown: each bank (its pages, conversations,
/// fact ledgers, bookkeeping, pictures and history), Recently Deleted (a link to its page, whose Delete All is ruling
/// 98's hard delete), then every other category by its bar segment. Clear is offered only on a disposable row (the word
/// index, logos, previews, working caches and the app's caches). Opens on the last numbers (`StorageModel.shared`, and
/// the backend's own kept snapshot), never a spinner first; a running measure changes them in place.
struct StorageSettingsView: View {
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var model = StorageModel.shared
    @State private var expanded: Set<String> = []
    @State private var confirming: StorageUsage.Row?

    private var usage: StorageUsage { model.usage ?? .empty }

    var body: some View {
        SettingsPage(section: .storage) {
            SettingsGroupCard { summary }
            if !usage.banks.isEmpty {
                // The banks' sum: each bank is its pages and conversations, its history and its pictures, the swatches
                // in its disclosure matching the bar's segments.
                SettingsGroupCard(header: Copy.Storage.memory,
                                  trailingHeader: StorageModel.bytes(usage.banks.reduce(0) { $0 + $1.bytes })) { banks }
            }
            ForEach(StorageSettingsView.listedGroups(usage), id: \.id) { group in
                SettingsGroupCard(header: group.label, trailingHeader: StorageModel.bytes(group.bytes)) {
                    rows(usage.rows(in: group.id).filter { $0.bytes > 0 })
                }
            }
        }
        .animation(CicadaMotion.standard(reduceMotion: reduceMotion), value: usage)
        .task {
            await model.load()
            await model.reportAppFolders()
        }
        .confirmationDialog(Copy.Storage.clearTitle, isPresented: Binding(
            get: { confirming != nil }, set: { if !$0 { confirming = nil } }), presenting: confirming) { row in
            Button(Copy.Storage.clear) { Task { await model.clear(row) } }
            Button(Copy.Storage.cancel, role: .cancel) {}
        } message: { _ in
            Text(Copy.Storage.clearLine)
        }
    }

    /// The groups listed under the banks: every one with room except the banks' own (memory and history, which the
    /// bank rows already break down).
    static func listedGroups(_ usage: StorageUsage) -> [StorageUsage.Group] {
        usage.groups.filter { !["memory", "history"].contains($0.id) && $0.bytes > 0
            && usage.rows(in: $0.id).contains { $0.bytes > 0 } }
    }

    // MARK: The total and the bar

    private var summary: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(alignment: .firstTextBaseline) {
                Text(StorageModel.bytes(usage.totalBytes))
                    .font(CicadaTheme.font(size: 22, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .contentTransition(.numericText())
                    .opacity(model.usage == nil ? 0 : 1)
                Spacer()
                Text(measuredLine)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
            }
            if model.failed {
                HStack {
                    Text(Copy.Storage.unreachable)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                    Spacer()
                    NeutralButton(title: Copy.Storage.retry, size: .compact) { Task { await model.load() } }
                }
            }
            StorageBar(segments: usage.barSegments, total: usage.totalBytes)
            StorageLegend(segments: usage.barSegments)
            if let note = model.note {
                Text(note)
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .task(id: note) {
                        try? await Task.sleep(for: .seconds(4))
                        if model.note == note { model.note = nil }
                    }
            }
        }
        .padding(CicadaTheme.spacingMD)
        .settingsRow(.storageTotal)
    }

    private var measuredLine: String {
        if usage.measuring { return Copy.Storage.measuring }
        guard let raw = usage.measuredAt, let date = ISO8601DateFormatter().date(from: raw) else { return "" }
        let f = RelativeDateTimeFormatter()
        f.unitsStyle = .full
        return Copy.Storage.measured(f.localizedString(for: date, relativeTo: Date()))
    }

    // MARK: Banks

    @ViewBuilder
    private var banks: some View {
        ForEach(Array(usage.banks.enumerated()), id: \.element.id) { index, bank in
            if index > 0 { SettingsDivider() }
            bankRow(bank)
        }
        SettingsDivider()
        let active = usage.banks.first(where: \.active)
        let waiting = active?.recentlyDeleted.count ?? 0
        SettingsRow(.storageRecentlyDeleted, title: Copy.Storage.recentlyDeleted,
                    detail: waiting > 0 ? Copy.Storage.waiting(waiting) : Copy.Storage.nothingDeleted) {
            NeutralButton(title: Copy.Storage.open, size: .compact) { router?.routeToPage(.recentlyDeleted) }
        }
    }

    private func bankRow(_ bank: StorageUsage.Bank) -> some View {
        let open = expanded.contains(bank.id)
        return VStack(alignment: .leading, spacing: 0) {
            Button {
                withAnimation(CicadaMotion.groupExpand(reduceMotion: reduceMotion)) {
                    if open { expanded.remove(bank.id) } else { expanded.insert(bank.id) }
                }
            } label: {
                HStack(spacing: CicadaTheme.spacingSM) {
                    DisclosureChevron(isOpen: open)
                    Text(bank.name)
                        .font(CicadaTheme.font(size: 15, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    if bank.active { StatusDot(word: Copy.Storage.inUse, on: true) }
                    Spacer(minLength: CicadaTheme.spacingMD)
                    size(bank.bytes)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("\(bank.name), \(StorageModel.bytes(bank.bytes))")
            .accessibilityHint(open ? Copy.Storage.hideDetails : Copy.Storage.showDetails)
            .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
            .padding(.horizontal, CicadaTheme.spacingMD)
            if open {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                    ForEach(bank.rows.filter { $0.bytes > 0 }) { row in
                        HStack(spacing: CicadaTheme.spacingSM) {
                            StorageSwatch(group: row.group)
                            Text(row.label)
                                .font(CicadaTheme.metaFont)
                                .foregroundStyle(CicadaTheme.textSecondary)
                            Spacer()
                            size(row.bytes, font: CicadaTheme.metaFont)
                        }
                    }
                }
                .padding(.leading, CicadaTheme.spacingMD + CicadaTheme.scaled(19))
                .padding(.trailing, CicadaTheme.spacingMD)
                .padding(.bottom, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
                .transition(.opacity)
            }
        }
        .settingsRow(SettingsRowID("storageBank:\(bank.id)"))
    }

    // MARK: Other rows

    @ViewBuilder
    private func rows(_ list: [StorageUsage.Row]) -> some View {
        ForEach(Array(list.enumerated()), id: \.element.id) { index, row in
            if index > 0 { SettingsDivider() }
            HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(row.label)
                        .font(CicadaTheme.font(size: 15, weight: .medium))
                        .foregroundStyle(CicadaTheme.textPrimary)
                    if !row.note.isEmpty {
                        Text(row.note)
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                    }
                }
                Spacer(minLength: CicadaTheme.spacingMD)
                size(row.bytes)
                if row.clearable {
                    NeutralButton(title: Copy.Storage.clear, size: .compact, isDisabled: model.clearing != nil) {
                        if row.id == "word_index" { confirming = row } else { Task { await model.clear(row) } }
                    }
                }
            }
            .padding(.vertical, CicadaTheme.spacingSM + CicadaTheme.scaled(2))
            .padding(.horizontal, CicadaTheme.spacingMD)
            .settingsRow(SettingsRowID("storage:\(row.id)"))
        }
    }

    private func size(_ bytes: Int64, font: Font = CicadaTheme.bodyFont) -> some View {
        Text(StorageModel.bytes(bytes))
            .font(font)
            .monospacedDigit()
            .foregroundStyle(CicadaTheme.textSecondary)
            .contentTransition(.numericText())
    }
}

// MARK: - The bar

/// One hue per bar segment, from the sidebar tiles' palette (DR-82's hues, never a data or semantic hue), and a neutral
/// grey for logs and other files, as the system's own Storage greys its system data. Lavender is left out: beside the
/// search model's purple the two read as one. The legend always names each, so the hue never carries meaning alone.
enum StorageHue {
    static func color(_ group: String) -> Color {
        switch group {
        case "memory": CicadaTheme.tileHome
        case "history": CicadaTheme.tileTraces
        case "indexes": CicadaTheme.tileProjects
        case "caches": CicadaTheme.tileClusters
        case "media": CicadaTheme.tileSources
        case "model": CicadaTheme.tileAgents
        case "system": CicadaTheme.textTertiary
        default: CicadaTheme.tileGraph   // the app
        }
    }
}

struct StorageBar: View {
    let segments: [StorageUsage.Group]
    let total: Int64

    var body: some View {
        GeometryReader { geo in
            HStack(spacing: 1) {
                ForEach(segments) { segment in
                    Rectangle()
                        .fill(StorageHue.color(segment.id))
                        .frame(width: width(segment, in: geo.size.width))
                }
                Spacer(minLength: 0)
            }
        }
        .frame(height: CicadaTheme.scaled(14))
        .background(CicadaTheme.wash)
        .clipShape(CicadaTheme.shape(CicadaTheme.radiusXS))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Copy.Storage.accessibilityBar(segments.map { "\($0.label) \(StorageModel.bytes($0.bytes))" }))
    }

    private func width(_ segment: StorageUsage.Group, in full: CGFloat) -> CGFloat {
        guard total > 0 else { return 0 }
        let gaps = CGFloat(max(0, segments.count - 1))
        return max(2, (full - gaps) * CGFloat(segment.bytes) / CGFloat(total))
    }
}

struct StorageSwatch: View {
    let group: String
    var body: some View {
        Circle().fill(StorageHue.color(group)).frame(width: 8, height: 8)
    }
}

struct StorageLegend: View {
    let segments: [StorageUsage.Group]

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: CicadaTheme.scaled(170)), alignment: .leading)],
                  alignment: .leading, spacing: CicadaTheme.spacingXS) {
            ForEach(segments) { segment in
                HStack(spacing: CicadaTheme.spacingXS + 2) {
                    StorageSwatch(group: segment.id)
                    Text(segment.label)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary)
                    Text(StorageModel.bytes(segment.bytes))
                        .font(CicadaTheme.metaFont)
                        .monospacedDigit()
                        .foregroundStyle(CicadaTheme.textTertiary)
                        .contentTransition(.numericText())
                }
            }
        }
    }
}
