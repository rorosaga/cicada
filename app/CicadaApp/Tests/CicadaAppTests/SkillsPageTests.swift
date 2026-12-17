import AppKit
import SwiftUI
import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// The Skills page (owner 2026-10-15): the wire decodes leniently, the model sends the person's clicks and follows a
/// job, and no Swift file writes into an
/// agent's skill folder (the backend's `skill_store` is the one writer).
@MainActor
final class SkillsPageTests: XCTestCase {
    static let payload = """
    {"agents": [{"id": "claude-code", "label": "Claude Code", "folder": "~/.claude/skills"},
                {"id": "codex", "label": "Codex", "folder": "~/.codex/skills"}],
     "installed": [{"name": "macos-harness", "title": "Control your Mac", "description": "Use apps.",
                    "source": {"kind": "github", "label": "browser-use/macos-harness",
                               "url": "https://github.com/browser-use/macos-harness", "via": null},
                    "version": {"label": "v0.2.1", "tool": "0.2.1", "text": "0.1.2"},
                    "update": {"state": "available", "latest": "v0.3.0", "linkLabel": "Release notes",
                               "link": "https://example.com/r", "changes": [{"title": "v0.3.0", "date": "2026-10-20",
                                                                            "detail": "Faster reads.", "url": ""}]},
                    "agents": [{"id": "claude-code", "label": "Claude Code", "state": "on", "canToggle": true},
                               {"id": "codex", "label": "Codex", "state": "through", "canToggle": false,
                                "note": "Has it through the shared skills folder."}],
                    "tool": {"command": "macos-harness", "package": "macos-harness", "installed": true,
                             "version": "0.2.1", "from": "browser-use/macos-harness", "text": "older", "uv": true},
                    "permissions": {"app": "Terminal", "ready": false, "items": [], "line": "macOS has not given x."},
                    "catalogId": "macos-harness", "futureField": 3,
                    "details": {"folders": [{"path": "~/.claude/skills/macos-harness", "linked": false, "byCicada": true}],
                                "commit": null, "ref": null, "path": null, "installedAt": null, "licence": null}}],
     "suggested": [{"id": "watch", "kind": "skill", "title": "Watch a video", "summary": "Watches.", "method": "copy"}],
     "drafts": [{"name": "release-notes", "description": "Writes notes.", "author": "codex", "authorLabel": "Codex",
                 "reason": "Every Friday.", "created": "x", "updated": "x", "revision": 1, "state": "held",
                 "text": "---\\nname: release-notes\\n---\\n"}],
     "noticed": [], "requests": [{"id": "r1", "action": "on", "name": "macos-harness", "source": null,
                                  "agents": ["codex"], "reason": "Codex too.", "author": "cursor", "session": null,
                                  "at": "2026-10-15T00:00:00+00:00"}],
     "checkedAt": "2026-10-15T00:00:00+00:00", "uv": {"present": true, "installUrl": "https://x", "installCommand": "c"},
     "jobs": [], "reviewedAt": "2026-09-23"}
    """

    func testThePageDecodesWithAFieldItDoesNotKnow() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.payload.utf8))
        let skill = try XCTUnwrap(page.installed.first)
        XCTAssertEqual(skill.tool?.text, "older")
        XCTAssertEqual(skill.update.changes?.first?.detail, "Faster reads.")
        XCTAssertEqual(skill.agents.map(\.isOn), [true, true])
        XCTAssertFalse(skill.agents[1].canToggle)
        XCTAssertEqual(page.drafts.first?.authorLabel, "Codex")
        XCTAssertEqual(SkillRequestWords.line(page.requests[0], agents: page.agents),
                       "Cursor wants to give macos-harness to Codex")   // ruling 106: the agent by name
    }

    func testABrokenSectionNeverBlanksThePage() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self,
                                            from: Data(#"{"installed": "not a list", "agents": []}"#.utf8))
        XCTAssertEqual(page.installed, [])
    }

    func testAToggleSendsTheOppositeOfWhatIsShownAndAJobIsFollowedToTheEnd() async throws {
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.payload.utf8))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        await model.load()
        let skill = try XCTUnwrap(model.data?.installed.first)
        await model.toggle(skill, agent: skill.agents[0])
        XCTAssertEqual(api.toggles.first?.on, false)
        api.jobStates = ["running", "failed"]
        await model.update("macos-harness")
        XCTAssertEqual(model.message, "uv couldn't install it.")
        XCTAssertTrue(model.jobs.isEmpty)
        XCTAssertEqual(model.updatesAvailable.map(\.name), ["macos-harness"])
    }

    /// The agents' summary (the marks' accessibility label) reads "Claude Code, Codex +1"; a through-agent says
    /// "through Claude Code".
    func testTheAgentsCellSummarisesAndNamesTheFolderAnAgentReadsThrough() {
        let agents = [SkillAgentState(id: "claude-code", label: "Claude Code", state: "on"),
                      SkillAgentState(id: "codex", label: "Codex", state: "on"),
                      SkillAgentState(id: "cursor", label: "Cursor", state: "through", canToggle: false,
                                      note: "Has it through Claude Code's folder."),
                      SkillAgentState(id: "hermes", label: "Hermes", state: "off")]
        XCTAssertEqual(SkillAgentWords.summary(agents), "Claude Code, Codex +1")
        XCTAssertEqual(SkillAgentWords.summary([agents[3]]), "None")
        XCTAssertEqual(SkillAgentWords.through(agents[2]), "through Claude Code")
        XCTAssertNil(SkillAgentWords.through(agents[0]))
        XCTAssertEqual(Copy.Skills.changesTitle(from: "v0.1.13", to: "v0.2.0"), "v0.1.13 → v0.2.0")
    }

    /// G201 slice (a): plugins decode as their own read-only group, every skill carries its kind as a word, the weight
    /// line says what each agent loads as an estimate, and a flip sends the row's key.
    static let pluginPayload = """
    {"agents": [], "installed": [{"name": "notes-helper", "title": "notes-helper", "kind": "generic",
                                  "kindBy": "person", "kindKey": "installed:notes-helper"}],
     "drafts": [{"name": "standup", "description": "d", "authorLabel": "Codex", "text": "",
                 "kind": "about-you", "kindBy": "cicada", "kindKey": "draft:standup"}],
     "noticed": [{"id": "retry-loop", "name": "Retry loop", "description": "d", "state": "held", "conversations": 1}],
     "plugins": [{"id": "alpha-kit@market-a", "name": "alpha-kit", "marketplace": "market-a", "version": "1.2.0",
                  "scope": "user", "enabled": true, "canToggle": false, "note": "n", "futureField": 1,
                  "skills": [{"name": "plan-it", "description": "Plan.", "userOnly": false, "kind": "generic",
                              "kindBy": "cicada", "kindKey": "plugin:alpha-kit@market-a/plan-it"},
                             {"name": "ship-it", "description": "Ship.", "userOnly": true, "kind": "generic",
                              "kindBy": "cicada", "kindKey": "plugin:alpha-kit@market-a/ship-it"}]},
                 {"id": "beta-lsp@market-b", "name": "beta-lsp", "marketplace": "market-b", "version": "",
                  "scope": "project", "enabled": null, "canToggle": false, "skills": []}],
     "weight": {"agents": [{"id": "claude-code", "label": "Claude Code", "skills": 3, "fromPlugins": 2,
                            "userOnly": 1, "descriptionTokens": 1234},
                           {"id": "codex", "label": "Codex", "skills": 0, "fromPlugins": 0, "userOnly": 0,
                            "descriptionTokens": 0}],
                "basis": "An estimate.", "estimate": true}}
    """

    func testPluginsDecodeAsTheirOwnGroupWithKindsAndWeight() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.pluginPayload.utf8))
        XCTAssertEqual(page.plugins.map(\.id), ["alpha-kit@market-a", "beta-lsp@market-b"])
        let alpha = page.plugins[0]
        XCTAssertFalse(alpha.canToggle)
        XCTAssertEqual(alpha.skills.map(\.userOnly), [false, true])
        XCTAssertEqual(SkillPluginWords.state(alpha), "On")
        XCTAssertEqual(SkillPluginWords.state(page.plugins[1]), "Per project")
        XCTAssertEqual(SkillPluginWords.meta(alpha), "v1.2.0 · market-a")
        XCTAssertEqual(SkillPluginWords.meta(page.plugins[1]), "market-b")
        XCTAssertEqual(page.installed[0].kind, SkillKind(kind: "generic", by: "person", key: "installed:notes-helper"))
        XCTAssertEqual(page.drafts[0].kind.kind, "about-you")
        // A noticed skill from an older backend has no kind: it reads "Not sure", never a guess.
        XCTAssertEqual(SkillPluginWords.kind(page.noticed[0].kind.kind), "Not sure")
        XCTAssertEqual(["about-you", "generic", "unknown"].map(SkillPluginWords.kind), ["About you", "Generic", "Not sure"])
        let line = try XCTUnwrap(SkillPluginWords.weight(page.weight))
        XCTAssertTrue(line.hasPrefix("Loaded every session: Claude Code 3 skills, about "), line)
        XCTAssertFalse(line.contains("Codex"), "an agent that loads nothing is left out")
        XCTAssertNil(SkillPluginWords.weight(SkillsWeight()))
    }

    func testAnOlderBackendWithoutPluginsStillDecodes() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.payload.utf8))
        XCTAssertEqual(page.plugins, [])
        XCTAssertEqual(page.weight, SkillsWeight())
        XCTAssertEqual(page.installed.first?.kind.kind, "unknown")
    }

    func testAKindFlipSendsTheRowsKeyAndNothingWhenUnchanged() async throws {
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.pluginPayload.utf8))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        await model.load()
        let skill = try XCTUnwrap(model.data?.plugins.first?.skills.first)
        await model.setKind(skill.kind, to: "generic")
        XCTAssertTrue(api.kinds.isEmpty, "choosing what it already is sends nothing")
        await model.setKind(skill.kind, to: "about-you")
        XCTAssertEqual(api.kinds.first?.key, "plugin:alpha-kit@market-a/plan-it")
        XCTAssertEqual(api.kinds.first?.kind, "about-you")
    }

    // MARK: Managing skills (owner 2026-12-01)

    static let managePayload = """
    {"agents": [{"id": "claude-code", "label": "Claude Code"}, {"id": "codex", "label": "Codex"}],
     "installed": [
       {"name": "browser-harness", "title": "browser-harness", "description": "Drive a browser.",
        "pageId": "browser-harness",
        "usage": {"lastUsedAt": "2026-11-30T10:00:00+00:00", "inUse": true}, "status": "current",
        "version": {"label": "v0.1.15"},
        "agents": [{"id": "claude-code", "label": "Claude Code", "state": "on", "canToggle": true},
                   {"id": "codex", "label": "Codex", "state": "on", "canToggle": true}],
        "details": {"folders": [{"path": "~/.nowhere-for-tests/browser-harness", "linked": false}],
                    "excerpt": "Drive a browser."}},
       {"name": "alpha-reviewer", "title": "alpha-reviewer", "description": "Reviews alpha.",
        "usage": {"lastUsedAt": null, "inUse": false}, "status": "local",
        "agents": [{"id": "claude-code", "label": "Claude Code", "state": "off", "canToggle": true},
                   {"id": "codex", "label": "Codex", "state": "on", "canToggle": true}]}],
     "archived": [{"id": "2026-12-01/old-skill-abc123", "name": "old-skill", "description": "Old.",
                   "archivedAt": "2026-12-01T09:00:00+00:00", "folders": ["~/.codex/skills/old-skill"],
                   "pageId": "old-skill"}],
     "suggested": [{"id": "a", "title": "A", "method": "manual"}, {"id": "b", "title": "B", "method": "own"},
                   {"id": "c", "title": "C", "method": "copy"}, {"id": "d", "title": "D", "method": "tool"},
                   {"id": "e", "title": "E", "method": "copy"}, {"id": "f", "title": "F", "method": "copy"},
                   {"id": "g", "title": "G", "method": "copy"}]}
    """

    func testUsageSplitsTheListAndArchivedDecodes() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        XCTAssertEqual(page.installed.filter(\.usage.inUse).map(\.name), ["browser-harness"])
        XCTAssertEqual(page.installed.filter { !$0.usage.inUse }.map(\.name), ["alpha-reviewer"])
        // Owner 2026-12-14: the backend names each skill's page; an older backend names none.
        XCTAssertEqual(page.installed.map(\.pageId), ["browser-harness", ""])
        XCTAssertEqual(page.archived.first?.pageId, "old-skill")
        XCTAssertEqual(page.archived.first?.id, "2026-12-01/old-skill-abc123")
        XCTAssertEqual(page.archived.first?.folders, ["~/.codex/skills/old-skill"])
        // An older backend sends no usage: everything reads as not used lately, nothing breaks.
        let old = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.payload.utf8))
        XCTAssertEqual(old.installed.first?.usage, SkillUsage())
        XCTAssertEqual(old.archived, [])
    }

    func testTheDetailSaysVersionAndLastUseInWordsAndNoFolderThatIsNotHere() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        let skill = page.installed[0]
        let today = try XCTUnwrap(ISODay("2026-12-01"))
        XCTAssertEqual(SkillDetailWords.facts(skill, today: today), ["v0.1.15", "Last used yesterday"])
        XCTAssertEqual(SkillDetailWords.facts(page.installed[1], today: today), [])
        XCTAssertNil(SkillDetailWords.localFolder(skill), "a folder that isn't on this Mac offers no Show in Finder")
    }

    func testArchiveRestoreAndTheWholeTextGoThroughTheAPI() async throws {
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        await model.load()
        await model.loadText("browser-harness")
        XCTAssertEqual(model.texts["browser-harness"], "# browser-harness\n\n- step")
        await model.archive("alpha-reviewer")
        XCTAssertEqual(api.archivedNames, ["alpha-reviewer"])
        await model.restore(try XCTUnwrap(model.data?.archived.first))
        XCTAssertEqual(api.restoredIds, ["2026-12-01/old-skill-abc123"])
    }

    func testAnUpdateThatFinishesSaysUpdated() async throws {
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        await model.load()
        api.jobStates = ["running", "done"]
        await model.update("browser-harness")
        XCTAssertTrue(model.updated.contains("browser-harness"))
        XCTAssertNil(model.message)
        XCTAssertFalse(model.updating("browser-harness"))
    }

    /// Owner 2026-12-14: skills are pages like any other type. The backend writes a page for each skill; the app only
    /// asks — when the Skills tab opens and after each action — and tells the graph to reload when pages were written.
    func testEachActionAsksForSkillPagesAndAWriteReloadsTheGraph() async throws {
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        var reloads = 0
        model.onPagesWritten = { reloads += 1 }
        await model.archive("alpha-reviewer")
        XCTAssertEqual(api.pageSyncs, 1)
        XCTAssertEqual(reloads, 0, "no page written: the graph is left alone")
        api.pagesWritten = 3
        await model.restore(try XCTUnwrap(model.data?.archived.first))
        XCTAssertEqual(api.pageSyncs, 2)
        XCTAssertEqual(reloads, 1)
    }

    func testSuggestionsAreShortAndOneClickFirst() throws {
        let page = try JSONDecoder().decode(SkillsPageData.self, from: Data(Self.managePayload.utf8))
        XCTAssertEqual(SkillSuggestions.curated(page.suggested).map(\.id), ["c", "d", "e", "f", "g"])
    }

    func testASkillReadsWithoutItsFrontmatter() {
        XCTAssertEqual(SkillMarkdown.body("---\nname: x\ndescription: y\n---\n\n# Steps\n- one"), "# Steps\n- one")
        XCTAssertEqual(SkillMarkdown.body("# No frontmatter"), "# No frontmatter")
    }

    /// A skill's page section (owner 2026-12-14): the providers it is available for, its actions and its instructions,
    /// above the Skills tab's strip — light and dark, offscreen on synthetic data. Env-gated:
    /// `CICADA_SKILLS_SNAPSHOTS=<dir>`.
    func testWriteTheSkillPageRender() async throws {
        guard let dir = ProcessInfo.processInfo.environment["CICADA_SKILLS_SNAPSHOTS"], !dir.isEmpty else {
            throw XCTSkip("set CICADA_SKILLS_SNAPSHOTS=<dir> to write the review render")
        }
        try FileManager.default.createDirectory(atPath: dir, withIntermediateDirectories: true)
        defer { CicadaTheme.mode = .dark; CicadaTheme.uiScale = 1 }
        CicadaTheme.uiScale = 1
        var merged = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(Self.managePayload.utf8)) as? [String: Any])
        let first = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(Self.payload.utf8)) as? [String: Any])
        let plugins = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(Self.pluginPayload.utf8)) as? [String: Any])
        var installed = try XCTUnwrap(merged["installed"] as? [[String: Any]])
        var harness = try XCTUnwrap((first["installed"] as? [[String: Any]])?.first)
        harness["usage"] = ["lastUsedAt": "2026-11-29T10:00:00+00:00", "inUse": true]
        installed.insert(harness, at: 1)
        merged["installed"] = installed
        merged["plugins"] = plugins["plugins"]
        merged["drafts"] = first["drafts"]
        let api = FakeSkillsAPI()
        api.page = try JSONDecoder().decode(SkillsPageData.self, from: JSONSerialization.data(withJSONObject: merged))
        let model = SkillsPageModel(api: api, pollInterval: .milliseconds(1))
        await model.load()
        await model.loadText("browser-harness")
        for name in ["page"] {
            for mode in [AppColorScheme.light, .dark] {
                CicadaTheme.mode = mode
                let view = ScrollView {
                    VStack(alignment: .leading, spacing: CicadaTheme.spacingLG) {
                        SkillsTabStrip(model: model)
                        SkillPageSection(pageId: "browser-harness", part: .manage, model: model)
                        SkillPageSection(pageId: "browser-harness", part: .instructions, model: model)
                    }
                    .padding(CicadaTheme.spacingXL)
                    .frame(maxWidth: CicadaTheme.scaled(760), alignment: .leading)
                }
                .background(CicadaTheme.bgBase)
                .environment(\.colorScheme, mode == .dark ? .dark : .light)
                let host = NSHostingView(rootView: view)
                host.frame = NSRect(x: 0, y: 0, width: 900, height: 640)
                let window = NSWindow(contentRect: host.frame.offsetBy(dx: -20_000, dy: -20_000),
                                      styleMask: [.borderless], backing: .buffered, defer: false)
                window.appearance = NSAppearance(named: mode == .dark ? .darkAqua : .aqua)
                window.contentView = host
                window.orderFrontRegardless()
                defer { window.orderOut(nil) }
                host.layoutSubtreeIfNeeded()
                RunLoop.main.run(until: Date().addingTimeInterval(0.4))
                host.layoutSubtreeIfNeeded()
                let rep = try XCTUnwrap(host.bitmapImageRepForCachingDisplay(in: host.bounds))
                host.cacheDisplay(in: host.bounds, to: rep)
                let png = try XCTUnwrap(rep.representation(using: .png, properties: [:]))
                try png.write(to: URL(fileURLWithPath: dir)
                    .appendingPathComponent("skills-\(name)-\(mode == .dark ? "dark" : "light").png"))
            }
        }
    }

    /// The backend's `skill_store` writes every skill folder; the app names none (it used to, R-O26).
    func testNoSwiftFileNamesAnAgentsSkillFolder() throws {
        let offenders = try ThemeTokenTests.swiftSources().filter { file in
            let code = try String(contentsOf: file, encoding: .utf8)
                .components(separatedBy: .newlines)
                .filter { !$0.trimmingCharacters(in: .whitespaces).hasPrefix("//") }
                .joined(separator: "\n")
            return code.contains(".claude/skills") || code.contains(".agents/skills")
        }.map(\.lastPathComponent)
        XCTAssertEqual(offenders, [])
    }
}

private final class FakeSkillsAPI: SkillsAPI, @unchecked Sendable {
    var page = SkillsPageData()
    var toggles: [(name: String, agent: String, on: Bool)] = []
    var jobStates: [String] = []
    var kinds: [(key: String, kind: String?)] = []

    func skillsPage() async throws -> SkillsPageData { page }
    func checkSkillUpdates(auto: Bool) async throws {}
    func previewSkill(source: String, choose: String?) async throws -> SkillPreview { SkillPreview() }
    func installSkill(planId: String?, suggestion: String?, agents: [String], requestId: String?) async throws
        -> SkillJob? { nil }
    func updateSkill(_ name: String, requestId: String?) async throws -> SkillJob? {
        SkillJob(id: "j1", kind: "update", label: name, state: "running")
    }
    func updateAllSkills() async throws -> SkillJob? { nil }
    func setSkill(_ name: String, agent: String, on: Bool, requestId: String?) async throws {
        toggles.append((name, agent, on))
    }
    func refreshSkill(_ name: String, requestId: String?) async throws {}
    func removeSkill(_ name: String) async throws {}
    func publishDraft(_ name: String, agents: [String]) async throws {}
    func discardDraft(_ name: String) async throws {}
    func dismissSkillRequest(_ id: String) async throws {}
    func skillJob(_ id: String) async throws -> SkillJob {
        let state = jobStates.isEmpty ? "done" : jobStates.removeFirst()
        return SkillJob(id: id, kind: "update", label: "x", state: state,
                        message: state == "failed" ? "uv couldn't install it." : nil)
    }
    func setSkillKind(key: String, kind: String?) async throws { kinds.append((key, kind)) }
    var archivedNames: [String] = []
    var restoredIds: [String] = []
    func skillText(_ name: String) async throws -> String { "# \(name)\n\n- step" }
    func archiveSkill(_ name: String) async throws { archivedNames.append(name) }
    func restoreSkill(id: String) async throws { restoredIds.append(id) }
    var pageSyncs = 0
    var pagesWritten = 0
    func syncSkillPages() async throws -> Int { pageSyncs += 1; return pagesWritten }
}
