// Cicada's web UI (G187): chat, search, pages and the graph, for a machine with no Mac app. Hash routes:
//   #/chat   #/search?q=…   #/page/<id>   #/graph   #/graph/<id> (a page beside the graph)   #/inbox   #/sources
// Settings is a panel over whichever view is open (DR-33), not a route.
import { token, Unpaired } from "./api.js";
import { h, icon } from "./dom.js";
import { chatView } from "./views/chat.js";
import { closeGraphPage, graphRoute, graphView, leaveGraph } from "./views/graph.js";
import { inboxView } from "./views/inbox.js";
import { pageView } from "./views/page.js";
import { pairView } from "./views/pair.js";
import { searchView } from "./views/search.js";
import { closeSettings, openSettings } from "./views/settings.js";
import { sourcesView } from "./views/sources.js";

const root = document.getElementById("app");

function route() {
  const hash = location.hash.replace(/^#\/?/, "");
  const [path, query = ""] = hash.split("?");
  const parts = path.split("/").filter(Boolean);
  return { name: parts[0] || "chat", arg: parts.slice(1).map(decodeURIComponent).join("/"), params: new URLSearchParams(query) };
}

function railButton(name, label, href, active) {
  return h("a", { class: `rail-item${active ? " active" : ""}`, href, title: label, "aria-label": label,
    "aria-current": active ? "page" : null }, icon(name, 20));
}

function rail(current) {
  return h("nav", { class: "rail", "aria-label": "Cicada" },
    h("div", { class: "rail-top" },
      h("div", { class: "mark small", "aria-hidden": "true" }),
      railButton("chat", "Chat", "#/chat", current === "chat"),
      railButton("search", "Search", "#/search", current === "search" || current === "page"),
      railButton("graph", "Graph", "#/graph", current === "graph"),
      railButton("inbox", "Questions", "#/inbox", current === "inbox"),
      railButton("sources", "Sources", "#/sources", current === "sources")),
    h("div", { class: "rail-bottom" },
      h("button", { class: "rail-item", type: "button", title: "Settings", "aria-label": "Settings",
        onclick: () => openSettings(draw) }, icon("gear", 20))));
}

function draw() {
  if (!token()) {
    document.title = "Cicada";
    root.replaceChildren(pairView(() => { location.hash = "#/chat"; draw(); }));
    return;
  }
  const r = route();
  let view;
  leaveGraph();
  if (r.name === "graph") view = graphView(r.arg);
  else if (r.name === "inbox") view = inboxView();
  else if (r.name === "sources") view = sourcesView();
  else if (r.name === "search") view = searchView(r.params.get("q") || "");
  else if (r.name === "page" && r.arg) view = pageView(r.arg);
  else view = chatView();
  if (r.name !== "page" && !(r.name === "graph" && r.arg)) document.title = "Cicada";
  root.replaceChildren(h("div", { class: "shell" }, rail(r.name), view));
}

// A search box rewrites its own hash as it types, and the graph opens its pages beside it: only a real move between
// views redraws, so the graph keeps its layout while its pages come and go.
function viewKey(r) {
  return r.name === "search" || r.name === "graph" ? r.name : `${r.name}/${r.arg}`;
}
let last = "";
window.addEventListener("hashchange", () => {
  const r = route();
  const key = viewKey(r);
  if (key === last) {
    if (r.name === "graph") graphRoute(r.arg);
    return;
  }
  last = key;
  draw();
});

window.addEventListener("keydown", (event) => {
  const mod = event.metaKey || event.ctrlKey;
  if (mod && event.key.toLowerCase() === "k") { event.preventDefault(); location.hash = "#/search"; }
  else if (mod && event.key === "1") { event.preventDefault(); location.hash = "#/chat"; }
  else if (mod && event.key === "2") { event.preventDefault(); location.hash = "#/search"; }
  else if (mod && event.key === "3") { event.preventDefault(); location.hash = "#/graph"; }
  else if (mod && event.key === "4") { event.preventDefault(); location.hash = "#/inbox"; }
  else if (mod && event.key === "5") { event.preventDefault(); location.hash = "#/sources"; }
  else if (mod && event.key === ",") { event.preventDefault(); if (token()) openSettings(draw); }
  else if (event.key === "Escape" && closeSettings()) { /* the panel closes first (DR-28) */ }
  else if (event.key === "Escape" && route().name === "page") { history.back(); }
  else if (event.key === "Escape" && route().name === "graph") { closeGraphPage(); }
});

// A token revoked while the page is open: back to the code.
window.addEventListener("unhandledrejection", (event) => {
  if (event.reason instanceof Unpaired) { event.preventDefault(); draw(); }
});

last = viewKey(route());
draw();
