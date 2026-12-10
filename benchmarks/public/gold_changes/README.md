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
