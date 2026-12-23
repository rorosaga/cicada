<!-- Part of ../mcp.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Ask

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

**Whose memory it is (G257, 2026-12-22).** Where the memory needs it, both of Ask's prompts open with one line, `owner_identity.whose_memory`, so every
door that asks (the app, the phone, `cicada_ask`, `/v1`, the CLI) is told the same: whose memory it is and who "me" is. Before
it, "What do you know about me?" on a new memory holding only a pasted ChatGPT memory was refused 3 of 3: nothing said the
name in those notes was the person's. The bank's owner page says whose memory it is, `owner.json` who uses this install:
- *The same person* (one name inside the other counts): "me" is the owner. A memory another AI app kept is told as what that
  app had noted, never as the person's words.
- *Somebody else's memory* (the demo, one somebody gave): "me" is the reader, and nothing of the owner's becomes theirs.
- *No saved name:* the notes are told to the person as theirs, with the name they are under.

The line is there only when the memory needs it: it holds another app's notes, or its reader is somebody else. Any other
memory's prompt stays as it was. Said to every memory, the line was never shown to be free: on LoCoMo-200, three rounds side
by side on one commit, 186.7 with it against 187.3 without, with its own rounds from 184 to 191 (not decided). A memory that holds
another app's notes gets the line on every question, not only on those about the person, and no question set covers that.

People who share the owner's name are named in the line, at most 8 (`_names_like`: a person page of their own, or their own
section in the pasted notes, never the owner's alias), and so is the fuller name that opens a line of the notes' own profile
("Maya Example" when only "Maya" is saved), as the owner's. A rule alone was not enough: with only
a first name saved, a search shows the other person's line by itself, and it was taken for the owner's in 3 of 5 tries.
`api/tests/test_ask_whose_memory.py`.

**Ask's days (G136, 2026-12-22).** Every agent door keeps a day as the model wrote it: `cicada_ask`, `/v1` and
`POST /ask`; the prompt has no rule for it. A person's surface says it in words as it shows it, by one reading in three
places: the Mac as it draws (`DayWords.inAnswer`), the phone's door as it answers (`day_words.in_answer`, only
`phone_memory.shown`) and the browser app (`api/web/days.js`). "2026-05-17", "Dec 10" and "14 March 2027" read "May 17th",
"December 10th" and "March 14th, 2027"; a Spanish answer says "17 de mayo". The year is said only when it isn't this one,
and a quote, code, a link, a file name, an id or a range ("14 to 16 March 2027") stays as written. The terminal
(`day_words.for_terminal`) turns an exact day into words and leaves a day the model wrote its own way. The notch has no Ask.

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
