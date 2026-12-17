import Foundation
import CicadaUI

/// DR-42 — one answer held for its Undo window (R-DI2). Undo is a SEND DELAY, not a revert:
/// `POST /inbox/{id}/resolve` leaves only when the window closes, when the next answer starts, or
/// before a bank switch, the main window closing or a quit (R-DI3). An undone answer therefore
/// writes no commit, no claim and no G113 `resolution` event — there is nothing to revert. The
/// send itself is the ordinary `InboxResolve` mutation: its optimistic hide, rollback-with-toast
/// and `.inbox` refresh are reused, not re-implemented.
struct ResolveGrace {
    static var window: Duration { .seconds(CicadaTiming.undoWindow) }

    let resolve: InboxResolve
    /// The rest of the same answer: one message that settled several questions (owner 2026-11-05). One window, one
    /// Undo, sent in order after `resolve`.
    var also: [InboxResolve] = []
    /// "Answered · sqlite-vec" in the list; the short form beside the Reader (R-DI5).
    let label: String
    let shortLabel: String
    let question: String
    let kind: InboxKind
    /// G129 — a removal's browser channel, so the Sources page shows its own Undo row (R-DI16).
    let channel: String?
    /// Ids repeat across banks (`inbox-001` is in every one): a hold is sent only to its own bank.
    let bank: String
    let token: Int

    var id: String { resolve.id }
    var ids: [String] { ([resolve] + also).map(\.id) }
}

extension Store {
    /// The held answer, if it belongs to the bank on screen.
    var currentHeld: ResolveGrace? {
        guard let held = heldResolve, held.bank == bank else { return nil }
        return held
    }

    /// What the send delay hides from `visibleInbox`.
    var graceHiddenIds: Set<String> {
        var ids = sendingInboxIds
        if let held = currentHeld { ids.formUnion(held.ids) }
        return ids
    }

    /// Hold an answer for the Undo window. A previous hold is sent NOW, without waiting, so the next
    /// question paints this frame; it moves to `sendingInboxIds` first so it never flashes back.
    ///
    /// G183(d) — refused while a bank switch is in flight (false, with a toast): the server may already be on
    /// the new bank, so the answer could only be sent into the wrong one. The question stays where it is.
    @discardableResult
    func hold(_ resolve: InboxResolve, also: [InboxResolve] = [], label: String, shortLabel: String, question: String,
              kind: InboxKind, channel: String?) -> Bool {
        if refusesWriteWhileSwitching() { return false }
        if let previous = heldResolve {
            heldResolve = nil
            sendingInboxIds.formUnion(previous.ids)
            Task { await self.send(previous) }
        }
        graceToken &+= 1
        let token = graceToken
        heldResolve = ResolveGrace(resolve: resolve, also: also, label: label, shortLabel: shortLabel, question: question,
                                   kind: kind, channel: channel, bank: bank, token: token)
        graceTask?.cancel()
        let wait = graceWait
        graceTask = Task { [weak self] in
            await wait(ResolveGrace.window)
            guard !Task.isCancelled else { return }
            await self?.expire(token: token)
        }
        return true
    }

    /// Undo inside the window: nothing was sent, so nothing is reverted. Returns the id to reopen.
    @discardableResult
    func undoHeld() -> String? {
        guard let held = heldResolve else { return nil }
        graceTask?.cancel()
        graceTask = nil
        heldResolve = nil
        return held.id
    }

    /// The window closed on its own; a stale token (an Undo, or a newer hold) sends nothing.
    ///
    /// Task 2 review round 1: this runs INSIDE `graceTask`, so the handle is dropped before
    /// `flushHeld` — otherwise its `graceTask?.cancel()` cancelled the very task doing the send,
    /// `URLSession.data(for:)` failed at once with `URLError.cancelled`, and every answer left to
    /// time out (the main path) was rolled back with the failure toast and never POSTed.
    func expire(token: Int) async {
        guard let held = heldResolve, held.token == token else { return }
        graceTask = nil
        await flushHeld()
    }

    /// Something the quit path must wait for: a held answer, or one already on the wire.
    var hasAnswerInFlight: Bool { heldResolve != nil || !sendingInboxIds.isEmpty }

    /// Quit (R-DI3): send the held answer, then wait for any earlier answer still being sent (started
    /// by the next tap) so its refresh or rollback is not cut off. Task 2 review round 1 finding 2.
    /// Unbounded on its own — `QuitFlush.run` caps the whole wait.
    func sendHeldAndDrain() async {
        await flushHeld()
        while !sendingInboxIds.isEmpty && !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(20))
        }
    }

    /// Send the held answer now: the window's end, a bank switch, the window closing, quit.
    func flushHeld() async {
        guard let held = heldResolve else { return }
        graceTask?.cancel()
        graceTask = nil
        heldResolve = nil
        sendingInboxIds.formUnion(held.ids)
        await send(held)
    }

    /// An accepted answer is never dropped by the switch (re-review finding 2): it is old-bank work already admitted,
    /// so it passes the Store's switch hold — `Store.activateBank` waits for it before posting — and it names the bank
    /// it was made in, so one that still arrives after the server moved is refused by the server (`bank_mismatch`),
    /// rolled back and its question reopened, never filed in the other bank.
    private func send(_ held: ResolveGrace) async {
        defer { sendingInboxIds.subtract(held.ids) }
        guard held.bank == bank else {
            toast = Copy.Inbox.answerNotSaved
            return
        }
        var anySent = false
        for resolve in [held.resolve] + held.also {
            // R-DI3 — answered elsewhere inside the window: a fresh snapshot without the id means the server
            // already closed it, and a POST would 404 into a "reverted" toast. No snapshot at all (a cache
            // miss) is not evidence of that, so it still sends.
            if let items = inbox.value, !items.contains(where: { $0.id == resolve.id }) { continue }
            if await BankScope.bound(to: held.bank, { await perform(resolve, duringSwitch: true) }) { anySent = true }
        }
        if anySent { await onHeldResolveSent?() }
    }
}
