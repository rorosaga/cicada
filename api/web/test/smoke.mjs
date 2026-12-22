// G187: drive the web UI in a headless browser and save shots. Run by smoke.py: node smoke.mjs <base> <code> <outdir>
// playwright-core is resolved from SMOKE_NODE_MODULES (CI installs it there; nothing is added to the repo).
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import path from "node:path";

const [base, code, out] = process.argv.slice(2);
const modules = process.env.SMOKE_NODE_MODULES;
if (!base || !code || !out || !modules) {
  console.error("usage: SMOKE_NODE_MODULES=<dir with playwright-core> node smoke.mjs <base> <code> <outdir>");
  process.exit(2);
}
const { chromium } = createRequire(path.join(modules, "noop.js"))("playwright-core");
// Edge first on Windows, then Chrome: headless Edge exits at once on some runner images.
const channels = process.env.SMOKE_BROWSER ? [process.env.SMOKE_BROWSER]
  : process.platform === "win32" ? ["msedge", "chrome"] : ["chrome"];
let browser = null;
for (const channel of channels) {
  try {
    browser = await chromium.launch({ channel, headless: true });
    console.log(`browser: ${channel} ${browser.version()}`);
    break;
  } catch (err) {
    console.error(`${channel} did not start: ${String(err.message).split("\n")[0]}`);
  }
}
if (!browser) process.exit(1);
const failures = [];
try {
  for (const scheme of ["light", "dark"]) {
    const context = await browser.newContext({ viewport: { width: 1280, height: 800 }, colorScheme: scheme,
      deviceScaleFactor: 2 });
    const page = await context.newPage();
    page.on("pageerror", (err) => failures.push(`${scheme}: ${err.message}`));
    page.on("console", (msg) => { if (msg.type() === "error") failures.push(`${scheme} console: ${msg.text()}`); });
    const shot = (name) => page.screenshot({ path: path.join(out, `${name}-${scheme}.png`) });

    await page.goto(`${base}/ui/`);
    if (scheme === "light") {
      await page.getByLabel("Pairing code").fill(code.toLowerCase());
      await shot("1-pair");
      await page.getByRole("button", { name: "Connect" }).click();
    } else {
      // A second browser: the same token, carried over as the first browser would keep it.
      await page.evaluate((t) => localStorage.setItem("cicada.webui.token", t), globalThis.__token);
      await page.reload();
    }
    await page.getByLabel("Ask your memory").waitFor();
    if (scheme === "light") globalThis.__token = await page.evaluate(() => localStorage.getItem("cicada.webui.token"));
    await shot("2-chat-empty");

    await page.goto(`${base}/ui/#/search?q=alpha`);
    await page.locator(".row-title", { hasText: "Alpha Project" }).first().waitFor();
    await shot("3-search");

    await page.locator("a.row", { hasText: "Alpha Project" }).first().click();
    await page.locator(".page-head h1", { hasText: "Alpha Project" }).waitFor();
    const wikilinks = await page.locator(".article a.wikilink").count();
    assert.ok(wikilinks >= 2, `the article's wikilinks render as links (${wikilinks})`);
    await page.locator(".chip", { hasText: "Bob Example" }).waitFor();
    assert.ok(!/\bnull\b|undefined/.test(await page.locator(".page-body").innerText()), "no empty block prints a word");
    await shot("4-page");

    await page.locator(".article a.wikilink", { hasText: /Bob/ }).first().click();
    await page.locator(".page-head h1", { hasText: "Bob Example" }).waitFor();

    // A very long page (G290): the facts beside it open a part at a time, newest first, until every one is shown.
    await page.goto(`${base}/ui/#/page/garden-frame`);
    await page.getByRole("button", { name: "220 older facts" }).click();
    await page.getByRole("button", { name: "20 more" }).click();
    await page.getByText("Part 000 of the garden frame").waitFor();

    // The graph: the Mac app's graph.js in its frame, fed /graph. A click on a node opens its page beside the canvas.
    await page.goto(`${base}/ui/#/graph`);
    await page.locator(".graph-status").waitFor({ state: "hidden", timeout: 30000 });
    const graph = page.frameLocator(".graph-frame");
    await graph.locator("canvas#graph").waitFor();
    await page.waitForTimeout(4000); // let the layout settle before the shot
    await shot("6-graph");
    const frame = page.frames().find((f) => f.url().endsWith("/ui/graph.html"));
    assert.ok(frame, "the graph's frame loaded");
    const spot = await frame.evaluate(() => {
      const n = nodes.find((m) => m.id === "alpha-project") || nodes[0];
      return n ? { id: n.id, x: n.x * transform.k + transform.x, y: n.y * transform.k + transform.y } : null;
    });
    assert.ok(spot, `the graph drew nodes`);
    const box = await page.locator(".graph-frame").boundingBox();
    await page.mouse.click(box.x + spot.x, box.y + spot.y);
    await page.locator(".graph-panel .page-head h1").waitFor({ timeout: 15000 });
    assert.ok(page.url().endsWith(`#/graph/${encodeURIComponent(spot.id)}`), `the page opens beside the graph (${page.url()})`);
    await page.waitForTimeout(600);
    await shot("7-graph-page");
    await page.keyboard.press("Escape");
    await page.locator(".graph-panel").waitFor({ state: "hidden" });

    // Questions: one tap holds the answer with Undo; Undo brings the question back, untouched.
    await page.goto(`${base}/ui/#/inbox`);
    await page.locator(".inbox-q").first().waitFor({ timeout: 15000 });
    await shot("8-questions");
    const firstTap = page.locator(".inbox-q-taps .button").first();
    await firstTap.click();
    await page.locator(".inbox-q-noted").waitFor();
    await page.getByRole("button", { name: "Undo" }).click();
    await page.locator(".inbox-q-line").first().waitFor();

    await page.goto(`${base}/ui/#/sources`);
    await page.locator(".source").first().waitFor({ timeout: 15000 });
    await shot("9-sources");

    await page.getByRole("button", { name: "Settings" }).click();
    await page.locator("dialog.settings .settings-row").first().waitFor({ timeout: 15000 });
    await shot("10-settings");
    await page.keyboard.press("Escape");
    await page.locator("dialog.settings").waitFor({ state: "detached" });

    await page.goto(`${base}/ui/#/chat`);
    await page.getByLabel("Ask your memory").fill("Who works on Alpha Project with me?");
    await page.keyboard.press("Enter");
    await page.locator(".turn .answer:not(.pending)").first().waitFor({ timeout: 120000 });
    await shot("5-chat-answer");
    await context.close();
  }
} finally {
  await browser.close();
}
const real = failures.filter((f) => !/favicon/.test(f));
if (real.length) {
  console.error(real.join("\n"));
  process.exit(1);
}
console.log(`web UI smoke passed; shots in ${out}`);
