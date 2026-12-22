// A page: its head, why it matters, the article with its citation markers (DR-80), then the server's blocks in the
// server's order (DR-78) that this view draws: what is ongoing, and the references. An empty section is not drawn (DR-81).
import { ApiError, get, picture } from "../api.js";
import { h, icon, originName, shortDate } from "../dom.js";
import { insertMarkers, render, slugName } from "../markdown.js";

function refWords(ref) {
  const when = shortDate(ref.last || ref.first);
  return [ref.title || slugName(ref.kind), originName(ref.origin || ref.harness), when].filter(Boolean).join(" · ");
}

function ongoing(block) {
  const items = block.ongoing || [];
  if (!items.length) return null;
  return h("section", { class: "block" }, h("h2", { class: "label" }, "Ongoing"),
    h("ul", { class: "plain-list" }, items.map((item) => h("li", {},
      h("span", {}, item.text),
      item.target ? h("span", { class: "tertiary" }, ` · by ${shortDate(item.target)}`) : null))));
}

function references(block) {
  const refs = (block.citations && block.citations.refs) || [];
  if (!refs.length) return null;
  return h("section", { class: "block references" }, h("h2", { class: "label" }, "References"),
    h("ol", {}, refs.map((ref) => h("li", { value: ref.n }, refWords(ref)))));
}

function related(entity, names) {
  const ids = (entity.related || []).slice(0, 12);
  if (!ids.length) return null;
  return h("section", { class: "block" }, h("h2", { class: "label" }, "Related"),
    h("div", { class: "chips" }, ids.map((id) => h("a", { class: "chip", href: `#/page/${encodeURIComponent(id)}` },
      names[id] || slugName(id)))));
}

function article(entity, names) {
  const blocks = entity.blocks || {};
  const cites = blocks.citations || {};
  const refs = Object.fromEntries((cites.refs || []).map((r) => [String(r.n), refWords(r)]));
  const text = insertMarkers(entity.markdownContent || "", cites.markers || []);
  const html = render(text, { refs, names, dropTitle: entity.displayName || entity.name });
  return html ? h("div", { class: "prose article", html }) : null;
}

// The facts a very long page keeps beside it (G290): one closed row, read a part at a time, newest first.
function olderFacts(entity, names) {
  const count = entity.olderFacts || 0;
  if (!count) return null;
  const list = h("div", { class: "prose article" });
  const words = (n) => `${n.toLocaleString()} older ${n === 1 ? "fact" : "facts"}`;
  const facts = [];
  const more = h("button", { class: "button", type: "button" }, words(count));
  more.addEventListener("click", () => {
    more.disabled = true;
    get(`/entities/${encodeURIComponent(entity.id)}/facts/older`, { query: { offset: String(facts.length) } }).then((part) => {
      facts.push(...part.facts);
      list.replaceChildren(h("div", { html: render(facts.map((fact) => `- ${fact}`).join("\n"), { refs: {}, names }) }));
      const left = part.facts.length ? part.total - facts.length : 0;
      if (left > 0) more.textContent = `${left.toLocaleString()} more`; else more.remove();
    }).catch((err) => {
      if (!(err instanceof ApiError)) throw err;
      more.textContent = "The older facts can't be read right now. Try again.";
    }).finally(() => { more.disabled = false; });
  });
  return h("section", { class: "block" }, list, more);
}

function head(entity) {
  const blocks = entity.blocks || {};
  const avatar = h("div", { class: "avatar", "aria-hidden": "true" });
  if (entity.picture) {
    picture(`/entities/${encodeURIComponent(entity.id)}/picture`).then((url) => {
      if (url) avatar.replaceChildren(h("img", { src: url, alt: "" }));
    });
  } else {
    avatar.textContent = (entity.displayName || entity.name || "?").trim().charAt(0).toUpperCase();
  }
  const summary = blocks.summary && blocks.summary.text;
  const why = blocks.relevance && blocks.relevance.line;
  return h("header", { class: "page-head" },
    avatar,
    h("div", {},
      h("p", { class: "eyebrow" }, slugName(entity.type)),
      h("h1", {}, entity.displayName || entity.name),
      summary ? h("p", { class: "lead" }, summary) : null,
      why ? h("p", { class: "tertiary" }, why) : null));
}

export function pageView(id) {
  const back = h("button", { class: "icon-button", type: "button", title: "Back", "aria-label": "Back",
    onclick: () => (history.length > 1 ? history.back() : (location.hash = "#/search")) }, icon("back", 18));
  const body = h("div", { class: "page-body" }, h("p", { class: "tertiary" }, "Opening…"));
  const view = h("main", { class: "page" }, h("div", { class: "toolbar" }, back), body);

  // The page, and its neighbours' names so a link reads as the page it opens (DR-56); a name not found reads from its id.
  const names = get(`/entities/${encodeURIComponent(id)}/context`, { query: { top_k: "50" } })
    .then((ctx) => Object.fromEntries((ctx.neighbors || []).map((n) => [n.id, n.name])))
    .catch((err) => { if (err instanceof ApiError) return {}; throw err; });
  Promise.all([get(`/entities/${encodeURIComponent(id)}`), names]).then(([entity, known]) => {
    const blocks = entity.blocks || {};
    const drawn = { ongoing: () => ongoing(blocks), citations: () => references(blocks) };
    const order = (blocks.order || []).filter((name) => drawn[name]);
    for (const name of ["ongoing", "citations"]) if (!order.includes(name)) order.push(name);
    document.title = `${entity.displayName || entity.name} · Cicada`;
    const parts = [head(entity), article(entity, known) || h("p", { class: "secondary" }, "Nothing written here yet."),
      olderFacts(entity, known), ...order.map((name) => drawn[name]()), related(entity, known)];
    body.replaceChildren(...parts.filter(Boolean)); // a section with nothing in it is not drawn (DR-81)
  }).catch((err) => {
    if (!(err instanceof ApiError)) throw err;
    body.replaceChildren(h("p", { class: "secondary" },
      err.status === 404 ? "This page isn't in your memory." : err.message));
  });
  return view;
}
