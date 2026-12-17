// The inbox (G187): Cicada's questions in a sentence, in the server's order, each with its one-tap answers, worked out
// on the server (`GET /inbox/catchup/queue`, the Mac's and the phone's words). One tap resolves (DR-42) and is held a
// few seconds with Undo before it is sent; Other… takes the person's own words. Nothing here guesses an answer.
import { ApiError, get, post } from "../api.js";
import { append, h } from "../dom.js";

const HOLD_MS = 5000;
const held = new Map(); // itemId -> { send, timer }

// A held answer goes now: the person moved on (another view, the page closing).
function flush() {
  for (const [, entry] of held) { clearTimeout(entry.timer); entry.send(); }
  held.clear();
}
window.addEventListener("hashchange", flush);
window.addEventListener("pagehide", flush);

async function resolve(itemId, resolution) {
  return post(`/inbox/${encodeURIComponent(itemId)}/resolve`, resolution);
}

function sendFailed(err) {
  if (err instanceof ApiError && err.status === 404) return null; // answered already, or gone
  if (err instanceof ApiError && err.status === 409) return "Cicada is writing your memory right now. Try again in a moment.";
  if (err instanceof ApiError) return err.message;
  throw err;
}

function question(q) {
  const card = h("article", { class: "inbox-q" });

  const hold = (itemId, resolution, noted) => {
    const undo = h("button", { class: "text-button", type: "button" }, "Undo");
    const line = h("p", { class: "inbox-q-noted" }, noted || "Noted", " ", undo);
    const before = [...card.childNodes];
    card.replaceChildren(line);
    const entry = {
      timer: 0,
      send: () => resolve(itemId, resolution).then(() => card.remove()).catch((err) => {
        const words = sendFailed(err);
        if (words === null) { card.remove(); return; }
        card.replaceChildren(...before, h("p", { class: "inbox-q-error" }, words));
      }),
    };
    entry.timer = setTimeout(() => { held.delete(q.itemId); entry.send(); }, HOLD_MS);
    held.set(q.itemId, entry);
    undo.addEventListener("click", () => {
      clearTimeout(entry.timer);
      held.delete(q.itemId);
      card.replaceChildren(...before);
    });
  };

  const taps = (q.taps || []).filter((t) => t.resolution);
  const answers = taps.filter((t) => t.role === "answer");
  const later = taps.filter((t) => t.role !== "answer");
  const other = q.words ? h("button", { class: "text-button", type: "button" }, "Other…") : null;
  const own = h("form", { class: "inbox-q-own", hidden: true },
    h("input", { class: "field", type: "text", "aria-label": "Your answer", autocomplete: "off" }),
    h("button", { class: "button", type: "submit" }, "Answer"));
  if (other) {
    other.addEventListener("click", () => { own.hidden = false; own.querySelector("input").focus(); });
    own.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = own.querySelector("input").value.trim();
      if (text) hold(q.itemId, { ...q.words, answer: text }, "Noted, in your words");
    });
  }

  append(card, [
    q.entityName
      ? h("p", { class: "eyebrow" }, q.entityId
        ? h("a", { href: `#/page/${encodeURIComponent(q.entityId)}` }, q.entityName) : q.entityName)
      : null,
    h("p", { class: "inbox-q-line" }, q.line),
    q.reason ? h("p", { class: "inbox-q-reason" }, q.reason) : null,
    h("div", { class: "inbox-q-taps" },
      answers.map((t) => h("button", { class: "button", type: "button",
        onclick: () => hold(t.itemId || q.itemId, t.resolution, t.noted) }, t.label)),
      other,
      later.map((t) => h("button", { class: "text-button", type: "button",
        onclick: () => hold(t.itemId || q.itemId, t.resolution, t.noted) }, t.label))),
    own,
  ]);
  return card;
}

export function inboxView() {
  const list = h("div", { class: "inbox-qs" }, h("p", { class: "tertiary" }, "Opening…"));
  const head = h("p", { class: "eyebrow-row" });
  const view = h("main", { class: "list-page" }, h("div", { class: "list-column" }, head, list));
  get("/inbox/catchup/queue").then((data) => {
    const items = (data && data.items) || [];
    head.textContent = items.length ? `Questions · ${items.length}` : "Questions"; // DR-25: an eyebrow, no title band
    list.replaceChildren(...(items.length ? items.map(question)
      : [h("p", { class: "secondary" }, "Nothing to answer. Cicada asks here when it isn't sure about something you said.")]));
  }).catch((err) => {
    if (!(err instanceof ApiError)) throw err;
    list.replaceChildren(h("p", { class: "secondary" }, err.message));
  });
  return view;
}
