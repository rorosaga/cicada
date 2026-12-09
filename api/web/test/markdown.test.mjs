// node --test api/web/test : the web UI's Markdown renderer (G187). No dependencies.
import assert from "node:assert/strict";
import { test } from "node:test";

import { escapeHtml, insertMarkers, plain, render, slugName } from "../markdown.js";

test("every tag in the input is text, never markup", () => {
  const html = render('<script>alert(1)</script> and <img src=x onerror="x()">');
  assert.ok(!html.includes("<script"));
  assert.ok(!html.includes("<img"));
  assert.ok(html.includes("&lt;script&gt;"));
});

test("only web and mail links become links", () => {
  assert.match(render("[site](https://example.org/a_b_c)"), /<a href="https:\/\/example.org\/a_b_c" target="_blank" rel="noopener noreferrer">site<\/a>/);
  assert.ok(!render("[x](javascript:alert(1))").includes("<a"));
  assert.ok(!render('[x](https://e.org/"onmouseover="y)').includes('"onmouseover'));
});

test("emphasis never runs inside a link", () => {
  const html = render("see [here](https://example.org/_a_/) and _this_");
  assert.ok(html.includes('href="https://example.org/_a_/"'));
  assert.ok(html.includes("<em>this</em>"));
});

test("wikilinks render as names linking to the page (DR-56)", () => {
  assert.equal(render("met [[bob-example]]"), '<p>met <a class="wikilink" href="#/page/bob-example">Bob example</a></p>');
  assert.match(render("[[bob-example|Bob]]"), />Bob<\/a>/);
  assert.match(render("[[alpha-project]]", { names: { "alpha-project": "Alpha <Project>" } }), />Alpha &lt;Project&gt;<\/a>/);
});

test("a leading heading that repeats the title is left out (DR-38)", () => {
  assert.equal(render("# Alpha Place\n\nText.", { dropTitle: "Alpha Place" }), "<p>Text.</p>");
  assert.equal(render("## Later\n\nText.", { dropTitle: "Alpha Place" }), "<h3>Later</h3>\n<p>Text.</p>");
});

test("lists, quotes and code", () => {
  assert.equal(render("- one\n- two"), "<ul><li>one</li><li>two</li></ul>");
  assert.equal(render("1. one\n2. two"), "<ol><li>one</li><li>two</li></ol>");
  assert.equal(render("> said"), "<blockquote>said</blockquote>");
  assert.equal(render("```\n<b>x</b>\n```"), "<pre><code>&lt;b&gt;x&lt;/b&gt;</code></pre>");
  assert.equal(render("use `a_b_c` here"), "<p>use <code>a_b_c</code> here</p>");
});

test("citation markers land at code-point offsets, past an emoji too (DR-80)", () => {
  const text = "😀 Alpha. Beta.";
  const marked = insertMarkers(text, [[8, 1], [14, [2, 3]], [99, 4]]);
  const html = render(marked, { refs: { 1: "Studio plan" } });
  assert.equal(html, '<p>😀 Alpha.<sup class="cite" title="Studio plan">1</sup> Beta.<sup class="cite">2</sup><sup class="cite">3</sup></p>');
});

test("plain text for snippets", () => {
  assert.equal(plain("# Head\n- **bold** [[bob-example]] [x](https://e.org)"), "Head bold Bob example x");
  assert.equal(plain("Text. ## Where it stands - The first build"), "Text. Where it stands The first build");
  assert.equal(slugName("alpha-project"), "Alpha project");
  assert.equal(escapeHtml(`'"&`), "&#39;&quot;&amp;");
});
