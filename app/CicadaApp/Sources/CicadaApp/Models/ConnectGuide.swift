import Foundation
import CicadaUI

/// The walk through connecting one provider (owner 2026-12-02: "for providers walk the user through maybe with some
/// onboarding assistant type like hoff, with windows and a cursor floating"). Pure: the Connect sheet lists these
/// steps, and the guide's floating cursor points at each step's `targets` in the provider's page, read from the
/// browser's accessibility tree, the first label found winning. The labels are the providers' own, from their help
/// pages as of 2026-12-02 (claude.ai: support.claude.com 11175166; ChatGPT: help.openai.com 12584461; Gemini:
/// support.google.com/gemini 17209137; Muse: seen on muse.ai 2026-12-21). A label that moved only means the cursor waits in the corner: the words still
/// say what to do.
struct ConnectGuideStep: Equatable, Identifiable, Sendable {
    enum Kind: Equatable, Sendable {
        /// Open the provider's page (the address is copied on the same click).
        case open
        /// Something to do on the provider's page.
        case onPage
        /// Type the code their sign-in page shows, here in Cicada.
        case code
    }

    let id: Int
    let kind: Kind
    /// What the step says, in the sheet and in the guide's bubble.
    let text: String
    /// The provider's own labels to point at, most specific first.
    var targets: [String] = []
}

enum ConnectGuide {
    static func steps(for provider: ConnectProvider) -> [ConnectGuideStep] {
        let w = Copy.ConnectApps.Guide.self
        switch provider {
        case .claude:
            return [
                .init(id: 1, kind: .open, text: w.openClaude),
                .init(id: 2, kind: .onPage, text: w.claudeAdd, targets: ["Add custom connector", "Add"]),
                .init(id: 3, kind: .onPage, text: w.claudePaste,
                      targets: ["Remote MCP server URL", "Name", "Continue"]),
                .init(id: 4, kind: .onPage, text: w.claudeSignIn,
                      targets: ["Sign in now", "Use Claude's published identity", "Add", "Connect"]),
                .init(id: 5, kind: .code, text: w.code),
            ]
        case .chatgpt:
            return [
                .init(id: 1, kind: .open, text: w.openChatGPT),
                .init(id: 2, kind: .onPage, text: w.chatGPTAdd, targets: ["Add custom MCP server"]),
                .init(id: 3, kind: .onPage, text: w.chatGPTPaste, targets: ["Server URL", "Name", "OAuth"]),
                .init(id: 4, kind: .onPage, text: w.chatGPTCreate,
                      targets: ["I understand and want to continue", "Create as a plugin"]),
                .init(id: 5, kind: .code, text: w.code),
            ]
        case .gemini:
            return [
                .init(id: 1, kind: .open, text: w.openGemini),
                .init(id: 2, kind: .onPage, text: w.geminiSettings, targets: ["Connected Apps", "Settings"]),
                .init(id: 3, kind: .onPage, text: w.geminiAdd, targets: ["Add a custom app"]),
                .init(id: 4, kind: .onPage, text: w.geminiPaste, targets: ["Next"]),
                .init(id: 5, kind: .code, text: w.code),
            ]
        case .muse:
            return [
                .init(id: 1, kind: .open, text: w.openMuse),
                .init(id: 2, kind: .onPage, text: w.museConnect, targets: ["Connect"]),
                .init(id: 3, kind: .code, text: w.code),
            ]
        case .custom:
            return [
                .init(id: 1, kind: .onPage, text: w.customPaste),
                .init(id: 2, kind: .code, text: w.code),
            ]
        }
    }

    /// The step to show as current: the first not yet done. `opened` is the person's click on Open; `waiting` is a
    /// sign-in that waits for its code (the provider's part is done once one does).
    static func current(for provider: ConnectProvider, opened: Bool, waiting: Bool, pageStep: Int?) -> Int {
        let all = steps(for: provider)
        if waiting, let code = all.first(where: { $0.kind == .code }) { return code.id }
        if let first = all.first, first.kind == .open, !opened { return first.id }
        if let pageStep, all.contains(where: { $0.id == pageStep && $0.kind == .onPage }) { return pageStep }
        return all.first { $0.kind == .onPage }?.id ?? all[0].id
    }
}
