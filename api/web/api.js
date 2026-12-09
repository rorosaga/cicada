// The web UI's one door to the backend (G187): this origin's own routes, with this browser's device token.
// The token comes from a code the person types (`POST /pair`, ruling 32: never from a link), lives in this browser's
// storage for this origin only, and `cicada device revoke` ends it.

const TOKEN_KEY = "cicada.webui.token";

export class Unpaired extends Error {}

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `The backend answered ${status}.`);
    this.status = status;
  }
}

// The desktop shell (G187 slice 2) hands the page Cicada's own token for this session only; a browser keeps the
// token it paired for.
export function token() {
  try { return sessionStorage.getItem(TOKEN_KEY) || localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
}

// Inside the desktop shell, which is the app itself, there is no browser to disconnect.
export function inShell() {
  return Boolean(window.__CICADA__ && window.__CICADA__.shell);
}

export function forget() {
  try { sessionStorage.removeItem(TOKEN_KEY); localStorage.removeItem(TOKEN_KEY); } catch { /* storage off */ }
}

function detailOf(body, status) {
  const d = body && body.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0] && d[0].msg) return d[0].msg;
  return `The backend answered ${status}.`;
}

export async function request(method, path, { body, query, signal, raw } = {}) {
  const t = token();
  if (!t) throw new Unpaired();
  const url = path + (query ? `?${new URLSearchParams(query)}` : "");
  let res;
  try {
    res = await fetch(url, {
      method,
      signal,
      headers: { Authorization: `Bearer ${t}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch (err) {
    if (err && err.name === "AbortError") throw err;
    throw new ApiError(0, "Cicada isn't answering. Is the backend running?");
  }
  if (res.status === 401) { forget(); throw new Unpaired(); }
  if (raw) return res;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, detailOf(data, res.status));
  return data;
}

export const get = (path, opts) => request("GET", path, opts);
export const post = (path, body, opts) => request("POST", path, { ...opts, body });

// Trade a typed code for this browser's own token. `name` is what Devices lists it as.
export async function pair(code, name) {
  const res = await fetch("/pair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, name, kind: "full", browser: true }),
  }).catch(() => null);
  if (!res) throw new ApiError(0, "Cicada isn't answering. Is the backend running?");
  const data = await res.json().catch(() => null);
  if (!res.ok || !data || !data.token) throw new ApiError(res.status, detailOf(data, res.status));
  localStorage.setItem(TOKEN_KEY, data.token);
  return data.device;
}

// A picture the API serves behind the token, as an object URL an <img> can show (`img-src blob:`).
const pictures = new Map();
export async function picture(path) {
  if (pictures.has(path)) return pictures.get(path);
  const pending = request("GET", path, { raw: true })
    .then((res) => (res.ok ? res.blob() : null))
    .then((blob) => (blob && blob.type.startsWith("image/") ? URL.createObjectURL(blob) : null))
    .catch(() => null);
  pictures.set(path, pending);
  return pending;
}
