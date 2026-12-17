import SwiftUI
import CicadaUI

/// The one in-page search field (G136 S5; round-3 design §1.3, §3.7). Graph,
/// Clusters, the Feed and a source's conversations all use it, so
/// the keys are learned once: Esc clears and a second Esc leaves the field;
/// ↑/↓ reach the page's result list when it has one; ⏎ submits. A 28 pt
/// capsule — magnifier, prompt, a clear button when there is text. No "⌘F" is printed in it (2026-12-01: a key is
/// drawn only where keys are the subject — the command bar's ⌘K and the `?` sheet).
///
/// ⌘F arrives through the `pageFind` menu command (A6), published only while
/// `findEnabled` — the graph's field sits under every other tab (R-SU10) —
/// and never while the ⌘K palette is up (R-SU9).
struct CicadaSearchField: View {
    enum Style {
        /// Content layer (R9 §2.7): a hover fill and a hairline, never glass.
        case content
        /// Floating over the graph, in the material its other controls use —
        /// Liquid Glass over the canvas waits on the G109 frame-time check
        /// (`LiquidGlass.swift`; plan R-SU17).
        case overCanvas
    }

    enum EscapeAction: Equatable { case clear, blur }

    @Binding var text: String
    let prompt: String
    var style: Style = .content
    var findEnabled = true
    var width: CGFloat? = nil
    /// DR-46 — a field that exists only because ⌘F (or its magnifier) opened it takes the keys as it appears: a
    /// list page's find row (`PageFindRow`) and the Graph's find overlay (R-DG5). One mechanism for both, below.
    var autofocus = false
    var onSubmit: () -> Void = {}
    var onMove: ((Int) -> Void)? = nil
    var onFocusChange: (Bool) -> Void = { _ in }
    /// R-DS21 — a field inside a modal hands Esc to the modal's close instead of clearing, then
    /// blurring, itself. The Settings panel's search field is the one caller: this field answers
    /// Esc with `.handled`, and whether AppKit gives the key to it or to the panel's
    /// `.cancelAction` first is not something a test can observe, so the field defers.
    var onEscape: (() -> Void)? = nil
    /// G260 S8 — a picture dropped on the field or pasted into it (PNG bytes), for a page whose find also searches by
    /// picture (the Saved find). nil: the field takes words only.
    var onPicture: ((Data) -> Void)? = nil

    @FocusState private var focused: Bool
    @Environment(FindPaletteModel.self) private var palette: FindPaletteModel?

    var body: some View {
        HStack(spacing: CicadaTheme.spacingXS) {
            Image(systemName: "magnifyingglass")
                .font(CicadaTheme.font(size: 11))
                .foregroundStyle(CicadaTheme.textTertiary)
                .accessibilityHidden(true)
            TextField(prompt, text: $text)
                .textFieldStyle(.plain)
                .font(CicadaTheme.metaFont)
                .foregroundStyle(CicadaTheme.textPrimary)
                .focused($focused)
                .onSubmit(onSubmit)
                .onKeyPress(.downArrow) { move(1) }
                .onKeyPress(.upArrow) { move(-1) }
                .onKeyPress(.escape) {
                    if let onEscape { onEscape(); return .handled }
                    switch Self.escape(textIsEmpty: text.isEmpty) {
                    case .clear: text = ""
                    case .blur: focused = false
                    }
                    return .handled
                }
                .accessibilityLabel(prompt)
            if !text.isEmpty {
                Button { text = "" } label: {
                    Image(systemName: "xmark.circle.fill").font(CicadaTheme.font(size: 11))
                }
                .buttonStyle(.cicadaPlain)
                .foregroundStyle(CicadaTheme.textTertiary)
                .accessibilityLabel("Clear search")
            }
        }
        .padding(.horizontal, CicadaTheme.spacingSM)
        .frame(width: width, height: CicadaTheme.scaled(28))
        .modifier(SearchFieldChrome(style: style))
        .pictureInput(onPicture, pasting: focused)
        .onChange(of: focused) { _, now in onFocusChange(now) }
        .publishesPageFind(enabled: findEnabled && !(palette?.isPresented ?? false)) { focused = true }
        // DR-46 — a find row opened by ⌘F or its magnifier takes the keys at once (deferred one turn: a FocusState
        // write in the update that inserts the field is dropped on macOS).
        .onAppear {
            guard autofocus else { return }
            DispatchQueue.main.async { focused = true }
        }
    }

    private func move(_ delta: Int) -> KeyPress.Result {
        guard let onMove else { return .ignored }
        onMove(delta)
        return .handled
    }

    static func escape(textIsEmpty: Bool) -> EscapeAction { textIsEmpty ? .blur : .clear }
}

private struct SearchFieldChrome: ViewModifier {
    let style: CicadaSearchField.Style

    @ViewBuilder
    func body(content: Content) -> some View {
        switch style {
        case .content:
            content
                .background(Capsule().fill(CicadaTheme.surfaceHover))
                .overlay(Capsule().stroke(CicadaTheme.border, lineWidth: 1))
        case .overCanvas:
            content.glassCard(cornerRadius: CicadaTheme.scaled(14))
        }
    }
}

extension View {
    /// G260 S8 — takes a picture dropped on the view or pasted while it has the keys: it hands PNG bytes (longest side
    /// ≤ 1024) to `handler`. Nothing is kept. A paste that carries text is left to the field.
    @ViewBuilder
    func pictureInput(_ handler: ((Data) -> Void)?, pasting: Bool = false) -> some View {
        if let handler {
            self
                .background { PicturePasteMonitor(active: pasting, handler: handler) }
                .onDrop(of: [.image, .fileURL], isTargeted: nil) { providers in
                    PictureInput.take(providers, handler)
                }
                .onPasteCommand(of: [.image, .png, .tiff]) { providers in
                    _ = PictureInput.take(providers, handler)
                }
        } else {
            self
        }
    }
}

/// ⌘V with a picture on the pasteboard and no text, while the find has the keys. A text field's own paste ignores an
/// image, and the menu's key equivalent reaches it before any SwiftUI paste handler, so the key is read first here.
/// A paste that carries text is never taken.
private struct PicturePasteMonitor: NSViewRepresentable {
    let active: Bool
    let handler: (Data) -> Void

    func makeCoordinator() -> Coordinator { Coordinator() }
    func makeNSView(context: Context) -> NSView { NSView(frame: .zero) }

    func updateNSView(_ view: NSView, context: Context) {
        context.coordinator.handler = handler
        context.coordinator.set(active: active)
    }

    static func dismantleNSView(_ view: NSView, coordinator: Coordinator) { coordinator.set(active: false) }

    @MainActor
    final class Coordinator {
        var handler: ((Data) -> Void)?
        private var monitor: Any?

        func set(active: Bool) {
            if !active {
                if let monitor { NSEvent.removeMonitor(monitor) }
                monitor = nil
                return
            }
            guard monitor == nil else { return }
            monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
                guard event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command,
                      event.charactersIgnoringModifiers == "v",
                      let png = PictureQuery.png(from: .general), let handler = self?.handler else { return event }
                handler(png)
                return nil
            }
        }

    }
}

enum PictureInput {
    /// The first provider that holds a picture; false when none does (the drop is refused).
    @discardableResult
    static func take(_ providers: [NSItemProvider], _ handler: @escaping (Data) -> Void) -> Bool {
        guard let provider = providers.first(where: { $0.canLoadObject(ofClass: NSImage.self) }) else { return false }
        _ = provider.loadObject(ofClass: NSImage.self) { object, _ in
            guard let image = object as? NSImage, let png = PictureQuery.png(from: image) else { return }
            Task { @MainActor in handler(png) }
        }
        return true
    }
}
