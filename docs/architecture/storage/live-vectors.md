<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Live state, the handshake and the vector index

### Live state + handshake (G53 / G75)

**`<bank>/_state.md` is a *cursor* into the graph, never a copy of it** — YAML frontmatter plus a
short wikilinked body, ≤ 6 KB, zero LLM, deterministic. Written only by
`state_dictionary.refresh`. A digest of the `entities`/`inbox`/`episodes`/`bank`/`backlog` sync components is
stored as `inputs_version`; unchanged inputs mean no write. **Never `git_head`** — its own
`State snapshot` commit would self-invalidate.

Starting, accepting or removing a project in the app, or linking a repository, refreshes it right after the route's own
commit (`refresh_held`, ruling 56), so the next agent's primer has it; a trusted agent's `cicada_create_project` runs in
the MCP process, which never writes the projection (R4), and shows from the next refresh.

Every regeneration that touches disk goes through `state_dictionary.refresh_and_commit`, which
commits `_state.md` ALONE (`commit_paths`, never `git add -A`) as `State snapshot <date>` /
`Cicada-Author: cicada`. **The read path commits too, on purpose:** a projection left dirty "for
Sleep's tail" gets swept into the next `git add -A` writer's commit under the wrong author — the
G85-class smear. Outside Sleep, that refresh is one admitted transaction skipped while Sleep holds the pages
(G183), or it could ride Sleep's batch commit under Sleep's author: `GET /state` and an inbox resolution inline,
every other writer (the settled-question undos, the inbox tidy, the web sweep) through
`state_dictionary.refresh_admitted`; `test_write_admission_sites.py` lists the direct callers. `sleep.next_at` is computed per request, never persisted: in the file it advanced
every day and made every idle night commit.

**The engine it names is the one a Sleep you start would run (2026-10-26).** `engine: {mode, engine, model, connected}` is
`engine_select.expected_settings` — the same rungs as `resolve_settings` (an env pin, else the Settings picker's
`sleep-engine` pref and its model, Auto's first plan the cached connected set shows, a chosen key's Claude toggle), never
a probe: `mode` is what the person chose, `engine` the id a Sleep commit's `Cicada-Engine:` trailer carries, `model` that
engine's model, and an Auto nothing has resolved reads `auto` with no model ("decided when Sleep starts") — never the
leftover `CICADA_LITELLM_MODEL` it used to show (a picker set to the Claude plan at haiku once read "engine auto
(openrouter/…)" while every commit said `claude-cli`). The file is rewritten only when the bank moves, so every reader
overlays the engine read now (`state_dictionary.with_live_engine`, over the connected set the file recorded): the
handshake (and its cache key), `cicada handshake`, the CLI door and `GET /state` (whose ETag folds it in).

**`_state.md` schema v3 (G141):** each of the top 7 project rows gains `next: {slug, name, target}`
and, once happenings exist, `now: {claim, text ≤ 80, since, verbatim?}` — the first claim text the
file holds; `verbatim` marks the person's own Log sentence, which a remote primer shows as 'a note of
yours' without `sources`. Neither field depends on today, and `_fit` drops every `now` before it
drops a project. **v4 (G150)** adds `backlog_open` (items open or doing) to a project row that has any, and
`backlog` joins the input components; the primer's Current row says "backlog: n open" under the same gate as
`now`/`next`. Contract item 3 names the backlog tools (CONTRACT_VERSION 8 with G149's item 8; each branch alone had taken 7).

**The standing rules (G274 goal 2, 2026-12-11; `api/services/working_rules.py`).** How the person wants every assistant
to work, as it holds now, put together by Sleep from the notes agents keep (`capture-and-sleep.md`, "The note's
`type`"). Kept outside the bank, in `$CICADA_HOME/working-rules/<bank id>.json` (0600), since it is an agent's record
in an agent's words and derived: per note a digest and its answer, and per rule its words, the notes it rests on, the
newest one's day and the agent. `rules()` is read at every primer build: a rule whose notes are all gone is left out at
once, and a hard delete takes it out of the file (`forget`). None of it is in `_state.md`, which is committed.
**The person's own word** is in the bank: `_preferences.md`, their block, which Sleep reads and never writes. Each line
that is no heading or comment is a rule in their words, shown first. `cicada rules change` adds one, naming in a comment
the notes it stands in for; `cicada rules remove` leaves only such a comment; a note named there never makes a rule
again, and a later note that says the same thing is dropped when the rules are put together. Taking the comment out
lifts it. Each change is one commit of that file as the person. Bringing in another memory carries the block.
A copy of the memory on another computer has the block but not the list, which the home keeps: there `cicada rules` asks
the home, and a session's primer shows only the person's own rules.
In the primer: up to 10 rules, one line each with its day ("14 Oct") or "their words", read live (`with_rules`) and part
of the cache key. The primer has no more room than before, so something else gives way: the two newest notes of any project and
the untagged skills (above), then the recent pages that are no started project. After those the rules themselves go from
the end, to six (`handshake.RULES_SHOWN`, `RULES_FLOOR`), and below six only once the projects' dates and folders went.

**The handshake** (`api/services/handshake.py`) turns `_state.md` + a fixed contract into ≤ 1,800
tokens of primer: what Cicada is, a per-harness prelude (the contract never varies), the contract
itself, the now-view, and capability notes. The now-view is **Standing** — the person's page and
one-liner (through G117's resolver), their timezone (per request, never in `_state.md`, part of the
cache key), *How to work with me* (standing `skill` pages by confidence alone, less any whose summary rests on a
belief that closed after it was written — `skill_staleness`, W6 2026-10-23: a claim between two pages the skill draws
on, open on the newest day its summary cites and closed after it, whose object the summary names and whose predicate an
ending closes (`skill_staleness.endable`: the seed's endings, `also_ends`, `dependents`); no model call, each page's
claims parsed once per rebuild, and the page itself is unchanged — never below three rows
(`state_dictionary.PREFERENCE_FLOOR`): the least stale fill up to it, marked "(may be out of date)"; since 2026-10-29
also at most two of an agent's own memory notes (ruling 43), after the skills tagged as working agreements: since
G274 only one typed `feedback` (or untyped), written in the person's home folder and not read by Sleep yet, and while
there is one, or a standing rule, the untagged skills stay out — `_fit` trims the list from its end under the 6 KiB cap,
so the order is also what survives — each rendered "… (Claude Code's note, `ep_…`)" (the note's harness by name, ruling 106): the agent's words, never the person's; on a read-only
copy of the owner's bank the row went from 3 skill one-liners to 2 working agreements an agent had noted plus 2
skills, primer 1,643 → 1,690 tokens), *their standing rules* (below), long-standing
durable/evergreen pages — then **Current** — projects, each project with its `now`/`next` (G141),
pages in focus in the last 14 days, people, recent conversations (G140, schema v2). A test holds R12 for every argument either primer names, for
every remote scope set. Contract item 3 names `cicada_note_progress` (G141 PJ-3a; remotely only when the
connection holds it). Delivered four ways: the MCP `initialize` result's
`instructions` (which Claude Code truncates), the `cicada_handshake` tool, `GET /handshake`, and the
SessionStart hook's `additionalContext` under a "From Cicada" header (G149). Since G110 slice 1a that whole
SessionStart note — header, primer, the continuity block, the reading sentence — is measured as one string inside the
1,800 tokens (`recall_text.compose_note`); the primer is built with a 300-token reserve when a block rides beside it. Contract item 8 tells an
agent what a "From Cicada" note is. **R12: a primer naming an
argument the schema rejects is a bug** — every argument it names must exist in the tool schema.
`SKILL.md` points at the generated text rather than restating the contract — one prose source.

**A reader that finds `_state.md` stale or absent must still work:** every field has a live twin
(`/status`, `/inbox`, `/conversations/recent`, `cicada_repo_context`).

### sqlite-vec (vector index)
`api/services/vector_index.py`. Embeddings are **stored, not recomputed at query time**, so search
is one in-process ANN lookup. A release app (G182) bundles the int8 ONNX export of
`intfloat/multilingual-e5-small` (384-dim, ~100 languages, `query: ` / `passage: ` prompts from its manifest, mean
pooling, no torch; owner 2026-10-06 chose it over the English-only `bge-small-en-v1.5`; `api/services/onnx_embedder.py`,
found through `CICADA_BUNDLED_MODELS`). **A developer checkout runs the same model** (fix/dev-embeddings, 2026-10-08):
`make embedding-model` (and `install.sh` step 2b) runs `scripts/fetch-embedding-model.sh`, the one reader of the model
pins in `scripts/release/inputs.env` — the release build calls it too, so there is no second copy of the pins — into
`$CICADA_HOME/models`, where `onnx_embedder` looks when `CICADA_BUNDLED_MODELS` is unset; onnxruntime and tokenizers are
in the developer set at the release lock's versions. Without that step a checkout falls back to EmbeddingGemma-300M
(768-dim, sentence-transformers + torch, gated) with asymmetric prompts. Measured on an M4 Pro (24 GB), 2,500 synthetic
pages of 150–260 words: e5-small ONNX 39 s, 785 MB peak RSS, 2 ms a query; EmbeddingGemma-300M on torch 98 s on the CPU
(2.0 GB peak) and 53–116 s on the GPU (≈4.4 GB of GPU memory), 25–30 ms a query. The ONNX embedder runs one text at a
time (`_BATCH = 1`): as fast as 32 per run at half the peak memory.
**A table that only grew is compacted (G273, 2026-12-09).** sqlite-vec appends every insert to its last 1,024-slot
chunk and leaves a deleted or re-embedded row's slot empty; a chunk goes only once wholly empty. A page that changes
every night therefore takes a new slot each night: on the owner's bank the pages table was 37% full (123 MB holding
45 MB of vectors) and the conversations table 77%. After a sync that removed or re-embedded rows (and after
`forget_passages`), a table under 60% full with at least 2,048 empty slots is rewritten from its own stored vectors
through a temp table, in one transaction: nothing is re-embedded, every rowid and its `meta_*` row stay, a query
answers exactly as before (renaming a vec0 table would leave its shadow tables behind, hence the copy). Then, once free
pages are a quarter of the file and at least 32 MB, one `VACUUM` gives the disk back; a busy file waits for the next
time. Neither step ever fails the sync it follows (`compact_sparse`, `vacuum_if_worth_it`).
**A full build holds a bounded footprint (index-oom-1207, G171, 2026-12-07).** A bank with no index, a model switch or
a fresh install with a big import builds every table in full. It used to send the whole bank to the embedder in one
call. On sentence-transformers with Apple's GPU (MPS), that call ran 32 texts at a time at the model's whole
2,048-token window, and it tokenized a 9.2-million-character page whole. MPS memory also grew with every new batch
shape, and emptying its cache gave none back. A clone of the owner's bank (10,726 pages, 41.7k passages, 26.7k
claims) passed 22 GB of footprint in 34 s. On the live install the same error failed the page and conversation
tables on 8 Oct: a fresh bank with no index, right after the hosted embedder ran out of credits and the model became
a local one. Now:
- every embed call takes at most `vector_index.BULK_CHUNK` (256) texts;
- sentence-transformers models load on the CPU (`providers._load_st`);
- a document embed clips a text to a prefix that still tokenizes to more than the window, so the model reads the
  same tokens (`_st_clip`);
- it batches longest first, at most `ST_BATCH_AREA` (2,048²) token² per batch: one full-window text, sixteen at 512.
Measured on the same clone (`footprint -p`, under a 6 GB cap): before, killed at 22 GB after 34 s; after, a 2.47 GB
peak and 56.6 min for the whole build (pages 16.6, passages 38, claims 2). The CPU is about 1.6x slower than MPS on
full-window pages, which MPS could not finish. Same model, same vectors: on 256 of its pages
the minimum cosine against a one-text-per-call embed is 0.9999999 (1.0 on the six longest), and top-5 recall agrees
on every query. The default path (EmbeddingGemma 2 on Core ML in `embed_worker`) already ran in 256-text requests,
so the chunks change nothing there. **The held-names index syncs by content hash** like the other kinds, always on
the bank's model: Stage 2 rebuilds it after every batch, and re-embedding all ~7,000 held names each time cost
16-20 s and 3.5 GB. A batch with no new or changed held name now embeds nothing; a name that leaves is a delete. One Sleep batch on
the clone (300 pages changed, 20 new held names), before vs after: held names 22.6 s at 3.6 GB vs 4.0 s (0.4 s on
the next batch) at 0.6 GB; the page sync on MPS passed 27 GB and was killed, vs 38-40 s at 1.8 GB on the CPU.
**EmbeddingGemma 2 on the Neural Engine is the model wherever it runs (owner 2026-10-09).** `google/embeddinggemma-2:768`
— the id carries the Matryoshka width, so a table records exactly which vector space it holds — runs through Core ML
(`api/services/coreml_embedder.py`; `coremltools` is in both dependency sets) on Apple silicon with macOS 15+; the export
(`FluidInference/embeddinggemma-2-coreml`, Apache 2.0) has seven fixed-shape functions sharing one set of weights
(`embed_32`…`embed_512`, `pack_256` for eight short texts), which is what keeps it on the Neural Engine. It is never
bundled: `model_fetch` downloads one pinned revision (`api/data/embeddinggemma-2.lock.json`, sha256 per file, ≈ 585 MB)
into `$CICADA_HOME/models/embeddinggemma-2` on the person's request (Settings, `make embedding-model-gemma2`,
`install.sh` on macOS 15+), compiles it and loads every function once from that final path — macOS caches the Neural
Engine compile (≈ 90 s, once) against the `.mlmodelc` path, so the folder never moves and a new revision gets a new
folder name. `onnx_embedder` is the registry of model folders: a manifest with `"runtime": "coreml"` counts only where
`coreml_embedder.supported()` (`CICADA_COREML_DISABLED=1` turns it off), and a release reads downloaded models from the
home but ONNX ones only from its bundle. A function loads on first use in the stdio MCP server and the CLI (a short
query: `embed_32`, ≈ 1 s warm); the backend loads all seven at its start, in the background (≈ 5 s; ≈ 13 MB more than
the query ones), and the per-prompt recall hook never loads one inside its budget (`loaded_only`); a query
that would wait past 8 s for a cold compile raises `EmbedderWarming` and the leg answers on words while the load
finishes in the background (never recorded as a failure); a load failure is `EmbedderUnavailable` (`model_missing`).
`coremltools` is imported with its converter frameworks hidden (torch would cost a checkout ≈ 2 s on every process's
first search). Measured on an M4 Pro: parity with the reference model cosine ≥ 0.9998; a query 2.8 ms; a session's
first recall 1.7–2.2 s in a fresh process against e5's 0.7–0.85 s, every later one ≈ 0.1 s; ≈ 300–360 MB footprint per
process that has searched; re-embedding a 21,208-vector synthetic bank (3,000 pages, 11,500 claims, 6,708 passages)
340 s against e5's 398 s; cross-language EN↔ES page retrieval +0.11 MRR over e5 on the spike's 3k set. **The default
moves with it:** where it runs, it is the configured default, and a bank recording one of Cicada's former defaults
(`FORMER_DEFAULTS`: e5-small, or EmbeddingGemma-300M in a checkout that never chose it) moves to it; a model the person
chose or set explicitly is kept. A bank built with it on a Mac without it keeps its vectors (search reads words).
**A model change is a background re-embed, never Sleep's** (`embedding_models.start_reindex_if_needed`): after a
choice, a download, the backend's start and the end of every Sleep run — never while Sleep runs (it waits; the end of the
run starts it) — the backend re-embeds each table whose model differs (pages, claims, pending, passages), embedding first
and then swapping the table in one transaction, so recall keeps answering from the old table with the old model it
records (measured: 835 recalls during a 340 s re-embed, none with an empty leg, p50 123 ms). It embeds in chunks of 64
and gives way when Sleep starts (`IndexSyncStopped`, nothing written). **Every embedding child is a background child (ROR-41, 2026-11-05):** nice 10 and at most 4 cores, the math libraries and the tokenizer through the environment and onnxruntime through its own session (`onnx_embedder.THREADS`, which reads no environment); measured on a synthetic bank of 300 pages and 300 episodes on a 14-core Mac, the ONNX text child went from 677 % CPU mean, 701 % peak, 30.5 s to 344 %, 374 %, 49.2 s, and the Core ML child stayed at about 6 %. **A long embed runs in a child process** (`embed_worker`, 2026-10-09): `coremltools` holds the GIL for every predict (and for a load: the ≈ 90 s first compile), so in the backend's own process a re-embed starved the event loop — on an owner-sized bank `/healthz`, `/embeddings` and the Stop hook's capture POST went past 10 s. Every document batch of 16+ texts for an on-device model (the re-embed's chunks and Sleep's own syncs alike) is embedded by one child per model, with the same model resolved the same way; the parent keeps the diff, the write lock, the stop check and the one-transaction swap, and waits on a pipe. The child exits after 90 s idle or when the backend goes away; a dead one is replaced once per call. The download's warm-up loads its functions in a child too (the compile cache is per path, for every process). Queries and short batches stay in-process; `CICADA_EMBED_WORKER=off` (the suite's setting) keeps everything in-process. Reproduced with a GIL-holding stand-in at Core ML's measured per-predict times on a synthetic 3,632-page / 14,043-claim / 7,013-passage bank (a 383–391 s re-embed): before, 7–27 % of probes timed out at 10 s and half took over 2 s; after, p99 ≤ 168 ms, max 260 ms, none failed. `/healthz` reads off the event loop. Sleep's own syncs pass
`defer_model_switch=True`: a table whose recorded model still runs here keeps it, synced incrementally, while the switch
waits for the job. **The episode passages' cut is recorded the same way** (2026-10-19): `vector_index.EPISODE_CHUNKING`
(`1600/200` — 1,600-character passages, 200 overlapping, sized to the 512 tokens both on-device models read; the old
4,000-character passages left 36 % of real chat text unread, measured with EmbeddingGemma 2's tokenizer) is stamped beside the table as `chunks:episodes`, and a table
with another cut (an index written before the stamp reads as `4000/200`) is stale for `embedding_models.pending_switch`:
the same background job re-cuts and re-embeds it, embedding first and swapping in one transaction, while Sleep's own sync
keeps the recorded cut (so a night embeds only its new conversations, never the whole table). The cut is read under the index's write lock with the diff it decides, so a Sleep sync that starts while the job commits the new cut waits for that commit and then syncs at the new cut — it can never re-embed the bank at the old one or stamp it back. At the owner's scale (8,237 episodes, ~36.9k passages at the new cut) the re-cut holds ~113 MB of vectors in memory and embeds for minutes; a Sleep that starts meanwhile stops it (nothing written) and it starts over after the run. Only a switch to an on-device model folder is the job's; one to a hosted or sentence-transformers
model still happens in Sleep's index step, and `CICADA_BACKGROUND_REINDEX=off` (the suite's setting) restores that for
every model. `GET /embeddings` carries `recommended` (the better model this Mac runs but hasn't downloaded) and `reindex`
(state, model, tables done of total). One writer per index file at a time (`vector_index._write_lock`, in-process: every
index writer is the backend's); a full table rebuild runs in one transaction from its `DROP` to its commit.
A fresh bank is built with the small model unless `CICADA_EMBEDDING_MODEL_LOCAL` names another; a bank built with it is
queried with it (the recorded model, as for every bank). **Each bank's vectors are built with its own model**
(`embedding_models.build_model`, G182 phase 3): the person's choice for that bank (Settings → Privacy & data,
kept in `$CICADA_HOME/embedding-models.json`, outside every bank), else the model its index already records when this
Mac can run it and no `CICADA_EMBEDDING_*` was set explicitly (unless it is a former default and EmbeddingGemma 2 runs
here — above), else the configured default — so a change of default never re-embeds a bank unannounced (the one
move it makes, to EmbeddingGemma 2, runs in the background and Settings says so), and an explicit setting keeps its old
meaning. A bank whose recorded model this Mac
can't run is rebuilt with the default at its next sync — except one built with a downloaded model (the larger model,
EmbeddingGemma 2), which keeps its vectors (search reads words) until the person installs it or picks another model
(Settings says so). EmbeddingGemma-300M is the optional larger model
in a release on a Mac that can't run EmbeddingGemma 2: `POST /embeddings/install` installs sentence-transformers and torch with the bundled pip into
`$CICADA_HOME/extras/site-packages` (exactly the hashed packages in `api/data/extras-requirements.lock`, at the
developer lock's versions, `--no-deps`; `sitecustomize` appends it after the bundled packages, so a shared one always
resolves to the bundled copy; a failed install leaves nothing behind) and downloads the model once with the person's own Hugging Face token, used for
that request only and never stored or logged; it then loads from its local folder (`$CICADA_HOME/models.json`). The index is **derived and disposable** — synced by Sleep from
markdown, safe to delete at any time. **The sync is incremental** (`SqliteVecIndexer._sync_kind`): each
row keeps a stable `key` and the `hash` of the text that was embedded, so a cycle embeds only new and
changed texts, removes deleted ones and refreshes a page's metadata in place without an embed; a missing
table, a pre-`hash` schema, another model (recorded per kind as `model:<kind>`) or another width rebuilds
that table in full, and an embed that fails leaves the previous index untouched. Sleep runs the blocking
sync through `asyncio.to_thread`, never on the event loop.
**A failing embedder is said, not swallowed (fix/dev-embeddings).** `api/services/embedding_health.py` classifies an
embed failure — `credits` (402, or a 429 that says the quota is spent), `rate_limited`, `auth` (401/403), `unreachable`,
`unavailable` (5xx), `model_missing` — into one provider-neutral sentence. Sleep's index step reports that sentence once
(not one raw HTTP error per kind) and records the kind per bank in `$CICADA_HOME/embedding-health.json` (the bank's
path, the model id, the kind, a time — never text; outside every bank); a failed query embed in search is recorded too
(search still answers on words, `mode: lexical`). The next sync that leaves every table up to date clears it. After a
restart `/sleep/status` shows the remembered sentence as its `indexWarning` (the Sleep page's Details render it),
`/healthz` carries `embeddingModel` and `embeddingProblem` (an enum), and `make doctor` fails on it with the fix. An
unrecognised failure (a locked index, a bug) keeps its raw per-kind warning and is not recorded.
**A query is embedded with its table's model (audit 2026-10-05 P2-4).** The kinds are re-synced one after another, so
after a model switch one table can hold the new model's vectors and another the old one's; the bank-wide `model` stamp
only names whichever kind was rebuilt last. `_query_embed_fn(kind)` reads `model:<kind>` (falling back to the bank-wide
stamp on an index written before per-kind stamps); an injected embedder is used as given unless it names a different
model than the table's. `search_kinds` embeds once per model, and a short in-process cache (≤ 16 entries, 60 s, keyed by
the model, the table's width and a hash of the query — the text is never kept; emptied whenever a table is written) lets every search of one query share that embed: MCP
recall's entity and episode legs embed once (P2-8). **Entity hits are read against the page as it is now (P2-5):**
`search_entities` drops a hit whose page is gone or `dropped` — even with `include_archived` — and decides the archived
tier on the current status, not the last sync's copy.
**What an entity's vector is made from is a setting (2026-10-16, owner decision 4):** `entity_embed_text`
(`CICADA_ENTITY_EMBED_TEXT`). `full`, the default and today's behaviour, embeds name, type, aliases and the whole body,
its claims fence included; `prose` leaves the fence out (every claim has its own vector) and caps the text at
`ENTITY_EMBED_MAX_CHARS` (8,000 — past a local model's 512-token window, inside a hosted model's 8,191-token limit). On
the owner-scale synthetic bank the fence is 82 % of what is embedded (43.7M → 7.5M characters). A change re-embeds
every page whose text moves, once. The default flips only after `benchmarks.recall_ab` — the bank's entity vectors
built both ways into throwaway indexes outside the bank, its words index too, a labeled query set run through
`/search`'s page ranking and the vectors alone — shows search no worse on the person's own queries:
`api/.venv/bin/python -m benchmarks.recall_ab --bank <bank> --queries <questions.local.yaml | queries.jsonl> --out <file>`
(exit 0 = no worse; a metered model needs `--allow-metered`; query text is printed only with `--show-queries`). On the
synthetic bank, where half the queries are claim sentences and the prose is a 30-word vocabulary, `prose` loses every
claim-sentence query (search MRR 0.927 → 0.743) and ties every name query.
**Decay's bookkeeping is not what a page says (perf 2026-10-24).** In `full` mode the embedded text leaves out the claim
keys a night's decay moves while the words stay — `confidence`, `decayed_through`, `faded_by_age` — taken out of the
claims fence's JSON lines only (`vector_index.without_decay_marks`; prose and a quoted key inside a claim's text are
kept). Before, every page decay charged (~1,500 a night on the owner's bank) hashed as changed and was re-embedded with
the same words: on the owner-scale synthetic bank one decay night re-embedded 2,001 of 2,001 pages, ~30 ms a page with
the small on-device model on all cores; now 0 (44 on a real fake-engine drain, the pages whose words moved). An entity
vector no longer carries a confidence. The first sync after the change re-embeds each page once. Search is no worse:
`benchmarks.perf.embed_ab` (e5, 600 synthetic pages, 200 labeled queries) gives every page a cosine ≥ 0.998 to its old
vector and MRR 0.629 → 0.625, inside one decay night's own movement under the old text (0.629 → 0.635); the newuser
bank's MRR is unchanged.
