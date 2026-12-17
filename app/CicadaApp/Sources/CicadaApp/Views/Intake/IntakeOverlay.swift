import AppKit
import SwiftUI
import UniformTypeIdentifiers
import CicadaUI

/// Resolves the file URLs a drop carries, then hands them over on the main actor.
/// One loader for every drop target (the window, an empty state, the panel).
enum IntakeDrop {
    static func load(_ providers: [NSItemProvider], _ completion: @escaping @MainActor ([URL]) -> Void) {
        let group = DispatchGroup()
        let lock = NSLock()
        var urls: [URL] = []
        for provider in providers where provider.canLoadObject(ofClass: URL.self) {
            group.enter()
            _ = provider.loadObject(ofClass: URL.self) { url, _ in
                if let url { lock.lock(); urls.append(url); lock.unlock() }
                group.leave()
            }
        }
        group.notify(queue: .main) { MainActor.assumeIsolated { completion(urls) } }
    }
}

/// The one file picker every intake door opens (Z-B17) — the panel's *Choose a
/// file…* and the Sleep room's *Feed a file…* (Track Z I16) — so no door can
/// drift to a narrower list of types than the panel reads.
enum IntakePicker {
    static let allowedContentTypes: [UTType] = [.zip, .json, .html, .folder, .commaSeparatedText, .plainText,
                                                .xml, .propertyList]

    /// CIC8 (2026-10-29) — where a chat export lands: every app's export link downloads a .zip into Downloads, so the
    /// panel opens there. Only a path is computed: the panel draws the folder, so Cicada reads nothing in it and no
    /// Files and Folders prompt is raised — what the person picks is the grant (their own act, the drop's rule).
    static var startFolder: URL? {
        FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
    }

    /// Runs the open panel. An empty list means the person cancelled.
    @MainActor
    static func choose() -> [URL] {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = allowedContentTypes
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = true
        panel.directoryURL = startFolder
        panel.message = Copy.intakeDropTitle
        return panel.runModal() == .OK ? panel.urls : []
    }

    /// Meaning index 2 — the same panel for File → Add Recording or Video…: audio and video files only (no folders:
    /// a folder is never walked for recordings). What it returns goes through `IntakeRouter.accept`, the one door a
    /// drop takes, so the roots guard and the speech rule are the drop's own.
    static let mediaContentTypes: [UTType] = [.audio, .movie, .audiovisualContent, .image]

    @MainActor
    static func chooseMedia() -> [URL] {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = mediaContentTypes
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.message = Copy.mediaPickerMessage
        return panel.runModal() == .OK ? panel.urls : []
    }
}

/// A chat vendor's real mark (Track L precedence through `OriginIconography`),
/// never recoloured; decorative, so hidden from VoiceOver (the text names it).
struct VendorMark: View {
    let origin: String?
    var size: CGFloat

    init(vendor: ChatVendor, size: CGFloat) { self.origin = vendor.origin; self.size = size }
    init(origin: String?, size: CGFloat) { self.origin = origin; self.size = size }

    var body: some View {
        LogoImage.platformTile(name: origin.flatMap(OriginIconography.logoName(for:)) ?? "",
                               size: size, systemFallback: "bubble.left.and.bubble.right")
            .accessibilityHidden(true)
    }
}

/// What sits over the whole window: the drop veil while a file is dragged over
/// it (I1), and the intake overlay while the router shows it (design §5.1). A
/// ZStack layer, not a `.sheet`, so it can sit above any page and share the veil.
struct IntakeLayer: View {
    let dropTargeted: Bool
    var dropPoint: CGPoint? = nil
    /// Drop anything (owner 2026-12-05): the card a drop of a picture, a link, a document or words opens.
    var capture: DropCaptureCenter? = nil
    @Environment(IntakeRouter.self) private var intake
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    /// Z-B8 — the veil yields to a nearer target that has the drag (the Sleep
    /// room): its own cue would sit under the scrim otherwise. Pure; tested.
    static func showsVeil(windowTargeted: Bool, nearerDrop: IntakeOrigin?) -> Bool {
        windowTargeted && nearerDrop == nil
    }

    var body: some View {
        let veil = Self.showsVeil(windowTargeted: dropTargeted, nearerDrop: intake.nearerDrop)
        let capturing = capture?.isPresented ?? false
        ZStack {
            if intake.isOverlayPresented { IntakeOverlay().transition(.opacity) }
            if let capture, capturing {
                // DR-65: in from 0.95 with a fade; out faster. A card closed from the keyboard leaves in one frame
                // (DR-60).
                DropCaptureOverlay(center: capture)
                    .transition(.asymmetric(insertion: .scale(scale: 0.95).combined(with: .opacity),
                                            removal: .opacity))
            }
            if veil { IntakeDropVeil(point: dropPoint).transition(.opacity) }
        }
        .animation(CicadaMotion.dropVeil(reduceMotion: reduceMotion), value: veil)
        .animation(CicadaMotion.panel(reduceMotion: reduceMotion), value: intake.isOverlayPresented)
        .animation(capture?.closedByKey == true && !capturing ? nil : CicadaMotion.panel(reduceMotion: reduceMotion),
                   value: capturing)
    }
}

struct IntakeDropVeil: View {
    /// The pointer while something is dragged over the window; the dither lights the dots around it.
    var point: CGPoint? = nil

    var body: some View {
        ZStack {
            CicadaTheme.scrim.ignoresSafeArea()
            DitherSpotlight(point: point)
            CicadaTheme.shape(CicadaTheme.radiusLarge)
                .strokeBorder(CicadaTheme.accent, style: StrokeStyle(lineWidth: 2, dash: [8, 6]))
                .padding(CicadaTheme.scaled(12))
            VStack(spacing: CicadaTheme.spacingSM) {
                HStack(spacing: CicadaTheme.spacingSM) {
                    ForEach(ChatVendor.allCases) { VendorMark(vendor: $0, size: CicadaTheme.scaled(28)) }
                }
                Text(Copy.intakeVeil).font(CicadaTheme.headingFont).foregroundStyle(CicadaTheme.textPrimary)
            }
            .padding(CicadaTheme.spacingLG)
            .background(CicadaTheme.surface, in: CicadaTheme.shape(CicadaTheme.cornerRadius))
        }
        .allowsHitTesting(false)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(Copy.intakeVeil)
    }
}

struct IntakeOverlay: View {
    @Environment(IntakeRouter.self) private var intake

    var body: some View {
        ZStack {
            CicadaTheme.scrim
                .ignoresSafeArea()
                .onTapGesture { intake.dismiss() }
                .accessibilityHidden(true)
            ScrollView {
                IntakePanel(origin: .windowDrop)
                    .padding(CicadaTheme.spacingXL)
            }
            .scrollBounceBehavior(.basedOnSize)
            .frame(maxWidth: CicadaTheme.scaled(600), maxHeight: CicadaTheme.scaled(640))
            .fixedSize(horizontal: false, vertical: true)
            .background(CicadaTheme.surface, in: CicadaTheme.shape(CicadaTheme.radiusLarge))
            .overlay(CicadaTheme.shape(CicadaTheme.radiusLarge)
                .stroke(CicadaTheme.border, lineWidth: 1))
            .padding(CicadaTheme.spacingXL)
        }
        .onKeyPress(.escape) { intake.dismiss(); return .handled }
    }
}
