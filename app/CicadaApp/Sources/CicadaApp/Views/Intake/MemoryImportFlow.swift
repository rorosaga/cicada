import AppKit
import SwiftUI
import CicadaUI

/// Owner 2026-12-01 — "Bring your memory": pick an AI app, then three steps with one button each (copy the prompt
/// tuned to that app, open it, paste its answer), then what the answer holds, then Add — with Undo after. One view for
/// both hosts (onboarding's Memory step and the Sources page's AI apps detail), so the two can never differ; the host
/// adds what is around it (a headline, the full-chat-history fold). Only the current step's button is filled.
struct MemoryImportFlow: View {
    @Bindable var model: MemoryImportModel
    /// The tile grid's minimum tile width (onboarding's column is wider than a Sources detail).
    var tileWidth: CGFloat = 148

    @FocusState private var editorFocused: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
            if model.loadFailed {
                Text(Copy.MemoryImport.providersFailed).font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.danger)
            }
            tiles
            if let provider = model.selected {
                Group {
                    switch model.phase {
                    case .steps, .reading, .failed: steps(provider)
                    case .preview(let preview), .adding(let preview): previewCard(preview, provider: provider)
                    case .added(let added): addedCard(added, provider: provider)
                    case .undone(let read): undoneCard(read: read)
                    }
                }
            }
        }
        // A phase swaps in place, never cross-faded: two states drawn at once over one another read as noise.
        .animation(CicadaMotion.morph(reduceMotion: reduceMotion), value: model.selected?.id)
        .task { await model.load() }
    }

    // MARK: The apps

    private var tiles: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: CicadaTheme.scaled(tileWidth)), spacing: CicadaTheme.spacingSM)],
                  alignment: .leading, spacing: CicadaTheme.spacingSM) {
            ForEach(model.providers) { provider in tile(provider) }
        }
    }

    private func tile(_ provider: MemoryProvider) -> some View {
        let on = model.selected?.id == provider.id
        return Button { model.selected = provider } label: {
            HStack(spacing: CicadaTheme.spacingSM) {
                LogoTile(logo: provider.logo, name: provider.name, density: .dense,
                         systemFallback: "ellipsis.bubble", glyphProminent: true)
                Text(provider.isOther ? Copy.MemoryImport.other : provider.name)
                    .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .padding(.vertical, CicadaTheme.spacingXS)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(on ? CicadaTheme.bgSelected : CicadaTheme.bgFocus,
                        in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityLabel(provider.name)
        .accessibilityAddTraits(on ? [.isSelected] : [])
    }

    // MARK: The three steps

    private func steps(_ provider: MemoryProvider) -> some View {
        let name = provider.isOther ? nil : provider.name
        let current = model.step
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            // Owner 2026-12-01: no words that repeat a control. Step 1 is its button alone (the circle's tick says it
            // was copied); the others say what to do there, beside a button that does a different thing.
            stepRow(1, title: nil, done: model.copied, current: current == .copy) {
                stepButton(Copy.MemoryImport.copy, systemImage: "doc.on.doc", primary: current == .copy) {
                    model.copyPrompt()
                }
            }
            stepRow(2, title: name.map(Copy.MemoryImport.openStep) ?? Copy.MemoryImport.openStepOther,
                    done: model.opened, current: current == .open) {
                if provider.chatURL != nil, let name {
                    stepButton(Copy.MemoryImport.open(name), systemImage: "arrow.up.right", primary: current == .open) {
                        model.openProvider { NSWorkspace.shared.open($0) }
                    }
                }
            }
            stepRow(3, title: name.map(Copy.MemoryImport.pasteStep) ?? Copy.MemoryImport.pasteStepOther,
                    done: false, current: current == .paste) {
                IconButton(systemName: "doc.on.clipboard", help: Copy.MemoryImport.pasteHelp) {
                    model.pasteFromClipboard()
                }
            }
            TextEditor(text: $model.answer)
                .focused($editorFocused)
                .cicadaEditor(isFocused: editorFocused, prompt: "",
                              isEmpty: model.answer.isEmpty, minHeight: 120)
                .frame(maxHeight: CicadaTheme.scaled(220))
                .padding(.leading, CicadaTheme.scaled(Self.stepIndent))
            if case .failed(let reason) = model.phase {
                Text(reason).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, CicadaTheme.scaled(Self.stepIndent))
            }
            HStack {
                Spacer()
                stepButton(model.phase == .reading ? Copy.MemoryImport.reading : Copy.MemoryImport.preview,
                           systemImage: "eye", primary: model.canPreview) {
                    Task { await model.preview() }
                }
                .disabled(!model.canPreview)
            }
        }
    }

    static let stepIndent: CGFloat = 30

    private func stepRow<Trailing: View>(_ n: Int, title: String?, done: Bool, current: Bool,
                                         @ViewBuilder trailing: () -> Trailing) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ZStack {
                Circle().fill(current ? CicadaTheme.accent : CicadaTheme.bgFocus)
                if done {
                    Image(systemName: "checkmark").font(CicadaTheme.font(size: 10, weight: .bold))
                        .foregroundStyle(CicadaTheme.success)
                } else {
                    Text("\(n)").font(CicadaTheme.font(size: 11, weight: .semibold))
                        .foregroundStyle(current ? CicadaTheme.onAccent : CicadaTheme.textSecondary)
                }
            }
            .frame(width: CicadaTheme.scaled(20), height: CicadaTheme.scaled(20))
            .ringed(in: Circle())
            .accessibilityHidden(true)
            if let title {
                Text(title).font(CicadaTheme.rowFont)
                    .foregroundStyle(current || done ? CicadaTheme.textPrimary : CicadaTheme.textSecondary)
                Spacer(minLength: CicadaTheme.spacingSM)
                trailing()
            } else {
                trailing()
                Spacer(minLength: 0)
            }
        }
        .frame(minHeight: CicadaTheme.scaled(32))
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder
    private func stepButton(_ title: String, systemImage: String, primary: Bool,
                            action: @escaping () -> Void) -> some View {
        if primary {
            PrimaryActionButton(title: title, systemImage: systemImage, action: action)
        } else {
            NeutralButton(title: title, systemImage: systemImage, size: .compact, action: action)
                .pillButtons()   // DR-85: the same step's button is the primary in its turn
        }
    }

    // MARK: What it holds

    private func previewCard(_ preview: MemoryImportPreview, provider: MemoryProvider) -> some View {
        let toAdd = MemoryImportModel.toAdd(preview, includeGuesses: model.includeGuesses)
        let adding = { if case .adding = model.phase { return true } else { return false } }()
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                Text(Self.headline(preview.counts))
                    .font(CicadaTheme.displayFont(size: 20)).tracking(CicadaTheme.displayTracking(size: 20))
                    .foregroundStyle(CicadaTheme.textPrimary)
                if preview.counts.known > 0 {
                    Text(preview.counts.new == 0 ? Copy.MemoryImport.nothingNew : Copy.MemoryImport.known(preview.counts.known))
                        .font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                if preview.truncated {
                    Text(Copy.MemoryImport.truncated(provider.name)).font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.warning).fixedSize(horizontal: false, vertical: true)
                }
            }
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    ForEach(preview.sections.filter { !$0.fresh.isEmpty }) { section in sectionRows(section) }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(CicadaTheme.spacingSM)
            }
            .frame(maxHeight: CicadaTheme.scaled(260))
            .background(CicadaTheme.bgFocus, in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            .ringed(in: CicadaTheme.shape(CicadaTheme.cornerRadiusSmall))
            if preview.counts.inferred > 0 {
                Toggle(Copy.MemoryImport.includeGuesses(provider.isOther ? Copy.MemoryImport.other : provider.name,
                                                        preview.counts.inferred),
                       isOn: $model.includeGuesses)
                    .toggleStyle(.checkbox).font(CicadaTheme.rowFont)
            }
            HStack {
                NeutralButton(title: Copy.MemoryImport.back, systemImage: "pencil", size: .compact,
                              action: model.backToSteps)
                Spacer()
                PrimaryActionButton(title: adding ? Copy.MemoryImport.adding : Copy.MemoryImport.add(toAdd)) {
                    Task { await model.add() }
                }
                .disabled(toAdd == 0 || adding)
            }
            .pillButtons()   // DR-85: a primary's action row
        }
    }

    /// "12 facts · 4 people · 3 projects" — what is new, the counts that are non-zero.
    static func headline(_ c: MemoryImportCounts) -> String {
        var parts = [Copy.MemoryImport.facts(c.new)]
        if c.people > 0 { parts.append(Copy.MemoryImport.people(c.people)) }
        if c.projects > 0 { parts.append(Copy.MemoryImport.projects(c.projects)) }
        if c.topics > 0 { parts.append(Copy.MemoryImport.topics(c.topics)) }
        return parts.joined(separator: " · ")
    }

    private func sectionRows(_ section: MemoryImportSection) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(3)) {
            HStack(spacing: CicadaTheme.spacingXS) {
                Image(systemName: Self.symbol(section.kind)).foregroundStyle(CicadaTheme.textSecondary)
                    .font(CicadaTheme.font(size: 11)).accessibilityHidden(true)
                Text(section.title).font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                if section.page != nil {
                    Text(Copy.MemoryImport.pageKnown).font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
            }
            ForEach(section.fresh, id: \.self) { item in
                let left = item.inferred && !model.includeGuesses
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingXS) {
                    Text(DayWords.inText(item.text)).font(CicadaTheme.captionFont)
                        .foregroundStyle(item.inferred ? CicadaTheme.textSecondary : CicadaTheme.textPrimary)
                        .strikethrough(left)
                        .fixedSize(horizontal: false, vertical: true)
                    if item.inferred {
                        Text(Copy.MemoryImport.guess).font(CicadaTheme.font(size: 10))
                            .foregroundStyle(CicadaTheme.textTertiary)
                    }
                    if let day = DayWords.day(iso: item.date) {
                        Text(day).font(CicadaTheme.font(size: 10).monospacedDigit())
                            .foregroundStyle(CicadaTheme.textTertiary)
                    }
                }
                .opacity(left ? 0.5 : 1)
                .padding(.leading, CicadaTheme.scaled(16))
            }
        }
    }

    static func symbol(_ kind: String) -> String {
        switch kind {
        case "person": "person"
        case "project": "folder"
        case "profile": "person.crop.circle"
        case "preferences", "instructions": "slider.horizontal.3"
        default: "number"
        }
    }

    // MARK: After

    private func addedCard(_ added: MemoryImportAdded, provider: MemoryProvider) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Image(systemName: "checkmark.circle.fill").foregroundStyle(CicadaTheme.success).accessibilityHidden(true)
            Text(Copy.MemoryImport.added(added.facts, provider.isOther ? Copy.MemoryImport.other : provider.name))
                .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textPrimary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: CicadaTheme.spacingSM)
            if added.episodeId != nil {
                NeutralButton(title: Copy.MemoryImport.undo, systemImage: "arrow.uturn.backward", size: .compact) {
                    Task { await model.undo() }
                }
            }
        }
    }

    private func undoneCard(read: Bool) -> some View {
        Text(read ? Copy.MemoryImport.undoneRead : Copy.MemoryImport.undoneUnread)
            .font(CicadaTheme.rowFont).foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}
