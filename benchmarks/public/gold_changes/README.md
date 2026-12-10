# Corrections to the question sets' right answers

Near 99% a benchmark measures its own mistakes: of 200 questions, two wrong "gold" answers are the whole error. This
folder holds what is wrong in the gold of the two sets the arena runs on, and nothing else. The original sets are never
edited, and every score is reported on the original gold first and on the corrected one second.

- `locomo-200.jsonl`: LoCoMo, the first five conversations, 40 questions each (`--units 5 --limit 40`; categories 1-4).
  LoCoMo is CC BY-NC 4.0 (snap-research/locomo).
- `longmemeval-s-100.jsonl`: the 100 LongMemEval_S questions in `longmemeval-s-100.ids`. MIT
  (xiaowu0162/longmemeval-cleaned).

## The protocol, committed before any question was read

1. **Every question of both sets is read,** hits and misses alike. No list of what a system got wrong exists here.
2. **Answer first, gold second.** A reader answers from the conversation alone and writes the answer down with its turns.
   Only then, in the same session, is the gold shown. `gold_read.py` enforces the order: the first prompt holds no gold
   and the second is built only from a saved first answer.
3. **Who reads.** Two sessions of Claude Opus on the plan, with no settings, hooks, memory or MCP server, whose file tools
   see one folder: the question's conversation. Neither has seen a system's answer, a verdict or a score, and neither
   knows the other exists or what it changed. Each reads the whole set, in its own order.
4. **What is read.** LoCoMo: the whole conversation, in the prompt. LongMemEval: the sessions the set marks as evidence,
   in the prompt, and the whole history to search, because a mark can be what is wrong. A photo counts as its caption,
   which is all that any system is given.
5. **What changes a gold:** only the conversation's words, cited by turn and quoted. `wrong_value`, `wrong_date` (date
   arithmetic), `several_right` (the conversation gives more than one right answer and the gold names one) or
   `not_answerable`. That another answer is also reasonable is not a reason, and a judgement call stays as it is.
6. **A change that rests on finding nothing** (`not_answerable`, a lower count) stands only if both readers searched the
   whole history. The searches are taken from the session's tool log, not from what the reader says it did.
7. **Both or nothing.** A change stands when both readers ask for it and their right answers are the same; for
   `several_right`, only the alternatives both name are accepted. Anywhere the two differ, the original stays. Quotes are
   checked word for word by code. The person or agent who joins the two lists can reject a change, never add one.
8. **Frozen first.** The lists are committed before any answer is scored on them, then applied to every system alike.
9. **No question is dropped.** One that cannot be answered stays in the count, and its right answer is that the
   conversation does not say.

## What the reading found (10 December 2026)

| set | questions | reader a asked | reader b asked | both, and so changed | one only, original stays |
|---|---|---|---|---|---|
| LoCoMo-200 | 200 | 14 | 15 | 14 (7.0%) | 1 (`conv-42:q022`) |
| LongMemEval-100 | 100 | 4 | 3 | 3 (3.0%) | 1 (`dd2973ad`) |

By kind: 6 `wrong_date`, 4 `wrong_value`, 7 `several_right`, none `not_answerable`. The joiner checked the cited turns of
all 17 and rejected none. Where the two readers worded a right answer differently, `corrected` holds what both say and
`readers` keeps each one's own words.

Read these numbers with three things in mind:

- **The two readers are the same model.** They never saw each other, but they can share a blind spot, so their agreement
  (298 of 300) says less than two people's would. No person has checked the list.
- The reading was started, stopped before any sitting finished, and started again from nothing, because the folder names
  a reader could see ended in `_abs` for the questions that cannot be answered.
- The joiner had seen overall LoCoMo scores in this repo's docs, never an answer or a verdict on a question. The readers
  had seen neither.

## Who the changes help (scored after the lists were frozen)

Every full run of 9 and 10 December, 352 stored answers to the 17 questions, no new answer. Each was judged three times
on each gold by the same judge (haiku, the published prompt, majority), so the two columns differ only by the gold.
"Right of the changed" is the mean per run.

| set | arm | runs | right of the changed, original | corrected | net per run | whole-set score, original | corrected |
|---|---|---|---|---|---|---|---|
| LoCoMo-200 | Cicada, Ask's loop | 17 | 5.4 of 14 | 13.6 | +8.2 (6 to 10) | 89.0% | 93.0% |
| | Cicada, tools in a loop | 1 | 6 | 14 | +8 | 94.5% | 98.5% |
| | OpenClaw preset | 1 | 6 | 14 | +8 | 84.5% | 88.5% |
| | mem0 | 1 | 6 | 12 | +6 | 88.5% | 91.5% |
| | Hermes preset | 1 | 8 | 13 | +5 | 85.5% | 88.5% |
| | OptMem | 1 | 7 | 12 | +5 | 86.0% | 88.5% |
| LongMemEval-100 | Cicada, Ask's loop | 11 | 0.5 of 3 | 1.4 | +0.9 (0 to 3) | 83.1% | 84.0% |
| | Cicada, tools in a loop | 1 | 1 | 2 | +1 | 86.0% | 87.0% |
| | OpenClaw preset | 1 | 0 | 2 | +2 | 83.0% | 85.0% |
| | OptMem | 1 | 0 | 2 | +2 | 71.0% | 73.0% |
| | Hermes preset | 1 | 1 | 2 | +1 | 86.0% | 86.0% |

Of the 17 changes, 14 gave Ask's loop at least one more right answer, 12 gave one to at least one other system, and 3
helped nobody (`conv-30:q003`, `conv-30:q023`, `conv-43:q009`: every answer was already judged right). Two helped only
Ask's loop (`conv-26:q033`, `conv-26:q037`), where the others' one run was right already. Six answers went from right to
wrong, five of them Ask's loop's and one the Hermes preset's.

- The changes raise every system on LoCoMo and narrow no gap to speak of. Cicada gains 2 to 3 questions more than
  Hermes, mem0 and OptMem and as many as OpenClaw. The others have one run each, so whether that difference is real is
  not known.
- Every arm answers with a Claude model and both readers are Claude, so a reading they share would look like agreement.
  Each change cites its turns so that anyone can check it.
- The runs of Ask's loop are of several commits, so their mean is not one version's score. The judge was still being
  chosen on 10 December; if it changes, `gold judge` scores the stored answers again.
- The whole-set columns take the stored single-vote verdicts and replace only the changed questions, so they can move by
  a question more or less than the net column.
