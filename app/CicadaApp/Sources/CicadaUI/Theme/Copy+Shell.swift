import Foundation

/// The shell's words (DS-1; DESIGN_RULES §5.1). Plain, sentence case, no jargon.
extension Copy {
    public static let pages = "Pages"
    public static let showIconRail = "Collapse sidebar to icons"
    public static let showLabelledSidebar = "Expand sidebar"
    public static let switchToLight = "Switch to light appearance"
    public static let switchToDark = "Switch to dark appearance"
    public static let settingsHelp = "Settings (⌘,)"
    public static let settingsAttentionHelp = "Settings: a connection needs you (⌘,)"
    public static let settingsAttentionLabel = "Settings, a connection needs attention"
    /// Lower-case: it follows a comma or a middle dot ("Sleep · consolidating"). NOT
    /// `consolidating` — `Copy.swift:146` already declares that name ("Consolidating…"), and a
    /// second `static let consolidating` in an extension is a redeclaration error.
    public static let railConsolidating = "reading"

    // The command bar (DR-23) and its one memory-bank selector (DR-24). "Project" is G141's word
    // now, so a bank is a "memory bank" everywhere the shell names it (R-DS19).
    public static let searchYourMemory = "Search your memory"
    public static let memoryBank = "Memory bank"
    public static let memoryBanks = "Memory banks"
    public static let switchMemoryBank = "Switch memory bank"
    /// G183(d) — the switcher's `.help` while the server has not yet answered a switch (DR-41).
    public static func switchingMemoryBank(_ name: String) -> String { "Switching to \(name)…" }
    /// G183(d) — a write or a second switch asked for while a bank switch waits on the server.
    public static let switchingMemory = "Switching memory. Try again in a moment."
    /// G183(d) — the server refused a write made in a bank that is no longer active (`bank_mismatch`); nothing landed.
    public static let memorySwitched = "Memory switched. Try that again"
    public static let noMemoryBanks = "No memory banks yet"
    public static let newMemoryBankItem = "New memory bank…"
    /// The dropdown's pinned add row (app-fixes-1109).
    public static let newMemoryItem = "New memory…"
    public static let saveMemoryBankAsItem = "Save as…"
    public static let renameMemoryBankItem = "Rename…"
    public static let newMemoryBankTitle = "New memory bank"
    public static let newMemoryBankMessage = "Creates a new, empty memory bank."
    public static let saveMemoryBankAsTitle = "Save memory bank as…"
    public static let saveMemoryBankAsMessage = "Copies this memory bank under a new name."
    public static let renameMemoryBankTitle = "Rename memory bank"
    public static func renameMemoryBankMessage(_ name: String) -> String { "Renames \u{201C}\(name)\u{201D} in place." }
    public static let renameMemoryBankFallback = "Renames the memory bank in place."
    public static let memoryBankName = "Memory bank name"
    public static let helpForThisPage = "Help for this page"

    // Settings as a panel inside the app (DR-33, R-DS21).
    public static let settingsMenuItem = "Settings…"
    public static let closeSettings = "Close settings"
    public static let closeSettingsHelp = "Close (Esc)"
    public static let pressEscToClose = "Press Esc to close"
}
