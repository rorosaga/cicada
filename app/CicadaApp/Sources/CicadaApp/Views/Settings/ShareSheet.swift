import AppKit
import CicadaUI
import SwiftUI
import UniformTypeIdentifiers

/// Pages for someone else (G279): which pages, what stays, the words to tell, and the reading of it before it goes.
struct ShareSheet: View {
    enum Step: Equatable { case review, read, left }

    @State private var model: ShareModel
    @State private var step: Step
    /// The lines on screen in *Read It First* and *Left out*: a line unticked there stays in its place.
    @State private var listed: [String: [ShareLook.Line]]
    private let onBack: (() -> Void)?
    private let onClose: () -> Void
    @FocusState private var nameFocused: Bool

    init(model: ShareModel, step: Step = .review, onBack: (() -> Void)? = nil, onClose: @escaping () -> Void) {
        _model = State(initialValue: model)
        _step = State(initialValue: step)
        _listed = State(initialValue: Self.lines(step, model))
        self.onBack = onBack
        self.onClose = onClose
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            switch (model.phase, step) {
            case (.reading, _): waiting(Copy.Share.reading)
            case (.saving, _): waiting(Copy.Share.saving)
            case (.failed(let why), _): failed(why)
            case (.saved(let url), _): saved(url)
            case (.ready, .review): review
            case (.ready, .read): reading
            case (.ready, .left): left
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(step == .review ? 460 : 560))
        .interactiveDismissDisabled(model.phase == .saving)
        .task { await model.read() }
    }

    private static func lines(_ step: Step, _ model: ShareModel) -> [String: [ShareLook.Line]] {
        Dictionary(uniqueKeysWithValues: (model.look?.pages ?? []).map { page in
            switch step {
            case .review: (page.id, [])
            case .read: (page.id, model.given(page))
            case .left: (page.id, model.isOn(page) ? page.lines.filter(canBeListed) : [])
            }
        })
    }

    /// *Left out* lists all that stays but the secrets.
    private static func canBeListed(_ line: ShareLook.Line) -> Bool {
        line.state == .others || line.state == .unsourced || line.staysShown
    }

    private func go(_ next: Step) {
        listed = Self.lines(next, model)
        step = next
    }

    // MARK: Choosing

    @ViewBuilder
    private var review: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Text(model.look?.title ?? "").font(CicadaTheme.headingFont).lineLimit(2)
            Text(Copy.Share.to.lowercased()).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
            TextField(Copy.Share.to, text: $model.to, prompt: Text(Copy.Share.namePrompt))
                .textFieldStyle(.roundedBorder)
                .frame(minWidth: CicadaTheme.scaled(120))
                .focused($nameFocused)
        }
        .onAppear { nameFocused = model.to.isEmpty }
        ScrollView {
            LazyVStack(spacing: 0) {
                ForEach(model.look?.pages ?? []) { page in
                    if page.id != model.look?.pages.first?.id { SettingsDivider() }
                    pageRow(page)
                }
            }
        }
        .frame(maxHeight: CicadaTheme.scaled(260))
        .fixedSize(horizontal: false, vertical: (model.look?.pages.count ?? 0) < 6)
        .settingsCardSurface()
        if let more = model.look?.morePages, more > 0 { quiet(Copy.Share.morePages(more)) }
        VStack(spacing: 0) {
            row(Copy.Share.leftOut, Copy.Share.left(others: model.left(.others), unsourced: model.left(.unsourced), kept: model.kept)) {
                if hasLeft { Button(Copy.Share.show) { go(.left) } }
            }
            SettingsDivider()
            row(Copy.Share.password, model.hasPassword ? Copy.Share.anotherWay : Copy.Share.noPassword) {
                Toggle(Copy.Share.password, isOn: $model.hasPassword).toggleStyle(.switch).controlSize(.mini).labelsHidden()
            }
            if let password = model.password {
                SettingsDivider()
                passwordRow(password)
            }
        }
        .settingsCardSurface()
        quiet("\(Copy.Share.conversations) \(Copy.Share.staysThere(model.name))")
        if let problem = model.problem {
            Text(problem).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.danger).fixedSize(horizontal: false, vertical: true)
        }
        HStack {
            if let onBack { Button(Copy.MemoryFile.back, action: onBack) }
            Button(Copy.Share.readFirst) { go(.read) }.disabled(model.picks.isEmpty)
            Spacer()
            cancel
            Button(Copy.BankExport.export) { Task { await model.export() } }
                .keyboardShortcut(.defaultAction)
                .disabled(!model.ready)
        }
    }

    private var hasLeft: Bool {
        (model.look?.pages ?? []).filter(model.isOn).contains { $0.lines.contains(where: Self.canBeListed) }
    }

    private func pageRow(_ page: ShareLook.Page) -> some View {
        let given = model.given(page)
        let detail = page.nameStays == true ? Copy.Share.nameStays
            : !model.isOn(page) ? Copy.Share.onlyTheName(model.name, person: page.type == "person")
            : given.isEmpty ? Copy.Share.nothingToGive : Copy.Share.gives(given)
        return Toggle(isOn: Binding(get: { model.isOn(page) }, set: { model.set(page, $0) })) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(page.name).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).lineLimit(1)
                Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary).monospacedDigit()
            }
            .padding(.leading, CicadaTheme.spacingXS)
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
        }
        .toggleStyle(.checkbox)
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
    }

    private func passwordRow(_ password: String) -> some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Text(password).font(CicadaTheme.bodyFont.monospaced()).foregroundStyle(CicadaTheme.textPrimary).textSelection(.enabled)
            Spacer(minLength: CicadaTheme.spacingMD)
            Button(Copy.Share.copy) { AppPasteboard.copy(password) }
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
    }

    // MARK: Reading

    @ViewBuilder
    private var reading: some View {
        head(Copy.Share.readTitle(model.name), Copy.Share.readDetail)
        list { page, line in lineRow(line, in: page) }
        quiet(Copy.Share.alsoThere(model.name))
        done
    }

    @ViewBuilder
    private var left: some View {
        head(Copy.Share.leftTitle, Copy.Share.leftDetail)
        list { page, line in lineRow(line, in: page, whose: true) }
        if !model.secret.isEmpty { quiet(Copy.Share.neverGo(model.secret)) }
        done
    }

    private func head(_ title: String, _ detail: String) -> some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            Text(title).font(CicadaTheme.headingFont)
            Text(detail).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
        }
    }

    private var done: some View {
        HStack {
            Spacer()
            Button(Copy.Share.done) { go(.review) }.keyboardShortcut(.defaultAction)
        }
    }

    private func list(@ViewBuilder _ row: @escaping (ShareLook.Page, ShareLook.Line) -> some View) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0) {
                ForEach((model.look?.pages ?? []).filter { listed[$0.id]?.isEmpty == false }) { page in
                    SectionLabel(page.name).padding(.horizontal, CicadaTheme.spacingMD).padding(.top, CicadaTheme.spacingMD)
                    ForEach(listed[page.id] ?? [], id: \.id) { row(page, $0) }
                    if step == .read, page.more > 0 { quiet(Copy.Share.more(page.more)).padding(.horizontal, CicadaTheme.spacingMD) }
                }
            }
            .padding(.bottom, CicadaTheme.spacingSM)
        }
        .frame(height: CicadaTheme.scaled(380))
        .settingsCardSurface()
    }

    private func lineRow(_ line: ShareLook.Line, in page: ShareLook.Page, whose: Bool = false) -> some View {
        let day = DayWords.day(iso: line.date, .long)
        let why = !whose ? nil : line.staysShown ? Copy.Share.stays(line.why) : line.state == .others ? Copy.Share.othersTitle : Copy.Share.unsourcedTitle
        let under = [why, day].compactMap { $0 }.joined(separator: " · ")
        let words = VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            Text(line.text).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
            if !under.isEmpty { Text(under).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary) }
        }
        .fixedSize(horizontal: false, vertical: true)
        .padding(.leading, CicadaTheme.spacingXS)
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
        return Group {
            if line.staysShown {          // its words where the others' are, with no box
                HStack(alignment: .firstTextBaseline, spacing: 5) {
                    Toggle(isOn: .constant(false)) { EmptyView() }.toggleStyle(.checkbox).labelsHidden().hidden()
                    words
                }
            } else {
                Toggle(isOn: Binding(get: { model.isOn(line, in: page) }, set: { model.set(line, in: page, $0) })) { words }
                    .toggleStyle(.checkbox)
            }
        }
        .padding(.vertical, CicadaTheme.spacingXS)
        .padding(.horizontal, CicadaTheme.spacingMD)
    }

    // MARK: Waiting, failed, saved

    @ViewBuilder
    private func waiting(_ words: String) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ProgressView().controlSize(.small)
            Text(words).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
        }
        if model.phase != .saving { HStack { Spacer(); cancel } }
    }

    @ViewBuilder
    private func failed(_ why: String) -> some View {
        Text(why).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.danger).fixedSize(horizontal: false, vertical: true)
        HStack {
            if let onBack { Button(Copy.MemoryFile.back, action: onBack) }
            Spacer()
            cancel
            Button(Copy.BankExport.tryAgain) { Task { await model.tryAgain() } }.keyboardShortcut(.defaultAction)
        }
    }

    @ViewBuilder
    private func saved(_ url: URL) -> some View {
        Text(Copy.Share.saved(model.name)).font(CicadaTheme.headingFont)
        if let password = model.password {
            passwordRow(password).settingsCardSurface()
            quiet(Copy.Share.tell(model.name))
        }
        HStack {
            Button(Copy.Share.showInFinder) { NSWorkspace.shared.activateFileViewerSelecting([url]) }
            Spacer()
            Button(Copy.Share.done, action: onClose).keyboardShortcut(.defaultAction)
        }
    }

    private var cancel: some View {
        Button(Copy.cancelAction, role: .cancel, action: onClose).keyboardShortcut(.cancelAction)
    }

    private func row(_ title: String, _ detail: String, @ViewBuilder value: () -> some View) -> some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: CicadaTheme.spacingMD)
            value()
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
    }

    private func quiet(_ text: String) -> some View {
        Text(text).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary).fixedSize(horizontal: false, vertical: true)
    }
}

/// From Settings: which project, or which pages.
struct SharePickSheet: View {
    let candidates: [ProjectAttachCandidate]
    let onBack: () -> Void
    let onCancel: () -> Void
    let onNext: ([String]) -> Void
    @State private var picked: [ProjectAttachCandidate]

    init(candidates: [ProjectAttachCandidate], picked: [ProjectAttachCandidate] = [], onBack: @escaping () -> Void,
         onCancel: @escaping () -> Void, onNext: @escaping ([String]) -> Void) {
        self.candidates = candidates
        self.onBack = onBack
        self.onCancel = onCancel
        self.onNext = onNext
        _picked = State(initialValue: picked)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.Share.pickTitle).font(CicadaTheme.headingFont)
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(6)) {
                    if !picked.isEmpty {
                        SectionLabel(Copy.Share.picked)
                        ForEach(picked) { c in
                            ProjectAttachRow(candidate: c, action: { picked.removeAll { $0.id == c.id } }) { _ in
                                Image(systemName: "xmark").font(CicadaTheme.icon(.list)).foregroundStyle(CicadaTheme.textTertiary)
                                    .accessibilityHidden(true)
                            }
                            .help(Copy.Share.remove(c.name))
                        }
                    }
                    ProjectPagePicker(candidates: candidates, picked: Set(picked.map(\.id)), pick: { picked.append($0) },
                                      autofocus: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(height: CicadaTheme.scaled(380))
            HStack {
                Button(Copy.MemoryFile.back, action: onBack)
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
                Button(Copy.Share.next) { onNext(picked.map(\.id)) }.keyboardShortcut(.defaultAction).disabled(picked.isEmpty)
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(460))
    }
}

extension ShareCalls {
    static func live(bank: String) -> ShareCalls {
        ShareCalls(
            look: { try await APIClient.shared.lookForSomeone(name: bank, pages: $0) },
            export: { try await APIClient.shared.exportForSomeone(name: bank, to: $0, of: $1, lines: $2, password: $3) },
            destination: { name in
                let panel = NSSavePanel()
                panel.nameFieldStringValue = name
                panel.allowedContentTypes = [UTType(filenameExtension: (name as NSString).pathExtension) ?? .data]
                return panel.runModal() == .OK ? panel.url : nil
            },
            confirm: { await AppLock.shared.confirm(Copy.AppLock.exportReason) })
    }
}
