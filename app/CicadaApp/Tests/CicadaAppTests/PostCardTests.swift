import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G249 (owner 2026-11-30) — a saved post drawn as a post: one table of what differs by site, the card's words decided
/// with no view in it, and a placeholder link never offered as a post's address. Fixtures are synthetic.
final class PostCardTests: XCTestCase {
    private let us = Locale(identifier: "en_US")
    private let december = ISO8601DateFormatter().date(from: "2026-12-01T12:00:00Z")!
    func testEverySiteIsOneRowOfOneTable() {
        XCTAssertEqual(PostPlatform.of("linkedin").openTitle, "Open on LinkedIn")
        XCTAssertTrue(PostPlatform.of("linkedin").walled)
        XCTAssertEqual(PostPlatform.of("x").headerTitle, "X post")
        XCTAssertEqual(PostPlatform.of("twitter").key, "x")
        XCTAssertEqual(PostPlatform.of("pinterest").headerTitle, "Pin on Pinterest")
        XCTAssertEqual(PostPlatform.of("github").headerTitle, "Repository on GitHub")
        XCTAssertEqual(PostPlatform.of("youtube.com").openTitle, "Watch on YouTube", "a host key reads as its site")
        XCTAssertEqual(PostPlatform.of("www.youtube.com").name, "YouTube")
        let web = PostPlatform.of("example.org")
        XCTAssertEqual(web.openTitle, "Open page")
        XCTAssertEqual(web.headerTitle, Copy.PostCard.savedPage)
        XCTAssertFalse(web.walled)
    }

    func testASavedPictureIsThePictureWithNoSiteAndNoLink() {
        let picture = PostPlatform.of("picture")
        XCTAssertTrue(picture.isPicture)
        XCTAssertEqual(picture.headerTitle, Copy.PostCard.savedPicture)
        XCTAssertFalse(PostPlatform.of("pinterest").isPicture)
        XCTAssertNil(PostCardText.openURL(EpisodePost(platform: "picture", text: "words read from it")))
        XCTAssertTrue(StoredPreviewPath.loads("/capture/pictures/ep_2026-12-01_003"), "its picture loads from the API")
        XCTAssertFalse(StoredPreviewPath.loads("/capture/pictures/../../secrets"))
    }

    func testAPlaceholderIsNeverOpened() {
        let held = EpisodePost(platform: "linkedin", url: nil, placeholder: true, text: "words")
        XCTAssertNil(PostCardText.openURL(held))
        let real = EpisodePost(platform: "x", url: "https://x.com/example_dev/status/1", text: "words")
        XCTAssertEqual(PostCardText.openURL(real)?.host(), "x.com")
        XCTAssertNil(PostCardText.openURL(EpisodePost(url: "javascript:alert(1)")), "only http(s)")
    }

    func testLongWordsFold() {
        XCTAssertFalse(PostCardText.folds("one\ntwo"))
        XCTAssertTrue(PostCardText.folds(Array(repeating: "line", count: 12).joined(separator: "\n")))
        XCTAssertTrue(PostCardText.folds(String(repeating: "a", count: 700)))
    }

    func testTheFooterIsTheSavesOwnFacts() {
        let post = EpisodePost(folder: "Saved Items", saved: "2026-11-30")
        XCTAssertEqual(PostCardText.footer(post, now: december, locale: us), "Saved Nov 30th · Saved Items")
        XCTAssertEqual(PostCardText.footer(EpisodePost()), "")
    }

    func testTheAvatarLetterSkipsAnAt() {
        XCTAssertEqual(PostCardText.initial(EpisodePost(author: "@example_dev"), platform: .of("x")), "E")
        XCTAssertEqual(PostCardText.initial(EpisodePost(), platform: .of("linkedin")), "L")
    }

    func testUnsavedReadsAsADay() {
        XCTAssertNil(PostCardText.unsaved(nil))
        XCTAssertNil(PostCardText.unsaved(""))
        XCTAssertEqual(PostCardText.unsaved("2026-11-30T16:08:07Z", now: december, locale: us), "Unsaved Nov 30th")
        XCTAssertEqual(PostCardText.unsaved("not a date"), Copy.PostCard.unsaved)
    }

    func testTheWireDecodesAndToleratesWhatItDoesNotKnow() throws {
        let json = """
        {"episode":"ep_2026-11-30_001","text":"x","post":{"platform":"linkedin","url":null,"placeholder":true,
         "author":null,"context":["Grace Sample likes this"],"text":"Words.\\n\\nMore.","reason":"for the demo",
         "folder":"Saved Items","saved":"2026-11-30","preview":null,"futureField":3},
         "unsavedAt":"2026-11-30T16:08:07Z"}
        """
        let doc = try JSONDecoder().decode(EpisodeText.self, from: Data(json.utf8))
        let post = try XCTUnwrap(doc.post)
        XCTAssertTrue(post.placeholder)
        XCTAssertNil(post.author)
        XCTAssertEqual(post.context, ["Grace Sample likes this"])
        XCTAssertEqual(post.text, "Words.\n\nMore.")
        XCTAssertEqual(post.reason, "for the demo")
        XCTAssertEqual(doc.unsavedAt, "2026-11-30T16:08:07Z")
        let old = try JSONDecoder().decode(EpisodeText.self, from: Data(#"{"episode":"e","text":"x"}"#.utf8))
        XCTAssertNil(old.post, "an older backend's document is drawn as text")
    }

    func testAPictureKeptOutOfTheLooksSaysSoInAPlainSentence() throws {
        let json = #"{"episode":"e","text":"x","post":{"platform":"picture","look":{"state":"out","why":"chat","message":"This looks like a chat, so it stays out of your Looks."}}}"#
        let post = try XCTUnwrap(try JSONDecoder().decode(EpisodeText.self, from: Data(json.utf8)).post)
        XCTAssertEqual(post.look?.state, "out")
        XCTAssertEqual(post.look?.message, "This looks like a chat, so it stays out of your Looks.")
        let none = try XCTUnwrap(try JSONDecoder().decode(EpisodeText.self, from: Data(#"{"episode":"e","text":"x","post":{"platform":"picture","look":{"state":"x","message":""}}}"#.utf8)).post)
        XCTAssertNil(none.look)
    }
}
