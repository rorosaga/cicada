<!-- Part of ../features.md, which lists every heading. "Above" and "below" may mean a sibling file.
Repository paths are relative to the repository root; a rail stated in ../rails.md binds here too. -->

# Inbox: the other kinds of question

**Decay is no longer the special case.** Served as `Still tracking {name}?` with `archive` / `keep`,
synthesised at read from the page's `last_referenced`, never written. (The item *file* Sleep writes for
a decay nudge is only the anchor the app answers; **it is keyed `(entity_id)` and asked once**: an
entity with an open decay item — pending or deferred, raised by the entity path or by any of its
fading claims — is refreshed (`priority`, `updated_date`, and each fading claim it names joins `claim_ids`, so
a *keep* answer reaches every claim the question covered, not only the first), never duplicated; a bank's
older pile of copies is collapsed once by `inbox_migration.dedup_decay_items` (its own `.deduped_decay`
marker, oldest kept, claim ids folded in); and a cycle opens at most
`decay_inbox_cap_per_cycle` new ones (10), lowest confidence first, through one `DecayBudget` shared by
`inbox_generator.generate` and `write_claim_nudges`. What the cap turns away is counted in the cycle's
`sleep_run` row as `decay_nudges_deferred` and raised again next cycle — never silently dropped.) Its question sets
`allow_other: false` and **the whole stack now means it**: free text on resolve is a `400`.

**Neither is a bookmark removal.** Served the same way as decay — two closed options
(`keep`/`remove`), no free text, no recommendation (the proposal came from the browser's own
before/after diff, not the extractor) — `remove` archives the media entity it named; it is never
deleted.

**Follow-ups (G141 PJ-6).** A quiet ongoing happening (quiet ≥ max(21 days, the project's own Q)), a
planned milestone 3 days overdue, or a `due` that expiry closed in the last 14 days raises one
engine-free `followup` item — at most one open per project and three in the bank — written by Sleep's
tail right after expiry (`Follow-ups <date>`, `cicada`, `sleep/followup`, dirty pages skipped) and served
as a question at read, like decay. Its 'not now' is an explicit option that defers 30 days (`allow_defer`
false, so the shipped app's 7-day button never shows; the server clamps any defer to 30). Answers go
through `progress.py` (origin `clarification`) and grade the extractor: done/still agreed, 'That didn't
happen' overruled, a person's own thread always neutral.

**An agent's proposed page edit (`page_edit`, G198, owner ruling 2026-10-14).** When an agent that is not on the person's
list of agents that edit pages directly (Settings; `GET/PUT /settings/editors`, `page_editors`; Claude Code and Codex are on
it until the person changes it, owner 2026-10-14) calls `cicada_edit_page`,
the edit is checked against the page and filed as one item: `question` "An agent suggests a change to <name>: <reason>",
two closed options (`apply`, `dismiss`; no recommendation — Cicada proposed nothing), `allow_defer`, and a body that previews
each change in plain words; the item keeps `proposed_by`, `reason`, the request (`edit`), its evidence spans and the
conversation. `apply` plans the edit again on the page as it is then — a page that changed so it no longer applies answers
409 and writes nothing — writes it and commits the page with the retired item in one commit under the agent and `user`
(`storage.md`, *A page edit's commit*); `dismiss` retires the item as the person's. Both run inside the answer's write
admission, under the page lock and git's write lock. It is graded like every verdict (G113): `apply` agreed, `dismiss`
overruled — the agent's reward signal. App-only: no agent ask path serves it and `cicada_resolve_inbox` refuses it.

**A re-raised conflict joins the question already open (2026-10-27).** One open question per page and predicate
(`find_open`); a re-raise merges its answers in (`inbox_generator.merge_options_into`). A description question is
re-raised in new words most nights, and each night appended one more near-identical pair (`a, b, ax, bx, axx, bxx …`:
"Still in the beta" / "Already in production", then "Final beta weeks" / "Already shipped to production"). Now, on a description
question only, an incoming answer that says what an open answer on its side says (`near_duplicate`: the same subject
words, or one holding all of the other's two or more; never when only one is negated, never on one shared word) is
that answer; and when one side of a re-raised pair joined an open answer, its other side joins that answer's
counterpart (the answer appended with it, `raised_with`, else the other side first seen the same day). Both only bump
`last_referenced`; the label the person already saw stays. A pair matching nothing is appended as one pair, stamped
`raised_with`. A claim conflict's answers are values: only the exact label joins. Open questions with near-duplicate
answers already written stay as they are until answered (no rewrite of an open card).

**G98 rule.** A multi-valued predicate never opens a conflict; an existing one is served
`informational: true` — the card lists the values and offers `Got it`, which removes the item and
touches no claim.

**Three resolution paths for a clarification:** organic (the user provides context later, Sleep
promotes it), agent-initiated (the agent asks in flow when the topic comes up), manual (the app).

**In conversation, questions come up naturally (owner, 2026-10-14).** An agent sees an item only when the
conversation is about that question's own subject — its page in scope AND its predicate, options or words in what the
person said (`inbox_ask_gate`; a decay question never comes up in conversation). It asks in its own words, or not at
all; when the person's words already answer it, it resolves it without asking (`cicada_resolve_inbox(…, quote=<their
words>)`: kept as a relay episode — the agent's text, `relayed_by` and `session_id`, untimed — cited as the answer's
evidence, the commit naming the agent and the conversation, `answered_in: conversation` on the ledger row; never in a
demo bank) and says what it noted in one line. "What is in my inbox?" lists everything (`mode="list"`). Detail:
`mcp.md`, *Questions come up naturally*.

**"What's the name of your partner?" (placeholder people, 2026-10-14).** A `clarification` with `asks: name` is
the question about a person Cicada knows only by a relation to the owner (`role_people`; written by Sleep's Stage
5.4 or the repair script, one per page, never after a decline, and, since 2026-11-24, only once the person has come up in a
second conversation: `role_people.ensure_question`, `heard_again`). It carries `question`, one option
(`rather_not_say`, "I'd rather not say"), `allow_other` and `allow_defer`, and `owner_role`. The answer
(`inbox_service._resolve_name`): a typed name (`resolve` or `answer` with `answer`) that is exactly one person
page's name or alias (case, accents and spacing aside) folds the placeholder into that page through
`entity_merge.merge_entities` — the person's answer is the evidence — and records the relation in `owner_roles`;
any other name renames the page (`rename_references`: its claims, the graph's edges, every other page's `related`
and wikilinks follow; the id moves to the name's), and a person page whose name contains it or is contained in it
("Carl" / "Carl Example"), or several pages of exactly that name, gets a "Possible duplicate" `merge_suggestion`
each — never a merge; such an item carries `fold_page: true`, and only a flagged item's "merge" folds its page into
the target. An answer that reads as a relation ("my girlfriend", or the asked relation itself) or a self-reference
is a 400 and writes nothing; a bare word that is also a name ("Tia") is a name.
`rather_not_say` (or a dismiss) keeps a role title, never the owner's name, and sets `name_declined`. The commit is
the person's (`Cicada-Author: user`, `inbox/clarification/resolved:answer|rather_not_say`). The question is served
while its page is archived (it is about who the person is, not whether the page is live; `_hidden` asks
`_subject_gone` with `clarification:name`): only a dropped or merged-away page retires it. A `merge_suggestion`
flagged `fold_page` folds its page into the target on `merge`; every other item (Stage 2's, asked about a mention)
keeps the note-only answer, even when a page was promoted under the mention's slug since. A `merge` on a name Sleep
held (G209, an item marked `held_mention`) also lands the claims held on its pending line on the target, through
Stage 3, in the same commit (`capture-and-sleep.md`, held names); `reject`, `dismiss` and `skip` release nothing, and
Sleep's settle never folds the page a held mention shares its id with (or an unflagged question's from 2026-10-27 on); it then leaves the question pending for the person rather than closing it with both pages left.
The app draws a name field, Submit and "I'd rather not say" (`NameBody`, `app.md`); an older build sees the option
and Other… and still answers it.

**Observer inconsistency — resolved (G117).** All five sites (the inbox resolve path, Telegram
capture, `agentic_write`'s trust/origin gate, and MCP `cicada_write_claim`'s schema/description) now
read `owner_identity.resolve_observer` instead of a hardcoded literal, so a bank's claim lineage
never forks across writers.
