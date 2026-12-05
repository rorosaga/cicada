// The graph canvas in light mode (Track P, recent-work #1). `graph.js` baked
// the dark palette into every drawn colour — node labels "#ECEDF2", tooltip
// grounds "rgba(14, 15, 20, …)", contextless edges "#262A33" — while the
// canvas itself is transparent (index.html:11) and PR #49/#60 shipped a real
// Light mode. Flip to Light and the product's front door had unreadable
// labels on near-black cards floating over a light window.
//
// Two invariants, both cheap: every key resolves in BOTH palettes (a half-
// filled table is a mid-draw `undefined` fillStyle, i.e. a silently black
// canvas), and an unknown mode falls back rather than throwing.
//
// G109 rule, restated: a theme change is a REPAINT. `setTheme` must never
// touch the simulation — no `alpha`, no `alphaTarget`, no `restart()`. The
// release path never bumps alpha, and a colour swap is not even a release.
const assert = require("assert");
const { loadGraph, synthetic, SIZES } = require("./graph-physics-harness");

const { sandbox, get, call } = loadGraph();
call("updateGraph", synthetic(SIZES.small));
const sim = get("simulation");
sim.stop();
for (let t = 0; t < 60; t++) sim.tick();

const palettes = get("PALETTES");
const modes = Object.keys(palettes);
assert.deepStrictEqual(modes.sort(), ["dark", "light"], "exactly two palettes");

const keys = Object.keys(palettes.dark).sort();
assert.ok(keys.length >= 7, `expected the full palette, got ${keys.join(",")}`);
for (const mode of modes) {
    assert.deepStrictEqual(Object.keys(palettes[mode]).sort(), keys, `${mode} is missing a key`);
    for (const k of keys) {
        const v = palettes[mode][k];
        assert.ok(typeof v === "string" && v.length > 0, `${mode}.${k} must be a colour string`);
        assert.ok(/^(#|rgba?\()/.test(v), `${mode}.${k} is not a CSS colour: ${v}`);
    }
}
assert.notDeepStrictEqual(palettes.dark, palettes.light, "the two palettes must actually differ");
// Direction D (DS-1) — every neutral moved to graphite: the plate is `bgBase` (#111213) and
// the light label is `textPrimary` (#141415). The Swift side (GraphPaletteTwinTests) holds
// every `// = Dark.x` twin to the theme; these two pins keep this file honest on its own.
assert.ok(palettes.dark.plate.startsWith("rgba(17, 18, 19,"),
          `the dark plate is not the graphite base: ${palettes.dark.plate}`);
assert.strictEqual(palettes.light.label, "#141415", "the light label is not Light.textPrimary");

// Default is dark (what the page loads with, before Swift pushes anything).
assert.strictEqual(get("PALETTE"), palettes.dark);

sandbox.setTheme("light");
assert.strictEqual(get("PALETTE"), palettes.light);
assert.strictEqual(get("themeMode"), "light");

// Unknown / null / undefined fall back to dark instead of throwing mid-draw.
sandbox.setTheme("solarized");
assert.strictEqual(get("PALETTE"), palettes.dark, "an unknown mode falls back to dark");
sandbox.setTheme(null);
assert.strictEqual(get("PALETTE"), palettes.dark);

// A contextless edge takes the palette's edge colour, in both modes.
sandbox.setTheme("light");
assert.strictEqual(get("contextColor(null)"), palettes.light.edge);
sandbox.setTheme("dark");
assert.strictEqual(get("contextColor(null)"), palettes.dark.edge);
// A CONTEXT-coloured edge is identity, not theme — unchanged by the flip.
const before = get("contextColor('engineering')");
sandbox.setTheme("light");
assert.strictEqual(get("contextColor('engineering')"), before);

// R10: repaint only. Alpha is untouched across a flip.
sandbox.setTheme("dark");
const alphaBefore = sim.alpha();
sandbox.setTheme("light");
sandbox.setTheme("dark");
assert.strictEqual(sim.alpha(), alphaBefore, "a theme change must never reheat the simulation");

// G261 (DR-83): a theme sends its own colours with the mode. Known keys with CSS
// colours are taken over the mode's table; unknown keys and non-colours are dropped.
sandbox.setTheme("dark", { label: "#F1F6FB", edge: "#2D3439", bogus: "#000000", plate: "url(x)" });
assert.strictEqual(get("PALETTE").label, "#F1F6FB");
assert.strictEqual(get("PALETTE").edge, "#2D3439");
assert.strictEqual(get("PALETTE").plate, palettes.dark.plate, "a non-colour value is dropped");
assert.strictEqual(get("PALETTE").bogus, undefined, "an unknown key is dropped");
assert.strictEqual(get("contextColor(null)"), "#2D3439", "a contextless edge takes the theme's edge");
assert.strictEqual(palettes.dark.label, "#F5F5F6", "the overrides never write into the default table");
// Back to the bare mode: the default table itself, not a copy.
sandbox.setTheme("dark");
assert.strictEqual(get("PALETTE"), palettes.dark);
// Every key of the mode survives an override (no undefined fillStyle).
sandbox.setTheme("light", { label: "#19130B" });
for (const k of keys) assert.ok(typeof get("PALETTE")[k] === "string", `light override lost ${k}`);
const alphaTheme = sim.alpha();
sandbox.setTheme("dark", { label: "#F1F6FB" });
assert.strictEqual(sim.alpha(), alphaTheme, "a theme change must never reheat the simulation");

console.log("All graph theme checks passed.");
