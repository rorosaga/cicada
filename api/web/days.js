// Days in an answer as a person reads them (DR-58): "2026-05-17", "Dec 10" and "14 March 2027" read "May 17th",
// "December 10th" and "March 14th, 2027", the year only when it is another one. Mirrors `day_words.in_answer` (the phone)
// and `DayWords.inAnswer` (the Mac), for the model's own words only: a quote, code, a link and a file name stay.
const EN = "January February March April May June July August September October November December".split(" ");
const ES = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split(" ");
// Words one of the two languages has and the other doesn't.
const ES_WORDS = new Set("el los las del una está fue y pero según que se con para su".split(" "));
const EN_WORDS = new Set("the and of is was to it with for that on in are".split(" "));

const KEPT = "```[\\s\\S]*?```|`[^`\\n]*`|https?://\\S+|\\]\\([^)\\n]*\\)|\\[\\[[^\\]\\n]*\\]\\]"
  + '|"[^"\\n]*"|\u201c[^\u201d\\n]*\u201d|\u00ab[^\u00bb\\n]*\u00bb|^[ \\t]*>.*';
const BEFORE = "(?<![\\p{L}\\p{N}_/.:=#-])";
const ISO = `${BEFORE}([0-9]{4})-([0-9]{2})-([0-9]{2})(?![\\p{L}\\p{N}_/=-]|[.:][\\p{L}\\p{N}_])`;
const MONTH = EN.map((m) => `${m}|${m.slice(0, 3)}`).join("|") + "|Sept";
const AFTER = "(?![\\p{L}\\p{N}_/=]|-[\\p{L}\\p{N}_]|:[0-9]|[ \u00a0]?[\u2013\u2014-][ \u00a0]?[0-9]|\\.[0-9])";
const SHORT = `${BEFORE}(${MONTH})\\.?[ \u00a0]([0-9]{1,2})(?:, ([0-9]{4}))?${AFTER}`;
const RANGE = `${BEFORE}[0-9]{1,2}[ \u00a0]?(?:[\u2013\u2014,&/-]|(?:to|and|or)(?![\\p{L}\\p{N}_]))[ \u00a0]?[0-9]{1,2}[ \u00a0](?:${MONTH})(?![\\p{L}\\p{N}_])`;
const DAY_FIRST = `(?<![\\p{L}\\p{N}_/.:=#\u2013\u2014-])([0-9]{1,2})[ \u00a0](${MONTH})\\.?[ \u00a0]([0-9]{4})(?!\\.[\\p{L}\\p{N}_])${AFTER}`;
const DAYS = new RegExp(`${KEPT}|${ISO}`, "gmu");
const WRITTEN = new RegExp(`${KEPT}|${RANGE}|${SHORT}|${DAY_FIRST}`, "gmu");

function spanish(text) {
  const words = text.toLowerCase().match(/\p{L}+/gu) || [];
  const count = (set) => words.filter((w) => set.has(w)).length;
  return count(ES_WORDS) > count(EN_WORDS);
}

const real = (y, m, d) => {
  const at = new Date(Date.UTC(y, m - 1, d));
  return at.getUTCMonth() === m - 1 && at.getUTCDate() === d;
};

function say(y, m, d, thisYear, es) {
  if (es) return `${d} de ${ES[m - 1]}${y === thisYear ? "" : ` de ${y}`}`;
  const ending = d > 10 && d < 14 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[d % 10] || "th";
  return `${EN[m - 1]} ${d}${ending}${y === thisYear ? "" : `, ${y}`}`;
}

export function inAnswer(text, { now = new Date() } = {}) {
  const year = now.getFullYear();
  const es = spanish(String(text ?? ""));
  const out = String(text ?? "").replace(DAYS, (whole, y, m, d) =>
    y && real(+y, +m, +d) ? say(+y, +m, +d, year, es) : whole);
  if (es) return out; // English months are not a Spanish answer's words
  return out.replace(WRITTEN, (whole, m1, d1, y1, d2, m2, y2) => {
    const name = m1 || m2;
    if (!name) return whole;
    const month = EN.findIndex((m) => m.startsWith(name.slice(0, 3))) + 1;
    const [day, y] = [+(d1 || d2), y1 || y2];
    if (!real(y ? +y : 2028, month, day)) return whole; // a leap year with no year said: "Feb 29" is a day
    return say(y ? +y : year, month, day, year, false);
  });
}
