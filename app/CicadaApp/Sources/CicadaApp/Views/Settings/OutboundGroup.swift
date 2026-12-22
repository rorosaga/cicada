import SwiftUI
import CicadaUI

/// Settings → Privacy & data → "What Cicada asks for online": one row per thing Cicada asks a public service for on its
/// own, each with what it sends and a switch, and one button that turns every one off. A switch the setup holds off is
/// drawn off and unavailable with the reason and the docs page that says where (DR-41).
///
/// The weather and updates rows are the same settings as Settings → Sleep and General, not second ones.
struct OutboundGroup: View {
    let model: OutboundModel
    @Environment(UpdateService.self) private var updates: UpdateService?
    @AppStorage(MapsGate.defaultsKey) private var maps = true
    @AppStorage(SceneryMode.defaultsKey) private var scenery = SceneryMode.localWeather.rawValue

    private var weatherOn: Bool { SceneryMode.stored(scenery) == .localWeather }
    /// A developer build never checks for updates, so it has no switch for it (as in General).
    private var checksUpdates: Bool { updates?.isActive == true }
    private var anyOn: Bool {
        model.anyOnline || maps || weatherOn || (checksUpdates && updates?.automatic == true)
    }

    var body: some View {
        SettingsGroupCard(header: Copy.Outbound.header) {
            SettingsRow(.outboundAll, title: Copy.Outbound.allTitle, detail: model.problem ?? Copy.Outbound.allDetail) {
                NeutralButton(title: Copy.Outbound.allOff, size: .compact) {
                    Task { await Self.turnAllOff(model, updates: updates) }
                }
                    .disabled(!anyOn || model.saving)
            }
            SettingsDivider()
            SettingsRow(.outboundLookups, title: Copy.Outbound.lookups,
                        detail: detail(OutboundSwitch.ID.lookups, Copy.Outbound.lookupsDetail)) {
                control(OutboundSwitch.ID.lookups, Copy.Outbound.lookups)
            }
            SettingsDivider()
            SettingsRow(.outboundAgent, title: Copy.Outbound.agent,
                        detail: detail(OutboundSwitch.ID.agent, Copy.Outbound.agentDetail)) {
                control(OutboundSwitch.ID.agent, Copy.Outbound.agent)
            }
            SettingsDivider()
            SettingsRow(.outboundFeeds, title: Copy.Outbound.feeds,
                        detail: detail(OutboundSwitch.ID.feeds, Copy.Outbound.feedsDetail)) {
                control(OutboundSwitch.ID.feeds, Copy.Outbound.feeds)
            }
            SettingsDivider()
            SettingsRow(.outboundLogos, title: Copy.Outbound.logos,
                        detail: detail(OutboundSwitch.ID.logos, Copy.Outbound.logosDetail)) {
                control(OutboundSwitch.ID.logos, Copy.Outbound.logos)
            }
            SettingsDivider()
            people
            SettingsDivider()
            thisMac
            SettingsDivider()
            SettingsRow(.outboundSkills, title: Copy.Outbound.skills,
                        detail: detail(OutboundSwitch.ID.skills, Copy.Outbound.skillsDetail)) {
                control(OutboundSwitch.ID.skills, Copy.Outbound.skills)
            }
        }
    }

    @ViewBuilder
    private var people: some View {
        SettingsRow(.outboundPeople, title: Copy.Outbound.people,
                    detail: detail(OutboundSwitch.ID.people, Copy.Outbound.peopleDetail)) {
            control(OutboundSwitch.ID.people, Copy.Outbound.people)
        }
        SettingsDivider()
        SettingsRow(.outboundProfiles, title: Copy.Outbound.profiles,
                    detail: detail(OutboundSwitch.ID.profiles, Copy.Outbound.profilesDetail)) {
            control(OutboundSwitch.ID.profiles, Copy.Outbound.profiles)
        }
    }

    /// What the Mac app asks for itself.
    @ViewBuilder
    private var thisMac: some View {
        SettingsRow(.outboundMaps, title: Copy.Outbound.maps, detail: Copy.Outbound.mapsDetail) {
            OutboundToggle(title: Copy.Outbound.maps, isOn: $maps)
        }
        SettingsDivider()
        SettingsRow(.outboundWeather, title: Copy.Outbound.weather, detail: Copy.Outbound.weatherDetail) {
            OutboundToggle(title: Copy.Outbound.weather, isOn: Binding(get: { weatherOn }, set: { setWeather($0) }))
        }
        if checksUpdates, let updates {
            SettingsDivider()
            SettingsRow(.outboundUpdates, title: Copy.Outbound.updates, detail: Copy.Outbound.updatesDetail) {
                OutboundToggle(title: Copy.Outbound.updates,
                               isOn: Binding(get: { updates.automatic }, set: { updates.automatic = $0 }))
            }
        }
    }

    private func detail(_ id: String, _ words: String) -> String {
        guard let held = model[id] else { return words }
        if held.fixed { return Copy.Outbound.fixed }
        return held.offWith == nil ? words : Copy.Outbound.offWithPeople
    }

    @ViewBuilder
    private func control(_ id: String, _ title: String) -> some View {
        if let held = model[id] {
            if held.fixed { SettingsHelpLink(url: Copy.SettingsHelp.onlineFixed) }
            OutboundToggle(title: title, isOn: Binding(get: { held.on }, set: { on in Task { await model.set([id: on]) } }))
                .disabled(held.fixed || held.offWith != nil || model.saving)
        } else {
            Text(Copy.notKnownYet).font(CicadaTheme.captionFont).foregroundStyle(CicadaTheme.textSecondary)
        }
    }

    private func setWeather(_ on: Bool) {
        scenery = (on ? SceneryMode.localWeather : .sleep).rawValue
    }

    /// The Mac's own three at once, then the backend's in one write. A scenery the person chose stays theirs.
    static func turnAllOff(_ model: OutboundModel, updates: UpdateService?, defaults: UserDefaults = .standard) async {
        defaults.set(false, forKey: MapsGate.defaultsKey)
        if SceneryMode.stored(defaults.string(forKey: SceneryMode.defaultsKey)) == .localWeather {
            defaults.set(SceneryMode.sleep.rawValue, forKey: SceneryMode.defaultsKey)
        }
        updates?.automatic = false
        await model.set(Dictionary(uniqueKeysWithValues: OutboundSwitch.ID.online.map { ($0, false) }))
    }
}

/// The system switch with its label hidden and spoken, as every Settings row's.
struct OutboundToggle: View {
    let title: String
    @Binding var isOn: Bool

    var body: some View {
        Toggle(title, isOn: $isOn)
            .toggleStyle(.switch)
            .controlSize(.mini)
            .labelsHidden()
    }
}
