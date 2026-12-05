import XCTest
@testable import CicadaApp

/// The taste ladder on the notch panel (owner yes, 2026-12-05): Feels, Feels like and Ingredients rows, shown on a
/// design save or once The design is tapped, chosen by code; the answer carries them only when picked.
final class SaveWhyTasteTests: XCTestCase {
    private func item(_ url: String = "https://posters.example/night") -> FreshBookmark {
        FreshBookmark(url: url, title: "Night poster", origin: "chrome-bookmark", channel: "chrome-bookmarks")
    }

    private let taste = SavedWhyOptions.Taste(
        feels: [.init(label: "Calm", uses: 3), .init(label: "Uncomfortable", uses: 1, sites: ["posters.example"])],
        feelsLike: [.init(label: "An old zine", uses: 2)],
        ingredients: [.init(label: "Grain", uses: 4), .init(label: "Flash lighting", uses: 2, sites: ["posters.example"])],
        designSites: ["prints.example"])

    func testATapOnTheDesignShowsTheRowsAndTheAnswerCarriesThePicks() {
        var state = SaveWhyPanelState(item: item(), order: SavedWhyOptions.basic.order)
        XCTAssertFalse(state.showsTaste)
        _ = state.send(.tapReason("design"))
        XCTAssertTrue(state.showsTaste)
        _ = state.send(.tapTaste(.feels, "Uncomfortable"))
        _ = state.send(.tapTaste(.ingredients, "Flash lighting"))
        _ = state.send(.tapTaste(.feels, "Uncomfortable"))   // a second tap takes it back
        let answer = state.selection
        XCTAssertEqual(answer.feels, [])
        XCTAssertEqual(answer.ingredients, ["Flash lighting"])
        XCTAssertNil(answer.stance)
        XCTAssertEqual(answer.body["ingredients"] as? [String], ["Flash lighting"])
        XCTAssertNil(answer.body["feels"])
        XCTAssertNil(answer.body["stance"])
    }

    func testAChipAloneIsAnAnswerAndARowHoldsFiveAtMost() {
        var state = SaveWhyPanelState(item: item(), order: SavedWhyOptions.basic.order)
        state.markDesignSave()
        XCTAssertTrue(state.showsTaste)
        XCTAssertTrue(state.selection.reasons.isEmpty)   // never ticked for him
        for n in 0..<7 { _ = state.send(.tapTaste(.feelsLike, "Ref \(n)")) }
        XCTAssertEqual(state.selection.feelsLike.count, SaveWhyTaste.maxPicks)
        XCTAssertFalse(state.selection.isEmpty)
        XCTAssertEqual(state.send(.submit), [.post(state.selection), .close])
    }

    func testAnEditKeepsItsTasteAndItsRejectAndOnlyATasteChangeIsAnEdit() {
        let saved = SavedWhyAnswer(reasons: ["design"], stance: "reject", feels: ["Tense"])
        var state = SaveWhyPanelState(editing: item(), answer: saved, at: "2026-12-05T10:00:00+00:00",
                                      order: SavedWhyOptions.basic.order)
        XCTAssertTrue(state.isSelected(taste: .feels, "Tense"))
        XCTAssertEqual(state.send(.escape), [.close])   // unchanged: nothing written
        var again = SaveWhyPanelState(editing: item(), answer: saved, at: "2026-12-05T10:00:00+00:00",
                                      order: SavedWhyOptions.basic.order)
        _ = again.send(.tapTaste(.feels, "Calm"))
        guard case .edit(let edited, _) = again.send(.submit).first else { return XCTFail("expected an edit") }
        XCTAssertEqual(edited.feels, ["Tense", "Calm"])
        XCTAssertEqual(edited.stance, "reject")
    }

    func testADesignSaveIsAPictureADesignSiteOrHisOwnDesignSite() {
        XCTAssertTrue(SaveWhyTaste.isDesignSave(url: "https://cdn.example/a/poster.JPG", taste: nil))
        XCTAssertTrue(SaveWhyTaste.isDesignSave(url: "https://dribbble.com/shots/1", taste: nil))
        XCTAssertTrue(SaveWhyTaste.isDesignSave(url: "https://www.prints.example/x", taste: taste))
        XCTAssertFalse(SaveWhyTaste.isDesignSave(url: "https://news.example/story", taste: taste))
    }

    func testChipsLeadWithHisPicksThenThisSiteAndFitTheNotch() {
        XCTAssertEqual(SaveWhyTaste.chips(.ingredients, taste: taste, url: "https://posters.example/a", picked: []),
                       ["Flash lighting", "Grain"])
        XCTAssertEqual(SaveWhyTaste.chips(.feels, taste: taste, url: "https://other.example/a", picked: ["Wry"]),
                       ["Wry", "Calm", "Uncomfortable"])
        XCTAssertEqual(SaveWhyTaste.chips(.feelsLike, taste: .init(), url: nil, picked: []), [])
    }

    func testOptionsAndAnHeldAnswerFromBeforeStillDecode() throws {
        let old = try JSONDecoder().decode(SavedWhyOptions.self, from: Data(#"{"reasons":[],"maxText":500}"#.utf8))
        XCTAssertNil(old.taste)
        let new = try JSONDecoder().decode(SavedWhyOptions.self, from: Data(
            #"{"reasons":[],"taste":{"feels":[{"label":"Calm","uses":2}],"designSites":["a.example"]}}"#.utf8))
        XCTAssertEqual(new.taste?.feels.first?.label, "Calm")
        XCTAssertEqual(new.taste?.designSites, ["a.example"])
        let held = try JSONDecoder().decode(SavedWhyAnswer.self, from: Data(#"{"reasons":["design"],"text":"hi"}"#.utf8))
        XCTAssertEqual(held, SavedWhyAnswer(reasons: ["design"], text: "hi"))
        let round = try JSONDecoder().decode(SavedWhyAnswer.self, from: JSONEncoder().encode(
            SavedWhyAnswer(reasons: [], stance: "reject", ingredients: ["Grain"])))
        XCTAssertTrue(round.isReject)
        XCTAssertEqual(round.ingredients, ["Grain"])
    }
}
