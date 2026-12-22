<!-- Part of ../storage.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Design references and site captures

### Design references — looks, on the pages of the things they show (design taste, owner 2026-10-14; 2026-10-20)

A look the person likes is memory: **one markdown file per reference** at `<bank>/design/<id>.md` plus its screenshot
at `<bank>/assets/design/<id>.<png|jpg>`, both **in the bank and committed together** — the screenshot is the person's
own capture of a page that may not look the same tomorrow, so it is an asset like an uploaded picture, not a cache.
Ids are `<UTC day>-<site slug>` (`2026-10-14-dashboard-example-com`), `-2`, `-3`… on collision, claimed by an exclusive
create (`markdown_parser.write_new`). Frontmatter: `id`, `title`, `url` (http/https only, no credentials), `site`,
`captured` (UTC `Z`), `added_by` (`user` | a harness | `agent`), `session`, `via` (`app_capture | drop | paste | agent |
explore | demo`), `image: {file, sha256, width, height, bytes}`, `region` (optional), `palette: [{hex, share, role,
declared?}]`, `look` (the palette's words: dark/light, muted/vivid, hue names), `tokens: {fonts, generic, colors,
font_sizes, spacing, radii}` (from the snippets), `computed` (the page's computed type and colour roles, below),
`note_by` (who wrote the note, written when it is not the person), `tags`, `entity` (optional; the page the look shows, never
created — below). Body: the title, the screenshot embedded as `![Screenshot](../../assets/design/<id>.png)`, the link, the note —
under `## What I liked` only when it is the person's own words, under `## Noted by <agent>` ("Noted by Claude Code")
when an agent wrote it (looks v2, 2026-10-15; any heading in it demoted) — and `## Snippets` (fenced code).

**Whose words (looks v2).** `note_by` defaults to the author: an agent's note is the agent's, whatever it says the
person liked. Only a note Cicada itself read from the person's own save (an explore Look's saved reason) is theirs
(`note_by: user`). An agent door never writes as the person: `via=agent` with no author is the generic `agent`. The
REST door takes `author` (a harness id from the Sources page's table, or `agent`; free text is a 400) and commits under
it with trigger `agent/rest_api`. A reference written before looks v2 with no `note_by` is read as: `via: explore` →
the person; `added_by` an agent → that agent; `added_by: user` with `via: agent` → `agent` (the REST door stamped
agents as the person until then). **One writer**, `api/services/design_refs.py`, behind every door: REST (`routers/design.py`),
MCP (`mcp_tools.save_design`) and the demo. Every text is scrubbed (writer `design`); one screenshot (by sha256) is one
reference; PNG or JPEG only, 32–8192 px, ≤ 4 MB (the app shrinks to ≤ 2560 px first). **Never an entity page** (the 10
types stay closed): Stage 1 never reads `design/`, and a reference never decays; the one thing written under `entities/`
is a page's `## Looks` section (below). The
person's writes commit alone as `Design reference <day>` / `Cicada-Author: user` / `user/companion_app` and are refused
in a demo bank and while Sleep holds the pages; an agent's as `Agent write` with its harness and session. An agent
removes only what it added. `sync_service`'s `design` component (a stat walk of `design/`) is the board's ETag; it is
not a Store domain.

**A look lives on the page of the thing it shows (owner rulings 2026-10-20).** *"This should be ingrained in the
markdown of a specific thing."* The record stays one file in `design/` — its palette, tokens, specimens, note and
vectors are the look's, and a page's prose rewrite can never lose them — and its `entity:` is the attachment. The page's
markdown renders it: a canonical `## Looks` section (`entity_body.CANONICAL_SECTIONS`, after `## Links`), one bullet
per look, newest first — `- [<title>](../../design/<id>.md) · <site> · <day>` with the screenshot embedded on the
indented line below (`![<title>](../../assets/design/<id>.png)`) — so git, GitHub, Obsidian and an agent's
`cicada_recall_detail` read the page whole. **Why the record stays separate, not moved into the page:** the page is
rewritten by Sleep's writers and capped by its article budget, the 10 types stay closed, a look never decays while its
page may archive, the screenshot's hash, palette and vectors key on the record id, and moving a look between pages is
one frontmatter field. **One writer:** `design_refs.sync_page` writes the section surgically (the prose before the claims
fence edited, the fence and ledger untouched, nothing else moved) under the page lock, from the records; an empty
section is removed. Being canonical, Sleep's merges carry it as it is and it never reads as a hand edit
(`has_human_prose`); the article writer's titles refuse "Looks". **Where a look goes** (`design_refs.subject_for`,
deterministic, no model): the page a door names (`entity` on `POST /design`, `subject` on `cicada_save_design`, the
explore ask's `subject`); else exactly one page whose trusted `website` source (the one its mark is drawn from) is the
look's site — two claimants attach nothing; else the saved link's own page for exactly that URL (`url_index`); else
nowhere — never a page invented. Moves: `PUT /design/{id}/entity` (`design_refs.attach`; an agent moves only its own),
a removal re-renders the page, and a page merge moves the loser's looks to the winner (`entity_merge` →
`design_refs.repoint`, in the merge's footprint). A look whose page went reads as unattached (`GET /design` serves
`entity` only for a page that is there). The person's own words on a look (`PATCH /design/{id}`, `design_refs.update_ref`): name, link and note, scrubbed; a
note written there is theirs (`note_by` dropped, under `## What I liked`); the record's body is rendered again and the
page's line follows the new name, committed together. A page edit inside `## Looks` is refused in words
(`page_edits.REBUILT_SECTIONS`, beside `## Related`), and a pinned correction never reaches into it. The section heading
is matched as a whole line (`## Looks and feel` is the person's own section). **The one-time move** for looks saved
before: `api/scripts/attach_looks.py --bank <path>` (dry run, counts), `--list` (the looks left unattached and why, plus
the moves — for the person's terminal only), `--apply` (`cicada` commits, `Looks attached to their pages: …`, refused
while Sleep runs or when git cannot list the dirty files); idempotent (`looks_attach`). It follows `list_hub_repair`'s
rules: a record, page or claims ledger dirty in git is skipped unless its only change from HEAD is this move's own (a
record's `entity:`, a page's `## Looks` section) — what an interrupted run leaves, adopted and committed by the next;
every file is re-read before it is written and dropped if it changed since the survey; commits come
`COMMIT_STEP` paths at a time (a page with the looks moving onto it in one step). A look whose page is gone and that no
rule places has its stale `entity:` cleared there (the board already reads it as unattached).

**Why a look works (G196, owner 2026-12-05, `design_reading`).** "Classify the mechanism behind a look, not its
aesthetic": the approach of a published talk on a taxonomy of visuals, taken without its category list. A look's
record gains `reading: {aim, moves: [{name, how}], why, says, basis: picture | words, by: sleep | <harness>, model,
at, of}`, rendered under `## Why it works` in its body (the record stays the truth; the body is its rendering). **Who
writes it:** Sleep's tail (`_look_read_safely`, after the recording notes, the same engine rules: the engine's main model,
a scheduled run on a plan only through ruling 4b's switch, a plan limit a pause, at most `look_read_per_run` looks
(6; 0 off), demo banks none, one commit `Look readings <day>`, trigger `sleep/look-read`, the model as author, a failed
commit putting every file back through `web_lookup.restore`); the person's click `POST /design/{id}/read` (the same read,
committed alone, `design/read`); or the agent that saved the look (`cicada_save_design(reading=…)`, REST `reading`),
stored as that agent's (`by`, `basis: picture`) and never read over by Sleep. **Pictures (ruling 68 (e) amended for
Looks, owner 2026-12-05):** the screenshot and a save's other pictures (`more_images`, at most 3 beside it, under
`assets/design/<id>.pic-<n>.<ext>`, committed and removed with the look) go to an engine that takes images (the Claude
plan through the CLI's stream-json input, a Claude key as image blocks, a key whose model takes images), at most
`MAX_PICTURES` = 4, each shrunk to 1,280 px JPEG by `image_decode.shrink_jpeg` (~1,400 input tokens each, ~6,000 a
look); `CICADA_LOOK_PICTURES=off`, or an engine that takes none, reads the look from its words alone (title, site, the
note and whose it is, the palette's words and roles, the computed type), `basis: words`, and the reply may say there is
not enough (nothing written, not asked again until the words change). **Once per version:** `of` hashes the pictures'
hashes, title, note and basis; a changed note is read again, a words reading is read once more from the pictures when
they can go, a failure at most 3 times (`$CICADA_HOME/look-reads/<bank>.json`, outside every bank). **Vocabulary:** no
list ships; each read is shown the move names already used (most used first) and reuses one when it is the same move;
`design_refs.technique_key` (lowercase, punctuation and a leading article dropped) is a move's identity. **Moves the looks
share** (`design_refs.sync_techniques`, rendered from the records alone, so always rebuildable): a move two or more looks
use is `design/techniques/<key>.md` (frontmatter `name`, `looks`; a body of each look linked with how it does it and why it
works there), removed when fewer than two remain; not an entity page and never read as a look (`list_refs` reads only
`design/*.md`). A file the person named (`named_by: person`, `aliases`) keeps its name, folds its aliases' moves into it
and stays while one look uses it (room for the save-reason work's renames; no door writes it yet); a move a person named
on a look keeps `by`, and reading keys this module does not know ride along. **His taste on a look (G191, owner
2026-12-05):** from the save sheet's ladder, written only by `design_refs.set_taste`: `stance: reject` (Not for me),
`felt` and `felt_like` (his feelings and references, his words, never pages) and `ingredients` (moves he named). His
ingredient is a move `by: person` (`design_refs.moves_of`): it counts toward the 2+ rule like a reading's, his name
stands over a reading's for the same key, and a reading's `how` fills in its line. A reject's look is listed in the
technique file under `## Against` (frontmatter `against`; `looks` stays the liked ones; the 2+ rule counts both).
**Looks from saves** (`save_looks`, at Sleep, no model, nothing fetched): a link saved with *The design*, a taste chip
or Not for me is offered once to `design_refs` as a look (`via: save`): the media page's stored preview (PNG or JPEG)
as its picture, his reason's words as its note, on the save's own page only. The offered saves are kept outside the
bank (`$CICADA_HOME/save-looks/<bank>.json`), so a removed look is never made again; a link that already has a look
gets his taste on it; at most 20 new a night. **A phone picture he tagged** (owner 2026-12-05 evening, an amendment to the Looks ruling) is offered too, and only after `picture_check` passes (no model; the words the phone read on the device, so a chat, an email, a number or a password-like word keeps it out): the look's picture is a copy, at most 1,280 px on its long side, re-encoded as a JPEG with no EXIF; the original stays outside every bank (`capture_files`). One kept out is written `out:<why>` in the same ledger and its card says so (`save_looks.status`; `look` on `post_card` and `GET /capture/mine/{id}`). **Projects:** `projects:` lists the project
pages a look was saved for (`design_refs.set_projects`; a project page that exists, never one made; an agent links only
its own look); each such page's `## Looks` section lists it (`refs_for` reads `entity` or `projects`), so a project's
Design section shows it; a read links a project the person's OWN note names by title or alias as whole words (no model).
Doors: `PATCH /design/{id}` `projects`, `POST /design` `projects`, `cicada_save_design(projects=…)`; a page merge
repoints it. **Search:** the reading's words join the word leg and the note vector (`design_refs.words`,
`describe_for_embedding`), filler words ("of", "that") no longer score, `GET /design/techniques` lists every move with
its looks, and the board's rows carry `reading` and `projects`.

**What is read locally, with no model:** the palette and its words, and the CSS tokens of the snippets (regular
expressions over the text as given; nothing is fetched or run). **The palette (looks v2, `design_palette`)** reads
pixels at ≤ 1600 px a side (256 averaged a 1 px rule into the ground), bins at 5 bits a channel, drops bins under
0.02 % (specks), merges greedily under an RGB distance of 28. The largest colour is the **ground**; every other is
ranked by **salience** = (0.65 · chroma + 0.35 · WCAG contrast against the ground, scaled to 0–1) × presence, where
presence saturates at 0.4 % of the picture — never by area, which turned one cobalt ink on off-white into "off-white
90 %, pale blue 4 %, grey 2 %". A colour under 1 % stays only if its salience is ≥ 0.12; a colour on the line between
a stronger one and the ground (an antialiased edge) is folded away under 1 % and is a `wash` above it. Each colour has
a role: `ground`, `accent` (chroma ≥ 0.3), `ink` (contrast ≥ 3 against the ground) or `wash`. Colours the page
declares — the computed colour roles and most-used colours, then the snippets' CSS colours — are merged: a pixel colour
within 40 of one is marked `declared`, one the pixels never show is added with `share: 0`. At most 8 colours,
deterministic.

**Computed tokens (`design_tokens`, shape `design-tokens-1`).** What a page renders is in its computed styles, not its
stylesheet text (Next.js `next/font` writes `__Newsreader_a1b2c3` for the family), and only a browser has them, so the
person's agent reads them (site-explore's `_DESIGN_JS`, one bounded script in the page; ruling 25) and Cicada keeps
them in `computed`: `type` by role — `body`, `heading`, `subheading`, `caption`, `link`, `drop_cap` — each `{family,
generic, stack, size, weight, line_height, letter_spacing, color}` (CSS px; `line_height` None for `normal`); `colors`
by role — `ground`, `ink`, `accent`, `wash`; `used`, the most-used colours (≤ 12). One module defines the shape, its
bounds (size 4–400 px, line height ≤ 800 px, letter spacing ±50 px, weight 1–1000, a family ≤ 80 characters, ≤ 16 KB
in all) and its tool schema (`JSON_SCHEMA`, which `cicada_save_design.tokens` and `cicada_record_capture.design` both
advertise); it accepts the browser's own words (`fontFamily`, `rgb(…)`, `"18px"`, `bold`, `normal`, `em`), strips a
`next/font` hash and its fallback face, folds `-apple-system` into `system-ui`, and drops transparent colours. A value
out of bounds is dropped with a problem line, never a failed save. `GET /design/{id}` serves `computed`, `typeRoles`
and `colourRoles` (the computed role, else the pixel palette's, each with its `source`); the board's `fonts` are the
computed families first, body first, then the snippets'.

**Type specimens (looks polish, owner 2026-10-15: "an Aa with the font and the name, or fonts if several").** The
specimen model (`design_tokens.specimens`) is one entry per distinct family the computed type names — `{family,
generic, roles: [{role, size, weight}]}`, role order (body first), families compared without case, at most six. The
app cannot set "Aa" in the page's real face (it loads nothing a page names from the web), so the capture draws it: the
script's `_SPECIMEN_JS` draws "Aa" at 80 px in each family's computed stack on a canvas it never adds to the page, with
the page's own loaded face (a face not loaded within 1.5 s is left out, never drawn in a fallback), and prints
`design.specimens: [{family, path}]`. `cicada_record_capture` and `cicada_save_design` read each (a file the agent
saved, by identity, stdio only; or base64) before the admission; `design_refs` keeps those whose family the computed
type names — each a PNG **with an alpha channel**, ≤ 400×120 px, ≤ 96 KB, at most six — at
`<bank>/assets/design/<id>.type-<n>.png`, listed in the frontmatter as `specimens: [{family, file, sha256, width,
height}]` (a file not at its own name is ignored), committed with the look and removed with it. `specimens` never count
against the tokens' 16 KB. `GET /design/{id}` serves `specimens` (each with `image: {url: /design/{id}/type/{n}?v=…}`
when drawn) and `GET /design/{id}/type/{n}` the PNG from the bank. Pixels come from
`image_decode`: macOS's `sips` in a child process over a temporary file the backend wrote itself (never a path a
request names), returning an uncompressed BMP parsed with numpy — no image library in the server; a decode failure
means no palette, never a failed save.

**The design index** (`design_index.py`) is derived and disposable, **a table of the one meaning index** (meaning
index 2, 2026-10-28): `look_vectors` in the bank's `vector_index.db` — git-ignored, skipped by a bank copy and an
export (`bank_registry.DERIVED_ARTIFACTS`), written only in one short transaction under the file's one write lock
after everything is embedded, never across an embed. The board's old file (`$CICADA_HOME/design-index/<bank-id>.sqlite`)
is folded in on first use — its rows with their stamps, so nothing re-embeds — and deleted (`design_index._migrate`).
**The shared file is never deleted by the board** (review of #516): reads open it with no lock (WAL readers never wait,
so the board answers while a text re-embed holds the write lock for minutes); only the one-time setup and migration
take the lock, and are skipped once `schema:looks` is set. **No board path ever waits for that lock** (follow-up to
#516): the setup and a refresh's write try it without waiting, and when a text sync holds it, a search answers from what
is stored and the next refresh writes the new rows. A lock past the wait (`OperationalError`) is busy —
`BoardIndexUnavailable`, and the board answers by words; real damage drops and recreates `look_vectors` alone, and a
file SQLite can't open is left as it is. Audit: no other code unlinks `vector_index.db` (`search_index` discards only
its own `search_index.db`, and only on a non-operational error).
One row per reference and kind (`image`: the screenshot's EmbeddingGemma 2
vector; `note`: the note plus the look's words, same model's text encoder), each stamped with the model and the hash
of what was embedded. **An image row's stamp also carries the preprocessing's fingerprint** (vision item 3,
2026-10-28, `vision_embedder.fingerprint`): one built-in reference picture is decoded through the real decoder
(`image_decode`, macOS's `sips`, whose resampling can change with an OS update) at its planned size and cut into the
vision feed; the feed's bytes and the recipe's constants are hashed (12 hex, measured once per process, 29 ms). A row is
current only while model AND fingerprint match (`<model>#pre-<fp>`), so a changed recipe or decoder re-embeds every
picture once and nothing else ever does; a row stored before the stamp (the bare model id) stays current while the
pipeline measures `LEGACY_FINGERPRINT` (pinned 2026-10-28 on this pipeline), so adding the stamp re-embedded nothing.
`test_vision_fingerprint.py` pins the recipe with a fixed decoder and, where `sips` exists, the live decoder against the
legacy pin. A damaged file is rebuilt. Search fuses up to three legs by reciprocal rank (k = 60): words
(whole word 2, prefix 1, the exact phrase +3 — DigUp's exact-word boost, credited), the query against the screenshots
(one shared text–image space) and against the notes; or an example picture against the screenshots. A meaning leg keeps only
hits within 80 % of its best cosine (a relative floor: the text–image and text–text bands differ by model), and a text
query's results are tiered — what the words found first, then what only meaning found — so a word search never returns
the whole board. Without the image
encoder the picture leg is absent (`missing: image_model`); without EmbeddingGemma 2, words only. It embeds on a search
(at most 64 pictures a call) and in the background after a save — never by Sleep, and never while a Sleep run is going
(a search then answers from the vectors already stored). The query is never logged or stored.

### Site captures — exploring saved sites (G166, owner 2026-10-14, D1 (b))

An agent the person asked explores their saved sites (`mcp.md`, *Exploring saved sites*) and records what it saw. One
writer, `api/services/site_captures.py`, turns each visit into memory; every door (the MCP tool, the demo) goes through it.

| What | Where | Why |
|---|---|---|
| The capture record: frontmatter (dates, outcome, title, outline, components, fonts, tokens, JSON-LD fields, palette, hashes, change block, `signed_in`) and a short body | `<bank>/captures/<media-entity-id>/<YYYYMMDDTHHMMSSZ>-<tok6>.md`, committed as the agent's harness | Memory: dated, 2–6 KB, legible to an agent, portable |
| One thumbnail per capture that **changed the look** (JPEG, at most 640×400) | `<bank>/assets/captures/<sha256[:16]>.jpg`, content-addressed | "How it looked then" survives a handed-over bank, at ~40 KB a changed look |
| Full-resolution images (viewport 2×, full page, mobile, dark) | `$CICADA_HOME/captures/<bank>/<sha256>.<jpg|png>`, outside every bank and git repo, never evicted | Size: ~1 GB a first pass of 1,000 sites would bloat git forever (D1) |
| The page's visible text (≤ 1,500 words, scrubbed) | `$CICADA_HOME/captures/<bank>/text/<sha256>.txt` | Change detection and recon, and no copy of someone else's page in git |
| The queue | `$CICADA_HOME/explore_queue/<bank>.json` (`explore_queue`) | An intent, not a memory (keys only, no URL) |
| **The site map** (slice 2): every page found or opened on a site, its kind, first and last seen, capture ids; robots.txt as last read; one line per visit | `<bank>/captures/_sites/<site>.md`, one writer (`site_map`), committed with the capture it came from | Memory: what existed on a site on a day cannot be fetched again, and the capture ids it names are bank paths — outside the bank it would point at nothing once handed over |

- **Append-only.** A re-visit writes a new file and never edits one (`markdown_parser.write_new`, exclusive create). The
  record id is the capture's instant plus the lease token's first six hex digits, so a retry finds its own record and
  writes nothing (`duplicate`). "Changed since" is a comparison between dated records.
- **Every date.** `captured_at` (the agent's clock, kept only inside its lease window, else the server's clock and
  `captured_at_flagged: true`), `recorded_at` (the server's), `saved_at` (the bookmark's own instant from G191's
  `added_at`, else the save day), `why_at` (when the person said why, G191) and `last_modified` (only when the page gave
  one that is not "now").
- **Settled before the shot (looks polish, 2026-10-15).** The capture script (v4) waits, before the first screenshot of
  each page, for its web fonts, the first viewport's images (complete or failed), no layout change for 500 ms, and the
  viewport's finite animations and transitions; an infinite animation, or motion no animation names (two tiny frames of
  the viewport differ, so a script-driven intro), gets a 2.5 s grace from the load; all of it inside a hard cap of 9 s,
  after which it captures anyway. The record keeps `settle: {ms, timed_out, waiting_on?, motion?, unread?}` — ids and
  enums only (`site_captures.settle_note`; `waiting_on` ⊂ fonts, images, layout, animations, motion; `motion` looping
  or moving) — on the record and on each further page, and `cicada_record_capture`'s reply says when a shot was taken
  before the page settled.
- **Computed by Cicada, never the agent's word.** The palette and its look words (`design_palette`, as for Looks), a
  64-bit dHash of the viewport (9×8 grayscale through `image_decode`'s `sips` child process), and sha256 of the
  normalized text and outline (whitespace folded, digits masked, so a footer year is not a change). The change block:
  `look` is `same` (Hamming ≤ 5), `small` or `new` (≥ 12); `words` is `same` or `changed(<outline Jaccard distance>)`;
  `moved` when the final site differs from the saved one.
- **The thumbnail.** Made by Cicada from the viewport (`sips -z`, quality 80, fit inside 640×400, never enlarged); the
  agent's own `thumb` is used only when `sips` is missing and it already fits. An unchanged look (`same`, or outcome
  `unchanged`) points at the previous thumbnail (`thumb.reused`) and adds no bytes. A page that showed the person's own
  account (`account_visible`) keeps even its thumbnail outside the bank: the scrub cannot clean pixels.
- **Signed in or not (D2 amended).** Every record carries `context: signed_in|isolated` and `signed_in`, shown on every
  surface ("taken in your signed-in browser").
- **Outcomes.** `captured`, `unchanged`, `moved`, and the dead ones — `not_found`, `gone`, `parked` — recorded with no
  images. A wall (`needs_login`, `blocked`) is **never** a capture: no screenshot of it is kept; the queue pauses the site.
- **Reading them.** `GET /explore/captures/{entity_id}` (newest first, the wire `site_captures.wire`), `…/{id}/thumb`
  (from the bank only, `assets/captures/<16 hex>.jpg`), `…/{id}/image/{kind}` (from the outside store, by the hash the
  record names; 404 "not on this Mac" when absent, and the wire says `onThisMac: false`). The `captures` sync component is
  a two-level stat walk of `captures/`. Export of the outside store with the bank is slice 3.
- **Never an entity page.** Exploring creates no page; a capture names its saved-link page (`entity`) and Stage 1 never
  reads `captures/`. Sleep's recon over the captured outline (G102) is still open.
- **Further pages (slice 2, owner 2026-10-14 evening).** A visit the person's reason makes deeper (`explore_plan`,
  `mcp.md`) keeps the further pages it opened in the same record, `pages: [{url, kind, title, loaded_at, outcome,
  chosen_by, outline, fonts, components, dhash, palette, look, change, thumb, images}]` — at most five, each with its
  own images outside the bank and a ≤ 640×400 thumbnail in it only when its look changed since the site map's last
  picture of that URL. A page behind a wall keeps its outcome and no picture. A technique's `section: {heading,
  excerpt ≤ 240 characters, text_sha256}` keeps the section's text outside the bank. `plan: {depth, max_pages, kinds,
  because, auto_look}` says why the visit went that deep; `robots: {status, sha256}` what robots.txt said.
- **The site map (slice 2).** `site_map.py` is its one reader and writer. Frontmatter `{shape: sitemap-1, site,
  first_seen, last_seen, robots, unlisted?, pages: [{url, kind, title|label, first_seen, last_seen, last_visited?,
  captures?, outcome?, robots?, dhash?, thumb?}], visits: [{at, capture, entity, pages, found, depth}]}` and a body
  with a table of pages and a list of visits. `site` is `reading_hosts.site_of` (every saved page of a site shares a
  map); URLs keep no query or fragment; sign-in, account and cart pages are never listed. **Append-only:** a visit adds
  pages and a visit line, never removes a page, never moves a `first_seen`, only moves `last_seen` forward; a page a
  later visit no longer finds keeps its row. **Bounded (review B1):** at most 300 pages are listed (`unlisted` counts
  the rest), the newest 50 visit lines (older ones roll into `earlier_visits: {count, first_at, last_at}`), and each
  page's newest 12 capture ids (`earlier_captures` counts the rest; every capture record stays). A site with 2,000
  visits stays under ~120 KB, and `cicada_site_map` lists at most 80 pages. A page found
  walled is never planned again. `_sites` starts with an underscore, so it can never be a page's capture folder
  (`explored_entities` skips it). Read with `cicada_site_map` (stdio) and `GET /explore/sites[/{site}]`; the
  `captures` sync component's stat walk covers it.
- **Looks from exploring (G196, slice 2).** When the plan's reason is the design, `cicada_record_capture` keeps the
  visit's best pictures as Looks through `design_refs.add_ref` (`via: explore`, tags `explored` and the page kind, the
  person's own words about the save as the note, `explored: {site, captured_at, capture, entity, page_kind, page_url}`
  as provenance, the capture's instant as `captured`): the saved page first, then each page whose look is new, never
  two within a dHash distance of 5, at most three a visit, never a page that showed the person's account. A Look keeps
  its full viewport in the bank (G196's rule), committed with the capture. Looks v2: each keeps the page's computed
  tokens (`design` from the capture script, per page) as `computed`, merged into its palette, and (looks polish) its
  page's type specimens (`design.specimens`).
- **"Save its look" (looks v2, 2026-10-15).** One ask on one saved link: `explore_queue.ask(…, asked="look")` queues it
  with `asked: look` on the row — joining the active run when one is going (never replacing it, unlike `start`), else a
  batch of its own; a person's ask lifts a pause, an agent's does not. The plan (`explore_plan.for_site(…, asked)`, at
  claim and again at record from the same row) adds the design reason (`because: {from: ask, signal: look}`) and
  `save_look`, so the landing picture becomes a Look even when the capture says the look is the same as last time.
  Doors: the person's click (`POST /explore/look`) and a trusted agent they asked (`cicada_explore_start(look=[…])`).
