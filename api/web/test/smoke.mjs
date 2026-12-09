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
