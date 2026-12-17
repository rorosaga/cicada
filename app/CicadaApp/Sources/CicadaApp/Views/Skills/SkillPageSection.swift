import AppKit
import SwiftUI
import CicadaUI

/// A skill's management, on the skill's own page (owner 2026-12-14: "the skills page can just be deleted and we can see
/// skills in the cluster page instead like any other type of entity, and they can be managed through there, like
/// another entity page, with the providers it's currently available for"). The page is a `type: skill` page the
/// backend writes for every skill the person has (`skill_pages.sync`); this reads the skill itself (`GET /skills`, keyed
/// by the page's id) and offers what the Skills page did: *Available for* — a switch per agent —, Update or Refresh,
/// Show in Finder, Archive (Restore once archived), and the skill's whole instructions on the app's one markdown
/// renderer. A skill that is no longer on this Mac says so, and nothing more.
/// Applies DR-22, DR-36, DR-38, DR-47, DR-52, DR-78, DR-81.
struct SkillPageSection: View {
    enum Part { case manage, instructions }

    let pageId: String
    let part: Part
    let model: SkillsPageModel
    @State private var confirmArchive = false
    @State private var showChanges = false

    init(pageId: String, part: Part, model: SkillsPageModel = .shared) {
        self.pageId = pageId
        self.part = part
        self.model = model
    }

    private var skill: InstalledSkill? { model.data?.installed.first { $0.pageId == pageId } }
    private var archived: ArchivedSkill? { model.data?.archived.first { $0.pageId == pageId } }

    var body: some View {
        Group {
            if let skill {
                switch part {
                case .manage: manage(skill)
                case .instructions: instructions(skill)
                }
            } else if let archived, part == .manage {
                archivedLine(archived)
            } else if part == .manage, model.data != nil, archived == nil {
                Text(Copy.Skills.notOnThisMac).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            } else {
                // Never an empty view: SwiftUI runs a `.task` only on a view that exists, and this one is what loads
                // the skills the first time a skill page opens from anywhere but the Skills tab (an empty Group here
                // left the page blank for good).
                Color.clear.frame(width: 0, height: 0).accessibilityHidden(true)
            }
        }
        .task(id: pageId) {
            if model.data == nil { await model.load() }
            if let name = skill?.name { await model.loadText(name) }
        }
    }

    // MARK: Installed

    private func manage(_ skill: InstalledSkill) -> some View {
        let busy = model.busy.contains(skill.name)
        return VStack(alignment: .leading, spacing: CicadaTheme.spacingMD) {
            meta(skill)
            actions(skill, busy: busy)
            if let tool = skill.tool, tool.text == "older" {
                Label(Copy.Skills.olderLine(tool: tool.version, text: tool.textVersion),
                      systemImage: "exclamationmark.triangle")
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.warning)
                    .fixedSize(horizontal: false, vertical: true)
            }
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                SectionLabel(Copy.Skills.availableFor)
                SkillAgentSwitches(agents: skill.agents, busy: busy) { agent in
                    Task { await model.toggle(skill, agent: agent) }
                }
            }
            if let line = skill.permissions?.line {
                VStack(alignment: .leading, spacing: CicadaTheme.scaled(2)) {
                    Text(Copy.Skills.checkedForCicada + " · " + line).font(CicadaTheme.metaFont)
                        .foregroundStyle(CicadaTheme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    Text(Copy.Skills.otherAppsDiffer).font(CicadaTheme.captionFont)
                        .foregroundStyle(CicadaTheme.textTertiary).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// One line: where it is from, its version, when it was last used.
    private func meta(_ skill: InstalledSkill) -> some View {
        let facts = SkillDetailWords.facts(skill)
        let origin: String? = skill.source.url == nil
            ? (skill.source.kind == "cicada" ? Copy.Skills.madeByCicada
               : (skill.source.kind == "local" ? Copy.Skills.onThisMac : skill.source.label))
            : nil
        return HStack(spacing: CicadaTheme.spacingSM) {
            if let url = skill.source.url.flatMap(URL.init(string:)) {
                Link(skill.source.label + " ↗", destination: url).font(CicadaTheme.metaFont)
            } else if let origin {
                Text(origin).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            ForEach(facts, id: \.self) { fact in
                Text("·").font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
                Text(fact).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary).lineLimit(1)
            }
        }
    }

    private func actions(_ skill: InstalledSkill, busy: Bool) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if model.updating(skill.name) {
                ProgressView().controlSize(.small)
                Text(Copy.Skills.updating).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
            } else if skill.status == "update" {
                NeutralButton(title: Copy.Skills.update, size: .compact, isDisabled: busy) { showChanges = true }
                    .popover(isPresented: $showChanges, arrowEdge: .bottom) {
                        SkillChangesPopover(update: skill.update) {
                            showChanges = false
                            Task { await model.update(skill.name) }
                        }
                        .frame(width: CicadaTheme.scaled(360))
                    }
            } else if skill.status == "refresh" {
                NeutralButton(title: Copy.Skills.refreshInstructions, size: .compact, isDisabled: busy,
                              help: Copy.Skills.refreshHelp) { Task { await model.refresh(skill.name) } }
            } else if model.updated.contains(skill.name) {
                Text(Copy.Skills.updated).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            if let folder = SkillDetailWords.localFolder(skill) {
                NeutralButton(title: Copy.Skills.showInFinder, size: .compact) {
                    NSWorkspace.shared.activateFileViewerSelecting([folder])
                }
            }
            NeutralButton(title: Copy.Skills.archiveEllipsis, size: .compact, isDisabled: busy) {
                confirmArchive = true
            }
            .confirmationDialog(Copy.Skills.archiveTitle(skill.name), isPresented: $confirmArchive) {
                Button(Copy.Skills.archive) { Task { await model.archive(skill.name) } }
            } message: {
                Text(Copy.Skills.archiveMessage)
            }
        }
    }

    @ViewBuilder
    private func instructions(_ skill: InstalledSkill) -> some View {
        if let text = model.texts[skill.name] {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                SectionLabel(Copy.Skills.instructions)
                MarkdownBody(text: text)
            }
        } else if let excerpt = skill.details.excerpt, !excerpt.isEmpty {
            VStack(alignment: .leading, spacing: CicadaTheme.spacingXS) {
                SectionLabel(Copy.Skills.instructions)
                Text(excerpt).font(CicadaTheme.bodyFont).foregroundStyle(CicadaTheme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    // MARK: Archived

    private func archivedLine(_ item: ArchivedSkill) -> some View {
        HStack(spacing: CicadaTheme.spacingSM) {
            if let day = ISODay(item.archivedAt) {
                Text(Copy.Skills.archivedOn(RelativeDay.phrase(day, today: .today())))
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            } else {
                Text(Copy.Skills.archived).font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textTertiary)
            }
            NeutralButton(title: Copy.Skills.restore, size: .compact, isDisabled: model.busy.contains(item.id)) {
                Task { await model.restore(item) }
            }
        }
    }
}

/// What waits above the Clusters Skills tab's list: the last refusal, an install's progress, what agents asked for,
/// the skills agents drafted (Publish, Discard) and Claude Code's plugins, read-only. Nothing when nothing waits.
struct SkillsTabStrip: View {
    let model: SkillsPageModel
    var gutter: CGFloat = CicadaTheme.spacingGutter
    var onReview: (SkillRequest) -> Void = { _ in }
    var onPublish: (SkillDraft) -> Void = { _ in }
    var onRead: (SkillDraft) -> Void = { _ in }
    @State private var pluginsOpen = false

    var body: some View {
        let data = model.data
        VStack(alignment: .leading, spacing: 0) {
            ForEach(data?.requests ?? []) { request in
                SkillRequestLine(request: request, agents: data?.agents ?? [], busy: model.busy.contains(request.id),
                                 onReview: { onReview(request) },
                                 onApprove: { Task { await model.approve(request) } },
                                 onDismiss: { Task { await model.dismiss(request) } })
                    .padding(.horizontal, gutter).padding(.bottom, CicadaTheme.spacingSM)
            }
            if let message = model.message {
                Label(message, systemImage: "exclamationmark.circle")
                    .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                    .padding(.horizontal, gutter).padding(.bottom, CicadaTheme.spacingSM)
            }
            // An install's progress; an update's shows on its own page.
            ForEach(model.jobs.filter { $0.kind != "update" }) { job in
                HStack(spacing: CicadaTheme.spacingSM) {
                    ProgressView().controlSize(.small)
                    Text(Copy.Skills.jobRunning(job.step ?? job.label))
                        .font(CicadaTheme.metaFont).foregroundStyle(CicadaTheme.textSecondary)
                }
                .padding(.horizontal, gutter).padding(.bottom, CicadaTheme.spacingSM)
            }
            if let drafts = data?.drafts, !drafts.isEmpty {
                SectionLabel(Copy.Skills.fromYourAgents)
                    .padding(.horizontal, gutter).padding(.bottom, CicadaTheme.spacingXS)
                ForEach(drafts) { draft in
                    DraftSkillRow(draft: draft, busy: model.busy.contains(draft.name), onRead: { onRead(draft) },
                                  onPublish: { onPublish(draft) },
                                  onDiscard: { Task { await model.discard(draft.name) } })
                        .padding(.horizontal, gutter - CicadaTheme.spacingSM)
                }
                Color.clear.frame(height: CicadaTheme.spacingMD)
            }
            if let plugins = data?.plugins, !plugins.isEmpty {
                SkillPluginsGroup(plugins: plugins, open: $pluginsOpen)
                    .padding(.horizontal, gutter - CicadaTheme.spacingSM).padding(.bottom, CicadaTheme.spacingMD)
            }
        }
    }
}
