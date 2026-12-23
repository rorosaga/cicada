<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Media indexes, lexical search, derived stores and telemetry

### Pictures in the meaning index (vision item 3, 2026-10-28; G195's first image slice)
`api/services/image_index.py`. The owner: video, images, articles, websites "in the same embedding space with the
Gemma model … all running locally". Pictures are **one more kind of `vector_index.db`**: `vec_images` / `meta_images`
beside the text kinds, plus `stats_images` (the kind's mean vector and count), stamped only with its own
`model:images` / `dim:images` / `recipe:images` — never the bank-wide `model`/`dim`, which name the text tables' build
model — and left out of the text re-embed (`embedding_models.pending_switch` counts `REINDEX_ORDER` kinds only).
EmbeddingGemma 2's image encoder puts a picture in the text model's 768-wide space, so a text query meets pictures by
one cosine; a search embeds only the query's words with the text model the table records (`model:images`, the same id
as the text tables on an EmbeddingGemma 2 bank, so recall's cached query vector is reused) and **never loads the
image encoder**.

**What is indexed** (`image_index.sources`, only what is already on this Mac — nothing is fetched for it): `look` (a
saved look's screenshot, in the bank), `capture` (the newest in-bank thumbnail of each saved site's captures; one that
showed the person's account stays outside the bank and is not indexed), `preview` (a media page's stored preview,
`$CICADA_HOME/previews/<bank>/`), `still` (a saved YouTube video's still, or a watched day's — stored only once the
person opened that day — one row per video at its latest day). A still is YouTube's own picture for the id, never a
frame: no video is downloaded and no stream derived (G162). A watched day's still is indexed like its words and never
read by a model that writes memory (ruling 30). Each row's metadata says where it came from (source, page, watched
day's episode, capture, title, day) and the API path that serves it; vectors of pictures that live outside the bank
sit in this derived file inside it, like every other vector (git-ignored, never exported).

**Diffing.** A row's hash is the picture's sha256; the table is stamped with the model and **the same preprocessing
fingerprint the design board uses** (`recipe:images` = `vision_embedder.fingerprint()`: the recipe plus a reference
picture through the real decoder, so a `sips` change re-embeds too — one stamp for both picture stores). A changed
picture re-embeds that row, a picture gone drops its row, a renamed page refreshes metadata with no embed, the same
bytes under two keys embed once. A picture that fails is counted and never stops the rest. Without the image encoder
(or a decoder that cannot run) a refresh only drops what is gone; search keeps working from the stored vectors.

**A new model or fingerprint never empties search (review of #506).** The table has two generations (`images`,
`images_alt`); `serving:images` names the one search reads. A stamp change builds the other generation — resumed
across Sleep's stops while its own stamps match, never swapped in while a `limit` left pictures out — and when it holds
every picture that can be embedded, the pointer moves and the old generation is dropped in one transaction. Until
then search answers from the old pictures (the vector rail: the old table serves until the new one commits).

**Scores.** Raw cosines are not comparable across kinds (a text query sits nearer every passage than any picture),
so a picture is scored by its **lift**, `cos − μ`, where μ is the query's exact mean cosine over every picture
(`q · mean`, from `stats_images`, no scan), and shown only at `lift ≥ LIFT_MIN` (0.06) — "nothing found" is an answer.
**Over the others' mean** (2026-10-29, found driving the app with two added files): the lift is taken against the mean
of the *other* n − 1 items (`image_index.loo_lift`), so with a handful of items the right one no longer drags the mean
up with it (two passages: the plain lift halved the gap and nothing cleared the floor); over many items it is the same
number the floors were calibrated on. On the real models at n = 2 passages and 4 frames: the topics said lift
0.14–0.19 and the red-circle frame 0.13; topics absent ≤ 0.03 and other frames ≤ 0.05. **A lone item** (n ≤ 1, or a
count the stats don't record) has no lift and is never shown for free (review of #529: the owner's one look would have
answered every recall): its cosine must reach an absolute floor measured on EmbeddingGemma 2
(`LONE_PICTURE_COSINE_MIN` 0.67, `LONE_TEXT_COSINE_MIN` 0.68 — a drawn picture's query reaches 0.74–0.81 on it, any
other query's best picture 0.53–0.60; a said topic 0.73–0.77 on its passage, an unsaid one 0.55–0.62), and on any other
model it isn't shown at all (`image_index.clears`, `calibrated`). One recording on the real model: 3 of 3 said topics
shown, 0 of 4 unsaid.
Measured: on synthetic vectors with a modality gap (`benchmarks.perf.image_fusion`, 4 geometries × 3 seeds) RRF put a
picture in the merged top 5 of 100 % of documents-only queries and raw cosine never showed one, while subtracting the
kind's mean kept pictures out (≤ 0.3 %); on the real encoder (`benchmarks.perf.image_index_build`, 400 synthetic
coloured shapes) a query describing a picture lifts it 0.10–0.15, a near miss ≈ 0.08, the best picture for a query
about nothing drawn ≤ 0.03 — 32/32 first pictures right, 0/30 shown for nothing. DigUp's z-score (G195) fails the
floor there: an unrelated query's spread over pictures is a quarter of a related one's (σ 0.011 vs 0.047), so its
best picture reaches a right one's z (2.6 vs 2.2–3.3). The 0.06 floor was
calibrated on synthetic shapes; real screenshots should re-check it (one constant).

**Look-alikes (G260 S3, 2026-12-05): a save's neighbours, from the same tables.** `image_index.neighbours(entity_id,
k)` answers "which saves look like this one" from vectors already stored, embedding nothing: the save's **picture**
against every other save's picture (`images`, the serving generation, one row per save), else its page's **words**
against every other save's words (`entities`, `type: media` rows); `basis` says which, `None` when it has neither.
Scored like `search`: a neighbour's lift is its cosine minus the save's mean cosine to the other saves in that space,
shown at `NEIGHBOUR_LIFT_MIN` (0.08). Never itself, never another page of its own link, never one picture twice
(the same hash, or cosine ≥ 0.98: one video's still under another link). **A placeholder is no look:** one picture held
by 3+ saves with different links is a site's stand-in (a default card), and so is one text held by 3+ (word-less saves
titled "Instagram post"): never a neighbour, never a basis. The saves' vectors are kept in memory per bank and read
again only when a row's id or hash moves (a signature over the rows; the file's own stamp moves on every
connection). Measured on a copy of a real bank (counts only): 4,391 saves' pictures and 5,676 saves' words; a random
other save lifts ≈ 0.00, the fifth nearest 0.11–0.19 (p10–p90); five probe saves (a video, a repository, a book cover,
an X post, an Instagram save) gave 5, 5, 5, 5 and 0 neighbours (the Instagram save held only a stock title), each row
of pictures alike by eye; one call 20–130 ms warm, 0.6–2 s the first time. `look_alikes.find` names them for both
doors (`api.md`, `mcp.md`). Same-ingredient look-alikes (looks sharing a technique, `design_refs`) would be a second
list in that body, not a second route.

**Search the saves by words or a picture (G260 S8, 2026-12-05).** The same tables, one more way in. A **text query**
(`image_index.search_saves`) is embedded with the text model already on this Mac (EmbeddingGemma 2, the model the
picture vectors share a space with; never fetched, never the picture encoder) and scored twice: against every save's
**picture** vector (text to picture, leave-one-out lift over the saves' own mean, shown at `QUERY_PICTURE_LIFT_MIN`
0.10) and against every save's page **words** (`WORDS_LIFT_MIN` 0.14); a save found both ways keeps its better
score and says `via` both. A **picture** (`search_saves_by_picture`) is embedded in the picture child with the encoder
the person installed (none installed: `unavailable: "picture_model"`, nothing fetched), scored picture to picture at
`NEIGHBOUR_LIFT_MIN`, one row per picture; unlike a look-alike the same save's own picture is a hit (dropping a save's
screenshot finds the save). A site's placeholder is never a hit; a dropped or gone save never shows. Nothing is written:
the query, the picture's bytes and its vector live for the call (the text query vector sits in recall's cached query
vectors for a minute, keyed by a hash). Measured on a copy of a real bank (counts only; 3,851 saves' pictures and 5,484
saves' words): the best picture lift for a topic that is saved is 0.13–0.25 and the twelfth 0.09–0.13, for a query
nothing was saved about 0.06–0.10 (so 0.10 shows nothing for it); a words lift at 0.14 keeps a few real hits and not the
title-shaped noise a gibberish query matches at 0.10; a text find 45–100 ms warm (3 s the first, loading the text
model); a picture find about 2 s (the encoder). `look_alikes.search` names the hits for both doors (`api.md`, `mcp.md`).

**When it embeds — never on a search and never by Sleep.** `image_index.start_refresh` runs one refresh per bank at
a time (a trigger during a run runs it once more), only where the person's click installed the image encoder, never
while Sleep runs (it gives way between steps of 16, `RefreshStopped`, keeping what it wrote). Triggers: 30 s after the
backend starts, after a Sleep run ends, when the image encoder finishes installing, and 30 s after a preview or still
is stored, a capture records a new look or a look is saved (a burst folds into one run). The vectors are made in the
**picture child** (`embed_worker.images`; the text child is under "sqlite-vec" above): nice 10 and 4 threads like every
child, and a memory ceiling of 2,048 MB checked by the child after each request (`ru_maxrss`; macOS lets a
process set no address-space limit on itself) — over it, the child answers and exits and the next request starts
another. The design board's pictures (`design_index`) are made in the same child now.

**One refresh per bank across processes, one row per key (2026-12-05).** The per-process guard above did not stop a
second process (an MCP server, a script) refreshing the same bank: two runs diffed against the same old snapshot and
both stored the same pictures, 585 keys twice on one bank (counts only), so search, the kind's mean and look-alikes
saw one save as two. Now `refresh` holds an advisory lock beside the index (`vector_index.db.images-refresh.lock`,
`flock`, non-blocking: a second process gets `busy: 1`, writes nothing, and its runner looks again 30 s later); a
write replaces every row its key holds *now*, not the run's snapshot; `meta_<gen>(key)` carries a unique index; and a
refresh first heals a table that holds a key twice, keeping the newest row (`deduplicated`).

**Measured** (M-series Mac, the pinned EmbeddingGemma 2 + image encoder, 400 synthetic 640 × 400 JPEGs, cold): 59.9 s
= 6.7 pictures/s (150 ms each, the child's start and both models' load included; sips decode in its own child per
picture); the picture child peaked at 872 MB resident; the backend side grew 2 MB; the table is 4.5 MB for 400
pictures; an unchanged refresh 147 ms; the same 400 built into a copy of the owner's 8,028-page bank, 47.6 s. The
picture leg on that copy, its query vector already made by the entity leg (recall's and hybrid search's case): p50
8.7 ms, p95 17.6 ms; with no picture table, 2.2 / 3.8 ms. Each query embedding its own words first: p50 24 ms, p95
54 ms. Prefix search is unchanged (it never reaches the leg); the prompt hook never calls it.

**One store for looks (meaning index 2).** A look's picture vector the design board already holds — same bytes, a
stamp current for EmbeddingGemma 2 and this fingerprint — is copied into the `images` kind instead of embedded again
(`image_index._look_vectors`); the board keeps its own words leg, example-picture search and tiered order.

**Not yet:** files from folders the person picks (G195's app walk) and documents; a picture or recording group in the
app's find palette (a design-direction-D decision).

### Recordings and videos the person adds (meaning index 2, 2026-10-28; G195 stage 2)
*ROR-117:* a third kind, `image` (a photo) — no words, exactly one derivative (`frames/0.jpg`, a second post replaces
it), indexed as a `photo` picture with a file id and no time; `list_files` shows it; the app's viewer opens the original.
`api/services/media_files.py`, `api/routers/files.py`, the app's `MediaFileIndexer`. **Decided:** the owner told the
coordinator to go with the recommendation (2026-10-28) — speech is transcribed on the Mac by Apple's own recogniser and
the words embedded in the same space (no 561 MB audio model); a video's frames are sampled from the local file the
person picks, into the picture kind.

**The app reads, the backend parses bytes.** A recording or video the person drops on the window (the intake's one
door, `IntakeRouter.accept`, after the refused-roots guard) goes to `MediaFileIndexer`, never to the import. On the Mac
it transcribes the speech (`SpeechAnalyzer` + `SpeechTranscriber`, macOS 26+, only for a locale macOS already has a
speech model for — Cicada never asks for or downloads one, it says how to add one) and, for a video, samples a frame
every 3 s (≤ 1,200) and keeps one per shot (an 8 × 8 average hash that moved > 4 bits from the last kept), each a
≤ 640 × 400, ≤ 200 KB JPEG with its time. It posts only those derivatives: `POST /files/media` (name, kind, sha256,
size, length, language, segments with start/end) and `POST /files/<id>/frames` (≤ 64 a call). The backend never sees
the path or the bytes, never downloads, never derives a stream (G162).

**Speech permission.** `SFSpeechRecognizer`'s header documents a Speech Recognition prompt;
`SpeechAnalyzer`'s interface declares no authorization API, and whether the same TCC service gates it was not tested
(a test would raise the prompt). The app treats it as gated: `authorizationStatus()` (never prompts) is read, the
request is made only inside the person's own drop, and a denial keeps the file without its words, said in words.
`NSSpeechRecognitionUsageDescription` is in the bundle. Checked with fixtures only (`MediaFileIndexerTests`).

**Stored outside every bank:** `$CICADA_HOME/files/<bank>/<file-id>/` (`meta.json`, `transcript.json` scrubbed like
every writer, `frames/<ms>.jpg` + `frames.json`); a demo bank refuses (409). `DELETE /files/<id>` removes it; its
vectors leave at the next refresh, which the delete starts at once.

**A page for each (ROR-117, ruling 68; `api/services/media_pages.py`, its one writer).** Every stored item has a `media`
page, `file-<title>` (`-<file id>` on a clash): `media: {kind: file, media_type: recording|video|photo, file_id,
recorded_at, duration_s, language, transcribed_by}`, `source_episodes: []`, evergreen, then `## Summary` and
`## Why it matters` empty for the next PR (the app draws neither empty). Frontmatter holds only what the store knows
and changes rarely, so a re-post that changes nothing commits nothing; `recorded_at` is the item's own date (ruling 39:
a memo's recording date, else the day it was added). **The transcript is never in the bank or git.** `media:` with no
episode is import evidence and no conversation, so `quiet_pages` dims the page until a conversation names it, and the
title is the page's name (the file name is an alias), so Stage 2's name match lands on it. `meta.json` remembers the
page (`page`); a bank whose store lost it is read back by `media.file_id`. A page the person removed or merged away is
never made again; a renamed page keeps their name. **When:** `POST /files/media` and `/files/voice-memos` ask
`media_pages.start_sync` (3 s debounce, never waited for), the backend asks it at start, and a run that Sleep held asks
again when it ends (`sync` raises `SleepHolding`; admission is taken per batch, so Sleep is never kept waiting).
Pages are written under admission and the page lock and committed 250 at a time alone as `cicada` (trigger
`sync/media_files`); measured at 1,000 items: 1.7 s and 4 commits on a scratch bank (the second pass 0.27 s, no commit).
**Taking it out:** `delete` and `retire_source` first note the page in `files/<bank>/_retire.json` (page ids and who
asked, nothing else), and `sync` removes the page in one commit — `user` for `DELETE /files/{id}`, `cicada` for a store
tombstone — so a busy bank loses nothing. Git history keeps every earlier version of the page (title, kind, date, file
id, length, who transcribed it, anything the person or an agent wrote on it); it never held the words. The
transcriber is a contributor in `GET /entities/{id}/provenance` (`role: transcribed`, no counts), derived from
`media.transcribed_by`. `cicada_recall_detail` adds one line (segment count and length) and never a word of the
transcript; a remote reader without `sources` gets not even the line.

**Whose words.** A transcript is **the recording's words** (`words_by: the recording`): never an episode, never the
person's own for promotion, never read by Sleep (G195), and every hit says so ("the recording's words, at 12:34"). A
file becomes memory only when the person or an agent uses it in a conversation; then that conversation is the evidence.

**In the one index.** The words are the `files` text kind (passages of ~1,600 characters that keep whole segments and
their start and end, embedded by the bank's text model through `vector_index`'s own diffing sync, so a model switch
rebuilds in one transaction; `stats_files` holds the kind's mean); the frames are `images` rows with `source: frame`,
their file and time. Only the background refresher embeds them (`image_index.start_refresh`, which now also runs for
a bank with added files and no image encoder), outside Sleep, never on a search. `/search?kinds=file` (opt-in, never
in `KINDS`) and recall's "From recordings and videos you added" (local doors only) score a passage by its lift over
the query's mean across every passage, shown at `media_files.TEXT_LIFT_MIN` (0.12): on the real text model a topic said
in a synthetic hour lifts its best passage 0.18–0.2, a topic never said ≤ 0.04 (`benchmarks.perf.media_index_build`).

**Measured** (this Mac under other sessions' load; the pinned EmbeddingGemma 2; synthetic media only): the words of
one hour of speech (9,000 words, 33 passages) embed cold in 7.6 s; the `files` leg answers in p50 10 ms, p95 15 ms.
Transcription itself runs in the app at the recogniser's speed (not run here: it would ask for Speech Recognition;
published figure for the same API ≈ 45× real time, so ≈ 80 s an hour). A video's frames, sampled in the app
(`testBenchFrameSampling`, synthetic 10-minute 1280 × 720 videos): ≈ 37–39 s of sampling per hour; a slide-like video
kept 79 frames in 10 minutes (≈ 470 an hour, ≈ 31 KB each), a mostly still one 1; at the measured ≈ 150 ms a picture
those embed in ≈ 70 s an hour (the worst case, a frame kept at every sample, 1,200 × 150 ms ≈ 3 min). On a copy of the
owner's 8,028-page bank with one hour added, interleaved: recall p50 269 → 278 ms, p95 1,629 → 1,568 ms (noise); the
`files` leg 2.1 / 3.5 ms with no table … 3.4 / 6.2 ms with the hour.

### Found by the words inside (ROR-117, G43, 2026-11-05)
`api/services/file_words.py`, `media_files.find`, `search_service._file_kind`, the app's `PictureText`. **Why:** the meaning
leg alone cannot find a distinctive word said once (a surname, a product, a number), a lone passage never clears its floor,
and the palette's as-you-type pass cannot call an embedding model. **Where:** an FTS5 table `fil` (+ `fil_state`, one stamp and
one rowid slot per file) **inside `search_index.db`** — not a table in `vector_index.db`, whose mtime is Sleep's sync cursor
and whose existence says a model has indexed something, and not a kind of its own: a words index must exist with no model.
`search_index` never touches it (its builds drop only its own tables); the table is created only when a file exists, rebuilt
from the store when missing or when its layout tag changes (bulk, in a background thread; a search serves what is there),
diffed against the store's stamps at most every 2 s, and a write re-indexes its file at once. **Taking a file out** (`DELETE
/files/<id>`, `retire_source`) drops its rows in the same call (a rowid-range delete). **The same passages** the meaning kind
embeds, so the two lists fuse per passage with `search_service.rrf_scores` (the one fusion): a hit is a passage, never a word
hit and a meaning hit of the same one. **Where a hit lands:** the start of the segment of the passage that holds most of the
query's words (the earliest on a tie), for a word hit and a meaning hit alike; the passage's start when none holds any
(`media_files._at_ms`; a passage keeps `[offset, start ms]` marks per segment). **Doors:** `kinds=file` is now asked by the
palette's prefix pass too (words only, no embedding call; frames stay hybrid), `/search`, and recall's "From recordings and
videos you added" (words and meaning, the excerpt around the words). A question in plain words falls back to the question's
rare words (those few passages hold) when no passage holds every word. **Rails:** a derived file, git-ignored and in
`bank_registry`'s never-copied list; the words are the recording's, never an episode, never read by Sleep (a test pins that no
Sleep module imports either module); the query and the passages are never logged; the remote connector still sees no `files`
section (recall's is local-doors-only; a test proves the new words are not in a remote recall).
**Text read from a picture.** The app reads the text in each kept frame with Apple's on-device recogniser
(`VNRecognizeTextRequest`; no permission, nothing sent) and posts it as the frame's `text` on `POST /files/<id>/frames`;
`media_files.record_frame_text(file_id, [(seconds, text)])` is the one function a photo item calls too (a photo is `(0, text)`).
Stored beside the frames (`frame_text.json`, ≤ 4,000 characters a picture, scrubbed with `episode_scrub` like a transcript), a
run of the same text over consecutive frames is one passage, embedded as a `files` passage with `from: picture` (so searchable by
meaning) and indexed by words; a hit says "text read from the picture, at 0:42". At most 600 of a video's kept frames are read
(time only). Coordinator's decision: this OCR is allowed because it is on-device, app-side and goes through the same scrub.
**Measured** (synthetic; scratch home; `benchmarks.perf.file_words_bench`): the palette's prefix pass on a synthetic bank of 2,000 pages and 1,500 conversations (the size the 12.5 ms figure was taken at), this Mac under other sessions' load, so its own baseline is p50 11 / p95 18 ms: adding `file` costs p50 +0.7 ms and p95 +0.5 ms at 2,000 passages, +1.0 at 10,000 and +1.1 at 25,000 (the words leg alone: p50 0.7 ms; p95 1.0 / 3.2 / 4.5 ms at 2,000 / 10,000 / 25,000 passages; a two-letter prefix is unranked, newest first). Building the table from the store: 1.7 s / 10 s / 34 s for those counts, in the background when more than 40 files are out of step. Recall of a distinctive word said once (an invented surname, a code, an eight-digit number) with the real text model (EmbeddingGemma 300m, local cache), 1,800 passages: the word alone, by meaning only 89 of 90 at rank 1, by words only 90 of 90, fused 90 of 90; inside a question ("what did they say about <word>"), meaning 87 of 90 at rank 1 (88 in the top 8), words 90 of 90, fused 90 of 90. At 240 passages meaning already finds 30 of 30, so the gain is the tail and the cases the model is not there for: no model, a lone passage, as-you-type. Two passages: a paraphrase is found by meaning, not by words; the exact word by both.

### Voice Memos (G43, 2026-11-05)
`media_files.record_media(source="voice_memos", source_key, recorded_at, transcribed_by)`, `POST /files/voice-memos`, the
app's `VoiceMemosReader`. The scorecard for every kind of media is [`multimodal-scorecard.md`](../../goals/multimodal-scorecard.md).
**Same store, same rails as a recording the person adds:** words made on this Mac and posted as derivatives, outside every bank,
`words_by: the recording`, never read by Sleep, the audio never leaves the Mac, a demo bank answers 409 and a replica forwards
nothing (`CAPTURE`). **What differs:** the item is keyed by the store's own id (`sha256("voice_memos:<id>")[:16]`, pinned in
both test suites), not by its bytes, and dated by its own date (`recorded_at`, aware UTC, ruling 39; `added_at` is when Cicada
heard of it). The same bytes posted again are `unchanged`; a changed recording re-stages the same item (`updated`); a body that
carries `present` (sent only after a complete read) tombstones every item the store no longer lists (`retire_source`: words and
frames go, `meta.json` stays with `deleted_at`, vectors leave at the next refresh; a recording that returns is a fresh add).
`transcribed_by` (also on a dropped file) names who made the words; nothing shows it yet.

**The app reads, the backend parses bytes.** `VoiceMemosReader` (off by default, on only from the person's Connect on the
*Voice Memos* tile, which draws Apple's icon from the installed app by bundle id and commits none) copies
`~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db` with its `-wal`/`-shm` into a
temporary folder, reads `ZCLOUDRECORDING`'s whitelisted columns that exist (`ZUNIQUEID`, `ZPATH`, `ZCUSTOMLABEL`, `ZDATE`,
`ZDURATION`, `ZTRASHEDDATE`), and takes a row only with a valid id, no trashed date and an audio file *inside that folder*
(only the path's last component). Anything missing reads as "no recording". It transcribes with `MediaFileIndexer`'s recogniser
(Speech Recognition asked for only inside Connect), posts one memo a call, and re-reads a memo only when its file's size or
write time changed. Full Disk Access is needed only if macOS refuses the folder: then the existing needs-access words and
the Full Disk Access button show. **Not verified:** the table and column names are Core Data's usual and were not checked against
a real store (the owner's recordings are never read in development); `ZTRASHEDDATE` may not exist; the on-disk file type
(`.m4a`, or a newer container) is judged by its UTType; macOS 14+'s own embedded transcript is not used. **Open (owner):** a
voice memo is usually the person speaking, yet its words are stored as the recording's and never read by Sleep; whether Sleep
may read them, and as whose words, is not decided here.

### The quick read's provisional records (G207, 2026-10-22)
`<bank>/.awake/<episode>.json`, one per conversation a quick read covered (`awake_read`, its only writer). It holds
the body revision, the read time, the engine and model, the provisional claims (each `Claim.to_dict()`, G118 spans
included, on pages that exist), and the held names (name, type, page id they would key to, claim count). It is a
**derived artifact**: listed in `bank_registry.DERIVED_ARTIFACTS`, so it is git-excluded, skipped by a bank copy and
an export, and never committed. Losing it costs only the wait until Sleep. Recall reads a record only while its
episode is `processed: false`, and Sleep's `settle` deletes it when it retires the episode. It is never a page,
never a claims fence and never a `pending_store` line: Sleep stays the authority (`capture-and-sleep.md`, "After
capture").

### SQLite FTS5 (lexical index, G136)

*Why FTS5 beside sqlite-vec (moved from CLAUDE.md's decisions table, 2026-12-03).* Type-as-you-go needs words, not
meanings: a derived lexical index answers a prefix without an embedding call, and finds aliases, claims and
conversation text by what they say.
**Merged after Sleep once it grew (G273, 2026-12-09).** FTS5 adds a segment on every write and merges only now and
then, so an index kept up to date document by document carries many partly dead segments: a copy of the owner's
304 MB index was 213 MB after `'optimize'` and a `VACUUM`, with the same rows. After Sleep's `refresh`, once the file
is 25% past its size after the last optimize (`meta.optimized_size`; never optimized counts) and at least 32 MB, every
FTS table is merged into one segment and the file vacuumed (`optimize_if_grown`, about 8 s there; readers never wait,
a writer waits on `busy_timeout`; a busy file or a running build is left for the next refresh). The prefix indexes
stay: without them the file was 145 MB but type-as-you-go is a range scan.
**A long page is searched to its end (G288, 2026-12-21).** A page's row holds its first 8,000 characters (`BODY_CHARS`) and
new facts go last, so on a page of 200 facts a word of the newest one found nothing. What is past the row is in `tail`:
pieces of whole lines, about 800 characters, each under the page's names; saved pages and backlog items too. It is a table
of its own because every reader of `ent` (the prompt hook's names, the row counts, bm25's averages) reads one row a page.
*Ranking* (`search_service._late_pages`): a long page holds nearly every word somewhere, so it is found
where a piece holds the words, and goes ahead only of pages holding fewer of them than its best single fact does with the
page's names (counted over the piece, eight unrelated facts outranked the right page); pages found by their own row keep
their order. The word list keeps its cut: a late page whose fact lands past it has no vote, whatever word its name shares. The hit's snippet is the late fact. *An existing index is not rebuilt:* `fill_tails` reads only the pages
longer than the row, 25 to a transaction, in the background worker or Sleep's refresh, and search answers as before until
each lands. `tailed` holds the document state each page's pieces were cut from; pieces count only while it matches `docs`,
since a process still running older code rewrites a page's rows and never touches `tail` (the next fill cuts them again).
`api/services/search_index.py`. One `search_index.db` per bank, **beside `vector_index.db` and never
inside it**: entity names + aliases + prose, every claim (superseded ones kept as history), episode
titles + 600-character passages that tile the evidence text exactly, media/paper metadata, inbox
questions and backlog items (G150), in seven per-kind FTS5 tables and one for long pages (`unicode61 remove_diacritics 2`, prefix `2 3 4`; rowid
`doc_id << 16 | n`). `dropped` pages are never indexed. An episode's `docs.meta` carries what a hit shows without
reading the file — title, harness, origin, conversation id, hash, `index_only` (ruling 30, schema 6) and, for a saved
link's episode, its `site` key (schema 7, review of #372; `channel_items.saved_episode_url` → `reading_hosts.mark_key`,
the Waiting row's rule), so the palette draws the site's own mark. **Derived and disposable** (TODO ruling 3):
deleting it costs a few seconds of CPU and never a fact; a missing, corrupt or schema-mismatched file is
rebuilt, never an error. **Never tracked:** `bank_registry.ensure_derived_excluded` writes
`.git/info/exclude` before the file first exists. It follows a worktree or submodule bank's `.git` file
to the real git dir, and a new bank's `.gitignore` lists the file too. It never edits an existing
`.gitignore`, which would dirty the tree and smear into the next `git add -A` commit. **Freshness:**
Sleep brings it up to date beside the vectors (`search_index.refresh`, off the event loop — the
stamp diff `ensure_fresh` uses, so an idle night re-indexes nothing; a full build only when the file is
missing, damaged or of another schema); every read path calls `ensure_fresh`, a stamp diff over directory
listings (`bank_index.stamps`) that parses only the files whose `(mtime_ns, size)` moved — any difference counts, so a
same-size edit, an add, a removal, a rename and a checkout are all caught, and a fresh process learns "nothing moved"
without a parse (at most one check a second, inline up to 64 changed files, one background worker beyond). The
listing is always taken after the stamps it is compared with (never a `shared_scans` memo), a removal is re-checked
inside the write against the exact name, case included, in a fresh listing (a stat of the old name still succeeds
after a case-only rename on APFS; recall's existence filter applies the same rule), and every write that changes a
row stores a new random `generation` in `meta`: a process that sees another's generation reloads the stamps from the
file before diffing, so rows another process wrote or deleted are never shadowed by a stale in-memory copy. A write
that changes nothing keeps the generation, and a file that fails to index is remembered by its stamp, so one odd file
is tried once per stamp per process, never bounced between processes; the
lifespan and a bank switch warm it in the background. The caller always passes the active bank's path
— the module never resolves a bank (the split-brain rule). `search_service` ranks over it (QuickMatch
tiers 0–2), fuses it with the stored vectors in `mode=hybrid`, and **never embeds in `mode=prefix`**.
**The query is never logged**: not by loguru, and not by uvicorn's access log (`api/main.py` strips the
query string of `/search` and `/conversations/recent`, G136 R22).
**Every claim's object, per page (`claim_rows`, 2026-10-19).** G141's reverse layer (the Projects list and a
project's cluster) resolves every indexed claim's object against the page names it holds — id, name or alias, the
`resolve` rule — instead of a MATCH OR'ed over every project's id and name (~0.6 s at 700 projects). The rows
(`object`, payload JSON) are kept in process memory per page under the stamp the index holds and re-read only for a
page whose stamp moved (one range read per page, one scan past 64), in one read snapshot with the stamps they are filed
under; disposable like the file, `None` while no usable index answers. Only a page-to-page claim names a project: the
payload carries `object_kind` (added without a schema bump — a row indexed before reads by id or name only, never by
alias), a `value-of-` predicate never names one, and an alias under 3 characters names nothing (the detail's
`_tree_names` guard). The list's converted payloads are a slotted LRU (`_PAYLOAD_CLAIMS`, 40k, ~1.2 KB each with
its key; ~13k / ~16 MB on the 8k-page synthetic bank).

### The derived store (G246, ruling 81)
`derived_store` keeps one read model's per-file records at `$CICADA_HOME/derived/<bank name>-<8 hex of its resolved path's hash>/<name>.json`
(0700 folder, 0600 file, written to a temporary file and renamed): **derived and disposable**, outside every bank and git, never served
by a route or tool, and keyed by the bank it was made from three ways: the folder name, the resolved path the file repeats, and a `tag`
(the record version, the release, and a hash of the source of every module a record is made with, so a new release or an edited rule makes each record again once and nothing has to remember to bump a number). A file that is missing, truncated, not JSON, of another format, another tag
or another bank is "nothing stored": the caller derives from the bank and writes again, and nothing raises into a read. The first user is
`saved_posts` (`saved_posts.json`: `(mtime_ns, size, record)` per page and episode, plus the edge rows a claim backs; ids, origins and the person's own folder names, no word of a page or a save), so the graph's change
check does not parse 19,000 headers in a fresh process; `features.md`, "The check stays cheap on a cold start". A bank moved to the trash
takes its records with it.

### Continuity index and session registry (G110 slice 1a)
`$CICADA_HOME/continuity/<bank-id>.index.json` is a **derived, disposable** map of every `ep_*.md` to `(mtime_ns, size, row)`, where a
row is the head scalars of a Stop-hook episode (`id`, `harness`, `session_id`, `cwd_hash`, `captured_at`,
`last_turn_at`, `processed`, `processed_by`) read from at most 16 KB up to the first `turns:` key — never a full parse
inside a hook. It lives **beside the registry, never inside a bank** (G110 fix round 2: proving that git ignored an
in-bank file proved unreliable, so nothing is written there and no git runs on this path). It shares the registry's
guarded home, no-follow regular-file opens and 0600 files; its lock is `<bank-id>.index.lock` beside it; with no safe
home, contention or any I/O failure it stays in process memory. Its rows keep `capture_kind`, so a persisted index
decodes after a restart. Schema 2 derives `cwd_hash = sha256(project_dir)[:16]` from episode frontmatter;
the plaintext path remains only in that episode, and no title or turn is persisted in the index. Cached rows accept
validated hashes, not paths. Selection compares the hook cwd's hash; the chosen full parse revalidates against the
actual episode path value, never a frontmatter-supplied hash. Schema-1 path caches and extra cached fields are replaced
atomically on a successful index write, even for an empty, missing or unreadable episodes directory; episodes are
unchanged. An older in-bank `continuity_index.json` is ignored, never read and never deleted. A wrong schema or
malformed row is rebuilt; it is never an error and never an authoritative absence.

The **continuity registry** (`api/services/continuity_sessions.py`, `$CICADA_HOME/continuity/<bank slug>-<hash8>.json`)
is outside every bank — `continuity_home` refuses a `CICADA_HOME` that resolves (symlinks followed) inside the memory
root or any configured bank. One row per harness session: the harness, `sha256(cwd)[:16]` (never the path),
`started_at` (earliest), `last_prompt_at`, `seen_at` and `ended_at` (latest), `continues` (one episode id, first write wins). Ids, a hash and
times only; monotone merges; one bounded `flock` transaction per request; 30-day expiry, ≤ 1,000 rows, files 0600.
Every registry, lock and index file is opened without following a symlink in its final component and refused unless
it is a regular file (`continuity_sessions.open_regular`), so a planted link can never redirect a read, a write or a
`chmod` into a bank.

### The catch-up cursor and the "still?" answers (vision item 10, 2026-10-28)
`$CICADA_HOME/inbox_catchup/<sha256(bank path, session id)[:20]>.json` holds the inbox ids one session's catch-up
already served (`inbox_catchup.Cursor`): ids and a time, written atomically, 0600, outside every bank and git,
forgotten after 12 hours (each read sweeps the old ones). Neither the path nor the session id is stored in clear.
`<bank>/_still_answered.yaml` (`still_questions`) is the bank's memory of the person's answers to "Are you still …?":
`answered: {<claim id>: {on: <day>, answer: still|ended|other|dismissed}}`, written by the conflict resolver and
committed with the answer as the person's (the `_merge_rejected.yaml` pattern), so a claim answered is not asked again
for 180 days (a role) or 120 (an interest). An enum and a day — never a label or the person's words.

### Telemetry ledger (`~/.cicada/telemetry/`)
Append-only JSONL, machine-global, **never in a bank or git**. `CICADA_TELEMETRY=off` disables it.
**IDs and enums only — never claim text, query text or answer text.** The `read` kind (G124) records
an entity id and a surface enum, filed in a sibling `reads-*.jsonl` that
`sync_service.components["telemetry"]` deliberately does not stat — the app maps that component onto
its consumption domain, so a card open must not move it. The `hook_recall` kind (G149) is one row per
recall-hook firing: harness, event, reason enum, the page ids and their count, token and latency buckets,
and the model id when the harness sends one. It is filed beside `read` for the same reason, and like
`capture` it is a per-turn receipt that `consumption_stats._activity` keeps out of every Usage view. The
prompt never is. The `read_agent` kind (G166) is one row per `cicada_record_read` call — entity id, an `outcome` enum, a
`host_class` enum (`walled | public`), the harness and connector id; never a URL, the tool the agent named, a note or an
excerpt — filed beside `read` and kept out of every Usage view like `capture`. The `check_agent` kind (G61 S3) is one row per `cicada_record_check` — item id, entity id, `outcome`, `host_class`, `effect` (`noted | recommended`) enums, harness, connector id; never the source, its host, a quote or a proposed value — filed beside `read_agent`. The `web_check` kind (TODO ruling 27) is one row per web lookup settled, skipped or undone —
`action` (`settle | skip | undo`), item id, entity id, `by` (`sleep | agent | person`), a `reason` enum, harness; never
the query, the link, its host, the quote or the answer — filed beside `read_agent`; the lookup's engine call itself is
an `llm_call` of stage `web_check` with its price. The `video_queue` kind (G162) is one row per claim, release or completion — `action`, `count`, a
closed fail-code enum, the harness and connector ids; never a link, a title or a reason — filed beside `read` and kept
out of every Usage view (`SIBLING_KINDS`, `NON_SPEND_KINDS`, `PER_TURN_KINDS`).

**Thinking tokens (2026-12-22).** An `llm_call` row carries `thinking_tokens`: how many of its `output_tokens` went to
thinking, as the engine reported it (Claude Code and the Claude API: `output_tokens_details.thinking_tokens`; Codex, Antigravity
and litellm's providers: their own reasoning count). A number, never the thinking's words. `null` means the engine did not
say, or one turn of a several-turn call did not; a 0 is a reported 0. It is part of `output_tokens`, never added to it. Rows
written before it read `null`.

**Cycle usage (2026-09-28 ruling, Sleep page only).** Every `llm_call` a Sleep cycle makes carries `refs.cycle_id`
(from the ambient `sleep:<id>` scope, so it survives `to_thread`/`gather`; the engine-independent tail runs outside
that scope and is never counted), and the cycle's `sleep_run` gains `usage_tagged: true` plus, when observed,
`plan: {connection, windows: [{window, before, after, resets_at, before_is_first_seen}]}` — numbers and enums only.
Claude's windows come from the calls' rate-limit signals (`before` is the value after the first call); the ChatGPT
plan's from two fresh app-server snapshots bracketing the cycle. `api/services/cycle_usage.py` derives `usage` for
`GET /sleep/history/{commit}` and `usageSummary` for `GET /sleep/history` at read, joined after the git cache; every
figure carries its basis (`charged` | `list` | `plan` | `free`), and a cycle without the marker reads `null`, never zero.
The Sleep page's Details (Last cycle, Past nights, an opened cycle's Models) and the engine menu's captions read them
(2026-09-28 ruling); a `plan` block and a `cycle_id` are numbers and ids, never text.
An `llm_call` with a real cost carries `refs.cost_source` (`telemetry.COST_SOURCES`, 2026-10-16): `provider` when the figure is the charge the provider reported for that call (OpenRouter's `usage.cost`; litellm sends `usage: {include: true}` on every OpenRouter request), which wins over `table`, litellm's estimate from its bundled price table. A model the table does not list still gets OpenRouter's own charge; with neither, `cost_usd` is `null` and no source is filed — unknown, never zero.
Since Sleep page v5 a drain's calls also carry `refs.drain_id` (the run's id, ids only), so `GET /sleep/runs/{id}` sums a whole run — a paused or discarded batch's calls included — and `sleep_run` rows carry `drain_id`/`batch`/`batches`; `usage_for_drain` lists a plan window at the run level only when every batch saw the same reset time.
**Plan share (owner 2026-10-16; no new ledger field — derived at read).** A plan run's `usage.planShare` /
`usageSummary.planShare` (and the engine menu's `lastRunShare` + `lastRunEquivUsd`) say, per window, weekly first, how
much of it the run used, each with its basis: `measured` (the window's own reading moved by a point or more: after −
before, the whole plan's change), `under` (it did not move at the reading's 1-point resolution: below `under`, `share`
null — never 0) or `estimated` (the run's list-price size — the CLI's own metering, which weighs model and cache as a
plan does and raw token counts do not — times the window's pooled rate from earlier cycles that moved it by ≥ 2 points,
at least two of them, over the last 35 days machine-wide; with `samples`, and `under` too when the reading itself did not
move, which caps it). A window with neither a reading nor a rate is left out; a model's own window is never estimated
for a run that did not report it (`cycle_usage.plan_share`, `rate_samples`, `rates_of`).

**Page-read counter (ruling 70, 2026-11-06; `api/services/page_reads.py`) — not the ledger.** A small per-memory count of
how often each page was *read*, used by one thing: the inbox order (`question_order`, `features.md`). Deliberately a
separate store: the ledger's rail is "nothing learned from it is auto-applied", and an order learned from it would be
exactly that. `$CICADA_HOME/page-reads/<bank id>.db` (0700 dir, 0600 file, sqlite WAL, 0.5 s timeout, like
`agents/seen.db`), **outside every bank, never in git, never on the network, never served** by any route, tool, `/v1`,
export, sync or replica (a test walks the importers and the responses). One file per memory, named by the bank's `id`
in `banks.yaml` (survives a rename; a duplicate gets a new id, so nothing mixes; a bank with no id yet counts nothing,
so a path-named file can never split the counter; the file name never holds a bank name). A row is `(page id, value,
last day, that day's weight)`: no query, no text, no timestamp beyond a day, no per-day history.
* **Counted once a page a day, at the day's largest weight:** opened 1.0 (the person opened the card; an agent's
  `cicada_recall_detail` or `cicada_project`, or a project timeline's `200`) · shown .25 (a page recall showed; a page
  Ask read). Half-life 30 days; the order reads r ÷ (r + 3), so a looping agent adds at most 1 a day and saturates.
  The one choke point is `telemetry.record_read(…, memory_path=…)` by surface suffix (`-recall` shown; plain, `-project`,
  the remote runtime's `remote` and the app's opened; `-backlog` not counted), plus Ask's `answer_query`; an in-process memo makes a burst of recall
  hits one write.
* **Today's reads count from tomorrow:** the table leaves today's weight out, so the order cannot move during a session
  or feed back the same day, and the table is exact for the whole day (cached per day). `GET /inbox`'s ETag folds the
  day-cut digest, which moves at most with the day.
* **Never counted:** the recall hook's automatic injection (picked by the person's words, which `page_use` already credits
  through `source_episodes`; no one chose it), `cicada_backlog` (backlog items, not the page), Sleep, any process with
  `CICADA_CAPTURE=off` or `CICADA_RECALL=off` (Cicada's own spawns), a demo bank, a replica, and — **no new setting** —
  anything while `telemetry.enabled()` is false: with recording off the counter is a no-op (nothing written, table
  empty) and the order runs on `page_use` alone. A disagreement between processes can only undercount.
* **Derived and disposable:** a missing, wiped, locked or corrupt file is an empty table, never an error (a corrupt one is
  removed and starts over); nothing raises into a read; a failure logs a class name, never a page id. The backend's inbox
  read prunes rows for pages that no longer exist once a day (never on an empty page list).
* **Whole-memory forgets:** deleting a bank (`DELETE /banks/{name}`, the only one: the CLI calls the same route) deletes
  its file with its `-wal` and `-shm`, reading the id first because the trash drops the registry record. A bank folder
  removed by hand leaves its small file (known and left); a replica copy kept on disk after leaving replica mode is
  never counted. Rows for pages the person deletes go with the daily prune (no page-delete route exists).

**The Writer shadow (G256, 2026-12-04; `api/services/lazy_articles.py`): measurement only.** Would writing a page's
article only when it is read lose much? For seven nights per memory, Stage 3 logs each page it calls the Writer for
(night, run id, create or update) and which of three rules would have skipped it, read from the page-read counter as it
stood before the night: `never_read`, `unread_30d`, `faint` (a decayed count under half an opened day). The counter's
choke point (`page_reads.count`) and the recall hook's route then record, by day, any read of a logged page within seven
days of the last night: `opened`, `shown`, or `hook` (its own column: the counter never counts the hook, but the hook's
note carries the page's summary, which is cut from the article). `$CICADA_HOME/lazy-articles/<bank id>.db`, ids, days
and enums only, the counter's gates and privacy line (outside every bank and git, never served; deleted with its bank,
its pages' rows gone on a hard delete). It changes nothing Sleep writes and stops by itself; deleting the file starts a
new measurement. `api/scripts/lazy_articles_readout.py --bank <path>` prints the miss rate per rule. **Acted on (ruling 70 amended 2026-12-09):** the counter now also decides which articles wait (`lazy_articles.LIVE_RULE`, `capture-and-sleep.md`);
the shadow logs before that rule drops a page, so it keeps measuring how often a waiting page is read soon after. The
only thing a waiting page keeps in its file is lever 1's `prose_owed` stamp (days and sentence hashes, never a word).

**Feedback events (G113):** every inbox resolution emits a `resolution` event (`stage: feedback`,
`refs` = item id, kind, predicate, entity id, action label, `verdict: agreed|overruled|neutral`,
winner/loser claim ids, the extractor's confidence and model, and since vision item 10 the question's `asks` shape
its page's `page_use` bucket and, since ruling 70, the question's `impact` bucket (`high|mid|low` of `question_order`'s
score, taken at admission before the resolver writes; so the reward can say whether the order asks what the person
answers, and a human can check its constants) — ids and enums only, never claim text), Stage-3 reconcile emits one `audit` event per supersede/reject, and the dedup sweep emits one
`dedup_verdict` per judged pair. `telemetry.FEEDBACK_KINDS` names the three (a superset,
`NON_SPEND_KINDS`, also excludes `capture`/`handshake`/`read`); `consumption_stats.stats()` excludes
them from `by_connection` so they never show as an "unknown" connection. Nothing learned from the
ledger is auto-applied — `GET /consumption/feedback` shows the rates; feeding them back into
prompts is G78.
