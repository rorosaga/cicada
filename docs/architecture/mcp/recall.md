<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Recall, search and reading a page

The interface between any LLM and the memory system. On `initialize` the server returns the G75
handshake as `instructions`. Claude Code's sessions start with a short text of
their own instead (`handshake.session_contract`, 2026-12-23), in `instructions` and in the SessionStart note alike: six
lines (seven while reading pages is on), then who the person is, their timezone, the rules they gave, their projects and
a line for each skill they installed or chose. It leaves out what Sleep inferred of their habits, the engine and queue
line, the optional `State:` line and the how-to of each tool, which each tool's own description holds. It replaced the whole contract there because
agents given that text left more everyday tasks undone, in a private benchmark through the real hooks: they asked for an
approval nobody wanted, or called the memory unconfirmed. Its first line says both halves, and both were tested: the
memory never adds an approval step, and never takes one away when a tool, an app or the agent's own rules want a yes. Any
change to its words is tested again on both. It also fits Claude Code's cut of `instructions` (4,096 characters, 2,048
before v2.1.296; G149 R-H8). `cicada_handshake`, the skill and every other client keep the whole contract: the short text
was measured with Claude Code alone. On query: check `memory/inbox/` for an open question about what the query is about
(the ask gate below) → search the vector index → search the markdown graph → follow wikilinks for relational depth → progressive
disclosure (cluster pages → entity pages → episodic sources).
Recall prose summaries, including related-page blurbs, strip closed claims fences
before truncation; `cicada_recall_detail` returns the complete page for structured reads — the file, then, when
it keeps older facts beside it (`facts_ledger`, `storage.md`), a `## Older facts` block, and, when
its older claims live in its ledger (`claims_ledger`), a `## Claims ledger` block with those lines. `cicada_recall`
answers a question from every fact and a bare name from the page's own list, what matters now. A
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
