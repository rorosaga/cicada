# An agent that searches Cicada for itself, and small fast models for retrieval

**Date:** 2026-12-04 · **Rows:** [G257](../goals/memory-evolution.md#g257), [G148](../goals/memory-evolution.md#g148) · **Status:** measurements. Plan, not a key; benchmark data only (the person's bank is never read). Rec #1 of the 2026-12-04 bitter-lesson analysis, plus the owner's addition the same day: "maybe we could consider the addition of faster models like classifiers and stuff for retrieval".

## 1. Questions

1. Does an agent that can call Cicada's tools in a loop answer memory questions better than Ask's single prompt, and than the whole conversation in context?
2. Do Sleep's pages still help when the agent can search the raw conversations itself, and does that change with the model?
3. Do small fast models (a cross-encoder reranker, a search gate, a local evidence picker) earn a place in retrieval?

## 2. Method

- **The loop** (`benchmarks/public/agent_loop.py`, paths `loop-raw`, `loop-pages`, `loop-both`). One `claude -p` on the plan per question, given Cicada's MCP tools through a door that runs in the unit's own process (its bank, its frozen benchmark clock, its counted engine) and is reached through a standard-library stdio shim. Tool sets: **raw** `cicada_search_conversations` + `cicada_sources` (turn windows, G257); **pages** `cicada_recall`, `cicada_recall_detail`, `cicada_ask`; **both** all five. At most 10 tool calls (the door refuses the eleventh); `--effort medium`; one generic instruction (search again with other words, read around a hit, resolve relative dates, say when the memory lacks it), with no question types and no rubric. Closed to everything else: no settings, plugins, hooks, slash commands or built-in tools, only the door's MCP server; a loop's context is about 2.8k tokens before its first tool reply. A `cicada_ask` inside a loop runs on haiku, as the Ask baseline does.
- **Banks.** LoCoMo: the five slept banks of the 2026-11-23 runs (cloned), and their unslept twins (the same conversations staged and indexed, no Sleep). LongMemEval_S and an LongMemEval_M sample (the S file's first 50 questions, about 470 sessions each) were prepared but not reached (§2, Budget).
- **Judge.** The harness's own haiku judge, one pass per answer. The majority-of-3 re-judge (`rejudge.py`) stopped at the plan stop after Ask's 200: stored 162, three passes 162 / 166 / 165, majority 163. Single-pass differences of 1 to 3 questions are inside that spread.
- **Paired tests.** Exact McNemar on the questions one path got right and the other wrong (`run compare`).
- **Budget.** The weekly plan figure read before every cell and every unit (`plan_meter.py`), with a hard stop at 73% (66% at the start, shared with other work). A 20-question pilot per model came first: sonnet and opus scored 20 of 20 on every path, haiku 19 of 20 on every loop. The stop came at 00:00 on 12-05, inside the fourth cell; **LongMemEval_S, LongMemEval_M and opus were not run** beyond the pilot (opus: 20 of 20 on Ask, loop-raw and loop-both, $0.027 a loop at list price, 1.5 tool calls).

## 3. LoCoMo, 200 questions, slept banks

### haiku (single judge pass)

| Path | Right of 200 | Multi-hop of 76 | Tokens per right | Tool calls per question | List price, 200 questions |
|---|---|---|---|---|---|
| Ask | 162 | 61 | 15,507 | | |
| Full context | 166 | 65 | 39,927 | | |
| loop-raw | 162 | 55 | 17,832 | 3.81 | $0.28 |
| loop-pages | 163 | 64 | 21,803 | 2.44 | $0.42 |
| loop-both | 167 | 63 | 20,499 | 2.94 | $0.34 |

Paired: loop-both v Ask 18 / 13 (p = .47), v full context 12 / 11 (p = 1.0). **Pages v raw on multi-hop: 64 v 55, 10 gained / 1 lost, p = .012**; overall 163 v 162.

### sonnet loops (single judge pass; Ask and full context are haiku's, above)

| Path | Right of 200 | Multi-hop of 76 | Tokens per right | Tool calls per question | List price, 200 questions |
|---|---|---|---|---|---|
| loop-raw | 173 | 61 | 9,052 | 1.68 | $3.27 |
| loop-pages | 176 | 64 | 7,485 | 1.51 | $2.50 |
| loop-both | 178 | 64 | 9,579 | 1.79 | $2.76 |

Paired against haiku's Ask (162): loop-raw 22 / 11 (p = .08), loop-pages 20 / 6 (p = .009), **loop-both 21 / 5 (p = .0025)**. Against haiku's full context (166): loop-both 19 / 7 (p = .029). Pages v raw: 176 v 173 (11 / 8, p = .65), multi-hop 64 v 61 (p = .51). **The answer model differs** (sonnet looping against haiku's single call): this is what a stronger agent gets from Cicada's tools, not a like-for-like test of the loop; a sonnet Ask was not run (budget).

### Slept against unslept (haiku; the same 200 questions, the unslept twins: staged and indexed, no Sleep)

| Path | Slept | Unslept | Slept only / unslept only | p | Multi-hop slept / unslept |
|---|---|---|---|---|---|
| Ask | 162 | 145 | 27 / 10 | .008 | 61 / 50 (p = .013) |
| loop-raw | 162 | 161 | 11 / 10 | 1.0 | 55 / 53 |
| loop-both | 167 | 154 | 20 / 7 | .019 | **63 / 47 (p = .0004)** |

- **What Sleep adds to Ask holds** (+17; the 2026-11-07 run measured +18).
- **A loop over the raw conversations does not need Sleep:** 161 unslept, the same as Ask on the slept bank (162) and 5 below full context (166).
- **On an unslept bank, recall and Ask make the loop worse, not better:** both 154 against raw 161, and multi-hop 47 against 53. With no pages, recall and Ask hand haiku partial excerpts it then trusts. Unslept Ask against unslept loop-both: 145 v 154 (13 / 22, p = .18).

### sonnet on unslept banks (partial: the plan stop came after one of five conversations)

On conv-26's 40 questions, sonnet loop-raw 38 and loop-both 37 unslept, against 37 and 38 on the slept bank: Sleep makes no difference to sonnet's loops there. The same 40 questions on haiku unslept: Ask 29, loop-raw 37, loop-both 34.

## 4. Small fast models (LoCoMo-200, slept)

### Cross-encoder reranker over the turn search (no model call)

The turn search's pool of 50 hits, reordered; questions with at least one of the dataset's answer turns in the top k.

| Order | Top 5 | Top 10 | Top 50 | Multi-hop, top 10 of 76 | Rerank time p50 / p95 (4 threads) |
|---|---|---|---|---|---|
| The search's own fused order | 116 | **140** | 161 | **48** | |
| ms-marco-MiniLM-L6-v2 | 102 | 113 | 161 | 37 | 128 / 408 ms |
| bge-reranker-v2-m3 | 109 | 132 | 161 | 45 | 1,868 / 4,621 ms |

Of 199 questions with marked answer turns. The unslept twins read the same (fused 141, bge 132, MiniLM 113): the turn search reads only the conversations.

### Single shot over the turn search (haiku answers)

| Path | Right of 200 | Multi-hop of 76 |
|---|---|---|
| turns-fused (top 10 handed to the answer) | 107 | 27 |
| turns-rerank-minilm | 83 | 15 |
| picker-haiku (30 hits, Halo picker interface) | 118 | 39 |

The haiku picker's 246 quotes were all verbatim in the hit they named; it abstained on 44.

**The local picker** (base Ministral 3 8B, Q4 through a temporary Ollama, 4 threads, one question at a time) ran 125 of the 200 before a free-memory guard stopped it (the machine was shared with test suites; the remaining 75 were not resumed). On those 125, paired with picker-haiku on the same questions: **66 v 81 right (12 / 27, p = .024)**, multi-hop 25 v 26 of 49; 123 of its 218 quotes verbatim (56%, against haiku's 100%), abstained on 16; 14.0 s per question p50, 25.1 s p95, with about 6.4 GB resident while loaded. The Halo team's tuned checkpoint was not available locally; a base 8B model is not a picker.

### Search gate (no plan call)

A class-balanced logistic regression on the turn's EmbeddingGemma 2 vector, trained on 400 LongMemEval questions (need memory) and 2,000 dolly-15k instructions (do not); the operating point chosen on the held-out 100 LongMemEval questions.

| Test set | AUC | Memory turns kept, other turns skipped (at the 99% point) | First-person rule |
|---|---|---|---|
| LongMemEval, held out (100 + 1,000) | 0.9996 | 98% kept, 99.1% skipped | 97% kept, 83% skipped |
| LoCoMo, third person (200 + 1,000) | 0.984 | **60% kept**, 99.7% skipped | 0% kept |
| Synthetic first-person turns (30 + 30) | 0.994 | 97% kept, 100% skipped | 83% kept, 67% skipped |

3.4 ms per turn (p50). The held-out figures are an upper bound: memory questions and general instructions differ in style, and the classifier learns the style. Moved to third-person questions it drops 40% of what needs memory; on the synthetic set it misses turns that need memory but read as tasks ("Draft a reply to my landlord using what I told you about the leak").

## 5. What it says

1. **A loop over Cicada's tools matches the whole conversation in context, for less.** haiku loop-both 167 against full context 166 at half the tokens per right answer (20.5k against 39.9k); against Ask 162, +5, not significant (p = .47). The gain over Ask is not on haiku: it is the model. sonnet in the same loop reaches 176 to 178, significantly above haiku's Ask (p = .0025) and full context (p = .029), at 1.5 to 1.8 tool calls a question.
2. **Sleep's pages help the weak model, on multi-hop, and only when they exist.** haiku: pages beat raw on multi-hop 64 against 55 (p = .012); on a slept bank loop-both beats its unslept self 167 against 154 (multi-hop 63 against 47, p = .0004). sonnet: pages against raw 176 against 173 (p = .65); slept against unslept on conv-26, no difference. On an unslept bank the page tools hurt haiku (loop-both 154 against loop-raw 161): recall's excerpts read as answers. **The raw turn search alone carries a loop to Ask-on-slept level with no Sleep at all** (haiku unslept loop-raw 161 against slept Ask 162).
3. **The second search is the value, not the first ranking.** The same turn search handed over once scores 107 of 200; a loop that searches again scores 161 to 167. A cross-encoder over the pool moves the answer turns down, not up (top 10: fused 140, bge-m3 132, MiniLM 113; LoCoMo's dated, chatty turns are not MS MARCO passages), so it is not worth its 0.1 to 1.9 s.
4. **A fast gate is cheap and accurate on first-person memory questions and brittle elsewhere.** 3.4 ms a turn; 98% kept / 99% skipped on held-out LongMemEval, but 60% kept on third-person questions and misses memory needs phrased as tasks. It should not decide alone whether to search: as a hint beside the hook's own rules it might.
5. **The evidence picker:** haiku picks verbatim (246 of 246) but answers worse than a loop (118 against 162). A base local 8B is worse again (66 against haiku's 81 on 125 paired, 56% verbatim) at 14 s a question and 6 GB. **The open question is the Halo team's fine-tuned picker, not a base model**: the arm (`picker-local`, any OpenAI-compatible loopback server) is ready for it.

## 6. What next

- **Ask as a loop** is the change these numbers ask for: Ask's one prompt (162) against the same model looping over `cicada_search_conversations` + recall (167), and a stronger answer model looping (176 to 178). Cost on the plan: a haiku loop is about 3 tool calls and $0.0017 list a question, a sonnet loop $0.012 to $0.016.
- **Keep Sleep's pages for multi-hop and for small models**; the raw turn tools are what a strong agent needs most.
- **Unrun cells** (LongMemEval_S/M, opus, sonnet unslept in full) wait for plan headroom: `benchmarks/public/run.py` with `--paths loop-raw,loop-both` and the clone flags in the README.
- No reranker; no gate as a default; the picker stays a measured option until a tuned checkpoint exists.
