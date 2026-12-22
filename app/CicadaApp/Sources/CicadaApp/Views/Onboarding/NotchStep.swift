import SwiftUI
import CicadaUI

/// The last screen (proposal 2026-12-22; owner: "turning on notch notifications", with a look at one): the top of a
/// screen, drawn, with the real panel grown out of the notch and the menu-bar worm beside it. The panel is
/// `SaveWhyPanelView` itself over a made-up bookmark, so the picture can never drift from the real thing. *Turn on* is
/// the one primary. DR-9, DR-13, DR-40, DR-66.
struct NotchStep: View {
    let width: CGFloat
    let hasNotch: Bool
    /// The browsers *Turn on* starts reading, by name: only those that need no permission (`NotchTurnOn`).
    let browsers: [String]
    let alreadyOn: Bool
    let busy: Bool
    let failure: String?
    let onBack: () -> Void
    let onShow: () -> Void
    let onNotNow: (CGRect?) -> Void
    let onTurnOn: (CGRect?) -> Void

    @State private var center = SaveWhyCenter.drawing()
    @State private var notch = NotchStep.drawnNotch()
    @State private var focus = SaveWhyFocus()
    @State private var anchor = ScreenFrameAnchor.Holder()

    static let pictureHeight: CGFloat = 230
    static let barHeight: CGFloat = 30
    /// The picture is a sample, its bookmark and its number both: the line under it says what the number counts.
    static let sampleWaiting = 3
    private static let notchWidth: CGFloat = 170

    private static func drawnNotch() -> SaveWhyNotchModel {
        let model = SaveWhyNotchModel()
        model.collapsed = CGSize(width: notchWidth + 2 * SaveWhyNotch.ear, height: barHeight)
        model.band = barHeight
        return model
    }

    var body: some View {
        VStack(spacing: CicadaTheme.scaled(OnboardingRoomLayout.cardGap)) {
            picture
            card
        }
        .frame(width: width)
        .task {
            try? await Task.sleep(for: .milliseconds(350))
            notch.grown = true
        }
    }

    /// The top of a screen: the menu bar, the notch grown into the question, the worm with its number.
    private var picture: some View {
        ZStack(alignment: .top) {
            LinearGradient(colors: [CicadaTheme.bgSelected, CicadaTheme.bgPane], startPoint: .top, endPoint: .bottom)
            Rectangle().fill(CicadaTheme.bgFocus.opacity(0.7)).frame(height: CicadaTheme.scaled(Self.barHeight))
            HStack {
                Spacer()
                BookwormView(state: .curious(count: Self.sampleWaiting), pointSize: 22, artSet: .small)
                    .background(ScreenFrameAnchor(holder: anchor))
                    .padding(.trailing, CicadaTheme.spacingLG)
            }
            .frame(height: CicadaTheme.scaled(Self.barHeight))
            SaveWhyPanelView(center: center, focus: focus, notch: notch, clickedInside: { false })
                .environment(\.colorScheme, .dark)   // the notch is black in both appearances
                .disabled(true)
                .allowsHitTesting(false)
        }
        .frame(width: width, height: CicadaTheme.scaled(Self.pictureHeight), alignment: .top)
        .clipShape(CicadaTheme.shape(CicadaTheme.radiusLarge))
        .ringed(in: CicadaTheme.shape(CicadaTheme.radiusLarge))
        .accessibilityElement(children: .ignore)
        .accessibilityAddTraits(.isImage)
        .accessibilityLabel(Copy.SaveWhy.question)
    }

    private var card: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text(hasNotch ? Copy.FirstMinutes.notchTitle : Copy.FirstMinutes.topTitle)
                .font(CicadaTheme.displayFont(size: 32))
                .tracking(CicadaTheme.displayTracking(size: 32))
                .foregroundStyle(CicadaTheme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            Text(Copy.FirstMinutes.notchSubline)
                .font(CicadaTheme.font(size: 17, weight: .medium))
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            Text(([browsers.isEmpty || alreadyOn ? nil : Copy.FirstMinutes.readsBookmarks(browsers),
                   Copy.FirstMinutes.wormLine] as [String?]).compactMap { $0 }.joined(separator: " "))
                .font(CicadaTheme.bodyFont)
                .foregroundStyle(CicadaTheme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
            if let failure {
                Text(failure).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.danger)
            }
            HStack(spacing: CicadaTheme.spacingSM) {
                OnboardingLink(title: Copy.onboardingBack, leadingChevron: true, action: onBack)
                OnboardingLink(title: Copy.FirstMinutes.showMe, action: onShow)
                Spacer()
                if alreadyOn {
                    PrimaryActionButton(title: Copy.onboardingOpenCicada, large: true) { onTurnOn(anchor.screenFrame()) }
                } else {
                    OnboardingOutlinedButton(title: Copy.FirstMinutes.notNow) { onNotNow(anchor.screenFrame()) }
                    PrimaryActionButton(title: Copy.FirstMinutes.turnOn, large: true) { onTurnOn(anchor.screenFrame()) }
                }
            }
            .disabled(busy)
            .padding(.top, CicadaTheme.spacingSM)
        }
        .padding(CicadaTheme.scaled(40))   // Welcome's card, so the words start at one edge
        .frame(maxWidth: .infinity, alignment: .leading)
        .onboardingCard()
    }
}

/// What the notch step's *Turn on* and *Not now* write. A browser whose bookmarks macOS protects (Safari) is left for its
/// own switch in Settings: turning this on never leads to Full Disk Access.
enum NotchTurnOn {
    static func browsers(_ inventory: BrowserInventory, ready: (String) -> Bool = { _ in false }) -> [BrowserSpec] {
        inventory.supported.filter { $0.bookmarksChannel != nil && ($0.engine == .chromium || ready($0.id)) }
    }

    @MainActor
    static func turnOn(prefs: SaveWhyPrefs, browsers: [BrowserSpec], isEnabled: (String) -> Bool, enable: (String) -> Void) {
        prefs.defaults.set(true, forKey: NotchSwitch.key)
        prefs.enabled = true
        for channel in browsers.compactMap(\.bookmarksChannel) where !isEnabled(channel) { enable(channel) }
    }

    /// Nothing opens from the notch on its own until Settings → General says so.
    static func notNow(_ defaults: UserDefaults) { defaults.set(false, forKey: NotchSwitch.key) }
}
