// One unit's bettermemory store, driven over JSON lines on stdin/stdout (see benchmarks/public/arena.py).
//
//   node bettermemory_backend.mjs <bettermemory package dir> <openclaw|hermes> <store.sqlite>
//
// Requests (one JSON object a line, answered in order): {"op":"ingest","sessions":[{"id","date","turns":[{"role","text"}]}]},
// {"op":"open","session":"<id>","now":"<iso>"} -> {"tools":[...],"context":"<session-start text>"},
// {"op":"call","session":"<id>","now":"<iso>","name":"<tool>","arguments":{...}} -> {"text","isError"}.
// Storage is SQLite (node:sqlite, FTS5 BM25), the upstream engines' own index. The clock is the dataset's: every
// session is recorded on its own date and every question is asked on the question's date.
import { DatabaseSync } from "node:sqlite";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { join } from "node:path";

const [pkg, preset, dbPath] = process.argv.slice(2);
const load = (sub) => import(pathToFileURL(join(pkg, "dist", `${sub}.mjs`)).href);
const core = await load("index");
const { sqlite } = await load("sqlite");
const presetFn = (await load(preset))[preset];

const RealDate = Date;
let fakeNow = null;
globalThis.Date = class extends RealDate {
  constructor(...args) {
    if (args.length === 0 && fakeNow !== null) super(fakeNow);
    else super(...args);
  }
  static now() {
    return fakeNow ?? RealDate.now();
  }
};

const memory = core.betterMemory({
  storage: sqlite(new DatabaseSync(dbPath)),
  plugins: [presetFn()],
  transcripts: { source: "bettermemory" },
  budget: 60_000,
  logger: { debug() {}, info() {}, warn: (m) => process.stderr.write(`warn ${m}\n`), error: (m) => process.stderr.write(`error ${m}\n`) },
});
const USER = "bench";
const at = (iso) => (iso ? new RealDate(iso).getTime() : null);

const handle = async (req) => {
  if (req.op === "ingest") {
    let n = 0;
    for (const s of req.sessions) {
      fakeNow = at(s.date);
      await memory.session({ sessionId: s.id, userId: USER }).turnEnd({
        messages: s.turns.map((t, i) => ({ id: `${s.id}-${i + 1}`, role: t.role, text: t.text })),
      });
      n += 1;
    }
    fakeNow = null;
    return { ingested: n };
  }
  fakeNow = at(req.now);
  const session = memory.session({ sessionId: req.session, userId: USER });
  if (req.op === "open") {
    const context = await session.sessionStart();
    return { tools: session.tools, context };
  }
  if (req.op === "call") {
    const result = await session.callTool(req.name, req.arguments ?? {});
    return { text: result.text, isError: Boolean(result.isError) };
  }
  return { error: `unknown op ${req.op}` };
};

// Serial: one request at a time, replies in order (the Python side holds a lock per request).
const rl = createInterface({ input: process.stdin });
for await (const line of rl) {
  if (!line.trim()) continue;
  let reply;
  try {
    reply = await handle(JSON.parse(line));
  } catch (e) {
    reply = { error: `${e?.name ?? "Error"}: ${e?.message ?? e}` };
  }
  process.stdout.write(JSON.stringify(reply) + "\n");
}
