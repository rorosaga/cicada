import SwiftUI
import CicadaUI

/// Caffeinate's door (G243, ROR-161; owner 2026-11-30: "a coffee mug icon button that opens the feature's settings").
/// A mug: plain when off, filled when on (the selected fill, never the accent — DR-5), with an amber dot when Sleep
/// cannot be kept awake as things stand. Drawn only where it applies: a machine that never sleeps has no button.
/// It reads `CaffeinateModel.shared`: the main machine's chip in the Devices row places it (`compact: true`), the
/// page's one mug. The chip also loads the status: a task on this view would never run, since it draws nothing until
/// the status is known.
struct CaffeinateButton: View {
    var model: CaffeinateModel = .shared
    /// Inside a chip: a 20 pt square with no fill of its own, so it never grows a 26 pt row or draws a second ring
    /// inside the chip's. Hover and "on" are the glyph's ink only.
    var compact = false
    @State private var presented = false
    @State private var hovering = false

    var body: some View {
        Group {
            if let status = model.status, status.applies {
                mug(status)
                    .overlay(alignment: .topTrailing) {
                        if status.on && status.warns {
                            Circle().fill(CicadaTheme.warning)
                                .frame(width: CicadaTheme.scaled(6), height: CicadaTheme.scaled(6))
                                .padding(CicadaTheme.scaled(compact ? 1 : 4))
                                .accessibilityHidden(true)
                        }
                    }
                    .accessibilityHint(Copy.caffeinateHint)
                    .popover(isPresented: $presented, arrowEdge: .bottom) { CaffeinatePopover(model: model) }
            }
        }
        .onChange(of: presented) { _, open in if !open { Task { await model.load() } } }
    }
}

extension CaffeinateButton {
    @ViewBuilder fileprivate func mug(_ status: CaffeinateStatus) -> some View {
        let name = status.on ? "mug.fill" : "mug"
        let label = Copy.caffeinateLabel(on: status.on, words: status.words)
        if compact {
            Button { presented = true } label: {
                Image(systemName: name)
                    .font(CicadaTheme.icon(.inline))
                    .foregroundStyle(hovering || status.on ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                    .frame(width: CicadaTheme.scaled(20), height: CicadaTheme.scaled(20))
                    .contentShape(Rectangle())
            }
            .buttonStyle(.cicadaPlain)
            .help(label)
            .accessibilityLabel(label)
            .accessibilityAddTraits(status.on ? .isSelected : [])
            .onHover { hovering = $0 }
        } else {
            IconButton(systemName: name, help: label, isOn: status.on) { presented = true }
        }
    }
}

/// The feature's settings: one switch, one status line in the backend's own words, and what it does. No fold, no
/// sheet (DR-81); a warning is one quiet line, never a banner.
struct CaffeinatePopover: View {
    var model: CaffeinateModel = .shared

    var body: some View {
        let status = model.status ?? CaffeinateStatus()
        VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            HStack(spacing: CicadaTheme.spacingSM) {
                Image(systemName: status.on ? "mug.fill" : "mug")
                    .font(CicadaTheme.icon(.commandBar))
                    .foregroundStyle(status.on ? CicadaTheme.textPrimary : CicadaTheme.textTertiary)
                    .accessibilityHidden(true)
                Text(Copy.caffeinate)
                    .font(CicadaTheme.font(size: 13, weight: .semibold))
                    .foregroundStyle(CicadaTheme.textPrimary)
                Spacer(minLength: CicadaTheme.spacingMD)
                Toggle(Copy.caffeinateSwitch, isOn: Binding(
                    get: { status.on },
                    set: { on in Task { await model.set(on) } }))
                    .labelsHidden()
                    .toggleStyle(.switch)
                    .controlSize(.small)
                    .disabled(model.writing)
                    .accessibilityLabel(Copy.caffeinateSwitch)
            }
            if status.on, !status.words.isEmpty {
                Text(status.words)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(status.warns ? CicadaTheme.warning : CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(status.on ? status.lines : [], id: \.self) { line in
                Text(line)
                    .font(CicadaTheme.captionFont)
                    .foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if status.on {
                HStack(alignment: .top, spacing: CicadaTheme.spacingSM) {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                        Text(Copy.caffeinateScreenOffSwitch)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textPrimary)
                        Text(Copy.caffeinateScreenOffCaption)
                            .font(CicadaTheme.captionFont)
                            .foregroundStyle(CicadaTheme.textTertiary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: CicadaTheme.spacingMD)
                    Toggle(Copy.caffeinateScreenOffSwitch, isOn: Binding(
                        get: { status.screenOff },
                        set: { on in Task { await model.setScreenOff(on) } }))
                        .labelsHidden()
                        .toggleStyle(.switch)
                        .controlSize(.mini)
                        .disabled(model.writing)
                        .accessibilityLabel(Copy.caffeinateScreenOffSwitch)
                }
            }
            Text(model.writeFailed ? Copy.caffeinateWriteFailed : "\(Copy.caffeinateCaption) \(Copy.caffeinateLidNote)")
                .font(CicadaTheme.captionFont)
                .foregroundStyle(model.writeFailed ? CicadaTheme.danger : CicadaTheme.textTertiary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(CicadaTheme.spacingLG)
        .frame(width: 320, alignment: .leading)
        .background(CicadaTheme.surface)
        .task { await model.load() }
    }
}
