// G260 S4 (owner 2026-12-05) — Graph › Map: every save on one zoomable canvas, one area per source (until his own
// groups exist, G260 S5), each area sized by how many saves it holds, its saves inside in the order the app sends.
// A separate canvas from graph.js: no force layout, nothing of the graph's rules touched.
//
// The app sends the rows (`setData`), the theme, the selected save and its look-alikes (`setSelected`, `setRings`);
// the page sends back `ready`, `select` (a save tapped), `background` (empty canvas tapped) and `escape`.
// Pictures load from `cicada-pic://local/<api path>`, the app's own scheme handler: a small square copy of the picture
// Cicada stores, never a provider URL. Only tiles on screen and big enough to show a picture ask for one, at most
// `MAX_LOADS` at a time, so a bank of thousands of saves costs only what is looked at.
//
// Frame budget: nothing animates at rest. A frame is drawn only when something changed (a pan, a zoom, a picture
// arriving, the gather), and it draws only the areas and tile rows inside the view.
"use strict";

const canvas = document.getElementById("map");
const ctx = canvas.getContext("2d");
const post = (msg) => { try { window.webkit.messageHandlers.map.postMessage(msg); } catch (e) { /* offscreen */ } };

const MAX_LOADS = 10;
const CACHE_MAX = 3000;
const PICTURE_MIN_PX = 14;
const ROUND_MIN_PX = 56;        // below it a tile's corners are a pixel or two: drawn square, no clip      // a tile smaller than this on screen draws its tint, never asks for a picture
const HEADER_WU = 24;           // an area's name band, in world units at the fitted zoom
const AREA_GAP = 10;
const PAD = 16;
const GATHER_MS = 240;          // DR-61: under the 300 ms ceiling; 0 with Reduce Motion

const THEMES = {
  dark: { text: "rgba(255,255,255,0.92)", dim: "rgba(255,255,255,0.50)", panel: "rgba(255,255,255,0.035)",
          ring: "rgba(255,255,255,0.09)", tile: "rgba(255,255,255,0.07)", veil: "rgba(22,22,24,0.72)",
          selected: "rgba(255,255,255,0.80)", tipBg: "rgba(40,40,44,0.96)", tipRing: "rgba(255,255,255,0.12)" },
  light: { text: "rgba(0,0,0,0.86)", dim: "rgba(0,0,0,0.48)", panel: "rgba(0,0,0,0.025)",
           ring: "rgba(0,0,0,0.08)", tile: "rgba(0,0,0,0.06)", veil: "rgba(246,246,247,0.74)",
           selected: "rgba(0,0,0,0.66)", tipBg: "rgba(255,255,255,0.98)", tipRing: "rgba(0,0,0,0.10)" },
};
let theme = THEMES.dark;

// --------------------------------------------------------------------------- state

let rows = [];          // [{id, t, s, p, a}] a = area index
let areas = [];        // [{id, label, count, x, y, w, h, cx, cy, cols, step, size, first, n}]
let indexOf = new Map();
let cam = { x: 0, y: 0, k: 1 };
let fitK = 1;
let viewW = 0, viewH = 0, dpr = 1;
let active = true;
let reduceMotion = false;
let selected = null;   // row index
let rings = [];        // row indices of the selected save's look-alikes
let gatherStart = 0;
let hover = null;      // {i, x, y}
let dirty = true;
let pending = false;

const pictures = new Map();   // id -> {img, ok, loading, used}
let loading = 0;
let wanted = [];

// --------------------------------------------------------------------------- layout

function hashTint(s) {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return Math.abs(h) % 360;
}

// Squarified treemap (Bruls et al.): areas keep near-square shapes, so a source's saves read as one block.
function squarify(items, x, y, w, h) {
  const total = items.reduce((a, b) => a + b.weight, 0);
  if (!total) return;
  const scale = (w * h) / total;
  const queue = items.map((it) => ({ it, area: it.weight * scale }));
  let rect = { x, y, w, h };
  while (queue.length) {
    const side = Math.min(rect.w, rect.h);
    const row = [queue.shift()];
    const worst = (r) => {
      const s = r.reduce((a, b) => a + b.area, 0);
      const max = Math.max(...r.map((q) => q.area)), min = Math.min(...r.map((q) => q.area));
      return Math.max((side * side * max) / (s * s), (s * s) / (side * side * min));
    };
    while (queue.length && worst(row.concat(queue[0])) <= worst(row)) row.push(queue.shift());
    const sum = row.reduce((a, b) => a + b.area, 0);
    const thick = sum / side;
    let off = 0;
    for (const q of row) {
      const len = q.area / thick;
      if (rect.w >= rect.h) Object.assign(q.it, { x: rect.x, y: rect.y + off, w: thick, h: len });
      else Object.assign(q.it, { x: rect.x + off, y: rect.y, w: len, h: thick });
      off += len;
    }
    if (rect.w >= rect.h) rect = { x: rect.x + thick, y: rect.y, w: rect.w - thick, h: rect.h };
    else rect = { x: rect.x, y: rect.y + thick, w: rect.w, h: rect.h - thick };
  }
}

// The biggest square tile that fits `n` tiles in a w×h box, with its column count.
function tiles(n, w, h) {
  let best = { cols: 1, s: 0 };
  const lo = Math.max(1, Math.floor(Math.sqrt((n * w) / Math.max(h, 1))) - 2);
  for (let cols = lo; cols <= Math.min(n, lo + 6); cols++) {
    const s = Math.min(w / cols, h / Math.ceil(n / cols));
    if (s > best.s) best = { cols, s };
  }
  return best;
}

function layout() {
  if (!areas.length || !viewW) return;
  const W = viewW, H = viewH;
  for (const a of areas) a.weight = a.n + Math.sqrt(a.n) * 2 + 8;   // room for the name band on a small area
  squarify(areas, PAD, PAD, W - PAD * 2, H - PAD * 2);
  for (const a of areas) {
    const x = a.x + AREA_GAP / 2, y = a.y + AREA_GAP / 2, w = Math.max(a.w - AREA_GAP, 1), h = Math.max(a.h - AREA_GAP, 1);
    Object.assign(a, { x, y, w, h });
    const header = Math.min(HEADER_WU, h * 0.3);
    const inner = 6;
    const t = tiles(a.n, w - inner * 2, h - header - inner);
    a.cols = t.cols;
    a.step = t.s;
    a.size = t.s * 0.92;
    a.cx = x + inner + (w - inner * 2 - t.cols * t.s) / 2;
    a.cy = y + header;
    a.header = header;
  }
}

function fit(animate) {
  if (!viewW) return;
  fitK = 1;
  cam = { x: 0, y: 0, k: 1 };
  if (animate !== false) draw();
}

// --------------------------------------------------------------------------- the app's calls

window.setData = function (json) {
  const data = typeof json === "string" ? JSON.parse(json) : json;
  const keepSelected = selected != null ? rows[selected]?.id : null;
  rows = [];
  areas = [];
  indexOf = new Map();
  for (const area of data.areas || []) {
    const a = { id: area.id, label: area.label, count: area.count || area.rows.length, first: rows.length,
                n: area.rows.length, tint: hashTint(area.id) };
    const ai = areas.length;
    for (const r of area.rows) {
      indexOf.set(r.id, rows.length);
      rows.push({ id: r.id, t: r.t || "", p: r.p || null, a: ai });
    }
    if (a.n) areas.push(a);
  }
  selected = keepSelected != null && indexOf.has(keepSelected) ? indexOf.get(keepSelected) : null;
  rings = [];
  hover = null;
  layout();
  if (data.refit) fit(false);
  draw();
};

window.setTheme = function (mode) { theme = THEMES[mode] || THEMES.dark; draw(); };
window.setActive = function (on) { active = !!on; if (active) draw(); };
window.setReduceMotion = function (on) { reduceMotion = !!on; };

window.setSelected = function (id) {
  const next = id != null && indexOf.has(id) ? indexOf.get(id) : null;
  if (next === selected) return;
  selected = next;
  rings = [];
  if (selected != null) reveal(selected);
  draw();
};

window.setRings = function (ids) {
  rings = (ids || []).map((id) => indexOf.get(id)).filter((i) => i != null && i !== selected).slice(0, 12);
  gatherStart = performance.now();
  draw();
};

window.zoomBy = function (f) { zoomAt(viewW / 2, viewH / 2, f); };
window.fitAll = function () { fit(); };

// A save picked elsewhere (Grid, Sources, the graph) is brought on screen if it is not, at a zoom where it is a picture.
function reveal(i) {
  const pos = tilePos(i);
  if (!pos) return;
  const sx = pos.x * cam.k + cam.x, sy = pos.y * cam.k + cam.y, ss = pos.s * cam.k;
  if (sx >= 0 && sy >= 0 && sx + ss <= viewW && sy + ss <= viewH && ss >= 28) return;
  const k = Math.max(cam.k, Math.min(fitK * 40, 64 / Math.max(pos.s, 0.01)));
  cam.k = k;
  cam.x = viewW / 2 - (pos.x + pos.s / 2) * k;
  cam.y = viewH / 2 - (pos.y + pos.s / 2) * k;
}

// --------------------------------------------------------------------------- geometry

function tilePos(i) {
  const r = rows[i];
  if (!r) return null;
  const a = areas[r.a];
  const j = i - a.first;
  const col = j % a.cols, row = Math.floor(j / a.cols);
  return { x: a.cx + col * a.step, y: a.cy + row * a.step, s: a.size };
}

function hit(sx, sy) {
  // A gathered look-alike first: it sits over the others.
  const g = gathered();
  for (let n = g.length - 1; n >= 0; n--) {
    const q = g[n];
    if (sx >= q.x && sx <= q.x + q.s && sy >= q.y && sy <= q.y + q.s) return q.i;
  }
  const wx = (sx - cam.x) / cam.k, wy = (sy - cam.y) / cam.k;
  for (const a of areas) {
    if (wx < a.x || wx > a.x + a.w || wy < a.cy || wy > a.y + a.h) continue;
    const col = Math.floor((wx - a.cx) / a.step), row = Math.floor((wy - a.cy) / a.step);
    if (col < 0 || col >= a.cols || row < 0) return null;
    const j = row * a.cols + col;
    if (j >= a.n) return null;
    const lx = wx - (a.cx + col * a.step), ly = wy - (a.cy + row * a.step);
    if (lx > a.size || ly > a.size) return null;
    return a.first + j;
  }
  return null;
}

// The look-alikes, gathered around the selected tile in screen space, eased in over GATHER_MS.
function gathered() {
  if (selected == null || !rings.length) return [];
  const c = tilePos(selected);
  if (!c) return [];
  const cs = c.s * cam.k;
  const cx = c.x * cam.k + cam.x + cs / 2, cy = c.y * cam.k + cam.y + cs / 2;
  const size = Math.max(36, Math.min(76, cs * 0.9));
  const radius = Math.max(cs * 0.5 + size * 0.95, 64);
  const dur = reduceMotion ? 0 : GATHER_MS;
  const t = dur ? Math.min(1, (performance.now() - gatherStart) / dur) : 1;
  const e = 1 - Math.pow(1 - t, 3);
  return rings.map((i, n) => {
    const angle = -Math.PI / 2 + (n / rings.length) * Math.PI * 2;
    const p = tilePos(i);
    const fx = p.x * cam.k + cam.x, fy = p.y * cam.k + cam.y, fs = p.s * cam.k;
    const tx = cx + Math.cos(angle) * radius - size / 2, ty = cy + Math.sin(angle) * radius - size / 2;
    return { i, x: fx + (tx - fx) * e, y: fy + (ty - fy) * e, s: fs + (size - fs) * e, done: t >= 1 };
  });
}

// --------------------------------------------------------------------------- pictures

function picture(i) {
  const r = rows[i];
  if (!r.p) return null;
  let entry = pictures.get(r.id);
  if (!entry) { entry = { img: null, ok: false, loading: false, used: 0 }; pictures.set(r.id, entry); }
  entry.used = performance.now();
  return entry;
}

function pump() {
  while (loading < MAX_LOADS && wanted.length) {
    const i = wanted.shift();
    const r = rows[i];
    const entry = r && pictures.get(r.id);
    if (!entry || entry.ok || entry.loading || entry.failed) continue;
    entry.loading = true;
    loading++;
    const img = new Image();
    img.onload = () => { entry.img = img; entry.ok = true; entry.loading = false; loading--; trim(); draw(); pump(); };
    img.onerror = () => { entry.failed = true; entry.loading = false; loading--; pump(); };
    img.src = "cicada-pic://local" + r.p;
  }
}

function trim() {
  if (pictures.size <= CACHE_MAX) return;
  const held = [...pictures.entries()].filter(([, e]) => e.ok).sort((a, b) => a[1].used - b[1].used);
  for (const [id] of held.slice(0, pictures.size - CACHE_MAX)) pictures.delete(id);
}

// --------------------------------------------------------------------------- drawing

function draw() {
  dirty = true;
  if (pending || !active) return;
  pending = true;
  requestAnimationFrame(frame);
}

function roundRect(x, y, w, h, r) {
  ctx.beginPath();
  ctx.roundRect ? ctx.roundRect(x, y, w, h, r) : ctx.rect(x, y, w, h);
}

function frame() {
  pending = false;
  if (!dirty || !active) return;
  dirty = false;
  const W = canvas.clientWidth, H = canvas.clientHeight;
  dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(W * dpr) || canvas.height !== Math.round(H * dpr)) {
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
  }
  if (W !== viewW || H !== viewH) {
    const first = !viewW;
    viewW = W; viewH = H;
    layout();
    if (first) fit(false);
    if (selected != null) reveal(selected);   // the card column opening narrowed the view: keep the save in it
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const k = cam.k;
  const vx0 = -cam.x / k, vy0 = -cam.y / k, vx1 = (W - cam.x) / k, vy1 = (H - cam.y) / k;
  const nextWanted = [];

  for (const a of areas) {
    if (a.x > vx1 || a.x + a.w < vx0 || a.y > vy1 || a.y + a.h < vy0) continue;
    const sx = a.x * k + cam.x, sy = a.y * k + cam.y, sw = a.w * k, sh = a.h * k;
    roundRect(sx, sy, sw, sh, Math.min(12, 8 * Math.sqrt(k)));
    ctx.fillStyle = theme.panel;
    ctx.fill();
    ctx.strokeStyle = theme.ring;   // DR-9: a ring, never a border
    ctx.lineWidth = 1;
    ctx.stroke();
    const band = a.header * k;
    if (band >= 11 && sw >= 48) {
      ctx.save();
      ctx.beginPath(); ctx.rect(sx, sy, sw, band); ctx.clip();
      const fs = Math.max(11, Math.min(15, band * 0.55));
      ctx.font = `600 ${fs}px -apple-system, system-ui`;
      ctx.fillStyle = theme.text;
      ctx.textBaseline = "middle";
      ctx.fillText(a.label, sx + 10, sy + band / 2);
      const lw = ctx.measureText(a.label).width;
      ctx.font = `400 ${fs}px -apple-system, system-ui`;
      ctx.fillStyle = theme.dim;
      ctx.fillText(" " + a.count.toLocaleString(), sx + 10 + lw, sy + band / 2);
      ctx.restore();
    }
    const size = a.size * k;
    const row0 = Math.max(0, Math.floor((vy0 - a.cy) / a.step));
    const row1 = Math.min(Math.ceil(a.n / a.cols), Math.ceil((vy1 - a.cy) / a.step) + 1);
    const col0 = Math.max(0, Math.floor((vx0 - a.cx) / a.step));
    const col1 = Math.min(a.cols, Math.ceil((vx1 - a.cx) / a.step) + 1);
    const radius = Math.min(6, size * 0.08);
    for (let row = row0; row < row1; row++) {
      for (let col = col0; col < col1; col++) {
        const j = row * a.cols + col;
        if (j >= a.n) break;
        const i = a.first + j;
        const tx = (a.cx + col * a.step) * k + cam.x, ty = (a.cy + row * a.step) * k + cam.y;
        drawTile(i, tx, ty, size, radius, a.tint, nextWanted);
      }
    }
  }

  // The gather: the rest steps back under a veil, the save and its look-alikes stay in front.
  if (selected != null) {
    const g = gathered();
    if (g.length) {
      ctx.fillStyle = theme.veil;
      ctx.fillRect(0, 0, W, H);
      const c = tilePos(selected);
      const cs = c.s * k, cx = c.x * k + cam.x, cy = c.y * k + cam.y;
      for (const q of g) {
        drawTile(q.i, q.x, q.y, q.s, Math.min(8, q.s * 0.1), areas[rows[q.i].a].tint, nextWanted, true);
      }
      drawTile(selected, cx, cy, cs, Math.min(8, cs * 0.1), areas[rows[selected].a].tint, nextWanted, true);
      if (g.some((q) => !q.done)) draw();
    }
    const c = tilePos(selected);
    if (c) {
      const cs = c.s * k;
      roundRect(c.x * k + cam.x - 2, c.y * k + cam.y - 2, cs + 4, cs + 4, Math.min(9, cs * 0.1) + 2);
      ctx.strokeStyle = theme.selected;   // DR-5: the selected ring is ink, never the accent
      ctx.lineWidth = 2;
      ctx.stroke();
    }
  }

  if (hover != null && rows[hover.i]) drawTip(rows[hover.i].t, hover.x, hover.y);

  wanted = nextWanted;
  pump();
}

function drawTile(i, x, y, size, radius, tint, nextWanted, ringed) {
  const entry = size >= PICTURE_MIN_PX ? picture(i) : null;
  if (entry && entry.ok) {
    // A clip per tile is the frame's dearest step; only a tile big enough to show its rounded corners pays for one.
    if (size >= ROUND_MIN_PX || ringed) {
      ctx.save();
      roundRect(x, y, size, size, radius);
      ctx.clip();
      ctx.drawImage(entry.img, x, y, size, size);
      ctx.restore();
    } else {
      ctx.drawImage(entry.img, x, y, size, size);
    }
  } else {
    roundRect(x, y, size, size, radius);
    ctx.fillStyle = `hsla(${tint}, 22%, 50%, 0.16)`;
    ctx.fill();
    if (entry && !entry.loading && !entry.failed) nextWanted.push(i);
  }
  if (ringed) {
    roundRect(x, y, size, size, radius);
    ctx.strokeStyle = theme.ring;
    ctx.lineWidth = 1;
    ctx.stroke();
  }
}

function drawTip(text, x, y) {
  if (!text) return;
  ctx.font = "500 12px -apple-system, system-ui";
  const t = text.length > 64 ? text.slice(0, 63) + "…" : text;
  const w = ctx.measureText(t).width + 16, h = 24;
  let tx = x + 12, ty = y + 14;
  if (tx + w > viewW - 4) tx = viewW - 4 - w;
  if (ty + h > viewH - 4) ty = y - h - 8;
  roundRect(tx, ty, w, h, 6);
  ctx.fillStyle = theme.tipBg;
  ctx.fill();
  ctx.strokeStyle = theme.tipRing;
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.fillStyle = theme.text;
  ctx.textBaseline = "middle";
  ctx.fillText(t, tx + 8, ty + h / 2);
}

// --------------------------------------------------------------------------- pointer

function clampCam() {
  cam.k = Math.max(fitK * 0.6, Math.min(fitK * 48, cam.k));
  const margin = 80;
  cam.x = Math.min(viewW - margin, Math.max(margin - viewW * cam.k, cam.x));
  cam.y = Math.min(viewH - margin, Math.max(margin - viewH * cam.k, cam.y));
}

function zoomAt(sx, sy, f) {
  const k0 = cam.k;
  cam.k = k0 * f;
  clampCam();
  const r = cam.k / k0;
  cam.x = sx - (sx - cam.x) * r;
  cam.y = sy - (sy - cam.y) * r;
  clampCam();
  draw();
}

canvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  hover = null;
  if (e.ctrlKey) {
    zoomAt(e.offsetX, e.offsetY, Math.exp(-e.deltaY * 0.012));   // a pinch
  } else {
    cam.x -= e.deltaX;
    cam.y -= e.deltaY;
    clampCam();
    draw();
  }
}, { passive: false });

// Pointer events with capture, as graph.js has them: a drag pans, a press without moving taps.
let drag = null;
canvas.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  drag = { x: e.clientX, y: e.clientY, cx: cam.x, cy: cam.y, moved: false, id: e.pointerId };
  try { canvas.setPointerCapture(e.pointerId); } catch (err) { /* a synthetic event */ }
});
canvas.addEventListener("pointermove", (e) => {
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) > 3) { drag.moved = true; canvas.classList.add("dragging"); hover = null; }
    if (drag.moved) { cam.x = drag.cx + dx; cam.y = drag.cy + dy; clampCam(); draw(); }
    return;
  }
  const rect = canvas.getBoundingClientRect();
  const sx = e.clientX - rect.left, sy = e.clientY - rect.top;
  const i = hit(sx, sy);
  const next = i == null ? null : { i, x: sx, y: sy };
  if (next || hover) { hover = next; canvas.style.cursor = next ? "pointer" : "default"; draw(); }
});
function release(e, tap) {
  if (!drag) return;
  const wasDrag = drag.moved;
  try { canvas.releasePointerCapture(drag.id); } catch (err) { /* already released */ }
  drag = null;
  canvas.classList.remove("dragging");
  if (wasDrag || !tap) return;
  const rect = canvas.getBoundingClientRect();
  const i = hit(e.clientX - rect.left, e.clientY - rect.top);
  if (i == null) post({ type: "background" });
  else post({ type: "select", id: rows[i].id });
}
canvas.addEventListener("pointerup", (e) => release(e, true));
canvas.addEventListener("pointercancel", (e) => release(e, false));

// A trackpad pinch: WebKit on the Mac sends gesture events (graph.js's own path), and ctrl+wheel elsewhere.
let gesture = null;
canvas.addEventListener("gesturestart", (e) => { e.preventDefault(); gesture = { scale: 1 }; });
canvas.addEventListener("gesturechange", (e) => {
  e.preventDefault();
  if (!gesture) return;
  const f = e.scale / gesture.scale;
  gesture.scale = e.scale;
  const rect = canvas.getBoundingClientRect();
  zoomAt(e.clientX - rect.left, e.clientY - rect.top, f);
});
canvas.addEventListener("gestureend", (e) => { e.preventDefault(); gesture = null; });
canvas.addEventListener("mouseleave", () => { if (hover) { hover = null; draw(); } });
canvas.addEventListener("dblclick", (e) => { if (hit(e.offsetX, e.offsetY) == null) zoomAt(e.offsetX, e.offsetY, 2); });
window.addEventListener("keydown", (e) => { if (e.key === "Escape") post({ type: "escape" }); });
window.addEventListener("resize", () => draw());

post({ type: "ready" });
