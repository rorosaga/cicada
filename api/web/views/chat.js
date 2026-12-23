// Chat, the primary surface: ask the memory, read an answer that cites its pages and says what it could not find.
import { ApiError, post } from "../api.js";
import { inAnswer } from "../days.js";
import { h, icon, shortDate } from "../dom.js";
import { plain, render } from "../markdown.js";

const KEY = "cicada.webui.chat";
const MAX_TURNS = 40;

function load() {
  try { return JSON.parse(sessionStorage.getItem(KEY) || "[]"); } catch { return []; }
}
function save(turns) {
  try { sessionStorage.setItem(KEY, JSON.stringify(turns.slice(-MAX_TURNS))); } catch { /* storage full: kept in memory */ }
}

function sources(answer) {
  const seen = new Set();
  const rows = [];
  for (const c of answer.citations || []) {
    if (seen.has(c.entityId)) continue;
    seen.add(c.entityId);
    rows.push(h("a", { class: "source-row", href: `#/page/${encodeURIComponent(c.entityId)}` },
      h("span", { class: "source-name" }, c.displayName || c.entityName || c.entityId),
      c.snippet ? h("span", { class: "source-snippet" }, plain(c.snippet)) : null));
  }
  for (const conv of answer.conversations || []) {
    rows.push(h("div", { class: "source-row" },
      h("span", { class: "source-name" }, conv.title || "A conversation"),
      conv.day ? h("span", { class: "source-snippet" }, shortDate(conv.day)) : null));
  }
  return rows.length ? h("section", { class: "sources" }, h("h2", { class: "label" }, "Sources"), rows) : null;
}

function answerView(turn) {
  if (turn.error) return h("div", { class: "answer failed" }, h("p", {}, turn.error));
  if (!turn.answer) {
    return h("div", { class: "answer pending", "aria-live": "polite" }, h("span", { class: "dots" }, "Thinking"));
  }
  const a = turn.answer;
  // A gap the answer already says is not said twice (DR-38).
  const said = String(a.answer || "").toLowerCase();
  const gaps = (a.gaps || []).filter((g) => g && !said.includes(String(g).toLowerCase().replace(/[.\s]+$/, "")));
  return h("div", { class: `answer${a.failure ? " failed" : ""}` },
    h("div", { class: "prose", html: render(inAnswer(a.answer || "")) }),
    sources(a),
    gaps.length ? h("section", { class: "gaps" }, h("h2", { class: "label" }, "Not in your memory"),
      h("ul", {}, gaps.map((g) => h("li", {}, inAnswer(g))))) : null);
}

// One conversation per tab, kept across views: an answer that lands while another view is open is there on return.
const turns = load().filter((t) => t.answer || t.error);
let busy = false;
let redraw = () => {};

export function chatView() {
  const log = h("div", { class: "chat-log", role: "log", "aria-live": "polite" });
  const input = h("textarea", { class: "composer-input", rows: "1", placeholder: "Ask your memory",
    "aria-label": "Ask your memory" });
  const send = h("button", { class: "send", type: "submit", title: "Send", "aria-label": "Send", disabled: true },
    icon("send", 18));

  const draw = () => {
    log.replaceChildren(...(turns.length ? turns.map((t) => h("article", { class: "turn" },
      h("div", { class: "question" }, t.q), answerView(t))) : [h("div", { class: "empty" },
      h("div", { class: "mark", "aria-hidden": "true" }),
      h("p", { class: "secondary" }, "Ask about anything you've talked through, decided or saved."))]));
    log.lastElementChild?.scrollIntoView({ block: "end" });
  };

  const grow = () => {
    input.style.height = "auto";
    input.style.height = `${Math.min(input.scrollHeight, 200)}px`;
    // A scroll bar only once the question outgrows the cap (WebView2 drew one on an empty field in Segoe UI).
    input.style.overflowY = input.scrollHeight > 200 ? "auto" : "hidden";
    send.disabled = busy || !input.value.trim();
  };

  const ask = async () => {
    const q = input.value.trim();
    if (!q || busy) return;
    busy = true;
    input.value = "";
    grow();
    const turn = { q };
    turns.push(turn);
    draw();
    try {
      turn.answer = await post("/ask", { query: q, topK: 6 });
    } catch (err) {
      turn.error = err instanceof ApiError ? err.message : "Connect this browser again to ask.";
      if (!(err instanceof ApiError)) throw err;
    } finally {
      busy = false;
      save(turns);
      redraw();
    }
  };

  input.addEventListener("input", grow);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      ask();
    }
  });

  const clear = h("button", { class: "icon-button", type: "button", title: "New chat", "aria-label": "New chat",
    onclick: () => { turns.length = 0; save(turns); draw(); input.focus(); } }, icon("new", 18));

  const view = h("main", { class: "chat" },
    h("div", { class: "toolbar" }, clear),
    log,
    h("form", { class: "composer", onsubmit: (e) => { e.preventDefault(); ask(); } }, input, send));
  redraw = () => {
    if (!view.isConnected) return;
    draw();
    grow();
    input.focus();
  };
  draw();
  send.disabled = true;
  // Sized once the view is on the page: a detached field measures 0 and was drawn 0 px tall, clipped, with a scroll bar.
  requestAnimationFrame(grow);
  queueMicrotask(() => input.focus());
  return view;
}
