// A small, safe Markdown renderer for page articles and answers (G187 web UI).
// Every character of the input is escaped before any tag is made, so a page's text can never become markup.
// Wikilinks render as names (DR-56) linking to the page; citation markers (DR-80) render as quiet superscripts.

const MARK_OPEN = "\uE000";
const MARK_CLOSE = "\uE001";

export function escapeHtml(text) {
  return String(text ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// A slug as a person would read it: "alpha-project" -> "Alpha project".
export function slugName(slug) {
  const words = String(slug || "").replace(/[-_]+/g, " ").trim();
  return words ? words[0].toUpperCase() + words.slice(1) : "";
}

// Python counts offsets in code points; JavaScript strings in UTF-16 units. `markers` is [[offset, n | n[]], ...]
// into `text` by code point; each becomes a sentinel the inline pass turns into <sup>. Offsets past the end are
// dropped.
export function insertMarkers(text, markers) {
  if (!markers || !markers.length) return text;
  const points = Array.from(text);
  const at = new Map();
  for (const [offset, ns] of markers) {
    if (!Number.isInteger(offset) || offset < 0 || offset > points.length) continue;
    const list = (Array.isArray(ns) ? ns : [ns]).filter((n) => Number.isInteger(n));
    if (!list.length) continue;
    at.set(offset, [...(at.get(offset) || []), ...list]);
  }
  let out = "";
  for (let i = 0; i <= points.length; i++) {
    if (at.has(i)) out += MARK_OPEN + [...new Set(at.get(i))].join(",") + MARK_CLOSE;
    if (i < points.length) out += points[i];
  }
  return out;
}

const SAFE_URL = /^(https?:|mailto:)/i;

function inline(raw, opts) {
  // Code spans first, held aside so nothing inside them is formatted.
  const held = [];
  let text = raw.replace(/`([^`\n]+)`/g, (_, code) => {
    held.push(`<code>${escapeHtml(code)}</code>`);
    return `\uE002${held.length - 1}\uE003`;
  });
  text = escapeHtml(text);
  const hold = (html) => { held.push(html); return `\uE002${held.length - 1}\uE003`; };
  // [[id]] / [[id|label]]
  text = text.replace(/\[\[([^\]|\n]+?)(?:\|([^\]\n]+?))?\]\]/g, (_, id, label) => {
    const slug = id.trim();
    const known = opts.names && opts.names[slug];
    const name = label ? label.trim() : known ? escapeHtml(known) : slugName(slug);
    return hold(`<a class="wikilink" href="#/page/${encodeURIComponent(slug)}">${name}</a>`);
  });
  // [label](url): only web and mail links; anything else stays text.
  text = text.replace(/\[([^\]\n]+)\]\(([^)\s]+)\)/g, (whole, label, url) => {
    const href = url.replace(/&amp;/g, "&");
    if (!SAFE_URL.test(href)) return label;
    return hold(`<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${label}</a>`);
  });
  text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
  text = text.replace(/(^|[^\w*])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>");
  text = text.replace(/(^|[^\w_])_([^_\n]+)_(?!\w)/g, "$1<em>$2</em>");
  text = text.replace(new RegExp(`${MARK_OPEN}([0-9,]+)${MARK_CLOSE}`, "g"), (_, ns) =>
    ns.split(",").map((n) => {
      const ref = opts.refs && opts.refs[n];
      const title = ref ? ` title="${escapeHtml(ref)}"` : "";
      return `<sup class="cite"${title}>${n}</sup>`;
    }).join(""));
  // A held link's label may hold a code span: put back until nothing is held.
  for (let pass = 0; pass < 3 && /\uE002\d+\uE003/.test(text); pass++) {
    text = text.replace(/\uE002(\d+)\uE003/g, (_, i) => held[Number(i)]);
  }
  return text;
}

// Markdown to HTML. `opts.names` maps a page id to its name (wikilinks), `opts.refs` a citation number to its words,
// `opts.dropTitle` a name: a leading heading that only repeats it is left out (DR-38).
export function render(markdown, opts = {}) {
  const lines = String(markdown || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let para = [];
  let list = null; // {tag, items}
  let quote = [];
  let i = 0;
  let first = true;

  const flushPara = () => {
    if (para.length) out.push(`<p>${inline(para.join(" "), opts)}</p>`);
    para = [];
  };
  const flushList = () => {
    if (list) out.push(`<${list.tag}>${list.items.map((it) => `<li>${inline(it, opts)}</li>`).join("")}</${list.tag}>`);
    list = null;
  };
  const flushQuote = () => {
    if (quote.length) out.push(`<blockquote>${inline(quote.join(" "), opts)}</blockquote>`);
    quote = [];
  };
  const flushAll = () => { flushPara(); flushList(); flushQuote(); };

  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^\s*(```|~~~)/);
    if (fence) {
      flushAll();
      const body = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
      i++;
      out.push(`<pre><code>${escapeHtml(body.join("\n"))}</code></pre>`);
      first = false;
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*?)\s*#*\s*$/);
    if (heading) {
      flushAll();
      const words = heading[2];
      const plain = words.replace(/[*_`]/g, "").trim().toLowerCase();
      if (!(first && opts.dropTitle && plain === String(opts.dropTitle).trim().toLowerCase())) {
        const level = Math.min(6, Math.max(2, heading[1].length + 1));
        out.push(`<h${level}>${inline(words, opts)}</h${level}>`);
      }
      first = false;
      i++;
      continue;
    }
    const bullet = line.match(/^\s*[-*+]\s+(.*)$/);
    const numbered = line.match(/^\s*\d+[.)]\s+(.*)$/);
    if (bullet || numbered) {
      flushPara(); flushQuote();
      const tag = bullet ? "ul" : "ol";
      if (!list || list.tag !== tag) { flushList(); list = { tag, items: [] }; }
      list.items.push((bullet || numbered)[1]);
      first = false;
      i++;
      continue;
    }
    if (list && /^\s{2,}\S/.test(line)) { // a wrapped list item
      list.items[list.items.length - 1] += " " + line.trim();
      i++;
      continue;
    }
    const q = line.match(/^\s*>\s?(.*)$/);
    if (q) {
      flushPara(); flushList();
      quote.push(q[1]);
      first = false;
      i++;
      continue;
    }
    if (/^\s*(-{3,}|\*{3,}|_{3,})\s*$/.test(line)) { flushAll(); i++; continue; }
    if (!line.trim()) { flushAll(); i++; continue; }
    flushList(); flushQuote();
    para.push(line.trim());
    first = false;
    i++;
  }
  flushAll();
  return out.join("\n");
}

// Plain text for a snippet (DR-56): Markdown structure stripped, wikilinks as names.
export function plain(markdown) {
  return String(markdown || "")
    .replace(/\[\[([^\]|\n]+?)(?:\|([^\]\n]+?))?\]\]/g, (_, id, label) => label || slugName(id))
    .replace(/\[([^\]\n]+)\]\([^)\s]+\)/g, "$1")
    .replace(/(^|\s)#{1,6}\s+/g, "$1")
    .replace(/(^|\s)[-*+]\s+(?=\S)/g, "$1")
    .replace(/[*_`]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}
