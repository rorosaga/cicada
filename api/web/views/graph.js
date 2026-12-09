// The graph (G187): the Mac app's own graph.js in a frame of this origin, fed the same payload from `GET /graph`.
// d3-force and every custom force stay as they are; nothing here moves a node. A click opens the page beside the
// canvas (#/graph/<id>), swapped in place by the next click (DR-29); Esc or Close closes it (DR-28). A hover shows
// what graph.js draws itself (the name and its neighbours'), and nothing that would repeat it (DR-38).
import { ApiError, get } from "../api.js";
import { h, icon } from "../dom.js";
import { DEFAULT_FILTER, graphPayload } from "../graphdata.js";
import { pageView } from "./page.js";

const dark = window.matchMedia("(prefers-color-scheme: dark)");
let current = null; // the graph view on screen, if any: one listener each below, never one per view

function themeName() {
  return dark.matches ? "dark" : "light";
}

window.addEventListener("message", (event) => {
  if (current) current.receive(event);
});
dark.addEventListener("change", () => {
  if (current) current.call("setTheme", themeName());
});

// The hash for a page beside the graph. A first page adds a step to history (Back closes it); the next one swaps in
// place, so Back never walks through every node clicked.
function openPage(id, { replace } = {}) {
  const hash = `#/graph/${encodeURIComponent(id)}`;
  if (replace) location.replace(hash);
  else location.hash = hash;
}

export function closeGraphPage() {
  if (!current || !current.openId) return false;
  if (current.pushed) history.back();
  else location.replace("#/graph");
  return true;
}

export function graphView(openId = "") {
  const frame = h("iframe", { class: "graph-frame", src: "/ui/graph.html", title: "Graph of your memory" });
  const status = h("p", { class: "graph-status tertiary", "aria-live": "polite" }, "Drawing your graph…");
  const panel = h("aside", { class: "graph-panel", hidden: true, "aria-label": "Page" });
  const view = h("main", { class: "graph" }, frame, status, panel);

  const state = {
    openId: "",
    pushed: false,
    pushNext: false,
    ready: false,
    call(fn, ...args) {
      try {
        const win = frame.contentWindow;
        if (state.ready && win && typeof win[fn] === "function") win[fn](...args);
      } catch { /* the frame is gone or reloading */ }
    },
    receive(event) {
      if (event.source !== frame.contentWindow || event.origin !== location.origin) return;
      let msg;
      try { msg = JSON.parse(event.data && event.data.cicadaGraph); } catch { return; }
      if (!msg || typeof msg.type !== "string") return;
      handle(msg);
    },
    show(id) {
      showPage(id);
    },
  };

  function showPage(id) {
    const wasOpen = Boolean(state.openId);
    state.openId = id || "";
    if (!id) {
      state.pushed = false;
      panel.hidden = true;
      panel.replaceChildren();
      state.call("setSelectedNode", null);
      return;
    }
    if (!wasOpen) state.pushed = state.pushNext;
    state.pushNext = false;
    const page = pageView(id);
    // Back inside the panel closes it; a link to another page opens that page here and shows its node.
    const back = page.querySelector(".toolbar .icon-button");
    if (back) {
      back.replaceWith(h("button", { class: "icon-button", type: "button", title: "Close", "aria-label": "Close",
        onclick: () => closeGraphPage() }, icon("close", 18)));
    }
    page.addEventListener("click", (event) => {
      const link = event.target.closest && event.target.closest('a[href^="#/page/"]');
      if (!link) return;
      event.preventDefault();
      const next = decodeURIComponent(link.getAttribute("href").slice("#/page/".length));
      openPage(next, { replace: true });
      state.call("revealNode", next);
    });
    panel.replaceChildren(page);
    panel.hidden = false;
    state.call("setSelectedNode", id);
  }

  function handle(msg) {
    switch (msg.type) {
      case "graphReady":
        state.ready = true;
        load();
        break;
      case "nodeClicked":
        if (msg.id && msg.id !== state.openId) {
          state.pushNext = !state.openId;
          openPage(msg.id, { replace: Boolean(state.openId) });
        }
        break;
      case "hubExpanded":
        if (msg.id) state.call("setFocus", msg.id, 1);
        break;
      case "escape":
      case "backgroundClicked":
        closeGraphPage();
        break;
      case "jsError":
        console.warn("graph:", msg.message, msg.source, msg.line);
        break;
      default:
        break;
    }
  }

  async function load() {
    state.call("setTheme", themeName());
    try {
      const graph = await get("/graph");
      if (!(graph.nodes || []).length) {
        status.textContent = "Nothing in your graph yet. Pages appear here after Cicada sleeps on your conversations.";
        return;
      }
      state.call("updateGraph", graphPayload(graph));
      state.call("applyFilters", DEFAULT_FILTER);
      status.hidden = true;
      if (state.openId) {
        state.call("setSelectedNode", state.openId);
        state.call("revealNode", state.openId);
      }
    } catch (err) {
      if (!(err instanceof ApiError)) throw err;
      status.textContent = err.message;
    }
  }

  current = state;
  if (openId) showPage(openId);
  return view;
}

// Called by the app when only the page beside the graph changed: the canvas stays as it is.
export function graphRoute(id) {
  if (current) current.show(id);
}

// Called by the app when another view replaces the graph.
export function leaveGraph() {
  current = null;
}
