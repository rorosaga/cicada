import SwiftUI
import CicadaUI

/// A field that closes takes the focus with it, and a page nobody has focus in hears no key: every field on the page
/// calls this as it closes, and the page takes the keys back (found 2026-12-22: L did nothing after M and Esc).
private struct GiveBackKeysKey: EnvironmentKey {
    static let defaultValue: @MainActor @Sendable () -> Void = {}
}

extension EnvironmentValues {
    var giveBackKeys: @MainActor @Sendable () -> Void {
        get { self[GiveBackKeysKey.self] }
        set { self[GiveBackKeysKey.self] = newValue }
    }
}

enum ProjectWhen {
    /// "in 8 days" inside two weeks, "2 days late" once passed; further out the date alone says it.
    static func toGo(_ target: ISODay, today: ISODay) -> (text: String, late: Bool)? {
        let days = target - today
        if days < 0 { return (Copy.ProjectPages.late(-days), true) }
        return days <= 14 ? (RelativeDay.distance(target, today: today), false) : nil
    }

    /// A goal's day, with the year when it is not this one (DR-58).
    static func goalDay(_ day: ISODay, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        RelativeDay.absolute(day, today: today, locale: locale)
    }

    /// The day inside a sentence: the near ones by name, the rest after "on".
    static func inSentence(_ day: ISODay, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        (0...1).contains(today - day) ? RelativeDay.distance(day, today: today)
            : Copy.ProjectPages.on(RelativeDay.phrase(day, today: today, locale: locale))
    }
}

/// What a Work row says, pure.
enum ProjectWorkWords {
    static func text(_ row: ProjectWorkRow, today: ISODay, links: PageLinkIndex = .empty,
                     locale: Locale = .autoupdatingCurrent) -> String {
        if let goal = row.goal { return DayWords.inText(self.goal(goal, today: today, locale: locale), locale: locale) }
        // A person's own sentence is quoted, so its days stay as they were written.
        let quoted = row.isPersons && row.settled == nil
        let words = PageLine.plain(row.text, links: links, excerpt: quoted)
        if words.isEmpty { return OriginIconography.label(for: row.app ?? "") }
        // An answer ("Done", "Stopped") keeps the line it answers, never quoted as their sentence: the row's mark says the rest.
        return quoted ? Copy.ProjectPages.quoted(words) : words
    }

    static func goal(_ goal: ProjectWorkGoal, today: ISODay, locale: Locale = .autoupdatingCurrent) -> String {
        func day(_ raw: String?) -> String? { ISODay(raw).map { ProjectWhen.goalDay($0, today: today, locale: locale) } }
        switch goal.status {
        case "done": return Copy.ProjectPages.goalReached(goal.name)
        case "dropped": return Copy.ProjectPages.goalDropped(goal.name)
        default:
            if let was = day(goal.was), let target = day(goal.target) {
                return Copy.ProjectPages.goalMoved(goal.name, from: was, to: target)
            }
            return Copy.ProjectPages.goalSet(goal.name, for: day(goal.target))
        }
    }

    /// Places a person writes in rather than talks in.
    private static let writtenIn: Set<String> = ["apple-notes", "folder", "notion", "obsidian"]

    /// The app, then the one thing that tells this row apart: whose chat, how many conversations, how long.
    static func meta(_ row: ProjectWorkRow) -> String? {
        if row.settled == "dropped" { return Copy.Projects.stopped }
        guard let app = row.app, !row.isPersons else { return nil }
        let name = OriginIconography.label(for: app)
        if row.kind == "happening" { return Copy.ProjectPages.told(in: name) }
        var parts = [name]
        if let chat = row.chat, !chat.isEmpty { parts.append(DayWords.inText(chat)) }
        if row.folds {
            parts.append(writtenIn.contains(app) ? Copy.ProjectPages.notes(row.conversations)
                         : Copy.ProjectPages.conversations(row.conversations))
        } else {
            if row.chat == nil, let spent = Copy.ProjectPages.spent(row.minutes) { parts.append(spent) }
            if row.lines > 1 { parts.append(Copy.ProjectPages.more(row.lines - 1)) }
        }
        return parts.joined(separator: ", ")
    }

    static func clock(_ row: ProjectWorkRow, locale: Locale = .autoupdatingCurrent, timeZone: TimeZone = .autoupdatingCurrent) -> String? {
        PersonFacts.clock(row.at, locale: locale, timeZone: timeZone)
    }
}

struct NewDot: View {
    static var size: CGFloat { CicadaTheme.scaled(7) }

    var body: some View {
        Circle().fill(CicadaTheme.accent).frame(width: Self.size, height: Self.size).accessibilityHidden(true)
    }
}

/// A row whose click opens something: the hover wash the app's lists use, a stop for Tab, Return to open. The wash
/// reaches past the text so the words stay on the column's edge.
///
/// `holdsButtons`: a press or a button trait on a row's container reaches every control inside it, so VoiceOver's "Done"
/// opened the conversation instead (found 2026-12-22). Such a row gives both to its words alone (`ProjectLineWords`).
struct ProjectLineSurface: ViewModifier {
    var selected = false
    var holdsButtons = false
    let open: (() -> Void)?
    @State private var hovering = false

    func body(content: Content) -> some View {
        content
            .padding(.vertical, CicadaTheme.scaled(7))
            .frame(maxWidth: .infinity, alignment: .leading)
            .background {
                Color.clear.rowHoverFill(hovering: hovering && open != nil, selected: selected)
                    .padding(.horizontal, -CicadaTheme.scaled(8))
            }
            .contentShape(Rectangle())
            .onHover { hovering = $0 }
            .onTapGesture { open?() }
            .focusable(open != nil, interactions: .activate)
            .onKeyPress(.return) {
                guard let open else { return .ignored }
                open()
                return .handled
            }
            .modifier(ProjectLinePress(selected: selected, open: holdsButtons ? nil : open))
    }
}

/// What a click on the row does, as one press of the element it is put on.
private struct ProjectLinePress: ViewModifier {
    let selected: Bool
    let open: (() -> Void)?

    func body(content: Content) -> some View {
        if let open {
            content.accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityAction { open() }
        } else {
            content
        }
    }
}

/// The words of a row that has buttons of its own: read as one thing, and the row's press.
struct ProjectLineWords: ViewModifier {
    var selected = false
    let open: (() -> Void)?

    func body(content: Content) -> some View {
        content.accessibilityElement(children: .combine).modifier(ProjectLinePress(selected: selected, open: open))
    }
}

struct ProjectWorkRowView<Trailing: View, MenuItems: View>: View {
    let row: ProjectWorkRow
    let text: String
    let meta: String?
    let clock: String?
    var isNew = false
    var isLive = false
    var selected = false
    let owner: GraphNode?
    let open: (() -> Void)?
    @ViewBuilder let trailing: () -> Trailing
    @ViewBuilder let menu: () -> MenuItems

    var body: some View {
        let mark = CicadaTheme.scaled(20)
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            Group {
                if row.settled == "done" {
                    Image(systemName: "checkmark.circle.fill").font(CicadaTheme.font(size: 18))
                        .foregroundStyle(CicadaTheme.textTertiary)
                } else if !row.isPersons, let app = row.app {
                    OriginMark(origin: app, size: mark)
                } else if let owner {
                    EntityPicture(id: owner.id, name: owner.name, type: .person, size: 20)
                } else {
                    Image(systemName: "person.crop.circle.fill").font(CicadaTheme.font(size: 18))
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            .frame(width: mark, height: mark)
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                Text(text).font(CicadaTheme.font(size: 14, weight: .medium)).foregroundStyle(CicadaTheme.textPrimary)
                    .lineLimit(3).fixedSize(horizontal: false, vertical: true)
                if let meta {
                    HStack(spacing: CicadaTheme.scaled(6)) {
                        if isLive { LiveDot(diameter: CicadaTheme.scaled(8), color: CicadaTheme.success) }
                        Text(meta).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                    }
                }
            }
            .modifier(ProjectLineWords(selected: selected, open: open))
            .frame(maxWidth: .infinity, minHeight: mark, alignment: .leading)
            if let clock {
                Text(clock).font(CicadaTheme.metaFont).monospacedDigit().foregroundStyle(CicadaTheme.textTertiary)
                    .frame(minHeight: mark)
            }
            trailing()
        }
        .padding(.vertical, CicadaTheme.scaled(2))
        .overlay(alignment: .topLeading) {
            if isNew { NewDot().offset(x: -CicadaTheme.scaled(13), y: CicadaTheme.scaled(8)) }
        }
        // Before the surface: it adds the row's press to this element, and an element made after it would drop it.
        .modifier(ProjectWorkRowVoice(one: Trailing.self == EmptyView.self,
                                      words: [isNew ? Copy.ProjectPages.newMark : nil, row.isPersons ? Copy.ProjectPages.you : nil,
                                              row.settled == "done" ? Copy.Projects.done : nil, text, meta, clock]
                                          .compactMap { $0 }.joined(separator: ", ")))
        .modifier(ProjectLineSurface(selected: selected, holdsButtons: Trailing.self != EmptyView.self, open: open))
        .contextMenu { menu() }
    }
}

/// A row of Work is one element with one sentence; with a button of its own it is its words and that button.
private struct ProjectWorkRowVoice: ViewModifier {
    let one: Bool
    let words: String

    func body(content: Content) -> some View {
        if one {
            content.accessibilityElement(children: .ignore).accessibilityLabel(words)
        } else {
            content.accessibilityElement(children: .contain)
        }
    }
}

/// The one place a project's page asks anything (owner 21 Dec: questions weigh less and come up at their subject): at
/// most one thing that went quiet, the quietest, its answers in plain words. Change it here only.
enum ProjectAsk {
    static func pick(_ threads: [ProjectOpenThread], _ state: ProjectState.Output) -> String? {
        threads.filter { state.isQuiet($0.claimId) }
            .max { (state.thread($0.claimId)?.quietDays ?? 0) < (state.thread($1.claimId)?.quietDays ?? 0) }?.claimId
    }

    /// What is under way: the one it asks about first, so a short list never hides the question; then newest first.
    static func order(_ threads: [ProjectOpenThread], _ state: ProjectState.Output) -> [ProjectOpenThread] {
        let asked = pick(threads, state)
        let rest = threads.filter { $0.claimId != asked }.sorted { $0.since > $1.since }
        return threads.filter { $0.claimId == asked } + rest
    }
}

/// Something to do: an open circle, a half one while it is under way, a check once done. The circle is the way to finish it.
struct ProjectToDoRow: View {
    enum State { case open, underWay, done }

    let title: String
    let meta: String?
    let state: State
    var selected = false
    let blocked: Bool
    let toggle: () -> Void
    let open: (() -> Void)?
    /// The answers of the one row that asks how it went.
    var settle: ((String) -> Void)? = nil

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingMD) {
            Button(action: toggle) {
                Image(systemName: state == .done ? "checkmark.circle.fill" : state == .underWay ? "circle.lefthalf.filled" : "circle")
                    .font(CicadaTheme.font(size: 15)).foregroundStyle(CicadaTheme.textTertiary)
                    .frame(width: CicadaTheme.scaled(20)).contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain).disabled(blocked)
            .help(state == .done ? Copy.ProjectPages.reopen : Copy.ProjectPages.markDone)
            .accessibilityLabel("\(state == .done ? Copy.ProjectPages.reopen : Copy.ProjectPages.markDone): \(DayWords.inText(title))")
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                    Text(DayWords.inText(title)).font(CicadaTheme.bodyFont)
                        .foregroundStyle(state == .done ? CicadaTheme.textTertiary : CicadaTheme.textPrimary)
                        .lineLimit(3).fixedSize(horizontal: false, vertical: true)
                    if let meta { Text(meta).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1) }
                }
                .modifier(ProjectLineWords(selected: selected, open: open))
                if let settle {
                    HStack(spacing: CicadaTheme.scaled(2)) {
                        TextButton(title: Copy.Projects.done, inline: true) { settle("done") }
                        TextButton(title: Copy.Projects.stillGoing, inline: true) { settle("ongoing") }
                        TextButton(title: Copy.Projects.stopped, inline: true) { settle("dropped") }
                    }
                    .disabled(blocked)
                    .padding(.leading, -TextButton.inset(inline: true))
                }
            }
        }
        .modifier(ProjectLineSurface(selected: selected, holdsButtons: true, open: open))
        .accessibilityElement(children: .contain)
    }
}

struct ProjectGoalRow: View {
    let mark: ProjectDays.Mark
    let name: String
    let meta: String?
    let toGo: String?
    let late: Bool
    let canFinish: Bool
    let open: (() -> Void)?
    let finish: () -> Void
    let rename: ((String) -> Void)?

    @State private var hovering = false
    @State private var editing = false
    @State private var draft = ""
    @FocusState private var focused: Bool
    @Environment(\.giveBackKeys) private var giveBackKeys

    var body: some View {
        HStack(alignment: .top, spacing: CicadaTheme.spacingMD) {
            ProjectDayMark(mark: mark, side: CicadaTheme.scaled(14))
                .frame(width: CicadaTheme.scaled(20), height: CicadaTheme.scaled(18))
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(1)) {
                if editing {
                    TextField("", text: $draft)
                        .focused($focused)
                        .cicadaField(isFocused: focused, prompt: Copy.ProjectPages.goalPrompt, isEmpty: draft.isEmpty)
                        .onSubmit(commit)
                        .onExitCommand { editing = false; giveBackKeys() }
                        .onAppear { focused = true }
                } else {
                    Text(DayWords.inText(name)).font(CicadaTheme.font(size: 14, weight: mark == .met ? .regular : .semibold))
                        .foregroundStyle(mark == .met ? CicadaTheme.textSecondary : CicadaTheme.textPrimary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if let meta { Text(meta).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary) }
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            if hovering && canFinish {
                TextButton(title: Copy.Projects.done, help: Copy.ProjectPages.markDone, inline: true, action: finish)
                    .frame(height: CicadaTheme.scaled(18))
            } else if let toGo {
                Text(toGo).font(CicadaTheme.metaFont).foregroundStyle(late ? CicadaTheme.warning : CicadaTheme.textTertiary)
            }
        }
        // Read as one thing; what the pointer finds on hover is an action here.
        .accessibilityElement(children: editing ? .contain : .ignore)
        .accessibilityLabel([DayWords.inText(name), meta, toGo].compactMap { $0 }.joined(separator: ", "))
        .accessibilityActions {
            if canFinish { Button(Copy.ProjectPages.markDone, action: finish) }
        }
        .modifier(ProjectLineSurface(open: editing ? nil : open))
        .onHover { hovering = $0 }
        .contextMenu {
            if canFinish { Button(Copy.ProjectPages.markDone, action: finish) }
            if rename != nil { Button(Copy.ProjectPages.rename) { draft = name; editing = true } }
        }
    }

    private func commit() {
        let words = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        editing = false
        giveBackKeys()
        if !words.isEmpty, words != name { rename?(words) }
    }
}

/// A page that is part of the project, and why it is.
struct ProjectMemoryRow: View {
    let id: String
    let name: String
    let type: EntityType
    let why: String?
    var isFile = false
    var selected = false
    let open: () -> Void
    var takeOut: (() -> Void)? = nil
    var take: (() -> Void)? = nil
    @State private var hovering = false
    @State private var pictured = false

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            ZStack {
                if isFile {
                    Image(systemName: "doc.text").font(CicadaTheme.icon(.list)).foregroundStyle(CicadaTheme.textTertiary)
                } else {
                    EntityPicture(id: id, name: name, type: type, size: 26, imageArrived: $pictured)
                    // No made-up picture stands in for one (owner 2026-10-28): the kind's own dot marks the slot.
                    if type != .person && !pictured { TypeDot(type: type) }
                }
            }
            .frame(width: CicadaTheme.scaled(26), height: CicadaTheme.scaled(26))
            .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 0) {
                Text(DayWords.inText(name)).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1).help(DayWords.inText(name))
                if let why {
                    Text(DayWords.inText(why)).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1).help(DayWords.inText(why))
                }
            }
            .modifier(ProjectLineWords(selected: selected, open: open))
            Spacer(minLength: CicadaTheme.spacingSM)
            if let take { TextButton(title: Copy.ProjectPages.add, inline: true, action: take) }
            if let takeOut, hovering || take != nil {
                TextButton(title: Copy.ProjectPages.takeOut, help: Copy.ProjectPages.takeOutHelp, inline: true, action: takeOut)
            }
        }
        .modifier(ProjectLineSurface(selected: selected, holdsButtons: true, open: open))
        .onHover { hovering = $0 }
        .contextMenu { if let takeOut { Button(Copy.ProjectPages.takeOut, action: takeOut) } }
        .accessibilityActions { if let takeOut { Button(Copy.ProjectPages.takeOut, action: takeOut) } }
        .accessibilityElement(children: .contain)
        .accessibilityLabel([name, why].compactMap { $0.map { DayWords.inText($0) } }.joined(separator: ", "))
    }
}

/// A page's own section title with its plain actions on the right.
struct ProjectHeading<Actions: View>: View {
    let title: String
    @ViewBuilder let actions: () -> Actions

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingXS) {
            Text(title).font(CicadaTheme.font(size: 15, weight: .semibold)).foregroundStyle(CicadaTheme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: CicadaTheme.spacingSM)
            HStack(spacing: CicadaTheme.spacingXS) { actions() }.padding(.trailing, -TextButton.inset(inline: true))
        }
        .frame(height: CicadaTheme.scaled(24))   // one height, so the two columns' headings share a line
        .padding(.bottom, CicadaTheme.scaled(4))
    }
}

/// A list that grows from its own heading: the add verb opens one field under it, and a list with nothing in it shows
/// the field from the start, so an empty project is a page to fill in rather than a page of notes about being empty.
struct ProjectAddSection<Rows: View>: View {
    let title: String
    let prompt: String
    let dated: Bool
    let alwaysOpen: Bool
    let blocked: Bool
    let all: (String, () -> Void)?
    /// Bumped by the page's key for this list: open the field and take the keys.
    var request = 0
    var also: AnyView? = nil
    let save: (_ text: String, _ day: String?) -> Void
    @ViewBuilder let rows: () -> Rows

    @State private var adding = false
    @State private var text = ""
    @State private var day: Date?
    @State private var picking = false
    @FocusState private var focused: Bool
    @Environment(\.giveBackKeys) private var giveBackKeys

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ProjectHeading(title: title) {
                if let also { also }
                if !alwaysOpen, !adding {
                    TextButton(title: Copy.ProjectPages.add, inline: true, action: start).disabled(blocked)
                }
                if let all { TextButton(title: all.0, inline: true, action: all.1) }
            }
            if alwaysOpen || adding { field.padding(.bottom, CicadaTheme.scaled(6)) }
            rows()
        }
        .onChange(of: request) { _, _ in start() }
    }

    private func start() {
        adding = true
        DispatchQueue.main.async { focused = true }
    }

    private var field: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            TextField(prompt, text: $text)
                .textFieldStyle(.plain).font(CicadaTheme.bodyFont).focused($focused).disabled(blocked)
                .onSubmit(submit)
                .onExitCommand { adding = false; text = ""; focused = false; giveBackKeys() }
            if dated {
                TextButton(title: day.map { RelativeDay.absolute(ISODay.today(now: $0), today: .today()) } ?? Copy.ProjectPages.day,
                           help: Copy.ProjectPages.dayHelp, inline: true) { picking = true }
                    .popover(isPresented: $picking, arrowEdge: .bottom) {
                        DatePicker("", selection: Binding(get: { day ?? Date() }, set: { day = $0; picking = false }),
                                   in: Date()..., displayedComponents: .date)
                            .labelsHidden().datePickerStyle(.graphical).padding(CicadaTheme.spacingMD)
                    }
            }
        }
        .padding(.leading, CicadaTheme.spacingMD).padding(.trailing, CicadaTheme.scaled(5))
        .frame(height: CicadaTheme.scaled(38))
        .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.bgFocus))
        .overlay(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).strokeBorder(CicadaField.ring(focused: focused)))
    }

    private func submit() {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty, !blocked else { return }
        save(words, day.map { ISODay.today(now: $0).description })
        text = ""
        day = nil
        adding = false
        giveBackKeys()
    }
}
