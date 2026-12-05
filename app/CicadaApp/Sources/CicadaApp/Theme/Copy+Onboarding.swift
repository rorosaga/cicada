import Foundation
import CicadaUI

extension Copy {
    static func importWait(_ vendor: ChatVendor) -> String {
        switch vendor {
        case .claude: "Ready in minutes to hours"
        case .chatgpt: "Can take up to 7 days"
        case .gemini: "Through Google Takeout"
        }
    }

    static func savedListsItem(_ item: SavedListItem) -> String {
        switch item {
        case .youtubeWatchLater: "YouTube Watch later"
        case .youtubeHistory: "YouTube history"
        case .x: "X Bookmarks"
        case .instagram: "Instagram Saved"
        case .linkedin: "LinkedIn Saved posts"
        }
    }

    /// Buttons, titles and one-line captions — ≤ 60 characters (CopyConstantsTests).
    static var onboardingLabels: [String] {
        [importReading(9, of: 17, noun: "conversations"), importBrowsers, importCalendar, importCalendarAndContacts,
         importNotesAndFiles, importVoice, importNotes, importWispr, importTickToBringIn, importCalendarMeta,
         importCalendarIdle, importNotesMeta, importNotesIdle, importWisprMeta, importWisprMetaDictation,
         importContactsMeta, importContactsIdle, importTabGroupsMeta, importTabGroupsIdle, importTitle, importTickHelp, importUntickHelp, importDropLead, importDropDetail, importSeeHow,
         seeHowTitle, seeHowReplay, seeHowDone, seeHowClaudePath,
         seeHowChatGPTPath, seeHowGeminiPath, seeHowOpenPage("ChatGPT"), seeHowSteps(11), seeHowStepOf(11, 11),
         seeHowWhere(host: "takeout.google.com", path: seeHowGeminiPath), onboardingContinue, onboardingBack,
         onboardingOpenCicada, onboardingStepOf(6, of: 6), onboardingComingIn(4), welcomeTryTheDemo, readyTitle, onboardingSkip, intelTitle,
         intelSubline, intelUsing("Claude plan"), intelRuns("Claude Code"), intelUseKey, intelUsePlan, intelMoreKeys, intelMoreKeysWhere, intelNothing, agentsTitle, agentsSubline,
         agentsConnect, agentsRun, agentsShowCommands, agentsDone, agentsNoneFound, agentsAnother, agentsPersonal,
         agentsPersonalNames, sourcesSubline, sourcesDropFile, sourcesHowToExport, sourcesOn,
         sourcesComingIn, sourcesNeedsYou, sourcesOff, sourcesNeedsAccess, doneLead, doneScheduled("tonight at 3:00"), doneImportsNow,
         doneReadNow, gsCoveredInSetup(1), gsCoveredInSetup(4), agentsOther, agentsTryLead,
         agentsTryPrompt, agentsTryAsk("Claude Code"), agentsTryAsk(nil), agentsTryCopyHelp,
         agentsFirstCall("Claude Code"), sourcesMore, doneTitle, doneAlready, doneReading, doneEmpty, doneUntitled, doneMore(9),
         donePage, doneWaiting]
            + Copy.Permission.labels
            + ChatVendor.allCases.map(importWait)
    }
}
