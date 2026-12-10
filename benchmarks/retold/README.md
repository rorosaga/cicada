# Re-told facts (G274, goal 2)

How often does the person tell an assistant something Cicada already held? The goal is ten times fewer. This counts it
from the conversations the bank already captured, so every change to the hook note, the handshake or recall can be
measured against the same number.

## What counts

- **A message** is one the person typed or dictated to an assistant, at least four words long once pastes, quoted lines,
  code and the harness's own text are taken out. Left out: chats with other people, sessions an agent drove, single
  messages another session's agent sent, and messages the reader says an agent or a script wrote.
- **Told**: the message explains something that would still be worth knowing in another conversation weeks later (a fact, a
  decision, a standing preference). A request, a question, a reaction to work just done, or a name inside a request is not
  told: "clone it to my mac" does not tell that there is a Mac. Each statement makes one point and must quote the message
  word for word, or it is dropped.
- **Held**: a claim that stood on a page, open and current, or a note an agent had saved about working with the person
  (where most of their working preferences are), in the bank's last commit before the message. The bank's git
  history says so, not the claim's `recorded_at`, which moves to the day of a restatement. One drawn only from the
  same conversation never counts.
- **Re-told**: a held claim already said what the message tells: same subject, same point, same value. A claim that holds
  an older value ("changed") or only some of it ("part") is not a re-telling. The same claim told twice in one
  conversation counts once.
- **Checked**: a small model reads every message and every candidate; a larger one reads each "already held" again with
  the whole message in view. In the pilot the small model alone was right about half the time, because it took a thing used
  in a request for a thing explained. Only what passes the check is counted.
- **Held in a conversation only**: no claim or note said it, but the person had told it in an earlier captured conversation.
  Reported beside the main number, never inside it.

**The number** is messages with a re-told fact, per 100 messages. The share of told facts that were already held is
reported beside it, because the first also moves with how much the person explains.

## Running it

On a copy of the bank, history included, never the live one (the tool refuses it). On macOS a copy costs no disk:

    cp -cR <bank> <copy>
    python -m benchmarks.retold.run held   --bank <copy> --out <private folder>
    python -m benchmarks.retold.run turns  --bank <copy> --out <private folder> --since 2026-10-07
    python -m benchmarks.retold.run tells  --out <private folder> --owner "<name>"
    python -m benchmarks.retold.run match  --out <private folder> --owner "<name>"
    python -m benchmarks.retold.run check  --out <private folder> --owner "<name>"
    python -m benchmarks.retold.run report --out <private folder>

`held` and `turns` use no model. `tells`, `match` and `check` run on the signed-in Claude plan, never a key, and
resume where they stopped. The private folder holds the person's words, so it must be outside every repository; `report`
prints counts and nothing else.

`sheet --verdict same --n 30` writes a random sample to read by hand, and `--verdict part` or `no` the statements it found
no match for. A number is only worth steering by while the hand-read precision of `same` is known: report both together.

**First reading (2026-12-10, one bank):** 28 of 30 random hits were right. Read against that, random samples of what it
turned down held real re-tellings too, most of them among `near`, so the count is a careful lower bound that finds
roughly half. Compare it with itself over time, never with another tool's count.

**A reading is the mean of two full passes over four weeks or more.** The same 2,400 messages gave 35 hits in one pass and
45 in the next, with 26 in both, so a single pass can't show a change smaller than about a third. Re-tellings are rare
(0 to 12 a week), so a single week says little either. Use a second work folder: copy `turns.jsonl`, `held.jsonl`,
`notes.jsonl` and `touches.json` into it, then run `tells`, `match`, `check` and `report` there.

## What it can't see

- Conversations Cicada never captured, and what an export leaves out until it is brought in.
- A fact the person gave up on telling, or told by attaching a file.
- A match the word search never offered to the judge: a claim that says it in entirely different words. The `no` sheet
  measures how often that happens.
