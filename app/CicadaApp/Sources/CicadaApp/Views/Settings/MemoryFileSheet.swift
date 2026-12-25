import AppKit
import CicadaUI
import SwiftUI
import UniformTypeIdentifiers

/// The one door a memory's file comes in by: a double-click, a drop on the Dock, Settings, or the first screen of a new
/// Mac. `ContentView` shows its sheet, whatever else is on screen.
@MainActor
@Observable
final class MemoryFileCenter {
    nonisolated static let fileExtension = "cicada"
    static let shared = MemoryFileCenter()

    /// One file being opened. Its model lives here and not in the sheet: SwiftUI may build a sheet more than once, and a
    /// second model would send the whole memory again and leave that copy waiting.
    struct Request: Identifiable {
        let id = UUID()
        let model: MemoryFileModel
        var url: URL { model.url }
    }

    var request: Request?
    private let calls: MemoryFileCalls

    init(calls: MemoryFileCalls = .live) { self.calls = calls }

    /// The one already on screen is finished first.
    private func ask(_ url: URL) {
        if request == nil { request = Request(model: MemoryFileModel(url: url, calls: calls)) }
    }

    nonisolated static func isMemory(_ url: URL) -> Bool { url.isFileURL && url.pathExtension.lowercased() == fileExtension }

    /// Takes the first memory among `urls` and answers with the rest, which are someone else's to read.
    func take(_ urls: [URL]) -> [URL] {
        if let mine = urls.first(where: Self.isMemory) { ask(mine) }
        return urls.filter { !Self.isMemory($0) }
    }

    /// The person picks one, an export from before there was such a file included.
    func choose() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [UTType(filenameExtension: Self.fileExtension), UTType(filenameExtension: "age"), .zip]
            .compactMap { $0 }
        panel.directoryURL = IntakePicker.startFolder
        panel.message = Copy.MemoryFile.pickerMessage
        if panel.runModal() == .OK, let url = panel.url { ask(url) }
    }
}

/// What opening a file asks of the backend. Real, or a test's.
struct MemoryFileCalls {
    var send: (URL) async throws -> MemoryFileLook
    var open: (String, String) async throws -> MemoryFileOpened
    var drop: (String) async -> Void

    static let live = MemoryFileCalls(
        send: { try await APIClient.shared.sendMemoryFile($0) },
        open: { try await APIClient.shared.openMemoryFile(id: $0, password: $1) },
        drop: { try? await APIClient.shared.dropMemoryFile(id: $0) })
}

@MainActor
@Observable
final class MemoryFileModel {
    enum Phase: Equatable {
        case reading
        case locked(MemoryFileLook, problem: String?)
        case opening
        case opened(MemoryFileOpened)
        case failed(String)
    }

    let url: URL
    private(set) var phase: Phase
    var password = ""
    private let calls: MemoryFileCalls
    private var held: String?
    private var started = false
    /// The step under way. Closing waits for it: a file that lands after Cancel would stay behind.
    private var step: Task<Void, Never>?

    init(url: URL, phase: Phase = .reading, calls: MemoryFileCalls = .live) {
        self.url = url
        self.phase = phase
        self.calls = calls
    }

    /// Once, however often the sheet appears, and not stopped by its going away.
    func start() async {
        guard !started, phase == .reading else { return }
        started = true
        await run { [self] in
            do {
                let look = try await calls.send(url)
                held = look.id
                if look.sealed { phase = .locked(look, problem: nil) } else { await open(look) }
            } catch {
                phase = .failed(Self.why(error))
            }
        }
    }

    func unlock() async {
        guard case .locked(let look, _) = phase, !password.isEmpty else { return }
        phase = .opening
        await run { [self] in await open(look) }
    }

    private func run(_ work: @escaping @MainActor () async -> Void) async {
        let task = Task { await work() }
        step = task
        await task.value
    }

    private func open(_ look: MemoryFileLook) async {
        phase = .opening
        do {
            phase = .opened(try await calls.open(look.id, password))
            password = ""
        } catch {
            password = ""
            phase = look.sealed && Self.isWrongPassword(error) ? .locked(look, problem: Self.why(error)) : .failed(Self.why(error))
        }
    }

    /// Closed before anything was chosen: the waiting file goes. One handed on is no longer this sheet's.
    func close() async {
        await step?.value
        if let held { await calls.drop(held) }
        held = nil
    }

    func handOn() { held = nil }
    func fail(_ error: Error) { phase = .failed(Self.why(error)) }

    static func why(_ error: Error) -> String {
        error is URLError ? Copy.sourceBackendDown : BringInModel.sentence(error)
    }

    static func isWrongPassword(_ error: Error) -> Bool {
        guard case APIError.httpError(_, let body) = error else { return false }
        return body.contains("\"wrong_password\"")
    }
}

/// Opening a memory's file: its password, what it holds, then what the person wants done with it here.
struct MemoryFileSheet: View {
    @State var model: MemoryFileModel
    /// Opens it as a memory of its own. Throws the sentence that says why not.
    let onUse: (MemoryFileOpened) async throws -> Void
    let onBringIn: (MemoryFileOpened, PagesSender?) -> Void
    let onClose: () -> Void
    @State private var using = false
    /// Who somebody's pages are from. Nothing is picked until the person does, whatever the file says.
    @State var who: PagesSender?
    @State private var newName: String?
    @State var isReading = false
    @FocusState private var typing: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(title).font(CicadaTheme.headingFont).foregroundStyle(CicadaTheme.textPrimary).accessibilityAddTraits(.isHeader)
            content
            HStack {
                Spacer()
                buttons
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420), alignment: .leading)
        .task { await model.start() }
        .interactiveDismissDisabled(using || model.phase == .opening)
    }

    private var title: String {
        if case .opened(let file) = model.phase { return "\u{201C}\(file.name)\u{201D}" }
        return Copy.MemoryFile.title
    }

    @ViewBuilder private var content: some View {
        switch model.phase {
        case .reading: waiting(Copy.MemoryFile.reading)
        case .opening: waiting(Copy.MemoryFile.opening)
        case .locked(let look, let problem):
            line(([model.url.lastPathComponent] + [Self.day(look.made)].compactMap { $0 }).joined(separator: ". "))
            SecureField(Copy.MemoryFile.password, text: $model.password)
                .textFieldStyle(.roundedBorder)
                .focused($typing)
                .onSubmit { Task { await model.unlock() } }
                .onAppear { typing = true }
            if let problem {
                Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
            }
        case .opened(let file) where file.can == .receive:
            if isReading { sent(file) } else { receiving(file) }
        case .opened(let file):
            VStack(spacing: 0) {
                fact(Copy.MemoryFile.pages, file.pages)
                SettingsDivider()
                fact(Copy.MemoryFile.conversations, file.conversations)
                if file.numbers > 0 {
                    SettingsDivider()
                    fact(Copy.MemoryFile.numbers, file.numbers)
                }
                if file.recentlyDeleted > 0 {
                    SettingsDivider()
                    fact(Copy.MemoryFile.deleted, file.recentlyDeleted)
                }
            }
            .settingsCardSurface()
            line([Self.day(file.made), Self.says(file)].compactMap { $0 }.joined(separator: ". "))
            if !file.unknown.isEmpty { line(Copy.MemoryFile.unknown(file.unknown)) }
        case .failed(let why):
            Text(why).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.danger)
                .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
        }
    }

    @ViewBuilder private var buttons: some View {
        if isReading {
            Button(Copy.Share.done) { isReading = false }.keyboardShortcut(.defaultAction)
        } else if case .failed = model.phase {
            Button(Copy.MemoryFile.close, action: close).keyboardShortcut(.defaultAction)
        } else {
            Button(Copy.MemoryFile.cancel, role: .cancel, action: close).keyboardShortcut(.cancelAction).disabled(using)
        }
        switch model.phase {
        case .opened(let file) where file.can == .receive:
            if !isReading {
                Button(Copy.Share.next) { model.handOn(); onBringIn(file, sender) }
                    .keyboardShortcut(.defaultAction).disabled(sender == nil)
                    .accessibilityIdentifier("memoryFile.receive")
            }
        case .locked:
            Button(Copy.MemoryFile.open) { Task { await model.unlock() } }
                .keyboardShortcut(.defaultAction).disabled(model.password.isEmpty)
        case .opened(let file):
            if file.can == .bringIn {
                Button(Copy.MemoryFile.bringIn) { model.handOn(); onBringIn(file, nil) }
                    .keyboardShortcut(.defaultAction)
                    .accessibilityIdentifier("memoryFile.bringIn")
            } else {
                Button(file.can == .beside ? Copy.MemoryFile.openBeside : Copy.MemoryFile.open) { use(file) }
                    .keyboardShortcut(.defaultAction).disabled(using)
                    .accessibilityIdentifier("memoryFile.open")
            }
        default:
            EmptyView()
        }
    }

    // MARK: Somebody else's pages

    /// What the person answered, a name typed for someone new included.
    private var sender: PagesSender? {
        guard case .name = who else { return who }
        let name = (newName ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return name.isEmpty ? nil : .name(name)
    }

    @ViewBuilder private func receiving(_ file: MemoryFileOpened) -> some View {
        let people = file.people ?? [], likely = people.filter { file.likely?.contains($0.id) == true }
        VStack(spacing: 0) {
            HStack(spacing: CicadaTheme.spacingMD) {
                Text(Copy.Share.from).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                Spacer(minLength: CicadaTheme.spacingMD)
                Picker(Copy.Share.from, selection: $who) {
                    Text(Copy.Share.pickWho).tag(PagesSender?.none)
                    ForEach(likely) { Text($0.name).tag(PagesSender?.some(.page($0.id))) }
                    Text(Copy.Share.someoneNew(file.from ?? "")).tag(PagesSender?.some(.name("")))
                    Divider()
                    ForEach(people.filter { !likely.contains($0) }) { Text($0.name).tag(PagesSender?.some(.page($0.id))) }
                }
                .labelsHidden().fixedSize()
            }
            .padding(.vertical, CicadaTheme.spacingSM)
            .padding(.horizontal, CicadaTheme.spacingMD)
            if case .name = who {
                SettingsDivider()
                TextField(Copy.Share.namePrompt, text: Binding(get: { newName ?? "" }, set: { newName = $0 }))
                    .textFieldStyle(.roundedBorder)
                    .padding(.vertical, CicadaTheme.spacingSM)
                    .padding(.horizontal, CicadaTheme.spacingMD)
                    .onAppear { if newName == nil { newName = file.from ?? "" } }
            }
            SettingsDivider()
            HStack(spacing: CicadaTheme.spacingMD) {
                Text(Copy.Share.holds(file.sent ?? [])).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary).monospacedDigit()
                Spacer(minLength: CicadaTheme.spacingMD)
                Button(Copy.Share.read) { isReading = true }
            }
            .padding(.vertical, CicadaTheme.spacingSM)
            .padding(.horizontal, CicadaTheme.spacingMD)
        }
        .settingsCardSurface()
        line([Self.day(file.made).map { "\($0)." }, Copy.Share.saysFrom(file.from ?? "")].compactMap { $0 }.joined(separator: " "))
        line(Copy.Share.staysTheirs(name(file)))
        if !file.unknown.isEmpty { line(Copy.MemoryFile.unknown(file.unknown)) }
    }

    private func name(_ file: MemoryFileOpened) -> String {
        switch sender {
        case .page(let id): file.people?.first { $0.id == id }?.name ?? ""
        case .name(let name): name
        case nil: ""
        }
    }

    /// Every line of the file, as words: nothing in it is a link or a picture.
    private func sent(_ file: MemoryFileOpened) -> some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                ForEach(SentRow.rows(file.sent ?? [])) { one in
                    switch one.what {
                    case .page(let name):
                        SectionLabel(name)
                    case .line(let row):
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                            Text(verbatim: row.text).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                            let under = [DayWords.day(iso: row.date, .long), row.quote.map { "\u{201C}\($0)\u{201D}" }].compactMap { $0 }
                            if !under.isEmpty {
                                Text(verbatim: under.joined(separator: " · ")).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                            }
                        }
                        .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(CicadaTheme.spacingMD)
        }
        .frame(height: CicadaTheme.scaled(340))
        .settingsCardSurface()
    }

    /// One row of what was sent. Pages and lines are one list with one numbering: numbered apart, a line of the second
    /// page had the same id as one of the first and was not drawn.
    struct SentRow: Identifiable {
        enum What { case page(String), line(MemoryFileOpened.Line) }
        let id: Int
        let what: What

        static func rows(_ pages: [MemoryFileOpened.Page]) -> [SentRow] {
            pages.flatMap { [What.page($0.name)] + $0.lines.map(What.line) }.enumerated().map { SentRow(id: $0.offset, what: $0.element) }
        }
    }

    static func says(_ file: MemoryFileOpened) -> String {
        switch file.can {
        case .receive: ""
        case .open: Copy.MemoryFile.willOpen
        case .bringIn: Copy.MemoryFile.willBringIn
        case .beside: [file.why, Copy.MemoryFile.willOpenBeside].compactMap { $0 }.joined(separator: " ")
        }
    }

    static func day(_ made: String?, now: Date = DayWords.today) -> String? {
        DayWords.day(iso: made, .long, now: now).map(Copy.MemoryFile.made)
    }

    private func use(_ file: MemoryFileOpened) {
        using = true
        Task {
            do {
                try await onUse(file)
                model.handOn()
                onClose()
            } catch {
                model.fail(error)
            }
            using = false
        }
    }

    private func close() {
        Task { await model.close() }
        onClose()
    }

    private func waiting(_ text: String) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            ProgressView().controlSize(.small)
            Text(text).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
        }
        .frame(minHeight: CicadaTheme.scaled(44))
    }

    private func fact(_ title: String, _ n: Int) -> some View {
        HStack {
            Text(title).foregroundStyle(CicadaTheme.textPrimary)
            Spacer(minLength: CicadaTheme.spacingMD)
            Text(UsageFormat.count(n)).monospacedDigit().foregroundStyle(CicadaTheme.textSecondary)
        }
        .font(CicadaTheme.bodyFont)
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
        .accessibilityElement(children: .combine)
    }

    private func line(_ text: String) -> some View {
        Text(text).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}

/// The file's sheet over the whole window, then the bring-in's review when that is what the person chose.
struct MemoryFileHost: ViewModifier {
    let store: Store
    @State private var center = MemoryFileCenter.shared
    @State private var bringingIn: BringingIn?
    @State private var next: (file: MemoryFileOpened, from: PagesSender?)?

    func body(content: Content) -> some View {
        content
            .sheet(item: $center.request, onDismiss: {
                bringingIn = next.map { BringingIn(id: $0.file.id, model: BringInModel(file: $0.file.id, name: $0.file.name, sender: $0.from)) }
                next = nil
            }) { request in
                MemoryFileSheet(model: request.model, onUse: use, onBringIn: { file, from in
                    next = (file, from)
                    center.request = nil
                }, onClose: { center.request = nil })
                .id(request.id)
            }
            .sheet(item: $bringingIn) { one in
                BringInSheet(model: one.model) {
                    bringingIn = nil
                    Task { await store.refresh(Set(SyncDomain.allCases)) }
                }
            }
    }

    private struct BringingIn: Identifiable {
        let id: String
        let model: BringInModel
    }

    /// The same serialized switch as every other change of memory: an answer on its way lands in the one it was made in.
    private func use(_ file: MemoryFileOpened) async throws {
        _ = try await store.switchBank(to: nil, post: { try await APIClient.shared.useMemoryFile(id: file.id) },
                                       roster: { $0 })
    }
}
