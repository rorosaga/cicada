#!/usr/bin/env node
//
// Owner 2026-12-01: "the zooming out and zooming in should be way smoother". Run it with:
//
//     node app/CicadaApp/Tests/graph/graph-zoom.test.js
//
// Loads the real graph.js and d3 (graph-physics-harness.js) on the owner's bank shape and checks what made zooming
// stutter stays fixed: a zoomed-in frame measures a handful of label texts, not every link's (the edge-label pass was
// ~1 s a frame in WebKit past ZOOM_EDGE_LABELS), and draws only what reaches the view; a mouse wheel's notch and the
// − and + buttons glide instead of jumping, a pinch applies at once, and WebKit's own pinch events drive the scale; an
// open list's members are sized as every other node is (owner 2026-12-01).
"use strict";
// d3-zoom's default extent asks whether the node is an SVG element; the stub canvas is none.
globalThis.SVGElement = globalThis.SVGElement || function SVGElement() {};
const harness = require("./graph-physics-harness.js");
const { bankShaped1015, coldOpen } = require("./graph-bank-shape.js");

let failed = 0;
function check(name, ok, detail = "") {
    console.log(`${ok ? "PASS" : "FAIL"} ${name}${detail ? "  [" + detail + "]" : ""}`);
    if (!ok) failed += 1;
}

// A canvas whose 2d context counts what a frame asks of it, and whose listeners can be fired.
function countingCanvas() {
    const counts = {};
    const listeners = {};
    const noop = () => {};
    const ctx = new Proxy({}, {
        get: (t, k) => {
            if (typeof k !== "string") return undefined;
            if (k === "canvas") return canvas;
            if (k === "measureText") return (s) => { counts.measureText = (counts.measureText || 0) + 1; return { width: String(s).length * 6 }; };
            if (k === "createLinearGradient" || k === "createRadialGradient") return () => ({ addColorStop: noop });
            if (k in t) return t[k];
            return () => { counts[k] = (counts[k] || 0) + 1; };
        },
        set: (t, k, v) => { t[k] = v; return true; },
    });
    const canvas = {
        clientWidth: 1200, clientHeight: 800, width: 1200, height: 800,
        style: { setProperty: noop }, classList: { add: noop, remove: noop },
        getContext: () => ctx,
        addEventListener: (type, fn) => { (listeners[type] = listeners[type] || []).push(fn); },
        removeEventListener: (type, fn) => { listeners[type] = (listeners[type] || []).filter(f => f !== fn); },
        getBoundingClientRect: () => ({ left: 0, top: 0, width: 1200, height: 800 }),
    };
    return { canvas, counts, listeners, reset: () => { for (const k in counts) delete counts[k]; } };
}

function fire(c, type, ev) {
    const e = Object.assign({ type, preventDefault() {}, clientX: 600, clientY: 400 }, ev);
    for (const fn of c.listeners[type] || []) fn(e);
}

// ---- the owner's bank shape, laid out, zoom wired as init() wires it
const c = countingCanvas();
const { h } = coldOpen(harness, 7, { graph: bankShaped1015(7), canvas: c.canvas });
h.get("currentZoom = makeZoom(); d3.select(canvas).call(currentZoom); wireZoomInput(); graphActive = true");
const nodes = h.get("visibleNodes.length"), links = h.get("visibleLinks.length");

// ---- a zoomed-in frame
h.get("(() => { const o = visibleNodes.find(n => n.id === 'owner'); d3.select(canvas).call(currentZoom.transform, d3.zoomIdentity.translate(600, 400).scale(3).translate(-o.x, -o.y)); })()");
h.get("draw()");            // fills the label width cache
c.reset();
h.get("draw()");
const onScreen = h.get("visibleNodes.filter(n => { const k = transform.k, x = n.x * k + transform.x, y = n.y * k + transform.y; return x > -40 && x < width + 40 && y > -40 && y < height + 40; }).length");
check("zoomed in, a frame measures a few texts, not every link's label", (c.counts.measureText || 0) < 50,
      `${c.counts.measureText || 0} measures, ${links} links`);
check("zoomed in, edge and page names stay within their budgets", (c.counts.fillText || 0) <= h.get("EDGE_LABEL_BUDGET + LABEL_BUDGET + 1"),
      `${c.counts.fillText || 0} names`);
check("zoomed in, only the dots that reach the view are drawn", (c.counts.arc || 0) < nodes / 2 && (c.counts.arc || 0) >= onScreen,
      `${c.counts.arc || 0} arcs, ${onScreen} on screen, ${nodes} nodes`);
check("zoomed in, links wholly past one edge are not drawn", (c.counts.lineTo || 0) < links / 2, `${c.counts.lineTo || 0} of ${links}`);

// ---- at the fit zoom nothing is culled away
h.get("d3.select(canvas).call(currentZoom.transform, transformForNodes(visibleNodes, 60))");
c.reset();
h.get("draw()");
check("at the fit zoom every dot still draws", (c.counts.arc || 0) >= nodes, `${c.counts.arc || 0} arcs, ${nodes} nodes`);

// ---- the wheel
const k = () => h.get("transform.k");
const frames = (n) => { for (let i = 0; i < n; i++) { h.clock.now += 16.7; h.pumpFrame(); } };
{
    const k0 = k();
    fire(c, "wheel", { deltaY: -3, deltaMode: 0, ctrlKey: true });
    check("a pinch (ctrl-wheel) applies at once", Math.abs(Math.log2(k() / k0) - 0.06) < 1e-6, `${Math.log2(k() / k0)}`);
    frames(30);
    const k1 = k();
    fire(c, "wheel", { deltaY: -100, deltaMode: 0, ctrlKey: false });
    check("a wheel notch does not jump in the event", k() === k1);
    const steps = [];
    let prev = k();
    for (let i = 0; i < 40; i++) { frames(1); steps.push(Math.log2(k() / prev)); prev = k(); }
    const landed = Math.log2(k() / k1);
    check("a wheel notch glides to d3-zoom's own step", Math.abs(landed - 0.2) < 0.005, `${landed.toFixed(4)}`);
    check("the glide never jumps more than half the notch in a frame", Math.max(...steps) < 0.1 && steps.every(s => s >= 0),
          steps.slice(0, 5).map(s => s.toFixed(3)).join(" "));
}
{
    const k0 = k();
    h.get("zoomIn(); zoomIn()");
    frames(60);
    check("two quick + clicks add up to one octave", Math.abs(Math.log2(k() / k0) - 1) < 0.01, `${Math.log2(k() / k0).toFixed(3)}`);
    h.get("zoomOut(); zoomOut()");
    frames(60);
    check("− undoes + exactly", Math.abs(Math.log2(k() / k0)) < 0.01, `${Math.log2(k() / k0).toFixed(3)}`);
}
{
    const k0 = k();
    fire(c, "wheel", { deltaY: -100, deltaMode: 0 });
    fire(c, "pointerdown", {});
    frames(10);
    check("a press stops the glide", k() === k0);
}
{
    const k0 = k();
    fire(c, "gesturestart", { scale: 1 });
    fire(c, "gesturechange", { scale: 1.5 });
    fire(c, "wheel", { deltaY: -3, deltaMode: 0, ctrlKey: true });   // WebKit may send both: the gesture wins
    check("WebKit's pinch gesture drives the scale, once", Math.abs(k() / k0 - 1.5) < 1e-6, `${(k() / k0).toFixed(4)}`);
    fire(c, "gestureend", { scale: 1.5 });
}

// ---- an open list's members are sized like every other node
{
    const c2 = countingCanvas();
    const h2 = harness.loadGraph({ frames: true, canvas: c2.canvas });
    const nodes = [{ id: "page-0", name: "Page 0", type: "concept", status: "active", confidence: 0.7 }];
    const ids = [];
    for (let i = 0; i < 60; i++) {
        ids.push("item-" + i);
        nodes.push({ id: "item-" + i, name: "Item " + i, type: "media", status: "active", confidence: 0.3 + (i % 7) / 10,
                     degree: (i * 13) % 40, quiet: true });
    }
    h2.call("updateGraph", { nodes, links: [], bubbles: [{ id: "list:x", name: "Example list", kindNoun: "posts", count: 60, members: ids, folders: [], outside: [] }] });
    h2.runUntilStop(600);
    h2.get("openBubble('list:x', { animate: false })");
    const sizes = h2.get("openLayout.members.map(n => [n._packedR, Math.max(0.6, sizeScale * baseRadius(n))])");
    check("an open list's members differ in size", new Set(sizes.map(s => s[0].toFixed(4))).size > 5, `${new Set(sizes.map(s => s[0].toFixed(4))).size} sizes`);
    check("each member is sized as a graph node is", sizes.every(([a, b]) => Math.abs(a - b) < 1e-9));
    check("no member overlaps another", h2.get(`(() => { const m = openLayout.members; for (let i = 0; i < m.length; i++) for (let j = i + 1; j < m.length; j++)
        if (Math.hypot(m[i].x - m[j].x, m[i].y - m[j].y) < m[i]._packedR + m[j]._packedR - 1e-6) return false; return true; })()`));
}

console.log(failed ? `\n${failed} graph zoom check(s) FAILED.` : "\nAll graph zoom checks passed.");
process.exit(failed ? 1 : 0);
