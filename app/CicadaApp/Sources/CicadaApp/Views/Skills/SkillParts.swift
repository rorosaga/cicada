import AppKit
import SwiftUI
import CicadaUI

// The pieces a skill's page and the Clusters Skills tab are drawn from (owner 2026-12-14: "the skills page can just be
// deleted and we can see skills in the cluster page instead like any other type of enitity"). The Skills page itself
// is gone; `SkillPageSection` is the management on a skill's own page and `SkillsTabStrip` what waits above the
// Skills tab's list. Applies DR-22, DR-25, DR-43, DR-47, DR-50, DR-52, DR-75.

/// What the Add sheet opens with: empty, or an agent's request to review.
struct SkillAddInput: Identifiable {
    let id = UUID()
    let source: String
    let requestId: String?
    let agents: [String]
}

/// One agent's mark by its id, the Agents page's (`AgentMark`); an agent the catalog doesn't know gets its initial.
struct SkillAgentMark: View {
    let id: String
    let label: String
    var size: CGFloat = 18

    var body: some View {
        if let entry = AgentCatalog.entry(for: id) {
            AgentMark(entry: entry, size: size)
        } else {
            Text(String(label.prefix(1)))
                .font(CicadaTheme.font(size: size * 0.55, weight: .semibold))
                .foregroundStyle(CicadaTheme.textSecondary)
                .frame(width: CicadaTheme.scaled(size), height: CicadaTheme.scaled(size))
                .background(CicadaTheme.shape(CicadaTheme.scaled(size * 0.22)).fill(CicadaTheme.surface))
        }
    }
}

/// One line per agent on this Mac: its mark, its name, and a switch. An agent that already reads the skill from
/// another agent's folder says so, and its switch rests on.
struct SkillAgentSwitches: View {
    let agents: [SkillAgentState]
    let busy: Bool
    var onToggle: (SkillAgentState) -> Void = { _ in }

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
            ForEach(agents) { agent in
                HStack(spacing: CicadaTheme.spacingSM) {
                    SkillAgentMark(id: agent.id, label: agent.label, size: 18)
                    Text(agent.label).font(CicadaTheme.bodyFont)
                    if let through = SkillAgentWords.through(agent) {
                        Text(through).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                            .lineLimit(1)
                    }
                    Spacer(minLength: CicadaTheme.spacingSM)
                    Toggle("", isOn: Binding(get: { agent.isOn || agent.state == "through" },
                                             set: { _ in if agent.canToggle { onToggle(agent) } }))
                        .toggleStyle(AvailabilitySwitchStyle()).labelsHidden()
                        .disabled(busy || !agent.canToggle)
                        .accessibilityLabel(agent.label)
                }
                .frame(height: CicadaTheme.scaled(30))
                .help(agent.canToggle ? "" : (agent.note ?? ""))
            }
        }
    }
}

/// The agents' words, pure.
enum SkillAgentWords {
    /// "Claude Code, Codex +1", "Claude Code", or "None" (the accessibility summary; the row draws marks).
    static func summary(_ agents: [SkillAgentState]) -> String {
        let on = agents.filter(\.isOn).map(\.label)
        guard !on.isEmpty else { return Copy.Skills.noAgents }
        let head = on.prefix(2).joined(separator: ", ")
        return on.count > 2 ? "\(head) +\(on.count - 2)" : head
    }

    /// "through Claude Code" for an agent that sees the skill in another agent's folder.
    static func through(_ agent: SkillAgentState) -> String? {
        guard agent.state == "through", let note = agent.note else { return nil }
        // The backend's note reads "Has it through Claude Code's folder." — the switch keeps the agent's name.
        let name = note.replacingOccurrences(of: "Has it through ", with: "")
            .replacingOccurrences(of: "'s folder.", with: "").replacingOccurrences(of: ".", with: "")
        return Copy.Skills.through(name)
    }
}

/// The detail's words, pure.
enum SkillDetailWords {
    /// "v0.1.15", "Last used yesterday" — what follows the source on the detail's one meta line.
    static func facts(_ skill: InstalledSkill, today: ISODay = .today()) -> [String] {
        var out: [String] = []
        if !skill.version.label.isEmpty { out.append(skill.version.label) }
        if let day = ISODay(skill.usage.lastUsedAt) {
            out.append(Copy.Skills.lastUsed(RelativeDay.phrase(day, today: today)))
        }
        return out
    }

    /// The skill's folder on this Mac, for Show in Finder: its own copy before a link; nil when none is here (a
    /// backend on another computer).
    static func localFolder(_ skill: InstalledSkill) -> URL? {
        let folders = skill.details.folders.sorted { !$0.linked && $1.linked }
        for folder in folders {
            let path = (folder.path as NSString).expandingTildeInPath
            if FileManager.default.fileExists(atPath: path) { return URL(fileURLWithPath: path) }
        }
        return nil
    }
}

/// What an update brings: "0.1.13 → 0.2.0", each change (a commit that touched the skill, or a release and its
/// notes), the link to the whole story, and the one Update.
struct SkillChangesPopover: View {
    let update: SkillUpdate
    let onUpdate: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
            Text(Copy.Skills.changesTitle(from: update.from, to: update.latest))
                .font(CicadaTheme.rowFont)
            ScrollView {
                VStack(alignment: .leading, spacing: CicadaTheme.spacingSM) {
                    ForEach(Array((update.changes ?? []).enumerated()), id: \.offset) { _, change in
                        VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                            HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                                Text(change.title).font(CicadaTheme.bodyFont)
                                Spacer(minLength: CicadaTheme.spacingSM)
                                if let date = change.date {
                                    Text(DayWords.day(iso: date) ?? date).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                                        .monospacedDigit()
                                }
                            }
                            if let detail = change.detail, !detail.isEmpty {
                                Text(detail).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                    }
                }
            }
            .frame(maxHeight: CicadaTheme.scaled(260))
            HStack {
                if let link = update.link.flatMap(URL.init(string:)) {
                    Link(update.linkLabel ?? Copy.Skills.whatChanged, destination: link).font(CicadaTheme.metaFont)
                }
                Spacer()
                NeutralButton(title: Copy.Skills.update, size: .compact, action: onUpdate)
            }
        }
        .padding(CicadaTheme.spacingMD)
    }
}

/// An agent's ask, one line above the table: "Claude Code wants to add pdf-forms · Review".
struct SkillRequestLine: View {
    let request: SkillRequest
    let agents: [SkillAgentInfo]
    let busy: Bool
    var onReview: () -> Void = {}
    var onApprove: () -> Void = {}
    var onDismiss: () -> Void = {}

    var body: some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            Text(SkillRequestWords.line(request, agents: agents)).font(CicadaTheme.bodyFont).lineLimit(1)
                .help(request.reason)
            Spacer(minLength: CicadaTheme.spacingSM)
            TextButton(title: Copy.Skills.dismiss, inline: true, action: onDismiss)
            if request.action == "install" {
                NeutralButton(title: Copy.Skills.review, size: .compact, action: onReview)
            } else {
                NeutralButton(title: Copy.Skills.approve, size: .compact, isDisabled: busy, action: onApprove)
            }
        }
    }
}

// MARK: - Other rows

/// A skill an agent drafted, waiting on top of the list until the person publishes or discards it.
struct DraftSkillRow: View {
    let draft: SkillDraft
    let busy: Bool
    var onRead: () -> Void = {}
    var onPublish: () -> Void = {}
    var onDiscard: () -> Void = {}
    @State private var hovering = false

    var body: some View {
        HStack(alignment: .center, spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
                    Text(draft.name).font(CicadaTheme.rowFont)
                    Text(Copy.Skills.madeBy(draft.authorLabel)).font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textTertiary)
                }
                Text(draft.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .contentShape(Rectangle())
            .onTapGesture(perform: onRead)
            .accessibilityAddTraits(.isButton)
            .accessibilityAction(named: Copy.Skills.readIt, onRead)
            TextButton(title: Copy.Skills.discard, inline: true, action: onDiscard)
            NeutralButton(title: Copy.Skills.publish, size: .compact, isDisabled: busy,
                          help: Copy.Skills.publishHelp, action: onPublish)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .rowHover($hovering, selected: false)
    }
}

// MARK: - Plugins (G201 slice (a), read-only)

/// Claude Code's plugins, folded under the list: each plugin and the skills it brings, read-only — the line under the
/// label says where the person turns one on or off (DR-38: said once).
struct SkillPluginsGroup: View {
    let plugins: [SkillPlugin]
    @Binding var open: Bool

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: CicadaTheme.spacingXS) {
                SectionLabel(Copy.Skills.pluginsTitle)
                Text("\(plugins.count)").font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .monospacedDigit()
                DisclosureButton(isOpen: open, help: Copy.Skills.pluginsLine) { open.toggle() }
                Spacer()
            }
            .padding(.horizontal, CicadaTheme.spacingSM)
            .contentShape(Rectangle())
            .onTapGesture { open.toggle() }
            if open {
                Text(Copy.Skills.pluginsLine).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .padding(.horizontal, CicadaTheme.spacingSM).padding(.bottom, CicadaTheme.spacingSM)
                ForEach(plugins) { plugin in
                    SkillPluginRow(plugin: plugin)
                    ForEach(plugin.skills) { skill in SkillPluginSkillRow(skill: skill) }
                }
            }
        }
    }
}

struct SkillPluginRow: View {
    let plugin: SkillPlugin

    var body: some View {
        HStack(spacing: CicadaTheme.spacingMD) {
            VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                Text(plugin.name).font(CicadaTheme.rowFont).lineLimit(1)
                Text(plugin.skills.isEmpty ? [SkillPluginWords.meta(plugin), Copy.Skills.pluginNoSkills]
                        .filter { !$0.isEmpty }.joined(separator: " · ") : SkillPluginWords.meta(plugin))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
                    .monospacedDigit()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Text(SkillPluginWords.state(plugin)).font(CicadaTheme.metaFont)
                .foregroundStyle(plugin.enabled == true ? CicadaTheme.textSecondary : CicadaTheme.textTertiary)
                .help(plugin.note ?? "")
                .frame(width: CicadaTheme.scaled(104), alignment: .trailing)
        }
        .padding(.vertical, CicadaTheme.spacingSM)
        .padding(.horizontal, CicadaTheme.spacingSM)
        .opacity(plugin.enabled == false ? 0.6 : 1)
        .accessibilityElement(children: .combine)
    }
}

struct SkillPluginSkillRow: View {
    let skill: SkillPlugin.Skill

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: CicadaTheme.spacingSM) {
            Text(skill.name).font(CicadaTheme.bodyFont).lineLimit(1)
            Text(skill.description).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                .lineLimit(1)
            Spacer(minLength: CicadaTheme.spacingSM)
            if skill.userOnly {
                Text(Copy.Skills.userOnly).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                    .help(Copy.Skills.userOnlyHelp)
            }
        }
        .padding(.leading, CicadaTheme.spacingLG)
        .padding(.vertical, CicadaTheme.scaled(4))
        .padding(.horizontal, CicadaTheme.spacingSM)
    }
}

/// The *Available for* switch (owner 2026-12-14: on and off were hard to tell apart in light mode). The system switch
/// takes the Mac's accent, which a graphite accent or an inactive window turns grey, so on and off read alike. This one
/// is its own: on is a solid `textPrimary` track, off an empty outlined one, the knob on the side it means (DR-5, DR-13).
struct AvailabilitySwitchStyle: ToggleStyle {
    @Environment(\.isEnabled) private var isEnabled
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    func makeBody(configuration: Configuration) -> some View {
        let on = configuration.isOn
        let w = CicadaTheme.scaled(28), h = CicadaTheme.scaled(16), pad = CicadaTheme.scaled(2)
        Button { configuration.isOn.toggle() } label: {
            ZStack(alignment: on ? .trailing : .leading) {
                Capsule().fill(on ? CicadaTheme.textPrimary : Color.clear)
                Capsule().strokeBorder(on ? Color.clear : CicadaTheme.textTertiary, lineWidth: CicadaTheme.scaled(1.25))
                Circle()
                    .fill(on ? CicadaTheme.bgBase : CicadaTheme.textTertiary)
                    .frame(width: h - 2 * pad, height: h - 2 * pad)
                    .padding(pad)
            }
            .frame(width: w, height: h)
            .opacity(isEnabled ? 1 : 0.45)
            .animation(CicadaMotion.press(reduceMotion: reduceMotion), value: on)
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(.isToggle)
        .accessibilityValue(on ? "On" : "Off")
    }
}
