// Cicada's web UI (G187): chat, search and pages, for a machine with no Mac app. Hash routes:
//   #/chat   #/search?q=…   #/page/<id>
import { forget, inShell, token, Unpaired } from "./api.js";
import { h, icon } from "./dom.js";
import { chatView } from "./views/chat.js";
import { pageView } from "./views/page.js";
import { pairView } from "./views/pair.js";
import { searchView } from "./views/search.js";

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
      railButton("search", "Search", "#/search", current === "search" || current === "page")),
    inShell() ? null : h("div", { class: "rail-bottom" },
      h("button", { class: "rail-item", type: "button", title: "Disconnect this browser", "aria-label": "Disconnect this browser",
        onclick: () => { forget(); draw(); } }, icon("leave", 20))));
}

function draw() {
  if (!token()) {
    document.title = "Cicada";
    root.replaceChildren(pairView(() => { location.hash = "#/chat"; draw(); }));
    return;
  }
  const r = route();
  let view;
  if (r.name === "search") view = searchView(r.params.get("q") || "");
  else if (r.name === "page" && r.arg) view = pageView(r.arg);
  else view = chatView();
  if (r.name !== "page") document.title = "Cicada";
  root.replaceChildren(h("div", { class: "shell" }, rail(r.name), view));
}

// A search box rewrites its own hash as it types; only a real move between views redraws.
let last = "";
window.addEventListener("hashchange", () => {
  const r = route();
  const key = r.name === "search" ? "search" : `${r.name}/${r.arg}`;
  if (key === last) return;
  last = key;
  draw();
});

window.addEventListener("keydown", (event) => {
  const mod = event.metaKey || event.ctrlKey;
  if (mod && event.key.toLowerCase() === "k") { event.preventDefault(); location.hash = "#/search"; }
  else if (mod && event.key === "1") { event.preventDefault(); location.hash = "#/chat"; }
  else if (mod && event.key === "2") { event.preventDefault(); location.hash = "#/search"; }
  else if (event.key === "Escape" && route().name === "page") { history.back(); }
});

// A token revoked while the page is open: back to the code.
window.addEventListener("unhandledrejection", (event) => {
  if (event.reason instanceof Unpaired) { event.preventDefault(); draw(); }
});

const r0 = route();
last = r0.name === "search" ? "search" : `${r0.name}/${r0.arg}`;
draw();
