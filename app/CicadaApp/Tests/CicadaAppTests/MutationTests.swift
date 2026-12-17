import XCTest
@testable import CicadaApp
@testable import CicadaUI

/// §5.4 — optimistic mutations. Every case drives `Store.perform` with the
/// shared `FakeSyncAPI` (declared in `StoreTests.swift`), which records writes
/// and can throw or park on demand.
@MainActor
final class MutationTests: XCTestCase {

    private func tempCache() -> SnapshotCache {
        SnapshotCache(root: FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString))
    }

    private func inboxItems(_ ids: [String]) throws -> [InboxItem] {
        let json = ids.map { #"{"id":"\#($0)","kind":"decay","requiredInput":"choice","title":"\#($0)"}"# }
        return try JSONDecoder().decode([InboxItem].self,
                                        from: Data("[\(json.joined(separator: ","))]".utf8))
    }

    private func connection(id: String, plan: String?, tier: String?) -> ConnectionStatus {
        ConnectionStatus(id: id, label: id, kind: "subscription", available: true,
                         connected: true, plan: plan, planLabel: nil, tier: tier,
                         account: "me@example.com", priceUsdMonth: nil, priceNote: nil,
                         billing: "subscription", engineRole: nil, detail: nil,
                         how: nil, powers: [], login: nil)
    }

    // MARK: - Inbox

    /// The card disappears the instant the user clicks, and a failed request
    /// puts it back exactly where it was.
    func testInboxResolveHidesOptimisticallyAndRollsBackInPlace() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.inbox.value = try inboxItems(["a", "b", "c"])

        // `Store.perform` reconciles on the failure path too; answer it 304 so
        // what we observe is exactly what `rollback` left behind.
        api.replies[.inbox] = .notModified
        api.gateWrites = true
        api.failWrites = true
        let inFlight = Task { await store.perform(InboxResolve(id: "b", action: "archive")) }
        await api.waitForParkedWrite()

        XCTAssertEqual(store.visibleInbox.map(\.id), ["a", "c"], "the card is hidden before the round-trip")

        api.releaseWriteGate()
        let ok = await inFlight.value

        XCTAssertFalse(ok)
        XCTAssertEqual(store.visibleInbox.map(\.id), ["a", "b", "c"], "rollback restores it at its index")
        XCTAssertEqual(store.toast, "Couldn't resolve that item (reverted)")
        XCTAssertEqual(api.writes, ["resolveInbox:b:archive:nil:nil"])
    }

    /// G177/G183 — while Sleep holds the pages the resolve route answers 409 with a sentence naming Sleep; the card
    /// still comes back, and the toast says why instead of the generic words.
    func testInboxResolveRefusedWhileSleepWritesSaysSo() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.inbox.value = try inboxItems(["a", "b"])
        api.replies[.inbox] = .notModified
        api.writeError = APIError.httpError(409, #"{"detail":"Sleep is updating your memory — try answering again in a moment."}"#)
        let ok = await store.perform(InboxResolve(id: "b", action: "archive"))
        XCTAssertFalse(ok)
        XCTAssertEqual(store.visibleInbox.map(\.id), ["a", "b"], "the rollback stays")
        XCTAssertEqual(store.toast, Copy.sleepIsRunning)
    }

    /// A 409 that is not Sleep's (a page's claims block will not parse) keeps the generic words — its detail names
    /// page ids (DR-54).
    func testInboxResolveOtherConflictKeepsTheGenericWords() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.inbox.value = try inboxItems(["a"])
        api.replies[.inbox] = .notModified
        api.writeError = APIError.httpError(409, #"{"detail":"claims block on alpha-project will not parse"}"#)
        _ = await store.perform(InboxResolve(id: "a", action: "archive"))
        XCTAssertEqual(store.toast, "Couldn't resolve that item (reverted)")
    }

    /// G177 review finding 3 — the stable code decides; an older backend's refusal is known by its exact opening words
    /// only, never by "sleep" anywhere in the body (a page id can say it).
    func testSleepRefusalKeysOffTheCodeThenTheKnownSentences() {
        func conflict(_ body: String) -> APIError { .httpError(409, body) }
        XCTAssertTrue(SleepRefusal.matches(conflict(#"{"code":"sleep_writing","detail":"Anything at all"}"#)))
        XCTAssertTrue(SleepRefusal.matches(conflict(#"{"detail":"Sleep is updating your memory — try answering again in a moment."}"#)))
        XCTAssertTrue(SleepRefusal.matches(conflict(#"{"detail":"Sleep is writing this project, try again in a moment"}"#)))
        XCTAssertTrue(SleepRefusal.matches(conflict(#"{"detail":"Sleep is running — try again when it finishes"}"#)))
        XCTAssertTrue(SleepRefusal.matches(conflict(#"{"detail":"a Sleep cycle is running and writes the same pages — retry when it finishes"}"#)))

        XCTAssertFalse(SleepRefusal.matches(conflict(#"{"detail":"Cannot resolve inbox-001: the claims block in entities/sleep-study.md is malformed."}"#)))
        XCTAssertFalse(SleepRefusal.matches(conflict(#"{"detail":"claims block on sleep-study will not parse"}"#)))
        XCTAssertFalse(SleepRefusal.matches(conflict(#"{"detail":"'sleep-hygiene' has an unreadable claims block; repair it before merging"}"#)))
        XCTAssertFalse(SleepRefusal.matches(conflict(#"{"code":"other","detail":"x","note":"Sleep is running"}"#)), "an extra field is not the detail")
        XCTAssertFalse(SleepRefusal.matches(conflict("Sleep is running — not JSON")), "a body that is not the envelope")
        XCTAssertFalse(SleepRefusal.matches(APIError.httpError(400, #"{"code":"sleep_writing","detail":"x"}"#)), "409 only")
        XCTAssertFalse(SleepRefusal.matches(nil))
    }

    /// The entity card's Fades chip: a refusal while Sleep writes says so; anything else says the change did not land.
    func testDecayChangeFailureWords() {
        XCTAssertEqual(DecayChangeFailure.message(APIError.httpError(409, #"{"detail":"Sleep is updating your memory. Try again in a moment."}"#)),
                       Copy.sleepIsRunning)
        XCTAssertEqual(DecayChangeFailure.message(APIError.httpError(404, #"{"detail":"Entity alpha-project not found"}"#)),
                       Copy.Graph.fadesNotChanged)
        XCTAssertEqual(DecayChangeFailure.message(APIError.serverUnreachable), Copy.Graph.fadesNotChanged)
        XCTAssertFalse(Copy.Graph.fadesNotChanged.isEmpty)
    }

    /// `skip` keeps the item in the queue by design — nothing is hidden.
    func testInboxSkipDoesNotHideTheCard() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.inbox.value = try inboxItems(["a", "b"])
        // `skip` leaves the item in the queue server-side, so the follow-up
        // refresh returns it unchanged.
        api.replies[.inbox] = .value(try inboxItems(["a", "b"]))

        let ok = await store.perform(InboxResolve(id: "a", action: "skip"))
        XCTAssertTrue(ok)
        XCTAssertEqual(store.visibleInbox.map(\.id), ["a", "b"])
        XCTAssertTrue(store.hiddenInboxIds.isEmpty)
    }

    /// The flash-back guard: if the refresh that follows a *successful* resolve
    /// still lists the item (a 304, or a snapshot taken just before the
    /// server-side delete), the card must stay hidden until a snapshot without
    /// it arrives.
    func testResolvedItemStaysHiddenUntilTheSnapshotDropsIt() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        // The post-resolve refresh still returns the resolved item.
        api.replies[.inbox] = .value(try inboxItems(["a", "b"]))

        let ok = await store.perform(InboxResolve(id: "b", action: "archive"))
        XCTAssertTrue(ok)
        XCTAssertEqual(store.visibleInbox.map(\.id), ["a"], "a stale snapshot must not flash the card back")
        XCTAssertTrue(store.hiddenInboxIds.contains("b"))

        // The next snapshot no longer has it — the item is genuinely gone and
        // the hide can be forgotten.
        api.replies[.inbox] = .value(try inboxItems(["a"]))
        await store.refresh([.inbox])
        XCTAssertEqual(store.visibleInbox.map(\.id), ["a"])
        XCTAssertTrue(store.hiddenInboxIds.isEmpty, "the hide is dropped once the server agrees")
    }

    // MARK: - Connections

    func testSetConnectionTierPatchesPriceAndLabelLocally() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.connections.value = [connection(id: "claude-plan", plan: "max", tier: nil)]

        api.gateWrites = true
        let inFlight = Task { await store.perform(SetConnectionTier(id: "claude-plan", tier: "20x")) }
        await api.waitForParkedWrite()

        let row = store.connections.value?.first
        XCTAssertEqual(row?.tier, "20x")
        XCTAssertEqual(row?.planLabel, "Claude Max 20x")
        XCTAssertEqual(row?.priceUsdMonth, 200)

        api.releaseWriteGate()
        let ok = await inFlight.value
        XCTAssertTrue(ok)
        XCTAssertEqual(api.writes, ["setConnectionTier:claude-plan:20x"])
    }

    /// ChatGPT Pro uses the same 5x/20x → $100/$200 table.
    func testChatGPTProTierPricing() {
        XCTAssertEqual(ClientPricing.price("chatgpt-plan", plan: "pro", tier: "5x"), 100)
        XCTAssertEqual(ClientPricing.price("chatgpt-plan", plan: "pro", tier: "20x"), 200)
        XCTAssertEqual(ClientPricing.planLabel("chatgpt-plan", plan: "pro", tier: "5x"), "ChatGPT Pro 5x")
        XCTAssertNil(ClientPricing.price("claude-plan", plan: "max", tier: nil),
                     "a tiered plan with no tier has no price, exactly as the server says")
    }

    func testTierChangeRollsBackToThePreviousRow() async throws {
        let api = FakeSyncAPI()
        api.failWrites = true
        api.replies[.connections] = .notModified
        let store = Store(cache: tempCache(), api: api)
        store.connections.value = [connection(id: "claude-plan", plan: "max", tier: "5x")]

        let ok = await store.perform(SetConnectionTier(id: "claude-plan", tier: "20x"))
        XCTAssertFalse(ok)
        XCTAssertEqual(store.connections.value?.first?.tier, "5x")
        XCTAssertNil(store.connections.value?.first?.priceUsdMonth)
        XCTAssertEqual(store.toast, "Couldn't change the plan tier (reverted)")
    }

    func testLogoutFlipsConnectedAndRollsBack() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.connections.value = [connection(id: "claude-plan", plan: "max", tier: "20x")]
        api.replies[.connections] = .notModified

        api.gateWrites = true
        api.failWrites = true
        let inFlight = Task { await store.perform(LogoutConnection(id: "claude-plan")) }
        await api.waitForParkedWrite()
        XCTAssertEqual(store.connections.value?.first?.connected, false)

        api.releaseWriteGate()
        let ok = await inFlight.value
        XCTAssertFalse(ok)
        XCTAssertEqual(store.connections.value?.first?.connected, true, "rollback restores the row")
    }

    // MARK: - Feeds & calendars

    func testSubscribeFeedAppendsThenRollsBack() async throws {
        let api = FakeSyncAPI()
        api.failWrites = true
        api.replies[.feeds] = .notModified
        let store = Store(cache: tempCache(), api: api)
        store.feeds.value = [FeedSubscription(url: "https://a.example/rss")]

        let ok = await store.perform(SubscribeFeed(url: "https://b.example/rss"))
        XCTAssertFalse(ok)
        XCTAssertEqual(store.feeds.value?.map(\.url), ["https://a.example/rss"])
        XCTAssertEqual(store.toast, "Couldn't subscribe to that feed (reverted)")
    }

    func testUnsubscribeCalendarReinsertsAtTheSameIndex() async throws {
        let api = FakeSyncAPI()
        api.failWrites = true
        api.replies[.calendars] = .notModified
        let store = Store(cache: tempCache(), api: api)
        store.calendars.value = [
            CalendarSubscription(url: "webcal://one"),
            CalendarSubscription(url: "webcal://two"),
            CalendarSubscription(url: "webcal://three"),
        ]

        let ok = await store.perform(UnsubscribeCalendar(url: "webcal://two"))
        XCTAssertFalse(ok)
        XCTAssertEqual(store.calendars.value?.map(\.url),
                       ["webcal://one", "webcal://two", "webcal://three"])
    }

    // MARK: - Banks

    /// G183(d) — the switch waits for the server: nothing in the Store moves while `POST /banks/{name}/activate` is
    /// in flight (a request made meanwhile still reads the bank the server is on), only a quiet "switching" marker;
    /// once the server confirms, the target bank hydrates from its cache and the roster flag moves.
    func testActivateBankWaitsForTheServerThenHydrates() async throws {
        let (store, api) = try await twoBankStore()
        api.gateWrites = true
        let inFlight = Task { await store.activateBank("B") }
        await api.waitForParkedWrite()

        XCTAssertEqual(store.bank, "A", "the bank does not move before the server answers")
        XCTAssertEqual(store.inbox.value?.map(\.id), ["a1"])
        XCTAssertEqual(store.banks.value?.active, "A")
        XCTAssertEqual(store.switchingBank, "B", "the switcher shows a quiet in-progress state")

        // The server has switched by the time the reconcile asks for the roster.
        api.replies[.banks] = .value(try JSONDecoder().decode(
            BanksResponse.self,
            from: Data(#"{"banks":[{"name":"A"},{"name":"B","active":true}],"active":"B"}"#.utf8)))
        api.releaseWriteGate()
        let ok = await inFlight.value
        XCTAssertTrue(ok)
        XCTAssertEqual(store.bank, "B")
        XCTAssertEqual(store.inbox.value?.map(\.id), ["b1", "b2"], "B's cached inbox hydrates on the confirmation")
        XCTAssertEqual(store.banks.value?.active, "B")
        XCTAssertEqual(store.banks.value?.banks.first(where: { $0.name == "B" })?.active, true)
        XCTAssertNil(store.switchingBank)
    }

    /// A refused switch (409 while Sleep reads) changes nothing at all and says the server's own sentence.
    func testActivateBankRefusedLeavesTheStoreUntouched() async throws {
        let (store, api) = try await twoBankStore()
        let sentence = "Cicada is reading. Stop it first, or wait for it to finish, then switch."
        api.writeError = APIError.httpError(409, #"{"detail":"\#(sentence)"}"#)
        api.gateWrites = true
        let inFlight = Task { await store.activateBank("B") }
        await api.waitForParkedWrite()
        XCTAssertEqual(store.bank, "A")
        api.releaseWriteGate()
        let ok = await inFlight.value

        XCTAssertFalse(ok)
        XCTAssertEqual(store.bank, "A")
        XCTAssertEqual(store.inbox.value?.map(\.id), ["a1"])
        XCTAssertEqual(store.banks.value?.active, "A")
        XCTAssertEqual(store.banks.value?.banks.first(where: { $0.name == "A" })?.active, true)
        XCTAssertNil(store.switchingBank)
        XCTAssertEqual(store.toast, sentence)
    }

    /// Any other failure keeps the old words.
    func testActivateBankFailureKeepsTheGenericWords() async throws {
        let (store, api) = try await twoBankStore()
        api.failWrites = true
        let ok = await store.activateBank("B")
        XCTAssertFalse(ok)
        XCTAssertEqual(store.bank, "A")
        XCTAssertEqual(store.toast, "Couldn't switch project (reverted)")
    }

    /// Bank A active with one cached inbox item, bank B cached with two; every reconcile answers 304 for the inbox so
    /// what the tests observe is what the mutation did.
    private func twoBankStore() async throws -> (Store, FakeSyncAPI) {
        let cache = tempCache()
        let roster: BanksResponse = try JSONDecoder().decode(
            BanksResponse.self,
            from: Data(#"{"banks":[{"name":"A","active":true},{"name":"B"}],"active":"A"}"#.utf8))
        await cache.save(roster, etag: "\"r\"", domain: .banks, bank: Store.rosterBank)
        await cache.save(try inboxItems(["a1"]), etag: "\"ia\"", domain: .inbox, bank: "A")
        await cache.save(try inboxItems(["b1", "b2"]), etag: "\"ib\"", domain: .inbox, bank: "B")
        await cache.flush()

        let api = FakeSyncAPI()
        api.replies[.banks] = .value(roster)
        let store = Store(cache: cache, api: api)
        await store.hydrate()
        XCTAssertEqual(store.bank, "A")
        XCTAssertEqual(store.inbox.value?.map(\.id), ["a1"])
        api.replies[.inbox] = .notModified
        return (store, api)
    }

    /// While Consolidate reads, the server refuses a switch with a sentence written for the person (G163);
    /// the toast carries it and the previous bank comes back.
    func testActivateBankRefusedWhileReadingToastsTheServersSentence() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        let sentence = "Cicada is reading. Stop it first, or wait for it to finish, then switch."
        api.writeError = APIError.httpError(409, #"{"detail":"\#(sentence)"}"#)
        let ok = await store.activateBank("B")
        XCTAssertFalse(ok)
        XCTAssertEqual(store.toast, sentence)
    }

    // MARK: - Sleep

    func testTriggerSleepFlipsStatusRunningAndRollsBack() async throws {
        let api = FakeSyncAPI()
        api.failWrites = true
        // `/status` is unconditional (no 304); make the failure-path reconcile
        // throw instead, which leaves the snapshot untouched.
        api.replies[.status] = .failure
        let store = Store(cache: tempCache(), api: api)
        store.status.value = StatusSnapshot(
            sleep: .init(status: "idle", stage: 0, totalStages: 5, cycleId: nil, error: nil),
            inbox: .init(total: 0, byKind: [:]),
            episodes: .init(unprocessed: 3, lastIngestedAt: nil),
            lastSleepAt: nil, nextSleepAt: nil)

        api.gateWrites = true
        let inFlight = Task { await store.perform(TriggerSleep()) }
        await api.waitForParkedWrite()
        XCTAssertEqual(store.status.value?.sleep.status, "running", "the dashboard reacts on the click")

        api.releaseWriteGate()
        let ok = await inFlight.value
        XCTAssertFalse(ok)
        XCTAssertEqual(store.status.value?.sleep.status, "idle", "a failed trigger restores the status")
        XCTAssertEqual(store.toast, Copy.SleepV5.startFailed)
    }

    /// Sleep page v5 — Continue reaches the continue call and never the fresh trigger (which clears the pause on the
    /// server), and a plain trigger never continues.
    func testContinueRunCallsContinueNotTrigger() async throws {
        let api = FakeSyncAPI()
        api.replies[.status] = .failure
        let store = Store(cache: tempCache(), api: api)
        let ok = await store.perform(TriggerSleep(continueRun: true))
        XCTAssertTrue(ok)
        XCTAssertEqual(api.writes.filter { $0 == "continueSleepRun" }.count, 1)
        XCTAssertFalse(api.writes.contains("triggerSleep"), "Continue must never start a fresh run")
    }

    func testARefusedTriggerSaysTheServersOwnSentence() async throws {
        let api = FakeSyncAPI()
        api.writeError = APIError.httpError(409, #"{"detail": "This memory is moving to another computer."}"#)
        let store = Store(cache: tempCache(), api: api)
        let ok = await store.perform(TriggerSleep())
        XCTAssertFalse(ok)
        XCTAssertEqual(store.toast, "This memory is moving to another computer.")
    }

    func testPlainTriggerNeverContinues() async throws {
        let api = FakeSyncAPI()
        api.replies[.status] = .failure
        let store = Store(cache: tempCache(), api: api)
        let ok = await store.perform(TriggerSleep())
        XCTAssertTrue(ok)
        XCTAssertEqual(api.writes.filter { $0 == "triggerSleep" }.count, 1)
        XCTAssertFalse(api.writes.contains("continueSleepRun"))
    }

    // MARK: - Review fixes

    /// Inbox ids are only unique within a bank (`inbox-001` exists in every
    /// one), so an optimistic hide must not survive a bank switch — otherwise
    /// resolving A's `inbox-001` permanently blanks B's.
    func testHiddenInboxIdsDoNotSurviveABankSwitch() async throws {
        let cache = tempCache()
        let shared = try inboxItems(["inbox-001", "inbox-002"])
        await cache.save(shared, etag: "\"ib\"", domain: .inbox, bank: "B")
        await cache.flush()

        let api = FakeSyncAPI()
        let store = Store(cache: cache, api: api)
        await store.hydrate(bank: "A")
        store.inbox.value = shared
        store.hiddenInboxIds.insert("inbox-001")
        XCTAssertEqual(store.visibleInbox.map(\.id), ["inbox-002"])

        await store.hydrate(bank: "B")

        XCTAssertTrue(store.hiddenInboxIds.isEmpty, "hides are per-bank")
        XCTAssertEqual(store.visibleInbox.map(\.id), ["inbox-001", "inbox-002"],
                       "bank B's own item with the same id must be visible")
    }

    /// `optimistic` moves `store.bank` before the `.banks` refresh runs, so
    /// `Store.refresh`'s own `active != previous` fan-out can never fire for an
    /// activate — the mutation has to ask for every domain itself.
    func testActivateBankReconcilesEveryDomain() async throws {
        let cache = tempCache()
        let roster: BanksResponse = try JSONDecoder().decode(
            BanksResponse.self,
            from: Data(#"{"banks":[{"name":"A","active":true},{"name":"B"}],"active":"A"}"#.utf8))
        await cache.save(roster, etag: "\"r\"", domain: .banks, bank: Store.rosterBank)
        await cache.flush()

        let api = FakeSyncAPI()
        api.replies[.banks] = .value(roster)
        let store = Store(cache: cache, api: api)
        await store.hydrate()

        // The server agrees B is active by the time the reconcile asks, so
        // `Store.refresh`'s own `active != previous` fan-out stays silent —
        // whatever gets fetched here is what this mutation asked for.
        api.replies[.banks] = .value(try JSONDecoder().decode(
            BanksResponse.self,
            from: Data(#"{"banks":[{"name":"A"},{"name":"B","active":true}],"active":"B"}"#.utf8)))
        api.calls.removeAll()

        let ok = await store.activateBank("B")
        XCTAssertTrue(ok)
        // `.askHistory` (G52) has no server endpoint to reconcile against —
        // `Store.refresh` skips it explicitly — so it never generates an API
        // call even though it's part of `allCases`. `.quickRecents` (G136) is
        // the palette's cache-only twin of it.
        XCTAssertEqual(Set(api.calls), Set(SyncDomain.allCases).subtracting([.askHistory, .quickRecents]),
                       "a successful activate reconciles the whole bank")
        XCTAssertEqual(api.calls.first, .banks, "the roster is refreshed first")
    }

    /// A refresh landing while the write is parked must survive the rollback:
    /// only the row this mutation touched is put back, and `perform` reconciles
    /// `.connections` afterwards so the server has the last word either way.
    func testRollbackKeepsConcurrentServerStateAndRefreshes() async throws {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        store.connections.value = [connection(id: "claude-plan", plan: "max", tier: "5x")]

        api.gateWrites = true
        api.failWrites = true
        let inFlight = Task { await store.perform(SetConnectionTier(id: "claude-plan", tier: "20x")) }
        await api.waitForParkedWrite()
        XCTAssertEqual(store.connections.value?.first?.tier, "20x")

        // An SSE-driven refresh lands mid-flight: a newer array, with a row
        // this mutation knows nothing about.
        api.replies[.connections] = .value([
            connection(id: "claude-plan", plan: "max", tier: "20x"),
            connection(id: "chatgpt-plan", plan: "pro", tier: "5x"),
        ])
        await store.refresh([.connections])
        XCTAssertEqual(store.connections.value?.count, 2)

        // Now fail the write. The post-rollback reconcile is answered 304, so
        // what we observe is exactly what the rollback left behind.
        api.replies[.connections] = .notModified
        let callsBefore = api.calls.filter { $0 == .connections }.count
        api.releaseWriteGate()
        let ok = await inFlight.value

        XCTAssertFalse(ok)
        XCTAssertEqual(store.connections.value?.count, 2,
                       "the row that arrived mid-flight must not be clobbered")
        XCTAssertEqual(store.connections.value?.first(where: { $0.id == "chatgpt-plan" })?.tier, "5x")
        XCTAssertEqual(store.connections.value?.first(where: { $0.id == "claude-plan" })?.tier, "5x",
                       "only the affected row is reverted, to its pre-mutation value")
        XCTAssertGreaterThan(api.calls.filter { $0 == .connections }.count, callsBefore,
                             "the failure path reconciles with the server")
    }

    /// The same narrowness for the sleep status: a `/status` refresh that
    /// landed mid-flight keeps its inbox/episode counters through the rollback.
    func testTriggerSleepRollbackKeepsTheRestOfTheSnapshot() async throws {
        let api = FakeSyncAPI()
        api.replies[.status] = .failure
        let store = Store(cache: tempCache(), api: api)
        store.status.value = StatusSnapshot(
            sleep: .init(status: "idle", stage: 0, totalStages: 5, cycleId: nil, error: nil),
            inbox: .init(total: 0, byKind: [:]),
            episodes: .init(unprocessed: 0, lastIngestedAt: nil),
            lastSleepAt: nil, nextSleepAt: nil)

        api.gateWrites = true
        api.failWrites = true
        let inFlight = Task { await store.perform(TriggerSleep()) }
        await api.waitForParkedWrite()

        // A newer status lands while the trigger is in flight.
        store.status.value?.episodes.unprocessed = 7

        api.releaseWriteGate()
        let ok = await inFlight.value

        XCTAssertFalse(ok)
        XCTAssertEqual(store.status.value?.sleep.status, "idle", "our own flip is undone")
        XCTAssertEqual(store.status.value?.episodes.unprocessed, 7,
                       "everything else the snapshot learned meanwhile is kept")
    }

    // MARK: - Browser syncs (R8)

    /// A local-file sync has nothing to paint optimistically, but it still
    /// rides `Store.perform` so it gets the same failure toast and channel
    /// reconcile as every other write — and the server's honest `{new,
    /// skipped}` is kept on the mutation for the panel to show.
    func testSyncSafariTabsRecordsTheWriteKeepsTheResultAndRefreshesChannels() async {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        api.replies[.channels] = .notModified
        api.replies[.sources] = .notModified
        let mutation = SyncSafariTabs(db: Data("db".utf8), wal: nil, devices: ["Bob's iPhone"])
        let ok = await store.perform(mutation)
        XCTAssertTrue(ok)
        XCTAssertEqual(api.writes, ["syncSafariTabs:1"])
        XCTAssertEqual(mutation.result?.new, 1)
        XCTAssertTrue(api.calls.contains(.channels))
    }

    func testSyncBrowserBookmarksFailureToasts() async {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        api.failWrites = true
        api.replies[.channels] = .notModified
        api.replies[.sources] = .notModified
        let mutation = SyncBrowserBookmarks(chromeData: nil, safariData: Data("p".utf8), folders: ["x"])
        let ok = await store.perform(mutation)
        XCTAssertFalse(ok)
        XCTAssertEqual(api.writes, ["syncBookmarks:1"])
        XCTAssertNil(mutation.result, "a failed sync leaves no result to show")
        XCTAssertEqual(store.toast, "Couldn't finish syncing those bookmarks (Sleep › Saved shows what landed)")
    }

    /// Round 4 phase A final review, finding 2 — a 409 means an earlier bookmark sync of this bank is still saving
    /// (the × stops only the app's request). Said plainly, and the mutation says why so the watcher lights nothing.
    func testABusyBookmarkSyncSaysSoInPlainWords() async {
        let api = FakeSyncAPI()
        let store = Store(cache: tempCache(), api: api)
        api.writeError = APIError.httpError(409, "A bookmark sync is still finishing")
        api.replies[.channels] = .notModified
        api.replies[.sources] = .notModified
        let chromium = SyncChromiumBookmarks(browser: "brave", data: Data("{}".utf8))
        let ok = await store.perform(chromium)
        XCTAssertFalse(ok)
        XCTAssertTrue(chromium.wasBusy)
        XCTAssertEqual(store.toast, Copy.bookmarkSyncBusy)

        api.writeError = APIError.serverUnreachable
        let other = SyncBrowserBookmarks(chromeData: Data("{}".utf8), safariData: nil, folders: nil)
        _ = await store.perform(other)
        XCTAssertFalse(other.wasBusy, "only a 409 is busy")
    }

    /// R-SR11 — a request the person stopped is not a failure: no toast.
    func testACancelledRequestRaisesNoToast() async {
        struct Stopped: Mutation {
            func optimistic(_ store: Store) async {}
            func request(_ api: any SyncAPI) async throws { throw CancellationError() }
            func rollback(_ store: Store) async {}
            var failureMessage: String { "must not show" }
        }
        let store = Store(cache: tempCache(), api: FakeSyncAPI())
        let ok = await store.perform(Stopped())
        XCTAssertFalse(ok)
        XCTAssertNil(store.toast)
    }
}
