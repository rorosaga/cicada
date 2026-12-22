import SwiftUI
import CicadaUI

/// G161 (the owner, 2026-09-28: "out of the 229 notes for example, see which ones it detected … a small list that
/// opens below each thing") — what a source brought in, by name, under its row: a "What came in" disclosure,
/// collapsed until the viewer opens it and remembered per channel (DR-39); open, one-line rows — the item's own title
/// and its compact age, the date in `.help` (DR-34, DR-58) — the first twenty, then "Show more" loads the next twenty
/// in place. One component wherever a source row is drawn: onboarding's Import page (`interactive: false` — a Reader
/// opened there would sit hidden under the onboarding layer), the Sources page, and the Sources detail column
/// (`style: .open`, where the list is the page's content rather than a detail under a row).
///
/// It reads `ChannelItemsCache` (never a Store domain) and keeps the last list while a newer one is read (never
/// blank). Every environment value is optional, so a host without one draws nothing rather than trapping.
///
/// Sources v3 (owner 2026-10-19) adds `.saved`: a saved source's page is this list — every thing saved from it, newest
/// first, each row with the site's own mark, the title, the day and why the person saved it (`SavedItemRow`), paged the
/// same way.
struct CapturedItemsList: View {
    enum Style { case disclosure, open, saved }

    let channel: String
    var interactive: Bool = true
    var style: Style = .disclosure

    @Environment(ChannelItemsCache.self) private var cache: ChannelItemsCache?
    @Environment(ProvenanceRouter.self) private var provenance: ProvenanceRouter?
    @Environment(AppRouter.self) private var router: AppRouter?
    @Environment(Store.self) private var store: Store?
    /// source-page-v3 — inside a source's page the page's own list is the one list: a source row's fold (Messages,
    /// WhatsApp, Telegram, Calendar, Contacts, a folder, a browser…) draws nothing there, so "What came in" is never
    /// said twice (owner 2026-10-29: a fold above a heading saying the same thing).
    @Environment(\.sourceDetailHeadShown) private var onSourcePage
    @AppStorage private var remembered: Bool

    init(channel: String, interactive: Bool = true, style: Style = .disclosure) {
        self.channel = channel
        self.interactive = interactive
        self.style = style
        _remembered = AppStorage(wrappedValue: false, CapturedItems.openKey(channel))
    }

    private var isOpen: Bool { style != .disclosure || remembered }

    /// Re-read when the list opens and whenever the channels move (`/sources/channels` ETags over the same
    /// components this list does, so a sync that brought something in lands here too; a 304 moves nothing).
    /// Sources v4 (review of #358): and when the overview moves — it rides `photos` too, so a chat photo that arrives
    /// for a chat with no page reaches its row.
    private var refreshKey: String {
        "\(channel)|\(isOpen)|\(store?.channels.loadedAt?.timeIntervalSinceReferenceDate ?? 0)"
            + "|\(store?.sourcesOverview.loadedAt?.timeIntervalSinceReferenceDate ?? 0)"
    }

    private var noun: (one: String, many: String) {
        CapturedItems.noun(channel: channel,
                           countNoun: store?.channels.value?.first { $0.id == channel }?.countNoun)
    }

    var body: some View {
        if let cache, !(style == .disclosure && onSourcePage) {
            VStack(alignment: .leading, spacing: 0) {
                switch style {
                case .disclosure: disclosure
                case .open: SectionLabel(Copy.capturedTitle).frame(minHeight: CicadaTheme.scaled(28), alignment: .leading)
                case .saved: SectionLabel(Copy.savedListTitle).frame(minHeight: CicadaTheme.scaled(28), alignment: .leading)
                }
                if isOpen { content(cache) }
            }
            .task(id: refreshKey) {
                guard isOpen else { return }
                await cache.refresh(channel)
            }
        }
    }

    // MARK: The disclosure

    private var disclosure: some View {
        DisclosureHeader(title: Copy.capturedTitle, isOpen: remembered, help: Copy.capturedHelp, fillsWidth: true) {
            remembered.toggle()
        }
    }

    // MARK: The rows

    @ViewBuilder
    private func content(_ cache: ChannelItemsCache) -> some View {
        if let list = cache.list(channel) {
            if list.items.isEmpty {
                line(style == .saved ? Copy.savedListNone
                                     : channel == "contacts-local" ? Copy.capturedNoPeople : Copy.capturedNone)
            } else if style == .saved {
                let today = ISODay.today()
                // Lazy: a page holds every row "Show more" brought in, thousands at the owner's scale.
                LazyVStack(spacing: CicadaTheme.scaled(RowMetrics.twoLineGap)) {
                    ForEach(list.items, id: \.self) { item in
                        SavedItemRow(item: item, today: today,
                                     route: CapturedItemRoute.of(item, interactive: interactive), open: go,
                                     leftLine: CapturedItems.leftLine(item, channel: channel),
                                            placeChannel: interactive ? channel : nil)
                    }
                }
                if list.hasMore { showMore(list, loading: cache.isLoadingMore(channel), cache: cache) }
            } else {
                let today = ISODay.today()
                VStack(spacing: 0) {
                    ForEach(list.items, id: \.self) { item in
                        if item.videos != nil && interactive {
                            // Sources v4 — a watched day opens in place to that day's videos.
                            WatchedDayRow(item: item, today: today)
                        } else if item.kind == .chat && interactive {
                            // Sources v4 (review of #358) — one row per chat, opening in place to its sittings.
                            ChatSittingsRow(item: item, today: today, open: go)
                        } else {
                            CapturedItemRow(item: item, today: today,
                                            route: CapturedItemRoute.of(item, interactive: interactive), open: go,
                                            leftLine: CapturedItems.leftLine(item, channel: channel),
                                            placeChannel: interactive ? channel : nil)
                        }
                    }
                }
                if list.hasMore { showMore(list, loading: cache.isLoadingMore(channel), cache: cache) }
            }
        } else {
            switch cache.phase(channel) {
            case .failed(let why): line(why)
            case .gone: line(Copy.capturedNone)
            case .idle, .loading, .loaded:
                // DR-43 — the first read is the list pages' own state: words over a still skeleton, no spinner.
                ListSkeleton(message: Copy.capturedLoading, rows: 3)
                    .padding(.vertical, CicadaTheme.spacingSM)
            }
        }
    }

    private func line(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.metaFont)
            .foregroundStyle(CicadaTheme.textTertiary)
            .lineLimit(1)
            .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine), alignment: .leading)
            .help(text)
    }

    private func showMore(_ list: ChannelItemsList, loading: Bool, cache: ChannelItemsCache) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            // The next page says so in words on its own button (DR-43: words, no spinner).
            TextButton(title: loading ? Copy.capturedLoadingMore : Copy.capturedShowMore) {
                Task { await cache.loadMore(channel) }
            }
            .disabled(loading)
            Spacer(minLength: CicadaTheme.spacingSM)
            Text(Copy.capturedShown(list.items.count, of: list.total, noun: noun))
                .font(CicadaTheme.metaFont)
                .monospacedDigit()
                .foregroundStyle(CicadaTheme.textTertiary)
                .lineLimit(1)
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine))
        .padding(.horizontal, CicadaTheme.scaled(10))
    }

    /// Every hand-off closes Settings first (the Saved and Clusters routes do so themselves), so the Reader or the
    /// card is never left under the panel.
    private func go(_ route: CapturedItemRoute) {
        switch route {
        case .reader(let episode, let title):
            router?.closeSettings()
            provenance?.open(ReaderTarget(episode: episode, knownTitle: title))
        case .feed(let id):
            router?.routeToSavedItem(id)
        case .entity(let id):
            router?.routeToClustersEntity(id)
        }
    }
}

/// One captured item: its title and compact age on one 36 pt line (DR-34), the full date in `.help` (DR-58). A row
/// that opens something is a button with the row hover (DR-48: a fill, never a lift); a preview row is plain text.
struct CapturedItemRow: View {
    let item: ChannelItem
    let today: ISODay
    let route: CapturedItemRoute?
    let open: (CapturedItemRoute) -> Void
    /// G191 v4 — the bookmark left its browser: the row is dimmed and says so (help and spoken).
    var leftLine: String? = nil
    /// G161 (ROR-111) — the channel to ask for this item's place; nil draws no control (a preview).
    var placeChannel: String? = nil

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        row.modifier(ItemPlaceControl(kind: shownPlace, title: item.title) {
            try await APIClient.shared.fetchItemPlace(channel: placeChannel ?? "", item: item.id)
        })
    }

    private var shownPlace: ItemPlaceKind? { placeChannel == nil ? nil : item.placeKind }

    @ViewBuilder
    private var row: some View {
        let age = CapturedItems.age(item, today: today)
        if let route {
            Button { open(route) } label: { label(age) }
                .buttonStyle(.cicadaPlain)
                .onHover { hovering = $0 }
                .help(Copy.capturedOpenHelp(item.kind))
                .accessibilityLabel(Copy.capturedRowLabel(item.title, age: age?.help, left: leftLine))
                .accessibilityHint(Copy.capturedOpenHelp(item.kind))
        } else {
            label(age)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(Copy.capturedRowLabel(item.title, age: age?.help, left: leftLine))
        }
    }

    private func label(_ age: (text: String, help: String)?) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            // Sources v4 — a Messages row leads with the chat's face (its photo, else a ring with a letter).
            if let chat = item.chat {
                ChatFace(chat: chat, side: CicadaTheme.scaled(20))
            }
            Text(DayWords.inText(item.title))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(leftLine == nil ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                .lineLimit(1)
                .truncationMode(.tail)
            Spacer(minLength: CicadaTheme.spacingSM)
            if let leftLine {
                Image(systemName: "bookmark.slash")
                    .font(CicadaTheme.metaFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .help(leftLine)
            }
            if let age {
                Text(age.text)
                    .font(CicadaTheme.metaFont)
                    .monospacedDigit()
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
                    .help(age.help)
            }
        }
        .frame(minHeight: CicadaTheme.scaled(RowMetrics.oneLine))
        .padding(.trailing, ItemPlaceControl.reserve(shownPlace))
        .padding(.horizontal, CicadaTheme.scaled(10))
        .rowHoverFill(hovering: hovering && route != nil)
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        .contentShape(Rectangle())
    }
}

/// Sources v3 — one saved thing as a two-line row (DR-34: 56 pt, 2 pt apart, DR-35): the site's own mark (`SiteIcon` —
/// the site's own icon, asked of that site by the backend (owner ruling 2026-10-19), else a bundled family mark, else a
/// ring monogram of the site; never the browser's mark), the title and the day on the first line, and on the second why the person saved it — their own
/// words, then the reasons they tapped — and the site. A row opens where a saved item opens today (Sleep › Saved,
/// `CapturedItemRoute`); hover is a fill (DR-48, DR-63).
struct SavedItemRow: View {
    let item: ChannelItem
    let today: ISODay
    let route: CapturedItemRoute?
    let open: (CapturedItemRoute) -> Void
    var leftLine: String? = nil
    /// G161 (ROR-111) — the channel to ask for this item's place; nil draws no control (a preview).
    var placeChannel: String? = nil

    @State private var hovering = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        row.modifier(ItemPlaceControl(kind: shownPlace, title: item.title) {
            try await APIClient.shared.fetchItemPlace(channel: placeChannel ?? "", item: item.id)
        })
    }

    private var shownPlace: ItemPlaceKind? { placeChannel == nil ? nil : item.placeKind }

    @ViewBuilder
    private var row: some View {
        let day = SavedItemText.day(item, today: today)
        let spoken = Copy.savedRowLabel(item.title, day: day?.help, why: SavedItemText.whySpoken(item),
                                        host: item.host, left: leftLine)
        if let route {
            Button { open(route) } label: { label(day) }
                .buttonStyle(.cicadaPlain)
                .onHover { hovering = $0 }
                .help(Copy.capturedOpenHelp(item.kind))
                .accessibilityLabel(spoken)
                .accessibilityHint(Copy.capturedOpenHelp(item.kind))
        } else {
            label(day)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(spoken)
        }
    }

    /// Owner ruling 2026-10-19: the site's own icon, asked of that site only (never an icon service), now that the
    /// person opened this list; a bundled family mark or a monogram until — or unless — it arrives (`SavedLinkMark`).
    /// marks-2 (owner 2026-10-20: "none of the YouTube stuff shows thumbnails"): a saved YouTube video draws its still
    /// instead, as a watched day's row does.
    @ViewBuilder
    private var mark: some View {
        if let still = SavedItemText.stillPath(item) {
            VideoStill(path: still)
        } else if item.book == true {
            // Ruling 61: a book's cover, or nothing (owner 2026-10-28: no glyph or monogram stands in).
            BookCoverThumb(path: item.cover)
        } else {
            SavedLinkMark(mark: SavedItemText.mark(item))
        }
    }

    private func label(_ day: (text: String, help: String)?) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.scaled(10)) {
            mark.opacity(leftLine == nil ? 1 : 0.6)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                    Text(DayWords.inText(item.title))
                        .font(CicadaTheme.bodyFont)
                        .foregroundStyle(leftLine == nil ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    Spacer(minLength: CicadaTheme.spacingSM)
                    if let leftLine {
                        Image(systemName: "bookmark.slash")
                            .font(CicadaTheme.metaFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .help(leftLine)
                    }
                    if let day {
                        Text(day.text)
                            .font(CicadaTheme.metaFont)
                            .monospacedDigit()
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                            .fixedSize()
                            .help(day.help)
                    }
                }
                if let line = SavedItemText.line(item) {
                    Text(line)
                        .font(CicadaTheme.metaFont)
                        .foregroundStyle(SavedItemText.words(item) != nil ? CicadaTheme.textSecondary
                                                                          : CicadaTheme.textTertiary)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .help(line)
                }
            }
        }
        .frame(maxWidth: .infinity, minHeight: CicadaTheme.scaled(RowMetrics.twoLine),
               maxHeight: CicadaTheme.scaled(RowMetrics.twoLine), alignment: .leading)
        .padding(.trailing, ItemPlaceControl.reserve(shownPlace))
        .padding(.horizontal, CicadaTheme.scaled(10))
        .rowHoverFill(hovering: hovering && route != nil)
        .animation(CicadaMotion.hover(reduceMotion: reduceMotion), value: hovering)
        .contentShape(Rectangle())
    }
}
