import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// G68 §2.10 — every list has a stable row identity, and every page can tell
/// "never loaded" from "loaded and empty".
@MainActor
final class StateCoverageTests: XCTestCase {

    private func tempCache() -> SnapshotCache {
        SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString))
    }

    // MARK: Ask row identity

    /// `AskCitation.id` is the ENTITY id, so two snippets from one entity would
    /// collide inside a `ForEach`: they are one source row. Gaps are bare
    /// strings and collide on repetition, so their index is their identity.
    func testDuplicateCitationsAreOneSourceAndGapsGetDistinctRowIds() {
        let citation = AskCitation(entityId: "capstone", entityName: "Capstone",
                                   filePath: "entities/capstone.md", snippet: "…")
        let answer = AskResponse(answer: "…", confidence: 0.5,
                                 citations: [citation, citation],
                                 gaps: ["when it is due", "when it is due"])

        XCTAssertEqual(Set(answer.citations.map(\.id)).count, 1, "precondition: the model ids collide")
        XCTAssertEqual(Set(answer.gaps).count, 1, "precondition: the gap strings collide")

        XCTAssertEqual(answer.sourceRows.count, 1, "owner 2026-12-21: a page cited twice is one source")
        XCTAssertEqual(answer.gapRows.count, 2)
        XCTAssertEqual(Set(answer.gapRows.map(\.id)).count, 2)
        XCTAssertEqual(answer.gapRows.map(\.text), ["when it is due", "when it is due"])
    }

    // MARK: Heatmap weekday column

    /// Seven rows, three of them deliberately blank. `id: \.self` collapsed
    /// the blanks into one and slid Wed/Fri off their grid rows.
    func testWeekdayColumnHasSevenRowsThatNeedIndexIdentity() {
        XCTAssertEqual(HeatmapView.weekdayLabels.count, 7)
        XCTAssertLessThan(Set(HeatmapView.weekdayLabels).count, 7,
                          "if the labels were all distinct, id: \\.self would be fine")
    }

    // MARK: Contributors — never-loaded vs empty

    func testContributorsReportsNeverLoadedUntilAPayloadLands() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        XCTAssertFalse(vm.hasLoaded)
        XCTAssertNil(vm.errorMessage)

        api.replies[.contributors] = .failure
        await store.refresh([.contributors])
        XCTAssertFalse(vm.hasLoaded)
        XCTAssertEqual(vm.errorMessage, Copy.Reach.readFailed(.contributors))

        api.replies[.contributors] = .value([Contributor]())
        await vm.load()
        XCTAssertTrue(vm.hasLoaded)
        XCTAssertNil(vm.errorMessage, "loaded-and-empty is not an error")
        XCTAssertTrue(vm.contributors.isEmpty)
    }

    /// A failed background refresh over good data stays silent — same rule the
    /// Store uses for `toast`.
    func testAFailedRefreshOverGoodDataDoesNotSurfaceAnError() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        api.replies[.contributors] = .value([Contributor]())
        await store.refresh([.contributors])
        api.replies[.contributors] = .failure
        await store.refresh([.contributors])

        XCTAssertTrue(vm.hasLoaded)
        XCTAssertNil(vm.errorMessage)
    }

    /// PR #19 review: `errorMessage` used to mirror `Store.toast` directly.
    /// `ContentView` auto-clears `store.toast` ~4s after it's set, so a
    /// never-loaded screen fell through to the "loading" branch forever once
    /// that timer fired, even though nothing had ever loaded. The VM's own
    /// error state must survive the global toast clearing.
    func testErrorMessagePersistsAfterStoreToastAutoClears() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        api.replies[.contributors] = .failure
        await store.refresh([.contributors])
        XCTAssertEqual(vm.errorMessage, Copy.Reach.readFailed(.contributors))

        // Simulate ContentView's `.task(id: toast)` 4s auto-clear timer.
        store.toast = nil

        XCTAssertFalse(vm.hasLoaded, "still nothing has ever loaded")
        XCTAssertEqual(vm.errorMessage, Copy.Reach.readFailed(.contributors),
                       "the VM's own error state must outlive the transient global toast")
    }

    /// `load()` (the Retry button) clears the stale error immediately, before
    /// the retry lands — so the view falls back to its loading branch instead
    /// of showing Retry beside a request that's already in flight — and the
    /// error state is gone for good once the retry actually succeeds.
    func testLoadClearsThePersistedErrorBeforeRetryingAndOnSuccess() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        api.replies[.contributors] = .failure
        await store.refresh([.contributors])
        XCTAssertNotNil(vm.errorMessage, "precondition: a persisted error is showing")

        api.gatedDomains = [.contributors]
        api.replies[.contributors] = .value([Contributor]())
        let retry = Task { await vm.load() }
        try await Task.sleep(for: .milliseconds(100))
        XCTAssertNil(vm.errorMessage, "retrying must clear the stale error immediately")

        api.releaseGate(.contributors)
        await retry.value
        XCTAssertTrue(vm.hasLoaded)
        XCTAssertNil(vm.errorMessage)
    }

    /// PR #19 round-1 review, re-checked in round 2: `errorMessage` used to
    /// sample the shared `Store.toast` lazily, which carries whichever
    /// domain failed *last* — a `graph` failure elsewhere must never paint
    /// itself under Contributors while contributors itself never even ran.
    func testErrorMessageIgnoresAnotherDomainsFailure() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        api.replies[.graph] = .failure
        await store.refresh([.graph])

        XCTAssertEqual(store.toast, Copy.Reach.readFailed(.graph), "precondition: the shared toast now names a different domain")
        XCTAssertFalse(vm.hasLoaded)
        XCTAssertNil(vm.errorMessage, "contributors never failed — it must not borrow graph's error")
    }

    /// The other half of the same finding: a contributors failure that
    /// happened while this screen was never visible (so nothing read
    /// `errorMessage` while `store.toast` was still live) must still be
    /// reported once the screen is finally shown — not silently swallowed
    /// into an endless "loading" spinner just because the transient shared
    /// toast already auto-cleared.
    func testErrorMessageStillReportsAFailureThatHappenedWhileHidden() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = ContributorsViewModel(store: store)

        api.replies[.contributors] = .failure
        await store.refresh([.contributors])
        // Nobody read `vm.errorMessage` yet (the tab was never opened), and
        // now `ContentView`'s ~4s auto-clear timer fires.
        store.toast = nil

        XCTAssertFalse(vm.hasLoaded)
        XCTAssertEqual(vm.errorMessage, Copy.Reach.readFailed(.contributors),
                       "the domain-scoped failure must survive the shared toast clearing before it was ever read")
    }

    // MARK: Inbox — no "All caught up" mid-load

    func testInboxIsLoadingWhileTheFirstFetchIsStillInFlight() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let vm = InboxViewModel(store: store)

        api.gatedDomains = [.inbox]
        api.replies[.inbox] = .value([InboxItem]())
        let refresh = Task { await store.refresh([.inbox]) }
        try await Task.sleep(for: .milliseconds(100))

        XCTAssertTrue(vm.isLoading, "must not fall through to the empty state mid-load")
        XCTAssertTrue(vm.items.isEmpty)

        api.releaseGate(.inbox)
        await refresh.value
        XCTAssertFalse(vm.isLoading)
        XCTAssertTrue(vm.items.isEmpty, "now it really is empty")
    }
}
