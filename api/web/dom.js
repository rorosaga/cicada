// Small DOM helpers. Text is always set as text; only `html` (the Markdown renderer's escaped output) is markup.

export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === "class") el.className = value;
    else if (key === "html") el.innerHTML = value;
    else if (key.startsWith("on") && typeof value === "function") el.addEventListener(key.slice(2), value);
    else if (key === "dataset") Object.assign(el.dataset, value);
    else el.setAttribute(key, value === true ? "" : String(value));
  }
  append(el, children);
  return el;
}

export function append(el, children) {
  for (const child of children.flat(Infinity)) {
    if (child === undefined || child === null || child === false) continue;
    el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return el;
}

const PATHS = {
  chat: "M4 5.5A2.5 2.5 0 0 1 6.5 3h11A2.5 2.5 0 0 1 20 5.5v8a2.5 2.5 0 0 1-2.5 2.5H10l-4.2 3.6c-.5.4-1.3.1-1.3-.6V16A2.5 2.5 0 0 1 4 13.5z",
  search: "M10.5 4a6.5 6.5 0 1 1 0 13 6.5 6.5 0 0 1 0-13zm0 0M15.3 15.3 20 20",
  send: "M12 19V5m0 0-6 6m6-6 6 6",
  back: "M15 5l-7 7 7 7",
  leave: "M10 5H6.5A1.5 1.5 0 0 0 5 6.5v11A1.5 1.5 0 0 0 6.5 19H10M15 8l4 4-4 4M19 12H9",
  page: "M7 3h7l5 5v11.5a1.5 1.5 0 0 1-1.5 1.5h-10.5A1.5 1.5 0 0 1 5.5 19.5v-15A1.5 1.5 0 0 1 7 3zM14 3v5h5",
  quote: "M8 7H5v5h3c0 2-1 3-3 3m14-8h-3v5h3c0 2-1 3-3 3",
  new: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6 6 18",
  inbox: "M4 13.5 6.2 6.3A2 2 0 0 1 8.1 5h7.8a2 2 0 0 1 1.9 1.3L20 13.5V17a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2zM4 13.5h4.5l1 2h5l1-2H20",
  sources: "M12 4c4.4 0 8 1.3 8 3s-3.6 3-8 3-8-1.3-8-3 3.6-3 8-3zM4 7v5c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12v5c0 1.7 3.6 3 8 3s8-1.3 8-3v-5",
  gear: "M12 9.2a2.8 2.8 0 1 1 0 5.6 2.8 2.8 0 0 1 0-5.6zM19.4 13.5l1.4 1.1-1.8 3.1-1.7-.6a7 7 0 0 1-1.8 1l-.3 1.9h-3.6l-.3-1.9a7 7 0 0 1-1.8-1l-1.7.6-1.8-3.1 1.4-1.1a7 7 0 0 1 0-2.1L3.4 10.4l1.8-3.1 1.7.6a7 7 0 0 1 1.8-1l.3-1.9h3.6l.3 1.9a7 7 0 0 1 1.8 1l1.7-.6 1.8 3.1-1.4 1.1a7 7 0 0 1 0 2.1z",
  graph: "M6.5 8.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zm11 0a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM12 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM8.3 7.3l2.7 8.4M15.7 7.3 13 15.7M8.5 6.5h7",
};

export function icon(name, size = 20) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size);
  svg.setAttribute("height", size);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS(ns, "path");
  path.setAttribute("d", PATHS[name] || "");
  svg.append(path);
  return svg;
}

// A date as a person reads it, computed when read (DR-58): "Oct 5th", or "Oct 5th, 2025" in another year. English says it
// one way in every region; another language keeps its own form.
export function shortDate(iso, { now = new Date(), language = navigator.language } = {}) {
  if (!iso) return "";
  const d = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso);
  if (Number.isNaN(d.getTime())) return "";
  const year = d.getFullYear() === now.getFullYear() ? {} : { year: "numeric" };
  if (!/^en\b/i.test(language || "en")) return d.toLocaleDateString(language, { month: "short", day: "numeric", ...year });
  const n = d.getDate();
  const ending = n > 10 && n < 14 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return `${d.toLocaleDateString("en-US", { month: "short" })} ${n}${ending}${year.year ? `, ${d.getFullYear()}` : ""}`;
}

// Where a conversation came from, named as a person would (DR-54). Never a provider doing a job: only the app's name.
const HARNESS = {
  "claude-code": "Claude Code", "claude": "Claude", "claude-desktop": "Claude", "codex": "Codex", "chatgpt": "ChatGPT",
  "gemini": "Gemini", "gemini-cli": "Gemini CLI", "cursor": "Cursor", "antigravity": "Antigravity",
};
export function originName(origin) {
  if (!origin) return "";
  return HARNESS[origin] || origin.replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}
