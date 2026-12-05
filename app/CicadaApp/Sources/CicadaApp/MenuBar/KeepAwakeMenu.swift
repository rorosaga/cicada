import AppKit
import CicadaUI

/// The manual keep-awake's menu bar items (owner 2026-11-30: "the same as what they normally run by hand,
/// caffeinate -dimsu, built into Cicada and turned on from the menu bar"). One item with a submenu, placed by the menu
/// bar's `keepAwakeItems` slot (agreed with the menu redesign): the durations, the screen choice, Turn off. The
/// backend holds (`keep_awake`, a lease beside the Sleep hold); this only asks it and shows what it says.
@MainActor
final class KeepAwakeMenu: NSObject {
    static let shared = KeepAwakeMenu()
    /// The screen choice for the next start, per viewer (the hold already on carries its own).
    static let screenOnKey = "cicada.keepAwake.screenOn"

    var model: CaffeinateModel = .shared
    /// The menu bar re-reads the status and redraws its mug after a change.
    var onChange: (() -> Void)?
    private let defaults: UserDefaults

    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    var screenOnChoice: Bool {
        defaults.object(forKey: Self.screenOnKey) == nil ? true : defaults.bool(forKey: Self.screenOnKey)
    }

    /// "Keep this Mac awake", or while on "Keeping this Mac awake · 3 h 12 m left" / "· until you turn it off".
    nonisolated static func title(_ manual: CaffeinateManual, now: Date = Date()) -> String {
        guard manual.on else { return Copy.MenuBar.keepAwake }
        guard let until = manual.untilDate else { return Copy.MenuBar.keepingAwake(Copy.MenuBar.keepAwakeUntilYouTurnItOff) }
        let minutes = Int(max(0, until.timeIntervalSince(now)) / 60)
        return Copy.MenuBar.keepingAwake(Copy.MenuBar.timeLeft(minutes: minutes))
    }

    static let choices: [(String, String)] = [
        ("until_off", Copy.MenuBar.keepAwakeUntilOff), ("1h", Copy.MenuBar.keepAwakeOneHour),
        ("4h", Copy.MenuBar.keepAwakeFourHours), ("morning", Copy.MenuBar.keepAwakeMorning),
    ]

    func items(now: Date = Date()) -> [NSMenuItem] {
        let manual = model.status?.manual ?? CaffeinateManual()
        let screenOn = manual.on ? manual.screenOn : screenOnChoice
        let top = NSMenuItem(title: Self.title(manual, now: now), action: nil, keyEquivalent: "")
        top.image = NSImage(systemSymbolName: manual.on ? "mug.fill" : "mug", accessibilityDescription: nil)
        let sub = NSMenu()
        for (choice, label) in Self.choices {
            let item = NSMenuItem(title: label, action: #selector(start(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = choice
            sub.addItem(item)
        }
        sub.addItem(.separator())
        for (on, label) in [(true, Copy.MenuBar.keepAwakeScreenOn), (false, Copy.MenuBar.keepAwakeScreenCanSleep)] {
            let item = NSMenuItem(title: label, action: #selector(screen(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = on
            item.state = screenOn == on ? .on : .off
            sub.addItem(item)
        }
        if manual.on {
            sub.addItem(.separator())
            let off = NSMenuItem(title: Copy.MenuBar.keepAwakeTurnOff, action: #selector(stop), keyEquivalent: "")
            off.target = self
            sub.addItem(off)
        }
        top.submenu = sub
        var out = [top]
        if manual.on && manual.onBattery {
            let line = NSMenuItem(title: Copy.MenuBar.keepAwakeOnBattery, action: nil, keyEquivalent: "")
            line.isEnabled = false
            out.append(line)
        }
        return out
    }

    @objc private func start(_ sender: NSMenuItem) {
        guard let choice = sender.representedObject as? String else { return }
        run(.start(choice, screenOn: model.status?.manual.on == true ? model.status!.manual.screenOn : screenOnChoice))
    }

    @objc private func screen(_ sender: NSMenuItem) {
        guard let on = sender.representedObject as? Bool else { return }
        defaults.set(on, forKey: Self.screenOnKey)
        if model.status?.manual.on == true { run(.screen(on)) } else { onChange?() }
    }

    @objc private func stop() { run(.stop) }

    private func run(_ action: KeepAwakeAction) {
        Task { @MainActor in
            await model.keepAwake(action)
            onChange?()
        }
    }
}
