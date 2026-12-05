import Foundation
import CicadaUI

extension Copy {
    static func gsFinished(pages: Int, inLists: SavedInLists? = nil, locale: Locale = .autoupdatingCurrent) -> String {
        let base = "Your memory has \(UsageFormat.count(pages, locale: locale)) pages now"
        // Owner 2026-11-25 (G246): the saved items kept in lists are said once, apart from the rest.
        guard let l = inLists else { return base + "." }
        let lists = l.lists == 1 ? "1 list" : "\(UsageFormat.count(l.lists, locale: locale)) lists"
        return base + ", \(UsageFormat.count(l.items, locale: locale)) saved in \(lists)."
    }

    static let welcomeHomeLabels: [String] = [
        homeHeadline, homeFieldPrompt, homeToday, homeNeedsYou, homeLastRead,
        homeCapturedHelp, homeLoading, homeNothingCapturedToday, homeNothingWaiting, homeNothingNeedsYou,
        homeNothingReadYet, homeNothingChanged, homeShowOnGraph("alpha-project"), homeOpenSleep, homeSaveLink,
        costModelPlan, costModelLocal, costModelKey, engineKeySaved, engineAddKey, engineConnectLead, welcomeWillRead,
        welcomeNotChosen, welcomeProviderLine, welcomePickSaved("ChatGPT plan"), gsBringingIn, gsTitle, gsHide,
        gsDone, gsAgentOn, gsAgentGone, gsFinishInIntegrations, gsChatHistory, gsChatDrop,
        gsReading, gsFinishedNoCount, gsWatchOnSleep, gsOpenGraph, gsTryAgain, gsScheduleQuestion, gsWhenIAsk,
        gsAfterImports, gsNightly, gsNotNow, gsAlsoFound, gsDismiss, gsShowChecklist, gsWhoReads,
        gsWaiting(1_061), gsRunning(read: 1_061, total: 1_061), gsFinished(pages: 1_061, inLists: SavedInLists(items: 40, lists: 2)),
        gsCapped(read: 1_061, left: 1_061), gsKeepReading,
        welcomeHelloNoName, welcomeYourName, welcomeWhoReads, welcomeStarting, welcomeSetUpLater, welcomeClose,
        welcomeRemoveDrop, welcomeHello("Ada"), welcomeEditName, welcomeNameFromMac,
        reminderRemindMe, reminderInThreeHours, reminderTomorrowMorning, reminderInTwoDays, reminderBody,
        reminderDropHere, reminderDismiss, welcomeAskForOne,
        reminderRowLine(requested: "2 hours ago", reminder: "in 21 hours"),
    ]
}
