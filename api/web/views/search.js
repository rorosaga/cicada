// Search: one field (DR-46), results by kind. A page opens in place; a fact opens the page it is on.
import { ApiError, get } from "../api.js";
import { h, icon, originName, shortDate } from "../dom.js";
import { plain, slugName } from "../markdown.js";

const GROUPS = [
  { label: "Pages", kinds: ["entity", "media"] },
  { label: "Facts", kinds: ["claim"] },
  { label: "Conversations", kinds: ["episode"] },
];

function row(hit) {
  const page = hit.kind === "claim" ? hit.subjectId : (hit.kind === "entity" || hit.kind === "media") ? hit.id : null;
  const title = hit.displayName || hit.name || hit.id;
  const meta = [];
  if (hit.kind === "entity" || hit.kind === "media") meta.push(slugName(hit.type));
  if (hit.kind === "claim" && hit.subjectId) meta.push(slugName(hit.subjectId));
  if (hit.kind === "episode") {
    if (hit.origin || hit.harness) meta.push(originName(hit.origin || hit.harness));
    if (hit.timestamp) meta.push(shortDate(hit.timestamp));
  }
  const snippet = hit.snippet && hit.kind !== "claim" ? plain(hit.snippet) : hit.subtitle || "";
  const body = [
    h("span", { class: "row-title" }, title),
    snippet ? h("span", { class: "row-snippet" }, snippet) : null,
    meta.length ? h("span", { class: "row-meta" }, meta.filter(Boolean).join(" · ")) : null,
  ];
  return page
    ? h("a", { class: "row", href: `#/page/${encodeURIComponent(page)}` }, body)
    : h("div", { class: "row" }, body);
}

export function searchView(initial = "") {
  const field = h("input", { class: "search-field", type: "search", placeholder: "Search your memory",
    "aria-label": "Search your memory", value: initial, autocomplete: "off", spellcheck: "false" });
  const results = h("div", { class: "results", "aria-live": "polite" });
  let controller = null;
  let timer = 0;

  const show = (data, q) => {
    const hits = data.results || [];
    if (!hits.length) {
      results.replaceChildren(h("p", { class: "secondary empty-line" }, `Nothing in your memory matches “${q}”.`));
      return;
    }
    const sections = [];
    for (const group of GROUPS) {
      const rows = hits.filter((hit) => group.kinds.includes(hit.kind));
      if (rows.length) sections.push(h("section", {}, h("h2", { class: "label" }, group.label), rows.map(row)));
    }
    if (data.indexState === "building") {
      sections.push(h("p", { class: "tertiary" }, "Search is still reading your memory; more will match soon."));
    }
    results.replaceChildren(...sections);
  };

  const run = async () => {
    const q = field.value.trim();
    history.replaceState(null, "", q ? `#/search?q=${encodeURIComponent(q)}` : "#/search");
    controller?.abort();
    if (!q) { results.replaceChildren(); return; }
    controller = new AbortController();
    try {
      show(await get("/search", { query: { q, top_k: "20", per_kind: "8" }, signal: controller.signal }), q);
    } catch (err) {
      if (err && err.name === "AbortError") return;
      if (!(err instanceof ApiError)) throw err;
      results.replaceChildren(h("p", { class: "secondary empty-line" }, err.message));
    }
  };

  field.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 180); });
  field.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      const first = results.querySelector("a.row");
      if (first) location.hash = first.getAttribute("href");
    }
  });

  const view = h("main", { class: "search" },
    h("div", { class: "search-bar" }, icon("search", 18), field),
    results);
  if (initial) run();
  queueMicrotask(() => { field.focus(); field.select(); });
  return view;
}
