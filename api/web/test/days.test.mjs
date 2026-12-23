// node --test api/web/test : days in an answer, in words (DR-58). The same cases as test_day_words.py. No dependencies.
import assert from "node:assert/strict";
import { test } from "node:test";

import { inAnswer } from "../days.js";

const now = new Date(2026, 11, 22, 12);
const read = (text) => inAnswer(text, { now });

test("an answer says every day one way, and a day already in words is left alone", () => {
  for (const [written, said] of [
    ["It opens 2027-03-14; noted 2026-05-17.", "It opens March 14th, 2027; noted May 17th."],
    ["Assembled by Nov 9 (noted Dec. 20): done.", "Assembled by November 9th (noted December 20th): done."],
    ["Due Jan 4, 2027 and Feb 1, 2027. Set Dec 9, 2026.", "Due January 4th, 2027 and February 1st, 2027. Set December 9th."],
    ["Dec 10: slipped. December 22 and 2026-12-23 too.", "December 10th: slipped. December 22nd and December 23rd too."],
    ["Born Feb 29, moved Sept 3.", "Born February 29th, moved September 3rd."],
    ["Opens 14 March 2027. Ran 3 May 2026 to 5 Sept 2026.", "Opens March 14th, 2027. Ran May 3rd to September 5th."],
    ["El jardín se abre el 2027-03-14 para el equipo.", "El jardín se abre el 14 de marzo de 2027 para el equipo."],
  ]) {
    assert.equal(read(written), said);
    assert.equal(read(said), said);
  }
});

test("a quote, code, a link, a file name, a range and another language stay", () => {
  for (const kept of [
    "You said “done by 2026-12-10”.", 'The note says "14 March 2027".', "> ship on Dec 10", "Run `log 2026-12-10`.",
    "[[Review Dec 10]]", "See [it](https://example.com/2026-12-10).", "ep_2026-05-17_001", "Notes 2026-05-17.md",
    "Plan 14 March 2027.pdf", "In Dec 2026 it moved.", "From Dec 9–12 it ran.", "It ran Dec 10-12.", "At Dec 10:30 it ran.",
    "14 to 16 March 2027", "14–16 March 2027", "14 March 2027–16 March 2027", "10 March photos", "31 February 2027",
    "2026-02-30", "Feb 30 is no day.", "They may 10 times.", "Se abre el 14 March 2027 para el equipo.", "",
  ]) assert.equal(read(kept), kept);
  assert.equal(read(null), "");
});
