// node --test api/web/test : a day as the browser's page says it (DR-58). No dependencies.
import assert from "node:assert/strict";
import { test } from "node:test";

import { shortDate } from "../dom.js";

const now = new Date("2026-12-22T12:00:00");

test("English says the month, then the day with its ending, in every region", () => {
  const odd = { 1: "st", 2: "nd", 3: "rd", 21: "st", 22: "nd", 23: "rd", 31: "st" };
  for (const language of ["en-US", "en-GB", "en"]) {
    for (let n = 1; n <= 31; n += 1) {
      assert.equal(shortDate(`2026-05-${String(n).padStart(2, "0")}`, { now, language }), `May ${n}${odd[n] || "th"}`);
    }
    assert.equal(shortDate("2025-05-17", { now, language }), "May 17th, 2025");
  }
});

test("another language keeps its own form, and what is not a day is nothing", () => {
  assert.equal(shortDate("2026-05-17", { now, language: "es-ES" }), "17 may");
  assert.equal(shortDate("soon", { now }), "");
  assert.equal(shortDate("", { now }), "");
});
