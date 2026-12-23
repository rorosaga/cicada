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

    /// Buttons, titles and one-line captions — ≤ 60 characters (CopyConstantsTests).
    static var onboardingLabels: [String] {
        [importReading(9, of: 17, noun: "conversations"), importSeeHow, seeHowTitle, seeHowReplay, seeHowDone,
         seeHowClaudePath, seeHowChatGPTPath, seeHowGeminiPath, seeHowOpenPage("ChatGPT"), seeHowSteps(11),
         seeHowStepOf(11, 11), seeHowWhere(host: "takeout.google.com", path: seeHowGeminiPath),
         onboardingContinue, onboardingBack, onboardingOpenCicada, onboardingStepOf(6, of: 6),
         onboardingComingIn(4), welcomeTryTheDemo, intelUsing("Claude plan"), intelRuns("Claude Code"),
         intelUseKey, intelUsePlan, intelMoreKeys, intelMoreKeysWhere, intelNothing, agentsTitle, agentsConnect,
         agentsDone, agentsAnother, gsCoveredInSetup(1), gsCoveredInSetup(4)]
            + Copy.Permission.labels
            + ChatVendor.allCases.map(importWait)
    }
}
