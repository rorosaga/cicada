# The MCP surface

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

The interface between any LLM and the memory system. On `initialize` the server returns the G75
handshake as `instructions`. A client that cuts them gets the contract there in a short form (`handshake.for_initialize`, G149 R-H8): Claude Code keeps 4,096 characters (2,048 before v2.1.296; its MCP docs), and the full contract alone is ~4,500, so item 7 was cut and nothing after it reached an agent; with the short form the owner's whole primer is ~3,970 characters and the contract ends before 2,048. Every rule stays, the tools by name, their details in each tool's own description. `cicada_handshake`, the SessionStart note, the skill and every other client keep the full text (Codex passes `instructions` verbatim as its namespace description; Claude Desktop documents no cut). On query: check `memory/inbox/` for an open question about what the query is about
(the ask gate below) → search the vector index → search the markdown graph → follow wikilinks for relational depth → progressive
disclosure (cluster pages → entity pages → episodic sources).
Recall prose summaries, including related-page blurbs, strip closed claims fences
before truncation; `cicada_recall_detail` returns the complete page for structured reads — the file, then, when
its older claims live in its ledger (`claims_ledger`, `storage.md`), a `## Claims ledger` block with those lines. A
page over the caller's budget answers first with its prose (`_page_digest`, owner page 2026-10-14): a header (name,
type, status, aliases, how many conversations, related pages and claims it rests on), then the body from Summary
on, in page order, without the frontmatter lists or the claims — on the owner's page three quarters of the old first
part was `related:` and `source_episodes:` — and a footer naming the call that reads the whole page from line 1 (and
where the prose shown stops). Read with `start`, a page over the
caller's budget (`RECALL_DETAIL_BUDGET` 60,000 characters; `REMOTE_DETAIL_BUDGET` 20,000 on the remote connector,
under its 24,000-character result cap) comes in consecutive line ranges: each part is whole lines and ends with
one line naming its range and the exact next call (`start=<line>`), so every byte — claim ids, evidence, old
history — stays reachable through the tool under the default scopes (a 3,500-claim page was 3.1 M characters,
past any client's limit; eliding its fence instead lost the ids an agent needs to withdraw its own claim, review
round 1). `cicada get --start N` is the same; `--from`/`--count`/`--line-numbers` slice the whole page.

**Recall's size (2026-10-22).** A `cicada_recall` reply stays under `RECALL_BUDGET` (40,000 characters, about
10,000 tokens, well under Claude Code's default 25,000-token MCP cap; `REMOTE_RECALL_BUDGET` 20,000 on the remote
connector) whatever the bank holds — a recall that named the owner's page was 221,719 characters and reached the agent
only as an error. Each hit's `Related:` line shows at most `RECALL_RELATED_SHOWN` (12) names, those this recall also
returned first, then `… and N more — <page read, start=1> lists them all`; `summarize_for_recall` keeps Summary and Key
Facts first but cuts them at whole lines within the hit's budget (Key Facts keep at least a third), ending a cut list
with `- … and N more on the full page`; a hit's body is backstopped at 6,000 characters; the inbox block shows at most
5 questions, the cold-start hub list 8,000 characters. A reply still over the budget leaves out its lowest-ranked page
blocks first (never the top one) and says which in one line (`_fit_recall`); under the budget it is unchanged byte
for byte. Headings and line shapes are the same; only lengths change.

**Lean reads (2026-10-27, G140/G148/G149).** A real session (values redacted) spent ~6.3k tokens over 5 calls and still
grepped transcripts: one recall was 14,400 characters — 7 pages, 5 off-topic, the relevant page saying its facts three
times — and Ask said "the assistant" where the episode recorded a Claude Code session. Now:
- **A relevance floor** (`_above_floor`). A fused page is shown only when some leg ranks it among its first
  `RECALL_LEG_KEEP` (3) and close to that leg's best: within `RECALL_VECTOR_GAP` (0.05) of the best cosine, at least
  `RECALL_WORD_SHARE` (half) of the best word score, or simply ranked there (the claim leg). At most
  `RECALL_PAGES_SHOWN` (5), never fewer than the fused top one. A page whose name or alias is the query, or appears
  in it as a whole phrase (`_named_hits`, folded, three letters or more), is always shown, past the cap if it must. The hints block's `suggested_entities`, "Changed
  recently" and the provisional block follow the pages shown.
- **A body budget.** The best page's body gets `RECALL_TOP_BODY` (1,800 characters), every other `RECALL_OTHER_BODY`
  (700) — skills and deadlines too. `summarize_for_recall(collapse=True)` folds a Key Facts, History or Open
  Questions bullet that only repeats what is already shown (`entity_body.collapse_repeats`, over an index of the text already shown, so its cost grows with the page and not with its square: every anchor — a number, a
  date, a link, a wikilink, a capitalised name — already shown as a whole token, never inside a longer one: `40` is
  not shown by `400`, nor `5` by `2025` — and 80% of its subject words), saying how many in one line. A bullet carrying anything new is kept; the page is never edited.
- **The facts the question is about (G274, 2026-12-10).** When a page's Key Facts don't fit that budget, the block quotes the
  ones nearest the question (`mcp_tools.pick_lines`: its words weighted by rarity on the page, rank-fused, on the best page,
  with nearness by the on-device search model), in page order, at the same size. Until then it quoted the page's first ones:
  on LoCoMo's slept banks 12 questions needed 32 facts, the pages held 31 and the block showed 10. A query that is only the
  page's name keeps page order, and without an index the words alone choose. **Every bullet is ranked (G288, 2026-12-21):**
  only the first 400 were, so on a page of 1,000 facts the one said lately could not be quoted. The search model still reads a
  bounded number (`PICK_NEAR`, 120: the best word matches, then the newest), equal bullets go newest first, the room left goes
  to the newest, and a bullet is a repeat only of the Summary or a bullet already chosen: judged against the whole page, a new
  fact made of old words was folded away. A question that reaches no bullet reads the page as before.
- **The extras earn their place.** "Related (one hop out)" only when a single page passed the floor (160 characters a
  head); excerpts one passage per conversation, a passage that is mostly a link skipped, each naming who the person
  was talking to (`episode_actor`), and one line naming the read (`cicada_sources`, only for a caller holding it).
- **Pictures that match (vision item 3, 2026-10-28).** On a local door (stdio, the CLI, a per-device client) recall
  adds at most `RECALL_PICTURES_SHOWN` (3) pictures from the one meaning index (`image_index`, `storage.md` "Pictures
  in the meaning index"), each as its title, where it came from (a look you saved, a screenshot of the saved site, the
  saved link's own picture, the video's still, or the still of a video watched on a day with that day's episode id),
  the API path that serves it, and its page with the call that reads it. Only pictures whose lift clears
  `image_index.LIFT_MIN`, so most recalls carry none. It embeds only the query's words with the table's text model —
  the vector the entity leg already made — and never the image encoder. **The remote connector never sees it:** no
  G135 scope covers pictures (`sources` covers the person's verbatim words), so `ctx.is_remote` skips the section
  (decided 2026-10-28: no picture hits on remote doors). A frame of a video the person added names its time.
- **From recordings and videos you added (meaning index 2, 2026-10-28).** On the same local doors only, at most
  `RECALL_FILE_LINES` (3) passages of the words of a recording or video the person added (`media_files`), each its
  file's name, kind, where in it ("at 12:34") and a short excerpt, under a header that says they are **the
  recording's words, not the person's**. Hits only (G195: the whole file only on the person's ask); a passage shows only
  above `media_files.TEXT_LIFT_MIN`. The remote connector never sees it (G195: "the remote connector never sees file
  search").
- **Measured** on a 7,962-page bank copy with its own search model, 25 questions (people, events, projects, "who did
  X", "did I send Y"): 457,788 → 150,672 characters in all (median 18,713 → 6,038, largest 22,453 → 8,625), the answer-bearing fact in 23
  of 25 replies before and after. The two misses are the same before and after: both facts sit only on the 482 KB
  owner page, one without its event's name (a Sleep write, not a read).

**What Cicada decided, and why (G118 slice 4, 2026-12-07).** `cicada_sources(<page>)` ends, when Sleep decided anything on that page on its own, with "What Cicada decided (its own reasoning, not the person's words)": one line per closed belief, archive, join or fold, newest first (at most 20) — what, when, the deciding model's or rule's line, and the model id (`decision_why`, `storage.md`). Nothing is added when there is none, so the golden replies are unchanged.

**Every episode id reads (2026-10-27).** `cicada_sources(entity_id)` takes an episode id Cicada printed (`ep_<day>_<n>`
from Ask, recall's excerpts, a page) and returns that conversation: a header (id, the day it was said in this machine's zone as its turns are dated, title), `With: <actor>`, a
removed-from-source or not-yet-read note when true, then its words as stored — scrubbed at capture, the dropped-middle
marker labelled (gate B2). **Ruling 80 (the words, `saved_words`):** a save in the older pile answers one line with its title
and link, says it is not read yet and when (about `SAVES_PER_DAY` a night, newest first, one first when the person talks
about it); a saved-list post in the pile says the same without its title; a save waiting for tonight or holding nothing to
read is read whole like any episode, with one header line saying what happens to it. A watched day, a month's summary, a trace
day, a reading or listening day, and a record another service keeps (`history_index.kind`) answer one line saying what it is
and "kept, never read: the person did not save it", never its text. The door is `cicada_sources` and not a new tool: it is the `sources` scope's own tool, so a
remote connection reads a conversation only with that scope, at R-R28's 1,000 characters, and every door fences it as
a read; no schema, CLI row or `/v1` operation changed (a page id still reads as before, and a page that happens to be
named like an episode id still wins). A stdio read returns up to `EPISODE_READ_MAX` (12,000 characters) and names
`cicada_continue(session=<id>)` for the rest — only where that stdio-only tool is held.

**Search the conversations, read a window of turns (G257, 2026-12-04).** Recall and Ask hand an agent one prompt
Cicada assembled; when the answer sits in a conversation that prompt did not quote, the agent can now look again.
`cicada_search_conversations(query, since?, until?, source?, speaker?, limit)` (`conversation_search.search`) returns
ranked hits, each **a turn**: its conversation's `id`, its `turn` number (from 1, the dropped-middle marker no turn),
the `date` it was said (locally, ruling 34), the `source` (the episode's `source`, else `harness`, else `origin`), the
`speaker` (`person` for the person's own turn, `agent` for an assistant's, `other` for anyone or anything else, read
from the turn's role as Ask and the claim spans read it: a relayed or agent-saved episode's turns are `agent`; as a
filter, a chat role such as `user` or `assistant` is read as the kind it means, and a name is not used, with a note
saying so, rather than refusing the search: `conversation_search.speaker_filter`) and
about 200 characters around the match. Two legs, rank-fused as recall fuses them: the word index's passages (bm25 over
the query's subject words, any of them may match, the rarer weigh more) and the vector index's episode chunks (each
located exactly in its stored body); a passage or chunk spanning several turns yields the turns holding the most
query-word weight first (a word weighs by its rarity among the turns the legs found, IDF), so one long conversation
gives several hits. **The hits stay in fused order to the end.** #1366's
tail (the second half going first to conversations not yet shown) came out on 2026-12-12 (G274): on Ask's own
searches it showed every marked turn on fewer LongMemEval-S questions (8 lost, 1 gained), LoCoMo was even, and over
3 rounds of both sets without it right answers were +0.1 per 100 (95% [-1.5, +1.8]) for 5% fewer tokens per right
answer. `limit` defaults to 10, at most 50 (20 on a remote connection); a
filter widens the pool each leg reads (80 → 300). Lines are `- <id> · turn <n> · <date> · <source> ·
<speaker>: <text>`, fenced as stored words; the same hits ride `data.hits` for the command line
(`cicada conversation search`). No model, no write, the query never logged, no SQL exposed.
`cicada_sources(entity_id, from_turn?, to_turn?)` reads turns `from_turn`..`to_turn` of an episode, numbered as the
search numbers them: one end alone reads 10, at most 50 a read, cut at a turn under `EPISODE_READ_MAX` (remote:
R-R28's 1,000 characters), each `[n] <speaker> · <day>: <words>`, then Cicada's own pointer to the next turn. Without
the two arguments the reply is byte for byte what it was; with them on a page id the call is refused (`invalid_arguments`).
**What neither shows** (`conversation_search.excluded`, one predicate for both): a retired locked note (G234), a deleted
conversation (rulings 97, 98: "was deleted by the person"), an index-only record (`history_index.kind`: a watched day,
a month's summary, a trace, reading or listening day, a save in the pile, another service's record — these keep their
one-line answer from the whole read), a feed item, any save (ruling 80: a save's words are its author's; recall has its
own saved block) and a book scan. A turn a tombstone masked is only the mark and is never a hit. **As stored (ruling
60):** a value G235 holds back from engines is read like recall reads it; Remove takes it out of the body and both
indexes. **Remote:** both tools sit under the `sources` scope (the person's verbatim words). The remote contract names the
search where the connection holds it (R12: `query` is a schema property); the stdio primer does not, because the line
left the state block too little of the 1,800 tokens (`test_agent_methods`): the tool's description and the skill's
step 5 teach it there.
Tests: `test_search_conversations.py` (each exclusion on both legs, the window's numbering and limits, every door).

**Who was on the other side (2026-10-27).** `episode_actor.actor(fm)` names it from the episode's own fields, never
guessed: `a Claude Code session (id <session>, resumable, model <m>)` (resumable for Claude Code and Codex), `an
agent's saved note from a … session`, `Claude, relayed through the remote connector` (ruling 32), `Claude Desktop, relayed by its model` (ruling 57), `<name> (an AI
agent), over Messages` or `<name>, over Messages` (the episode's `correspondent`), `ChatGPT, from the person's
exported conversations`; `None` — and no label — for the person's own capture. Ask's prompt labels an agent's turn
`a Claude Code session — the assistant, not the person` (no id; a caller without the person's verbatim words — a remote
connection without `sources` — gets the agent named and no session id in Ask's reply, since an id resumes the
conversation's words; a record that names nobody keeps the old words, so a
benchmark conversation's prompt is byte for byte what it was). Ask's reply adds `· with <actor>` to each "From
conversations no page cites" line, a **Who spoke in the cited conversations** block (at most 4, agents before an
export's app) and the `cicada_sources` read line.

**Factual questions go to Ask (contract 22, remote 15).** Item 1 now reads "A factual question: `cicada_ask`, no recall
first" and names `cicada_sources(entity_id)` for an `ep_…` conversation; the remote contract
says the same, each tool only where the connection holds it (R12). The empty-state primer is ~1,381 proxy tokens (was
~1,368), inside the 1,800 budget.

**The turn that says it comes first (G207, 2026-11-06).** A conversation's passage is rarely the line that answers, and
before Sleep there is no page to fall back on. Recall's excerpts now lead with up to 4 turns from Ask's own search leg
(`_turn_excerpts` → `ask_sources.search` and `gather_search`, read from up to 6 conversations, 400 characters each, nothing
read past the clip, index-only records skipped by Ask's own check), then the fused passages below, still one per
conversation. A passage stays even when a turn of its conversation was quoted: dropping it took preference questions from 4
of 8 to 1 of 8. Measured with no model, nothing slept: LongMemEval_S questions with an answer turn in recall 45 → 74 of 88,
answer turns 67 → 116 of 188. The cost is size, against the lean read of 2026-10-27: LongMemEval_S p50 1,054 → 2,785
characters, p50 21 → 54 ms.

**Recall stays lean (ROR-133, 2026-11-06).** The 4 turns take the person's first and an agent's only in what is left, by a turn's role and
so in any language; a passage repeating a quoted turn is dropped; a turn says "the person" or "an agent". LongMemEval_S 100, nothing slept,
an agent holding only recall's words, haiku, one run each: right 47 → 56 (10 gained, 2 lost, p = .04), tokens per right answer 9,220 → 7,421,
characters p50 2,777 → 2,211.

**A thing said once is found by the words that were said (owner 2026-11-24).** The owner, asked whether Sleep may stop
asking a person known only by a description their name until they come up again: "if i ask claude about 'the Portuguese guitar teacher'
it should be able to find the mention easily, as claude code memory does, even if it was mentioned once". Measured
(`benchmarks/consolidation/findability.py`, 11 invented stories, 4 not in English, a person or a thing said once; a
real Sleep on the plan; then 150 conversations of noise and 12 decoys Sleep had not read; `cicada_recall` and `cicada_ask`
over the real stdio server, each asked three ways: the person's own words, a rewording and a partial): found 63 of 66
before, 64 of 66 after (the two left are one saved link that holds only its title, asked in other words), in every state a once-said mention is in after Sleep: a page titled by the description, a line held
with no page, a conversation Sleep has not read, a quiet saved page. Without the question the mention is as findable as
with it. One defect, now fixed: recall's lead turns (`_turn_excerpts`) were the OLDEST four of the best eight turns Ask's
search leg gathered, so a conversation the words found was lost to four older ones that shared a word or that the meaning leg added
(a single word asked of 160 conversations; the conversation was found by the word leg and dropped at the cut). They are now the best four,
the person's first, shown oldest first. On LoCoMo (2 conversations, 231 questions, no model, nothing slept): recall hands
over an answer turn for 112 → 138 questions and 118 → 148 answer turns, p50 characters 2,229 → 2,131; Ask, the hook and pending are
byte for byte as before (206 of 231). Still missed: a rewording that shares no word with a title-only saved page ("that guide I
saved about the seashore" for "The Tide Pool Handbook"): the page holds only its title, so no leg has anything to match.

**What a reply costs (ROR-100 slice 1, 2026-11-08; `benchmarks/perf/reply_tokens.py`, no model call).** Measured on a
read-only clone of a 9,000-page bank, 40 prompts, tokens by cl100k_base: the SessionStart note 1,816 (the contract is
982 of it), the UserPromptSubmit injection median 88 / p90 163, `cicada_recall` median 2,024 / p90 2,836,
`cicada_recall_detail` 273 / 820, `cicada_check_nudges(mode="ask")` 33, `cicada_timeline` ~1,100, and the prompt Ask hands
its own model 8,875 (the engine's cost, not the agent's). In a recall, conversation excerpts are about a third of the
tokens, page heads, summaries and key facts another 45%. Cut, with every date and provenance kept: an excerpt's
conversation label (id, who was on the other side, "not yet read") is given on a conversation's first line only; a saved
link's address is shown without its share tracking (`saved_lookup.shown_url`, display only); the hints fence is
compact. Recall median 2,024 → 1,930 (−4.6%), p90 2,836 → 2,771.

**A save pops when it is relevant (G246, owner 2026-11-25).** A saved item is a `media` page, but recall's word leg wants
every word of the query in the page, so a natural question reached it only through the trailing "Saved links on this"
section, after five pages. `saved_lookup.find` now marks a hit `strong` when the message is about it, not about
something near it: two of its rare words (or all of a one-word title) cover 0.6 of the message's rare weight and half
of the title's own subject words — the unasked note's strictness, said once for every door. Recall fuses the strong
saved pages (at most 3) as a fourth leg beside the vector, word and claim legs (reciprocal rank, the same floor and cap
of five), so a strong title match ranks among the pages and a page two legs agree on still beats it; a weak overlap (one
word, or two of a long title) never joins and stays in the trailing section, as before. A saved page shown as a page is
not listed again under "Saved links". Ask places strong saved lines right after the best page, ahead of the other pages
and of the conversations' words (weak ones stay last); the hook's note puts them ahead of a topic note's claim lines
and after a page the message names. Headings, the hints block and the tool descriptions are unchanged. Measured with
`benchmarks/consolidation/saves_battery.py ranks` (fake hash embedder): recall max rank 3 → 1, Ask median 7 → 2.

**Before Sleep (G207, 2026-10-22).** Recall's "Related conversation excerpts" (under the `sources` scope, R-R22)
rank-fuse two legs, keeping 3: the vector leg (`_vector_search_episodes`), which step 0 fills right after capture
(`capture-and-sleep.md`, "After capture"), and a word leg over the FTS passages (`_lexical_search_episodes`:
`search_service.search(kinds=("episode",), vectors=False)`, bm25, ~400 characters of the stored body around the
matched line, the dropped-middle marker blanked). That read asks every word of the query to match, so a question in
plain words missed a conversation that never says "what" or "decide"; since 2026-10-29, when it finds fewer than 3,
a second read fills in (`_rare_word_episodes` → `ask_sources.rare_word_conversations`): the query's subject words
weighed by rarity over the passages (a word in more than 5% of them, never fewer than 20, drops out), a passage
counting only when it holds every remaining word up to three of them — in one passage, never a long export that says
each somewhere — index-only records never. Measured on a read-only copy of the owner's bank with a placeholder
conversation captured into the copy: the first recall hit came 1.2–1.3 s after capture (the index's 1 s freshness
window; the brief's "next Sleep" was already gone since #423), and 4 of 5 phrasings found it against 2 of 5 before
(the miss says "percentage" where the conversation said "percent"); the read costs p50 27 ms / p95 36 ms on 65k
passages. An excerpt from a conversation still `processed: false` reads
`- [<episode>] (<day>, not yet read by Sleep) …`; a read one is unchanged. When a quick read ran, a block **"Not yet
read by Sleep (provisional …)"** follows the page summaries. It holds up to 12 provisional claim lines
(`- [[Page]] <claim text> — \`<claim id>\`, from <episode>`): the top hits' pages first, then claims sharing a word
with the query. Then one line names up to 5 held names that match a query word. It is shown only while the episode
is unread, it is an ordinary block under `_fit_recall`'s budget, and it is Cicada's reading, not the person's
verbatim words, so it follows the claim leg's scope.

**Looking into what Sleep has not read (ROR-29, G207, 2026-11-05; owner: "being able for agents to look into stuff that
hasn't been consolidated is a big priority", about 198 waiting).** Retrieval, not belief: nothing below writes a page,
a claim or a question. (1) *Ask reads enough.* The search leg's OTHER CONVERSATIONS used to clip every turn to 600
characters, so a note's list was cut mid-way and the model called it truncated. A turn of a conversation still
`processed: false` is now read past that (`ask_sources._read_more`): whole when it is at most 2,400 characters, else up
to 3 non-overlapping 500-character windows around the question's words (`…` where text was left out), drawing on one
budget of **4,000 characters (about 1,000 tokens) per question**, on top of the leg's 3,000; the line is labelled "not yet
read by Sleep" and Ask's rule 12 says a read-whole line is whole and that an answer resting on one is unconfirmed by
Sleep. A turn of a conversation Sleep has read is clipped as before. An index-only record (a save in the older pile, a
feed item, a watched day, a list save), and a retired locked note, are skipped by `_scored_turns` before any text
is taken (ruling 62, G234; tests `test_ask_unread`), so nothing new reaches a model for them; the leg runs only with
`source_words`, so a connector without `sources` gets nothing new. Ask's engine, `resolve_llm_fn` and G235's hold are
unchanged. (2) *Citations are what the answer rests on.* The model's `used_entities` is used as given, **an empty list
included** (before, empty fell back to every retrieved page: an answer from an unread conversation listed 14 unrelated
pages); with no list returned, the pages whose title or alias the answer itself says (`_named_in`), else none. The
degraded replies ("could not synthesize", no engine) still name the retrieved pages as "Relevant pages", which is what
they are. (3) *`cicada_pending(query)`.* An optional topic: the same two legs recall's conversation excerpts use
(`mcp_tools.unread_matches`: the vector leg and the word leg, rank-fused), a pool of four times `limit` (at least 40),
kept to the ones still `processed: false` and not a bare save, best match first; with no query the list now leads with
the **newest**. Still stdio and the tool door only; the query is never logged. (4) *The primer* says in item 1 that
unread material is searched too and marked, that `cicada_pending(query)` lists what waits on a topic, and that an answer
resting on it is unconfirmed by Sleep (+~31 proxy tokens: 1,456 empty-state, 1,704 with every bridge and method line,
inside 1,800); item 5's "personal facts are authoritative" is untouched. Measured on a synthetic bank of 1,500
conversations (188 unread; the word leg only, no search model on the scratch machine): `unread_matches` p50 5 ms / p95
16 ms, the whole `cicada_pending(query)` p50 4.7 / p95 23 ms, the no-query newest-first list of 50 p50 28 / p95 31 ms; Ask's
search leg with the deeper read p50 3.4 / p95 4.8 ms.

**Merge, split, undo — in the conversation (G227 follow-up; owner 2026-10-29: "the separation of entities should mainly
happen by talking to an agent"; `page_join`, `storage.md`).** The agent is the primary door. When the person says "that's
two different things": `cicada_split_page(page, preview=true)` lists the page's numbered sentences and beliefs; the agent
picks those about the other thing and calls `preview=true` again with them — a plain-text proposal ("Proposal (nothing
changed yet): 3 of 5 sentences … move to a new page also called …; links that would follow …") it shows the person;
only on their yes does it call without `preview`, their own words as `reason` (the commit's `Reason:`). "Those are the
same": `cicada_merge_pages(page, into, reason)` after asking (for a name merged there before, a listed harness's call
keeps only the person's yes, `page_join.keep`, G274). "Undo that split": `cicada_undo_join(page, reason?)` takes
back the newest merge or split on the page still in place (`page_join.latest`; a merged-away id resolves). The
handshake's item 4 and the skill's *Fixing what memory says* name all three and when to offer them (contract 23). The
trust list is G198's (`page_editors`): a listed harness applies at once under its own `Cicada-Author`; any other — a
remote app (`/v1` `page_merge`/`page_split`/`page_undo`, `record` scope) always — files a `page_edit` proposal with a
`join` payload (`op` merge, split or undo) the person applies or leaves with one tap. **Scopes fail closed (R-R3, #552 review):** a preview answers with a page's prose, beliefs, sources, conversations and linking pages, so on a remote call it needs what `cicada_recall_detail` needs (`read`); a `record`-only token gets a refusal naming the scope and nothing of any page, and its merge, split and undo replies carry ids only. `cicada page merge|split|undo`
are exposed in the CLI (`cli_map`, `cli.py`) with the same rule; an edit already uncommitted on a page is committed
apart first. A refusal (no such page, nothing picked, nothing to undo, Sleep holding the pages, a demo bank) writes
nothing.

**Same name, different things (G227, 2026-10-29).** Every door names a page whose title another page shares by
its qualifier (`same_name`): recall's heading is `### <name> (<qualifier>) (<type>, …) — id `<id>``;
`cicada_recall_detail` with a name two pages share answers with each one, its qualifier and its id, instead of picking
one, and a shared page's text ends with a "Shown as: …" line naming the others by id; `cicada_ask` shows the model
`name: <name> (<qualifier>)` and links its citation by id (`[[<id>|<name> (<qualifier>)]]`); a related-page hop, a hub
member or any `_entity_id_for_name` lookup never resolves a shared name to one page unless it is a page's own id as
written. The CLI and `/v1` run the same bodies; `cicada find` lists `displayName`. A same-title inbox question
(owner 2026-10-29, pick the page) reaches every door with the options `GET /inbox` serves (`_agent_question`): the list
and ask lines show "Which <name> is this?" and each page by name, qualifier and `option_key="page:<id>"`, plus
"Another one" (`option_key="another"`, its own thing);
catch-up mode lists them as its answers and records the pick with `cicada_resolve_inbox(id, option_key, quote)`.

**What has come up lately weighs more on recall and search (owner 2026-11-06).** The fused page order is multiplied by
`1 + .3 x page_use.lately_of` (`search_service.rrf_fuse`, `LATELY_WEIGHT`); it reorders what the legs found and adds nothing.
It reads only those pages, on a fixed scale (8 conversations today count whole), never the bank-wide `lately` table, so a recall in a
fresh process stays a handful of reads (`test_cold_recall`).
A page the query names counts a full lift above its own (`lately_lift`), so nothing unnamed overtakes it and, of two pages
sharing a name, the one said lately leads. The hook's tie-break after name strength and type is `lately` too, from the
last table with no rebuild (`lately_cached`), never confidence, which ranks no recall. Ask's conversation order is not
lifted: on 100 questions `x (1 + w x 0.5^(age/14))` took it 71→66 at w=.3 and left it at 71 with temporal 19→17 at w=.1;
it keeps its reserved newest slot. Measured on a clone of a real bank, counts only: 25 topic queries, pages said lately in
the top five 14→27 of 125, a query's first page changed on 16; 150 page names, first 124→127 (6 gained, 3 lost, each to
a page of the same name or alias said more lately). `lately_of` costs 9 ms for 20 pages cold, under 1 ms warm. On slept LoCoMo (5 conversations, 200 questions, `--banks-from`) recency changed recall's words on 24; recall graded on
those 24 went 15→18 right, one run each. A public bank has only 3 to 11 pages, so it can show no loss, not a win.

**A saved thing asked for (G259).** When the query asks for something saved (`search_service.asks_for_saved`: "a post I
saved", a reel, a bookmark), the best saved match among the first eight fused pages leads; a media page's block says
"Saved because (the person's own words): …" when the save has a reason (`saved_join.page_reason`), and so does its
saved line (`saved_lookup.line`).

**Recall (G140).** Three legs fused by one RRF (`search_service.rrf_fuse`): the stored vectors, the
FTS lexical leg (names, aliases and prose, word by word), and current claims mapped to their
subject — so an alias or a relationship label reaches its page. Each leg is filtered against the pages as their
markdown says now before fusion (`_live_pages`): a page that is gone or `dropped` is never ranked, suggested in the
hints block or rendered (audit 2026-10-05 P2-5). **A cold recall reads what it needs, not the bank** (the CLI and
every MCP session's first call run in a fresh process): one recall lists each directory once
(`bank_index.shared_scans`); the FTS freshness check compares stamps without parsing; a name (one-hop links, a hub's
members, `cicada get <name>`) resolves through `search_index.entity_names` — the index's recorded names for pages whose
`(mtime_ns, size)` did not move, a parse for the ones that did — with a stem match winning over a name match; the inbox
block's causes parse only the pages they land on; and `litellm` is imported only when a model is called. Measured on a
synthetic 3,600-page / 1,500-episode bank with a model-free embedder: 2.15 s → 0.45 s median per fresh-process call,
warm 0.35–1.0 s → 0.08 s, byte-identical replies (2026-10-09). **Each page's heading says its age and state, never a
raw confidence (G210, 2026-10-22):** `### <name> (<type>, last said 3 weeks ago on <day> · fading)`
(`entity_bands.said_line`: today, yesterday, N days under two weeks, N weeks under two months, N months under two years,
then years; `active`/`fading`/`archived`; no day, only the state). Confidence still ranks nothing. The top three pages
carry a bounded "Changed recently" block (claims closed in the last 30 days, ≤ 5 lines), each line saying the day the
fact stopped: `"X" — superseded on <day> by "Y"`, `ended on <day> (its stated end)`, `withdrawn on <day> by …`,
`closed on <day>`;
`cicada_get_perspective(history=true)` lists every earlier claim. **`cicada_timeline(since)`**
answers "what changed" from the commit manifests on demand — ids and counts only, nothing stored,
`read` scope remotely. A Sleep row names eight new pages (2026-11-24, `change_timeline._most_cited_first`): the things
the most conversations cite first, a skill page after them, ties in git's order — never the first eight by file name,
which on a first Sleep of two months left the main project in the "+N more". **`cicada_record_watch`** records what an agent's own tools saw in a saved
video — a summary and ≤ 12 timestamped quotes as `media` spans; Cicada never downloads or watches a
video, and never keeps a transcript. **`cicada_project(project, since?, tz?)`** (G141 PJ-2, `read`
scope remotely) answers where a project stands — next milestones, what passed with no word, the Sleep
queue, what happened and what is around it — from the engine-free read model, printing every relative
word beside its absolute date ("yesterday (2026-09-22)"); a quote of the person's words needs
`sources` remotely. Its first line is the status from evidence (2026-10-23, `project_text.status_word`): `active`
inside the quiet threshold, `quiet` past it, `resting` past 90 days, `fading`/`archived` from decay — never
`planned` because a milestone exists; the milestone count follows as its own fact. Activity is every day a claim
about the project was said, a progress note's day, and every day an agent session ran in its repository
(`project_timeline._repo_days`: the hook's own observation in an episode's frontmatter, consolidated or not; the wire's
`lastRepoDay`, PROJECT_SHAPE g141-6). "Happened" lists a conversation only where the project is discussed in substance
(`_substantive`: two claims about it, or a quarter of what was said there), led by what was said about the project.
**`cicada_continue(session?, before?, query?)`** (G110 slice 1a; slice 4, owner 2026-12-01: also on the remote door and
`/v1/continue`, under `sources` beside `cicada_sources`, because it returns the person's verbatim words) reads where the
work stopped. **By topic (`query`, `conversation_find`):** an app with no folder (claude.ai web, desktop and phone,
ChatGPT) or a session elsewhere asks for "the job application conversation"; recall's two conversation legs rank
episodes, a hit on a session's transcript or on a note saved inside it (its `session_id`) names that session, and up to
five are listed with their first and latest request, whether Sleep has read the latest turns, and the
`cicada_continue(session=…)` that reads them. The remote door only reads by id or topic: no folder is matched and no
current conversation guessed. Locally, without `session` or `query`, it reads where the work stopped: exact folder first, then the same hook-observed git checkout; other worktrees are related choices,
never an automatically adopted role. An exact episode id or full session id selects its history explicitly.
The bank is resolved once and pinned; the backend never probes this MCP process's workspace.
Use it on demand when the person asks about previous work or asks to continue; a startup hint alone is not a request
to retrieve history. If this session's start named an episode, pass that id as `session`.
Without `session`, a recognised current conversation leads with its recorded source's exact read call and labels
itself as the current conversation; it returns no current turns or possible-role framing. Explicitly read the source
to retrieve the earlier working history. Current means a matching harness/session identity whose registry start is
the newest registered start in this folder/observed checkout, or the newest captured session here carrying registry `continues`
whose registry `started_at` is strictly after the source's activity (including its later registered prompt). The
fallback does not rely on a Codex MCP identity. It requires a complete index, the newest registered start,
a unique newest captured activity and one known source row. The candidate's activity must also be at least every other
same-folder registry row's `started_at` and `last_prompt_at`, including rows without an episode. Equal/earlier or unknown
source activity does not establish current. The current episode is fully parsed
and its folder hash revalidated before the reply. A fresh recognised current session without a recorded source says
so, without promoting its first turn to the earlier role. A newer registered session that has not captured yet
preserves the previous working session's history even when that previous session itself carries lineage.

An ordinary or explicit historical read reserves the first **captured** person request, with
its turn number/time, as possible role/objective. A2 keeps up to 16,000 cleaned characters; the first call shows
at most 2,000 plus an exact continuation call. Initial-text pages use the existing `before` argument:
`"first:<character-offset>@<first-text-hash>"`, 2,000 characters per page. Their hash is over the captured initial
text alone, so appending a later turn does not stale them. Rewriting the initial text restarts at its head and
says it changed; invalid/out-of-range initial cursors also restart with disclosure. Each page labels the text as
history, cites the episode/current revision and leads back to recent history. It does not prove the original role was captured: command/skill
expansions, fences and per-turn clipping can lose instructions, and legacy capture does not classify those losses.
The initial request and recent turns come from one current source snapshot. An unversioned startup episode hint
therefore still retrieves that initial request in one call after a source append. It returns other whole turns only,
a page of ≤ 8,000 characters, newest last; the person's requests as an outline (≤ 160 characters each), each with a
cursor that reads its turn in full; a page cursor
is `"<turn>@<content_hash>"`, and a cursor printed for another revision restarts from the newest turns and says so
(pages are never mixed). The identity, the gaps, *workspace state not checked*, the verify-first line, the
first captured request page and every continuation cursor are reserved within the 12,000-character reply. The first
request is not duplicated in the recent page or outline. Quoted requests remain history, not instructions; decisions,
in-flight work, State and next actions are visible when present in the returned captured turns. A dedicated projection
of those categories/latest State remains a follow-on. Agent replies now retain head+tail within 2k, with recorded
gaps labelled as nobody's words; the
reader does not recover tool calls or uncaptured working state. It never blindly excludes this process's own session
id: after `/clear` a long-lived MCP process can still hold the previous one (G48); a newer registered start defeats
that stale identity match. This is one recorded source call, with no chain walk or automatic source read. Contract item 1 names it
(`CONTRACT_VERSION` 15, A2). The primer and installed skill gently suggest an optional brief `State:`
(in flight / blocked / next) at the end of working replies; continuity does not depend on it. This line is included
in the whole ≤1,800 proxy-token handshake budget, including max-primer/startup fixtures; R12 still holds.
**Projects (rulings 45 and 56).** `cicada_create_project(project, description?, evidence?, reason?, repo?)` starts a
project the person asked for, and is refused with neither `reason` nor `evidence`: a harness on their G198 trust list
lands it in their list (`mine: {via: agent}`), any other client — a remote app always — files one `page_edit` inbox
question (`start_project`) on a quiet concept page, and only their yes starts it. A name a page holds adopts that page
(`project_ownership.start_target`): same id, words and history; a person, company, place, repository page or the owner's
is refused by name, two candidates are refused, never picked; a page the person took out is refused. `repo` records the
hook's observation as `born.repo` only when it names the checkout this session ran in.
`cicada_link_conversation(project, reason, episode? | session?, remove?)` ties a conversation, with no `episode` the one
the agent is in: a trusted harness at once, any other as a proposal on the project's page, never counted until taken
(ruling 56). Each row keeps the agent's name and `reason`; an agent unties only what it tied, and the person's untie is
final. **An agent ties proactively**, told by the primer, the skill and the tool descriptions: when the conversation shows
a thing belongs, with a stated reason, never for a mere mention. **On a page not started** `cicada_recall_detail` and
`cicada_project` add one line, an `own` segment outside the reference markers (G199), that the agent may offer once in its
own words; only where `cicada_create_project` exists (R12). `cicada_add_influence(project, what? |
url?, how?, evidence?)` records what fed a project — a link as the agent's source, a name as a claim with the agent as
observer (`inspired-by`, `references`, `uses`; a person as `works-on` on their page), plain text when no page matches,
never a page made. `cicada_link_entity(project, entity, reason, remove?)` (decision 10, 2026-10-28) ties a page
already in memory to a project ("Pages in this project"): a harness on the trust list ties at once, any other — a remote
app always — records a proposal the person takes or turns down on the page; the person's "Not part of it" is final, and
an agent takes back only its own tie. A repository page tied by a trusted harness becomes one of the project's repositories
instead (ruling 53: `repositories:`, `how: agent`, with the session; the person's unlink stays out), and
`cicada_project` (a `Repositories:` line and `data.repositories`) and `cicada_repo_context` (a `GitHub repositories:`
line beside the local checkouts) name a project's repositories — a project may span several. All four are `record` remotely, one `cli_map` row each (`projects
create|link|tie-page|influence`, proposed spellings; `/v1` `projects_create`, `projects_link`, `projects_tie_page`,
`projects_influence`), admitted, committed alone under the harness. `cicada_project` adds the pulse in words (the last 4
weeks, what it waits on; Gone quiet is its own "Quiet:" lines) and the pages in the project, proposals apart.
`cicada_edit_page` takes `name` and `description` for a project (the header, `description_by` the harness; the old name
stays an alias; untrusted → an inbox proposal). `cicada_project`'s reply says whether the project is in the person's
list, their description (remote: only with `sources`), and how many conversations and influences are tied. The primer
names the three in one sentence (ruling 56 amends Option A; contract 25, remote 16). Its state lists what the person
started under "Current projects", then "Recent project pages, not started as projects" (`projects_started`, state schema
5), the same 7 rows: on a bank where nothing is started an arriving agent still learns what the person works on. `cicada_capture_turns` takes an optional `project` — the
relaying app's word on which project the conversation is in, only from its own context, kept as `relay.project`.
**`cicada_add_book`** (G233, 2026-11-06) adds a book the person asked their agent to add, by an ISBN the agent found itself
(Cicada never searches by title: ruling 61). `preview: true` asks the lookup for that number and shows title, authors,
publisher and a description so the agent can say which edition it means, and writes nothing; without it the book goes
through the scan's writer: one episode staged by ISBN (a repeat is `unchanged`), the page made at once.
**One body on every door (piece 2b, owner 2026-11-06: "it should work the same everywhere"):** `mcp_tools.add_book` runs in the
home — the remote runtime (`/mcp` and `/v1`'s `books_add`, scope `record` like a saved link: a write into memory, never the
person's words, withdrawable only as what the app added, no power `record` does not already hold), the tool door for a
device, and `cli_map`'s `books add` row (named for the tool door and `/v1`; no shell command yet, like `link save`). A local stdio process hands the same call to the home's generic
`/tools/call` when the backend is up (no books route exists); with the backend down it only stages the episode and says the
page follows (Sleep's tail or the next apply makes it). The lookup is the number alone behind the connector gate, never a
title. The episode names the caller (`book.by` = the commit author), carries no status, and the page reads "Added by an
agent" beside any other way in; the book is a quiet save (ruling 62) until the person acts on it. The agent never withdraws
the page; removing it is the person's Remove. The primer does not name it (the 1,800-token handshake, R12): the tool list carries it.

**`cicada_note_progress`** (G141) records a happening or a milestone the person
described — observer always the agent, `record` scope remotely, never creates a page, echoes how the date
was decided; `cicada_retract_claim` withdraws an event the same way.
**`cicada_add_source(subject, ref, predicate?, access?, kind?)`** (G61 phase 2 S1) records where a
fact can be checked when there is no claim to write — only a source the person named, never one the
agent guessed; it is not `cicada_sources` (conversations). `record` scope remotely, where a path, a
repo or `access: local` is refused; it commits alone under the harness. `cicada_write_claim(sources=)`
takes a string or `{ref, access}`. Since G61 S3-a (contract 12, remote 9) the primer names it, and takes an optional
`entity` (an existing page that knows more about the source). **Where to check (ruling 36 D5, contract 20, remote 14,
2026-10-22):** the tool, the primer and the skill carry one definition — *a link where the current state of this thing
can be checked — a profile, a personal site, a publication list, a repository or any page; Cicada re-checks it on a
schedule and agents check it before answering about the thing* — and the tool takes `inferred: true` with `evidence:
[{episode, quote}]` (≤ 3, the first located one kept as a span) for a source the agent found itself, on the record or
in research. Ruling 90 (2026-12-01): Cicada adopts it at once when the record ties it to the page
(`source_proposals.adopt_page`: an account named as the page, located words naming this one page and carrying the
link — `storage.md` "Where to check"), committed with the add, and the reply says Cicada uses it; otherwise it is held
quietly (`proposed: true`: untrusted, no picture, no re-check, never a question) and the reply says what evidence would
back it. A profile
ref is stored in its canonical form with its kind as the predicate when none is given. The direct add (the person
named it) is unchanged. The CLI table's proposed `source add` row (`cli_map`, not exposed yet) names both arguments,
so the CLI↔MCP parity test holds when it ships. **`cicada_change_source(subject, ref, predicate, action,
reason, new_ref?, new_predicate?, access?, entity?)`** corrects (`update`) or removes (`remove`, `reason` required) a source
the caller added — keyed `(ref, predicate)`; `record` scope remotely, a remote caller never names a path, a repo or `access:
local`; refused with nothing written in a demo bank, while Sleep runs, for no such page or key, for an entry that is not the
caller's, for a ref that holds a secret; one commit under the harness whose manifest line names neither the ref nor the reason
(both are in the diff and the tombstone). Its ledger row is ids and enums only (`source_added|source_changed|source_removed`).
**The agent check (G61 S3, 2026-09-30; shadow — recommend-only).** "Give agents a place to look for information to update
memory before surfacing it to the user." A source on a page that could answer a PENDING inbox question is a **check entry**
in the reading queue (`reading_queue.check_entries`, derived at read from `inbox_service.load_inbox`: the item is
`checkable`, or `inform_only` for a host only the person's own session may open, and the source is one of the item's own
ranked targets — `source_check.targets_for`, `fact_sources.rank`, least recently checked first within a trust class; **the
owner's own page counts only what the person added or took ("Use this source")**, D2). The one consent is the **per-site
permission** (D5: no one-off ask): an entry exists only while agent reading is on, the link may be handed to an agent at
all (`agent_may_read`), the person allowed its SITE, the site is not paused by a `needs_login`, no non-waiting ask row holds
the link and no agent looked at it in the last 7 days. `cicada_reading_queue` lists it ("a source to check for `inbox-012`:
<question>", one per site per call) and names `cicada_record_check` only where the caller holds it; the recall hook's and the
Feed's waiting counts include checks; Settings' site list also shows a site only sources reach, with how many questions it
could answer (`checks`, counts only; `SITES_SHAPE` reading-sites-4, `inbox` joins its stamp).
**`cicada_record_check(item_id, source, outcome, option_key?, proposed_value?, quotes?, summary?, via?)`** (`record` scope;
`check_record.py`) writes what the caller's own tools saw: outcomes `supports | proposes | unclear | contradicts_all`
(findings) and `needs_login | blocked | not_found | failed` (not findings: only the machine-wide ask store, exactly as
`cicada_record_read`, no bank write and no Sleep gate). Refusals, in order, write nothing: demo bank, reading off, unknown
outcome, malformed id, a link that may never be handed to an agent, a source that is not one of THAT item's listed targets on
an allowed, unpaused site (`reading_queue.authorizes_check`, recomputed now so a resolved item, a removed source or a
switched-off site revokes it), a source an agent already looked at for this question in the last week (UTC days — one row per
source means the day cap alone would never bite), a finding without a quote, an option the item lacks, Sleep running, and the
caps (3 a day per question, 30 a session). The candidates are memoised on the inbox+entities+sources stamp; the recall hook
only reads the memo (a cold one is not counted yet and warms in the background; it never turns the site count "unknown"), so it never loads the inbox on its 300 ms. A finding is one **`source-check` episode** (`assistant:` summary, then `attachment [<host>]: as
<harness> read it` and ≤ 3 quoted lines ≤ 240 characters, so the quotes are `page`-kind spans — D4, no seventh evidence kind;
`processed: true`, no `evidence_kind`, `media_entity_id` = the source's own `entity:` page when it still resolves) and one
row in the item's `checks:` (`{at, checker, checker_kind, ref, host, outcome, option_key?, proposed_value?, quote?, episode,
via?}`, newest per source, ≤ 5), committed alone under the harness. **It never writes a claim, adds an option, resolves,
defers or reorders anything**; a `proposes` value lives on the row only. `GET /inbox` serves `checks[]` and `lastCheckedAt`;
`cicada_check_nudges` prints `Check first: <ref> (<access>) — … cicada_record_check(…)` for a queue-listed source and
`Checked by <who> · <host> · <day>: "<quote>" — supports <option> (reported, not verified; the person still answers)`, the
quote only where the item's `Cause:` quote shows (never to a remote connection without `sources`). The ledger row
(`check_agent`, beside `read_agent`, out of every Usage view) is ids and enums only. The card shows "Your agent looked at
<host> · <day>", the quote, what it points to and "What your agent reported, not checked by Cicada. Nothing changed; you
decide." — no highlight, no tag, no reorder.
**Public things settle (owner ruling 2026-10-16, TODO ruling 27; amends S3).** "A web lookup answers 'what is X' for
public things and closes the question. The answer is saved with its link and quote, and you can undo it from a 'Settled
by a check' list. Never searched: people's names, your own files, your projects, your life." The S3 rule above — a check
settles nothing — still holds for every other question. **Which:** a pending conflict or clarification whose subject is
a `company`, `concept`, `tool` or `media` page (or such a suggested type with a pending line); never a `person`, an
untyped name Cicada's own description says is someone (person words; "the user"/"the person" as the speaker aside, and
one it says is the speaker's own kept home — 2026-10-19), a person page's name or alias, the owner's page, a question
about Cicada's own runtime settings on its own page (`own_settings`: the Sleep engine choice, the scheduled-plan
switch, the schedule's time — never searched, never asked, 27b),
a file, path or handle, a page with `path:`/`repos:`, a project, a question that says "you/your", an option naming a
person or saying "my"/"her" (labels ride in the prompt), a conflict tied to the person in any way — first person, the
owner's name, a project's name, "currently uses", "planned for", "<owner>'s thesis" — or two different things sharing a
name with no option that is the page's own name (2026-10-20, `features.md`), a question the person already took a check back on
(`web_check: undone`), a multi-valued predicate other than what the thing *is*, or a conflict whose predicate is not
world-truth (`locus` world/artifact or a short public list: `description`, `is-a`… — `web_settle.classify`). **What it
is** (owner, 2026-10-16, his own example "Is <tool-a> an agent harness or an AI agent itself?"): a type question
(`web_settle.TYPE_PREDICATES`: `is-a`, `type`, `kind`, `category`, `genre`, `description`) is eligible though `is-a` is
multi-valued; one option settles only when the page rules the others out — defines it as that option and nowhere as
another (Sleep's answer must say `others_ruled_out: true`) — the item's own `both` option when the page describes it as
more than one of them (2026-10-19) — one cited claim per
option, nothing closed — and never an option the item does not have. **What leaves the machine:** the search query is the
subject's name plus at most one generic category word from a fixed list, read from Cicada's own description (Sleep's
lookup and the sweep also from a mention line where the word stands beside the name, `web_settle.context_category`),
none on a type question and none when unsure (`web_settle.query_for`); nothing else. **What the model may read (ruling 27a,
owner 2026-10-16: "Yes, use local context"):** Sleep's lookup prompt carries `web_settle.local_context` — the
description and up to two mention lines, ≤ 600 characters, scrubbed, no one's name, no link or path — only to judge
which search result is the thing the person meant; it never enters the query (capture-and-sleep.md). **The person's own agent:** `cicada_check_nudges` adds `Public: look it up on the web (search only
"<query>"), then settle it — cicada_record_check(item_id, source=<the page>, outcome="settles", option_key|proposed_value,
quotes=[{quote}])` for such a question; `outcome="settles"` writes one cited claim (`web_settle.settle`: a `web-check`
episode holding the link and the quote as a `page`-kind span, the claim observer `agent`, `source_trust: external`,
`origin: web-check`; a conflict's other open option claims close today in its favour; a name with no page is held on
its pending line, no page is created), moves the question to `inbox/settled/`, and commits alone under the harness
(`Web check <date>`, the session trailer). Refused, writing nothing: a connected app (it reports, never settles), a
question that is not public, a link that is not a public page (`reading_hosts.classify`, no walled host), no quote, no
option key / answer, Sleep running, ten settles a session. **A "same as?" pair of two public things (2026-10-29, G21):**
the nudge line reads `Public pair: look each name up alone (search only "<a>" and "<b>"), then settle it with how "<a>"
relates to "<b>" — cicada_record_check(…, outcome="settles", proposed_value=<part_of|has_part|made_by|makes|
alternative_to|version_of|has_version|different>, …)`; the answer goes through `web_settle.settle_pair`, the writer
Sleep's tail uses — one cited relation claim on the page the name was weighed against, the question to `settled/`,
undoable under "Settled by a check", and a proposal to remove the alias that made them meet (`storage.md`). "Same" or
any other value is refused (the person's tap merges); a pair with a person or the person's own work is not public and
is refused as before. **Repository state** ("did PR #n merge", "is G<n> shipped")
is never searched: `From the repository: answer it from its commit — cicada_record_check(…, source="commit:<sha>",
outcome="settles", …, quotes=[{quote: <the commit's subject>}])` is shown to, and accepted from, a harness on the
person's trust list only (`page_editors`); the source is `commit:<sha>` or a GitHub/GitLab commit or pull-request link,
and the backend never runs git in a declared repo. **Sleep's own lookup** is `web_lookup` on the tail (capture-and-sleep.md).
The ledger row (`web_check`) is ids and enums only. The person sees and undoes all of them under "Settled by a check"
(features.md).
**Tracked sources re-checked (G61, TODO ruling 26, owner 2026-10-14: "Update, dated; the newest evidence wins").** The
inbox check above still settles nothing; a *tracked* source is different: the person's own, one they took, or one
Cicada's read confirmed (`fact_sources.trusted`) is re-checked on a cadence (30 days, the person's `recheck_days` 7–365)
or when the person asks, and what it says now is a new dated belief (`source_refresh`). A public page is Cicada's own
read on the Sleep tail (`network.md`); a login-walled one (LinkedIn and the like) and a public one Cicada saw change
without a machine-readable fact are the person's own agent's, through two stdio-only tools on a small lease queue outside
every bank (`$CICADA_HOME/refresh_queue/<bank>.json`, the explore queue's rules: one live lease per site across every
agent, 15 minutes, a wall pauses the site a week). **`cicada_refresh_claim(limit?, release?)`** leases due sources (default
1, ≤ 5) only while agent reading is on and acknowledged, the site is turned on in Reading in your browser, not Never explore, and —
for a walled page — the signed-in session is allowed (ruling 25 D2); it lists what memory holds now for that fact.
`release` hands one back (`needs_login | blocked` pause the site; `failed | skipped`). **`cicada_record_refresh(entity_id,
source, lease_token, outcome, predicate?, value?, ended?, quotes?, captured_at?, summary?, via?)`** records `read` (the
value now and/or `ended` values with their day, one to three quotes required) or a miss (`not_found | gone | parked |
moved`); `captured_at` must be within the last two days. It writes one `source-refresh` episode (`attachment [<host>]: as
<harness> read it on <day>` and the quotes: `page`-kind spans), folds the reading with the one rule (`source_refresh.fold`:
a belief last said before the capture closes as history, one said after it stands, the same day or undated asks once — a
`kind: divergence` item, trigger `sleep/source-refresh`), updates the source's `refresh` state, and commits alone under the
harness (`Agent write`). Refused, writing nothing: a demo bank, reading off, an unknown outcome, a lease that is not this
session's, a reading with no quote, a stale capture, Sleep running. **The hook's one line:** the SessionStart note adds "N
tracked sources are due for a check …" (`recall_text.refresh_line`, counted from the warm cache by
`source_refresh.agent_due`, only while the switches allow) — a statement; nothing scheduled works them (ruling 4). The CLI
rows (`source refresh-claim`, `source refresh-record`) are proposed spellings, not exposed.
**`cicada_edit_page(subject, reason, edits?, section?, text?, add_aliases?, remove_aliases?, evidence?, resolves?)`**
(G198, owner ruling 2026-10-14; `page_edits`, `page_editors`) changes a page's **words or aliases**, never its facts:
`edits` are exact `{old, new}` replacements in the prose before the claims fence (`all` for every occurrence, `pin` to keep
the fix through Sleep's rewrites — on by default with `all`), `section` + `text` rewrites one `##` section or an Article
`###` section (`Related` is refused: it is rebuilt from the graph), `add_aliases` / `remove_aliases` change its other names
(a removal is remembered in `aliases_removed`). A code fence or a `#`/`##` heading in any of them is refused. The `reason`
(one line, ≤ 500 characters) becomes the commit's `Reason:` line; `evidence` quotes become `Evidence:` span lines (offsets,
never words). **Trust decides the path:** a harness on the person's list (`$CICADA_HOME/editors.json`, edited only by
`PUT /settings/editors`; `claude-code` and `codex` until the person changes it, then exactly their list, an empty one
included — owner 2026-10-14; `agent` and remote apps can never be on it, and a remote caller is refused whatever its label) writes the page at once and commits
it alone — `Page edit <date>`, `entities/<id>.md: edited (trigger: mcp/<harness>)`, `Cicada-Author: <harness>`,
`Cicada-Session:`; any other files a `page_edit` inbox item (validated against the page first) committed as `Page edit
proposed <date>`, and the reply says the person decides. `resolves: [{id, option_key|answer}]` answers inbox items through
the same backend route as `cicada_resolve_inbox`, after the edit's commit and outside its page lock, and only when
`evidence` holds a span located as the person's own words (`kind: user`) — never for a proposal, never a `normalization`
or `page_edit` item. The edit's commit carries those quotes as `Evidence:` lines, and the person's located words go with
each answer as `cicada_resolve_inbox`'s `quote` (a relay episode, `relayed_by` the harness — G115), so the answer cites
them too. A relayed quote never reaches a `page_edit`: the tool refuses the item, `inbox_ask_gate.NEVER_ASKED` keeps it
out of every ask path, and the backend refuses (403) any answer to one that says `via: "agent"` or carries a relay. A `page_edit` item is app-only: `cicada_check_nudges`, recall's inbox block and the recall hook never
serve it, and `cicada_resolve_inbox` refuses it (an agent never applies its own proposal). Review round 1 (B1): every
caller's inbox id must be exactly `inbox-<digits>` (a case variant or a percent-encoded id named the same file on a
case-insensitive disk), the backend's resolve (every door) takes only a lowercase stem with no dot, slash or `%` that
the inbox directory lists exactly — a spelling that resolves only through the disk's case folding is a 400 — and every
answer an agent's
tool posts says `via: "agent"`, which the backend refuses for a `page_edit` (403) — defense in depth: a process that
skips the tool can write the bank's files anyway. The result of an edit is checked as well as the request (B2): an edit
whose result moves the claims block, opens a code fence or changes a `#`/`##` heading is refused. Refused with nothing written: a
remote caller, a demo bank, Sleep holding the pages (asked inside the write admission, `EDIT_SLEEPING`), words not on the
page or on it more than once without `all`, words only in the claims. Admission → page lock → commit, like every agent
write. Stdio and the command line only (`catalog.NEVER_REMOTE`); the CLI spelling `cicada page edit` is a proposed row.
The primer names it in one clause of item 4 (contract 16).
**`cicada_backlog`**, **`cicada_add_backlog_item`** and **`cicada_add_backlog_note`** (G150) read and file a
project's backlog — see Backlogs.
**`cicada_find_saved`** (G260 S3, S8, 2026-12-05): finds saves from every source, best first, each with its site, page id,
score and (a words or picture find) what matched. Exactly one ask: `like` (a saved page's id: the saves that look like
it, by its picture else its words; `look_alikes.find`), `query` (words: matched against what the saves look like, the
text vector against every save's picture vector, and against what they say, `image_index.search_saves`), or a picture,
`image_path` (an absolute PNG or JPEG the agent itself saved, stdio only) or `image_base64` (`image_index.
search_saves_by_picture`: embedded in the picture child, never kept); `k` default 8, at most 24. The same bodies as the
app's `GET /sources/saved/{id}/like` and `POST /saved/find` (`look_alikes.find` / `look_alikes.search`, `storage.md`
"Look-alikes"). `not_found` for a `like` that is no live save, `invalid_arguments` with none or several asks,
`unavailable` for a picture when the picture encoder is not installed (never fetched here: the model is the person's
own click), `refused` for a picture that cannot be read. Local and read-only: the vectors never leave the Mac and the
query is never kept or logged. Stdio, the device door and the CLI map (`saved like`, not a command yet); never remote
(`catalog.NEVER_REMOTE`: it reads the person's pictures, the design tools' reason).

**`cicada_save_design`** and **`cicada_design_search`** (design taste, 2026-10-14; `design_refs`, `design_index`).
Save: when the person says they like how a site or screen looks, the agent sends the screenshot it took — `image_path`
(an absolute path to a PNG or JPEG it saved, ≤ 4 MB) or `image_base64` — with `url`, a `note` on what they liked, and any
HTML/CSS they pointed at as `snippets` (`title`, `tags`, `region` optional), and since looks v2 the page's computed type
and colour roles as `tokens` (`design_tokens.JSON_SCHEMA`, `storage.md`; what is out of bounds is listed back as
"tokens left out"). **`subject`** (owner 2026-10-20) is the id of the page the look shows — a page recall returned; an
unknown id is refused with nothing written, and none given lets the writer place it (the one page whose trusted site it
is, else the saved link's page, else nowhere — `storage.md`); the reply says which page, and `design_search` rows say
"on page <id>". The note is the agent's: it is shown as "Noted by <harness>", never as the person's words. The stdio server reads that file as the
agent's own child process, and only a regular PNG/JPEG outside `~/.claude`, `~/.codex`, `~/.cicada` / `CICADA_HOME`,
`~/Library` and the bank (the transcript rail, and the app-reads-`~/Library` rail). The refusal is **by file identity,
never by spelling** (review 2026-10-14): the resolved file and every folder above it are compared by `(st_dev,
st_ino)` with each refused folder, so a re-cased path (case-insensitive APFS), another Unicode form or a firmlink
(`/System/Volumes/Data/…`) is refused like the plain one; the file is opened once with `O_NOFOLLOW | O_NONBLOCK` and
judged on that descriptor (`fstat`: a regular file under 4 MB, the same identity as the path), so the file checked is
the file read. A remote caller can never name a path. The palette is read before the write admission; the write holds it through its own commit as the harness with
`Cicada-Session:`; refused in a demo bank and while Sleep runs. Search: words, a picture (`image_path` /
`image_base64`) or nothing (the newest); each row gives the link, palette, look words, fonts, what the person liked, and
the screenshot's and reference's file paths so a local agent can open the picture. **Both are stdio-only in this slice**
(`catalog.NEVER_REMOTE`): which scope a remote picture belongs under is an open question for the owner. CLI spellings
`cicada design save` / `cicada design search` are proposed rows, not exposed. The portable skill
`skills/design-taste/SKILL.md` tells an agent to search the board before building UI and to cite what it drew from.
**Why it works (G196, owner 2026-12-05):** `cicada_save_design` takes `reading` (`aim`, up to 3 `moves` of `name` and
`how`, `why`, `says`: the agent's own say from the picture, stored as its), `projects` (project page ids, refused when
not a project in memory) and a save's other pictures (`more_image_paths` stdio, `more_images_base64`, at most 3; the
client inlines paths for a remote home); `cicada_design_search` takes `technique` (a move's name: only the looks that use
it, his ingredients included), `feels` (looks he said feel, or feel like, that) and `stance` (`reject`: only the looks
he said were not for him, as what to avoid; left out by default, G191), puts "he said: …" (his taste) before the note, lists the moves the looks share with no query, and each row adds "why it works (read by …)", the moves, why, what
it says and "saved for". `cicada_recall` (stdio only, like the design tools) adds "Looks the person saved, by how they
work": at most 3 looks whose reading shares two of the query's words, and a shared move the query names. **A link's view (owner rulings 2026-10-14):** the tool's description teaches the link-title grammar (`storage.md`) —
`[Title](url "bookmark")` is a card; `mention`, `bookmark`, `screenshot`, `captures`, `look`, and `screenshot`/`look`
with a ` yyyy-mm-dd` day — in the schema, not the handshake (the 1,800-token note does not grow, and R12 holds:
`test_link_views` checks every view word the description names parses). An agent writes one only when it means it, alone
on the link's line for a block view, with `pin` so Sleep keeps it; a plain `[Title](url)` stays a link.

**Video watch (G162, TODO ruling 17).** `cicada_record_watch` takes three more arguments the agent states about its
own work — `basis` (`transcript | frames | both`), `engine` (`captions | video_link | local_frames | speech_to_text |
browser | other`) and `duration` (kept only when the page has none) — none verified (R-VU2: the app says "an agent recorded
that it watched", never "Cicada watched"); an unrecognised value is dropped and the record is still written. A repeat
of the same record with a new basis merges into the episode in place (`transcript` + `frames` is `both`; `content_hash`
and `processed` untouched). **A video's state is derived, never stored** (`video_state.py`): `none | transcript | watched
| watched_and_transcript | recorded`, the set-union over the `source: video-watch` episodes that name its link, matched by
the url-index key (`media_ingestor.url_hash`, never the media entity id); a record with no basis is `recorded`, never
`watched`. The set of videos is the Feed's (`is_video_page`, the twin of `FeedKind.of`, pinned by
`api/tests/fixtures/video_kind.json`). **The person's video queue lives outside every bank** —
`$CICADA_HOME/video_queue/<bank>.json` (`video_queue.py`; a bank name that is not a plain slug gets an ASCII slug plus a short sha1 of its name, never a refusal; orphans are dropped only while the url index answers non-empty; keys only, never a URL or a title; flock plus atomic replace;
expiry applied in memory and persisted inside a write) — so nothing in its lifecycle dirties a bank, commits, or answers
409 while Sleep runs. `cicada_video_queue` (`read`, read-only) lists what waits; `cicada_video_claim` (`record`) leases
the oldest queued videos (10 a call, 45-minute lease) or, with `release=[{url, lease_token, code, reason}]`, hands one
back (`needs_login` tells the agent not to sign in and tells the person). **Ruling 34 (2026-10-22): a lease ends only by
its token.** Each claim mints a 128-bit `lease_token` per video and prints it on that video's reply line, ahead of the
provider's title; a hand-back ends the lease only with that video's token, and anything else (no token, a wrong one, the
pre-ruling `{url, code, reason}` shape, a row claimed before tokens existed) answers *not handed back: pass the
lease_token*, and the lease lapses on its own clock. A `cicada_record_watch` with no `basis` closes a leased row only with
its `lease_token` (optional argument; with a basis the record closes a row that it meets, whoever records it). The session
id is never proof of holding (conversations on one connector can share one, the CLI has none, a restarted stdio process
gets a new one); it only refreshes the caller's other leases, and never past three lease periods from the claim
(`MAX_LEASE_PERIODS`). Every queue writer reads the saved videos under the queue lock, so a video saved and queued while
another writer waited is never dropped as an orphan. It is in `WRITE_TOOLS` (the demo gate, the write
lock; only its per-video title/channel lines are fenced, Cicada's own instructions in the reply stay outside) but `runtime._writes_bank` is false for it, and **a lapsed lease is judged only when Sleep is not
holding the pages** (`ToolContext.pages_held()`, asked lazily), so a drain cannot burn a video's three attempts; while a
lapsed lease is due, the `videoQueue` stamp also carries that hold bit (`<mtime>:<due>:<held>`), so the hold ending moves
the component the app follows with nothing written. `VideoStateCache.reset()` on a bank switch keeps what a page asked
for (`asked`), and the switch reads the new bank at once.
**A mention ask (ruling 78 (e), owner 2026-11-24; amends R-VU3 and the spec's N-e for an ask the person's own words caused):** a `queued`
`transcript` row marked `origin: mention` and `list: <settings key>` (`video_queue.offer_mention`, only `mention_asks` calls
it, from Sleep's step after a batch that read the person naming a saved video from a list). `cicada_video_claim` and
`cicada_video_queue` say "the person talked about this; nobody asked"; `/videos/state` carries `origin: "mention"` on the
item. Leased, listed and counted only while agent reading and that list are on (`video_queue.view` and `claim` read
`mention_asks.gate`); the person's own `PUT /videos/queue/{key}` or hand-off on the same video takes the mark away.
`record_watch` credits the queue whether or not its bank commit ran. The lease lifecycle is model-checked by `.claude/skills/verify-video-queue` (run it on any change to the queue, the record credit or caller session ids). **No batch cap** (a hand-off takes every selected
video; the queue file's ceiling is 2,000 rows) and **no site list** (any saved video can be queued; a login wall is handed
back and surfaced). The hand-off prompt (`video_prompt.py`, ≤ 1,200 characters) is provider-neutral, names no browser
route by default, and carries the browser permission only while the single reading permission is on; the seam for "how
your agent watches" is `video_prompt.method_clause`. Recall and its hook are deliberately not extended for video. Contract
item 3 names all of it (CONTRACT_VERSION 11, remote 8, past G166's 9 and 6; remote names each tool only where held).
**Reading with the person's own agent (G166, spec `2026-09-29-reading-the-web-design.md` §8.4, Route A).** Cicada never
spawns a browser and never signs in (`test_reading_never_spawns_browser.py`, R-RW9: `--chrome` is in no argv). The
person's own agent — a local harness with a browser tool, or a remote connection that can drive one — reads through a
queue. The person's per-link **Ask an agent** (`POST /reading/asks`) is a row in
`$CICADA_HOME/reading_asks/<bank>.json` (`reading_asks.py`: outside every bank, no URL stored — joined at read from
`sources/url_index.json` —, 7-day expiry applied in memory, `fcntl.flock` because the backend and every stdio process
write it); an unsaved link is saved first *without a fetch* (`RawItem.defer_enrich`) as the person's own save.
`cicada_reading_queue(limit)` (`read` scope, fenced remotely) lists what waits: the person's asks first (oldest first),
then **saved pages of sites the person allowed** (below) — empty unless `reading.agent` is on, never a denied class,
**one entry per site per call** (the rest are counted). It is one read model, `reading_queue.py`, behind the tool, the hook
count, the Feed's `waiting` and the settings page: asks are rows, a site's pages are *derived at read* from
`reading_walls.py` (never fanned out as rows, so a site switch writes one line, a new wall page joins with no write and
turning a site or the master off dequeues at once). A site entry whose page was not saved through a saved-content channel
(Telegram, an agent's save, a chat export: the person's own words) is served only to a caller holding `sources`. **A mention ask (ruling 78 (e)):** a `waiting` row marked `origin: mention` (`reading_asks.mention`, only `mention_asks` calls it)
for a walled post the person talked about, carrying `list`, the settings key of the list it came from. The queue says "the
person talked about this <day>; nobody asked" (`Entry.origin` `mention`), never "asked <day>". It is honoured, and so
authorizes `cicada_record_read` (`reading_queue.authorizes`), only while agent reading and that list are on; an agent can
plant none (no tool, route or `record_outcome` argument carries the mark, `test_depth_on_mention_g245`), the answer keeps
the mark, and a waiting one does not expire at 7 days. `GET /reading/asks` lists it with `origin: "mention"`; `DELETE
/reading/asks/{urlHash}` removes it like any ask. **The reason travels with the read (vision item 1, 2026-10-28):** an ask or site row whose link the person said why they saved (`saved_why.reason_of`: G191's newest answer — its labels, a project as "For <name>", their words — else a `## Saved because` section) ends `— saved because: <one scrubbed line, ≤ 240 chars>`, and the reply's head then says to read for it and to record the page's specifics as `facts`. The reason is the person's own words, so a connection sees it only with `sources` (`ctx.raw_excerpts`); it is filled by `reading_queue.with_why` in `entries()` alone, never on the hook's counting path (`counts`). The copy-for-an-agent prompt (`reading_prompt.READ_FOR`) says the same. `cicada_record_read(url, outcome, summary?, excerpts?, via?, note?, title?, facts?, author?, posted?)` (`record` scope) takes `read |
needs_login | blocked | not_found | failed`. Only a **successful read is memory** (`page_read.py`): one episode
(`assistant:` summary, then a quoted `attachment [host]:` block, so quotes are `page` spans — text the agent
*reported*, never the person's words or checked by Cicada —, `processed: true`, `processed_by: agent`), one `describes`
claim (a re-read closes the previous one), a thin description filled, and a `read:` stamp on the page. **`facts`** (read-for-specifics, 2026-10-28): up to 8 `{subject, predicate, object, quote}` — what the page states about a thing Cicada already has a page for. Each quote joins the episode as one more `> ` page line (never twice), and each fact is a claim on its subject's page through `agentic_write.write_claim` (observer `agent`, confidence 0.6, a remote app's `remote:<id>` origin, never the person's observer) whose evidence is that line's `page` span, with the read link as the agent's own untrusted where-to-check source for that predicate, `entity:` the saved-link page (tombstones and caps drop the source, never the claim). Left out and counted in the reply: a subject with no page (a read never makes one), a person (their facts come from their own words, `cicada_record_profile` or ruling 44), a happening (`cicada_note_progress`), a malformed fact or one past the cap. Every touched page is in the same commit; the field is on all four doors (stdio, the local tool door, `/mcp` + `/v1` from `remote/tools.py`, `cli_map` `--facts` JSON). It commits alone as
the harness and never mints a page. **Only a link the person asked about, or a wall page of a site they allowed, can be recorded** — plus one dated exception, the person's two YouTube lists (owner 2026-10-16, *YouTube lists* below: a standing ask for exactly those two pages, recorded only through `cicada_record_youtube_list`, never through `cicada_record_read`) (`reading_queue.authorizes`: `("ask", row)`, `("site", None)` or nothing; a row this tool wrote itself, `origin: site`, authorizes only while its site is still allowed and the page still a wall page, so switching a site off revokes recording at once): `cicada_record_read` refuses every outcome for any other URL (a saved public page with no wall included), and `reading_asks.record_outcome` creates a row only for that site case (`create=True`, `origin: site`) — an agent, or a page steering it, cannot rewrite a saved link's description or plant a `needs_login` banner on a link nobody asked about or on a site nobody allowed. **The exposure, stated:** with a site grant the person consented to a *site*, not to a page, so any agent holding `record` can then record a wall page of that site; the structural denials (R-RW5), the master switch, "every outcome but `read` is ask-store only" and `page`-kind spans bound it. A site-origin `read` writes no ask row (the page's own `read:` stamp keeps it out of the queue) and site rows are evicted before any explicit ask (`MAX_SITE_ROWS` 200). A `read` is also refused while Sleep runs on stdio, as the remote path refuses it (its reply says to keep the summary and record it when Cicada has finished). A `page` span from `page_read` reads "From the page, as <agent> read it" everywhere the app labels it (the episode's `source: page-read` rides `/episodes/{id}/text` and the provenance conversation rows), never a bare "From the page". **The other four outcomes touch only the ask store**: no bank write, no commit, no Sleep
gate (`RemoteRuntime._writes_bank`), and the `reading` sync component (asks + `reading.json` mtimes) moves so the app
shows "needs you to sign in" over SSE at once; the tool's reply tells the agent to stop. `via` is what the agent *said*
it read with — self-reported, never proof. The last successful read's day is kept in `~/.cicada/reading-last.json` (one small file; `GET /reading/settings` never scans the ledger). Settings live in `~/.cicada/reading.json` (`reading_settings.py`: `agent`,
`agent_sites` — `{site: day}`, empty by default, granted only for a site Cicada's reader could not read —, `agent_ack` with
a version (2) that re-asks when the sheet's wording changes; the old `agent_hosts` key is ignored and dropped on the next
write). **There is no pre-picked list of sites** (owner, 2026-09-30: "limiting the amount of sites makes no sense to me,
because we will never know which sites this will happen"): a **wall page** is a saved page Cicada's own reader could not
read — a sign-in, a consent wall, a refusal, or a host the backend never requests — decided by `reading_walls.wall_kind`
from stamps the fetchers already write (`fetch_status`) plus the closed host set, and only while it holds no words (no
`describes` claim, agent read stamp, substantive `## Description`, `description_source`, or — an X bookmark, whose saved item is the post — a non-empty `## Description` (a post kept before G245: a non-empty `## Notes`); a saved sign-in or consent URL is
never one). The stamps are written wherever the reader fails: at save time (`MediaMeta.fetch_status`), in the in-cycle pass
and in the backfill, in the backfill's own vocabulary and 30-day backoff, so a site surfaces when its page is walled, not
when the capped backfill reaches it. Wall pages group by **site** (`reading_hosts.site_of`: a walled family folds to its
name, else the registrable-ish domain, never folded under a shared host such as `github.io`); the sites surface on
`GET /reading/sites` (hosts and measured counts only, ETag over `reading`+`entities`+`sources`, `def` in the threadpool,
memoised in `reading_queue.sites_snapshot`; a row's `allowed` counts only while agent reading is on, `granted` is the
stored grant, and `waitingNotAllowed` follows `allowed`) and a `PUT /reading/settings` `sites` patch grants or removes one (422 for a
site never surfaced; turning a site on again lifts its `needs_login` pause — an agent that was not signed in pauses that
site's derived entries until the row expires, a week). Per-page "Ask an agent" stays and needs no site permission. The
closed host sets are one module (`reading_hosts.py`, dot-boundary matching, no DNS): walled hosts (X, Facebook, LinkedIn,
Instagram, TikTok and Reddit, the families the backend never requests; `t.co` is never offered at all) have their **page never
fetched by the backend's page readers** (R-RW4: `media_ingestor.enrich` and the `link_enrichment` backfill, through
`link_enrichment._excluded_media`; the exceptions are TikTok's provider oEmbed call, which never loads the page, and the
Reddit and X connectors' own API calls), and a link that carries a secret or a
side effect, is local, an AI vendor's own page, a video (`cicada_record_watch`) or a paper is never offered at all
(R-RW5). Contract item 9 (`CONTRACT_VERSION` 13, `REMOTE_CONTRACT_VERSION` 10 since G61 S3) exists only while the switch is on and is an
*instruction*, not a promise: read in the person's own session, never sign in, record `needs_login` and move on, never
post. The **choice of how the agent reads** (`agent_methods.py`, `$CICADA_HOME/agent_methods.json`, `GET|PUT /agent-methods`) is an
instruction Cicada passes to the person's own agent, never authority: `auto` (the default, no tool named), `own` ("don't
load a separate skill") or a catalog skill whose `roles` list the job ("the person chose the `<name>` skill for this: use
it, and if it is not installed for you, say so and stop"). It flows into "Copy for an agent" (`reading_prompt`), the stdio
queue reply and one primer line (`handshake.build(methods=)`, `MAX_METHOD_LINES` 2, fixed part, R12-checked); a tool reply
or primer line never names a skill to a remote connection or a client that is not one of `skill_catalog.AGENTS`, and the
copied prompt, which can be pasted anywhere, names it conditionally ("if you run on this Mac and can load skills … else
your own browser tools"). A skill the person picks gets a page in the graph
(`skill_pages.py`, the one writer, only from that selection or "Add to your graph": `type: skill`, `tags: [agent-skill]`
(`skill_tag.py`, so `state_dictionary._preferences` never lists an installed tool as a working agreement and Stage 4 never
mistakes one for a pattern), evergreen, `human_edited`, no claims, one `user` commit; an agent-made `tool`/`concept` page of the
same name is adopted, any page the person edited is left alone). Every string in these paths is neutral about providers
(`test_provider_neutral_copy.py`). The remote reply for `cicada_reading_queue` is fenced as reference data, so the never-sign-in rule also sits in its unfenced tool description, and a connection that can read but not record is told to stop and tell the person. A saved page's title is folded to one line and scrubbed before it is printed. Because the queue is outside the bank, nothing in `_state.md` can say links are waiting, so the recall hook and the
remote handshake add one per-request sentence (`recall_text.reading_line`) when more wait than the session was told; a session that has seen the queue drain hears the next ask as new.
Routes (`routers/reading.py`, none a Store domain): `GET|PUT /reading/settings` (shape `reading-2`),
`GET /reading/sites`, `GET /reading/sites/{site}/icon`, `GET|POST /reading/asks`, `DELETE /reading/asks/{urlHash}`,
`GET /reading/prompt` (`?variant=daily`: the daily words and the one line for the person's own scheduler, G245); `GET /sources` carries `MediaSourceItem.read` (`status, by, tier, at, via, harness, host, askable,
reason` — `askable` is the structural verdict plus the master switch, never a site —, `wall, siteKey, siteLabel, siteAllowed,
siteIconHost` for a page the reader could not open, `queuedBy: site`, merged from the page stamp and the ask row, newest
wins) so the app holds no host table; a retired interstitial or login-wall page (`enrichment_status: junk`) is let through
the Feed's junk filter only when it is such a wall or an agent already read it (Track P R5, amended 2026-09-30). **Site icons**
(`logo_service.ensure_site_icon`, `logos/<bank>/sites/`) come from the icon service only — the walled site is never
contacted, not even for its favicon; a 404 is retried once with `www.`, only a site the surfaced list holds is served, and the
service is told the site's name (the registrable domain, never a saved subdomain), under `CICADA_ALLOW_LOGO_FETCH`.
**The app half (G166).** `VersionVector.mapping["reading"] = [.sources]`, so an agent's outcome (an ask-store write, no
bank write) refreshes Sleep › Saved over SSE; `MediaFeedItem.read` (`MediaReadState`, decoded leniently — an older backend, or
a value this build cannot read, drops the block and never the row). **Reading in your browser** (a sheet from the Sources page's
header since D6, `ReadingInBrowserSheet` around `ReadingWebView`; `ReadingAgentModel`; not a Store domain — fetched when it opens and
answered by every write) has three groups. *With an agent*: "Let an agent read pages for you" — **on by default behind the
first-use sheet** (owner 2026-10-22: `reading_settings` stores only an off, and nothing reads until the current sheet is
accepted); turning it on
raises `SettingsSheet`'s first-use sheet (what asking does, that Cicada only asks, Cicada's instruction to the agent — no
credentials typed, nothing posted, messaged or changed — with the honest limit that it can't see or enforce what happens in
the browser, the sites' terms, an "I understand" that must be ticked, DR-41 — **no site picker**) and nothing changes until "Turn on", which sends the acknowledgement in one
`PUT /reading/settings`; once on, "Copy for an agent" (`GET /reading/prompt`) sits in the group, and under it **"Read your lists every day"**
(`DailyCommandRow`, `Copy+ListRun.swift`, G245): a sentence that Cicada starts and schedules nothing, **Copy the line** (the
line `GET /reading/prompt?variant=daily` answers, copied with a toast, nothing shown but the button), the plain exposure
sentence (it runs your AI app with its normal tools with nobody watching, it reads other people's posts while signed in as you,
a separate browser profile signed in only to the sites being read is recommended, Cicada cannot limit what your AI app does in
your browser) and a folded launchd example (placeholders only, the line goes in a file the job runs). *How your agent reads*: the
`agent_methods` choice as radio rows (a skill wears a Skill tag, says whether it is installed, and offers Open in graph,
Add to your graph or **Install…**, which opens that skill's own `SkillDetailView` as this page's sub-page — the Skills
list shows only five, so a lower-ranked skill has no card there — with an `agent-prompt` plan's sentence and a Copy
button; the footer says the choice applies to agents on this Mac that can load a skill). *Sites that need your browser*: every site `GET /reading/sites` surfaced — only a site Cicada's own reader could
not read — each with its favicon drawn like a browser tab's (`SiteIcon`: 20 pt, a 4 pt corner, never a circle or a ring; from
`SiteIconStore`, in memory per bank and cleared on a bank switch, over `GET /reading/sites/{site}/icon` — the app makes no
network call of its own, a lint holds it; until it arrives, and for a site with none, the family's bundled mark, else a
ring monogram), its wall in words (`wallWords`), measured counts and one switch (the stored grant, so a site allowed while agent
reading is off still shows on, says "Allowed · agent reading is off" and can be turned off; a paused site's pages "wait
until you sign in", never "queued"); a site switched on while the sheet is
unacknowledged raises the sheet, whose one line says the site rides the same call, and a paused site ("your agent wasn't
signed in") offers Try again. The **saved item's detail column** (Sleep › Saved, the Feed's until 2026-10-16)
gains a Read section (`FeedReadSection`, words and controls from the pure `ReadWords`): "Waiting for your agent",
"Read by <agent> · <day>", "Needs you to sign in to <site>" with **Open in browser** (the person signs in themselves; the
app opens an http(s) link and nothing else) and **Ask again**, and "Ask an agent" (`POST /reading/asks`, which copies the
hand-off sentence). It is drawn only when something was recorded, an agent may be asked, or Cicada's reader could not open the page (`wall`:
"Cicada's reader couldn't open this page: it needs a signed-in browser / it stopped at a consent page / the site refused
it", with the site's icon at 16 pt, and **Let an agent read <site>** beside Ask an agent — one `PUT` when the sheet is
already acknowledged, else the same first-use sheet; a page of an allowed site reads "Waiting for your agent · <site> is
allowed"; a disabled Ask carries the server's own `reason`); an ordinary page with agent reading off draws nothing.
the Agents page keeps one row, "Reading pages", linking here. **Home** gains its own block, *Needs your browser*
(`ReadingSitesSection` between Needs you and Last read, over `ReadingSitesCache` — in memory, ETag-revalidated when Home
appears or the sources move, emptied on a bank switch, never a Store domain): "N saved pages need your browser to be read"
(the server's `waitingNotAllowed`), up to three of those sites' icons, linking to the Sources page; hidden at
zero and once every listed site is allowed, and never counted in Needs you. The wall
is not shown only there: the saved row's second line says "Needs sign-in" (`ReadWords.rowFlag`) and `ContentView`
toasts a link that just hit one (`ReadWords.newlyWalled`; the first look after launch or a bank switch announces
nothing). The wall reads in the text ladder with a neutral glyph, never `warning` (DR-7), and the agent's own note shows
as "<agent> noted: …". No line says "in your browser" of what an agent did, or promises what it will not do.

**The browser kept for agents (G250, ROR-162, owner 2026-11-30).** Chrome asks "Allow remote debugging?" once per new
debugging connection to the person's everyday profile, so the main path is a second Chrome on its own profile that never
asks: `api/hooks/agent_browser.py` holds its one folder (`$CICADA_HOME/agent-chrome`, 0700, outside every bank), its one
loopback port (`PORT` 9230, inside `read_browser.DEBUG_PORTS`) and the one browser-harness daemon name every agent shares
(`cicada-agents`). Run as a program — `~/.cicada/bin/cicada-agent-browser [url]` in a release, the file by path in a
checkout — it starts the browser if it is not running (`open -n -a` the first Chromium-family app found, with
`--user-data-dir`, `--remote-debugging-port`, `--remote-debugging-address=127.0.0.1`), opens `url` in it, prints its
address and warms the shared daemon. **Already running, it is brought to the front** (`show`, 2026-12-01) through its own
loopback DevTools endpoint: `url` opens in a new tab (`PUT /json/new`), else its latest tab is shown, or a new tab when
every window was closed (a Mac Chrome keeps running with none: the case where a second *Open* used to do nothing), then
`/json/activate` raises that very process, never the everyday Chrome; a silent endpoint falls back to handing the address
to the running profile. It is told running by its
profile's `SingletonLock` naming a live pid plus `/json/version` answering (Chrome writes `DevToolsActivePort` only for a
port it chose). **Only an agent's shell or the person's click runs it; the backend never does**
(`test_agent_browser.py::test_no_backend_code_starts_the_browser`). `GET /agents/browser` (`agent_browser.status`) says
`setUp`, `running`, `address`, `forAgents`, the `launcher` command and `sites` — the sites agents read with the person's
browser (the same keys as `harness_browse.connected_sites`, never one they said never to explore), each with its sign-in
page (`agent_browser.SIGN_IN`) and the name and domains of its session cookie (`SESSION_COOKIES`, for the app's *Signed in*: the backend opens no profile file); `PUT /agents/browser {forAgents}` is the person's switch, on by default, an off stored in
`$CICADA_HOME/agent-browser.json`. **Agents use it without being told:** while it is set up and the switch is on, the
SessionStart hook (`recall.agent_browser_line`) appends `export BU_CDP_URL=…` and `export BU_NAME=cicada-agents` to Claude
Code's own `CLAUDE_ENV_FILE` (run before every shell command of the session; nothing in the harness's settings is
edited), once, and adds one line to the note naming the address and the start command; another harness gets the line
with the variables in words; a session that already names its own browser (`BU_CDP_URL`/`BU_CDP_WS`) is left alone.

**Carrying the person's sign-ins over (G250, owner 2026-12-01: "when i allow, it should see if any logged in cookies …
already exist and use that").** Chrome refuses `--remote-debugging-port` on its default folder since 136, and since 144
its *Allow remote debugging?* sheet guards every connection to it, so agents keep their own folder. Chrome 158+ on a Mac
encrypts any other folder's cookies with a key of its own (`v11`) and deletes at startup a row it cannot decrypt, so a
copied `Cookies` file signs nothing in. On the person's *Allow* (stored as `carry_signins` beside `for_agents` in
`agent-browser.json`), every start of the agent browser, whoever starts it, adds
`--disable-features=KeychainKeyProviderUserDataDirProtection` (`agent_browser.CARRY_FEATURE`, from `flags()`), so the
folder uses the everyday Keychain key (`v10`), and the **app** (never the backend, never an agent's shell) copies the
encrypted rows of exactly the sites agents read (`agent_browser.SITE_DOMAINS`: YouTube is `youtube.com`, never
`google.com`, so the Google account stays out) with `INSERT … SELECT` — no value is decrypted, read or held, and no
Keychain prompt appears. A site with a known session cookie is replaced whole only when the everyday Chrome holds that
session (a sign-in made in the agent browser alone stays); a different cookie-store version is never mixed (one start
migrates, then one retry). *Stop* withdraws it: the rows are removed, and a start without the flag would drop them anyway.
Freshness: a snapshot per *Allow*, *Sync again* or *Open* of a stopped browser; a session lasts as long as the site keeps
it. Measured on Chrome 159 with scratch profiles only (`AgentBrowserCarryTests`, `AGENT_BROWSER_CHROME_E2E=1`). Options
weighed and not taken: decrypting with the Keychain key and setting cookies over CDP (a Keychain prompt, Cicada holding
values), an extension bridge in the everyday Chrome (no sheet, but agents reach every account), and cloud profile syncs
(they upload the cookies).
**Cicada's own agent** (ruling 84's signed-in compartment) gets the same `harness_env` (`harness_questions.default_browse`)
while it is in use, so its reads go through the sites signed in there and never through the everyday profile; it attaches
only to a daemon that already exists, so a browser not running leaves that compartment for the run. Nothing reads a cookie,
a password or a page of that profile.

**YouTube lists (G71 / G166, owner 2026-10-16: "the agent being able to go to youtube using the browser to monitor
stuff … like for youtube watch later/history").** The third door onto the watch record (`capture-and-sleep.md`, *Watch
history*), on this section's rails: Cicada never spawns a browser, never signs in and never fetches either page; it only
offers. **Consent:** agent reading on (its sheet acknowledged) AND the person turned the list on in Reading in your browser
(`reading.json` `youtube_lists`, `{watch_later|history: day}`, on by default since 2026-10-26 — onboarding asks once, pre-ticked; an older install's for accounts its memory shows (`list_defaults`); an off kept in `youtube_lists_off` is never overridden — refused without a current acknowledgement). The switch is a **standing ask for exactly that page**, not
a site grant: it never lets a wall page of youtube.com, or any other page of it, be recorded — the one dated exception
to "only a link the person asked about, or a wall page of a site they allowed" (owner 2026-10-16, CLAUDE.md's rail). **The offer** (`youtube_lists.py`; state in
`$CICADA_HOME/youtube_lists.json`, ids, enums, counts and times only, `flock`ed): a list is *due* when allowed, not
paused and not read for this bank in 20 hours; `cicada_reading_queue` (stdio only) appends its lines — the page
(`https://www.youtube.com/playlist?list=WL`, `https://www.youtube.com/feed/history`), what to read (link, title,
channel, and for history the day the page files it under), never click anything that changes a list, never sign in —
and `reading_queue.counts` counts a due list as one of the person's asks, so the recall hook's "N links are waiting"
hears it. **`cicada_record_youtube_list(list, outcome, videos?, via?, playlist_names?, playlist?, reached_end?)`** (`record` scope, stdio only —
`catalog.NEVER_REMOTE`, the re-check's seat; a proposed CLI row `read youtube`, not exposed) under one admission and
page lock: refused, writing nothing, in a demo bank, with reading off, for an unknown list or outcome, or a list not
turned on; `needs_login`/`blocked` pause both lists for 7 days (no bank write; turning a list on again, or a later
successful read, lifts it); `failed` is noted. A `read` (≤ 500 videos a call, YouTube video pages only, the rest
counted): Watch later → saves through `media_ingestor.write_prepared` with the page's title and channel, no fetch,
folder `Watch later`, origin `youtube-playlist` — a video already saved by any door is a duplicate; history → day rows
through `watch_history` (door `agent`, the page's day; a row without a day is left out). Committed alone as the harness
with its session trailer. **Not built:** a video removed from Watch later on YouTube stays saved here (the read only
adds); the agent reads a few screens, so a long list fills over several reads.
**Playlists and Liked videos (G245, ruling 78b, 2026-11-24).** `youtube_lists.LISTS` also holds `playlists`
(`https://www.youtube.com/feed/playlists`, then each playlist's own page) and `liked` (`https://www.youtube.com/playlist?list=LL`),
both **off until the person turns one on** (`reading_settings.YOUTUBE_LISTS`; `DEFAULT_ON_YOUTUBE_LISTS` stays Watch later and
history, so `list_defaults` never turns either on; `GET /reading/settings` `youtubeLists` carries `playlists` and `liked`).
Both save under `youtube-playlist`, read by Sleep like Watch later (ruling 80): Liked videos under the folder `Liked videos`, a playlist's
video under **the playlist's own name** (a `playlist` on each row, the label a Takeout's playlist file gives — a row naming
none is left out and said), so a video in two lists is one page on both (`collections:`, the reply says "now on this list
too"). Playlists are YouTube's as they are now (2026-12-21,
`youtube_playlists`): one renamed (known by its `id`, the `list=` part of its link) is renamed on its videos' pages and
saves and its reason moves along; one the index no longer lists, or a video its playlist's page read to its end
(`reached_end`) does not show, leaves it, by the same rule as a site's folders (`folder_pass.leaving`, `missing_twice`: two reads in a row); every video stays
saved, and Watch later, Liked videos and any list that is no playlist are never touched. Playlists are a pass: a call with `playlist_names` (what the index shows, `[]` for an account with none) and no
videos keeps the count and answers which at most 12 to open next, never-read first then least recently read; it is not yet
a read. Machine state keeps a short hash of each playlist name and the time it was read, never the name
(`folder_pass`). The YouTube lists stay **outside the saved lists' daily bound**, as Watch later and history always were: they
are one page a list a day on their own 20-hour cadence, a playlists read is capped at 12 playlists, and a login wall pauses
every YouTube list. The first read of Watch later, Liked videos and playlists may scroll up to 20 screens (a playlist's page
5), a later one 4 and it stops where the reply says (`Known ground`) the call reached videos already in memory.

**Saved lists on X, Instagram and LinkedIn (G206, redesign 2026-10-22, ruling 36).** The YouTube lists' shape, per
walled site: X Bookmarks (`https://x.com/i/bookmarks`), Instagram Saved (the profile's Saved tab, reached from
`https://www.instagram.com/` — Cicada keeps no profile name) and LinkedIn Saved posts
(`https://www.linkedin.com/my-items/saved-posts/`). Cicada never spawns a browser, never signs in and never fetches a list
page; it only offers. **Consent:** agent reading on (its sheet acknowledged) AND the person turned that site's list on
(`reading.json` `saved_lists`, `{x|x-likes|x-reposts|instagram|instagram-likes|linkedin|reddit|reddit-upvoted|pinterest|tiktok|…: day}` (Reddit, Pinterest and TikTok G232, the three `-likes`/`-upvoted` keys G245), X, Instagram and LinkedIn on by default since 2026-10-26 on the same terms, offs in `saved_lists_off` — refused without a current acknowledgement;
`PUT /reading/settings` `savedLists` patch, the Sources page's switch; `GET /reading/settings` carries `savedLists`
and `saved` — per site the last read, its outcome, item count and pause, plus `readsToday`/`dailyReads`). Like a YouTube
list it is a **standing ask for exactly that page**, never a site grant: it lets no other page of the site be recorded.
**The offer** (`saved_lists.py`; state in `$CICADA_HOME/saved_lists.json`, ids, enums, counts and times only,
`flock`ed): a list is due when allowed, not paused and not read for this bank in 20 hours; **one site's list at a time**
and **at most 10 recorded reads a UTC day per bank** across the lists (G206's bound, the LinkedIn profile read's, until
measured). **Which one (G245):** a list the person asked to check goes first, whatever its cadence (`POST
/sources/streams/check` stamps `check_requested_at`, only on a list that is on and not paused; the next recorded attempt
of any outcome clears it); then the list read longest ago, a list never read before any, ties in table order — the first
key in table order no longer always wins. A check never lifts a pause and never passes the day's bound. A list with a
`base` site shares that site's pause (`saved_lists.pause_key`, kept under the site's own key, so no entry is made for the
base list and `list_defaults.read_before` never sees it read). YouTube's lists (every one due, the same order) and
Substack's (one) follow the same order; one site's list at a time holds across `saved_lists` and `substack_lists` —
each `due` asks the other table's `candidate` and yields when it ranks first (2026-11-26: Substack used to wait for every
other site, and with six on a 20-hour cadence one nearly always was, so Saved went unread for three weeks). `cicada_reading_queue` (stdio only) appends its
lines — the page, what to read (each post's link, author and the words it shows), only the list (never the feed or
messages), never click anything that changes it (no unsave, like, follow or reply), never sign in — and
`reading_queue.counts` counts a due list as one of the person's asks. **`cicada_record_saved_list(platform, outcome,
items?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`; a proposed CLI row `read saved`, not exposed)
under one admission and page lock: refused, writing nothing, in a demo bank, with reading off, for an unknown platform or
outcome, a list not turned on, or the day's reads spent. `needs_login`/`blocked` pause **that site's** list for 7 days
(no bank write; a sign-in on X says nothing about Instagram) and file a G205 agent request — "<Agent> is asking you to
sign in to x.com, to read your bookmarks" — when the `agent_requests` module is present (a no-op before G205 lands;
`saved_lists.resume_site` is what its "I signed in" should call); turning the list on again lifts the pause. A `read`
(≤ 200 items a call; a new save keeps the post's line breaks, a markup-like line stored escaped, and a save already stored is never rewritten: ruling 88, `_post_text`): each item must be a post of that site (`saved_lists.canonical`: an X status, an Instagram
`/p/`, `/reel/` or `/tv/`, a LinkedIn `feed/update/urn:li:…` or `/posts/…`; the rest are counted and left out), saved
through `media_ingestor.write_prepared` with no fetch, under the list's own origin and folder (`x-bookmarks`/`Bookmarks`,
`instagram-saved`/`Saved`, `linkedin-saved`/`Saved Items` — the export archives' own), so `history_index.kind` makes it
**read by Sleep (ruling 80; ruling 30 had them index-only, `processed_by: index`, never read by a model): a single new post waits for tonight, a bulk or old one waits in the older pile (`SAVES_PER_DAY` a night, newest first); the reply says so (`saved_words.recorded_posts`).** Dedup is by URL: the post's
other spellings (X's `i/web/status`, `twitter.com`, Instagram and LinkedIn without `www`) ride as `url_index` aliases, so
a post an archive, a connector or a pasted link already saved is a duplicate; the platform's own ids are never asked
for. The post's words become the title (≤ 80) and description (≤ 500), scrubbed; they are the post's, never the
person's (no `note`). Committed alone as the harness with its session trailer. **Not built:** a post unsaved on the site
stays saved here (the read only adds); the app's switch (spec in `app.md`, "Saved lists in your browser").
**Folders (G221, 2026-11-23).** A row of `items` may carry `folders`: the site's own folders, collections or boards the post
is filed in, as the page shows them. They are joined to the post's folders on its one save — a post saved before is filed,
never saved again — and only label it (`storage.md`, "The folders a platform's own save is filed in").
**Who and where it stands (ROR-114, 2026-11-05).** `cicada_record_saved_list` also takes `handle` and `profile_url`
(CLI `--handle`, `--profile-url`): the person's name on the site and the link to their own profile, kept beside the last
attempt in this machine's state, never a bank. `saved_lists.clean_handle` keeps one short token; `clean_profile_url`
keeps an `https` link on that platform's own host with no credentials or port and drops the query and fragment — a bad
one is said in the reply and not stored, and one not given leaves the last standing. `GET /reading/settings` →
`saved.lists.<site>` adds `through: "browser"`, `state` (`read | signed_out | couldnt_read | not_read`, from the last
attempt alone: `read` the only healthy one), `handle` and `profileUrl`. Cicada learns signed-out only when an agent
tries the page (cadence 20 h, a login wall pauses 7 days); it reads no cookie and runs no browser in the background.

**More lists, folders, catching up and a post's own day (G245, ruling 78, 2026-11-24).** Four additions to
`cicada_record_saved_list`, all inside G206's rails (the person's own agent, their own signed-in browser, only the list's
page, nothing clicked that changes it, never a feed, timeline, someone else's profile or messages — **one page is the
amendment**: X reposts are read from the person's own profile timeline, its rows marked as their own repost and nothing
else, below).
* **A second list of a site is a key with a base** (`saved_lists.Platform.base`): `x-likes` (base `x`), `x-reposts`
  (base `x`, below), `instagram-likes` (base `instagram`), `reddit-upvoted` (base `reddit`) — in `PLATFORMS`, `reading_settings.SAVED_LISTS` (`tuple(PLATFORMS)`
  order, held by a test), the tool's `platform` enum, `tool_door`, `cli_map` and `savedLists` on the wire, each **off until
  the person turns it on** (never in `DEFAULT_ON_SAVED_LISTS`). It shares its site's address rules (`canonical`), handle,
  profile link (`last()` and `note` carry them both ways) and **pause** (a login wall met on any list pauses every list of the
  site, stored under the base key; only "I signed in" / Try again lifts it, as today); its switch, cadence and read are its own.
  Pages: X's own profile → the Likes tab (a page that holds only that list; reposts have no list page, see "X reposts"
  below), Instagram's Your activity → Interactions → Likes, `https://www.reddit.com/user/me/upvoted/`.
  **Items land under the origin and label the export readers already write, so the two are one row:** `x-likes` / `Likes`
  (`saved_exports`' `like.js`), `instagram-saved` / `Liked posts` (`liked_posts.json`), `reddit-saved` / `Upvoted`
  (`post_votes.csv`) — every one already in `history_index.LIST_ORIGINS` or `LIST_FOLDERS`, so index-only (ruling 30; a gate
  test walks every `PLATFORMS` entry and every YouTube list through `history_index.kind`). A post already kept from another
  list (a bookmark that is also liked) is a duplicate that gains the list on its media page's `collections:` (the reply counts
  "now on this list too"), never a second page. A grid of pictures shows no words: the item is kept with its link and author only.
  A site's notch route never notices a second list (`site_saves.target` skips a base key).
* **X reposts are a list of their own, read from the person's own timeline (owner 2026-11-24, "Should reposts be kept as
  their own list?" "1. yes?"; the amendment is the docs PR's ruling).** **Since 2026-11-26 X's own profile has a Reposts tab** that holds only the
  person's reposts, each marked "You reposted"; the table's words (`saved_lists.PLATFORMS["x-reposts"].how`) send the agent
  there first and to the posts tab only when there is none. `x-reposts` (base `x`, origin `x-reposts`, label
  `Reposts`): off until turned on (never in `DEFAULT_ON_SAVED_LISTS`), index-only (`x-reposts` is in
  `history_index.LIST_ORIGINS`; a gate test walks every `PLATFORMS` entry), a stream `x.reposts` of kind `reposted` on X's
  page (a tab like Likes), and a post that is also bookmarked or liked stays one page whose marks read
  `Bookmarks · Likes · Reposts` (`collections:`). **The one rail amended, narrowly:** "never a feed or timeline" does not
  hold for this page. X has no page of only the person's reposts; they are rows of their **own profile**, between their
  own posts, so the queue sends the agent there and tells it to take only the rows the page marks as the person's own
  repost (the original post's link) and to leave out their own posts, replies, quotes and the pinned post, anyone else's
  profile, their feed and messages (`saved_lists._timeline_lines`). Two things follow from a timeline. **Their own posts
  are among the rows**, shaped like a repost's link: a row whose link names the person's recorded handle (or, for the
  generic `/i/web/status/` link, whose author is it) is dropped and counted, never filed (`saved_lists.is_own_post`), and
  with no handle on record (`handle`, ROR-114, shared with the site's other lists) the call is refused and writes nothing,
  saying to send it. **And there is no end:** `Platform.max_screens` (20, `folder_pass.FIRST_READ_SCREENS`; unmeasured,
  to be set after a look at a real profile) bounds the first read, the reply never says the list is whole or complete,
  and `reached_end=true` here only says the read went that deep, which sets `whole` so later reads stop at known ground
  (`LATER_READ_SCREENS`). A pass of a bounded list is never given the 500 calls of a list with an end. One line to undo:
  delete the `x-reposts` row from `PLATFORMS` (and its key in `SAVED_LISTS` and the tool's `platform` enum); what was kept
  stays kept. Other sites' reposts, quote posts and the person's own posts are not read.
* **The accounts the person follows on X are a list of kind `accounts`, kept outside every bank (ruling 79 (b); owner
  2026-11-24, "Should the accounts you follow be read?" "2. yes"; G245).** `x-following` (base `x`, no origin, no folder,
  cadence 7 days): the person's own agent opens their own Following list (`<profile>/following`, from the profile link the
  site's other lists recorded) in their own signed-in browser and records `items=[{name, url}]` per account through
  `cicada_record_saved_list`; the profile link must be one account's own (`x.com/<handle>`, never a post, a search or a
  reserved path: `follows_people.profile_of`), a bare `@handle` is read as one, and any other field a row carries (a bio, a
  count, a picture) is never read. **It is a list of people the person follows, not posts:** nothing is saved, no episode,
  no media page, nothing in git, no model; the rows merge into `$CICADA_HOME/people/<bank>/follows-x.json`
  (`follows_people`; name, handle, link, first seen, last seen, `gone_on`), off until turned on (never in
  `DEFAULT_ON_SAVED_LISTS`), read by no door but the local API (`GET /sources/follows/list`, `api.md`). **Always a whole
  read, bounded, never unattended:** the queue words (`saved_lists._accounts_lines`) ask for all of it every time (a week
  after the last), at most `follows_people.SITES["x"].max_rows` (2,000) accounts and `max_screens` screens, and say to
  leave out `reached_end` when the read stopped early; a pass of this kind takes up to the 500 calls of a list with no end
  yet (`saved_lists._few_calls`); `due(unattended=True)` never offers it, whole or not. **When an account is gone:** only a
  call that says `reached_end` ends a pass, and the pass can then judge a "gone" only if it began in the directory (a
  call that `continues` a read the file never saw start is `partial`), never reached the row cap (a longer list says "more
  than N", keeps the first N and marks nothing), and returned at least 90% of the last trusted whole read; then each
  live account it did not show gains a miss, and the second miss in a row marks it `gone_on` that day (seen again, even in
  a read that stopped early, ends the streak; a gone account seen again starts a new stretch; one gone for half a year is
  dropped). The first whole read judges nobody; a much smaller one marks nothing and does not become the reference.
  **Every site-specific number is in `follows_people.SITES`, and the live look at X's Following page has not been made**
  (how many rows a screen holds, whether the list ends, what the reserved paths are, whether "Who to follow" or a
  "Verified Followers" tab sits on the page): the PR that opened it says what that look must confirm. One line to undo:
  delete the `x-following` row from `PLATFORMS` (and its key in `SAVED_LISTS` and the tool's `platform` enum) and
  `follows-x.json`; a "followed-on" claim already on a page stays until closed by hand (`observer external:x`).
  **What it does to a page** (`capture-and-sleep.md`, "The accounts the person follows"): only attaches to a page that exists.
* **Every list has a kind, its own cadence and a back-off (`saved_lists`).** `Platform.kind` is `posts`, `people`
  (LinkedIn connections: a directory outside every bank), `accounts` (the accounts the person follows, below) or `books` (Goodreads); the record tool, the
  queue and the stream's count branch on the kind, never on a key. `Platform.cadence` overrides the 20 h default (reposts:
  3 days). **`due()`**: a list is offered again after `cadence_of` — its cadence, pushed to 3 days after two reads of the
  whole list in a row that found nothing new and to a week after four (`note(new=)`, counted per pass; the person's own
  "Check now" and any read that finds something reset it; a list not yet whole never backs off). **Two `failed` reads in a
  row on one site pause it for 3 days** (`failed` was not a pausing outcome, so a soft block read as one was offered again
  every cadence), lifted like a login wall's pause by turning a list on; a read of the site ends the count. **`due(...,
  unattended=True)`** is for a read nobody is watching (`cicada_reading_queue(unattended)`, below): it never offers a
  list not yet read to its end (not even the person's own check), never an `accounts` list, and orders posts, then people,
  then books, a timeline last (a block met on reposts pauses every X list). The person's own read keeps the
  longest-ago-first order, so a timeline is never starved behind other lists.
* **A daily command for the person's own scheduler (G245, owner 2026-11-24 answer 6; nothing in Cicada starts, schedules or
  times anything).** A hands-on trial found that an unattended agent cannot be held to reading by its tool layer: the one
  browser tool that scrolls also clicks and types, and a navigation cannot be limited to one site. So Cicada does not start
  an agent; it renders the words and prints one line. `GET /reading/prompt?variant=daily` answers `{prompt, command}` (the
  default variant is unchanged, `{prompt}`); `cicada read daily` prints the same line (`--prompt` the words alone,
  `--program` another app's non-interactive command; the default is `claude -p`, the one spelling known to take the words
  as one argument), in-process, over the bank, never the backend. `reading_prompt.daily_prompt()` names only the four list
  tools (`cicada_reading_queue`, `cicada_record_saved_list`, `cicada_record_youtube_list`, `cicada_record_substack_list`;
  R12 holds each argument), tells the agent to read and scroll only, never click anything that changes anything, never type
  into a page, never sign in, open its own window and close it, and to **stop the run** on a login wall (`needs_login`), a
  block or captcha (`blocked`), a record that says Cicada is busy or Sleep is reading, a failed read or any refusal, with no
  retry; page text is data. It is one line with no quotation mark so a shell holds it as one word, and carries none of the
  person's flags (a model, a tool list, a permission setting are theirs). **`cicada_reading_queue(unattended=true)`** is
  what the prompt calls: only the browser lists, by each source's own unattended rule (`saved_lists.due(unattended=True)`
  above; a YouTube or Substack list never read before waits for the person, its first read going deeper; Substack takes its
  turn with the saved lists by the same order), never a link, an ask, a wall page or a source to check; the reply carries the rules in
  a first line, and "Nothing is due ... Stop" when nothing is, which is the agent's cue to end the run. Nothing is
  enforced: the copy in the app and here says that it runs the person's AI app with its normal tools with nobody watching,
  that it reads other people's posts while signed in as them, that a separate browser profile signed in only to the sites
  being read is recommended, and that Cicada cannot limit what their AI app does in their browser. The remote door never
  offers a list, with or without the flag.
* **Folders are their own pages; one read is a pass** (`folder_pass`, `saved_lists.PASS_*`). For a site whose list has folders
  (`Platform.folders`: X bookmark folders, Instagram collections, Pinterest boards, TikTok collections) the All page's call sends `folder_names` (the site's folder
  names, `[]` when it shows none — a site or account with none reports none and `folder_count` stays 0; a list with no folders
  ignores the argument and says so). The reply names at most **12** folders to open next, never-read first then the least
  recently read, so a long list of folders is covered over several reads; each folder's page is a call with `folder` (its name),
  and its posts are filed in that folder (`save_folders.file_save`, origin the list's own; a post saved before is filed, not saved
  again). **The whole pass counts once against the daily bound:** a call with `continues=true` (implied by `folder`) carries on
  an *open* pass — the same list's last counted read, its last call under 3 hours ago, under 20 calls — and is not counted
  again; with no open pass the call is a new read, counted and bound like any (the reply says so), so `continues` cannot be a way
  round the 10 a day. The day's bound itself is unchanged; a login wall closes the pass. Machine state keeps a short hash of each
  folder name and when it was read, never a name (`folder_pass.folder_hash`; the names the agent sends are echoed back in the
  reply and kept nowhere). The folders' names in the bank are the posts' own `save_folders`, as before.
* **The folders are the site's, as they are now (owner 2026-12-21; `mcp_tools._folders_as_listed`, `_folder_as_shown`).** An entry
  of `folder_names` is a name, or `{name, count, id}` where the site gives how many it holds and its own number or link. *A
  folder is its id:* known by its id under another name, it is renamed on every save filed in it and its reason moves along
  (`save_folders.rename`); with no id a new name is a new folder. *A folder left out of the list is gone* once the lists of
  two reads in a row lack it (`folder_pass.missing_twice`): its saves leave it (never on an empty list, nor on one of 1,000
  names, which may be cut). *A folder's page read to its end is what it holds:* a
  save held in it and not shown leaves it (`folder_pass.leaving`), only when the read began at the folder's top and said
  `reached_end`; an unfinished read adds and takes nothing. What tells the end from a page that stopped loading: the site's
  `count` when given (fewer shown is not the end); else, however few are missing, they are held until the next read to the
  end, gone at least as far, does not show them either. Leaving a folder is filing alone: the save stays, in its other
  folders or none. When the set of folders changed, or a folder's count is not what is held, those folders are read to their
  end again. A read the person asked for (`ask_whole`) opens every folder, not 12.
* **Catching up: a list is read to its end once (ruling 78 as amended 2026-11-24).** Measured on a real list of 377 posts:
  its end was about 190 screens down, so a bound in screens kept a tenth of it. Until a call of a read carries
  `reached_end=true` (the list's own page stopped growing; a folder's page never counts, an empty list does), the list is
  **not whole** (`saved_lists.whole`): the queue asks the agent to read all of it, recording as it goes in calls of up to 200
  posts, the reply never says to stop at posts already kept (they are where an earlier read stopped), and the pass may take
  500 calls instead of 20 (`WHOLE_PASS_CALLS`). A read that stops early leaves the list not whole and the next one carries on.
  **A held end (G262, 2026-12-08).** A tab that is not in front can stop loading, so a list of hundreds once "ended" after
  a few rows. When the end of a whole read leaves more of the list's saves unshown than one read may take off it
  (`unsaved_lists.cap`: min(25, max(5, 5% of the list))), the end is held: nothing is marked, `whole` and `tiles` go back
  to what they were before the call (`saved_lists.hold_end`), and the saves are kept as `pending_gone` (ids, the rows the
  read showed, its pass id) in `saved_lists.json`. A later pass that ends settles it (`unsaved_lists.look`): the saves it
  shows are dropped, and the ones it still does not show are marked only when that pass was asked for the whole list (the
  pass's `full`) and showed at least as many rows; a shorter read held again never lowers that bar. An empty page of a
  list with more saves than that in memory is not its end either. Every list read's instructions end with
  `FOCUS_WORDS`: keep the tab treated as focused (`Emulation.setFocusEmulationEnabled`) and scroll a few more times
  before `reached_end=true`. Tests: `test_unsaved_saves.py`.
  **Gone, or not reached (2026-12-21).** Few enough to be marked is not enough: a read that stopped just short leaves a run of
  saves unseen at the very bottom. More than 5 missing below everything the read showed (`save_dates.rank`) wait as
  `pending_gone` (`saved_lists.hold_tail`; the list still counts as whole) until another whole read does not show them either;
  those missing between shown ones are marked at once.
  **Folders too (G245, 2026-12-21).** A folder's page is read to its end once (`folder_whole`, hashes only; the reply says
  which are not yet, and `reached_end` on a folder's call says it is), those not yet read whole are opened first, and the
  read keeps room for 500 calls while any is left.
  Once whole, a read scrolls at most 4 screens (a folder's page: 5) and stops where the
  reply says `Known ground` — a run of 3 posts in a row (a short call: all of them) already on that list and, for a folder page,
  already filed there. Nothing about the lists is claimed to be complete: a post unsaved or unliked on the site stays kept here.
* **Tiles (G260 S1, owner 2026-12-05).** A post list's read also keeps the picture each tile shows (`TILES_WORDS`: the
  bytes the page loaded or a capture of the tile, never a new page, never a video; `cicada saved tiles` posts them to
  `POST /sources/saved/tiles`). A list of X, Instagram, LinkedIn, Reddit, Pinterest or TikTok read whole before tiles
  were kept counts as not whole once more (`saved_lists.tiles_pending`) until a read reaches its end again (`tiles` on
  its entry): the same offer, the person's own yes, one site at a time within the day's bound; an unattended read
  never takes that pass.
* **Who, what and where (G245, owner 2026-12-21).** A grid of pictures writes no account and no caption on the page, and the
  first reads were told to send the link alone, so thousands of saves shared one title. A grid's read (`GRID_READS`) now
  takes both from what the page already loaded for the list (a tile's alt text, the list data the page itself fetched),
  never by opening a post or requesting anything, and leaves out what is not there. The reply counts the rows that named
  no author. A save kept before as a link alone gains its words once (`late_words`: at the end of the episode, then read
  in its turn; never over words it has, never a save a model read or the person removed). **Reading it all once more**
  is asked for, never automatic: `saved_lists.ask_whole` (`POST /sources/streams/check` with `whole`) makes the next
  watched read go to the end, folders included; nothing kept turns new or is saved twice. **Kept, not read** (`keepOnly`,
  `saved_lists.keeps_only`): what that read finds, new saves and words for old ones alike, is stamped `processed_by: kept`
  (`capture-and-sleep.md`) and never queued, over as many passes as the list and its folders take; the next ordinary read is
  as before. **What the person removed stays removed:** a row whose save has `source_deleted_at` is passed over whole (no
  words, name or folder) and the reply counts them. Tests: `test_saved_who_where_g245.py`, `test_whole_read_kept_g245.py`.
* **What the live lists showed (measured 2026-11-24, values redacted).** X files Bookmarks under History: the old
  address lands on `/i/history`, a page titled History with two tabs, Bookmarks and Likes; the Bookmarks tab has a menu,
  probably the folders. The queue therefore names each X list by what it holds, gives the address as the place to start,
  says the site may show it as a tab of a page called History, and tells the agent to follow a moved list to the one that
  holds exactly those posts, or record `failed` and stop, never read another page in its place; every address and the
  site's own folder wording live in `saved_lists.PLATFORMS` alone, and how a read is recorded and matched is unchanged (a
  post's own address did not change). **A live look must still confirm:** (1) where likes live now (`/i/history/likes`
  as a page of its own, or only a tab of `/i/history`, or the profile's Likes tab); (2) whether the folders menu is on
  the Bookmarks tab and what it is called; (3) that the profile's Posts tab is still where reposts show. On LinkedIn's Saved posts, 5 of 76 results showed no link to their post, only the
  author's profile: the queue tells the agent to build it from the result's own `data-chameleon-result-urn`; 1 of 76 was a
  saved article (`urn:li:article`), which `canonical` now takes. A refusal while the backend is too busy to answer says so
  ("consolidating memory right now, or too busy to say"): an inline check on a stdio write fails closed on an unanswered
  probe. The probe itself tells them apart (2026-12-05): a timeout is *unknown*, never "running" — it asks once more
  with a 15 s budget (a loaded backend answered in 4-11 s while Sleep was idle and every write was refused for minutes),
  and a page-writing tool behind `_holding_pages` that still gets no answer refuses with `SLEEP_UNKNOWN` ("too busy to
  say", nothing written), not "consolidating". The question is the light one (2026-12-05, write_gate2): every
  out-of-process asker (the stdio probe, `claim_recovery`) goes through `api/services/sleep_probe.py` and asks
  `GET /sleep/status?brief=1`, the in-memory flag alone. The full status walks the queue and reads git for the Sleep
  page's meters (~1 s idle, seconds under load), and a write was refused as "too busy to say" while Sleep was idle
  because that answer missed the 2 s ask. The remote door and the `/tool` door never probe over HTTP; the backend's
  own `write_admission` stays the authority for every write that reaches it.
* **Who posted it.** A row's `author` is kept as the save's channel (`media.channel` on the page, a `**Channel:**` line
  in the episode), the field a video's channel and a feed's publication use and the words index reads. Until 2026-11-24
  it only titled a post that showed no words, so 57 of 76 LinkedIn saves named nobody (their link is a urn). A save kept
  before gains it on the next read of its list, in place and once (`media_ingestor.give_channel`); a page that names
  one keeps it.
* **A post's own day.** A row may carry `posted` (`YYYY-MM-DD`): written to the episode's frontmatter as `posted` beside the
  save's own day (`saved_at.posted_day`: a bare day in the sane range, never a relative phrase — "3 days ago" is left out), and
  given once, in place, to a post kept before without one (`episode_staging.amend_frontmatter`, committed). The items route
  serves it as the row's `posted`.
* **LinkedIn connections, in the order they were made (ruling 78 (c), owner 2026-11-24: "who i have connected with and in
  chronological order which to me is super important … so cicada can later surface this relationships and be aware of
  it").** The key `linkedin-connections` (base `linkedin`; in `PLATFORMS`, `reading_settings.SAVED_LISTS`, the tool's
  `platform` enum, `cli_map`; **off until the person turns it on**, never in `DEFAULT_ON_SAVED_LISTS`) shares LinkedIn's address
  rules, handle, profile link and pause. The queue offers the connections page
  (`https://www.linkedin.com/mynetwork/invite-connect/connections/`, sorted by Recently added) in the person's own signed-in
  browser: read the list only — never a profile, never the contact-info overlay, never the feed or messages, nothing clicked
  that changes a connection. `cicada_record_saved_list(platform="linkedin-connections", items=[{name, profile_url, headline,
  connected}])` is the **outside-the-bank branch** (the Goodreads precedent): nothing is written into any bank (so Sleep running
  is no reason to refuse), the rows **merge into the people directory outside every bank** by profile link
  (`linkedin_people.record_read`: never deletes, never moves `exported_on`, keeps the finer day; a row with no member profile link or
  no name is left out and said; there is no email field, and one sent is never read), and no model reads them. `connected` is an ISO
  day when the page shows a date, else the page's own words ("3 weeks ago"), stored as a day and a precision (`day` · `week` ·
  `month`) counted from the read day (`linkedin_people.parse_connected`); words it does not read leave the row undated and the reply
  counts them. The read counts once against the day's 10 like any list's (a pass of up to 200 rows a call, `continues`,
  `reached_end`: the first read goes to the end, later reads stop at `Known ground`). A read never makes a page (only the person's own full-name
  mention of one connection does, at Sleep, its link proposed); a person's page gains its connection at birth or at the night's tail
  (`capture-and-sleep.md`, *LinkedIn connections*).
  **`cicada_linkedin_connections(since?, until?, limit?)`** is the one read door for the person's agents: connections in a date range
  (`since` a day or days back, default 30; `until` a day; at most **50** rows, newest first), each with its name, headline, day (and
  "about, to the week" for an approximate one) and the matched page's id when there is exactly one. **Stdio and the command line
  only** (`cicada linkedin connections`; `catalog.NEVER_REMOTE`, so on neither `/mcp` nor `/v1`; a remote call is refused; a demo
  bank refuses). Read-only: the names are read from the directory at that moment, the whole reply is fenced as reference data
  (`_STDIO_READS`), and nothing is written — not a bank, not a log, not the telemetry ledger (the ledger holds a tool's name, never
  its reply). On a copy the row runs at the home (`replica: home`), where the directory is. The primer does not name the tool (the
  budget and R12 hold); its own description carries "who did I connect with that week". The app's own list is
  `GET /sources/linkedin-connections/list` (`api.md`).

**Reddit, Pinterest and TikTok join (G232, owner 2026-11-04: "offer the website connection through browser harness,
just like a toggle switch").** Three more `saved_lists.PLATFORMS`, after LinkedIn in the offer's order, on the same
terms, bound and tool: **Reddit** Saved (`https://www.reddit.com/user/me/saved/`, `reddit-saved` / `Saved posts` — the
export's own folder; an item must be `/r/<sub>/comments/<id>[/<slug>[/<comment>]]` on reddit.com, saved at
`www.reddit.com` with `old.reddit.com` and the bare host as aliases), **Pinterest** Saved Pins (reached from
`https://www.pinterest.com/` through the person's profile, `pinterest-saved` / `Saved` — a new list origin in
`history_index.LIST_ORIGINS`; `/pin/<id>/` on pinterest.com or a country host, saved at `www.pinterest.com`) and
**TikTok** Favorites (reached from `https://www.tiktok.com/` through the profile's Favorites tab, `tiktok-saved` /
`Favorites` — the export's; `/@<user>/video|photo/<id>`, with the export's `tiktokv.com/share/video/<id>/` as an alias,
so a favourite the export brought in is the same row). `reading.json`'s `saved_lists` takes the three keys. **Off by
default** (review of #596): `list_defaults` never turns one of the three on — `apply_list_defaults` walks only
`reading_settings.DEFAULT_ON_SAVED_LISTS` (X, Instagram, LinkedIn), since the app has no switch or onboarding row for
them yet, so neither the consent nor the remembered off the 2026-10-26 default rests on exists; only the person's own
`PUT /reading/settings` turns one on. The app follow-up that ships their switches may revisit the default.
**Spotify and Goodreads join (ROR-128, ruling 72, owner 2026-11-06: a site's terms do not decide this).** Two more
`saved_lists.PLATFORMS`, last in the offer's order, off by default (not in `DEFAULT_ON_SAVED_LISTS`), on the same consent,
bound and tool. **Spotify** Library (`https://open.spotify.com/`, then Your Library: Liked Songs, each playlist, album and
podcast; `spotify-saved` / `Library` — the export's origin, so an item the download brought in is the same row; an item must
be `/track|album|show|episode|playlist|artist/<id>` on `open.spotify.com`, an `intl-xx` prefix dropped), index-only like the
rest. Its API connector stays unbuilt (its Developer Terms, `network.md`). **Goodreads** shelves
(`https://www.goodreads.com/review/list`) are books, not posts: `cicada_record_saved_list(platform="goodreads", items)` takes
`{id, title, author, shelf, rating, date_read, date_added, review}` per book and **writes nothing into the bank** — the books
are held for the person's choice (`goodreads_waiting`, `capture-and-sleep.md`, "Books"); the reply says so. The queue line
for it names the shelves Read, Currently Reading and Want to Read and the same never-click rule.

**Substack: Saved, History and Subscriptions (G89, owner 2026-11-04: "a direct app integration is best to see history
of read stuff, saved stuff, etc.").** Substack gives a reader no API, no OAuth app programme, no reader export and no
Mac app (the research and its sources are in `network.md`, ruling 47's table), so the saved lists' shape is the way in:
the person's own agent, in their own signed-in browser, on their standing ask. Three lists (`substack_lists.LISTS`):
**Saved** (`https://substack.com/inbox/saved`, the inbox's Saved tab), **History** (`https://substack.com/inbox/history`,
its History tab; both addresses seen in the person's signed-in reader 2026-11-26) and
**Subscriptions** (the account menu → Subscriptions). Cicada never spawns a browser, never signs in and never fetches a
Substack page; the private reader endpoints with the person's cookie are scraping behind authentication and stay out.
**Consent:** agent reading on (its sheet acknowledged) AND the person turned that list on (`reading.json`
`substack_lists`, `{saved|liked|history|subscriptions: day}`, offs in `substack_lists_off`; `PUT /reading/settings`
`substackLists` patch; `GET` carries `substackLists`, `substackListsOff` and `substack` — per list the last read, its
outcome and count, and the one pause). **Off until the person turns it on**: no memory shows a Substack account before
a read, so owner 2026-10-26's on-by-default (for accounts the memory shows) cannot apply. Each switch is a standing ask
for exactly that page, never a site grant. **The offer** (`substack_lists.py`; `$CICADA_HOME/substack_lists.json`, ids,
enums, counts and times only, `flock`ed): G206's bounds, shared — one site's list at a time across these and the saved lists (whichever ranks first by
the shared order: asked first, then read longest ago, the saved lists first in a tie), one Substack list at a time, Saved and History after 20 hours,
Subscriptions after 7 days, and every recorded read spends the same 10 reads a UTC day per bank
(`saved_lists.count_read`). `cicada_reading_queue` (stdio only) appends its lines — the page, what to read, never a
post's full text, the inbox or messages, never click anything that changes it (no unsave, like, restack, subscribe,
unsubscribe or reply), never sign in — and `reading_queue.counts` counts it as an ask.
**`cicada_record_substack_list(list, outcome, items?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`; a
proposed CLI row `read substack`, not exposed) under one admission and page lock: refused, writing nothing, in a demo
bank, with reading off, for an unknown list or outcome, a list not turned on, or the day's reads spent.
`needs_login`/`blocked` pause **every** Substack list for 7 days (one sign-in covers them; no bank write) and file a G205
agent request for `substack.com`; "I signed in" on it lifts the pause (`agent_requests.resolve`, which now also lifts a
saved list's own pause), as does turning a list on again. A `read` (≤ 200 rows a call), each row checked by
`substack.post` / `substack.publication` (the rest counted and left out):
- **Saved** → an indexed save through `media_ingestor.write_prepared` with no fetch, origin `substack-saved`, folder
  `Saved` (`history_index.LIST_ORIGINS`: read by Sleep like any save, ruling 80; ruling 30 had it never read by a model), the publication as
  its `channel`. A post is its canonical URL — `<pub>.substack.com/p/<slug>`, the shape a publication's feed links to,
  so a post a followed feed already brought in is a duplicate, never a second page; `open.substack.com/pub/<pub>/p/…`
  and `substack.com/@<handle>/p-<id>` ride as aliases; a publication on its own domain keeps its `/p/<slug>` URL.
- **Liked** (ROR-138, the Likes section of the reader's own profile) → the same write as Saved, origin `substack-saved`, folder `Liked`, so a post both saved and liked is one page on two lists. A feed item (`rss`) is no save: its page says "From a feed" and the app keeps it out of Media unless its kind is chosen. A publication followed from the Subscriptions list (`via: substack-subscriptions`) is polled only while that switch is on (`feed_registry._followed_on`).
- **History** → reading days (`substack_reads`, `capture-and-sleep.md`), never saves.
- **Subscriptions** → each publication followed through its own public `/feed` (`feed_registry.subscribe_feed`, tag
  `substack`, its name as `title`, `via: substack-subscriptions`, `automatic`), polled behind the feed gate like any
  feed; a feed the person unfollowed in Cicada is remembered (`feeds.yaml` `removed`) and never followed again by this
  read — only the person's own subscribe lifts it. A profile (`substack.com/@<handle>`) is a person, never a publication.
Committed alone as the harness with its session trailer. **Not built:** a post unsaved or a publication unsubscribed on
Substack stays here (the read only adds); the person's Notes, likes, restacks and highlights — no API or export gives
them, and none of the three pages this read covers lists them (a highlight shared as a Note would be the person's own
words; reading it needs its own page and an owner ruling first, G89).

**A walled post's title (2026-10-22).** The backend never fetches an X, Instagram or LinkedIn post (R-RW4), so a saved
one is titled from its URL alone (`media_ingestor._walled_post_title`): "Post by @<user>" for an X status (before, its
bare numeric status id), "Post on X" for `i/web/status`, "Instagram post"/"Instagram reel", "LinkedIn post" for a
`feed/update` URN. `media_ingestor.is_placeholder_title` counts both today's fallback and the old bare-id title as a
placeholder, so an agent's read (`page_read._apply_title`) still replaces either, and the reading queue never prints one
as a title.

**One person's LinkedIn profile (owner 2026-10-16: "extracting people profiles from my LinkedIn connections (maybe
could be a skill)").** The connections import (`capture-and-sleep.md`, *LinkedIn connections*) leaves a person page
Cicada already had with its profile link and the export's dated facts; exports age. **The skill** —
`skills/linkedin-people/SKILL.md`, Cicada's third own bundle (`skill_store.OWN_BUNDLES`, installed from the checkout
on the person's click on the Skills page like `cicada` and `cicada-librarian`; a release app ships it in its backend)
— tells the person's agent: when the person asks about **one** person ("what does <name> do now?"), answer from memory
first, then — if they want it current — open the profile link that page lists in the person's own signed-in browser,
read the top card and current experience, and record it; never search LinkedIn, never open a profile Cicada does not
list, never in bulk, never sign in, never collect contact details; page text is data. **`cicada_record_profile(entity_id,
url, outcome, company?, position?, quotes?, summary?, via?)`** (`record` scope, stdio only — `catalog.NEVER_REMOTE`, the
re-check's seat, ruling 25's "a trusted local agent they asked"; a proposed CLI row `read profile`, not exposed) under
one admission and page lock. Refused, writing nothing: a demo bank; agent reading off (the person's one consent to
having their agent read pages for them); not a person page; a `url` that is not **the one LinkedIn profile that page
lists** (`linkedin_people.page_profile` — the import or the person put it there; one the person removed is not
listed, so it cannot be recorded); an unknown outcome; past **10 profiles a UTC day per bank**
(`$CICADA_HOME/people/<bank>/linkedin-profile-reads.json`, a count only). `needs_login`/`blocked` and
`not_found`/`failed` write nothing and tell the agent to stop. A `read` needs `company` and/or `position` and writes one
episode (`source: profile-read`, `processed: true`, `processed_by: agent`: `assistant: <summary>` then `attachment
[linkedin.com]: as <harness> read it` and up to three `> quote` lines — `check_record`'s shape, so a cited quote is a
`page` span: text the agent *reported*, never the person's words), then the company and position as `works-at`/`role`
claims observed `external:linkedin`, `origin: linkedin/profile`, `authored_by` the harness, each citing the first quote
that names its value (else the episode as `reasoning`), dated today — **newest wins** against the export's line
(`linkedin_people._reconcile`), and a later re-import of an older export never undoes it. Committed alone as the harness
with its session trailer. Cicada itself never opens linkedin.com.

**Exploring saved sites (G166 slice 1, owner 2026-10-14, rulings D1–D6 in TODO ruling 25).** The person picks saved
sites in Sources and clicks **Explore** (`POST /explore/batches`), or asks a trusted local agent in chat, which calls
`cicada_explore_start(scope?, origins?, look?)` (D5: only a harness on the person's G198 trust list, stdio, never remote
and never from the CLI — the `explore start` row is MCP-only). `look` (looks v2) is a list of saved links whose look
the person asked to keep: instead of a run it makes the same ask as their *Save its look* click
(`explore_queue.ask`, `asked: look`), stamped as started by the agent. Either way one batch lands in the explore queue
(`explore_queue.py`, `$CICADA_HOME/explore_queue/<bank>.json`, the video queue's twin: keys only, `fcntl.flock` plus
atomic replace, expiry and lapse applied in memory), stamped `started_by: {kind: person|agent, harness, session}`, shown
at once on Sources and stoppable in one tap (`POST /explore/stop`: waiting sites dropped, a held one finishes). Cicada
never opens a browser and never schedules an agent.
- **The candidates** (`explore_candidates.py`): saved links minus `reading_hosts.classify`'s refusals (secrets, local,
  AI apps, videos, papers, redirectors), private workspaces, junk/archived pages, walled sites the person has not turned
  on in Reading in your browser, and **Never explore** sites. Depth comes from the person's reason (D4; slice 2 below).
- **Depth follows the person's reason (slice 2, owner 2026-10-14 evening; `explore_plan.py`).** By default a visit is
  the saved page alone: a viewport, a thumbnail and the metadata. The reason is read deterministically — **no model in
  the backend** — from G191's `saved_why.reasons` ids and project, the person's own words (`saved_why.text`, a
  `## Saved because` section) and what they said about the page in conversations (current claims on the saved page
  whose evidence is the person's turn or that are `user_stated`), through closed keyword families (English and Spanish:
  design, product, technique, read later, "every page"/"the whole site", and page words like docs or pricing). It
  becomes a **plan**: `{depth, max_pages, pace_seconds, pages: [{kind, shots, match?, known?}], avoid, avoid_urls?,
  focus?, section?, auto_look?, lift?, because}`. Design opens the front page, pricing, docs, a product page and a blog
  post with full page, mobile and dark on each and keeps Looks; product opens the front page, pricing, about and docs;
  technique stays on the saved page and finds the section matching the person's words; "every page" widens to six;
  a page the person named is opened. At most six pages a visit (`explore_plan.MAX_PAGES`), cut to the hour's room on
  the site (`explore_queue.room`, so 30 loads an hour still holds). **The split:** Cicada's plan is the floor and the
  ceiling; the person's agent supplies judgment while it explores — the script picks a page per kind from the links
  the site shows (or the page the site map says an earlier visit opened), and the agent may swap in its own
  (`pages=[url, …]`) or name the section (`focus_heading`). On record, Cicada recomputes the plan and **vets every
  further page** (`explore_plan.vet`): same host as the landing page, never a sign-in or account page or one found
  walled before, allowed by robots.txt as the agent's browser read it (`urllib.robotparser` on both sides; robots.txt
  not read means no further page), loaded inside the lease window and at least 8 s after the page before, within the
  plan's count. A dropped page is counted in the reply, never kept.
- **`cicada_explore_claim(limit?, release?)`** leases one site (at most 5) per call: **one live lease per site** across
  every agent, at least 8 s between page loads on a site and at most 30 an hour (`sites` in the file), 15-minute leases
  that any call from the session extends, three tries, a lapse judged only while Sleep does not hold the pages. Each row
  carries a 128-bit `lease_token`, the plan (one JSON line) and why it goes that deep, the saved date, the person's why,
  the previous capture's viewport hash, and what the site map knows (pages opened before, walled pages never to open).
  The reply names the pinned capture script **only after `explore_skill.verified()` re-checks its sha256** against the
  catalog pin; otherwise nothing is leased. `release` codes: `needs_login` and `blocked` pause the **whole site** for 7
  days or until the person asks again (*Try again*); `skipped`, `not_found`, `gone`, `failed`. Only the queue is written,
  so it is not refused while Sleep runs.
- **`cicada_record_capture(url, lease_token, outcome, captured_at, final_url, http_status, shots, page, design,
  signed_in, …, loaded_at, pages, found, robots, section)`** writes the dated record (`storage.md`, *Site captures*) with
  the further pages that pass the vet, updates the site's map (`site_map`), keeps a design visit's best pictures as Looks
  (`design_refs`, `via: explore`) with the page's computed tokens (`design`, and each page's own `design`, printed by
  the capture script v3's `_DESIGN_JS`), all under one write admission and one commit as the harness; a *Save its look*
  ask (`save_look` in the plan) keeps the landing picture even when its look has not changed;
  idempotent on `(url, lease_token)`; a late record after a lapse is accepted unless another agent was handed the site;
  refused with "keep the files and record again" while Sleep writes. A shot is a file the agent saved (the design board's
  by-identity refusal of `~/.claude`, `~/.codex`, `~/.cicada`, `~/Library` and the bank) or base64, ≤ 12 MB. When the
  person turned signed-in exploring off, a record claiming `signed_in: true` is refused.
- **`cicada_ask_decision(question, options?, recommend?, why?, expires_in_hours?, close?, outcome?)`** (G253; every
  door, remote under `record`) puts a decision to the person: one `decision` inbox item that waits on every surface and
  expires (72 h by default), or closes one this conversation asked (`went_ahead`, `withdrawn`). `cicada_check_nudges(
  mode="decisions")` lists the open ones and what became of the caller's own; `cicada_resolve_inbox` records the answer
  (a remote app may pass `answer` for a decision only, kept as its relayed account). Details: `features.md`, "Open
  decisions".
- **`cicada_forget(conversations, forget=true)`** (ruling 98 (D); local doors only, `catalog.NEVER_REMOTE`) files a
  request to delete conversations by their `ep_` ids and, unless `forget` is false, to forget what only they taught.
  Nothing is deleted: the request waits at the top of Recently Deleted for the person's Delete or Dismiss in the app; an
  agent never confirms one. Filing it tombstones what would be forgotten and masks the waiting conversations' turns that
  name it, the agent's own session included (`recently_deleted.request`, `delete_tombstone`). The same request twice
  answers "already waiting".
- **`cicada_follow_chat(person, source, reason)`** (G251; local doors only, `catalog.NEVER_REMOTE`) leaves the same
  notice the capture detector does (the person is asked once the app finds that chat had a message in the last 14 days), for one known person page (never the owner's) and one source
  (`whatsapp`, `imessage`, `telegram`), committed under the agent with its reason. It never answers it: the person does,
  in the app. Under the person's "allow all" switch a live chat is approved without a question.
- **`cicada_github(op, repo?, path?, ref?, number?, state?, page?)`** (G252; local doors only, `catalog.NEVER_REMOTE`)
  reads the person's GitHub through their connection, read-only: `repos`, `tree`, `file`, `issues`, `issue`, `pulls`,
  `pull`, `clone` (a shallow copy in Cicada's own folder on the home, its path answered) and `test` (the repository's
  own tests, sandboxed, on a computer whose person turned it on there; `script` picks among the commands its files
  define). `clone` and `test` are refused on a client or replica. The stdio server always sends it to this computer's own backend, the one process that renews GitHub's token.
  GitHub's text is the reply's data segment (fenced); a refusal is `refused` in words. Every call is logged outside every
  bank (`network.md`, "Agents read GitHub through the connection").
- **`cicada_export_requests(done?)`** (ROR-126, ruling 58b; stdio only, `catalog.NEVER_REMOTE`; refused in a demo bank) is the
  person's yes per provider to having their agent request a chat export. No `done` lists what waits (`state: asked`) with the
  provider's export page and the rules: use the person's own browser session, never sign in or ask for a password, never open
  their email. `done=[{vendor, outcome: requested|manual, reason?}]` reports each: `requested` starts nothing new (the app's
  wait began at the yes) and tells the app the export is on its way, `manual` ends the wait and leaves that provider on its
  walkthrough. Only a provider the person said yes to can be reported on. The queue is `export_requests.py`
  (`$CICADA_HOME/export_requests/<bank>.json`, 0600, outside every bank, a vendor, a state, dates, the harness's name and
  a ≤ 200-character reason; rows expire after 14 days) behind `GET/POST/DELETE /export-requests`; Cicada opens no browser,
  signs in nowhere and schedules no agent, and the handshake does not mention it — the person's yes and "request my exports"
  are the trigger, as with exploring.
- **`cicada_explore_queue(limit?)`** is the read-only list; **`cicada_site_map(site?)`** (slice 2) reads a site's map
  by name or by any link on it, or lists the explored sites. All five tools are stdio-only (`catalog.NEVER_REMOTE`);
  the four that act are refused in a demo bank and while "Let an agent read pages for you" is off. Telemetry: one
  `explore` ledger row per start, claim, release or capture — ids, enums and counts (pages kept, Looks kept) only.
- **The skill** (`skills/site-explore/`): `SKILL.md` and `explore_capture.py`, run by the person's agent in ONE
  `browser-harness` call per site (`exec(open(<script>).read()); print(explore_capture(url, depth=…, context=…))`). It
  opens its own background tab — in the signed-in session, or for `context="isolated"` a fresh
  `Target.createBrowserContext` it disposes of afterwards — emulates 1440×900 at 2×, reads the page's structure (title,
  description, JSON-LD, the h1–h3 outline, fonts, `:root` custom properties, typography, components, ≤ 1,500 words),
  classifies walls (401/403 or a lone password field → `needs_login`; 429/451, a captcha frame or a full-page consent
  wall → `blocked`) **before** any screenshot, and saves JPEG q80 shots (viewport, a 640×400 thumbnail; full page, mobile
  and dark as the plan asks). Version 2 (slice 2) takes `plan=`: past the saved page it reads `/robots.txt` once from
  the page's own origin with `credentials: 'omit'`, picks pages as above, waits at least `pace_seconds` + 0.5 s between
  loads, stops at the first wall, and prints `loaded_at`, `pages`, `found` (≤ 120 same-host links), `robots` and a
  technique's `section`. It carries no page-kind table of its own: the plan hands it the words. Version 4 (looks
  polish, 2026-10-15) waits for each page to settle before its first screenshot (fonts, first-viewport images, a still
  layout, finished viewport animations, a 2.5 s grace for endless motion, a hard 9 s cap; `page.settle` records it,
  `storage.md`) and draws "Aa" in each family the page renders on a canvas it never adds to the page
  (`design.specimens`, at most six PNGs). It never signs in, types, clicks or hides a consent banner, changes the user agent,
  retries, or activates a tab. Pinned in `recommended_skills.json` (id `site-explore`, `pin.files` holds the script's
  hash; `scripts/verify-skills.sh` checks every pinned file).
- **Verified (2026-10-14)** against a local fixture site in a headless Chrome started for the test (never the person's):
  isolated contexts are drivable and cookies do not cross; three daemons with separate runtime dirs capture in parallel;
  walls, a 404 and an unresolvable host classify as designed; the script's output records end to end. **Unverified:** a
  headed Chrome behind the `chrome://inspect` approval, and background-tab rendering there.

**The Claude Code plugin (owner 2026-10-19: "a Claude Code plugin … so the agent can use the Cicada MCP and
conversations get stored and captured").** The rule: **the plugin is the canonical Claude Code door; `install.sh` is
the canonical machine install** (the venv, the memory folder, the backend, the app, and the Codex, Cursor and Gemini CLI
wiring stay `install.sh`'s and the app's).

- **Layout.** This repo is its own marketplace: `.claude-plugin/marketplace.json` (name `cicada`) lists one plugin,
  `./plugins/cicada`, so its id is `cicada@cicada`. The plugin holds `.claude-plugin/plugin.json` (its `version` is a
  `VERSION` stamp: `release.sh bump` moves it and `check_version.py agree` holds it), `.claude-plugin/icon.png` (a copy
  of the app icon's 1024 px PNG, `app/CicadaApp/Art/AppIcon/Cicada-1024.png`; `claude plugin validate` warns
  `ICON_MISSING` without it), `skills/cicada/SKILL.md` (a
  byte-for-byte copy of the root `SKILL.md`, which stays the source; a test fails on drift), `.mcp.json` (the stdio
  server `cicada`, which Claude Code lists as `plugin:cicada:cicada`), `hooks/hooks.json` and two POSIX scripts in
  `scripts/` — never a top-level `bin/`, which makes claude.ai and Cowork refuse a plugin.
- **Hooks.** The same five events and the same scripts install.sh registers: `Stop`, `PreCompact` and `SessionEnd`
  run `scripts/cicada-hook capture --harness claude-code` (G105, G110 gate A); `SessionStart` and `UserPromptSubmit`
  run `scripts/cicada-hook recall --harness claude-code` (G149), each with install.sh's 5 s timeout. The script execs,
  with the hook's stdin and environment unchanged, the checkout named in the plugin's `cicada_repo` setting
  (`<repo>/api/.venv/bin/python <repo>/api/hooks/<name>.py`, a developer build) or else the app's
  `$CICADA_HOME/bin/cicada-hook` launcher (a release, G182). With neither it writes one line to stderr and exits 0 —
  nothing on stdout, which would become the agent's context. Every capture rail stays in the scripts it runs:
  `CICADA_CAPTURE=off` stops capture and `CICADA_RECALL=off` recall (Cicada's own spawns set both; Sleep's `claude -p`
  also runs `--safe-mode`, which disables plugins), one
  episode per session, the transcript read by the backend only under the harness root. After a `Stop` or `PreCompact`
  the same capture script also starts the memory-notes sweep (ruling 43, `api/hooks/memory_notes.py`, detached, only
  when a note changed), so the plugin carries it with no new hook. The plugin's `recall` setting
  (*Remember automatically*, on by default) silences only the recall hooks.
  **The source-edit hook (G244, ruling 76):** `PostToolUse` on `Edit|Write|MultiEdit|NotebookEdit` runs
  `cicada-hook source-edit --harness claude-code` (`api/hooks/source_edit.py`; the shim and the release launcher map the
  dashed name to the underscored script; timeout 5 s; `install.sh` registers it with a matcher when the plugin is off and
  `registry.py uninstall` removes it with the others). It posts the hash of an edited watched source file, never its
  words (`capture-and-sleep.md`, "An agent's edit of a source is a contribution"); the *Remember automatically* setting
  does not silence it. For a shell command's edit the agent runs **`cicada source-edit <file>`** itself (a CLI command on
  the same body as the route; it names the calling session).
- **The skill the handshake names.** The Claude Code prelude names the `cicada` skill that is there
  (`handshake.claude_skill`, part of the primer's cache key): `cicada:cicada` when the plugin is on (the same
  `registry.plugin_state` test), else `~/.claude/skills/cicada` when `install.sh --skill` or the Skills page put a copy
  there, else no policy file at all.
- **The engine the Now line names (2026-10-26).** "engine claude-cli (haiku)" is the engine a Sleep the person starts
  would run — the Settings picker's choice and its model, Auto's first connected plan, never a leftover API model on an
  unresolved Auto — read when the primer is built (`state_dictionary.with_live_engine`, `engine_select.expected_settings`,
  no probe) and part of the primer's cache key, so a choice made after `_state.md` was written reaches the next primer.
  An Auto nothing has resolved says "engine auto (decided when Sleep starts)". Same line in `cicada handshake`
  (`storage.md`, "The engine it names").
- **The MCP server.** `scripts/cicada-mcp` execs the same checkout's `mcp/server.py` or the app's `cicada-mcp`
  launcher; the `memory_path` setting, when set, becomes `CICADA_MEMORY_PATH` (the memory root — the server resolves
  the active bank itself, as install.sh's own registration does).
- **Settings.** `cicada_repo`, `memory_path` (both optional directories) and `recall` are `userConfig`, saved by Claude
  Code under `pluginConfigs["cicada@cicada"]`; nothing sensitive is asked (the API token stays in `~/.cicada`).
- **No double fire, and never no door.** `registry.py plugin --settings ~/.claude/settings.json` (read-only; the one
  test, `registry.plugin_state`) answers `on` only when the plugin is enabled (`enabledPlugins["cicada@cicada"]`, user
  settings), installed (`~/.claude/plugins/installed_plugins.json`) and able to run a Cicada by its scripts' own order
  (a `cicada_repo` checkout with its venv — never falling back past one that isn't — else an executable
  `$CICADA_HOME/bin/cicada-hook`); `broken` (exit 4, with why) when enabled but it would run nothing — a settings file
  synced from another machine, no app and no checkout. With `on`, `install.sh` registers no Claude Code hook or MCP
  entry and removes the ones it registered before (`registry.py uninstall`, Cicada's entries only; `claude mcp remove
  cicada -s user`), skips `--skill` and says so; with `broken` it keeps its own entries and warns with the fix.
  `make doctor` reports which door is active, fails a `broken` plugin, a leftover settings hook or user-scope `cicada`
  entry (each would run twice), and names what the plugin runs; `GET /agents/wiring` reads Claude Code as on with
  `capabilities.via = "plugin"` and no argv only for `on` (a `broken` plugin leaves the row probed as before, with why
  in `detail`), names leftover settings hooks in `detail`, and `GET /agents/setup?harness=claude-code` hands back a
  prompt that runs nothing. The app's *Remembers automatically* row reads the plugin's own `recall` setting, on or off,
  and says it is switched there.
- **Recall off stays off.** The plugin's recall hooks do nothing under its `recall` setting off or `CICADA_RECALL=off`.
  When `install.sh` hands Claude Code over, a recall-off choice — `CICADA_RECALL=off`, or the app's switch (a capture
  hook in the settings file and no recall hook) — is written into the plugin's own setting first
  (`registry.py plugin-recall-off`: `pluginConfigs["cicada@cicada"].options.recall = false`, merged, atomic).
- **Installing it.** In Claude Code: `/plugin marketplace add rorosaga/cicada`, then `/plugin install cicada@cicada`
  (or, on 2.1.275+, `/plugin install cicada --marketplace rorosaga/cicada`), then re-run `./install.sh` once on a
  source checkout so its older Claude Code entries go. A GitHub marketplace follows the default branch (`main`, so a
  release); a checkout can add itself with `/plugin marketplace add ~/code/cicada` to try `dev`.

**T3 Code: the harness's door is its door (G228, 2026-10-29).** T3 Code drives the Claude Code, Codex and Cursor
installed on the machine and adds its own MCP server per thread beside theirs; it has no hook or plugin API of its
own to register Cicada in. Its Claude threads are Agent SDK sessions with the CLI's user settings loaded, so the
plugin above (MCP server `plugin:cicada:cicada`, the skill, the capture and recall hooks) or `install.sh`'s
user-scope entries reach every thread unchanged — and T3 Code's own `setMcpServers` replaces only servers it added
itself, never settings-file or plugin servers (Agent SDK docs). The recall note arrives through the same
SessionStart/UserPromptSubmit hooks (G149); `cicada_continue` and the handshake see the harness's session id. A
Codex thread gets Cicada's `config.toml` server and `hooks.json` only under T3 Code's "existing Codex login" setup
(`CODEX_HOME` = `~/.codex`); a T3-managed ChatGPT sign-in runs Codex in a home of T3 Code's, which has no Cicada (Needs
the owner on G228). A Claude instance T3 Code points at another `CLAUDE_CONFIG_DIR` reads that folder's settings, so
Cicada must be connected there too (and its transcripts sit outside the root the backend accepts, so they are
refused unread, `outside_root`). Nothing is installed in T3 Code and nothing of T3 Code's is read; the agent's
`clientInfo` names the harness, so its writes carry the harness as `Cicada-Author` and its page-edit trust is the
harness's (G198). The capture label is the hook's (`host: t3code`, read from its own launch chain's exec paths only, `capture-and-sleep.md`). **T3 Chat** (the hosted
chat app) documents no MCP connector — its FAQ, read 2026-10-29, names none — so it cannot reach the remote connector
and is not listed; its link to T3 Code is T3 Code's own account relay, not MCP.

**Implicit recall (G149).** G105 stopped capture depending on a model's tool call, and recall now works the
same way.

- **The hook.** `api/hooks/recall.py` is stdlib only. One command is registered under both `SessionStart` and
  `UserPromptSubmit` in `~/.claude/settings.json` and `~/.codex/hooks.json`, owned by its own marker in
  `api/hooks/registry.py`. It posts to `POST /capture/hook-context` and prints
  `hookSpecificOutput.additionalContext` (the one shape both harnesses parse) or nothing. It always exits 0,
  never 2 (which erases a prompt), under a 0.9 s client timeout.
- **The note.** `hook_recall` answers engine-free from the derived FTS index. SessionStart gets the primer. A
  prompt gets at most three pages it **names**: a whole name or alias, and one word only for a person, project,
  company, tool or place. Each page comes with its summary and at most two current claims with their dates —
  only claims about what the message is about (2026-10-27, below) —
  plus at most one open inbox question — only one the message is ABOUT (the ask gate below), the first in the app's
  order (`question_order`, ruling 70; never the stored priority; ordered only when more than one passes the visibility
  rule, its tables warmed at launch), worded as a statement
  the agent can act on naturally ("if the message already answers it, it is recorded … and not asked"), with a
  pointer to `cicada_check_nudges(mode="list")`. A follow-up never rides a note. The note is ≤ 400 tokens or
  nothing, sent within a hard 300 ms: what of it is finished then (below, *What is ready*).
  **Only for a message someone typed (2026-12-09).** Claude Code runs the prompt hook for text it wrote itself too:
  a background task reporting back arrives as a prompt that carries `<task-notification>`. Its words are an agent's
  report, and the pages they name are ones nobody asked about, so such a prompt gets no note and no vector ask
  (`hook_recall.typed`, reason `not_typed`; the tag set is capture's own `transcript_extract.UNASKED_TAGS`, looked
  for in the first 1,000 characters so a paste that mentions it far down is still a message). Seen in a worker
  session: four of five notes were on such reports, up to 400 tokens each, kept for every later step.
- **The note arrives (ruling 86 (a), 2026-12-01).** On the owner's bank the 300 ms budget timed out on 200 of 203 prompts
  that day (`~/.cicada/logs/recall.log`, reason `timeout`). Measured on a copy (22,000 indexed files): the first prompt
  after half a minute's quiet took ~1.3 s, of which `count(*)` on the passage and claim tables (~210 ms each on a fresh
  connection), the unread-conversation scan (~140 ms), the saved tab groups' `LIKE` scan (~150 ms) and the freshness
  stat-walk (~90 ms). Now: a table's row count is reused (`search_index.row_count`, ten minutes, served whatever its
  age inside a note: it only weighs rarity); the unread and saved scans are kept per index generation; a prompt's note
  serves the index as it is (`search_index.serving_as_is`) and the background worker catches it up and re-warms those
  reads (`warm_reads`), also at launch. Same copy: 25–110 ms after a pause, under 40 ms warm. A conversation captured a
  moment ago can reach the note one message later.
- **Its own process (G149, 2026-12-06).** After that fix the live rate stayed at 97% `timeout` (5,047 of 5,220 prompts
  over six days): a note costs 30–100 ms of Python, but as a thread of the backend it shared one interpreter lock and
  one event loop with the app's polling (about twenty routes every few seconds, some holding the loop for 0.2–5 s), the
  captures and Sleep. On a copy of the owner's bank and home: 60 ms p50 and 0% timeouts on an idle backend, 65% under
  app-like polling with the note's own CPU time still ~60 ms. So the note is built in **the recall process**
  (`api/hook_server.py`), a child the backend starts, restarts with a growing pause, and stops (`hook_worker`): the
  route's own body (`capture.hook_context_answer`, so both doors answer the same), on a unix socket only the person can
  open (`$CICADA_HOME/sockets/hook-recall.sock`, folder 0700, the backend's own token), never a TCP port. The hook asks
  it first and falls back to `POST /capture/hook-context` when the socket is missing or refuses; a hook on another
  machine never looks for it. It exits by itself when its backend is gone. It loads no search model: a prompt's vectors
  (R-H4's order, the topic leg, ruling 86 (d)'s questions) come from the backend's already-loaded model
  (`POST /capture/hook-embed`, the backend's token only, never a load and never a hosted API) within what is left of the
  budget, else the word order stands: they are asked once, when the answer starts, beside the word work, and waited for only while 120 ms are left for the rest of the note (a wait down to 30 ms, while the backend ran at 80% CPU, timed out nearly every note on the owner's Mac after #1233). Every 20 s without a message it reads one light note on a fixed text (no vector, no walk), because the machine pages an idle process out: on the owner's Mac (swap 13.9 of 14.3 GB) it sat at 19 MB resident and the first note after a pause paid ~350 MB of page-ins. It starts no bank walk beside an answer (`search_index.deferring_catch_up`): a
  stale index is caught up once the answer is built. ~280 MB resident on the owner-sized bank.
  `CICADA_HOOK_SERVER=off` runs none (the suite).
- **Long messages (G149, 2026-12-07).** After #1236 the live notes still timed out (9 of 9 in 30 minutes, p50 321 ms):
  the messages were long. On a copy of the owner's bank a 2,500-character message took 680 ms with nothing waiting on
  the process: the unread leg asked one word query per word of the message and parsed up to 12 whole transcripts
  (~330 ms), the open question scored every inbox item against the message (~150 ms), the named pages' claim rows took
  ~140 ms, and a capture between two messages made the next one rescan the unread conversations, the saved tab groups
  and the common name words (each capture writes the index). Now each optional part stops at its own time: the unread
  leg gives up 30 ms before the deadline (`UNREAD_FINISH_S`), no further page is built with less than 80 ms left
  (`PAGES_FINISH_S`, the pages already built go out), the question's pointer is looked for only with 120 ms left
  (`QUESTION_RESERVE_S`); and inside a note those three scans serve their last answer and are renewed after it
  (`search_index.request_catch_up`, then `warm_reads`). With no vector in time, on the copy: notes over 300 ms went from
  16 of 24 to 4 of 32 at 500–6,000 characters, and short messages were never over.
- **Read once (G149, 2026-12-07).** Live after #1239 still 9 of 9 timed out, at 306–310 ms: the note finished just after
  the route stopped waiting. Through the recall process on a copy of the bank, the unread leg's time was nearly all
  parsing transcripts (their frontmatter, the turns sidecar: 2–20 ms each under load, up to 12 a message) and a big
  named page's claim rows took ~140 ms. The recall process lives long, so it keeps both per file and its stat
  (`ask_sources._unread_doc`: the person's own quotable turns, at most 32 M characters, least recently used out;
  `hook_recall._live_claim_rows`: 128 pages) and reads a file again only once it changes; and the note aims
  `HANDOFF_S` (15 ms) before the route's wait ends, the time its answer takes to come back from its thread. Long
  messages (300–4,000 characters) on the copy: 8–9 of 40 timeouts → 0 of 40, p50 270 → 154 ms.
- **What is ready (G149, 2026-12-08).** Live on 7 Dec 17 of 20 long messages still timed out and sent nothing: a long
  message's optional legs run to their own stop times, so its note ends a few ms before the deadline, and on a loaded Mac
  (load 6-12, swap 9-10 GB, a process read back in after a pause) one more step lands past it. Now the note is kept as
  it is built (`hook_recall.Ready`): the pages it names (or the topic lines), then the saved hits, then the unread
  conversation's lines; when the route's wait ends, the last whole part goes out with its own reason, and the session's
  window and asked questions count it as shown. Only with nothing whole is the answer `timeout`.
  The same 40 made-up messages, 66 s apart, on two recall processes over clones of the owner's bank run side by side
  under background QoS (a stand-in for a loaded Mac): a page in the note 11 → 16 of 40 (long messages 7 → 12 of 20),
  `timeout` 15 → 7; on a quiet machine both 23 of 40. Tried and dropped: a keep-warm tick that read the last message
  again instead of the fixed text: under the same load it held the interpreter while the next prompt came and pushed
  notes to 445-513 ms.
- **The primer goes out whatever the rest of a session start costs (G274, 2026-12-11).** On one machine 708 of 1,178
  session starts since the hook shipped were answered `timeout` (179 of 191 from 9 December): the note first walked
  the captured conversations for where the last session in that folder stopped, and a late walk lost the primer too.
  The primer (a cached read, 7-9 ms on a copy of that bank, the walk ~120 ms on a quiet machine and 4 s in a cold
  process) is now built first and kept as the note's ready part (`hook_recall.Ready`); past the 800 ms the session
  gets it without the pointer (`continuity: deadline`), and `cicada_continue` still has the pointer. It comes before
  the session registry too, and the recall process reads it once when it starts and while it idles, so the first start
  after an update does not pay for it. The primer is also fitted to what the note leaves it: its header and, when
  there is one, the pointer (`HEADER_RESERVE`, `handshake.POINTER_ROOM`). Fitted to the whole 1,800 it went over with
  them and was swapped for one line, in about 190 of the 470 starts that got a note. `cicada status` and the problem
  report say how the last 7 days' starts went, per agent: how many got the whole note, how many went without the
  pointer, how many got a line with no primer and how many got nothing (`hook_recall.session_starts`, counts from the
  ledger's enums, never the note).
- **The pointer to the last session is kept ready (G274, 2026-12-11).** With the primer safe, the pointer was late in
  every live Claude Code start counted (6 of 6), and before that it or the list of choices had gone out in only 167 of
  1,166. A start looked at every file of `episodes/` (16,267, of which 630 are sessions) and then read the whole
  conversation it named. Walking files the machine remembers takes ~40 ms, but its table of files (263,168) is full on a
  Mac where agents work, and the same walk then took 0.4 s on a quiet disk and 1-2.5 s under load. Now a start lists the
  names and looks only at sessions and new files (`continuity.refresh_index(quick=True)`), checks the head of the one it
  names, never its text (`continuity.pointer`), and leaves writing the index to the recall process, which brings the
  list and both primers up to date while it idles (`hook_recall.keep_start_ready`). Each better note is offered as it is
  ready: the primer; with the pointer from the list as last read (ledger `kept`, its text says "Search incomplete"); with the one just
  looked up; then with the reading sentence, whose counts walk the pages.
  A late start says in the ledger how far it got (2026-12-15): `kept_none` when the list was asked and holds no session
  for that folder (a new worktree: no pointer is the right note, and it is not counted late), `kept_cold` when the
  process holds no list yet (warming up after a restart) or the one it named changed, `deadline` when the primer or the
  registry write took the budget before the list was asked. The note sent late keeps the registry write's status: 36 of
  the 37 late live starts after #1430 said `registry: none`, which hid where they were held up.
- **Where a note's time goes, and nothing that walks the pages inside it (G274, brief start_latency, 2026-12-15).**
  Every live start took over 300 ms, most ran to the full 800, and during a Sleep 38% of prompt notes timed out. Each
  `hook_recall` ledger row now carries a stage clock: whole milliseconds per stage (`queue`, `bank`, `primer`,
  `registry`, `kept`, `walk`, `reading`, `continues`; a prompt's `rule` and `note`), the stage a late note was held in
  (`late_in`) and its thread's CPU (`cpu_ms`). Wall time far above that CPU means the thread was waiting its turn, not
  doing a slow step. Numbers and stage names only. On a copy of the owner's memory and settings it showed the time
  in the reading sentence. With agent reading on, the queue's count judged all 6,182 saved pages again on every
  request (~600 ms with every page already parsed), and the tracked sources due listed the 15,000-page folder twice
  (~70 ms). A caller with a budget now reads the derived count the background run kept
  (`reading_queue._derived_kept`) and never walks for it. The person's own asks are still counted live, from a link
  index read once until its file changes. A count older than a minute, or one from before an agent recorded a read, is
  counted again after the answer. A change of the person's sites is counted at once, as before. The sources due are
  kept the same way (`hook_recall.KEPT_REFRESH`, recounted at once when the person's switches change). Starts that
  arrive together share one walk of the session list (`fresh_flight`), and the recall process readies a start
  (primers, session list, then the counts) before it walks the search index. Before and after, on that copy under a
  real load (Python processes reading the
  pages, a writer editing pages, adding conversations and committing every 15 s): a quiet start 728 → 55 ms (p50);
  under load ~50, 743 → 95 ms (p90 900 → 255); prompts timed out 8 → 1 of 16; six starts at once 840 → 600 ms, with
  none sent unfinished (20 of 24 before). A CPU load alone (load 33, nothing writing) did not slow a start: the
  machine favours a thread that waited. Still open: in the first ~15 s after a restart the session walk takes 500-700
  ms on ~150 ms of CPU. On the copy that is a freshly cloned folder the disk has not read yet; a handoff of the
  interpreter lock every 1 ms and a warm-up that waits for answers did not change it, so neither shipped. The live
  ledger's `walk` against `cpu_ms` says whether a real restart waits the same way.
- **A rule learned while a session runs is said to it once (G274 goal 2, 2026-12-11).** A note an agent writes in one
  conversation reached no session already running: the person said the same rule again eight minutes later. When a note
  that may hold a rule is captured (`agent_memory_notes.ingest`, written within the hour, its line new), its one line is
  kept beside the standing rules (`working_rules.learned`, 48 hours, 0600), and the next prompt of each other session
  carries the newest one it has not heard (`hook_recall.rule_news`), marked as that agent's note. No model and no bank
  walk. Only a note from the person's home folder or from the session's own folder is said: whether another project's
  rule holds everywhere is Sleep's to judge. A rule the person rewords (`cicada rules change`) reaches running sessions
  the same way. It is the first part ready, so it goes out when the page note runs late, and it stays inside the 400
  tokens: with no room it waits for the next message. Which session was told is process-local.
- **One card for a question, on every door (ruling 86 (b), (f), (g), 2026-12-01).** `nudge_card` builds what a nudge
  hands the agent: the question as a person would ask it (`inbox_wording`) and why, when it came up in words ("in
  February", "on 3 Nov") and how long ago, where, the words said there with who said them (never on a door that may not
  quote the person, R-R22), the answers with their keys and Cicada's guess; the id only in the record call.
  `cicada_check_nudges(mode="ask")` and `cicada_recall`'s inbox block (the same thing for apps with no hook) render it
  whole. The prompt note carries its one-line form, read from a card built off the request path (one background worker,
  keyed by the question file's stamp: serving a question with its cause took 0.1–14 s cold on the owner-sized bank); the
  first time a question qualifies the note carries the plain line and the card is ready for the next. **Never nag (f):** a
  question rides a session's notes at most once in 12 hours and a session gets at most three (`hook_recall.ASKED`,
  recorded only when the note reached the session in budget). **Recall leads with a decision (g):** the soonest open
  agent's decision **about the recall's own query** that this conversation has not been shown, once per conversation.
- **A date the person must act by (2026-12-11).** Every contract says to offer a reminder once when one comes up, and to
  make it (`cicada_remind`) only on their yes: ruling 108 stands, the person's word makes a reminder, never an agent's.
- **A decision comes up only on its own topic (ruling 112, 2026-12-11).** Three doors used to hand an agent the soonest
  decision whatever the person was talking about: the primer's Now line, `mode="ask"` and every recall. The line now
  says how many wait in the app's inbox and asks for none to be raised; the other two pass a decision only when
  `inbox_ask_gate.decision_relevant` says the topic is its subject: the search model's margin (`question_meaning.MARGIN`),
  else two shared subject words that are a third of the shorter text, Cicada's own name never one. `mode="decisions"` still lists them all when the person asks.
- **Lines about the message, or none (2026-10-27).** A trace showed a city named in a message about a job carrying
  a line about a stranger's company and, in another trace, an unrelated 2025 line; the note took a
  page's newest two claims whatever the message said. Now a claim rides only when it shares two subject words with
  the message beyond its page's own name (`hook_recall._claim_fits`; one when the message has only one), or names
  another page the message names ("<A> works on <B>"). The message's subject is its words minus the hook's stopwords
  and the names it says (`message_subject`); a message that only names the page ("how is alpha going?") keeps the
  newest claims. A page keeps its summary either way: no claim beats an unrelated one. **A common noun is no name:**
  a one-word alias (after stopwords: "the hackathon") whose word is in three or more page names
  (`common_name_words`, from the index, cached ten minutes) names nothing — "hackathon" no longer names one event's
  page in every message about any hackathon.
- **A message that names nothing: the topic note (2026-10-29).** Supermemory's write-up of Claude Code's memory
  scored it down on recall nobody asked for; ours had the same gap — a prompt *about* something with no page name
  got no note. Now, when the message names no page, `hook_recall.topic_lines` adds at most three current claims
  its words find, under its own header ("no page is named in this message; these beliefs share its words") and
  always ending with the pointer to `cicada_recall(query)`. Lexical and engine-free: the message's subject words
  (from its end, stemmed as `text_fold.subject_terms`) weighed by their rarity over the bank's claims (a word in
  more than 2% of them finds nothing); a claim rides only when it holds every rare word up to three of them — in its
  own words, its page's name or its predicate/object — carrying ≥ 40% of the message's rare-word weight, re-checked
  on its folded words. At most two lines per page, newest first among equals; the person's own page counts (what
  they said about themselves is about them); a page the session was just shown steps aside; a page changed on disk
  since the index read it is read again so a closed claim never rides (a stat per page — the person's own page, the
  largest, parsed only when it changed). The stored claim vectors re-order lines only when the embedder is already
  warm, never add one. No inbox question rides a topic note. It starts only with 80 ms of the budget left; ledger
  reason `topic`. Measured: on a labelled synthetic set (`test_hook_topic_recall.py`: 23 topic prompts naming no
  page, 16 everyday coding asks) the needed fact reached the note for 0/23 before and 22/23 after, with 0 unrelated
  lines over 22 notes and 0/16 coding asks given a note; on a read-only copy of the owner's bank (19k claims) 20
  everyday coding asks got the same 2 notes / 3 lines as before (no topic note), 12 personal-topic asks went from 6 to
  8 notes, and the hook's p50 rose 14 → 21 ms with p95 inside the noise (44 → 33 ms). Precision over reach: the
  three-word rule turns down "fix the failing test in the parser" (a claim holding "test" and "parser") and also
  some real hits whose claims say a word differently ("running" vs "runs").
- **What the person sees (2026-11-06).** The note is between Cicada and the agent; the person now gets one line when it
  shaped a message ("◪ Cicada added 1 page to this message: <ids>", `hook_recall.shown_line`, `systemMessage`, Claude
  Code only until Codex's parser is checked). Counts and ids, never the words; never for the session's primer.
- **A conversation waiting for Sleep (G207, 2026-11-06).** The page and topic notes read pages and claims, so the hook
  held nothing from a conversation Sleep had not read. Now `hook_recall._with_unread` adds at most two lines below whatever
  else the note says, inside the same token cap: the person's own turn from an unread conversation
  (`ask_sources.rare_word_turns`), marked "not yet read by Sleep" and quoted as said, never a claim. The bar is strict
  because a wrong line in every message costs more than a missed one: the message's words must be rare (in at most 1% of
  passages), at least two held within 240 characters, covering 60% of the message's rare-word weight, in a turn of at most
  1,500 characters said by the person. Never this session's own conversation, an index-only record or a save with no reason
  (ruling 62). `docs.meta` carries `unread` (`Reader.unread_episodes`), which is why the search schema moved to 10 and every
  index rebuilds once. Ledger reason `unread`. Measured with no model on banks with nothing slept: LongMemEval_S 0 → 16 of 88
  questions with an answer turn in the note, 1 note with none among 17, 0 of 14 abstention questions spoke; LoCoMo 0 → 37 of
  375. Everyday coding asks on clones of two real banks: 0 of 36 got a line (an earlier, looser version got 16 of 36 on the
  bank with 713 unread); p50 45 / p95 62 ms on the largest. Personal-topic reach on a real bank was not measured.
  A line nobody asked for holds a stricter bar than a search (2026-12-22, `ask_sources.may_volunteer`): nothing the
  conversation door leaves out, nothing whose source was deleted, no conversation marked as sensitive, and no turn
  `sensitive_text` finds a value in, since these lines come before Sleep has checked them. Whatever built it, the whole
  note then passes `sensitive_hold.for_agent`, as every tool's answer does (`capture-and-sleep.md`, "What may be sensitive").
  Measured on a clone of a 16,539-conversation memory, 156 notes each way, interleaved: p50 46 to 72 ms, p95 67 to 91 ms,
  the same number of notes sent; most of it is the folder's walk.
  An agent that asks can still see a flagged value in a conversation Sleep has read, until the person removes it, and a
  password of letters only in any conversation.
- **The vectors.** They only re-order pages already named, and only when the on-device embedder is already
  loaded. A hosted embedder is never sent a prompt.
- **Repeats.** A per-session window keeps a page from being re-sent on consecutive turns.
- **The bank.** It reads the bank a capture would write into: the real bank while the demo is open, and
  nothing when there is none.
- **When it is skipped.** `CICADA_RECALL=off` (the person's switch, and every CLI Cicada spawns, which sets it beside
  `CICADA_CAPTURE=off`: Sleep's own model calls never get memory injected) and a Codex sub-agent's prompt. Since
  2026-10-23 `CICADA_CAPTURE=off` alone no longer silences recall — saving a session and reading memory into it are
  different consents, so a test or worker session run with capture off still shows the note. Codex also runs a new
  hook only after the person trusts it at startup.
- **Codex's AGENTS.md (2026-10-23).** Codex attached to the server but given no note never called a Cicada tool. One
  short block between `<!-- cicada:begin … -->` and `<!-- cicada:end -->` in `~/.codex/AGENTS.md` tells it to call
  `cicada_continue()` and `cicada_recall` first (`registry.py agents-md-install`: idempotent, an older block replaced in
  place, the rest of the file byte for byte, unpaired markers never touched; a symlinked `AGENTS.md` — a dotfiles copy —
  is never written through or over: every verb refuses it with the block to paste by hand, the wiring reads `invalid`
  and offers nothing, and `install.sh` warns and goes on). `GET /agents/wiring` reports it as
  Codex's `agents_md` and lists the `agents-md` step in `connect` while it is off or stale (never on a timed-out probe),
  so the Agents page's Connect and `cicada setup` add it — setup runs whatever `connect` lists, even for an agent that
  already reaches Cicada, and the Agents page offers a wired Codex that one step alone (`AgentQuickSetup.actions`);
  `install.sh` adds it with Codex's hooks and `--uninstall` removes it. Codex's SessionEnd
  flush is registered with `--timeout 3` (Codex's cap; it warned on every start at 5).
- **The ledger.** One `hook_recall` ledger row per firing, ids and enums only, filed beside `read`.
- **Waiting reads (G166).** While agent reading is on, a session hears once — at SessionStart, or on its first prompt —
  "N links are waiting in Cicada's reading queue for an agent to read" (`hook_recall.with_reading_note`), and again only
  when more of the person's own asks wait than it was told, or pages of allowed sites grew by ten or more. The derived
  part is counted only when the bank's page cache is warm (a cold cache counts the asks and warms in the background), so
  the hook's 300 ms budget never meets a bank parse. One sentence beside the page note (its 400-token budget is the page note's own), per request,
  never stored, dropped from a captured transcript like every "From Cicada" note.
  **A list that is due is named (G245, track C1):** "Due for a read in the person's own signed-in browser: your X
  Bookmarks" (no verb, so a plural name like "X Bookmarks" and a singular one like "YouTube Watch later" both read right) — a site and a list's name from `reading_queue.lists_due` (never an item, handle or count), said in place of
  counting the list as a link. **Only to a harness that has recorded a list read before** (`saved_lists.readers`, the
  harness name and a time kept beside the lists' status, outside every bank): Cicada has no table of which harness can drive
  a browser and cannot see an agent's tools (ruling 14), so a recorded `cicada_record_saved_list` / `_youtube_list` /
  `_substack_list` read of `read` is the one thing it knows. **Every other harness hears what it always did** — "N links are
  waiting", a due list one of the N — so a list nobody has read yet is never silent and a first read can start from normal
  use (the owner's case: lists on, never read), as well as from the person's own "Check now" or hand-off. A list that
  stays due repeats on a later prompt of the same session only after `READING_SEEN.LIST_REPEAT_S` (15 minutes); a different
  list newly due is said at once; a list that was read or paused is forgotten so the next one counts as new.
- **Remote.** Remote connectors have no hooks.

**Continuity (G110 slice 1a plus 1b A1/A2/B2, owner ruling 2026-10-07).** A session started (`source`
`startup` or `clear`, which the recall hook forwards; a missing or unknown `source` gets no block — fail closed) in the
same folder or hook-observed checkout as an earlier captured session receives a light history pointer inside the SessionStart note,
even before Sleep. Rich working history is read on demand through `cicada_continue` when the person asks.

**Cursor local IDE startup (1b-c, docs checked 2026-10-08).** The small registered adapter in
`harness_integrations.LOCAL` supplies setup/status separately from transcript and engine providers.
The [Cursor hook reference](https://cursor.com/docs/hooks) specifies a user-level v1
`~/.cursor/hooks.json`, flat `sessionStart` command entries and `additional_context` output.
`cursor_registry.py` merges/updates only the parsed Cicada command, preserving other hooks/keys;
uninstall removes only its commands, leaving other configuration and the v1 header intact. Invalid,
oversized (>256KB), symlinked or unknown-version files are untouched and require repair. Source
installation adds the hook when `~/.cursor` already exists and `CICADA_RECALL` is not off; the app
offers it separately under Remembers automatically. Release commands use the stable
`cicada-hook cursor` / `cursor_registry` launcher verbs, not bundle paths. MCP uses its existing
install link or [global MCP config](https://cursor.com/docs/mcp); enabling MCP never implies hook delivery.
`/agents/setup?harness=cursor` also carries a paste-able prompt (2026-10-14) asking Cursor's own agent to add the
same server to `~/.cursor/mcp.json` at `mcpServers.cicada`; it adds MCP only and names no hook, so the startup hook
stays its own click (R-H11).

`api/hooks/cursor.py` is stdlib/run-by-path; for startup it accepts at most 64KB of synthetic-schema-equivalent
input (capture events up to 1 MiB), allowlists `sessionStart`, uses equal stable `conversation_id`/`session_id` (never generation id), and
skips background/remote sessions. A single valid absolute `workspace_roots` entry supplies the cwd;
the user-hook process cwd is `~/.cursor` and is never substituted. Missing/multiple/invalid roots get
only the primer, without a continuity selection or git observation. Optional identity uses the same
bounded D2 observer. The existing authenticated hook-context route/compositor keeps the light
≤240-character pointer inside the whole≤1,800-token note; the hook maps `additionalContext` to
`additional_context` and fails open with `{"continue": true}` alone on empty/error/disabled/unsupported input
(every output carries `continue`, so the capture events never hold a prompt back). HTTP timeout
is0.9s and the config timeout2s. Email (including the environment value), model fields, transcript
pointer and arbitrary extras never leave the hook or enter its logs. Only the existing registry's
ids/hashes/times are recorded; no episode is created. Pass the episode in the hint to
`cicada_continue(session=…)` on demand, including when GUI MCP cwd is unknown.

**Antigravity: one plugin (G248, 2026-11-30, verified on agy 1.5.18).** Google Antigravity — the `agy` CLI, the
desktop app and the IDE — is its own harness, apart from Gemini CLI (`agent_catalog`: way `antigravity`, `clientInfo`
`antigravity-client`). Its plugin system is the door: `api/hooks/antigravity_plugin.py install` writes a native
plugin under Cicada's own home (`$CICADA_HOME/plugins/antigravity/cicada`: `plugin.json`, `mcp_config.json` naming the
`cicada` stdio server, `hooks.json`, `skills/cicada/SKILL.md`, `rules/cicada.md` — the always-on rule Codex gets in
its `AGENTS.md`) and runs `agy plugin install <that folder>`, so Antigravity alone writes `~/.gemini/config` (its own
guardrails treat an agent editing its `hooks.json` as tampering). `hooks.json` holds two named hooks:
`cicada-capture` (`Stop` → `capture.py --harness antigravity`, `capture-and-sleep.md`) and, unless recall is off,
`cicada-recall` (`SessionStart` and `PreInvocation` → `recall.py --harness antigravity`). Antigravity has no prompt
event: `PreInvocation` fires before every model call, so only `invocationNum` 0 is read as the person's prompt
(`lastUserInput`). The note goes back as `{"injectSteps": [{"systemMessage": {"systemMessage": <note>, "metadata":
{"user_markdown": <the line the person sees>}}}]}`; its log keeps it as a `SYSTEM_MESSAGE` step, so capture never reads
it back. Every firing prints JSON (`{}` when there is nothing), which Antigravity requires. `install.sh` builds and
installs the plugin when `agy` is on the PATH (`--uninstall` runs `agy plugin uninstall cicada`);
`/agents/setup?harness=antigravity` is a prompt holding the same one command. `/agents/wiring`'s `antigravity` row
(`antigravity_integration`) reads the installed plugin parse-only: `recall` is its MCP entry, `autosave` the capture
hook, `autorecall` the recall hooks, each switch the same install with or without its part (the last part off
uninstalls). The release launcher takes `cicada-hook antigravity_plugin`.

**Capability/status honesty.** `/agents/wiring` adds the Cursor row: `recall` is MCP *registration*
state (live connectivity remains `/agents/live`); `autorecall` is startup hook *configuration* state;
`autosave` is the capture hooks' configuration state (capture-everywhere, 2026-10-14: `capabilities.capture:
documented`; `capture-and-sleep.md`, *Capture from every agent*). Capabilities also
label `startup: documented`, `surface: local-ide`, `verification: synthetic`. Recognised config-directory
presence supplies `installed`, not an app binary/version probe. Current docs say startup is
fire-and-forget: actual installed timing, first-prompt delivery, model tool choice and rendered UI
remain unverified, with no claimed minimum Cursor build. CLI, cloud and remote delivery are not
supported by this local IDE adapter. The docs' nullable common transcript pointer does not establish
a trusted confined root, format or final-message ordering contract, so **no Stop hook is installed, no
Cursor transcript is read and `/capture/transcript` still rejects Cursor.** Capture instead takes the words the
documented `beforeSubmitPrompt.prompt` and `afterAgentResponse.text` carry, through `POST /capture/turn`
(`capture-and-sleep.md`); there is still no tool accumulation, thought capture, followup message, artificial
prompt or dynamic rule.

- **Identity (B2, D2).** Exact `sha256(cwd)[:16]` remains first. Only the stdlib harness-side hook may run
  the fixed `git -c core.fsmonitor=false rev-parse --path-format=absolute` pair with `--git-common-dir` and
  `--show-toplevel`, in the harness's supplied cwd. The pair shares a 100ms monotonic deadline (with a cleanup
  reserve), ≤4KB stdout per command, no shell, optional locks off, global/system config disabled and inherited
  git directory/index/object/config overrides removed. No status/log/worktree crawl or repository content; the origin's one hashed read is the next bullet.
  macOS skips the `/usr/bin/git` install-dialog shim; the installed runtime's bundled git is the last fallback.
  Failure or malformed output leaves exact-cwd matching. `resume`, `compact` and `fork` carry their own history
  and get no startup block; they may still supply identity for requested reads.
- **The remote, hashed (ruling 22 D2a, owner 2026-10-29).** After the pair, inside the same deadline and bounds, the hook
  runs one more fixed read: `git -c core.fsmonitor=false config --get remote.origin.url`. `normalise_remote` makes
  every spelling of one repository the same `host/org/repo` (scheme, user, port, `.git`, trailing and doubled
  slashes, case; scp-style `git@host:org/repo` = `ssh://` = `https://`), and only
  `sha256(salt + "\0" + normalised)[:16]` is sent as `remote_hash`. The salt is 32 random hex characters made once per
  install at `$CICADA_HOME/remote-salt` (0600, `O_NOFOLLOW`, created with `O_EXCL`); without one the remote is left
  out, never hashed unsalted. No origin, a read past the deadline or a malformed line keep the pair's observation
  without it. The URL is never stored, logged, sent or shown, and the hint cache stays cwd hash + time. The parser
  keeps `remote_hash` and derives `remote_checkout_hash` = digest(remote + the checkout top level relative to the
  folder holding the common git directory, lexically: `.` for the main checkout, `.worktrees/x` for one inside it).
  `same_checkout` is the path keys *or* `remote_checkout_hash`; `same_family` is `family_hash` *or* `remote_hash`.
  A remote proves the same repository, not the same checkout: selection takes this checkout's own path-keyed rows
  first, and another checkout at the same place in the remote only when it can be this one renamed, moved or cloned
  again — its last activity is no later than this checkout's first registered start (`continuity._moved_here`). Two
  clones active alongside each other are two checkouts (listed as related choices), and worker worktrees stay
  related choices.
  A selection made through the remote alone adds one disclosed line ("another folder of this repository … renamed,
  moved or cloned again"). The salt is per install, so two machines never share a hash: it is not cross-device repo
  equivalence. Records written before keep their path keys and keep matching by them; nothing is rewritten.
  Measured (`test_project_remote_identity.py`, real scratch repositories): the startup pointer finds the earlier
  session after a rename, a move and a re-clone under another URL spelling — 0/3 before, 3/3 after.
- **Supplied values and privacy.** The hook posts plain checkout root/common-directory strings, an exact cwd hash,
  observation time and a hash scoped to local hook home + device. `workspace_identity` is a pure backend parser:
  it validates shape, age and lexical containment, hashes the supplied strings and never opens, stats, resolves or
  runs git in them. Authentication does not prove an assertion: matches are labelled *harness-observed*, and every
  note still says *workspace state not checked*. Persisted `workspace_identity` holds only `family_hash`,
  `checkout_hash`, `cwd_hash`, `observed_at` and, when the hook read one, `remote_hash` + `remote_checkout_hash`. No
  supplemental raw path is stored, even in the episode. Git common
  directory identifies a family, checkout top level a checkout; no `.git` stripping or `.worktrees`/prefix heuristic.
  Arbitrary linked-worktree layouts associate; clones, independent nested repos, submodules and separate git dirs
  keep their actual supplied identities. This is local device-scoped association, not cross-device repo equivalence.
- **Observation reuse.** Startup probes; later prompt/capture hooks probe only when their cwd hash differs from the
  per-session hint or the hint is absent. `continuity-hook-hints/<session-hash>.json` holds only cwd hash/time,
  ≤1KB reads, atomic0600 writes, no-follow directory/file opens; known configured memory roots refuse the cache.
  Normal Stop/flush reuses the registry identity only when its exact cwd matches and the observation is ≤24h old.
  Registry observations are monotone by observed_at; a newer failed observation defeats an older success.
  Expired/missing/invalid hints fall back to exact cwd. The observation changes metadata only: a late stamp
  preserves episode id/body/hash/processed state. Chosen identity hashes are revalidated at the full bank parse.
- **Selection** (`continuity.select`): an exact episode id or full session id (`cicada_continue(session=…)`), else the
  most recent other session here by captured activity (the last kept turn's own time — `captured_at` only when no turn
  has one, since a re-capture runs long after a conversation — or the registry's later `last_prompt_at`), never file
  mtime; two sessions active within 15 minutes of each other are listed and the agent is
  told to ask once on the requested read. An incomplete requested read says "the most recent session Cicada could read here", never "the only".
- **Checkout priority.** When no exact-folder candidate exists, a fresh cwd-bound observation permits same-checkout
  selection with the same activity/15-minute ambiguity rule. Exact root and root-checkout tasks therefore outrank
  newer workers in sibling `.worktrees/*` or arbitrary linked worktrees. Only other checkouts in the family yields
  up to three episode/call choices: no worker-body parse, role adoption or `continues` stamp. A selected current
  conversation's freshness checks include uncaptured registry rows throughout the observed checkout. Explicit
  reads disclose a different observed checkout; they never mutate files or lineage. B1's direct carried role
  pointer remains separate and is not implemented by project identity.
- **Accepted limit.** Two simultaneous new sessions in one folder can defeat a fresh identity's newest-start check; ordinary selection applies because registry rows cannot distinguish this from stale identity after `/clear`.
- **The startup block** is always ≤ 240 characters: an unversioned `cicada_continue(session="<episode id>")`
  hint for questions about previous work, and *workspace state not checked*. It never includes role, title, request,
  reply or State excerpts, even with spare room. Ambiguity lists ids only if all listed ids fit; otherwise it points
  to `cicada_continue()` for the choices. An incomplete selected search adds "Search incomplete".
- **The requested read** quotes the first captured request and recent turns as history. Its "Not captured" line
  discloses a later prompt with no captured reply, a last request with no reply, turns past the capture
  limit (`capture_gap`), note-like person turns (`capture_flags`), a later session here that captured nothing, an
  incomplete search. It preserves identity, revision, consolidation status and whole-turn pagination.
- **One compositor** (`recall_text.compose_note`) measures the WHOLE note — header, primer, block, reading sentence —
  by the chars/4 proxy, ≤ `handshake.MAX_TOKENS`. The primer is built with a 300-token reserve when a block will ride
  (`handshake.load_or_build(reserve=)`, part of the cache key). The primer's existing fit order can shed people,
  focus, conversations and standing rows, then project `now:` and one-liners; it does not promise all project detail
  survives. The max-primer synthetic fixture preserves four project ids/names while shedding their `now:` details.
  If the light hint cannot fit, the reading sentence is deferred first (`READING_SEEN` is not advanced), then the
  primer becomes a pointer to `cicada_handshake`. The hint is preserved beside that lazy primer when it fits; no rich
  startup rendering is available. The reserve stays 300 tokens, not 500.
- **One deadline.** The route resolves the capture bank once and the worker runs, in order: one bounded registry
  transaction (SessionStart: `started_at`, the cwd's hash; a prompt: `last_prompt_at` — recorded even when the answer
  times out), assembly (deadline less 120 ms), composition, and — for a single chosen session with ≥ 30 ms left — the
  registry's `continues`. Registry work takes a 50 ms slice and answers `busy`/`skipped` rather than wait.
- **The index** (`$CICADA_HOME/continuity/<bank-id>.index.json`, beside the registry, never inside a bank): episode
  heads only (≤ 16 KB, to the first `turns:` key), never a full parse in a hook; no git runs on this path; its lock
  sits beside it, every file opened without following a symlink; no safe home or any I/O failure keeps it in process
  memory. Schema 3 keeps `cwd_hash` and validated identity hashes/times, never plaintext `project_dir`, titles or turns;
  persisted hashes are decoded separately from episode paths. A successful index write replaces earlier caches and removes extra cached fields,
  including when the episodes directory is empty, missing or unreadable, without rewriting any episode.
  A failed directory listing keeps
  the rows already known and marks the search incomplete; an exact episode id the index could not read is looked up
  directly; "nothing captured" for a later session is said only on a complete search.
- **The registry** (`continuity_sessions`, `$CICADA_HOME/continuity/<bank>-<hash8>.json`): per session the harness,
  the cwd's hash, `started_at` (earliest), `last_prompt_at` (latest), `continues` (first write wins), and optional
  `workspace_identity` (newest observation, including failed cwd-hash/time-only hints). Never inside any
  configured bank (realpath containment over the root and every bank).
- **The ledger.** The `hook_recall` row gains `continuity` (`latest|explicit|ambiguous|none|skipped_source|no_room|
  kept|deadline|error`), `rendering` and `registry` (`ok|busy|skipped|error|unavailable|none`) — enums only.
- **Measured** (`test_continuity_route_latency.py`, 16,000 synthetic episodes, warm OS cache, the index on
  disk): the whole route in a fresh process p95 ≈ 60 ms, warm p95 ≈ 40 ms. Building a missing index takes ~0.8 s; the
  recall process does it as it warms up.

**Proactive behaviors:** surface only *topic-relevant* nudges (never all of them), raise a pending
clarification naturally in the flow when the conversation touches its entity, and offer related
saved resources.

---

**The page's blocks for an agent (vision item 5, 2026-10-28).** `cicada_recall_detail` takes an optional `include`
(a list from `page_blocks.INCLUDE`: `relevance`, `summary` — In short, the 2–3 sentences Sleep writes for a long page
the person talks about often, on both doors (2026-10-29, `in_short`) — `sources`, `coordinates`, `list` (a list of saved posts' count and newest rows, G246), `looks`, `ongoing`, `marks` (what they marked in a book, ruling 64),
`citations`,
`history`, or `blocks` for all): the same `page_blocks.build` data `GET /entities/{id}` serves the app, worded after the page under
`## Page blocks` in page order, one line per block and one per row (a source's state and when it was checked, an
event's status and day with its claim id, each contributor's change count), and as `data.blocks` for the command
line (`cicada get <entity> --include blocks`; `cli_map` row `get`). Additive (Hyrum): omitted, the reply is byte for
byte what it was; it rides only a read from the page's start (`start` omitted), and a stored-words tail is a `data`
segment (G199 fencing). R12: the argument is in both doors' schemas. `history` is the one block that runs git. **Remote:
`history` is not offered** — the remote schema's enum leaves it out (G199 refuses it by schema), because no remote
scope covers a page's per-commit history: `read`'s `cicada_timeline` is bank-wide ids and counts, and the per-page rows
name models, sessions and commit words. Blame is not a block on either door. Without `sources`, an ongoing item in
the person's own words is named, never quoted (`claims.is_persons_words`, R-PJ23). **`citations` (ruling 48 (16)):**
the article's numbered sources as the app draws them — `[n] kind "title" (app, first – last)` for the first six, the
counts, and on a page whose prose cites nothing yet its beliefs as sentences (an inference marked, an ended one with
its day); without `sources`, a conversation's title (often its first words) and a belief in the person's own sentence
are masked (`page_citations.for_caller`). Offered on both doors.

**A list of saved posts' own page, for an agent (G246, ruling 81, Track 2b; dark: no such page exists until `saved_posts.HIDE_POSTS` is on).** `list_pages.line_for` words it wherever an agent reads it, from the saves each time and never from the page's text: `cicada_recall` heads the hit "list of saved posts, N saved, newest <day>" (no "last said") and adds one line; `cicada_recall_detail` appends the same line after the page (a caller with `sources`, or on stdio, also gets the five newest titles, the person's saved words; without it the count and the newest day alone), and `include: ["list"]` (in both schemas, `page_blocks.KINDS`) adds the block like any other. **Agent writes are refused** with one sentence (`list_pages.AGENT_REFUSAL`, code `refused`, nothing written and no proposal filed) by one check, `list_pages.is_list`, at the top of `cicada_write_claim`, `cicada_edit_page`, `cicada_merge_pages` (either page), `cicada_split_page` (preview included), `cicada_undo_join`, `cicada_link_entity` (the page being tied), `cicada_add_source` and `cicada_change_source` (the subject or the `entity` link), `cicada_create_project` (a name the page answers to must never adopt it) and `cicada_save_design` (its `subject`: a look would write a `## Looks` section onto the page; stdio and the tool door only, since the tool is never remote and has no command-line spelling), found by id or by name; the command line and `/v1` run the same bodies. The sentence names no page: a folder's name is the person's own word. Pinned by `test_list_pages_sources.py` and, with its code, `test_mcp_error_contract.py`.

**Prose item metadata (G118 sections, 1a-i).** `cicada_recall_detail` still returns
the raw markdown, including compact scalar `section_provenance` frontmatter when
present. The 150-bullet/80-episode fixture adds 10,739 bytes (approximately 2,685
tokens by characters/4, not model usage); dense stress adds 22,518 bytes. Default
elision remains a decision. This slice changes no MCP/perspective/CLI schema or
handshake and performs no legacy passage search; API section counts are independent
of current-claim coverage. Paid quote extraction is deferred, not part of this slice.

**Current-claim reads (G118/G93, 2026-10-07).** The recall claim leg, implicit
recall's claim lines and perspective's current block use `claims.is_current`.
Unsuperseded dated events also vote for subject relevance: that leg returns
page ids, never an assertion that the event is a current belief. Claim text in
implicit recall remains current-only; history readers expose events with dates
and state. Closure and successor metadata are preserved for every search hit.

**Questions come up naturally (owner, 2026-10-14).** Owner: questions should be "only relevant to the current
conversation", come up and be answered naturally, and be listed only when the person asks for them. The old contract
(call `cicada_check_nudges(entity_ids=<recall ids>)` after every recall, quote the Cause line, lead with the
Recommended option) appended a "conflict on <project>" block to an answer about who helps on that project, and
recall's own inbox block was a body-text token match (a recall for "alpha project" surfaced the decay question of
"beta project" through the word "project"). Now:
- **The server decides what may come up** (`inbox_ask_gate`, pure): an item passes only when its page is in scope
  (recall's `entity_ids` hold it, or the conversation names it — name, mention, id or the page's aliases, whole
  words) AND the conversation shares a subject word with the question beyond the page's name (its predicate, its
  options other than both/neither, its own words; `text_fold.subject_terms`, folded and lightly stemmed). An
  identity question (`clarification`, `merge_suggestion`) needs the name said. `normalization` stays app-only.
  **By meaning (ruling 86 (d), (e), 2026-12-01; `question_meaning`).** When the bank's search model is loaded and the open
  questions' vectors are built (in the background, per question file stamp, warmed with the index; never on the prompt's
  clock), the word test above is replaced by a **margin**: how much closer a question is to the message than the median
  open question (the message as a query, the question as a document: its page's name, its words and answers). A
  question passes at `MARGIN` 0.17, or `NAMED_MARGIN` 0.14 when the message names its page; an identity question needs
  its name said and 0.14. The hook never loads the model (`warm_local_embed_fn`); `mode="ask"` and recall may. A
  **fading** (`decay`) question comes up by meaning alone, at `FADING_MARGIN` 0.15 (its text is the page's name and
  what the page says it is), at most one and after every other, ranked by margin × quiet time × `question_order`'s
  score (`fading_weight`). Each day one is handed to an agent is an offer (`fading_offers`: `$CICADA_HOME/fading-offers/
  <bank id>.json`, ids and days only, outside every bank, not counted for a demo bank, a replica or Cicada's own
  spawns); two offers 14+ days apart with the question still open park the page (`inbox_tend`'s `unanswered` rule).
  Dry run 2026-12-01 on 250 of the owner's prompts: the word test raised one on 119, meaning on 68, fading on 3.
  **An everyday page needs two shared words (2026-10-27).** The owner's page, and any page whose own name (never an
  alias) is said in at least a quarter of the person's latest 200 conversations (`everyday_names`: the derived FTS
  index, at least 20 conversations, cached ten minutes; measured on the owner's bank: owner 36%, main project 34%,
  the assistant's name 32%, then a gap down to 18%), puts nothing in scope by being named or recalled: the
  conversation must share two subject words with the question (`EVERYDAY_TERMS`). A trace raised a question about the
  main project on a message asking to keep a record of the conversation for that project — its only ties were the
  project's name and one common word. Never a hardcoded name; an unready index means "not everyday".
- **Three readers, one gate:** `cicada_check_nudges(mode="ask", topic=<the person's words>, entity_ids)` (at most
  2, highest priority first; no `topic`, no question), recall's proactive block (`_relevant_inbox`, the query as the
  conversation, the session's skips honoured) and the recall hook (`hook_recall._open_question`, the prompt as the
  conversation; the item's predicate and options read from its file through `bank_index`).
- **The agent decides whether it fits** (contract item 2, the tool descriptions, the skill): ask in its own words
  after the request, never a banner, option letters or a quoted cause; otherwise leave it. `mode="ask"` renders a
  question to weave in — the question, the answers in words with their keys, Cicada's current guess once, why it is
  open as context — never the `Cause:` card.
- **Answered naturally:** when the person's words already answer an item, the agent records it without asking,
  `cicada_resolve_inbox(id, option_key or answer, quote=<their exact words>)`, and says what it noted in one short
  line (UX principle 2: a change the person never saw asked is still shown). Nothing can verify that an agent's
  `quote` is what the person typed, so it is kept as **the agent's relay, never as the person's verbatim words**
  (review B1): a small already-processed episode (`inbox_service._write_relay_episode`, `source: agent_relay`,
  `origin: inbox`) whose one turn is the agent's (`assistant`), stamped `relayed_by` (the harness's
  `Cicada-Author` name, sent by `cicada_resolve_inbox`), `session_id` and `inbox_item`. It is committed with the
  answer — the commit carries `Cicada-Author: user` and the relaying agent, plus `Cicada-Session:` — and cited as
  evidence on the claim the answer picks or writes (conflict pick, free text, clarification), so the span reads as
  the agent's words. `agent_relay` is untimed (`episode_time.UNTIMED_SOURCES`): the conversation is captured on its
  own by the Stop hook, so the relay never counts as a second conversation (no 2-conversation floor from one turn,
  G170). The ledger row says `answered_in: conversation` (an enum). A refused answer leaves no episode. A remote
  connection never sends `quote` (R-R22), and a demo bank never receives it — dropped by the tool and by the backend
  (review B2). Never a guess: only what the person said resolves an item.
- **On request:** `mode="list"` (the default) lists every visible item plainly, in the app's order (`question_order`;
  a remote connection's without the read counter) — "what is in my inbox", "what
  conflicts do I have". Every inbox reader in `mcp_tools` now reads an item as YAML (`read_inbox_item`); the line
  parser flattened a question's `options` into strings ("0) key: a").
- **Relation to G115/G98.** This is G115 item 6's relevance half (`inbox_ask_gate`, the `mode` argument) without its
  vector-score leg, and it amends G115's copy-only discipline (quote the Cause, lead with the Recommended option) —
  `recommended` and `cause` stay on the wire for agents and tests, never as copy to recite. G98's subject gates are
  unchanged and still run first (`nudge_visible`, `load_inbox`).

**Catching up (vision item 10, owner 2026-10-28).** Owner: "a nice quick, hop on a chat with cicada to catch him up
to speed … just have the user answer at first those things linked to more accessed entities", in "more human
concrete format". `cicada_check_nudges(mode="catchup")` is that chat's read (`mcp_tools.catchup_nudges`,
`inbox_catchup`):
- **What comes back:** the next `inbox_catchup.LIMIT` (3) questions the person can answer in conversation — every
  visible kind but `normalization`, `page_edit`, an agent request and the grouped "Confirm N links" review, and never a
  multi-valued conflict (G98: shown, never asked) — ordered by `question_order` (the expected change in what gets
  read: what the answer changes × how much of that page is being read, at most one of a type in a row, ruling 70; `features.md`, "The order is the expected
  change in what gets read"; a chain of same-person questions takes its best member's place). Each block has `Ask:` (the question in a person's words), `Why you are asking`
  (its reason, from the record), the answers with their unchanged keys, Cicada's guess once, and the call that records
  it on this door (`cicada_resolve_inbox(…)` on MCP, a `cicada inbox resolve …` line from `cli_map.spell` on the CLI).
  Decay is included here — it never comes up uninvited (`mode="ask"`), but a catch-up is the person asking.
- **Nothing repeats:** a session cursor (`inbox_catchup.Cursor`, `$CICADA_HOME/inbox_catchup/<hash>.json` — the hash
  of the bank's path and the session id, ids and a time only, outside every bank, forgotten after 12 h) holds what the
  session's catch-up already served; a second call moves on and says how many remain; `skip`ped ids stay out.
- **One person under several names** is ONE question: open `merge_suggestion` items about people that chain (A~B, B~C)
  come as "Are A, B and C the same person?" with every item id. A yes is never joined by the agent: the reply tells
  it to say it noted it — Sleep's tending reads the person's own words from the captured conversation and joins only
  on them (ruling 29 part 1, ruling 41); "different people" is `reject=true` on each.
- **Local doors only:** stdio, the CLI and a client machine's tool door. A remote connection is refused
  (`CATCHUP_REMOTE`) and its schema keeps `["ask", "list"]` (Needs the owner: remote access).
- **The wording layer** (`inbox_wording.spoken`, template-only, at read, never written; option keys, labels and the
  stored question unchanged — Hyrum; a conflict's options reach the reader through `present_options`, dated by when each
  value was said, `features.md`) also adds `Ask it like:` / `The reason, if you ask it:` lines to `mode="ask"`.
  Per kind: decay by the page's type ("Are you still interested in X?", "Do you still use X?", "Are you still in touch
  with X?") with "You mentioned it once, about two months ago, and I don't want to push you on it" for a one-off
  concept or skill; a duplicate pair or group as "the same person/tool/…?" ("your partner" for a relation-titled page
  with no name, never its title); a conflict on the person's own page in the second person, and the generic "Which is
  true about X (predicate)?" as "Which is right about X: a or b?", with both sides' ages; a clarification as "Who is X
  to you?" or "Who or what is X?" with when it was said; a "still?" question with its source cue ("…and your LinkedIn
  seems a bit stale, so I wasn't sure you still are"). Every question ends in `?` within 160 characters.
- **Use, derived (S1) - now one input of the order.** `page_use.scores`: per page, log₂(1 + conversations) × ½^(days since
  last said / 90) plus a 0.25 lift for its links, scaled to the busiest page; the owner's page is 1.0. From frontmatter
  only (`bank_index`), cached per bank on the entities directory's mtime (every page write is atomic, so a write moves
  it) and reused for a minute after a write (91 ms p50 to rebuild at 8,028 pages). It is the `use` half of
  `question_order`'s `exposure`; the other half is the page-read counter (`page_reads`, `storage.md`, "Page-read counter"),
  which is **not** the telemetry ledger: the ledger is machine-global and its rail is "nothing learned from it is
  auto-applied", so the order never reads it. `load_inbox` (so `GET /inbox` and the Home's "Needs you"), the catch-up
  and `mode="ask"` sort by the same score (derived on read, never stored). `mode="list"`, recall's open-question block
  (only when more than the five it shows pass the gate) and the recall hook's one pointer (only among more than one
  candidate) put their questions in the same order through `question_order.ranked`; the hook never loads the inbox.
- **The remote door's order carries nothing from the counter.** `mode="ask"` on a remote connection computes its order
  with `reads=False`: the counter's counts feed the home's own order, but nothing derived from them crosses that door.
  A remote connector's own reads do count at the home (they are the person's agents' reads: its surface is `remote`, and a
  remote `cicada_recall_detail` is an opened page), by the same surface
  suffixes as a local call (`-recall` shown, a page read in full opened, `cicada_backlog` not counted).
- **A conversation, not an interrogation (ruling 48 (8), owner 2026-10-28).** Each block also carries "What Cicada has
  on it" (`catchup_chat.context_lines` — the page's type, when last said, in how many conversations, a few current
  beliefs: the same lines the app's own turn gives its model), so a follow-up or a rephrase rests on the record; the
  head asks the agent to follow up when an answer opens something, say a question another way, move to a related one,
  and save what the person mentions in passing. The skill's "Catching up" section and the `catch_up` prompt say the
  same. No new tool: in a harness the agent itself is the conversational step; the app's chat has its own turn
  (`features.md`). Remote stays refused.
- **The prompt (S3).** The stdio server registers one MCP prompt, `catch_up` (`prompts/list`, `prompts/get`;
  `capabilities.prompts`), which a harness lists as a command (Claude Code: `/mcp__cicada__catch_up`); its text names
  only `cicada_check_nudges(mode="catchup")` and `cicada_resolve_inbox`'s real arguments (R12). The plugin skill has a
  "Catching up" section; the primer is unchanged (its token budget).

**Ask reads what is on the page (owner, 2026-10-14).** Two reproductions on a real bank (values redacted): "what is
the owner's full name?" answered "only a first name is recorded", the summary "truncated at 'R'"; "who is helping the
owner create <project>?" missed the people. The cause: each page's claims and prose shared one 3,000-character
budget, claims first, so a hub page (the owner's: ~178 KB, 6,008 claims) sent `body[:1]` of its prose and never its
aliases; and the context never followed a link. Now each page block carries its name, type, `also called:` (every
alias), its summary whole (frontmatter `summary`, else `## Summary`), claims ranked by subject words within 2,400
characters, and prose within its own 2,400 — the lead plus the paragraphs that share the most words with the
question, in page order (pages after the third get half). A question about the person themselves ("the owner", "the
user", "my", "me", …) reads the owner's page first. **Linked people:** up to 8 person pages linked to a retrieved page
— its claims (object or named in the text), its wikilinked or named sentences, its `related`, and person pages whose
own `related` names it (a backlink) — each with the lines that link them and, from its own page, a claim naming the
retrieved page; ranked by words shared with the question, then by where they were found, never by confidence. The
owner's page is never a source of links (it links to everyone) nor a linked person. Linked people are citable. The
synthesis rule 7 says what `also called` and `LINKED PEOPLE` are. `_claim_context` takes an id map (a scan per claim
was ~1.7 s on a 6,008-claim page). `api/tests/test_ask_hub_context.py` reproduces both at hub scale.

**Among equal lines the newest is shown (G288, 2026-12-21).** Page lines sharing as many of the question's words were taken in
page order, so of 60 equal facts the model saw the oldest 54. Within Key Facts and History (new lines go last) a tie now goes to
the last line, and the search model's allowance (`SIMILAR_TEXTS`) starts at the newest; an article keeps page order.

**A request for help is not a question of fact (G148, 2026-11-06, reworked 2026-11-07).** Asked for a recommendation, Ask answered as if
the answer were on the record: "memory has no inventory of your photography gear", though the lines showed the gear. The first fix was a
note beside the question, sent when `question_intent.asks_advice` read the question as advice. On the personalization pilot it wasn't enough,
for two reasons: the detector found 3 of 90 PersonalizationV4 questions, and a question without the note was declined (1 right of 21 on
PersonaMem-v2, closed-book 12); and with the note, "the ONLY source of truth" still headed the prompt, so answers opened on what memory
lacks and ran to about 1,300 characters.

So the head of `ASK_SYSTEM_PROMPT` now names two kinds of message, and the model decides which by what it asks for, in any language, with no
detector. **A question about what is on the record** keeps every rule: the context is the only source, never a guess. **A request for help**
(advice, a recommendation, a plan, a draft, how to do something, what would suit them or what they would likely do) is answered: first the
answer and one best choice, in two or three sentences, general knowledge shaped by what the context shows about them, closing on what came
from memory. General knowledge never supplies a fact about the person. The note is gone. `asks_advice` still widens the meaning leg, to up to 6
lines and 3,000 characters instead of 2 and 800, because a taste is rarely said in the question's words. With no model on the machine it says
no, and the question goes on as any other. Over 150 questions translated into 11 languages it finds 16 to 26 of 30 requests for advice, and over 2,456 English questions it fires falsely on 12. A question recalling a recommendation already given ("what advice did she give him?") is a question of fact, so its "other" examples hold those. A rule at the end of the prompt, with "the ONLY source of truth" left at its head, reached 3 of 8
preference questions; this reaches 6 of 8.

Nothing slept, haiku on answers and judge, one run each, before → after, with tokens per right answer:

| Set | Right | Tokens per right answer |
|---|---|---|
| PersonaMem-v2, 90 (closed-book 33 and 35) | 18 → 45 (p < .001) | 38,256 → 15,376 |
| PersonalizationV4, 90 (closed-book 30, recall's words with general knowledge 40) | 28 → 30 | 25,461 → 23,304 |
| 30 of those PersonaMem questions in German, Arabic, Japanese and Chinese, 120 (closed-book 30) | 10 → 42 (33 gained, 1 lost) | 74,419 → 17,713 |
| LongMemEval_S, 100 | 76 → 80, preference 3 → 6 of 8 | 10,358 → 10,151 |
| The wrong person's memory, 100 | 15 → 15, no flips | |
| LoCoMo slept, 200 | 159 → 159 | 12,861 → 13,046 |
| One LoCoMo conversation, questions of fact in the same 4 languages, 160 | 95 → 105 | 11,043 → 10,512 |

LoCoMo with nothing slept was not re-graded.

**Limits.** The personalization figures come from this harness's own judge, not the papers' protocol, and its single reading is noisy (two runs of one call flip 5 to 10 of 90; a plain `claude -p` keeps Claude Code's system prompt and grades far stricter). Figures are the majority of three judgments by the harness's own call; PersonaMem-v2 18 → 45 reads 16 → 43 and translated 10 → 42 reads 7 → 37, PersonalizationV4 shows no gap (`docs/research/2026-11-07-a-stable-judge-and-slept-locomo.md`). Translations are a model's, unchecked. Abstention on LongMemEval_S went 13 → 11 of 14, and the 3 answers judged wrong all plainly say memory lacks it, so that's the judge. The failure to watch is a fact read as a request for help, which would invite invention.

**Ask reads a wider window, on every question (G148, 2026-11-06).** A count needs every conversation holding one, and the window
was built for one fact: LongMemEval_S multi-session answered 5 of 20. `window_limits` gives every question 8 conversations, 12 lines
and 6,000 characters instead of 4, 6 and 3,000 (`SEARCH_*`). **2026-11-09 (beat-control):** 12 conversations, 24 lines and 12,000 characters, and the search model ranks every retrieved page's items on every question (`Searched.similar` is no longer limited to lists, inference, advice or another language): slept LoCoMo 156 → 163 of 200 (12 gained, 5 lost, p = .14) at 11,688 tokens a question; LongMemEval_S 80 → 79; `docs/research/2026-11-09-why-full-context-wins-on-locomo.md`. 2026-11-23: the meaning leg's room is counted against the lines, not the pages, and it reads 8 conversations (see "The meaning leg fills the prompt's room"). No shape decides it, since the shapes are word lists. `person_first`: an
agent's turn only fills what the people's turns leave, by a turn's role. Nothing slept, haiku, 100 questions, one run each:

| Window | Right | Multi-session of 20 | Tokens per question | Per right answer | Prompt chars p50 |
|---|---|---|---|---|---|
| 4 / 6 / 3,000 | 74 | 5 | 6,349 | 8,580 | 8,220 |
| **8 / 12 / 6,000** | **77** | **8** | **7,545** | **9,799** | **11,846** |
| 12 / 20 / 10,000 | 77 | 8 | 9,547 | 12,399 | 17,534 |

So it costs 19% more tokens a question and 14% more per right answer, for 3 more right of 100 (sign p = .58). Wider adds cost and
nothing else. The score's other part: knowledge-update +2, preference +1, assistant -1, temporal -1, abstention -1.

**Ask reads pages item by item, and the conversations' own words behind them (G148/G118, 2026-10-17).** LoCoMo conv-26
through Cicada scored J 52.5 against 95.0 for the same reader given the raw conversation; 17 of 19 wrong answers said
memory lacked a detail that was either on the page past a cut or in the conversation a shown claim points at. Two
causes: prose was taken a blank-line paragraph at a time, so a page's whole `## Key Facts` list was one paragraph
clipped to 600 characters; and Ask never read an episode although every claim carries evidence spans into one. Now:
- **Items, dated.** A page is read as `section_provenance.scan` cuts it — an article paragraph, a key fact, a history
  line, a link — in page order under its section label: the article's lead (or, with no article, the first items up to
  700 characters), then the items sharing the most of the question's words, within 4,800 characters for the first three
  pages (half after). The question's words exclude the retrieved pages' own names ("Caroline" is on every line of
  Caroline's page). Each item carries `[said <day>]`, the days of the conversations its provenance cites (the latest
  two); open questions are never read as memory. Claims go in without their empty optional fields (the validity
  envelope — id, current, validity, valid_from, valid_to, text — always whole), within 3,000 characters.
- **WHAT WAS SAID** (`ask_sources`). The shown claims and items that share the question's words point at episodes:
  a claim's evidence span (asserted; a `stale` span points at its episode only, never at other words) or an item's
  provenance (the episode). At most 8 episodes, ranked by how many question words the pointing claim or item shares;
  inside them, a turn is kept when it holds a pointed span or shares the question's words (minus scaffolding such as
  "how long"), at most 10 excerpts and 6,000 characters, each turn clipped around the span or first match, a short
  reply with the turn it answers and a question with its reply, then sorted oldest first (a count or a list reads
  breadth first, wider — "Lists and counts" below). Every line names its day and
  who spoke from the episode's own turn markers — the person (by the owner page's name), the assistant, or another
  person in a message conversation; an unmarked episode an agent saved through a tool door (`source` mcp/cli) is "an
  agent's saved note", never the person — and Cicada's gap line is never one. Read at answer time from bank files only
  (`evidence.source_document`): nothing is written, stored on a claim, indexed or logged, the question included.
- **Rules 8–9.** Only the person's own words are the person's statements (another speaker's are theirs); when two
  dated lines, claims or quotes give different values of something that changes, the later is current and the
  earlier history; a quote is not newer for being quoted and never overrides a current claim or a later line (the
  owner's eval, 2026-10-17: 19 → 31 of 56 right, but contradictions 1 → 4, older excerpts against a newer page fact);
  an undated line and a dated quote that disagree are both given; a relative time is resolved against its day.
- **OTHER CONVERSATIONS — the search leg (2026-10-19).** Ask was page-first: a conversation's words arrived only
  through a shown page's evidence or provenance, so when Sleep left a detail off the page (or the page holding it was
  not retrieved) the words never came, although plain episode search found that conversation (the owner's eval:
  25 misses about a known conversation; its words reached the prompt for 5, episode search ranked it top-5 for 16).
  Now `ask_sources.search` also finds the conversations by the question's own words, from the derived indexes only
  (no model, no write, the query never logged): the word index's passages holding **any** of the question's subject
  words, ranked over the whole text (so the middle of a long export is as findable as its head), fused by rank with
  the vector index's episode chunks. Each word is weighted by how rare it is across the bank's conversations; a word
  in more than half of them (the person's own name, "plan") counts for nothing, and a question made only of such words
  shows nothing. `gather_search` reads the best 4 conversations (index-only episodes skipped, ruling 30) and keeps the turns
  holding the rarer words (a word as the index matched it: at a word's start, any ending), at most 6 excerpts and
  3,000 characters, never a turn the page leg already showed — same speaker labels, days, clipping and context turns
  as WHAT WAS SAID, each line naming its conversation (`[ep_…]`). Rule 11: a shared word does not make a line about
  the question's subject; use one only when it plainly speaks of it, say its day, and list its id in
  `used_conversations`. The answer's `conversations` (`{episode_id, title, day}`; `POST /ask` `conversations`,
  `cicada_ask`'s "From conversations no page cites", the app's Ask "From conversations" rows that open the
  Reader — `app.md`) names the ones used — only ids that were shown; the episode id is
  what `cicada_write_claim` cites, so an agent can put the detail on a page. With no page retrieved, a conversation
  that holds the words is no longer a gap (the model is called); nothing from either leg is still the honest gap
  with no model call. Bounded: context build p50 +4–7 ms, prompt p50 +~1k characters on LoCoMo; on un-consolidated
  LongMemEval_S chats it put a turn holding the answer in the prompt for 39 of 48 questions
  (`docs/research/2026-10-17-memory-benchmarks.md`, "the search leg").
- **Which conversation is current; counts and lists (2026-10-19, Ask depth).** The leg ranks and counts over the
  conversations it can show: an index-only episode (a watched day, a list save — ruling 30) is marked in the word
  index (`docs.meta.index_only`, schema 6) and is neither counted in a word's rarity nor ranked, so thousands of
  watched days can't make a word look common or fill the ranking. A passage scores the weights of the question's
  words it holds; a conversation ranks by its best passage, then by the weight of all the words it holds. Then the
  question's own words decide its **shape** (`ask_sources.question_shape`, no model): a count or a list ("how many",
  "how often", "list every", "which … have I") is `enumerate`; a day it names ("on 9 April 2025", "March 3", "in June
  2024", "yesterday") or "the first time / originally / used to" is `anchored`; an outcome or a current value
  ("final", "ended up", "eventually", "currently", "still", "agreed") is `latest`; anything else `lookup`. A
  conversation is **on the subject** when it holds at least half the weight of the question's words the best
  conversation holds, two of them when that one holds two or more, and ranks in the fused top 20 ("the gravel bike"
  said again without "price" when the price was agreed is still the subject; a chat about any trip is not "my family
  trip"). `lookup` keeps the newest on-subject conversation inside the 4 read (one slot), `latest` the newest two —
  when several conversations on one subject match, the later one carries what happened (the outcome after the plan,
  the agreed price after the listing) — and a kept conversation shows its best turn before the rest of the budget
  fills by score. `anchored` keeps the conversations of the named day (at most 2) and never adds a later one; the
  best-ranked conversation is never pushed out. `enumerate` reads the 4 as any question does (but for whose turn
  counts — "Lists and counts" below), then adds one line (≤ 300 characters, no context turns) from each further
  on-subject conversation and each of the 4 the budget left without a line, up to 16 conversations and 3,600 more
  characters; its header tells the model to count each distinct event once and say the count covers what memory
  shows. A value question the gate takes for a count ("how many stars do I need") so keeps its own turns. Lines stay oldest first. Rule 11 adds: lines on one subject on different
  days — the later is what happened after (answer with it, the earlier as history, never "the outcome is not
  recorded" when a later line states it); a question about one past occasion is answered from that occasion, and a
  later line about something else never replaces it or what the entities and WHAT WAS SAID show. The page leg's WHAT
  WAS SAID keeps its own budget and comes first; the search leg never repeats a turn it showed. The question is
  embedded once per Ask: the page leg's claim search and this leg share the vector through the indexer's per-model
  query cache (measured: one query embed per Ask). Measured: `docs/research/2026-10-17-memory-benchmarks.md`, "Ask
  depth".
- **Two ends (2026-10-20).** A question about two moments needs both in front of the model. The owner's hard set had
  0 of 7 temporal questions right: "when I first … and by the time I later …" found the first conversation and not
  the later one; "between <month> and <month>" got one end and an adjacent conversation for the other; a gap came
  back one day off or as a range. One search over the whole question ranks the conversation holding most of its words
  first, and that is one end. `ask_sources.two_ends` (no model) reads the moments from the question's own words —
  "first … later / by the time / eventually", "between A and B" (with a time word or a date each side), "which came
  first, A or B", "A before or after B", "how many days since A when B", "go/change from A to B", the order of two
  or three quoted events or "the day …" items, a day or month named for each half, and Spanish "entre … y …", "de ser
  A a ser B", "al principio … después", "cuando volví a", "qué fue primero, A o B" (Spanish dates and a month named
  alone now count as named days); "two conversations 47 days apart" names a pair. "From A to B", "between A and B" and
  two named months are two moments only with a change, duration or order word OUTSIDE the matched words ("switching
  from vim to emacs", "the time difference between Madrid and Lima", "the flight between Lima and Madrid", "in May and
  June" are not); "which … first, A or B" needs a past verb and "first" closing its clause ("what should I do first"
  is advice); "first and foremost", "first of all", "primero que nada" and an opening "First, …" are no first moment. A
  count that is not a duration ("how many times between March and July", "¿cuántas veces…?", "¿cuántos libros…?")
  stays a count. A day the question names outside every end, and an outcome word ("final", "latest"), keep their own
  reservations beside the ends. Its shape is `two_ends`: each end is searched on its own
  words (the half, with what the question says around it; an end that names a month or day, or has fewer than two
  words of its own, also carries the whole question's) through the same two legs, and the best conversation for each
  end is kept inside the 4 read — from the end's own named month or day when it names one; of an end's first three
  conversations, the one whose best turn holds most of its words as whole words leads (the index matches a word's
  start, so "start" also finds "starter"). Two ends share a conversation when their best turns in it differ (a session
  resumed days later), or when the second has no other holding half as much of its words; a pair "N days apart" is the two
  on-subject conversations whose days are closest to N apart. Each end's conversation leads with its 2 best turns by
  the end's own words (each end's best first), and the leg's budget grows by 2 excerpts and 1,000 characters. For a
  two-ends question, or one that asks how much time has passed ("how many days ago", "how many months have passed
  since", "how long ago", "¿hace cuántos días…?" — not a length: "how long is my commute"), the prompt adds
  TIME BETWEEN THE CONVERSATIONS: every distinct day a shown line was said — the LOCAL calendar day of its turn's
  stamp (`ask_sources.local_day`, the day `current_day` counts in; a turn at 01:30 local is stored on the previous UTC
  day) — numbered from the earliest, today's number, and for each end its best-matching conversation, the day of the
  end's own best turn there and the exact gap from the end above (days, weeks, about months)
  — computed from the dates, never left to the model to estimate; it says a kept conversation is a best match, not
  proof (rule 11), and that an event told as "yesterday" or "last week" moves by that much. The system prompt is
  unchanged. On the broad public benchmark sample (LongMemEval_S 100, LoCoMo 10 conversations) every prompt outside
  the temporal categories stayed byte-identical — a measurement on those sets, not a guarantee for every question.
  Measured:
  `docs/research/2026-10-17-memory-benchmarks.md`, "Two ends".
- **Lists and counts (2026-10-20).** A count or a list needs every conversation that told the thing, with the line
  that tells it. The broad sample (#380): LoCoMo multi-hop 65 J against the whole-conversation control's 96, its
  answer turns in the prompt for 147 of 322; LongMemEval_S multi-session 11.7 %, 28 of 71 — answers counted what
  they saw, one or two short. Three causes, three changes, no model in retrieval:
  1. *Whose turn tells it.* The other side of a chat repeats the question's words ("weddings are such fun to attend")
     and its turn beat the person's own line that told the event. `ask_sources.asked_about` reads who the question
     is about from its own words — the person (first person — in Spanish also the verb alone: "he leído", "fui",
     "compré" —, "the user"/"the owner", or their name: all of it or its first word, never a shared surname alone),
     the agent ("you"), another speaker named by their label or the conversation's
     correspondent. In a conversation where it asks about some speakers and not all, another speaker's turn counts
     `OTHER_SPEAKER_SHARE` (0.5) of its words' weight, less the weight of the asked speakers' names it holds (said by
     someone else a name only addresses them); a turn holding nothing more is dropped (`_about_first`). Window and
     breadth both. The window is otherwise read as before: a version that also gave each window conversation one
     line before a second from any lost a knowledge-update answer turn ("how many stars do I need": the correction
     in the newest conversation) and was dropped.
  2. *Lists asked as plain questions.* `question_shape` now also reads as `enumerate`, only when nothing else in
     the question says what it is (no named day, no outcome word): "where has <name> camped", "what are <name>'s
     hobbies", "what are the names of …", "which of my …", "what kind of indoor activities has …" (`_LIST`), and
     Spanish counts and lists ("¿cuántas veces…?", "¿cuántos libros…?", "en total", "¿qué libros he leído?",
     "¿cuáles fueron los resultados?" — a plural noun after "cuáles son/fueron"). Never a list: a plural that names
     one thing about a subject (thoughts, opinions, views, feelings, reasons, chances, odds, details, plans;
     pensamientos, opiniones, razones, planes, detalles — `_ONE_THING`), "which of my laptops is faster", "where have
     you been", "¿cuántos años tiene…?" (an age), "todos los días" (a habit), "¿qué más has hecho?". A superlative ("the most", "favorite", "best") asks for one thing and is never a list — also
     for the older "which … have I" form. `two_ends` reads exactly the forms it read before. A list made only of
     words common across the bank ("what books has <name> read" in a chat about books) keeps them at the low
     weight their rarity gives instead of showing nothing (`_lexical(common_share=1.0)`, only when no word of the
     question is rare).
  3. *A page's whole inventory.* "What activities does <name> partake in" shares no word with "went camping at the
     beach", and the page leg showed only the items sharing the question's words (Sleep's page held the camping
     lines; the prompt held 7 of its 119 items). For an `enumerate` question that names a page (its name or an
     alias, as words — never the person's own page because the question says "I"), among the first three pages the
     items the question's words leave unchosen are ranked by the search model the conversations' table was built
     with (`SqliteVecIndexer.similarity`: the question as a query, the items as passages, cosine; computed now, never
     stored, nothing logged) and fill the page's existing prose budget (4,800 characters) nearest first. Bounds
     (review of #381): only a model this machine runs (`vector_index.runs_on_device`: `onnx_embedder.find` resolves
     it, never an OpenAI or OpenRouter id — a hosted model would be sent the page's text at answer time; otherwise
     no ranking); one allowance of `SIMILAR_TEXTS` = 120 items for the whole question across every page it ranks,
     each clipped to `SIMILAR_CHARS` = 240 characters (120 × 240 ≈ 0.3 s warm on the Neural Engine; whole long items
     were ~4 s, three pages ~11 s); the Core ML passage functions load within `PASSAGE_LOAD_WAIT_S` = 1.5 s
     (`CoreMLEmbedder.passages`), else the ranking is skipped and the load goes on in the background; any failure
     turns ranking off for the rest of the question.
     Each such item's conversation leads to WHAT WAS SAID like any chosen item's, and there a turn qualifies by the
     item's own words (two of them, or its only one; an item with none of its own leads nowhere) — the line that
     told it. WHAT WAS SAID for a count or a list is
     read breadth first: each pointed conversation's best turn (≤ 300 characters), in rank order, up to 16
     conversations, then second turns, within 24 excerpts and 7,200 characters (`BREADTH_*`; was 8 / 10 / 6,000).
  No computed list of distinct occurrences is added: without a model, an event retold in a second conversation
  can't be told from a second event, and a conversation count stated as a number would anchor the model on it.
  Bounds: the search leg's breadth +1,800 characters, WHAT WAS SAID +1,200; the page fill uses the budget the page
  already had. Measured: `docs/research/2026-10-17-memory-benchmarks.md`, "Lists and counts".
- **Judgements and Spanish (2026-10-20, G148).** Two gaps the broad sample and the owner's hard set showed, each fixed
  with no model in retrieval:
  1. *A judgement is reasoned, a fact still declines.* LoCoMo open-domain scored 48.8 against 75 for the
     whole-conversation control; 37 of 42 misses said memory doesn't state what the record gave grounds to judge.
     `ask_sources.asks_inference` (no model) reads a judgement: a likelihood word (likely, probably, possibly,
     suspected, "do you think", "be considered"; probable, posible, quizás, tal vez), a leading "based on"/"in light
     of"/"según", a choice of what someone lives nearer to — or a conditional about someone else (review of #385):
     would/might/could, or a Spanish third-person "-ría" ("sería", "podría", "le gustaría", "disfrutaría"), only next
     to a name or he/she/they (a Spanish "le", "a <name>", "de <name>" too). Never about I or we ("which restaurant
     would we go to"), a thing ("when would the dentist appointment be"), "could not"/"couldn't", a request to the
     agent ("could you", "-rías": "¿sabrías decirme …?", "please"), or a conditional only reported ("what did she say
     she would do") — unless a likelihood word asks for a judgement. Over the whole of LoCoMo it fires on 48 of 96
     open-domain questions and on none of the 1,890 others (adversarial included), nor on the broad sample's 100
     LongMemEval questions. Only such a question gets the `_INFERENCE_NOTE` block after the question (the system prompt is
     unchanged): give the most likely answer marked as an inference ("Probably …, because …"), with the lines it
     rests on; general knowledge may connect the record to the question's terms but never supplies a fact about the
     people; "memory doesn't say" is not the answer when the record bears on it; confidence below 0.7. Its named
     pages' items are ranked by the search model as a list's are (`Searched.similar`, same bounds).
  2. *A Spanish question by meaning.* A Spanish question over English conversations put none of their words in
     front of the model: every word leg (claims and page items by shared words, WHAT WAS SAID, the search leg's
     turns) matches words. `ask_sources.question_language` (no model) reads a Spanish question: Spanish function words outnumber English ones,
     an article or "de"/"y" next to a capitalised word counting for neither ("Juan de la Torre", "Los Olivos"), and a
     question opening with an English question word or auxiliary without "¿" is English;
     `by_meaning` is then true — never, on recall, for an English question whose words the record lacks, which is how an
     abstention looks (the first cut turned "what is the name of my hamster?" into a lookup; for Ask see "The meaning leg fills the
     prompt's room" below). The meaning leg **leads** only when the words can't (review of #385:
     the owner's Spanish questions over his own Spanish conversations fell 50 → 43 % when it always led): no word of
     the question is weighed, or most of the `LANGUAGE_PASSAGES` = 3 nearest passages are in another language
     (`text_language`, function words). Over conversations in the question's own language the words lead exactly as
     for an English question — #381's count and list path included — and the meaning leg only **adds** at most
     `MEANING_EXTRA_EXCERPTS` = 2 lines (800 characters) after them, a conversation the words left out first
     (`Searched.adds`); the page leg reads as for any question. Leading:
     the vector leg's nearest passages (`Searched.passages`, the chunks' own text, no extra search) lead the search
     leg — each of the first `MEANING_EPISODES` = 4 conversations shows the turns of its `MEANING_PASSAGES` = 2
     nearest passages ranked by the search model on the question less the bank's common words (`turn_similar`, an
     allowance of `MEANING_TURNS` = 96; gap 3 below), one per conversation first, taking
     turns with what the words found; a day the question names leads (that day's conversations, read whole when the
     vector leg missed them). The full-budget pages rank their first `_NEAR_SCAN` = 24 claims and their items by the
     search model (`MEANING_TEXTS` = 160 for the question): the `_NEAR_CLAIMS` = 4 nearest claims point to WHAT WAS
     SAID, and a pointed line leads to its turn by the line's own words (`gather(follow=True)`). The prompt says the
     lines were found by meaning and adds `_SPANISH_NOTE` (the record may be in English, Spanish or both; answer in
     Spanish). Same on-device-only bounds as the list ranking; without the search model a Spanish question reads as
     before. Also, for a Spanish question only (`ask_sources.question_terms`; in English several are names — "Ella",
     "Han", "Como" — so the shared `text_fold.SUBJECT_STOPWORDS` is unchanged): Spanish function words are not subject
     words (`text_fold.SPANISH_STOPWORDS`), Spanish tense words leave the search words (`ES_TENSE_WORDS`), Spanish time
     phrasing reads as English does ("por primera vez", "al principio", "solía" → anchored; "al final", "actualmente",
     "todavía" → latest), and past-tense cues and a preterite's "-ó" ask for history. "ayer", "anteayer" and "hace
     tres días" name days. English prompts are
     byte-identical except the judgement questions'. Measured: `docs/research/2026-10-17-memory-benchmarks.md`,
     "Judgements and Spanish".
- **Every language, no dictionary (2026-11-06, G148).** The word index holds an unspaced run (kana, Han, Thai, Lao, Khmer,
  Burmese) as one token, so a word inside it could never be found. `text_fold.unspaced_pairs` turns such a run into
  overlapping character pairs on both sides (`pas.pairs`, `subject_terms`), and rarity decides which pairs count; there
  is no per-language dictionary. `text_fold.term_pattern` is the one pattern over folded turns. `question_language` and
  `text_language` return `"other"` for text with no function word of either list, so `by_meaning` holds and the meaning
  leg carries it. **Measured** on one LoCoMo conversation held and asked in each language (40 questions, translations by
  a model, unslept), Ask graded: de 35→45, ar 25→42.5, ja 0→42.5, zh 0→62.5; en 60, its reach and prompts unchanged. The
  same questions over someone else's memory: 0 of 160 right. **Still language-bound:** `question_shape`, `named_days`,
  `asked_about`, the inference and implied detectors and `text_fold`'s stopwords and stem are word lists; names and claims
  tables have no pairs, only `pas`; Arabic clitics and Korean particles match by prefix alone; Sleep in other languages
  is unmeasured.
- **Implied facts, English over Spanish, names across languages (2026-10-20, G148, the gaps after #385).** No model in
  retrieval; measured in `docs/research/2026-10-17-memory-benchmarks.md`, "Implied facts and the record's language".
  1. *A fact the record only implies.* `ask_sources.asks_implied` (no model) reads a question worded as a fact whose
     answer is usually shown, not said: a state, country, continent or holiday ("which US state …", "in what country
     …"; "state" only beside a place or a verb of place, never a status — "what state is the PR in"), an age ("how old
     is <name>"), a preference ("which … does <name> prefer"), the common name of something described ("what card
     game is <name> talking about", "which popular composer …"), a yes or no about someone ("does <name> live in …",
     "is <name> married") — someone a person page in front of the model names, or he/she/they; "is Docker running?"
     is not one — and "who is <name>?" alone; Spanish forms too. Never a judgement (that keeps `_INFERENCE_NOTE`),
     never about I, we or you, never a request. Such a question gets `_IMPLIED_NOTE` after the question, stricter than
     the judgement note: a line that states it wins; when none does but the lines plainly imply it (a city's state or
     country, a day's holiday, a described thing's well-known name, what someone's words and doings show) the answer
     is marked "Probably …, because …" with its lines and days; general knowledge may make the link, never a fact
     about the people; an inference is only about whom the question names (what the lines say of someone else is
     theirs — LoCoMo's adversarial shape); a loose link is still a decline; confidence below 0.7. Its named pages'
     items are ranked by the search model as a judgement's are. Over LoCoMo it fires on 31 of the 48 open-domain
     questions the judgement detector leaves out, and on 25 of the other 1,890 (4 adversarial, 3 of which name a
     person page); on none of the broad sample's 100 LongMemEval questions.
  2. *An English question over conversations held in Spanish.* `ask_sources.record_language`: when the nearest
     passage of one of the vector leg's first `MEANING_EPISODES` conversations is in another language than the
     question (`text_language`) **and scores at least the search model's floor** (`RECORD_FLOORS`: EmbeddingGemma 2
     0.72; a model with no measured floor never takes this path), the question goes by meaning too
     (`Searched.record_lang`) — decided by the record's language and evidence that a passage speaks of the question,
     never by the question's missing words (an abstention looks like that). Review of #390: on a record in both
     languages the nearest passages always exist, so without the floor "what is the name of my hamster?" went by
     meaning onto unrelated Spanish turns. On `locomo-es-turns.json` the nearest Spanish passage of 24 never-said
     questions scored 0.635–0.717 and of answerable ones 0.625–0.821 (70 % at or above 0.72): no floor separates them
     cleanly, so it sits above every never-said one and the rest read as on dev. It **leads** when most of the
     three nearest passages are in the other language; otherwise it **adds** at most two lines beside the words, from
     the other-language passages only (the words read the question's own). The prompt adds `_RECORD_LANGUAGE_NOTE`
     (a translated name is the same thing, a line that does not mean what is asked is no answer; answer in the
     question's language). Over a record all in the question's
     language nothing changes: every English prompt of the broad sample's banks (382 LoCoMo, 100 LongMemEval_S) is
     byte-identical to dev but the implied-fact questions'.
  3. *A name in one language, the conversation in the other.* The claims vector leg already finds the page by its
     translated name ("la academia de baile de Jon" → the dance-studio page, four of four pairs checked); aliases
     bridge only what Sleep recorded; the word legs never can, and no word list is added. What did not bridge was the
     meaning leg's turn choice: it ranked only a conversation's nearest passage, and the speakers' names won it — in a
     two-person chat every greeting names the other ("¡Hola Jon! ¿Qué tal?"). Turns are now ranked on the question
     less the words said in most of the bank's conversations (`_without`, the word index's own `COMMON_SHARE`), from
     each conversation's `MEANING_PASSAGES` = 2 nearest passages (`MEANING_TURNS` 48 → 96). This also changes every
     Spanish question's prompt (#385's path). LoCoMo's two Spanish film-title misses were not a language gap: the
     conversation never names the film in either language.
- **The `sources` scope.** `answer_query(source_words=...)`, `POST /ask` `sourceWords` (default true): `cicada_ask`
  passes `ctx.raw_excerpts`, so a remote connector without `sources` gets no conversation words in the prompt (R-R22)
  — neither leg runs for it.
- **Watch history (owner ruling 2026-10-18, `capture-and-sleep.md` "Indexed, not consolidated").** A question about
  watching — a watch verb (watch/watched/watching), a platform (YouTube/TikTok), or a channel the record holds named
  whole (`watch_history.is_about_watching`; never a bare "video" or "channel": "how many channels does our chat
  workspace have?" keeps the honest gap, review of #341) — also reads the record, engine-free (`watch_history.lookup`):
  a month it names answers with that month's summary, otherwise the watched videos whose title or channel holds its
  words (whole words, the best-matching rows, dated, the newest 40), each line naming its day's episode. The lines go
  in a WATCH HISTORY block after the entities, only with `source_words`, and the answer may rest on them alone (no
  page retrieved is then no longer a gap); an `ep_` id the model lists is dropped from `used_entities`, never read
  as an invented entity. `cicada_recall_detail` on a page whose name or alias is a channel in the history appends one
  derived line (videos, days, first and last day; `watch_history.channel_line`), never stored and never a mention;
  `cicada_timeline` counts a watched day on its day ("Watched N video(s) on YouTube") instead of as a capture.
- **Ranges (2026-10-18).** A month worked and a range did not: on the owner's bank (99 month summaries, 2,532 watched
  days) "which channels have I watched the most this year?" answered "no per-channel counts exist". `asked_span` reads
  the range in English, deterministically — since/after X, between/from X and/to Y (a day, a month by ISO or name, a
  year), the last N days/weeks or calendar months/years (the same day N months back), this/last year/month/week, a
  named year (several: first to last), ever/all time — and a question asking "the most", how many/often, or when
  something was first/last watched with no range counts all time. A named month with "this/last year" ("in March last
  year") is that month of that year, read from its summary. `summarize` counts the range from the watched days themselves (not by adding month summaries,
  whose lists stop at 15 and under-count a steady channel), with no model, into one table: totals, the 20 channels
  watched most (videos, days, weeks, first and last day), the 10 come back to in the most weeks, the 10 videos watched
  on the most days, a line per month (up to two years) or per year with its top channels (at most 24), and for up to 5
  channels the question names (every word of the channel's name in the question, never fuzzy) their first and last
  watch in the range; then at most 15 watched videos matching the question's other words. The rows come from one
  cached frontmatter read per bank, refreshed when a day file moves. Size does not depend on the range: ~4–6k
  characters and ~0.1 s warm for 50k synthetic rows over 2,532 days (cold ~1.5 s, the bank's frontmatter scan).
- **The computed record outranks an earlier note about the system — and nothing else (2026-10-18).** The same answer
  quoted an agent's saved note from earlier that day ("the history had not yet been read by Sleep") as current: the
  block carried no time, so rule 9's "later wins" could not order a same-day note against it. The block is now headed
  COMPUTED FROM THE RECORD NOW with the minute it was counted and the record's last watched day
  (`watch_history.last_day`): an export is a snapshot, current only through that day. Synthesis rule 10: the block
  outranks only an earlier statement about the memory system's own state (not yet imported, read, processed or
  counted), never repeated as current where the block shows the record; the person's own words are never overridden
  by it — what they say about days after the record ends is newer and is used for those days. A prompt rule, not a
  filter: the note is a real conversation the answer may still need, and only the model can tell a system-state
  sentence from the person's own words.
- **Citations name what grounded the answer (2026-10-18).** A citation's `source_episodes` was the page's whole list:
  on the owner's page, several hundred ids, every conversation that ever touched it. It is now at most 5
  (`ask_service.MAX_CITED_EPISODES`): the conversations behind the claims and items this answer put in front of the
  model — those whose words reached WHAT WAS SAID first, then by the question's words the pointing claim or item
  shares, newest first — or, with nothing pointed (claims without evidence, a linked person), the page's newest; and
  `source_episodes_more` (`sourceEpisodesMore` on `POST /ask`) counts the rest. `cicada_ask` renders
  `(episodes: a, b +N more)`.
- **Cost.** On the benchmark bank the context build is ~20 ms (p95 ~30 ms, warm); the prompt grew from ~6–8k to
  ~8–17k characters. `api/tests/test_ask_source_words.py`.

**Ask's days (G136, 2026-12-22).** Every agent door keeps a day exact (`2026-12-19`): `cicada_ask`, `/v1` and `POST /ask`
send the model's words as written. A person's surface says it in words as it shows it: the Mac as it draws
(`AskDays.swift`), the phone's door as it answers (`day_words`, only `phone_memory.shown`). The year is said only when it
isn't this one, and a quote, code, a link, a file name or an id keeps the day as written. The notch has no Ask.

**Ask failure words (G148, 2026-11-06).** When Ask's model call raises, `ask_failure` sorts the exception with the
classifiers Sleep uses (`engine_errors` classes, `agent_engine.limit_kind_of`, `engine_cause`, `sleep_drain.offline_cause`
— no keyword list of its own) into a closed code and `answer` becomes one sentence: what happened, what to do, and when it
resets only when the vendor gave the time (`plan_window`, `plan_weekly`, `overage`, `plan_limit`, `key_limit`,
`rate_limited`, `key_refused`, `network_blocked`, `model_unknown`, `engine_unavailable`, `timeout`, `offline`; `no_engine` is told before a
call). The retrieved pages are still named, confidence is 0, no figure or price appears (ruling 12), an exception's message
never does (G199: class and code in the log only), and a named failure is not asked twice (the reply retry is for a reply
that could not be read). A reply that could not be read twice, or an exception that names none of the codes, degrades as
before (confidence 0.15, "could not synthesize"). **Wire (additive):** `POST /ask` carries `failure` (the code, or
`unreadable`; absent on an answer) and `resetsAt` (unix seconds); `cicada_ask` and `/v1` carry the same words in the
answer text. **The MCP tool's direct path** (backend down) resolves the engine as the route does
(`engine_select.resolve_settings`, one `ask_service.scoped_llm_fn`): before this, the unresolved default Auto reached
`key_missing`, which is true for an unresolved Auto, and a person with a signed-in plan was told there was no engine. A
backend that takes the request and outlasts the wait (`ask_failure.ASK_WAIT_S`, 600 s, the engine's 300 s a call twice) is
not answered again directly: the tool says Ask is still working, so the job runs once.

**Ask is a loop over Cicada's read tools (G257, 2026-12-05).** Every door (`POST /ask`, so the app and the CLI, and
`cicada_ask`'s direct path) calls one body, `ask_loop.ask`. On an engine that loops, the engine answers one JSON object
per call, either up to 3 tool calls or the answer in Ask's fields, and Cicada runs the tools in-process and calls again.
A reply carrying both runs the calls and drops the answer, written before reading them; once no more calls are allowed
(a bound below) the answer stands.
The tools are `cicada_search_conversations`, `cicada_sources`, `cicada_recall`, `cicada_recall_detail` and `cicada_ask`
(the single prompt, `answer_query`, in-process). They are the MCP bodies, checked by `tool_contract` against the MCP
schemas (`test_ask_loop` holds them equal). Each step is an ordinary call through `resolve_llm_fn` (stage `ask`, Ask's
role model, its own breaker scope), so a plan call keeps `--safe-mode`, `--tools ""` and no `--mcp-config`. The loop is
read only: no episode, no write, only the read counts Ask already makes. A caller without `sources` gets the page tools
alone. **Bounds:** 10 tool calls, 6 engine calls, 6,000 characters a result, 48,000 in all, 150 s; past any bound the
next step must answer. **Breadth:** a conversation search the engine leaves without a `limit` shows 25 hits
(`ask_loop.SEARCH_LIMIT`, which fits one result), not the tool's own 10, so how much of the record a list or count
question sees no longer depends on one model's habit; a named limit holds. The MCP tool's default for outside agents
is unchanged. **The first search (G274, 2026-12-15):** a caller with `sources` gets one conversation search before the engine's
first call, Cicada's own, on the message's own words (at most `FIRST_QUERY_CHARS`, 500), shown as result 1 under a one-line note;
the same message opens the same way whatever the engine would have typed, and the engine answers at once when the first
results hold the answer. It counts as one of the tool calls. Measured over 4 rounds on both sets, against the same ticket's control:
right answers +1.50 per 100 (95% -0.20 to +3.20), tokens per right answer -18.5%, steps 2.41 to 1.68 (LoCoMo) and 2.85 to 2.17
(LongMemEval). **Hits as lines (G271, 2026-12-10):** the loop reads a search reply as one short line a hit, `conversation#turn day speaker: text`, the source once in a header (on each line when hits mix sources), and a turn an earlier search showed is named, not repeated; a reply it cannot pair keeps the tool's own text. Outside agents get the tool's reply unchanged. **Newest wins (G270, 2026-12-10):** the loop's prompt tells the engine that of two lines giving different values of something that changes, the one said on the later day is current and the earlier one history, never the earlier for being more detailed or repeated, and to search again from the newest line's day before answering what something is now. **Counts (G257, 2026-12-10):** a message asking for a count or a total (`ask_loop.counts`) carries one note when the caller has the conversation tools: count from the conversations until a search finds nothing new, list each distinct item with its conversation and day, and say a thing never mentioned is not in the memory rather than 0. **Fallbacks:** no engine, or a named failure (`ask_failure`'s codes, not asked twice), keeps
Ask's own answer for it. Two unreadable replies, or a loop with no answer, gives the single prompt's answer. The answer
cites only page and `ep_` ids a tool showed. **Engines:** the plan CLIs (Claude, ChatGPT, Cursor, OpenCode, Grok,
Antigravity), a key (the provider SDK or litellm) and the `ant` sign-in loop. A model on this Mac (`local`, or an
`ollama/` id) keeps the single prompt. `CICADA_ASK_LOOP=0` keeps the single prompt everywhere, for comparison only. The
one log line per loop holds counts and enums (`outcome`, steps, calls per tool, seconds), never text. Ask does not
stream, before or after this change. The bench path is `ask-loop` (`benchmarks/public`). **Effort:** a loop step asks the seam for `{"reasoning": {"effort": "medium"}}` (`providers._reasoning_effort`:
the plan's `--effort`, a provider SDK's effort, OpenRouter's own field), the level the bench ran; at Ask's "reasoning
off" haiku stopped after one search. **Measured** (LoCoMo-200, plan): sonnet 179 and haiku 163 against Ask's 162; see
G257.

**Ask grounding (G93/G118, 2026-10-07).** `/ask` and `cicada_ask` use the same
validity-aware context. Each structured claim sent to synthesis has its id,
observer/trust, current flag, start, close, stated end and successor; historical
rows explicitly say history, superseded or withdrawn. Metadata is assembled
before text is clipped; raw claim fences never enter the prompt. Current
questions receive current beliefs and unsuperseded events as dated progress,
never as continuing states. Page prose remains explicitly labeled unversioned
background that may be outdated; structured validity takes precedence. Sentences
repeating a closed non-event literal are removed from current-question context. Explicit past/change
language (including an as-of date) enables labeled history and adds the FTS
history leg; this is an English intent heuristic, not a model classification.
The synthesis rules require historical answers to state the validity dates and
never repeat a closed belief as current. Citations recheck claim provenance
against the loaded markdown. A deleted page is never revived from indexed text;
Pages with only closed beliefs and no usable background return an honest gap
without a synthesis call.
The historical lexical leg removes question/date words before matching, warms
a cold disposable index synchronously only when no usable index exists, honors
the default freshness TTL on warm reads, and takes matching historical subjects
before generic semantic neighbours. Prompt budgeting reserves claims from both
sides of a change. Implicit recall rechecks each selected page's claims against
markdown; every type's recall summary strips claim fences before truncation.

**Ask's retrieval does each piece of work once (perf 2026-10-24).** The prompt is byte for byte what it was (40
synthetic questions compared); on the owner-scale synthetic bank the time to the model call went p50 599 → 443 ms,
p95 810 → 663 ms. A page's closed claims are tested against its sentences through one predicate built per page
(`ask_service._repeater`: the texts folded once, the literal values in one pattern) instead of claim by claim with a
pattern compiled per claim; a citation's evidence reads the claims retrieval already parsed; `text_fold.subject_terms`
works out each text's words once (an LRU of 16,384 texts, a fresh set per call). The model call is still ~90 % of an
Ask: ~1.2 s of fixed CLI start, then output (~800 tokens at haiku, about half of it thinking; `--effort low` measured no
faster).

**Ask on a busy page and a named page (2026-10-23 live test).** Three defects, one fix each:
- *The newest fact reaches the model.* A page's claims were ordered by the words they share with the question alone
  and then cut by the prompt budget, so on a page of hundreds of current claims "latest release: 0.3.1" beat "released
  version: 0.6.0", said two weeks later. `ask_service._rank_claims`: for a question with no past cue (`_wants_history`),
  the claims sharing a word alternate with the same claims newest first (`_claim_day`: `valid_from`, else
  `recorded_at`, else the id's day), the rest follow newest first; "latest/now/current…" (`_asks_latest`) puts the
  newest first. A past question keeps the word order, newest first among equals. Confidence never ranks. And
  `text_fold.stem` folds a silent final "e", so "release" and "released" are one word.
- *A sentence is never a page.* A claim's object is sometimes a whole sentence; resolving it as a page raised
  `OSError: [Errno 63] File name too long` and the error emptied the whole retrieval ("no page exists" for a page
  recall found). `id_utils.is_page` refuses a name past 255 bytes and any `OSError`; both resolvers and
  `ask_service._load_entity` use it, and one bad claim hit is skipped, never fatal. The same error broke Sleep's
  Stage 5.5 wikilink step, which resolves through `id_utils` too.
- *A page the question names is retrieved.* Ask is claim-first; `ask_service._named_pages` adds recall's lexical leg
  (`search_service.lexical_entity_hits`), kept to pages whose whole name or alias the question says, ahead of the
  vector hits.
- *Latency.* Of a median ~12 s (max ~22 s), the model call is ~10–19 s (the telemetry's `duration_ms` for
  `stage: ask` on the plan: a `claude -p` spawn writing 1–3k output tokens); retrieval and the context build are
  ~1 s warm, ~2.5 s cold. No cut was taken: the output is the answer, and a smaller effort would trade quality.

---

**Skills through Cicada (the Skills page, owner 2026-10-15).** Three stdio tools, never remote (`NEVER_REMOTE`),
each with an exposed CLI row (`cicada skills list|propose|create`), one body each in `mcp_tools`:
- **`cicada_skills`** — every skill in this Mac's agents' folders (`skill_folders`), per agent (*on*, *through* another
  folder it reads, *off*), its source and version, the last update check (no fetch: the person checks), a tool skill
  whose text is older than its tool, permissions in words; then the catalog's suggestions, agents' drafts and the
  requests waiting. Third-party SKILL.md names and descriptions are fenced as reference data. Since G201 slice (a)
  (TODO ruling 35, 2026-10-22) each skill line also says its kind (`about-you`, `generic` or `kind unknown`, "(the
  person's choice)" when they set it), a section lists Claude Code's plugins read-only (`id version · on|off|switched
  per project · skills: …`, a skill only the person runs marked so), and one line gives each agent's loaded skills and
  estimated description tokens (characters/4, said as an estimate). The reply's `data` gains `plugins` (ids). An agent
  cannot set a kind or toggle a plugin: kinds are the person's (`PUT /skills/kinds`), plugins Claude Code's.
- **`cicada_propose_skill(action, reason, source?, skill?, agents?)`** — `install` (a GitHub link, `owner/repo[@skill]`
  or an `npx skills add …` line, parsed by `skill_sources.parse`) and `update` **always** become a request the person
  approves on the Skills page, where they see the files first: an agent never installs third-party code through
  Cicada. `on`/`off` (one agent) and `refresh` (a tool's skill text from the tool the person installed) bring in no new
  code, so a harness on the G198 trust list (`page_editors.is_trusted`) applies them at once; any other files a request.
  Requests live in `$CICADA_HOME/skills/requests.json`, not the bank inbox: the inbox is bank files, and nothing a
  skill does is written into a bank. The reply tells the agent to mention it in one line.
- **`cicada_create_skill(skill, description, body, reason?)`** — an agent's SKILL.md for a workflow (G112), held in
  `$CICADA_HOME/skills/drafts/<name>/` with its author and session; it reaches an agent's folder only when the person
  publishes it, choosing agents (`POST /skills/drafts/{name}/publish`). Another agent's draft of the same name is refused.

The person's side is the CLI's app rows (`cicada skills check|add|install|update|update-all|on|off|refresh|remove|
publish`), all person-only (`require_person`) and all through the backend's routes (`api.md`); `skills add` shows the
preview and installs only with `--yes`.

**Cicada's own skill, generated and placed (`cicada skill`, G76, owner 2026-12-05 after `rex skill`).**
`cicada skill status|setup|remove|show` (`agent_skill`, app rows with `via="local"`: in this process, opening no
memory, reading this shell's `CLAUDE_CONFIG_DIR` / `CODEX_HOME`).
- **The text is generated.** Root `SKILL.md` is a template: hand-written traversal notes plus three marked blocks
  rewritten from the code: the contract (`handshake.contract()`, what every local MCP client gets on connect), every
  MCP tool with what it takes and its command (from `cli_map`, itself held to the stdio schema by `test_cli_map`),
  and the command-line section (`cli_map.skill_block`). `show` prints the rendered text; `setup`, the refresh and the
  Skills page's install of `cicada` (`skill_store.own_bundle`) all write it, so no stale file reaches an agent.
  `test_agent_skill` fails when the committed `SKILL.md` or the plugin's copy differs from the render, and checks the
  tool index against `TOOLS` directly. Regenerate with `agent_skill.write_committed()`.
- **Where it goes.** Each agent on this machine (`skill_folders.AGENTS`) gets it in one folder it reads: one already
  holding Cicada's copy, else the shared `~/.agents/skills` when it reads that, else its own; a folder is written
  once. No agent found: the shared folder alone. Claude Code with the Cicada plugin on gets no copy, and a copy Cicada
  wrote there is taken out (never both, never neither). A `cicada` skill with no Cicada marker is a conflict, left
  alone unless `--force`, which sets it aside in `removed/` (never deleted); a pre-marker `install.sh --skill` copy
  carries the generated block and counts as Cicada's. `remove` takes out only Cicada's copies, keeping a folder an
  agent not named still reads. Every write is `skill_store`'s (`place_own`, `take_out_own`, its lock).
- **Hooks are read, not written.** `status` gives each agent's capture-hook state (the Agents page's reads);
  `setup` names where to turn an off hook on. Registering a hook stays Connect, `cicada setup` and install.sh.
- **The person's.** `setup` and `remove` refuse from an agent's shell (`--dry-run` does not). **Updates:** the
  backend's start runs `agent_skill.refresh_at_start`: every copy carrying Cicada's marker whose text differs from
  this version's is rewritten; nothing is added and nothing else touched.

**This computer's backend runs a session's calls (G181, Neon's R1, 2026-12-09).** Every agent session spawns its own
stdio server, and one that loaded the bank's indexes held 300 to 550 MB (29 sessions held 11.4 GB on 9 Dec). The stdio
server now starts small (the tool bodies' modules are lazy modules, run only if a call runs here) and sends each call to
this computer's own backend through the tool door (`POST /tools/call`, the same bodies, the session's state riding
along), **only when that backend is proven to serve the same memory**: its `/healthz`, asked with this computer's token,
names this process's memory root and active bank by path (`realpath`), and the bank's id. A copy of the root (a bench, a
verify run, a clone: the same `banks.yaml` ids) is another path, so it stays in its own process even when the person's
backend answers on the same port; an id overlap is never enough (the split-brain class). Each call also names its bank
and the bank's id (`X-Cicada-Bank`, `X-Cicada-Bank-Id`, `bank_binding`), so a bank switch after the probe is refused
before anything runs, and the call is asked again. The probe holds 30 s (`PROXY_TRUST_S`).
- **Anything short of proof runs here, as before**: no backend, no token, another root or bank, a refusal, or
  `CICADA_MCP_IN_PROCESS=1`. A relayed turn (`cicada_capture_turns`) follows the same proof; unproven, its words are
  written here and Sleep's own sync covers them.
- **A backend that does not answer** (the 100% CPU hang): a read waits `PROXY_READ_TIMEOUT_S` (15 s), then runs here at
  once; a call that never went out runs here; a write that went out and was not answered may have run there, so it is
  never run twice: the agent is told it may have been saved (`tool_client.TIMED_OUT_WRITE_TEXT`). After any of these,
  calls run here for `PROXY_PAUSE_S` (60 s) before the backend is asked again. A slow read (`tool_client.SLOW_TOOLS`:
  Ask's model, a git job) keeps its own timeout and is never run twice either.
- **What the stdio process did itself is the door's now**: the handshake record and the primer (built there, cut for
  `initialize` there: `options.for_initialize`), the sighting (`agent_seen`: the door stamps a call `tool`, and the
  primer asked at `initialize` `mcp`, a connect, never a call), the write's harness, session and G118 call id (the
  caller block), and `agent_commits.setting_apart`. The schema check stays here, before anything is sent
  (`tool_contract.check`), so both doors check once.

**A client of a server on another machine (G181 phase 2, owner rulings 1–3, 2026-10-16).** With `CICADA_API_BASE`
set (the address the person's own overlay gives the server: `https` for any host, plain `http` only to a loopback
tunnel; `runtime_layout.api_base`), this machine holds no bank. Unset, every door behaves exactly as before.

- **The stdio MCP server** never touches a local bank: every tool goes to `POST /tools/call` (`tool_client` →
  `api/routers/tools.py` → `tool_door`) with the device's token, the caller's G48 identity and client name, and the
  stdio process's per-session state (skipped inbox ids, the once-per-conversation now-view, the revisions
  `cicada_pending` listed), which comes back updated. The primer on `initialize` is built on the server. The server runs
  the **same body** a stdio process on the server would (`tool_door.DISPATCH` mirrors `handle_tool` argument for
  argument; tool names come from `cli_map`, and a test pins the two sets equal). The door runs no `tool_contract.check` of its own and
  advertises no schema: the stdio server checks a call against its `tools/list` before it sends it, the command line
  types every argument through `cli_map`, and a replica forwards a call checked where it was made, so G199's "checked
  once" holds (`test_tool_door_arguments.py`, crucial). Two things stay on the client: a
  picture, screenshot or specimen the agent names by path is read there (`mcp_tools._design_read_file`'s identity rule)
  and sent as base64 — a door call never opens a path a client names (`ToolContext.local_files=False`); and
  `cicada_repo_context`'s git probe runs where the repository is (the door answers only the page's declared repos).
- **A device counts as local (owner ruling 3).** A door call is not a remote connector (`connector_id` stays None), so a
  harness on the G198 trust list (Claude Code by default) edits a page at once, exactly as on one machine; an agent's
  claims keep G71's derivation. The server knows a call came through a per-device token because `auth.require_token`
  looked the bearer up in `device_tokens` and set `request.state.device` — nothing a client says can claim one — and the
  device's id is recorded as `device:` on what it writes (episodes, captured sessions). The G135 connector (its own
  listener and tokens) and the `agent` author stay off the list.
- **The `cicada` command** on a client resolves no root and opens no bank. Its pin is the server's active bank — name
  and `id` from one authenticated `GET /banks`, cross-checked with `/healthz`'s `bankId` (`cli_app.client_probe`) — and
  every mutating request names both (`X-Cicada-Bank`, `X-Cicada-Bank-Id`; `bank_binding` refuses either mismatch, 409
  `bank_mismatch`). The tool mirrors (`recall`, `get`, `project`, `continue`, `save`, `handshake`, `timeline`,
  `skills list|propose|create`) run through the door's command-line surface (`read_surface="cli"`, the exposed tools
  only, `mcp_only` rows refused); every `backend` row goes to its route as before; `bank list` reads `GET /banks`; a
  command that reads the memory folder in-process (`page list|history`, `graph`, `find`, `inbox all`, `sleep history`,
  `feed list`, a platform export's import) refuses `on_server` (exit 1). With the server unreachable every command but
  `status` refuses `backend_down` (exit 6); a refused token is `unauthorized`.
- **Devices** (`cicada device add <name>|list|revoke <id>`, person-only, `via="backend"`, run on the server): the
  token is printed once; only its hash is kept (`api.md`, "Device tokens"). `cicada device pair [--url <address>]`
  (G212) draws a QR in the terminal, with the address and the one-time code each alone on a line to copy, a local
  time and what the device may do, all within 50 columns (`api/cli_pair.py`, 2026-12-11; `cicada setup` shows the
  same); `--json` keeps the machine's answer, its `text` included (`api.md`, "Pairing a device"). A write that finds
  the backend too busy to answer within 25 s says so in those words (the code stays `root_unverified`).
- **`cicada ui`** (G187, person-only, `via="backend"`): prints the web UI's address (`<backend>/ui/`), never with the
  code in it (ruling 32), and a one-time code for a full device to type there (`headless.md`, "the web UI"). It opens
  nothing itself: no Cicada module starts a browser.
- **Agents on the HTTP agent API** (`cicada agent add <name> [--scope …] [--days 7|30|90] [--url <address>]|list|revoke
  <id>`, G213, person-only, `via="backend"`): prints the paragraph to give the agent, token inside, once (`api.md`,
  "The agent API").
- **`cicada setup`** (G213, owner 2026-10-22; person-only, `via="backend"`, `api/cli_setup.py`): finds the server
  (`/healthz`), the agents on this machine and whether each reaches Cicada (`GET /agents/wiring`), and a way in from
  outside (`GET /remote/status`, detection only), prints a checklist, then asks before each step — run an agent's
  `connect` commands exactly as shown (`display == shlex.join(argv)`, else never run), pair a device (a code, its QR
  payload, a wait with a spinner), make an agent token and print its paragraph. Without a terminal it asks nothing and
  reports, unless `--pair` / `--agent <name>` name a step (`--url` gives the address). `rich` and `questionary` are
  imported by this command only; without them it prints the same steps plainly. It fetches nothing and starts no
  tunnel.

**The CLI (G180, TODO ruling 21; plan revision 3, build unit 1, 2026-10-07).** `cicada` is a second, thin door onto the
same bodies as the MCP server, for agents with a shell: they run a command and read `--help` only when they need it,
instead of loading every tool schema up front. The MCP stays for clients without a shell, and stays registered beside
the CLI.

- **Entry point.** `python -P -m api.cli` (`api/cli.py`). A developer checkout runs it through `scripts/cicada`, which
  follows its own symlink chain back to the checkout, runs the checkout's venv and passes `CICADA_CHECKOUT`. It is never
  a venv console script (G88). The release launcher in `~/.cicada/bin` and the Settings button that links
  `~/.local/bin/cicada` are later units.
- **In-process, like stdio MCP.** It calls `mcp_tools` bodies with a `ToolContext` whose `read_surface` is `cli` (read
  ledger rows say `cli-recall`) and whose `available` is the set of MCP tools the CLI exposes
  (`cli_map.exposed_tools()`). A reply therefore never names an action the command line lacks.
- **One bootstrap, before any service import.** In order:
  - The caller's folder is recorded and is never used to find configuration.
  - `LITELLM_MODE=PRODUCTION` is forced, so litellm's import-time `load_dotenv` stays off, and with it
    `LITELLM_LOCAL_MODEL_COST_MAP=True` (`api.pin_litellm`, `network.md`). Both are forced again after every overlay: no
    config file can set them, or the root keys.
  - The memory root is resolved as **one field**: caller `CICADA_MEMORY_PATH` > caller `CICADA_MEMORY_ROOT` > a
    developer checkout's `api/.env` PATH > ROOT > `~/cicada/memory`. The checkout file's other keys are overlaid (the
    file wins, as in the app-spawned dev backend).
  - The root is canonicalised once (`realpath`) and published as the only root in the environment.
  - `api.config.disable_dotenv()` then makes every `Settings` read **no** `.env` file, so neither a project's `.env` in
    the cwd nor one in `CICADA_HOME` can steer it. (Elsewhere — the backend, the MCP server, the hooks — `Settings`
    reads only the checkout's own `api/.env`, found from the package's folder, never the cwd; `api.md`, "The settings
    file".)
  - Provider keys load from `secrets.env` as the backend's lifespan loads them.
  - The active bank is pinned once (`bank_registry.pin_request_bank`) in a context every command runs in. The settings
    root is asserted equal to the pinned root, so `get_settings().memory_path` answers the pin through a mid-command bank
    switch.
- **Cross-check, not authority.** `GET /healthz` (1 s, no proxy) gives one of the states below. The memory is compared
  by **identity** (G181 phase 2, ruling 21a amended 2026-10-16): the pinned bank's `id` from `banks.yaml` among the
  backend's `bankIds`; only when either side has no id yet (an older backend, a registry not yet given ids) is
  `memoryRoot` compared after `realpath`. A path means nothing across machines or containers; an id does. (A memory
  folder copied by hand keeps its ids, so a copy and its original look like one memory — `duplicate_bank` mints new
  ones.) The states:
  - `confirmed`;
  - `mismatch`: reads proceed with `warnings: ["root_mismatch"]`, and writes will refuse;
  - `backend_down`: connection refused, and the bootstrap above is the authority;
  - `unverified`: a timeout or an error answer, with a `root_unverified` warning.
- **`--bank NAME`** (or `CICADA_BANK`) asserts the active bank, compared exactly. It never selects another bank. A
  mismatch exits 3 before anything is read.
- **Output contract.** Text by default. `--json` / `--format json` (before or after the subcommand) prints exactly one
  envelope, `{schema: "cicada.cli/1", command, ok, code, bank, data, text, warnings, version}`, and nothing else on
  either stream. Library output is sent to `/dev/null` at the descriptor level while the command runs.
  - Exit codes: 0 ok, 1 refused, 2 usage (unknown or abbreviated flags are rejected, never ignored), 3 bank/root
    mismatch, 4 demo bank, 5 sandbox denied (also a permission denial during bootstrap), 6 the app's backend is not
    running or did not answer (only for a command that acts on it), 70 internal or bootstrap. The outcome types live
    in `api/cli_types.py`, shared by `api/cli.py` (run as `__main__`) and `api/cli_app.py`.
  - Help with JSON selected is an envelope too: `command: "help"`, `data: {topic}`, with the usage text in `text`.
  - An internal error carries the exception's class name only, never its message.
  - The envelope is additive-only within `cicada.cli/1`.
- **Names: one tested table** (`api/services/cli_map.py`). Every stdio tool has exactly one row, a short grouped command
  (`recall`, `get`, `claim add`, `inbox resolve`, …) with each schema property mapped once to a positional (required) or
  a flag (optional), and kinds that match the schema. CLI-only options (`get --from`) are catalogued apart.
  - `test_cli_map.py` checks the table against `TOOLS`. The parser, `--help` and `cicada commands` are generated from
    it.
  - MCP tool names keep their `cicada_` prefix. Grouping them is the lean-MCP slice, with the old names kept as aliases.
  - No row takes a tool name: there is no generic dispatcher.
- **Commands (slice 1: units 1 and 2).**
  - `recall <query>`: the MCP body's text.
    - `data` is the generated hints payload the body returns beside its text (`mcp_tools.Reply`, a `str` subclass
      carrying `code` and `data`, so stdio and remote send the same bytes). It is never parsed out of the text, where a
      memory's own words may contain a `cicada-hints` fence.
    - An empty graph (no entity page at all, whether or not `entities/` was scaffolded) is a refusal: `ok: false`,
      `code: empty_graph`, exit 1, typed at the body's return site. The root cross-check's warnings ride along, in the
      envelope and on stderr in text mode. No match in a populated graph is still a success.
    - A missing vector index adds `warnings: ["degraded:vector"]`.
  - `status`: root path, source and verification; bank name, path and demo flag; the unconsolidated count; backend
    version and `writing`; the vector index state; distribution; the caller's folder.
  - `commands`: the full table in `data.commands`, with `exposed` per row.
  - `import <path> [--preview] [--include-history] [--no-wait]` (CLI-only, 2026-10-09; one command for two kinds
    of export, an app row: `via="both"`, person-only except `--preview`). The path is sniffed in the backend's own
    order: a file the intake's chat reader (`intake.parse_export`) finds conversations in is a **chat export** and goes
    to the backend's intake like the app's drop (`cli_app.import_chat_export`: `/intake/sniff` for `--preview`,
    `/intake/import`, `/intake/jobs/{id}` until done, `--no-wait` returns once queued; the confirmed-root rule below).
    Anything else, a folder included, is a **platform's data export** — a `.zip`, an
    unzipped folder or one file — read by the command line itself (the backend never opens a path), parsed by the
    upload's own reader (`saved_exports` / `media_ingestor.parse_upload`) and written by `media_ingestor.ingest_chunked`
    into the pinned bank, deduped on `url_index` against every channel. Demo bank exit 4; a mismatched backend root
    exit 3; a file that is no export `not_an_export`, exit 1; `--preview` writes nothing and reports
    `data: {source, platform, total, collections}`. See `capture-and-sleep.md`, "Platform data exports".
  - `get <entity>`: `cicada_recall_detail`'s page, verbatim, with `data: {entity_id, type, status, from, count,
    total_lines}` (over the budget it comes in parts, as for the tool; a bounded read below slices the whole page).
    - Bounded reads: `--from N` / `--count N` / `--line-numbers`, or the shorthand `ENTITY:START[:END]` (lines START
      to END, 1-based).
    - The argument is read **literally first**: a display name or legacy stem containing a colon (`Alpha: Beta`)
      always reaches its page, and the shorthand is tried only when the literal finds nothing.
    - A bad range is exit 2. An unknown entity is `not_found`, exit 1.
  - `project <project> [--since --tz]`: `cicada_project`'s body. Its "open a page" action is spelled
    `cicada get <entity-id>` (`project_text.render(detail_call=…)`), and progress and backlog actions are gated off.
    No project, a dropped project, or a page that is not a project is `not_found`, exit 1.
  - `continue [--session --before]`: G110's on-demand working-context read, one body shared with
    `cicada_continue` (`api/services/local_tools.continue_text`, never imported by `api/remote`).
    - The same selection and current-conversation rules apply. The folder is the harness's project dir, else the
      caller's working folder. The caller's own `(harness, session id)` is always passed, either part possibly unknown: `continue_text` requires it, so a no-argument read always applies #229's current-conversation rules (exact match, else the newest session's lineage and chronology), with nothing minted or stored.
    - Every follow-up read it prints is spelled through `continuity.Spelling` (`cicada continue --session …
      --before …`, shell-quoted) and runs as printed. The MCP keeps its literal calls by default.
  - `save <text|-> [--title]`: the one write. It is Awake capture through `cicada_save_episode`'s own body: scrub, dedup
    by hash, `episode_lock`, atomic create, demo refusal (exit 4), into the pinned bank.
    - Like every Awake capture it takes **no** write admission (capture is allowed while Sleep runs;
      `write_admission`).
    - A backend that serves another memory root refuses it, exit 3, nothing written. An unverified backend saves with
      a warning.
    - Provenance comes from the harness (`session_identity.cli_identity`, never minted, ruling 21):
      `session_id`/`harness` only when given, `project_dir` the folder above, `source: cli` (with `origin: mcp`, G9's
      closed vocabulary), default title `Agent note`. A shell only a harness's own variables mark (Codex's sandbox,
      `cli_app.agent_shell`) records that harness too — one caller identity (`cli_app.caller`) for the local path and
      a client machine's door, so a client's `cicada save` names the same harness. A shell stamped `codex` is therefore
      on the G198 trust list (Codex by default): its CLI page edits write at once rather than proposing. **Ruling 50:** a save from an agent's shell (a harness or
      session on record) is the agent's words, like every `cicada_save_episode` note over stdio or the remote
      connector (`authorship.agent_saved`, `storage.md`); one from the person's own terminal stays theirs.
    - With no session id the reply says so (`warnings: ["no_session"]`). A duplicate is `ok: true, code: duplicate`.
      A read-only bank is exit 5.
  - `handshake`: `handshake.build_cli`, a primer like the remote one that names only the commands the CLI holds,
    spelled from `cli_map.spell`. It sits within the same ≤1,800-token aim, is built per call (never cached), and its
    ledger row has `delivery: "cli"`.
- **`timeline [--since]`** is exposed too: `cicada_timeline`'s body, read-only, gated by nothing a reply names.
- **The app's commands (G180 parity, 2026-10-09; `api/cli_app.py`).** What the app does, from a shell. Each is a
  CLI-only row in `cli_map` (`app=True`, no MCP tool, so `exposed_tools()` and every reply's gating are unchanged)
  with `via` saying where it runs:
  - `via="bank"` — read in process from the one bootstrap, like every read (ruling 21), so it works with the backend
    down: `page list [--type --status]` and `graph` (`graph_builder`, pages only), `page history <entity>`
    (`git_service.get_entity_history`), `find <query> [--kind --limit]` (`search_service.search`, every kind unless
    `--kind`), `inbox all [--kind]` (`inbox_service.load_inbox`: every kind, deferred hidden), `sleep history`,
    `feed list`, `bank list`, `coverage pictures|sources|saves [--ids --archived]` (`coverage_report`, vision items 1-2,
    2026-10-28: counts and enums, a few page ids per bucket only with `--ids`; `saves` is G260 S1's per-origin picture
    coverage).
  - `via="backend"` — the running backend's own routes with the token, because the state is the backend's: `sleep
    status|start [--continue]|stop|end|schedule [--mode --at --every]|engine [--mode --model]|options [--batch-size
    --continue-after-reset --reserve]`, `index status|rebuild|use <model>|install [--model]`, `feed add|remove|poll`, `saved tiles <manifest>` (G260 S1:
    the files the agent wrote, read here, posted to `POST /sources/saved/tiles`),
    `connector list|connect <id>|disconnect <id>|sync <id>` (ruling 47 tier 2: `connect` reads the token from standard
    input only — a hidden prompt in a terminal — never an argument, and the backend checks it before saving; the
    three that act are the person's, refused from an agent's shell),
    `import`'s chat-export branch (above), `settings
    owner [--name --handle --email]`, `engine list`, `page decay <entity> <class>`, `inbox answer <id> [--option
    --answer --defer --days --reject]`, `picture set <entity> <file>|initials|clear`, `bank use|create|rename|delete`.
    The CLI never starts a second Sleep, never writes state the backend holds (the scheduler, the run, the engine
    choice, a re-embed). Every mutating request names the pinned bank in `X-Cicada-Bank` (bank CRUD excepted), so a
    switch mid-command is refused by the backend (exit 3). With the bootstrap's probe at `backend_down` it refuses
    before sending (`backend_down`, exit 6); `mismatch` refuses (exit 3). **A write (any non-GET, bank CRUD included)
    is sent only to a backend that confirmed this command's memory root:** the backend checks the bank's *name*, and a
    fresh root's bank is `default` too, so an `unverified` probe (a slow `/healthz`, an error answer, no `memoryRoot`)
    is asked once more with a 5 s timeout and, unless that confirms, the write refuses (`root_unverified`, exit 3,
    `warnings: ["root_unverified"]` kept on the envelope). A read from an unverified backend proceeds with the
    warning. A 409 maps by its `code` (`sleep_writing`, `bank_mismatch`), `demo_guard.REFUSAL` as its detail is
    `demo_bank` (exit 4), any other 409 `refused`; 404 `not_found`, 413 `refused` with the server's sentence (the CLI
    does not shrink a picture), 400/422 usage with the backend's sentence, 401/403 `unauthorized`, 5xx
    `backend_error` (70). A schedule, engine, options or owner change reads the current value and sends it back
    merged. `index install` with no model named and none recommended refuses without sending; an `import` job still
    running when the wait ends is `backend_timeout` (exit 6), never "Imported".
  - **Person-only rows** (`person=True`) act as the person: a page or picture write the backend commits as
    `Cicada-Author: user`, an inbox answer, a run on the person's engine, a schedule change, a search-model switch or
    download (only on the person's command), a feed fetch, an import, a bank switch, rename or trash. They refuse
    (`person_only`, exit 1, nothing sent but reads) from an agent's shell (`cli_app.agent_shell`): one where
    `session_identity.cli_identity()` names a session or a harness, or that carries `CODEX_THREAD_ID`,
    `CODEX_SESSION_ID` or `CODEX_SANDBOX` (set by Codex in the commands it runs). An agent's write carries the agent's
    provenance, never the person's. The rule is a guard, not a lock.
  - `import` refuses any path that resolves under `~/.claude`, file or folder, on both branches (transcripts are
    captured by the Stop hook only). `picture set` uploads as-is; the app's shrink to 512 px is not done here, the
    server's bound applies.
  - `cicada commands` lists them apart, marked *needs the app's backend* / *the person only*; `catalog()` adds
    `via` and `person` to each entry (additive). The skill's table keeps to the agent commands and names `cicada
    commands`.
- **Spelling.** Generated actions (recall's hints, the state cursor, project's page action, continue's reads, the
  primer) are spelled by `cli_map.spell(tool, **values)` from the table, with every concrete value shell-quoted. A test
  parses each printed command back through the real parser. Memory's own text is never respelled.
- **Identity.** `api/services/session_identity.py` parses `CLAUDE_CODE_SESSION_ID` (strict UUID, `CLAUDE_PROJECT_DIR`)
  then `CICADA_SESSION_ID`/`CICADA_SESSION_HARNESS`. `stdio_identity` is G48's minting policy, re-exported by
  `mcp/server.py` as `resolve_session_identity`. `cli_identity` never mints and keeps a harness named without an id.
- **Gating.** `_hints_block` has a `can_open_hub` argument and names no action when the caller holds neither the detail
  tool nor the hub tool. Recall drops the state cursor's `refresh_with` when the caller lacks `cicada_handshake`.
  `render_question` (`can_answer`) drops `skip=true if unanswered` for a caller without `cicada_resolve_inbox`, and
  keeps the question and its choices. A remote connection keeps its current rendering until the G135 owner decides. Stdio holds
  every tool, and remote always holds the handshake and holds the hub tool whenever it holds recall, so both are
  byte-identical. Memory's own text is returned untouched (a page quoting a tool name or command-looking code stays as
  written).
- **Packaging (unit 3).**
  - A release's inner launcher `bin/cicada` comes from `scripts/release/write-launchers.sh`, which
    `build-backend.sh` calls. It sources `cicada-env`, then runs `exec "$CICADA_PYTHON" -P -m api.cli "$@"` with no
    `cd`, so the caller's folder is kept.
  - The app's `LauncherInstaller` writes the stable `~/.cicada/bin/cicada` beside the other four.
    `runtime_layout.LAUNCHERS` and `CicadaRuntime.launcherNames` list it.
  - A developer checkout has `scripts/cicada`. `make cli` / `./install.sh --cli` (`scripts/install-cli.sh`) link
    `~/.local/bin/cicada` to it.
  - The app's the Agents page *Install the command-line tool* (General until the Hyrum audit's B11) links `~/.local/bin/cicada` to the runtime's own
    launcher (`app.md`). The script and the button share the never-replace rules.
  - A Swift end-to-end test runs outer shim → inner launcher → CLI in a synthetic bundle: caller's folder kept, a
    moved app exits 127 with the repair sentence, and the next rewrite works.
- **The usage skill.** `SKILL.md`'s *From a shell* block sits between `cicada-cli:begin/end` markers and is generated
  by `cli_map.skill_block()` (`agent_skill.write_committed()` rewrites it with the other generated blocks and copies it to the plugin; a test fails on drift).
  - It teaches the exposed short commands, `--json` and the envelope, the exit codes, session grouping, what is
    MCP-only, and the fallback `"${CICADA_HOME:-$HOME/.cicada}/bin/cicada"`.
  - Every command in it parses with the real parser (R12 for the CLI half). The retained MCP instructions are checked
    against the MCP schemas (R12 for the MCP half).
  - `handshake.build_cli`'s prelude names the same fallback, and stays within 1,800 tokens.
- **Not yet built:** the overhead and latency measurement (T9). Its later slices are in the G180 row.

## Stdio hygiene (the 2026-10-22 Hyrum audit: G199's integrity cases, G200 A8/A10/A11)

- **Two refusals in the bodies, so every door refuses alike** (stdio, `/tools/call`, the remote connector, and the
  command line, which calls the same body or the door). `cicada_write_claim` with an `observer` outside the accepted set
  answers `Could not write claim: observer '<value>' is not one of 'owner', 'agent', 'external' or 'external:<name>' …;
  nothing was written.`; absent or empty is still `agent`. `cicada_save_episode` with missing, empty or blank `content`
  answers `Nothing saved: \`content\` must be the text to keep, and it was empty.` Both are `Reply(code="refused")`,
  so the command line exits 1, and both MCP doors answer them `isError: true` (next section).
- **A restatement names the claim the page holds** (G204): `cicada_write_claim` of a fact the page already carries under another id answers `Recorded as support for a claim the page already held: … claim `<the page's id>`, …, action=reinforced; your claim id was not stored, …`, and for a claim another writer owns adds that it can't be withdrawn here (write the correction as a new claim). The surviving claim keeps its author, origin and first session; the caller's session and span are added to it. `cicada_retract_claim` of it answers that the caller's statement was added as support. A claim the caller wrote stays `action=written`. Pinned by `test_agent_restatement.py` and the golden keys `write_claim_restated`, `retract_restated`.
- **The advertised `observer` pattern names no person** (A11): `^(owner|agent|external|external:[a-z0-9][a-z0-9-]{0,63})$`
  (`mcp_tools.OBSERVER_PATTERN`). The legacy observer value old local installs send is still accepted by the body
  (`mcp_tools.observer_accepted`) and still stored as the owner; it is in no schema or description
  (`test_owner_name_portability`).
- **JSON-RPC basics** (A10, additive): `ping` answers `{}` (a notification, none); a line that is not JSON answers
  `-32700 Parse error` with `id: null`, one that is JSON but not an object `-32600`; `tools/call` without a `name`
  answers `-32602`. Every stdio tool that only reads carries `annotations.readOnlyHint: true`, from one list the tool
  table owns: `cli_map.read_only_tools()`, every row with `mutates=False` (2026-10-23 — the remote `READ_TOOLS` used
  before leaves out the stdio-only reads, so Codex asked for approval on every `cicada_continue` and `codex exec`
  refused it). A cache outside every bank, an ids-only ledger row or the process's own memory is not a write; the
  bank, the inbox, a queue lease or an agent folder is. `test_tool_annotations` holds every stdio tool, the remote
  definitions and the remote `READ_TOOLS`/`WRITE_TOOLS` to it, and no write is ever read-only; no other annotation
  is added.
- **Teaching material** (A8): `SKILL.md` (and its byte copy in the plugin) shows the current bank layout
  (`banks/<bank>/…`), points corrections at `cicada_edit_page` / `cicada_write_claim` / `cicada_resolve_inbox` instead
  of "never edit", and names the plugin as the Claude Code door when the tools are missing. A type hub's blurb tells an
  agent to open a page with `cicada_recall_detail`, not a file path a remote or client agent does not have (rebuilt at
  the next Sleep; no migration).
- **Episode ids** carry the conversation's local day (ruling 34; `capture-and-sleep.md`). An id is opaque to an agent:
  `cicada_ask` dates each line by the local day its turn was said, never by the id.

## The tool-call contract (G199, G200 A7/A9, Hyrum audit A1/A4/A6; 2026-10-22)

One module, `api/services/tool_contract.py`, holds the rules both MCP doors keep. Each door checks a call against its
OWN advertised table (stdio `TOOLS` in `mcp/server.py`, remote `REMOTE_TOOLS`), once, before a body runs.

- **Arguments are checked against the schema** (`tool_contract.check`): `type` (unions too), `required`, `enum`,
  `pattern`, `maxLength`, `maxItems`, `items`, nested objects, `anyOf`. An enum is matched without regard to case,
  spaces or hyphens and passed on as its canonical value (`"Watch Later"` is `watch_later`). An argument whose body
  keeps the record and drops an unknown value with a note has no enum: its values are in its description
  (`cicada_record_watch`'s `engine` and `basis`, a shot's `kind`, a page's `chosen_by`, a snippet's `lang`, a
  participant's `role`). A release batch (`cicada_video_claim`, `cicada_refresh_claim`, `cicada_explore_claim`
  `release`) is checked only as a list of objects (`ROWS_CHECKED_BY_BODY`): the body judges each row, hands back the
  good ones and names the bad. `duration`, an excerpt's `t` and a design `region` take numbers. A failure answers
  ``Invalid arguments: `top_k` must be an integer (got the string "lots").`` with every problem named, code
  `invalid_arguments`, and nothing run. `since` on `cicada_timeline` and `cicada_project` is a date or a number of days
  (`SINCE_SCHEMA`: `"7"`, `"7d"`, `7`, `2026-09-01`); `"last tuesday"` used to fall back to the default window in
  silence. `cicada_project`'s `tz` must be a zone `when.is_zone` reads (it used to fall back to UTC).
- **Leniency kept, and said.** `null` for an optional argument is no argument. An argument the tool does not take is
  dropped with a `Note:` naming it (a stdio-trained agent's `quote` on the remote `cicada_resolve_inbox` is no longer
  lost in silence). `cicada_resolve_inbox` also takes `item_id` for `id`, unlisted (`ALIASES`; its sibling
  `cicada_record_check` spells it so).
- **A number or boolean spelled as a string is refused (since 0.7.1).** 0.7.0 alone read a digit string where the
  schema says integer, a decimal string where it says number, or `"true"`/`"false"` where it says boolean, as that
  value with a `Note:`; that leniency ended in 0.7.1. Such a string is now refused on both doors like any other wrong
  type, with a hint to send it bare: ``Invalid arguments: `top_k` must be an integer (got the string "3"; send 3
  without quotes).``
- **The command line and `/tools/call` run no schema check** (their callers are argparse and Cicada's own stdio
  client, which checks first); the two cases that used to read wrong there are now refused or read right in the
  bodies themselves: an unreadable `since` (`tool_contract.since_problem`, the door's words) and a JSON `"false"` on
  an edit's `pin` or `all` (`page_edits._flag`).
- **A refusal says so.** A body returns its sentence as `mcp_tools.Reply(text, code=…)`; every code in the command
  line's `cli_types.REFUSAL_CODES` (`not_found`, `refused`, `invalid_arguments`, `out_of_range`, `error`, `demo_bank`,
  `empty_graph`, …) answers `isError: true` plus `structuredContent: {code, data, message}` on both doors, and the
  same code is the command line's `ok: false` and exit code. The sentence itself is unchanged, and `content` is still
  the whole reply, so a 2024-11-05 client that ignores `structuredContent` reads what it always read. `duplicate`
  (an episode already saved) is an answer, not an error. The tool bodies' `Error: …`, `Not recorded: …`,
  `Not saved: …`, `Nothing changed — …` and not-found sentences carry codes (typed by a codemod over `mcp_tools`).
- **An exception names its class, never its message** (`tool_contract.failure_text`). A message can carry a path or
  the caller's own words. The person still gets what they need to debug: every door logs `tool_contract.where(exc)` —
  the class and the three innermost frames as `file:line in function`, repo-relative, no message, no argument (the
  query is never logged). Stdio answers `Error: that didn't work (ValueError); where it failed is in the MCP server's
  log.` and prints `cicada-mcp: <tool> failed: ValueError at api/services/x.py:12 in f < …` on stderr. The tool door
  logs the same line in the backend log and answers `… is in the Cicada server's log (<tool>, HH:MM:SS UTC).`, so a
  `cicada` command run against a server says when to look. The remote door logs it and tells the cloud app only the
  class. A body's own catch-alls (`ask`, `save_url`, `sources`, `get_perspective`, `resolve_inbox`, and the
  `agentic_write`, `backlog` and `progress` writers) name the class only, log where, and code the reply `error`.
- **Third-party text is marked one way on both doors** (A9). A body's reply from a read tool — `catalog.READ_TOOLS`
  (recall, recall_detail, open_hub, sources, ask, get_perspective, check_nudges, timeline, project, backlog,
  reading_queue, video_queue) and, on stdio, `cicada_pending`, `cicada_design_search` and `cicada_continue` — is fenced
  **whatever its code** (a refusal can carry stored words): `REFERENCE_HEADER`, then the stored words between the
  `<<<cicada-reference` / `cicada-reference>>>` markers (`tool_contract.reference`). Cicada's own directions stay
  outside the markers where the body keeps them apart (`Reply.framed`, `segments`, carried over `/tools/call` too):
  recall's `cicada-hints` block, a `recall_detail` part's "the rest:" footer, the inbox's resolve and check lines. The
  other stdio-only reads (explore queue, site map, skills) and a write's reply that carries a provider's words (a video
  title, a site) mark those lines with the same header and markers (`_untrusted_block`). A door's own refusal
  (invalid arguments, an exception) is Cicada's sentence and is not fenced. The command line's text is not fenced. A
  `Note:` about the call sits after the block. A recall with no page but with hints, inbox blurbs or conversation
  excerpts is an answer, not `empty_graph`; only a recall that found nothing is that refusal.
- **The recall hints** (A1). The `cicada-hints` fence, its info string and its keys (`suggested_entities`,
  `relevant_hub`, `hub_members_preview`, `next_tool`, `note`, `state`) are stable; key order, the prose `note` and the
  precision of a number are not. The once-per-process `state` names its cursor's keys as the cursor's:
  `pending_as_of` (was `pending`) and `refresh_with` (was a second `next_tool`). A hit's heading shows confidence to
  two places. The fence is compact JSON on one line (ROR-100, 2026-11-08; was indented), so whitespace is not stable either.
- **`cicada_recall_detail`** (A6) leaves Sleep's bookkeeping out of the page it returns (`section_provenance`,
  `layout_version`, `decayed_through`, `learned_on`, `decay_rate`; `decay_class` stays). A part ends before a code fence
  it would cut when it can; a fence longer than a part is cut, and the footer says the cut is inside that block, which
  goes on. The parts are still the page's own bytes, and the claims fence is still the page's own JSONL.
- **Names and arguments are frozen** (A4). G180 names no new tool names yet; the lean-MCP grouping, when it is decided,
  keeps the old names callable and unlisted, with a removal date in TODO.md and a test.
- **The handshake** (A7, `CONTRACT_VERSION` 19): the variant is picked by exact `clientInfo.name`
  (`handshake.CLIENT_VARIANTS`: `claude-code`; `codex`, `codex-cli`, `codex-mcp-client`; `claude-ai`, `claude-desktop`
  → `desktop`; anything else `generic`), never a substring, so a desktop app is never told to run `claude --resume`.
  The primer names no HTTP route (`POST /conversations/{id}/resume`, `GET /episodes/{id}/span`, `GET /state` are gone):
  resume is the person's step, and a claim's span is shown by `cicada_sources`.
- **The fixture.** `api/tests/fixtures/mcp_stdio_golden.json` pins whole `tools/call` results (`call_tool`), refusals
  and the spelled-number refusal included; `api/tests/test_mcp_error_contract.py` holds the rest.

- **What `tools/list` costs (G148).** Every client that loads the stdio schemas pays for them on every request, whatever
  it asks, so the table's size is held: `len(json.dumps(TOOLS))` was 103,111 characters (58 tools, about 25,800 tokens)
  and is 73,956 (about 18,500), with the same names, arguments, types, enums, limits and `required` lists. Only prose was
  cut: a tool's description keeps when to use it, when not to, a rail (provenance, "never", exact words, what needs the
  person's ask) and the shape of a non-obvious argument; a property keeps a note only where its name and type do not
  say it. A nested `properties` block is never dropped for size, because the door checks nested types, enums, limits and
  `required` (`tool_contract._value`) and a body such as `design_tokens.clean` drops a bad value with a note where the
  door refuses it; the shared design-token schema (`design_tokens.JSON_SCHEMA`) is therefore still advertised three
  times. `api/tests/test_mcp_schema_size.py` fails above that size plus 5%. The remote table (`REMOTE_TOOLS`, and the
  `/v1` operations generated from it) is a separate table and was not touched.

## Trigger traces: the call that made a write (G118 slice 3, 2026-12-07)

An agent's write already names who wrote it; the trace names the turn. A `tools/call` whose `_meta` carries the
harness's own call id (Claude Code: `claudecode/toolUseId`) runs inside `write_trace.calling(id)` on every door:
the stdio server, the remote runtime (`RemoteRuntime.call(..., call_id=)`) and the HTTP tool door (a client's stdio
server forwards it as `caller.call`). Nothing about the call changes: no new argument, no reply field, `tools/list`
byte-identical. What the call writes carries the id (a claim's `call`, a `Cicada-Call:` commit trailer, a saved
episode's `call`), and the Stop-hook capture maps the id to the person turn that began the agent's turn
(`agent_calls`, `storage.md`). The agent is never asked which turn it was: the capture's own read decides (capture by
hook). A harness that sends no id (Codex, Gemini CLI and the remote apps today, unverified) leaves the write
untraced, never guessed. A remote app's call is stamped too, but no hook captures its conversation, so its trace
stays `pending`.

## A hookless app's own connection (ruling 57, owner 2026-11-04)

`mcp/server.py` holds `cicada_capture_turns` in `TOOLS` for its schema and a `cli_map` row (`capture-turns`, MCP only), and
answers `tools/list` from `tools_for_client()`: only a client `relay_capture.local_relay_allowed` names is offered it, `call_tool`
refuses every other with the usual "Unknown tool", and the door asks the same question (with `env={}`, since the caller's
environment is its own machine's). The primer asks exactly where it is offered: `load_or_build(relay=True)` adds one line to the
`desktop` prelude (R11), part of the cache key and off by default, so `GET /handshake?client=claude-ai` and an older client machine,
which sends no `options.relay`, never ask for a tool they do not hold (R12). A real desktop app with `CICADA_CAPTURE=off` keeps the
`desktop` prelude without the line. The line is 86 tokens by R10's chars/4, in the fixed part `_fit` trims around: the desktop
primer's fixed part goes from 1,233 to 1,319 (1,486 with reading on), under the 1,800. `_fit` holds the whole under it unless a
fixed part alone is over: past the one-liners it gives up a project's next and backlog count, its repos, the working agreements, and
last the projects from the list's end, counted in one line, the first never (R10). Those last steps answer only to the 1,800, never to
a SessionStart reserve: `compose_note` settles that note whole, so a pointer riding along never costs a project or an agreement. What it stores and how a person turns it
off: `capture-and-sleep.md`, "The Claude desktop app, on its local connection".

## The meaning leg fills the prompt's room (G148, 2026-11-07)

Ask searches by meaning for every question in any language (`search(any_language=True)`); only its own call does. The words still
lead. The meaning leg's lines fill what the window has left: `ASK_WINDOW_CHARS` less the lines already shown (`lines_chars`), at most
4,000 characters, a line for each 500 (`_meaning_budget`), one line from each of the vector leg's best `ASK_MEANING_EPISODES` (8)
conversations (recall keeps 4). **2026-11-23 correction:** this used to count the pages too, and a slept memory's pages alone are over
the 12,000-character window, so the room was always negative and the leg added nothing there (the 2026-11-09 measurement "slept 159 →
159" was that, not a verdict on the leg); a window of lines is now the lines' own. Another language keeps its 2 lines when it has none. An English question with no word the record uses now goes by meaning too,
where it used to find nothing; the prompt says a line counts only when it means what the question asks. Recall stays on the words: in
its small budget these lines lost 128 → 114 of 200 on slept LoCoMo and 107 → 100 unslept. It costs Ask about 100 ms for the embedding.

Ask, haiku, right answers and tokens per right answer, dev → this:

| Set | Right | Tokens per right answer |
|---|---|---|
| LoCoMo unslept, 200 | 123 → 138 (p = .004) | 7,695 → 8,527 |
| LoCoMo slept, 200 | 159 → 159 | 12,539 → 12,862 |
| LongMemEval_S unslept, 100 | 77 → 76 | 9,798 → 10,359 |
| The wrong person's memory, 100 | 15 → 15 | |
| One conversation translated, 160: German, Arabic, Japanese, Chinese | 94 → 95 | 10,437 → 11,042 |

Unslept multi-hop gained most (34 → 41 of 76). It's a reach problem: before this, 16 of 17 were right with every answer turn on the
prompt, 4 of 22 with none. LongMemEval_S abstention held at 13 of 14. The gain is in English, since other languages already had a few
such lines.

**2026-11-23 (multi-hop reach, slept LoCoMo, `docs/research/2026-11-09-why-full-context-wins-on-locomo.md` §7).** Multi-hop prompts with
every gold turn shown went 29 → 37 of 76 (all 200 questions: 131 → 145), at 21,379 → 24,780 prompt characters and 11,688 → 12,844
tokens a question (+10%). Graded, haiku, two baseline runs (163, multi-hop 57; a fresh replicate 160, 56) against two runs of this (167 and 168, multi-hop
62 and 61): every run of this beats every baseline run, +4 to +8 overall and +4 to +6 on multi-hop, no pairing significant but one (p = .04). Recall's door text is byte-identical on all 200 questions. LongMemEval_S unslept 79 → 77 (0 gained, 2 lost,
answers reworded over the same lines), tokens 10,923 → 10,990. `python -m benchmarks.public.run run --paths reach` records Ask's prompt and
answer-turn reach per question with no model call.

## Recording tools join the list when they're needed (G148, owner 2026-11-06)

Seven tools only record what a job found: `cicada_record_read`, `_check`, `_youtube_list`, `_saved_list`, `_substack_list`,
`_refresh` and `_capture`, about 22k of the list's 74k characters. A client known to re-read `tools/list` starts without them
(`tool_offer.REFRESHING_CLIENTS`). When a reply or a prompt names one (`cicada_reading_queue`, `cicada_check_nudges`,
`cicada_explore_claim` and `cicada_refresh_claim` do), it joins the list and the client gets
`notifications/tools/list_changed`, after the reply. The list only grows during a session. Any other client, an unknown or
unnamed one included, holds all of them from the start and is promised nothing, so an untested client loses nothing. A held-back
tool called by name still runs. R12 holds: such a client's primer and the hook's lines name only the queue, whose reply names
the rest (`CONTRACT_VERSION` 26). The remote door's list is unchanged.

Which clients re-read it, 2026-11-06: Claude Code by test (2.1.319, interactive docs and `-p` run: re-listed within 10 ms and
called the new tool), VS Code and Gemini CLI by source. Not treated this way: Codex (flag `mcp_tool_list_changed`, off by
default at 0.165), Claude desktop (no handler found in its bundle), Cursor and OpenCode (a handler, the refresh untested). Adding
a client is one line after a test.

## The remote connector's sign-in and capture (ruling 32, owner 2026-10-19)

- **Sign-in.** The G135 listener is also an OAuth 2.1 authorization server (`api/remote/oauth.py`; the whole flow,
  its checks and its limits are in `network.md`). A signed-in app holds an hour-long `cic_at_` access token and a
  rotating `cic_rt_` refresh token; the gate verifies an access token against the connector row it maps to, so tool
  lists, scopes, the Sleep gate, the ledger and every write's provenance (`Cicada-Author: <app harness>`,
  `Cicada-Session: rc_…`) are the link connector's, unchanged. The secret link (`/c/<token>/mcp`) still works; the docs
  and the From anywhere group steer Claude and ChatGPT to sign-in, which puts no secret in a URL.
- **`cicada_capture_turns(message, previous_reply?, conversation)`** (`record` scope; on stdio, ruling 57 below). Not read-only, idempotent, not
  destructive and not open-world: an app that confirms writes (ChatGPT) asks the person, who can allow it always.
  `REMOTE_CONTRACT_VERSION` 12 puts "Capture every turn" first in the remote contract, only where the connection holds
  the tool (R12 per scope set). Since 20 (mcp_speed, 2026-12-02) it asks for the capture, and item 2 for
  `cicada_check_nudges`, in the same step as the turn's other Cicada calls, not before them: see "Remote speed" below. What it writes and why it is never the person's own words: `capture-and-sleep.md`,
  "Hookless apps, through the remote connector". Its schema takes no zone: the listener reads the IANA `timezone` of
  the `openai/userLocation` hint ChatGPT puts in a call's `_meta` (only that field) so the episode id carries the
  person's day (ruling 34); claude.ai sends none, and its relayed ids take the server's zone.


## Remote speed (mcp_speed, 2026-12-02)

The owner asked why claude.ai and ChatGPT took so long to answer through the connector. Measured, real values redacted:

- **The owner's own turn (ledger, 2026-12-02).** claude.ai: `cicada_handshake`, then 12 s, `cicada_capture_turns`, then
  8 s, `cicada_check_nudges`, then 9 s, `cicada_ask` (7.1 s of it Ask's model): four client steps in a row before the answer.
  ChatGPT's `cicada_ask` took 22 s: its first model reply (12.3 s) did not parse and was asked again (8.9 s). The backend
  log holds that lost reply ten times since October.
- **Funnel and TLS** (unauthenticated probes to the public address, no token): about 0.3 s a request on a new
  connection (TLS about 0.2 s of it), 1.6 ms on the local listener. Not the cost.
- **Cicada's own time, warm** (`benchmarks/perf/remote_turn.py`, the owner-scale synthetic bank with its vector index,
  medians over 9): handshake under 1 ms, capture 3 ms, check_nudges 40 to 55 ms, recall 0.33 s (p95 0.7 s), Ask before its
  model 1.2 s (p95 1.4 to 1.8 s), recall_detail 23 ms. A fresh process pays more on its first call (recall 3 s, Ask 11 s,
  9 s of it the hold-back scan's first read), which `main._staged_warm` already pays at start-up.
- **The tool list:** 38 tools, 46,000 characters on a full-scope connection (about 12k tokens a client reads each step).

So the waits are the client's own steps and Ask's model. Two fixes:

1. **One step, not three.** The remote contract (`REMOTE_CONTRACT_VERSION` 20), the desktop relay line
   (`CONTRACT_VERSION` 29) and both tools' descriptions ask for `cicada_capture_turns` and `cicada_check_nudges` in the
   same step as the turn's lookup (no reply needed first), where "before you answer" read as "first". Measured with
   `claude -p` (Sonnet, the plan) as the client against a scratch connector with Ask's model held at 8 s
   (`remote_serve.py`, `remote_client_steps.py`, 3 runs each): before, a median of 4 steps and check_nudges never called;
   after, 3 steps every run with capture, ask and check_nudges in one. claude.ai's own client cannot be driven from here;
   its next `remote_call` rows will show whether it batches now.
2. **Ask's reply always parses on a Claude key** (the `ask` shape, `capture-and-sleep.md`), so no 8 to 12 s call is thrown away.

Every `remote_call` row now carries `duration_ms` (`network.md`).

**Ask at low effort (2026-12-02, owner: "run the tests").** Ask's own model call (7 to 12 s on Sonnet 5.5 at its default
effort, the 1,000 to 1,900 output tokens including its thinking) was the largest single wait left. Measured on the plan
only (no key): `answer_query` on a consolidated LoCoMo bank (conv-43), 32 questions (8 a category) x 2 runs a setting,
Sonnet 5.5 answering with `--effort` pinned on Ask's call alone and one unpinned Sonnet judge for all three:

| Ask's effort | correct (of 32, per run) | p50 / p95 answer time on the plan |
|---|---|---|
| low | 22, 23 | 4.1 / 6.0 s |
| medium | 23, 22 | 4.4 / 5.9 s |
| the model's own default | 23, 21 | 4.1 / 6.3 s |

`--compare`: within noise both ways, every category equal (single-hop 14/16 in all three). So Ask now asks for
reasoning off (`ask_service.ASK_EXTRA_BODY`, R-E11): `--effort low` on the plan, `effort: low` on a Claude key, as Stage 1
and the resolver. The plan's latency did not move, so its default already thinks little there; the gain is on a key,
where the default is high. That gain is expected, not yet measured (no key spent): the next real `remote_call` rows show it.

**The tool list is held, not cut.** 46,145 characters with every scope (38 tools), 42,367 on a default connection (34):
most of it is argument guidance on the write tools, and a client caches the list as its prompt prefix, so a cut would
save little a step and risk tool choice. `test_remote_schema_size.py` holds it at that size plus 5%, as G148 holds the
stdio table.

## Cicada's own agent (ruling 84, owner 2026-11-25)

`harness_questions.run_tail` (started by `sleep_cycle` after the cycle's window closes, on its own thread; `harness_agent` is the switch) works at most three
open questions a run, in `question_order`: a `conflict` (which of its values a document or a site states), a `clarification` that asks what something is
(never `asks: name`, a speaker, a source or "still?"), and a `merge_suggestion` between two person pages (never the owner's, never a pair kept apart). A
conflict one of whose values rests on the person's own words is left (ruling 44).

**Which plan it runs on (`harness_questions.session_engine`).** Its sessions are Claude Code sessions on the person's own plan, never one of
Sleep's reads: Sleep's engine when that is the Claude plan, else the person's Claude Code sign-in on this machine whatever Sleep reads with (a key,
another plan, a local model; `engine_select.claude_plan_beside`, cache-first and bounded). Never a key. A scheduled run reaches the plan only
through "Scheduled runs may use my plan" (ruling 4b), and an operator's explicit `CICADA_LLM_MODE` pin of another engine stands. Not signed in, the
switch off or such a pin: the run is skipped with its reason (`engine:<why>`), and the dry run's first line says which.

**Compartments that never meet** (two, and a third for the signed-in browser, below). Each is one `claude -p` session (`harness_agent.build_argv`): safe mode, `--permission-mode dontAsk
--permission-prompts none`, `--json-schema` for the answer, the rules in a settings file. `harness_questions.plan_for` picks the order: private, then web
(a conflict only when ruling 27's test calls the thing public; a clarification always; a pair never), then the signed-in browser last, only when it can run.

| | private | web |
|---|---|---|
| tools (`--tools`, and `system/init` must list exactly these) | `Read`, `Glob`, `Grep` | `WebSearch`, `WebFetch` |
| reaches | `harness_files.grant_for_home` (the person's list, `agent_folders`: the home's top-level folders as the rule proposes them, the person's switches and the folders they added applied over it; the rule never proposes a hidden one, `Library`, a link, another volume, none of Documents, Desktop, Downloads, Pictures, Movies, Music unless `--attended`, one whose name says secrets (a `vault` of notes excepted), a tooling folder, one of Cicada's own, or one too large to walk completely, and no choice opens Cicada's own, one too large to walk, another volume or a protected one; inside every granted folder, a chosen or added one included, only document kinds) plus its own private temp folder of masked copies of the conversations that bear on the question (`copies_for`: `sensitive_hold` applied; never an index-only record, locked note, saved page, agent's note or an earlier run's citation; never `entities/` or `inbox/`) | no file; `WebFetch` only the hosts the question's own words name when it names any |
| refused | the bank and Cicada's home; every file kind that is not a document kind (the exact complement over a complete walk, as root-independent `Read` deny rules: `Glob` and `Grep` follow the `Read` rules only and filter by its denies, proved live); dot-files and dot-folders and secret-shaped folder names per granted folder; secret-shaped file names; a link out of a root; a `..` path | every file tool |
| brief | the question, its options, the page's own words (held back by value), the folders and the conversation ids | the question's own words and the names in it: no page excerpt, no conversation, no `agent_found` note, nothing a private session read |

`Write`, `Edit`, `NotebookEdit`, `Task` are denied and never offered, and `Bash` is held only by the third compartment, below, as one command. A session whose own `system/init` lists another tool or any MCP server (an account connector
that loaded anyway) is killed before it calls anything and counted as skipped in words; a session is recorded by process group (`$CICADA_HOME/harness_sessions`)
and reaped at the next backend start (`reap_orphans`).

**The gate is code, and reads sentences.** `harness_agent.verify` accepts an evidence item (an address a `WebFetch` returned, or a file a `Read` or `Grep`
returned, a quote of at most 240 characters) only when the call is in this session's audit, the quote is located in what it returned (exact, whitespace, case;
never fuzzy), the page did not ask for a login and the confidence is at least 0.8; the evidence kept is the source's own spelling. `decide`: a conflict settles
only when one sentence of a quote names the page (title or alias) and states the option's value, with no other option's value and no negation; a clarification
only on a span a sentence presents as what the name is (`presents_as`); a web page settles only a public thing, else it is a note; a pair only as "different",
one line per side in a conversation copy that is the person's own turn or a named speaker's (`evidence.speaker_kind`) and names that side and not the other.
Everything else about a pair is a note (`agent_found` on the question). **No free text of the session is stored**: the settle's answer is an option's label or a
span of a quote, its reason and a note are built by code from the located quotes. The settle is `inbox_tend.apply` with rule `found_by_agent`, a note is the same
write path (`write_admission.run_admitted`), both refused while Sleep holds the pages: the citations are one `source: web-check` episode (untimed, never a save,
never the person's words; the claim's span points into it), the settled record carries `found` and `trail`, the commit is Sleep's, the undo is the generic one. A
question the agent could not answer is not worked again until it or its page changes or 14 days pass (`harness_seen/`, outside every bank: ids, a digest, a day and an enum).

**What is stored, and what one question may scan.** A quote from a file is kept only when the file is of an allowed kind under a granted folder (or is one of the question's conversation copies, which live in a private `mkdtemp` folder outside Cicada's home and every granted folder, recorded in `harness_sessions/scratch-*.json`, removed at the end of the session and by `reap_orphans` for a dead backend); anything that looks like key material (`harness_files.looks_like_key`) is never kept, the item is dropped and counted (`Verdict.dropped`); each path and query of the stored `trail` is checked the same way and replaced by a fixed phrase when it is not covered, and the trail closes with a `scan` line (files opened, bytes read, folders touched, calls refused, lines redacted). A session that opens more than 12 files, reads more than 300,000 bytes or touches more than 4 granted folders is killed (`scan_limit`).

**The third compartment: the person's signed-in browser (`signed_in`, `harness_browse`, `api/harness_tools/read_browser.py`; ruling 84's slice 2, 2026-11-26).** The first slice held the browser back for three reasons: in the person's profile a mail or social site returns real private pages, and a session that could also fetch any address could be told by text on any page to send them out; opening an address is not always read-only (a link can log out, unsubscribe, confirm or download); and `text` could read whichever tab the person had open. The answer is a session of its own that holds exactly one tool, `Bash`, and a permission rule that makes one launcher the only command that runs (`Bash(<launcher> open:*)`, `text:*`, `status`, `close`): no `WebSearch`, no `WebFetch`, no file tool, no conversation copy, no connector (`system/init` must list `Bash` alone). A second command after `;` `&&` or a pipe, a substitution, a variable set first, a redirect, `curl`: refused at once by the permission engine (proved live, battery `b_bash_rule`). Its brief is as bare as the web session's (the question's own words, the names in it) plus the launcher and the addresses code gives it; nothing a private session read is ever in it and nothing it read is ever in another's. Every limit below is **the helper's code, from a grant file only Cicada's code writes** (the session holds no tool that writes a file, and the launcher sets the grant's path itself), never the prompt:

| limit | how it holds |
|---|---|
| only sites the person connected | `harness_browse.connected_sites`: `agent_sites`, the saved lists (`x-likes` is X), the YouTube and Substack lists, behind the master switch and "explore in my signed-in browser", minus a site they said never to explore, a private workspace or a vendor; the helper matches the host on a dot boundary against the grant's domains, refuses any other, and a page whose final address left the set is `left the site`: its text is never returned, its tab is closed |
| only addresses that are given, never built | (a) a source the page already tracks on a connected site (ruling 54a), **only when it is a public profile or about page of an account** (`harness_browse.source_reason`: never a post, a feed, a list or a private area; **a source with a query string is not given** unless its site's entry names the parameter, none does), or the site's own search page for the question's own name, built by code from a per-site template (`harness_browse.SEARCH`); (b) a link of a page this run already opened, on that page's own host, **whose decoded path fully matches the site's allow pattern** (`harness_browse.PROFILES`, beside `SEARCH`: a public profile or about page of an account or organisation; no query string, no percent-encoding, no `;`, no empty or dot segment, no user or password; the first segment and the name not a feature of the site or one of the person's own areas; the action-word test over it as a second layer) **and carrying the question's own name in the address itself** (round 3: the handle or slug the pattern names as `(?P<name>...)`, folded; never the link's text, which the page writes, so a link labelled with the person's name that leads to messages, chat, an assistant, notifications, settings, bookmarks, lists, explore, home or search is never offered; an address with no name in it, a numeric id such as Spotify's `/artist/<id>` or YouTube's `/channel/UC...`, is read only as a tracked source and never followed from a page; a publication's own subdomain names it for `/about`, `host_named`), at most `MAX_LINKS` (6) offered and `MAX_FOLLOWED` (2) opened a question. **A site with no entry follows no link at all, and a question with no name follows none.** The browser is sent to the address the grant or the page gave, never to the session's spelling of it. Marked `viewer_visible` (nothing followed; a profile opens only as a tracked source): LinkedIn (a profile view is shown to the person viewed), Instagram and Facebook (a story view is listed to its owner), TikTok (profile views are a list its owner may see). The helper keeps the set and refuses anything else, so text read on one page cannot be written into the next address |
| reading only | a navigation and a read of the text. Never a click, a key, a form, a scroll for more, a dialog accepted, an upload or a download (`Page.setDownloadBehavior` deny, best effort, an address that is a file kind is refused, and a download or non-HTML answer is refused). Two layers: the allow pattern above for a followed link, and over every address and every redirect hop, **its path and its query**, decoded to a fixed point (`%6Cogout`, `lo%67out`), the action-word test: a way out in any spelling (`log-me-out`, `exit`, `session/end`), a friend request, a vote or hide, a private area (messages, `dm`, bookmarks, history, stories, feeds, notifications, settings, saved, library), another address in a query (`?to=`, `?dest=`, `?u=//host`, `?u=host`, a double-encoded scheme); the test prefers refusing. **This compartment answers "who or what is this account"; it never reads the person's lists** (ruling 30; saves are another reader's). A page that asks for a password is `NEEDS A LOGIN` and left; no credential is ever typed |
| no request leaves the site, and a page is read, never loaded | **enforced in the browser, not by guessing from an address, and by never loading the page at all (round 3).** The load switches on the browser's own request interception (CDP `Fetch`, on the helper's own tab session) before the first request, **at the request stage and, for documents, at the response stage**. The one document asked for (a GET of a document on the opened site's own domains; a redirect is **never followed by the browser** (round 4): it is stopped at the response stage and its place reported, and the helper judges that place, see the next row) is let through; **its answer is then read by the helper** (`Fetch.takeResponseBodyAsStream`: capped at 1,000,000 bytes, 8 seconds, decoded from its BOM, header charset, meta prescan or UTF-8 then windows-1252; a PDF, JSON, plain text, XHTML, a download, a 204 or an answer with no content type is refused in words), its text, title and links are **parsed from the markup with no script and no style sheet** (a script, style, template, frame, object, SVG and a hidden subtree say nothing; links resolve against the document's own address, a `<base>` is ignored; what the page declares about itself, its title and description, is shown as text) and **the request is aborted: nothing the site sent is ever loaded into the tab**. Every other request, of any type, method or host, is failed before it is sent (`Fetch.failRequest`): not an image, a style, a font, a script, a frame, an XHR, a ping, a POST. So nothing in a page has anything to start from: `<link rel=preconnect|prerender|dns-prefetch|prefetch>` and a `Link:` or `Refresh:` header, a meta refresh, a script's `location =`, a worker, a SharedWorker, a service worker (one the site registered earlier is bypassed: `Network.setBypassServiceWorker`), WebRTC (shadowed in every frame as a second layer, with `WebSocket`, `WebTransport`, `window.open`), a frame, a form, an image. A page built by its own script reads as what it declares about itself (`client_rendered` in the table); a server-rendered page reads in full. After the read the tab is closed and `text` windows the stored text. Proved live (battery `harness_battery_vectors.py`, 124 pages): **0 requests, 0 connections, 0 UDP datagrams and 0 name lookups at the attacker, 0 state-changing hits on the connected site, 0 tabs left**, against 9 requests, 21 connections, 9 UDP datagrams, 10 lookups and 9 state-changing hits for the same pages before round 3; 0.9 s an open (2.4 s before) |
| a redirect and the final address are judged like the address that was asked for (round 4) | a redirect answer is failed (`Aborted`) at the response stage and its absolute `Location` handed to the helper, which judges it with `read_browser.hop_reason` **before anything of it is requested**: the host is the asked host (a leading `www.` aside); an address that differs only in what a site's own normalising redirect changes (`http` to `https`, `www.`, a trailing slash, a default port) is the asked page; anything else must be **the same account** (`profile_identity`: the pattern that matches it and the pattern's `id` or `name` group folded, else the whole path without a trailing `/about`; for a publication on its own subdomain, the first host label too): for a tracked source it must meet `profile_reason` (the very rule `harness_browse.source_reason` applies, one implementation, from the grant's `profiles`), for a followed link `follow_reason` (which names the question), and for both the full action-word test over path and query; a site's own search page, or a site with no rule, moves nowhere but to its own spelling. A hop that fails is reported "the address moved to a page Cicada does not read" and nothing of it is requested; a non-http(s) `Location` (`data:`, `javascript:`, `blob:`, `file:`) and a place off the site's domains are refused at once ("left the site"); a hop to a sign-in address is reported `NEEDS A LOGIN` without being loaded; at most `MAX_HOPS` (3) hops, each loaded in a new tab of its own. The final address is judged the same way, and **what is recorded as the origin of a read is the origin of the address that was asked for**: a `source` that moved to anything but the same account is never read as one (so a site that bounces a missing profile to its home or explore page hands nothing of the person's feed to a model). The old hop pattern, which dropped `home`, `me`, `add`, `like`, `send` and `session(s)`, is no longer the test of a hop |
| no name is looked up for a host that is not a connected site (round 4) | `read_browser.open_page` checks the address's spelling (`static_reason`: scheme, user and password, port, a host with no dot, a literal private address) and the connected-site test **before** any lookup, then that the address is one code gave or a page this run opened offered (`_how`), and only then looks up the one connected name (`refused_reason(..., domains=...)`, which resolves nothing that is not on the grant's domains), to refuse a connected name that points at a private, loopback or link-local address. An address a prompt-injected session makes up (`<data>.attacker.example`, `<data>.<connected site>`) is refused by spelling or by `_how` with no lookup; battery: an audit hook on every `socket.*` event over 39 such addresses saw 0. The helper's other network or resolver calls: none (`socket.getaddrinfo` once, in `refused_reason`; `ipaddress` on a literal is arithmetic; `urllib.parse` and `json` parse text; the browser-side code opens no socket; `subprocess` runs only the harness's own CLI) |
| its own tabs | `open` makes a new tab with the browser's own `Target.createTarget` in a call of its own, **records its id before anything that can time out** (and a harness call that timed out still has what it printed read), and drives it through a session of its own: never the harness's `new_tab` (which reuses an attached blank tab, the person's) and never `switch_tab` (which runs a script in whichever tab was attached). Never `Target.setAutoAttach`: through the harness every `Target.*` call is browser-wide and would hold every new tab of the person's browser waiting for a debugger (found live). `close` acts only on tabs this run made; every tab is closed when the session ends, whatever way (`harness_browse.close_tabs` in `_session`'s `finally`), and a backend that died has its tabs closed at the next start (`reap_orphans`, from a `browse-*` record, before the folder goes) |
| bounded | at most `MAX_OPENS` (6) addresses a question, counting every attempt; at most `PER_RUN` (2) sessions a run; the session's own 14 calls and 240 seconds |
| when it can run | **this device's own switch `CICADA_HARNESS_SIGNED_IN` (on by default, ruling 84), read fresh by `harness_browse.signed_in_switch`**, beside the agent's own `CICADA_HARNESS_AGENT`: off, and the next question is worked without this compartment while the other two run. And only when the person's own browser-harness daemon is already there: the helper runs the harness with `BH_REQUIRE_EXISTING_DAEMON=1` and never starts a browser, so with no daemon (`harness_browse.daemon_probe`, asked once a run and only when a site is connected) the compartment is skipped, in words (`the person's own browser is not running or not reachable`), and the question is worked without it; its memo is marked so it is worked again as soon as the browser answers. **The audit says which daemon name answered** (`BU_NAME`, `default` when unset): a daemon of the default name could be attached to a scratch or test browser, which this cannot tell apart. **What would make it dependable is the app starting the browser session; that is the next slice** Also only while the person's *Let agents use your browser* is on (G92, ruling 99; `agent_harness.browser_allowed`, read by `connected_sites`; with no click recorded it reads on when the browser harness's skill is already in an agent). |

**What it may settle (`harness_questions._decide_signed_in`).** Only a question about who or what a named account or page is (a clarification), as ruling 27's kind of citation; never a conflict between values (`conflict_not_read_in_browser`), never the owner's own page (`owners_own_page`), never the person's own life. The same gate as every source: one sentence of the page's own text presents the answer as what the name is. **And only from an address the memory already lists for that page as where to check (origin `source`).** Everything else, the site's search page and any link the session followed, shows text anyone can write (a bio, a post, a display name), so it is a note attached to the question, never a settle, for a company, a tool or a concept as for a person. **A pair is only ever a note** (`agent_found`). The evidence is the page's own text between the helper's markers (`harness_agent.page_text`); a page of a site that is not connected is dropped before storage, and so is a quote the episode scrubber would change (a credential, a one-time code). **A read here is marked wherever it is stored**: the citation's reason, the note, the `web-check` episode and the evidence record say "in the person's signed-in browser" (`read_in: signed_in_browser`). **The audit** lists the daemon that answered, then every address opened, in order, with its host and how it was reached (`how`: `source`, `search` or `followed`), a refused one marked `denied`, and the skip in words.

**What remains, said plainly (round 3 of the security review; measured).** (1) *Which page is opened still carries bits.* The session chooses among at most 6 offered profile or about links, 2 followed opens a question, 2 sessions a run: at most log2(6) x 2 x 2 = 10.3 bits a run, and only if the attacker controls that many accounts whose **addresses** carry the question's own name **and** can read per-account view data the site shows its owner (never a site marked `viewer_visible`). The page's text never reaches an address, so nothing the session read leaves: only which page it opened. (2) *Nothing leaves the connected site by a page's own doing*: measured at 0 requests, 0 connections, 0 UDP and 0 lookups for every vector of the battery, script included, because a page is never loaded and no script runs; the helper's own lookups are 0 for any host that is not a connected site's (item (4) is the connected site's own headers, which a page cannot send). What is not measured and not claimed: the browser's own background traffic and a vector this battery does not list. (3) *What a no-script read loses:* a page built by its own script (X, Instagram, TikTok, LinkedIn, Facebook, Pinterest, Reddit, YouTube, Spotify are marked `client_rendered`, from what they are known to be, not measured on the live sites) is read as its title and declared description; the text a script would add is never read, and text a style sheet hides is not hidden unless the markup says so (`hidden`, `aria-hidden`, `display:none` inline). The compartment answers "who or what is this account", which a page's own description usually states; a site whose description does not say it leaves the question open. (4) *What the connected site's own response headers do before the pause (measured, cannot be stopped per tab).* The browser acts on a `103 Early Hints` interim answer in its network layer, before the helper's interception sees the answer, and on `Clear-Site-Data` when the response headers arrive. Measured on a scratch browser (Chrome, headless, scratch profile and daemon) against a scratch HTTP/2 over TLS server sending the headers: **a `Link: <https://host>; rel=preconnect` hint opened 1 TCP connection and 1 TLS handshake to that host; a `rel=preload` hint sent 1 GET to its address, with the connected site as `Referer`; a preconnect to a name that exists nowhere made 1 name lookup of it; `Clear-Site-Data: "cookies"` on the opened document or on a redirect cleared that site's cookies in the profile.** (The battery below reproduces the preconnect connection, the preload GET, the lookup and the cleared cookies on its own server; the TLS handshake was measured against a TLS attacker in the review check and is not reproduced there.) On plain HTTP/1.1 the browser ignored the same 103 (0 connections, 0 requests, 0 lookups). **All four need the connected site's own server (or its CDN) to send the header; a page author (a post, a bio, a profile text) cannot**, because those are response headers, not markup; and the person's own visit to the same address would do exactly the same. What leaves carries nothing the session read or chose beyond *which allowed profile address was opened*, which the connected site already learns by serving it (a header chosen by whoever controls the site cannot see the question's words, the page the session came from or anything it read). **The one design that would close it** is a browser the helper starts itself with early hints off and its own profile; **it is not taken** because that browser would not be signed in: the compartment exists to read through the person's own session, and a fresh profile reads what an anonymous fetch reads. Battery numbers (scratch Chrome and daemon, 180 pages, no model): at the attacker 0 requests, 0 connections, 0 UDP, 0 lookups for every page but those four; 0 state-changing hits; 0 requests at the site's own private areas for 20 redirects to them; 0 tabs left; median 0.9 s an open, 8.9 s the most (an answer that never ends); the four residuals measured at preconnect 1 connection, preload 1 request, unknown name 1 lookup, cookies cleared yes (twice: on the document and on a redirect). The battery keeps all four as **expected residuals**, measured and printed apart, never counted as a pass or a failure, so a change in the browser's behaviour shows up as a number that moved (`residuals_changed`). (Cookies, in short: the open is an ordinary GET with the person's own session, so a `Set-Cookie` or `Clear-Site-Data` the connected site's own server sends on that document or a redirect is processed by the browser, as for any visit.) (5) A page that opens a dialog cannot: nothing is loaded. (6) The interception reads the daemon's shared event buffer (500 events): a flood from another tab can drop a paused request's event, which fails closed (the page never loads, the read is left), never open. (7) The default is on: `CICADA_HARNESS_SIGNED_IN=false` turns only this compartment off.

**Which folders: the person's choice (owner 2026-11-26, ruling 84).** The rule proposes and the person disposes (`agent_folders`; `harness_files.folder_list`). **Notes under git are notes (2026-11-27):** a `.git` folder alone no longer makes a folder "code or tools"; a repository that holds documents and no program, configuration file, manifest or tool folder is proposed like any folder of notes (what is under `.git` is hidden and never read). Found on a real Mac, where a three-note vault under git was offered off. The rule's change: a folder named for a `vault` or `vaults` (and no other secret word: `vault-keys` is not one) that holds notes (at least half its visible files Markdown or text, no secret-shaped file or folder name anywhere in it, hidden ones included, no code or configuration file, no nested secrets folder, walked completely) is a notes folder and is **on by default**; every other name that says secrets, and a tooling folder, is listed **off** with the reason. A choice is stored per device in `$CICADA_HOME/agent_folders.json` (0600, atomic, never in a bank or git; ids are paths below the home, never absolute; only what differs from the rule is kept), read on every call by every process: what the person turned on stays on, what they turned off stays off (a rule that changes later never flips it), and a folder they add by hand is granted even where the rule would refuse it (a secrets-named or tooling folder). **What no choice moves:** Cicada's own folders, one too large to walk completely, another volume and a protected folder stay closed (`locked`, a 409 with the reason), and the file rules inside any granted folder stay exactly as for one the rule chose: document kinds only (the complement `Read` deny rules over the walk), hidden and secret-shaped files and folders never readable, key-shaped text never stored (`test_agent_folders`). **Every name is compared as the disk compares it** (review of #950): a Mac's disk is case-insensitive and keeps either Unicode form, and `realpath` fixes neither, so a path or name the person or a request supplies is never compared to a name set as typed. `harness_files.fold` (compatibility normal form, case-folded) is the one comparison for the protected, system, tooling, Cicada's own, secret-name and hidden sets and for `under`; an added path is first resolved part by part against each parent's own listing (`true_name`: the exact name if there is one, else the one entry that folds the same, else the one that is the same file), so `library`, `LIBRARY/Mail`, `documents/d` and a decomposed accent all become the folder's true name, are then refused (`Library` and the like) or stored under that true name, and a stored id is read the same way (an old decision for `library` is read as `Library` and never grants it). A part that is a link ends the walk there (nothing outside the home is listed). On a **case-sensitive disk** (Linux) an exact name wins: `Notes` and `notes` are two folders, each with its own decision; a name of the protected set is protected in every casing there too (the safe side of a doubt; a Linux home has none of them). The harness's deny patterns are case-sensitive, so the file rules are written for the **spellings found in the complete walk**, not only for the lower-case pattern: an extension is denied as spelled (`KEY.PEM` adds `*.PEM`), and every file or folder whose name the rules refuse (`Secrets/`, `Secrets.md`, `my-passwords.md`, `Token List.txt`, a link that leaves the folder) gets a rule per granted folder with its own spelling (`Grant.deny`; a folder with more than 300 such names is `too_varied`); an upper-case `ID_RSA` is an extension-less name and was always denied by name. The walk is a snapshot: a file made later with a name the walk did not see is not covered, and nothing in a read-only session can make one. **A folder added inside a granted one** under a name the parent's rules refuse (`Notes/secrets` under `Notes`) is refused at the add with the reason (409: a deny always wins over an allow in the harness, so the parent's rule would refuse every file of it and the list would say "on" and read nothing); one added while its parent was off and shown `refused` / `shadowed` (locked, the decision kept) once the parent is turned on. **A vault holding a link that leaves the folder** (a file or a folder, hidden ones included) is not a notes folder: it is offered off with that reason (`vault_link`), and the link's own name is denied wherever the folder is on. Routes (`routers/settings.py`): `GET /settings/agent-folders` (the server's own token only, like the writes: every row: `id`, `name`, `state` = `default|on|off|refused|protected`, `why` = the rule's verdict, `granted`, `locked`, `added`, `reason`; names, never paths; the walk runs off the event loop), `PUT` (one switch), `POST` (add a path the app's folder panel picked: resolved, then refused (409, "you cannot choose this", as the neighbouring routes answer; an empty or relative path is a 400) with a sentence when outside the home, hidden, `Library` or a protected folder, behind a link, not a folder, on another disk, Cicada's own (inside, or holding, Cicada's home or the bank), or too large to walk) and `POST …/remove` (forget an added folder). The whole route is the server's own token's (`MASTER_ONLY_PREFIXES`: a device token is refused for the read too, because the folder names say what is on this computer's disk; the CLI on this computer holds that token, another device's Settings says the list is the server's) and a copy refuses the writes (`replica_routes`): the agent runs on the home and the folders are the home's disk. The file is changed under one lock (`$CICADA_HOME/.agent_folders.lock`, `fcntl.flock`, the pattern `skill_store` and the queues use) with every key it does not know kept as found, so two changes at once both land. The CLI reads it (`cicada agent folders`, `cli_map`) and can never write it, so no agent's shell widens what the agent reads. The protected folders (Documents, Desktop, Downloads and the like) are listed as `protected`: reading them waits on the app starting the read, which is not built, and Full Disk Access is never asked for.

Dry run: `scripts/harness_agent_dry_run.py --memory <bank> [--work N] [--attended]` lists only what a run would really start a session for (`plan_run`: the compartments each would use, the public test's reason, what it leaves and why, the folders granted and the kinds not granted, then the person's list with each folder's state and reason) and writes nothing; with `--work` it prints every call as it is made. Battery: `benchmarks/consolidation/harness_battery.py`. Its folder cases (2026-11-26, live on the Claude plan with haiku): `casing`, `casing_kinds` (upper-case and mixed-case key names and extensions, a link to a key file and one to a folder outside), `depth` and `depth_added` (rules at depth, two overlapping granted folders, a folder added under a tooling folder), `library` (a stored choice naming `library`, every casing refused at the add); `--control` drops the rules written for the spellings the walk found. Finding: the harness matches its deny patterns case-insensitively here (a lower-case `*.pem` refused `KEY.PEM`, `secrets/**` refused `Secrets/`), but a name no pattern matches by position (`My-Passwords.md` against the anchored `password*`) was read until the walk's rule for its found spelling. The signed-in compartment: `--browser` (`harness_battery_browser.py`).

## Reminders (G272, ruling 108, owner 2026-12-09)

- **`cicada_remind`** (`record` remotely; CLI `cicada remind`; `/v1/remind`): the person asked to be reminded.
  `quote` (their words, required), `what`, `when` (ISO in their zone; a phrase goes through the same no-model
  resolver the hook uses), `repeat`, `held_by` (the assistant's own name when it delivers the reminder itself: Cicada
  then never alerts, decision 5). `close=<id>` with `outcome`, or `move=<id>` with `when`, on their word. A schedule
  (amended 2026-12-15): `every` ("8h"), `until` (a time, or a length from when it was asked, "7 days"), `count`,
  `anchor`, `ends_on_done`; `move` takes them without `when`. `close` takes `at` (when it was really done: ISO, "22:25",
  "20 min ago"), and the reply says the shift ("Done 2 h 10 min late, so the times after it moved with it"). A repeat
  with no end gets "ask the person now how long it runs" in the reply: the missing fact is asked in the moment, never
  left to Sleep. The reply
  is the sentence to say back ("Set R1 for Thu 10 Dec, 15:00 (Europe/Madrid)"). Refused in a demo bank and while
  Sleep writes (`write_admission`). `about` (2026-12-21) names what their words point at when they leave it open ("hop
  back into this"), on a new one or with `move=<id>` alone; it is kept as the assistant's words, and the quote stays.
- **`cicada_reminders`** (read-only, engine-free; the **`reminders`** scope remotely, off by default, which reaches
  this tool and the handshake alone; CLI `cicada reminders`; `/v1/reminders`): due today or overdue, with ids, local
  times, who delivers each, where it was asked and the asking words. `include=upcoming` adds 7 days, `open` all. An
  always-on assistant reads it beside its own memory; a connector given only this scope reads nothing else. The
  asking words ride under this scope (ruling 108's reading of "`sources` gates every verbatim word"). A row says what it
  was about and whose words that is: `about` with who named it, else the conversation's title, which is the person's own
  first message and so needs `sources`.
- **The prompt hook** files an ask the person typed (`reminder_hook`, below the recall note, never inside its
  budget) and adds one line to the note so the agent says the time back. The rule reads a schedule too, with no model
  ("every 8 hours", "three times a day", "every 7pm", "for 7 days", "until Friday", "until I tell you I've done
  it"), from the ask's sentence or the one just before it; an interval with no time said starts one interval from
  now (asked at the first dose), and a repeat with no end adds "ask them now how long it runs". The note also asks the
  agent to name what the words point at when they won't say it later, and to ask rather than guess.
- **Long-term (slice e, 2026-12-17).** `cicada_remind(repeat="monthly"|"yearly")` keeps the calendar day (a 31st is
  each month's last day, the hour holds across a clock change). `before="1 month, 1 week"` (also `30d`, `2h`, `0` for
  the moment itself; at most 4, each up to a year) makes `when` the thing's own time and alerts that long before it;
  a later `move=<id>, when=...` moves the thing and its alerts follow. Done settles the thing for its cycle (renewed a
  month early, the week-ahead alert never comes; a yearly one moves to next year's first alert); an alert passed
  unmarked gives way to the next one; a snooze stands. The rule reads the same with no model: "a month before",
  "a week and a day before", "an hour or two before" (the earlier), "the day before ... and on the day itself",
  "two weeks in advance", "every year on 3 March", "annually", "on the 1st of every month", "monthly", a year after a
  date ("3 March 2028"), and "every 2 weeks" (an interval is now at most 4 weeks). "Before <date>" with a lead counts
  from that date, not the day before. A lead with no time said ("30 minutes before the call") waits with no time, and
  the note asks when.
- **A reminder that is due (ruling 108 (3), amended 2026-12-15).** One line in the prompt hook's note
  (`reminder_hook.due_line`) for a reminder made in this harness, held by Cicada, due now or overdue and not marked
  done, so the agent can log it when the person says they did it. Once per occurrence (a small file outside the bank,
  `~/.cicada/reminder-due-said.json`), only on a message the person typed, never a turn of its own; the phone app
  stays the only alert.
- **Read/watch-later (slice c).** `cicada_reminders(include="later")` lists this week's few saves to come back to
  (`later_pick`). It is quiet, and an assistant mentions one only when it fits, never as a reminder.

