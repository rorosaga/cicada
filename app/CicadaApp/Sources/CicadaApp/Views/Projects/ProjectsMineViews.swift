import SwiftUI
import CicadaUI

// Projects v2 (TODO ruling 45) — the editable header and the "project knowledge" side panel (Q7, DESIGN_RULES §9
// 2026-10-27). Direction D: SF only, depth is a ring (DR-9), grouped blocks on `bgOption`, one text field (DR-76), one
// labelled add button (DR-75), one primary action per sheet (DR-40). Projects v3 (2026-10-28): no folds, the panel's
// blocks are open and capped with "All N" (decision 17). Ruling 56: nothing is suggested.

// MARK: - The header

/// The project's head (DR-74's focus-card head line): the name as the 22 pt H1 and the person's description as body
/// prose, both edited in place on a click (⏎ saves, Esc cancels). How it came to be theirs and who last set the
/// description are in the head's `.help`, never a drawn line (Projects v3, owner 2026-10-28: the head was too dense).
struct ProjectHeaderEditor: View {
    let ref: ProjectRef
    let blocked: Bool
    /// False where the page already says the name: only the description is edited here.
    var showsName = true
    let save: (_ name: String?, _ description: String?) -> Void

    @State private var editing: Field?
    @State private var draft = ""
    @FocusState private var focused: Bool

    enum Field { case name, description }

    /// The words the meta line used to draw: how the project is the person's, and who last edited its description.
    static func provenance(_ ref: ProjectRef) -> String {
        let started = Copy.ProjectsMine.startedLine(ref.mine ? ref.mineVia : nil, day: ref.created)
        let edited = ref.description == nil ? nil : ref.descriptionBy.map { Copy.ProjectsMine.editedBy($0.by, day: $0.day) }
        return Copy.ProjectsOpen.headerHelp(started, edited)
    }

    var body: some View {
        let about = Self.provenance(ref)
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
            if !showsName {
                EmptyView()
            } else if editing == .name {
                field(prompt: Copy.ProjectsMine.namePlaceholder, font: CicadaTheme.rowFont)
            } else {
                Text(ref.name)
                    .font(CicadaTheme.displayFont(size: 22))
                    .tracking(CicadaTheme.displayTracking(size: 22))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .onTapGesture { begin(.name, ref.name) }
                    .help(blocked ? Copy.Projects.sleepBusy : about + "\n" + Copy.ProjectsMine.editNameHelp)
                    .accessibilityAddTraits(.isHeader)
                    .accessibilityHint(about)
            }
            if editing == .description {
                editor
            } else if let text = ref.description, !text.isEmpty {
                // The person's words are the page's lead (owner 2026-11-04), paragraphs and all; Sleep never writes
                // them (Q5).
                Text(text)
                    .font(CicadaTheme.detailBodyFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .lineSpacing(CicadaTheme.scaled(3))
                    .fixedSize(horizontal: false, vertical: true)
                    .onTapGesture { begin(.description, text) }
                    .help(blocked ? Copy.Projects.sleepBusy : about + "\n" + Copy.ProjectsMine.editDescriptionHelp)
            } else if showsName || ref.oneLiner.contains("\n"), !ref.oneLiner.isEmpty {
                // Sleep's first line stands in until the person writes theirs; a click starts their own (Projects v3:
                // one line here, never the line plus an "Add a description" button). Under the page's own title that line is
                // already there, so About says it again only when there is more of it.
                Text(ref.oneLiner)
                    .font(CicadaTheme.detailBodyFont)
                    .foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(showsName ? 2 : nil).fixedSize(horizontal: false, vertical: true)
                    .onTapGesture { begin(.description, "") }
                    .help(blocked ? Copy.Projects.sleepBusy : about + "\n" + Copy.ProjectsMine.addDescription)
            } else {
                TextButton(title: Copy.ProjectsMine.addDescription, flushLeading: true,
                           action: { begin(.description, "") })
                    .disabled(blocked)
            }
        }
        // Review of #493: a draft is never lost — clicking elsewhere (another project, which rebuilds this column)
        // saves it to THIS project, as ⏎ would; only Esc drops it.
        .onChange(of: focused) { _, isFocused in
            if !isFocused, editing != nil { commit() }
        }
        .onDisappear { if editing != nil { commit() } }
    }

    private func field(prompt: String, font: Font) -> some View {
        TextField("", text: $draft)
            .font(font)
            .focused($focused)
            .cicadaField(isFocused: focused, prompt: prompt, isEmpty: draft.isEmpty)
            .onSubmit { commit() }
            // Esc cancels: `editing` goes first, so the focus loss that follows saves nothing.
            .onExitCommand { Instant.run { editing = nil } }
            .onAppear { focused = true }
    }

    /// The description in DR-76's long form: Return starts a new line, ⌘Return saves, Esc cancels, a click away saves.
    private var editor: some View {
        TextEditor(text: $draft)
            .focused($focused)
            .cicadaEditor(isFocused: focused, prompt: Copy.ProjectsMine.newDescription, isEmpty: draft.isEmpty,
                          minHeight: 120)
            .onKeyPress(keys: [.return]) { press in
                guard press.modifiers.contains(.command) else { return .ignored }
                commit()
                return .handled
            }
            .onExitCommand { Instant.run { editing = nil } }
            .onAppear { focused = true }
    }

    private func begin(_ field: Field, _ text: String) {
        guard !blocked else { return }
        draft = text
        editing = field
    }

    private func commit() {
        if let change = ProjectHeaderDraft.change(editing, draft: draft, ref: ref) { save(change.name, change.description) }
        editing = nil
    }
}

/// A grouped block of New project's side panel.
enum ProjectKnowledgePanel {
    /// One of the panel's grouped blocks (DR-9: a ring, never a shadow).
    static func block<C: View>(@ViewBuilder _ content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) { content() }
            .padding(CicadaTheme.spacingMD)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(CicadaTheme.shape(CicadaTheme.cornerRadius).fill(CicadaTheme.bgOption))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadius))
    }
}

// MARK: - Add an influence

/// Add an influence (mockup 3): step 1 a field plus option rows — the pages already in memory first, "Something new"
/// last, a link when it is one (DR-42: one tap picks); step 2 an optional "how" chip and the person's own sentence,
/// then one primary "Add influence". A name that matches no page stays plain text (Q9).
struct AddInfluenceSheet: View {
    let candidates: [(id: String, name: String, type: String)]
    let submit: (_ url: String?, _ what: String?, _ entity: String?, _ how: String?, _ note: String?) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @State private var picked: Pick?
    @State private var how = "inspired"
    @State private var note = ""
    @FocusState private var focused: Bool

    enum Pick: Equatable { case link(String), page(String, String), new(String) }

    private var trimmed: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var isLink: Bool { trimmed.lowercased().hasPrefix("http://") || trimmed.lowercased().hasPrefix("https://") }
    private var matches: [(id: String, name: String, type: String)] {
        guard trimmed.count >= 2, !isLink else { return [] }
        let q = trimmed.lowercased()
        return Array(candidates.filter { $0.name.lowercased().contains(q) }.prefix(5))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.ProjectsMine.influenceTitle).font(CicadaTheme.displayFont(size: 22))
                .tracking(CicadaTheme.displayTracking(size: 22))
                .foregroundStyle(CicadaTheme.textPrimary)
            if let picked { stepTwo(picked) } else { stepOne }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(480))
        .background(CicadaTheme.bgBase)
    }

    private var stepOne: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            TextField("", text: $text)
                .focused($focused)
                .cicadaField(isFocused: focused, prompt: Copy.ProjectsMine.influencePlaceholder, isEmpty: text.isEmpty)
                .onAppear { focused = true }
            if isLink {
                option(Copy.ProjectsMine.aLink(trimmed), glyph: "link") { picked = .link(trimmed) }
            } else if !trimmed.isEmpty {
                if !matches.isEmpty { SectionLabel(Copy.ProjectsMine.alreadyInMemory) }
                ForEach(matches, id: \.id) { m in
                    option(m.name, glyph: "circle.fill") { picked = .page(m.id, m.name) }
                }
                option(Copy.ProjectsMine.somethingNew(trimmed), glyph: "plus") { picked = .new(trimmed) }
            }
            HStack { Spacer(); NeutralButton(title: Copy.ProjectsMine.cancel, shortcut: .cancelAction) { dismiss() } }
        }
    }

    private func stepTwo(_ pick: Pick) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            SectionLabel(Copy.ProjectsMine.howTitle)
            Picker("", selection: $how) {
                Text(Copy.ProjectsMine.howInspired).tag("inspired")
                Text(Copy.ProjectsMine.howReference).tag("reference")
                Text(Copy.ProjectsMine.howUses).tag("uses")
                Text(Copy.ProjectsMine.howPerson).tag("person")
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            TextField("", text: $note, axis: .vertical)
                .lineLimit(1...4)
                .cicadaField(prompt: Copy.ProjectsMine.notePlaceholder, isEmpty: note.isEmpty)
            HStack {
                TextButton(title: Copy.ProjectsMine.back, action: { picked = nil })
                Spacer()
                PrimaryActionButton(title: Copy.ProjectsMine.addInfluenceButton) { send(pick) }
                    .keyboardShortcut(.defaultAction)
            }
        }
    }

    private func option(_ title: String, glyph: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: glyph).font(CicadaTheme.icon(.badge)).foregroundStyle(CicadaTheme.textTertiary)
                Text(title).font(CicadaTheme.detailBodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                Spacer()
            }
            .padding(CicadaTheme.scaled(10))
            .background(CicadaTheme.shape(CicadaTheme.cornerRadiusSmall).fill(CicadaTheme.bgOption))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
    }

    private func send(_ pick: Pick) {
        let words = note.trimmingCharacters(in: .whitespacesAndNewlines)
        switch pick {
        case .link(let url): submit(url, nil, nil, how, words.isEmpty ? nil : words)
        case .page(let id, _): submit(nil, nil, id, how, words.isEmpty ? nil : words)
        case .new(let name): submit(nil, name, nil, how, words.isEmpty ? nil : words)
        }
        dismiss()
    }
}

/// Q7 (DESIGN_RULES §9, 2026-10-27): the card and the knowledge panel side by side when there is room, the panel folded
/// under the card when there is not.
enum ProjectKnowledgeLayout {
    static let panelWidth: CGFloat = 312
    static let cardWidth: CGFloat = 640
    static let gap: CGFloat = 24
    /// The narrowest card and panel that still sit side by side, in units.
    static let floor: CGFloat = cardWidth * 0.85 + panelWidth + gap

    static func sideBySide(available: CGFloat) -> Bool {
        available >= CicadaTheme.scaled(floor)
    }
}


/// What a header edit sends, if anything: a non-empty new name, or a description that differs (an empty one clears it).
enum ProjectHeaderDraft {
    static func change(_ field: ProjectHeaderEditor.Field?, draft: String, ref: ProjectRef)
        -> (name: String?, description: String?)? {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        switch field {
        case .name where !text.isEmpty && text != ref.name: return (text, nil)
        case .description where text != (ref.description ?? ""): return (nil, text)
        default: return nil
        }
    }
}
