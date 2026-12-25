import CicadaUI
import SwiftUI

/// What an export's password must be before the button works, pure (tested). The backend holds the same rule
/// (`sealed_export.clean_password`).
enum BankExport {
    static let minimum = 12

    /// Why this password can't be used yet, or nil. Nothing is said about an empty field.
    static func problem(_ password: String, again: String) -> String? {
        if password.isEmpty { return nil }
        if password.precomposedStringWithCanonicalMapping.unicodeScalars.count < minimum { return Copy.BankExport.tooShort(minimum) }
        return again.isEmpty || again == password ? nil : Copy.BankExport.different
    }

    static func ready(protected: Bool, _ password: String, again: String) -> Bool {
        !protected || (!password.isEmpty && password == again && problem(password, again: again) == nil)
    }

    /// How many are masked, or that the history shows them all.
    static func secrets(_ contents: BankExportContents, history: Bool) -> String {
        let n = contents.masked.values.reduce(0, +)
        if history { return Copy.BankExport.asWritten }
        return n == 0 ? Copy.BankExport.noneFound : Copy.BankExport.masked(n)
    }

    /// Why the look failed: the backend's own sentence, or that it isn't there.
    static func why(_ error: Error) -> String {
        error is URLError ? Copy.sourceBackendDown : AddSourceSheet.friendlyError(error)
    }

    static func fileName(_ bank: String, sealed: Bool) -> String { "cicada-\(bank).zip\(sealed ? ".age" : "")" }
}

/// What the file holds, said before it is made: its pages and conversations, how many passwords, cards and IDs are masked in
/// them, and the history only when it is asked for. Plain or password-protected (ruling 111d), the same for both. The
/// password lives in this sheet's own state and goes when it closes.
struct BankExportSheet: View {
    enum Seen: Equatable {
        case checking
        case counted(BankExportContents)
        case failed(String)
    }

    let bank: MemoryBank
    var onBack: (() -> Void)?
    let onCancel: () -> Void
    /// The history choice, then the password.
    let onExport: (Bool, String?) -> Void
    private let look: (String) async throws -> BankExportContents
    @State private var seen: Seen
    @State private var history: Bool
    @State private var protected = false
    @State private var password = ""
    @State private var again = ""

    init(bank: MemoryBank, seen: Seen = .checking, history: Bool = false,
         look: @escaping (String) async throws -> BankExportContents = { try await APIClient.shared.fetchExportContents(name: $0) },
         onBack: (() -> Void)? = nil, onCancel: @escaping () -> Void, onExport: @escaping (Bool, String?) -> Void) {
        self.bank = bank
        self.onBack = onBack
        self.look = look
        self.onCancel = onCancel
        self.onExport = onExport
        _seen = State(initialValue: seen)
        _history = State(initialValue: history)
    }

    private var contents: BankExportContents? {
        if case .counted(let contents) = seen { return contents }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.BankExport.title(bank.name)).font(CicadaTheme.headingFont)
            VStack(alignment: .leading, spacing: 0) {
                fact(Copy.BankExport.pages, contents.map { UsageFormat.count($0.pages) })
                SettingsDivider()
                fact(Copy.BankExport.conversations, contents.map { UsageFormat.count($0.conversations) })
                SettingsDivider()
                fact(Copy.BankExport.secrets, contents.map { BankExport.secrets($0, history: history) },
                     detail: history ? nil : contents.map { Copy.BankExport.kinds($0.masked) })
                SettingsDivider()
                row(Copy.BankExport.history, detail: history ? Copy.BankExport.historyOn : Copy.BankExport.historyOff) {
                    Toggle(Copy.BankExport.history, isOn: $history).toggleStyle(.switch).controlSize(.mini).labelsHidden()
                }
            }
            .settingsCardSurface()
            if case .failed(let why) = seen {
                HStack(alignment: .firstTextBaseline) {
                    Text(why).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.danger).fixedSize(horizontal: false, vertical: true)
                    Spacer()
                    Button(Copy.BankExport.tryAgain) { seen = .checking }
                }
            } else {
                line(Copy.BankExport.leftOut(lockedNotes: history ? 0 : contents?.lockedNotes ?? 0))
            }
            Toggle(Copy.BankExport.protect, isOn: $protected)
            if protected {
                SecureField(Copy.BankExport.password, text: $password).textFieldStyle(.roundedBorder)
                SecureField(Copy.BankExport.again, text: $again).textFieldStyle(.roundedBorder)
                if let problem = BankExport.problem(password, again: again) {
                    Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
                }
                Text(Copy.BankExport.warning).font(CicadaTheme.bodyFont).fixedSize(horizontal: false, vertical: true)
                line(Copy.BankExport.opensWith)
            }
            HStack {
                if let onBack { Button(Copy.MemoryFile.back, action: onBack) }
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
                Button(Copy.BankExport.export) { onExport(history, protected ? password : nil) }
                    .keyboardShortcut(.defaultAction)
                    .disabled(contents == nil || !BankExport.ready(protected: protected, password, again: again))
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420))
        .task(id: seen == .checking) { await check() }
    }

    private func check() async {
        guard seen == .checking else { return }
        do {
            seen = .counted(try await look(bank.name))
        } catch {
            if !Task.isCancelled { seen = .failed(BankExport.why(error)) }
        }
    }

    private func fact(_ title: String, _ value: String?, detail: String? = nil) -> some View {
        row(title, detail: detail) {
            Text(value ?? (seen == .checking ? Copy.BankExport.checking : ""))
                .font(CicadaTheme.bodyFont)
                .monospacedDigit()
                .foregroundStyle(value == nil ? CicadaTheme.textTertiary : CicadaTheme.textSecondary)
        }
    }

    private func row(_ title: String, detail: String?, @ViewBuilder value: () -> some View) -> some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                if let detail, !detail.isEmpty {
                    Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: CicadaTheme.spacingMD)
            value()
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
        .accessibilityElement(children: .combine)
    }

    private func line(_ text: String) -> some View {
        Text(text)
            .font(CicadaTheme.bodyFont)
            .foregroundStyle(CicadaTheme.textSecondary)
            .fixedSize(horizontal: false, vertical: true)
    }
}
