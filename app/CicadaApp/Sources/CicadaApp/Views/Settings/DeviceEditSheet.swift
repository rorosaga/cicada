import SwiftUI
import CicadaUI

/// Settings > Devices' Edit sheet (owner 2026-12-04: "make sure to use the icons that rex uses for computer, machines,
/// and the same options for machines"): Rex's Edit Host, in Cicada's tokens. A header with the machine's picture, the
/// title and where the change lives; *Device Details* (Name, Icon, the picker Rex's host sheet has, in its order and
/// words); then Remove Device… in `danger` at the leading end (not for this machine, which cannot remove itself) and
/// Cancel / Save. Save closes the sheet at once and the row changes with it (no spinner: the page saves behind it and
/// puts the row back, with a line saying so, if the server refuses).
struct DeviceEditSheet: View {
    let row: DeviceStatusRow
    let canRemove: Bool
    let onSave: (_ name: String, _ icon: DeviceIcon) -> Void
    let onRemove: () -> Void
    let onCancel: () -> Void
    /// G132 bring-in: that computer's own earlier memory, brought into this one (its review sheet opens next). Nil for
    /// this machine, a phone, and a copy that cannot bring anything in.
    var onBringIn: (() -> Void)?
    /// What that computer says it holds, asked as the sheet opens: with nothing of its own the section goes away.
    var askOffer: (() async -> BringInOffer?)?
    @State private var offer: BringInOffer?

    @State private var name: String
    @State private var icon: DeviceIcon

    init(row: DeviceStatusRow, canRemove: Bool, onSave: @escaping (String, DeviceIcon) -> Void,
         onRemove: @escaping () -> Void, onCancel: @escaping () -> Void, onBringIn: (() -> Void)? = nil,
         askOffer: (() async -> BringInOffer?)? = nil) {
        self.askOffer = askOffer
        self.row = row; self.canRemove = canRemove; self.onBringIn = onBringIn
        self.onSave = onSave; self.onRemove = onRemove; self.onCancel = onCancel
        _name = State(initialValue: row.name)
        _icon = State(initialValue: DeviceIcon.of(row))
    }

    /// The name as it will be saved: one line, trimmed, at most 40 characters (the backend's `clean_name`).
    static func cleaned(_ raw: String) -> String {
        String(raw.filter { !$0.isNewline }.trimmingCharacters(in: .whitespaces).prefix(40))
            .trimmingCharacters(in: .whitespaces)
    }

    private var cleanName: String { Self.cleaned(name) }
    private var changed: Bool { cleanName != row.name || icon != DeviceIcon.of(row) }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            header
            SettingsDivider()
            VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                Text(Copy.DeviceEdit.details)
                    .font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .padding(.horizontal, CicadaTheme.spacingXS)
                VStack(spacing: 0) {
                    field(Copy.DeviceEdit.name) {
                        TextField(Copy.DeviceEdit.name, text: $name)
                            .textFieldStyle(.roundedBorder)
                            .font(CicadaTheme.bodyFont)
                            .labelsHidden()
                            .accessibilityIdentifier("devices.edit.name")
                    }
                    SettingsDivider()
                    field(Copy.DeviceEdit.icon) {
                        HStack {
                            Spacer(minLength: 0)
                            iconPicker
                        }
                    }
                }
                .settingsCardSurface()
            }
            .padding(CicadaTheme.spacingLG)
            if let onBringIn, offer?.state != "none" {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    Text(Copy.BringIn.section)
                        .font(CicadaTheme.font(size: 13, weight: .semibold))
                        .foregroundStyle(CicadaTheme.textPrimary)
                        .padding(.horizontal, CicadaTheme.spacingXS)
                    HStack(spacing: CicadaTheme.spacingMD) {
                        Text(offer.flatMap { $0.isReady ? Copy.BringIn.holds(row.name, $0.conversations) : nil }
                             ?? Copy.BringIn.startDetail(row.name))
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textSecondary)
                            .fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: CicadaTheme.spacingSM)
                        NeutralButton(title: Copy.BringIn.start, size: .compact, action: onBringIn)
                            .accessibilityIdentifier("devices.edit.bringIn")
                    }
                    .padding(CicadaTheme.spacingMD)
                    .settingsCardSurface()
                }
                .padding(.horizontal, CicadaTheme.spacingLG)
                .padding(.bottom, CicadaTheme.spacingLG)
            }
            SettingsDivider()
            footer
        }
        .frame(width: CicadaTheme.scaled(460), alignment: .leading)
        .background(CicadaTheme.bgBase)
        .task { offer = await askOffer?() }
    }

    private var header: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Image(systemName: icon.symbol)
                .font(CicadaTheme.font(size: 30, weight: .regular))
                .foregroundStyle(CicadaTheme.textPrimary)
                .frame(width: CicadaTheme.scaled(44), height: CicadaTheme.scaled(44))
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(Copy.DeviceEdit.title)
                    .font(CicadaTheme.headingFont)
                    .foregroundStyle(CicadaTheme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Text(Copy.DeviceEdit.savedEverywhere)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
            }
            Spacer(minLength: 0)
        }
        .padding(CicadaTheme.spacingLG)
    }

    /// Rex's picker: a native menu, the picture beside each word, a check on the one chosen.
    private var iconPicker: some View {
        Picker(Copy.DeviceEdit.icon, selection: $icon) {
            ForEach(DeviceIcon.allCases) { choice in
                Label(choice.label, systemImage: choice.symbol).tag(choice)
            }
        }
        .pickerStyle(.menu)
        .labelsHidden()
        .fixedSize()
        .accessibilityIdentifier("devices.edit.icon")
    }

    private func field<Control: View>(_ label: String, @ViewBuilder control: () -> Control) -> some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            Text(label)
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .frame(width: CicadaTheme.scaled(64), alignment: .leading)
            control()
        }
        .padding(.horizontal, CicadaTheme.spacingMD)
        .frame(minHeight: CicadaTheme.scaled(44))
    }

    private var footer: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if canRemove {
                NeutralButton(title: Copy.DeviceEdit.remove, systemImage: "trash", size: .compact, danger: true, action: onRemove)
                    .accessibilityIdentifier("devices.edit.remove")
            }
            Spacer(minLength: CicadaTheme.spacingSM)
            NeutralButton(title: Copy.DeviceEdit.cancel, size: .compact, shortcut: .cancelAction, action: onCancel)
            PrimaryActionButton(title: Copy.DeviceEdit.save) { onSave(cleanName, icon) }
                .keyboardShortcut(.defaultAction)
                .disabled(cleanName.isEmpty || !changed)
                .accessibilityIdentifier("devices.edit.save")
        }
        .pillButtons()   // DR-85: a primary's action row
        .padding(CicadaTheme.spacingLG)
    }
}
