import CicadaUI
import SwiftUI

/// What the person asked for in Settings → Privacy & data → Export.
enum ExportAsk: Equatable {
    case copyToKeep(history: Bool, password: String?)
    case myOtherMac(password: String, numbers: Bool, recentlyDeleted: Bool)

    var isProtected: Bool {
        if case .copyToKeep(_, let password) = self { return password != nil }
        return true
    }

    func fileName(_ bank: String) -> String {
        if case .myOtherMac = self { return "cicada-\(bank).\(MemoryFileCenter.fileExtension)" }
        return BankExport.fileName(bank, sealed: isProtected)
    }
}

/// An export asks one question first: who is it for? The answer decides what goes in (G279).
struct ExportSheet: View {
    enum Step: Equatable { case who, copyToKeep, myOtherMac, pick, someone([String]) }

    let bank: MemoryBank
    let onCancel: () -> Void
    let onExport: (ExportAsk) -> Void
    var onPair: () -> Void = {}
    /// The pages of the memory that is open; a memory that isn't can't offer them.
    var candidates: [ProjectAttachCandidate] = []
    @State private var step: Step

    init(bank: MemoryBank, step: Step = .who, onCancel: @escaping () -> Void, onExport: @escaping (ExportAsk) -> Void,
         onPair: @escaping () -> Void = {}, candidates: [ProjectAttachCandidate] = []) {
        self.bank = bank
        self.onCancel = onCancel
        self.onExport = onExport
        self.onPair = onPair
        self.candidates = candidates
        _step = State(initialValue: step)
    }

    var body: some View {
        switch step {
        case .who: who
        case .copyToKeep:
            BankExportSheet(bank: bank, onBack: { step = .who }, onCancel: onCancel) { history, password in
                onExport(.copyToKeep(history: history, password: password))
            }
        case .myOtherMac:
            MacExportSheet(onBack: { step = .who }, onCancel: onCancel, onExport: onExport, onPair: onPair)
        case .pick:
            SharePickSheet(candidates: candidates, onBack: { step = .who }, onCancel: onCancel) { step = .someone($0) }
        case .someone(let pages):
            ShareSheet(model: ShareModel(pages: pages, calls: .live(bank: bank.name)), onBack: { step = .pick }, onClose: onCancel)
        }
    }

    private var who: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.BankExport.title(bank.name)).font(CicadaTheme.headingFont)
            VStack(spacing: 0) {
                choice(Copy.MemoryFile.forMyMac, Copy.MemoryFile.forMyMacDetail) { step = .myOtherMac }
                    .accessibilityIdentifier("export.myOtherMac")
                if !candidates.isEmpty {
                    SettingsDivider()
                    choice(Copy.Share.forSomeone, Copy.Share.forSomeoneDetail) { step = .pick }
                        .accessibilityIdentifier("export.forSomeone")
                }
                SettingsDivider()
                choice(Copy.MemoryFile.toKeep, Copy.MemoryFile.toKeepDetail) { step = .copyToKeep }
                    .accessibilityIdentifier("export.copyToKeep")
            }
            .settingsCardSurface()
            HStack {
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420))
    }

    private func choice(_ title: String, _ detail: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: CicadaTheme.spacingMD) {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
                    Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                Spacer(minLength: CicadaTheme.spacingMD)
                Image(systemName: "chevron.right").font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
            }
            .padding(.vertical, CicadaTheme.spacingSM)
            .padding(.horizontal, CicadaTheme.spacingMD)
            .contentShape(Rectangle())
        }
        .buttonStyle(.cicadaPlain)
        .accessibilityElement(children: .combine)
    }
}

/// Everything in the memory, for the person's own other Mac, always behind a password.
struct MacExportSheet: View {
    var onBack: (() -> Void)?
    let onCancel: () -> Void
    let onExport: (ExportAsk) -> Void
    var onPair: () -> Void = {}
    @State private var numbers = true
    @State private var deleted = true
    @State private var password = ""
    @State private var again = ""

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            Text(Copy.MemoryFile.forMyMac).font(CicadaTheme.headingFont)
            VStack(spacing: 0) {
                row(Copy.MemoryFile.everything) {
                    Text(Copy.MemoryFile.all).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                SettingsDivider()
                row(Copy.MemoryFile.numbers) { tick(Copy.MemoryFile.numbers, $numbers) }
                SettingsDivider()
                row(Copy.MemoryFile.deleted) { tick(Copy.MemoryFile.deleted, $deleted) }
            }
            .settingsCardSurface()
            SecureField(Copy.BankExport.password, text: $password).textFieldStyle(.roundedBorder)
            SecureField(Copy.BankExport.again, text: $again).textFieldStyle(.roundedBorder)
            if let problem = BankExport.problem(password, again: again) {
                Text(problem).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
            }
            Text(Copy.MemoryFile.warning).font(CicadaTheme.bodyFont).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: CicadaTheme.spacingXS) {
                Text(Copy.MemoryFile.bothOn).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                TextButton(title: Copy.MemoryFile.pair, inline: true, action: onPair)
            }
            HStack {
                if let onBack { Button(Copy.MemoryFile.back, action: onBack) }
                Spacer()
                Button(Copy.cancelAction, role: .cancel, action: onCancel).keyboardShortcut(.cancelAction)
                Button(Copy.BankExport.export) {
                    onExport(.myOtherMac(password: password, numbers: numbers, recentlyDeleted: deleted))
                }
                .keyboardShortcut(.defaultAction)
                .disabled(!BankExport.ready(protected: true, password, again: again))
            }
        }
        .padding(CicadaTheme.spacingXL)
        .frame(width: CicadaTheme.scaled(420))
    }

    private func tick(_ title: String, _ on: Binding<Bool>) -> some View {
        Toggle(title, isOn: on).toggleStyle(.checkbox).labelsHidden()
    }

    private func row(_ title: String, @ViewBuilder value: () -> some View) -> some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Text(title).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textPrimary)
            Spacer(minLength: CicadaTheme.spacingMD)
            value()
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingMD)
        .accessibilityElement(children: .combine)
    }
}
