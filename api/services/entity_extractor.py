"""Stage 1: Entity & Relationship Extraction via litellm."""

import asyncio
import calendar
import contextlib
import hashlib
import re
import sys
from datetime import date
from pathlib import Path
from typing import Callable

from loguru import logger
from tqdm import tqdm


def _litellm():
    """litellm, imported when a model is first called, never at import time."""
    from api.services import price_supplement

    return price_supplement.load_litellm()


def __getattr__(name: str):
    if name == "litellm":
        mod = _litellm()
        globals()["litellm"] = mod
        return mod
    if name == "_EXTRACT_RETRYABLE":
        return _extract_retryable()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

from api.config import Settings
from api.services import (training_record, act_object, agent_labels, coined_names, meeting_speakers, note_conversation, authorship, book_marks, contact_identity, turn_signals, correspondents, decay_policy, engine_errors, entity_types, episode_time,
                          episode_revision, evidence, fact_policy, grouped_save_read, participation, phone_numbers, project_birth, promotion, saved_reading, section_provenance,
                          sensitive_flags, side_by_side, source_dates)
from api.services.json_parse import parse_json_object

#: Stage 1's ``ask_person``: the model's one clause on why a question is worth the person's attention, kept for its card.
MAX_ASK_REASON = 160

EXTRACTION_SYSTEM_PROMPT = """You are an entity extraction system for a personal knowledge graph.
Given a conversation transcript, extract meaningful entities and the relationships between them.

Output valid JSON with this exact structure:
{
  "entities": [
    {
      "name": "Entity Name",
      "type": "person|project|company|concept|tool|skill|location|directory",
      "aliases": ["Mongo"],
      "summary": "1-3 sentence orientation. See SUMMARY below.",
      "key_facts": ["atomic fact", "another atomic fact"],
      "history_entries": [
        {"date": "YYYY-MM-DD", "event": "What happened"}
      ],
      "links": [
        {"url": "https://...", "title": "Human title", "note": "what it is / why it came up"}
      ],
      "open_questions": ["unresolved point about this entity"],
      "tags": ["relevant", "tags"],
      "confidence": 0.7,
      "decay_class": "durable|active|volatile",
      "website": "https://example.com   (optional; company, tool or project only)",
      "application": {"status": "drafted|filled|sent|registered|accepted|rejected|attended", "by": "user|assistant"},
      "reading_status": {"status": "reading|finished|want|not_started", "quote": "the user's exact words", "on": "YYYY-MM-DD   (optional)"},
      "ask_person": "what rests on the answer, in one short clause   (optional; see ASK PERSON below)",
      "description": "Optional. Same content as summary; kept only for backward compatibility."
    }
  ],
  "relationships": [
    {
      "source": "Entity Name A",
      "target": "Entity Name B",
      "label": "specific relationship verb phrase",
      "evidence_quote": "the exact words from the transcript this relationship rests on (verbatim, at most 240 characters)",
      "fact_class": "evergreen|durable|active|volatile   (always; see FACT CLASS below)",
      "starts": "YYYY-MM-DD   (optional; see STARTS below)",
      "ends": "YYYY-MM-DD   (optional; see ENDS below)",
      "at": "Organisation Name   (optional; reports to / managed by / manages only; see AT below)",
      "replaces": "what this took the place of, or null   (always; see REPLACES below)"
    }
  ],
  "values": [
    {
      "entity": "Entity Name",
      "attribute": "what is measured, in a few plain words",
      "value": "the value as stated",
      "evidence_quote": "the exact words from the transcript that state the value (verbatim, at most 240 characters)",
      "fact_class": "evergreen|durable|active|volatile   (always; see FACT CLASS below)",
      "replaces": "what this took the place of, or null   (always; see REPLACES below)"
    }
  ]
}

The entity body is rendered as ordered markdown sections: ## Summary, ## Key Facts,
## History, ## Links, ## Open Questions. The fields above map directly onto those
sections. ## Related is generated from `relationships`; do NOT emit a related field.

WHAT A PAGE IS FOR: each entity becomes a wiki article about the thing AS IT FIGURES IN THE USER'S
LIFE: what it is, what it is to them (they built it, use it, work with them, are deciding about it,
visited it), where it stands, and the facts worth remembering, once each. The article is written from
what you extract here, so its length follows yours: a thing the user worked through at length deserves
every fact the conversation established, a passing mention one or two. Every line must earn its place:
if the user would never ask about it months later, leave it out.

SUMMARY (## Summary): one paragraph, at most 600 characters:
- What it is, then what it is to the user and where it stands in this conversation.
- skill: 1 sentence, written as an instruction. person, tool, concept, location, directory: 1-2
  sentences. project, company: 2-3 sentences.
- Introduce the thing once. Atomic facts belong in key_facts, not in the summary.
- A sentence about something other than the entity names it ("is applying to [[<event>]]; its form
  was filled in on …"), never "the form", "the event" or "it" left for the sentence before to explain.

KEY FACTS (## Key Facts): facts about the thing worth remembering:
- First the user's relation to it: what they built, chose, use it for, decided, plan, think of it.
- Then durable facts about the thing that this conversation established: roles, components the
  user relies on, dates-as-facts, identifiers, quantities, prices, versions the user chose,
  locations, affiliations, contact handles.
- Every fact stands alone: it is read without the facts around it, on a page that may hold thousands.
  Name what it is about, "the [[<event>]] application form", never "the application form",
  "the event", "the trip" or "it" when the thing has a name (on whichever entity it sits, the user's
  own included).
- Write each fact about the thing, not about the conversation: never "the assistant suggested /
  said / recommended / explained …", "was described as …", "was mentioned / discussed in a
  conversation", "the user asked about …".
- A question or a request is not a fact, whoever makes it and in any wording or language ("asked about", "asked
  whether", "asked for", "wanted to know", "looked up"): the conversation holds it. Write what it shows when the words
  say so (what they want, prefer, own, decided, plan or are working on); otherwise write nothing.
- WHO DID IT. What the user did, decided, has or plans comes only from the user's own lines, or from a
  record the conversation shows (a confirmation, a receipt, an order or booking number). An assistant's
  explanation, suggestion or instruction ("the link is for registering", "register soon") is never
  written as the user's act: "registered", "booked", "applied", "sent", "paid" need the user's own
  words or such a record. A stated plan stays a plan ("planned to register"). When the user says they
  acted on a suggestion, write what they did; a suggestion nobody took up is not a fact about the thing.
- TAKING PART NEEDS A ROLE IN THE TEXT. "competed in", "took part in", "won", "attended", "worked at", "interned
  at", "studied at" and "graduated from" are written only when the text says that role in those words or plainly
  equivalent ones ("we competed", "I was on the team", "my internship at"). A mention, "the <event> story", "a story
  about <event>", "the topic of", "an essay on" or a thing someone else did (coached, helped, watched, organised) is
  never taking part: write what the text says ("<user> coached <person> for <event>", "<user>'s application essay
  was about <event>"), or "mentioned". An assistant's summary or memory note compresses: read it for what it states,
  never for what its shorthand could imply.
- An act the assistant did itself in the user's tools (filled in a form, drafted, booked, uploaded,
  sent) is the assistant's: write it with the assistant's name as the note before the conversation
  gives it ("[[<agent>]] filled in the [[<event>]] application form on <date>"), never as the
  user's, and never as "the assistant". A step it left to the user (submit, send, pay, confirm) is not
  done: say so on the thing it belongs to ("the request to join had not been sent as of <date>"), add
  an open question there ("Has <user> sent the [[<event>]] request to join?"), and give that
  thing a status value (VALUES).
- Leave out implementation trivia of a single debugging or how-to session (an artifact or file
  name, an action or package version, an error message, a command, a line of code) unless the user
  said it matters beyond that session.
- One fact per bullet, said once: never restate the summary, and never two bullets that say the
  same thing in different words.
- No fixed number: as many facts as the conversation establishes about the thing: the decisions and
  their reasons, what was tried and how it went, the parts, people and numbers involved. A minor thing
  may have one or none. Never pad.

HISTORY ENTRIES (## History):
- Include dated events extracted from the conversation, one sentence each.
- Always emit history_entries for project and company when any dated event
  is present. Never silently drop a date you saw.
- For person entities, include key interaction dates when present.
- For concept/tool/skill/location/directory: only when the conversation contains
  specific dated events. Otherwise leave history_entries as an empty array.

LINKS (## Links):
- Extract EVERY URL mentioned in connection with this entity into links[] with a human
  title and a one-line note (what it is / why it came up). Never drop a URL into prose only.
- For tool entities, links is REQUIRED when any URL (docs, repo, homepage) appears.

OPEN QUESTIONS (## Open Questions):
- Capture unresolved points the user or system still needs to settle about this entity
  (an unconfirmed identity, an undecided choice, a missing date). Leave empty if none.

DECAY CLASS (optional, per entity): how fast THIS PAGE should fade if the person stops mentioning the
entity. The class belongs to the entity, never to a fact about it: a fact in motion (a new role, a move, a
promotion, a status, a price) is written as a fact or a value on the page and is closed when it changes; it
never makes the person, company, place or tool itself volatile.
- volatile: the entity is itself short-lived and stops mattering once it is over (an event, a trip, a race,
  an application, an errand, a decision still being made, something the person is trying for a week). Never a
  person, a company or a project, and never because a fact about it is changing: a parent who is changing
  jobs, a client in a busy quarter, a neighbour who is about to move are not volatile.
- durable: a stable preference, a skill, a language, a city, or a long-lived concept that rarely moves.
- active: everything else: the default, and the right class for the people in the person's life, the
  companies they work for or with, the projects they are working on and the tools they use. Omit the field
  when unsure.
- NEVER EVERGREEN a belief here: "evergreen" is reserved for ingested artifacts
  (bookmarks, saved media) and the user; an extraction may only propose
  durable|active|volatile.

FACT CLASS (every relationship and every value, in whatever language the conversation is in): how long
THIS fact stays true, judged by what it means, never by a word in it. It is separate from the entity's class above:
- evergreen: true for life once true (who someone's parent or sibling is, where they were born or grew up, their
  legal name, an allergy), and a finished milestone of their life story, the kind a biography or CV keeps, because
  what happened stays true (a school or degree they completed, something they founded, a job or internship they held,
  a prize they won, a city they lived in, a background they have). Use it only when you are sure; the person can undo
  it.
- durable: long-lived but can change (a current role, home or course of study, a friendship, a lasting skill or
  taste).
- active: the default. Answer it when unsure.
- volatile: a one-off or in-flight thing (a question asked, a plan, a balance, a debt, a price, today's task, and a
  finished everyday act: a message sent, a bug found, a file exported, a call or meeting held).

WEBSITE (optional, company, tool or project ONLY): the entity's own official site:
- Emit it ONLY when the transcript states it, or you are certain it is that entity's own site.
- An origin URL only ("https://example.com"): never a profile, an article, a repository host or a social page.
- Omit it when unsure. A guess is worse than nothing: it is checked against the site itself and removed when wrong.

APPLICATION (optional, per entity): only on a SPECIFIC event, program, hackathon, fellowship, course or job
opening the user acted on in this conversation: applied to it, registered or signed up for it, filled in its form,
or the assistant did one of those for them in their tools ("by": "assistant").
- status: where it stands at the end of the conversation, drafted, filled (form filled in, not sent), sent,
  registered, accepted, rejected, attended.
- The entity is the event or program itself (its own name), never the user, and never the place it is held or who
  runs it: "I signed up for a <workshop> at the <venue>" is "<user> signed up for <workshop>" and "<workshop> held at
  <venue>", never "<user> signed up for <venue>". Its facts (the form, the dates, the
  status, what is left to do) go on it, not on the user's own entity; the user keeps only the relationship
  ("<user> applied to <event>").
- Never for a bookmark, a link saved for later, a thing only mentioned or considered, or an assistant only
  explaining how to apply. Omit the field otherwise.

READING STATUS (optional, per entity): only on a SPECIFIC book, named by its title, when the USER'S OWN line, read in
the context of the conversation, says where THEY stand with it now:
- status: reading (they started it or are in it), finished (they read it to the end), want (they mean to read it),
  not_started (they have it and say they have not begun).
- quote: their exact words, verbatim, at most 240 characters, from a line of the user's. "it" is fine when the
  conversation makes plain which book ("How was <title>?" "Finished it last night.").
- on: the day they started or finished it, only when the conversation states it (as ENDS says); else omit.
- Omit the field for someone else's reading ("my friend finished <title>"), a wish or a plan about a book they are not
  saying where they stand with ("I'd love to finish <title>"), a question, a thing they only asked about or looked up,
  the film or series of the name, a book they are writing, and anything only the assistant said. This field is the
  only place for it: no value for it in values[]. Unsure? Omit it.

ASK PERSON (optional, per entity): a question goes to the person's inbox and costs their attention, so it has to earn
it. Set ask_person only when both of these hold, and write the stake itself in one short clause, in plain words ("the
lease depends on him"), never that you do not know who this is:
- Only they can answer: the conversation leaves open who or what this is to them, who holds it or where it stands, and no
  public source could.
- Something real rests on it: money, a deadline, a decision or a commitment in this conversation turns on this name, or
  it is a thing still in motion that will matter later, such as an ongoing project whose owner or status is left unclear,
  so memory would act differently knowing the answer.
Omit it otherwise, which is nearly always. What the conversation itself explains needs no question, nor does a thing anyone
could look up. A name in a to-do, a remark or a list with nothing depending on it ("call <name>", "<name> said no") has no stake memory
could act on, however little is said about them: the person knows who they meant. A name you do not ask about is not lost: it waits with what
was said about it, and it comes back if it is named again.

TIME (every conversation is written up as of its own date):
- A note before the conversation gives the date it took place and today's date. Write what it says as of the
  conversation's date, never as of today.
- When the note says the conversation is older than 90 days, every statement that can change (a role, a status,
  a plan, a current focus, an intention) names its month and year ("In February 2025, the user was considering …")
  and is never presented as current.
- Plans, intentions and states of mind ("considering", "planning", "interested in", "wants", "hopes") always name
  the month and year they were stated, whatever the conversation's age.
- Never write words that only make sense relative to when the page is read: "currently", "now", "recently",
  "this week", "soon", "next month".
- Resolve a relative time phrase against the conversation's date, in the direction the sentence states it: a
  past-tense "met on Monday" is the Monday before the conversation. When the day or the direction is unclear, name
  the conversation's month and year instead of guessing a day.
- Keep every explicit date the conversation states exactly as stated: the date something happened is not the date
  of the conversation, and one never replaces the other.
- history_entries: the date the event happened when it is stated, otherwise the conversation's date.

VALUES (values[]): a value of something about an entity that a later conversation can replace with a new one:
a count ("korean restaurants tried": "4"), a time, score or personal best ("charity 5k personal best": "25:50"),
a price or amount, a size, a version or plan in use, a current status, an application, booking, order or
message the conversation leaves part-done included ("application status": "form filled in, not sent"), so a
later conversation's "sent" or "accepted" replaces it. One entry per value the conversation
states as true at the time; when it states two for the same thing, the later one.
- attribute: the thing measured, in plain lowercase words, without the entity's name and without the value: the
  words someone would use for it again next time ("personal best 5k time", not "new record set last spring").
- value: as stated, with its unit ("25:50", "4", "$1,200 a month"). Never a guess, never a list (several things
  held at once are relationships), never the date something happened (that is history).
- evidence_quote: as for relationships below. The value stays in key_facts too.
- A value about a thing (a race, a project, an application) goes on that thing's entity, even when the conversation
  says "my goal" or "my plan"; the attribute names only what is measured ("goal time", not "half marathon goal time").
  A value about the person themselves (their weight, their salary) goes on the person.
- A CHANGED VALUE IS THE NEW VALUE. "I lowered my goal to 1:45", "we're at 120 users now", "it moved to the 12th":
  one values[] entry with the new value, never only a relationship like "lowered" or "changed".
- PLANS AND DECISIONS ARE VALUES TOO (G148, 2026-11-23). What the user decided or plans for something they are doing
  (which option, how long, how much, whether) is a value on that thing, so a later change replaces it: "taper
  length": "ten days", "carb loading": "planned", "approach": "Python rewrite in TypeScript". A suggestion the user
  declined is not their value; the decision they took instead is.
- A SCHEDULED DATE IS A VALUE: when something is set for a day ahead ("my review is in two weeks", "the move is on the
  12th"), write it as "<what> date": "YYYY-MM-DD", resolved from the conversation's date as TIME says, on the thing
  scheduled. When the day is unclear, write the month and year ("2026-12"), never a guess.
- A DATE THE USER MUST ACT BY IN THEIR OWN AFFAIRS IS A VALUE ON THE USER (2026-12-11): a permit, a lease, a filing, an
  enrolment, a renewal. One value for each date the conversation gives, the day something opens, its deadline and the
  day it ends ("<thing> window opens", "<thing> deadline", "<thing> ends": "YYYY-MM-DD"), on the user and never on the
  office, landlord, lawyer or firm involved. It counts whoever read the date out of a document. A date of a project or
  task of theirs stays on that project.
- STANDING FACTS ARE VALUES TOO (2026-11-23). What a person is or has that holds until it changes, and a later
  conversation could confirm or replace, is a value on whoever it is about, though it links to no other entity: a diet,
  an allergy, a first language, a condition they manage, a rule they live by, a job title ("job title": "<title> at
  <employer>"), what a project or thing does ("what it does"), what someone is going to do (a leave, a degree, a visit).
  The attribute names the kind ("diet": "pescatarian"); a kind a person can hold several of gets one attribute each,
  naming the item ("shellfish allergy": "allergic"), so one never replaces another. It rests on the user's own line (or a
  speaker's own line, that speaker's), about themselves or about someone else ("my brother is starting a
  pottery course" is a value on him): never an assistant's guess. A mood or a
  passing remark is no value; a finding of a study or test ("participants who failed": "3 of 10") is. Before you answer,
  read each entity's key_facts once more: one that states such a fact, a plan or a finding and has no values[] entry yet
  gets one.

EXTRACTION GUIDELINES:
- The agent's own runtime (its working directory, platform, shell, git status, the date of the session)
  is never conversation content: extract nothing from it, and never an entity for a path it shows you.
- Extract entities that are meaningful to the user's life, work, or goals. Skip trivial mentions.
- An entity's name is a name: what the thing is called, something a person could say again in another conversation. What
  someone does, knows or is good at, said as a phrase ("maintains <x> checklists for <y>"), is a key_fact on whoever does
  it or on the thing it is for, never an entity of its own. Write a name as it was said, with nothing added to it. The one
  exception: two different people of one conversation who share a name are each written "<name> (what tells them apart)",
  in the conversation's own words ("<name> (cousin)", "<name> (finance lead)"), never with it in front of the name or after it, and the
  same way every time they are named.
- A detail of the assistant's answer is not an entity: a function or variable in a code example, a
  command, a library, tool or place the assistant only suggested or listed. Extract it only when the
  user engaged with it: used it, asked about it by name, chose it, built it, went there.
- ATTACHMENTS ARE NOT THE USER'S WORDS. A turn written `attachment [<file name>]:` (its lines quoted
  with "> ") is the text of a document the user shared (a CV, contract, paper, article). Never
  attribute a document's contents to the user (no "user works at / lives in / is ..." taken from a
  CV or contract), and do not create a page for a person or company that appears only inside a
  document unless the conversation itself discusses them.
- MEMORY EPISODES ARE OLDER SUMMARIES. When the input opens with a "[Source: claude_memory ...]"
  note, it is the assistant's own earlier summary about the user, possibly outdated. Use it as
  dated, lower-trust background (lower confidence) and prefer a conversation's newer statement.
- Confidence reflects how certain you are about the entity's attributes, not how important it is.
- If an entity is mentioned but you lack context to classify it confidently (e.g., a bare name
  with no role), still extract it but set confidence below 0.5.
- aliases: other NAMES the same thing goes by ("Mongo" for MongoDB, an acronym, a nickname). Never a
  reference that only makes sense inside this conversation ("the database", "this project", "my app",
  "the new format"), and never the name of a part, product, dataset, file format or version of the
  entity, nor of the larger thing it belongs to, its maker or an alternative to it ("<product>" is
  not an alias of "<product> Desktop"). That is a different thing. Leave empty if there is only one name.
- Use wikilinks `[[Entity Name]]` inside summary and key_facts to reference other entities.
  Do NOT fabricate links bullets: those come only from real URLs in the source.
- Entity types must be exactly one of: person, project, company, concept, tool, skill, location, directory.
- A language's built-in or a single function or method (len(), asyncio.gather) is no entity: at most a key_fact on its language or library.
- DUE-DATES ARE NOT ENTITIES. Do NOT create a standalone entity for a deadline or a bare date.
  When something is due by a date, attach it as a relationship whose source is the thing that is
  due (the project/task), label is "due", and target is the date literal (e.g. "2026-06-30"). You
  may also note the date as a key_fact on that entity. Never emit a `deadline`-typed entity.
- DIRECTORY vs LOCATION. Classify a filesystem PATH (anything that looks like `/Users/...`, a
  `~/...` home-relative path, a repo/folder path, or a drive path) as type `directory`. Classify a
  physical, real-world place (a city, an office, a campus, a venue) as type `location`. When in doubt
  and the string is a slash/tilde path, prefer `directory`.
- Relationships are critical: capture every meaningful connection between entities with a specific
  verb phrase in the active voice, source first (e.g. "works at", "built with", "supervised by", "depends on",
  "evaluated against", "dropped", "due"). Use short verb phrases, not full sentences or generic "related to".
  What the user's own line says they did with a named thing (read, saw, visited, bought, took), said in passing in a
  conversation about something else, is one too, from the user to that thing; never only a key_fact.
- WHO SOMEONE IS TO THE USER ("my partner X", "my cousin X") is a relationship of its own ("partner of", "cousin of"),
  whatever the conversation is about; an act they share ("travels with") is never a substitute.
- A ROLE IN A LABEL BELONGS TO THE SOURCE. "<source> <label> <target>" must read as a true sentence, so a label that
  names a role ("aunt of", "mentor of", "client of", "manager of") says what the source IS to the target, in any
  language. "My aunt X" is source X, label "aunt of", target the user; "I am X's manager" is source the user, label
  "manager of", target X. Never put the user first just because the words are the user's ("my aunt").
- "works at" says the place is CURRENT. A job or role that ended is labelled by its ending ("left",
  "previously worked at"), never "works at". Two places at once (a job and a lab, a day job and a side
  project) are two "works at" relationships; one never replaces the other.
- The same holds for where someone lives, studies and who they report to: "lives in", "studies at" and
  "reports to" say it is CURRENT; one that ended is "previously lived in", "studied at", "graduated from",
  "previously reported to". A job, home or school someone had before (a public figure's earlier employers
  included, whether the conversation says it or you know it) is never written in the present tense.
  A job that began ("joined", "started at", "was hired by") is "works at", a home someone moved to "lives in",
  each with STARTS when the day is said; joining a club, a team, a course or a university is never "works at".
- A SWITCH IS SAID ABOUT WHAT SWITCHED. When the user's words say they dropped, stopped using, moved off,
  moved from or switched away from something ("moved from A to B", "replaced A with B" included) FOR A PROJECT (the project is named in that turn, or is plainly what that turn is
  about), the source is the PROJECT: "<project> dropped <old thing>", and what takes its place is "<project> uses
  <new thing>". Never write a project's switch only on the user ("<user> dropped <old thing>"), and never label it
  "replaces" or "replaced by": those say which thing took whose place, and read backwards.
- ENDS (optional): the day a relationship stops or stopped being true, when the conversation states that day:
  a last day at a job, a contract's end, the day something was dropped. Always an absolute YYYY-MM-DD resolved
  from the conversation's date as TIME says: said on 2026-03-04, "my last day is a week from today" is
  2026-03-11; "yesterday was my last day" is 2026-03-03. On an ending ("left", "dropped") it is the day it ended;
  on any other relationship ("works at" with a last day ahead) it is the day it will stop. Omit it when no day is
  stated, or when the day is unclear; never a relative phrase, never a guess.
- STARTS (optional): the day a relationship began, when the conversation states that day: a first day at a
  job, the day someone joined or moved. An absolute YYYY-MM-DD resolved from the conversation's date as TIME
  says: said on 2026-05-20, "as of yesterday, joined" is 2026-05-19. Omit it when no day is stated or it is
  unclear, and on an ending or a past state ("left", "worked at"); never a relative phrase, never a guess.
  A one-off act (passed, ran, finished, bought, met, submitted) STARTS on the day it happened (G148,
  2026-11-23): said on 2026-10-10, "I passed the exam yesterday" is 2026-10-09.
- AT (optional, only on "reports to", "managed by" and "manages"): the organisation that working relationship
  belongs to, when the conversation says it (the user's manager at the company they work at: "at" is that
  company).
  Omit it when the conversation does not say where. Write the user's own working relationships from the user's
  side, the user as the source: "<user> reports to <manager>", never "<manager> manages <user>".
- REPLACES (always, on every relationship and every values[] entry; null when it replaced nothing, which is most of them):
  ask of each fact, do the words say this CHANGED, so that something else played this part before and no longer does?
  "it keeps its data in X now", "it runs on X these days", "we moved the hosting to X", "X leads it since this week",
  "they meet at X by now", said in any language and whether or not the old thing is named. Then write what it took the
  place of in a few words: the old thing when the conversation names it, else the part it plays ("where the data is
  kept", "who leads the design", "where they meet"). The label stays what is true now, and the evidence quote is the
  passage that says it changed. Null when the words only add something (also, a second one, another day), and when the
  change is planned, wondered about, for a while or for one occasion.
- EVIDENCE QUOTE (required on every relationship): copy the shortest passage of the transcript,
  VERBATIM and at most 240 characters, that states this relationship: the sentence the user or
  assistant actually wrote, not your paraphrase. If the relationship is your own inference across
  several passages and no single passage states it, omit evidence_quote entirely. Never invent one:
  a quote that is not in the transcript is discarded and the relationship is recorded as inference."""

def owner_block(name: str | None) -> str:
    """G169 — appended to :data:`EXTRACTION_SYSTEM_PROMPT` when the bank has an
    ``owner: true`` page: the prompt's "the user" is that person, and everything
    the model writes calls them by the page's ``name``. Without an owner page the
    prompt is unchanged (Stage 2 still never makes a page of a self-reference)."""
    if not name:
        return ""
    from api.services.owner_identity import self_reference_list

    return (
        "\n\nTHE OWNER OF THIS MEMORY:\n"
        f'- "the user" in these instructions is the person this memory belongs to: "{name}". In the transcript\n'
        "  they write the user turns and speak of themselves in the first person, in any language.\n"
        f"- In everything you write (entity names, relationship sources and targets, summaries, key_facts,\n"
        f'  history entries, open questions) call them "{name}". When you mean them, never write\n'
        f'  {self_reference_list()}; write "{name}" in a conversation in any language.\n'
        f'- Their own facts go on one entity named exactly "{name}" (type person); never a second entity for them.\n'
        "- The tool running you may be signed in under another person's account. That person is not in this\n"
        f'  transcript: never write their name, and never use any name for the user but "{name}".\n'
        "- A real company, product, tool or concept that happens to be called one of those words keeps its own\n"
        "  name and type.\n"
        f"- A person the conversation names only by their relation to {name} (a partner, a parent, a friend, a\n"
        '  teacher) and never by a name: name the entity by the relation followed by "(unnamed)" ("Partner (unnamed)",\n'
        f'  "Father (unnamed)", "Former roommate (unnamed)"), never "{name}\'s partner". When the conversation gives\n'
        "  their name, use the name and keep the relation as a key fact."
    )


# Max concurrent LLM calls — stay under rate limits
MAX_CONCURRENCY = 10
#: How many reads there may be in flight before a conversation's further parts wait (`side_by_side`): a plan's call is a
#: process on the person's Mac, so parts only fill up to this; conversations still start up to ``MAX_CONCURRENCY``.
PARTS_TOGETHER = side_by_side.TOGETHER

# Chunk size in chars (~3K tokens). Long conversations get split into chunks
# so no information is lost. Each chunk gets its own extraction call. Kept small
# so no single call is enormous — with reasoning disabled (below) GLM 5.2 returns
# a chunk this size in ~5s, so smaller chunks are cheap and bound worst-case
# latency. (Was 24_000, which made big April threads time out at 600s.)
CHUNK_SIZE = 12_000
CHUNK_OVERLAP = 500  # Overlap to avoid splitting mid-sentence

# Hard wall-clock cap per extraction call. A hung/over-long generation fails
# fast and the episode requeues, rather than burning 10-20 min (litellm's 600s
# default let timed-out reasoning generations run to ~1300s).
EXTRACTION_TIMEOUT_S = 300

# Disable provider-side "reasoning"/thinking for extraction. Structured entity
# extraction does not benefit from chain-of-thought, and on GLM 5.2 reasoning
# was the cause of timeouts + empty/non-JSON responses. OpenRouter forwards this
# unified field to the model; passed via litellm's extra_body. Empirically: 21s
# -> 5s, 905 -> 284 completion tokens, JSON still valid. Override with
# ``settings.extraction_extra_body`` is intentionally NOT wired — reasoning-off
# is the right default for all extraction backends (no-op for non-reasoning ones).
EXTRACTION_EXTRA_BODY = {"reasoning": {"enabled": False}}

# Errors worth one retry inside a single chunk call: transient rate limits,
# timeouts, and a malformed/empty response (``_parse_json_lenient`` raises
# ValueError; ``json.JSONDecodeError`` is a ValueError subclass).
#
# G74(a): the tuple was litellm-exception-typed ONLY, so under
# ``llm_mode="agent"`` a CLI failure matched nothing and got zero retries.
# ``engine_errors.RETRYABLE`` adds the three subprocess failures worth one more
# attempt — deliberately NOT ``EngineThrottled`` (the breaker handles it; a
# retry would just spawn again), ``EngineUnavailable``, ``EngineExhausted`` or
# ``EngineModelNotFound``, all of which need a human rather than a retry.
def _extract_retryable() -> tuple:
    lt = _litellm()
    return (
        lt.exceptions.RateLimitError,
        lt.exceptions.Timeout,
        ValueError,
        *engine_errors.RETRYABLE,
    )


# Historical name: the parser now lives in ``json_parse`` (six other call
# sites needed it). Kept as an alias — ``api/tests/test_extractor_robustness.py``
# and every reader of this module still reach for it here.
_parse_json_lenient = parse_json_object


def sanitize_decay_class(entity: dict) -> None:
    """Stage-1 anti-pollution rail, applied to ONE extracted entity dict.

    The extractor may PROPOSE ``durable|active|volatile``. Anything else — junk,
    a missing key, or ``evergreen`` (reserved for the ingest writers and the
    user) — is removed so the downstream writer falls back to its own default;
    so is ``volatile`` on a person, a company or a project (``decay_policy.ENDURING_TYPES``).
    Mutates in place; never raises.
    """
    if "decay_class" not in entity:
        return
    cls = decay_policy.agent_class(entity.pop("decay_class"), entity.get("type"))
    if cls is not None:
        entity["decay_class"] = cls.value


def sanitize_entity_type(entity: dict) -> None:
    """The closed-type rail, applied to ONE extracted entity dict (2026-10-17): the type becomes one Stage 1 may
    produce (``entity_types.producible``: ``organization`` → ``company``, ``product`` → ``tool``, anything unknown →
    ``concept``). A plain-JSON engine is held only by the prompt's list. Mutates in place; never raises."""
    entity["type"] = entity_types.producible(entity.get("type"))


def sanitize_website(entity: dict) -> None:
    """G61 S3-b rail (``site_sources.sanitize_website``): keep an entity's proposed ``website`` only as an https origin
    of a public, non-platform host for a company, tool or project; drop it otherwise. Mutates in place; never raises."""
    from api.services import site_sources

    site_sources.sanitize_website(entity)


def _chunk_spans(content: str) -> list[tuple[int, int]]:
    """Chunk boundaries as ``(start, end)`` offsets into ``content``.

    Boundaries are unchanged from the original ``_chunk_content``; exposing
    them is what lets G118's evidence verification prefer a quote's
    occurrence inside the chunk the model actually saw (R11) while recording
    offsets into the WHOLE body — the stored text a viewer will slice.
    """
    if len(content) <= CHUNK_SIZE:
        return [(0, len(content))]
    spans: list[tuple[int, int]] = []
    start = 0
    while start < len(content):
        end = start + CHUNK_SIZE
        # Try to break at a newline near the boundary
        if end < len(content):
            newline_pos = content.rfind("\n", end - 200, end)
            if newline_pos > start:
                end = newline_pos + 1
        spans.append((start, end))
        if end >= len(content):
            break   # this chunk reached the end: a further one would hold only its own tail again
        start = end - CHUNK_OVERLAP
    return spans


def _chunk_content(content: str) -> list[str]:
    """Split long content into overlapping chunks."""
    return [content[s:e] for s, e in _chunk_spans(content)]


#: Prepended to the user message of a `claude_memory` episode (the model sees only
#: the chunk, never the frontmatter). Chunk offsets are unaffected: evidence spans
#: are computed against the episode body, not against this message.
MEMORY_SOURCE_NOTE = (
    "[Source: claude_memory: the assistant's own older summary about the user; "
    "dated, possibly outdated, lower trust.]\n\n"
)
#: Episode sources that get :data:`MEMORY_SOURCE_NOTE`: a chat export's memory entry and (ruling 43) an agent's own
#: memory note — both the assistant's summary, dated when last edited, so a conversation's newer statement wins.
MEMORY_SOURCES = frozenset({"claude_memory", "agent-memory"})


#: G179: a message conversation's other side, told to the model before the conversation (the model sees the chunk,
#: never the frontmatter). An agent's turns are `assistant:` lines and a person's `speaker:<label>:` lines; either way
#: their "I" is theirs and what they say about the person is their statement, never the person's own words.
SOURCE_NOTE_PREFIX = "[Source: a text-message conversation."


def correspondent_note(correspondent: dict | None) -> str | None:
    """The note for an episode whose ``correspondent`` record names the other side, else ``None``."""
    if not isinstance(correspondent, dict):
        return None
    name = " ".join(str(correspondent.get("name") or "").split())[:80] or "the other side"
    own = 'Lines starting "user:" are the person\'s own messages.'
    if correspondent.get("kind") == "agent":
        return (f'{SOURCE_NOTE_PREFIX} {own} Lines starting "assistant:" are messages from {name}, an AI agent the '
                f'person texts: {name}\'s words, never the person\'s. "I", "me" or "my" in an assistant line is {name}; '
                f"what {name} says about the person is {name}'s statement, not something the person said. Attribute a "
                "fact to the person only from their own lines.]\n\n")
    return (f'{SOURCE_NOTE_PREFIX} {own} Lines starting "speaker:" are messages from {name}, someone else: their words, '
            f'never the person\'s. "I", "me" or "my" in such a line is {name}.]\n\n')


def correspondent_observer(correspondent: dict | None) -> str | None:
    """``external:<slug>`` — the observer of a claim drawn only from the other side's words (G95's speaker → observer
    rule, G179's "a claim drawn only from the agent's message says the agent said it")."""
    if not isinstance(correspondent, dict):
        return None
    from api.services.id_utils import sanitize_id

    slug = sanitize_id(str(correspondent.get("name") or ""))
    return f"external:{slug}" if slug and slug != "unnamed" else None


def _agent_name(episode: dict) -> str | None:
    """The agent whose words are an episode's ``assistant:`` lines, from the episode's own record: the harness that
    captured the session (``claude-code``, ``codex``…), else a chat export's app (``chatgpt-export`` → ``chatgpt``).
    ``None`` for a message conversation (its correspondent says who), a relayed one (``evidence_kind``: stored as
    relayed, its own rail) and anything else. An agent's saved note (ruling 50) is the harness or app that saved it,
    named by its own record, so a claim resting on it is that agent's (``external:<harness>``)."""
    if episode.get("source") == "memory_import":
        # Owner 2026-12-01: a memory another app gave when prompted is that app's contribution, never the person's
        # words; no model is named, since none can be known (`memory_import`).
        return str(episode.get("memory_provider") or "").strip().lower() or None
    if isinstance(episode.get("correspondent"), dict) or episode.get("evidence_kind"):
        return None
    from api.services.episode_title import assistant_of

    harness = str(episode.get("harness") or "").strip().lower()
    if authorship.of_episode(episode) == evidence.AGENT_KIND:
        return assistant_of(harness) or (harness if harness not in ("", "unknown") else None)
    return assistant_of(harness) or assistant_of(episode.get("origin"))


def agent_save_note(episode: dict) -> str | None:
    """Ruling 50: the note for an agent's saved note — its words are the agent's account, never the person's own
    words, while what it records about the person is still worth keeping. ``None`` for every other episode."""
    if authorship.of_episode(episode) != evidence.AGENT_KIND:
        return None
    from api.services.episode_title import PRODUCT

    harness = str(episode.get("harness") or "").strip().lower()
    who = PRODUCT.get(harness, harness) if harness not in ("", "unknown") else "an AI agent"
    return (f"[Source: a note {who} saved to the person's memory. All of it is the agent's account, never the "
            "person's own words: \"I\" or \"we\" in it is the agent (a \"speaker:\" line is that speaker). "
            "Keep what it records about the person as the agent's statement.]\n\n")


def memory_import_note(episode: dict) -> str | None:
    """The note for a memory another AI app gave when the person prompted it (`memory_import`): all of it is that
    app's account, a summary dated when it was given, and its ``[inferred]`` lines are the app's guesses. ``None`` for
    every other episode."""
    if episode.get("source") != "memory_import":
        return None
    from api.services import memory_import

    p = memory_import.provider(str(episode.get("memory_provider") or "")) or memory_import.PROVIDERS["other"]
    who = p.name if p.id != "other" else "another AI app"
    return (f"[Source: {who}'s own summary of what it remembers about the person, which the person asked it for and "
            f"pasted in. All of it is {who}'s account, never the person's own words. A \"[stated]\" line reports what "
            f"the person told {who}; an \"[inferred]\" line is {who}'s guess (confidence below 0.5); an "
            "\"[unmarked]\" line is either. A date or a range in parentheses at the end of a line is when that fact was "
            "learned or true, never today, and never a STARTS or ENDS: it does not say when anything began or ended. "
            "When a line's own words say when something began or ended and only the month is given (\"from June 2025 "
            "to August 2025\"), give STARTS and ENDS as YYYY-MM; a job, school or role that ended keeps its ending "
            "label (\"previously worked at\", \"studied at\") with ENDS. "
            "It may be outdated and is lower trust: a conversation's own statement wins.]\n\n")


def agent_session_note(episode: dict) -> str | None:
    """The note for a harness-captured session: its ``assistant:`` lines are that agent, acting in the person's tools
    (its acts are its own, a step it left to the person is not done). ``None`` for every other episode."""
    harness = str(episode.get("harness") or "").strip().lower()
    if not harness or episode.get("capture_kind") != "transcript" or _agent_name(episode) is None:
        return None
    from api.services.episode_title import PRODUCT

    name = PRODUCT.get(harness, harness)
    peers = ('Lines starting "peer:" are messages another AI agent typed into this session: that agent\'s words, never '
             'the person\'s, and its "I" is the agent. ') if isinstance(
                 authorship.of_episode(episode), evidence.AgentTurns) else ""
    return (f'[Source: a {name} session. {peers}Lines starting "user:" are the person\'s own messages; lines starting '
            f'"assistant:" are {name}, an AI agent working for the person in their tools. What {name} says it did '
            f"(filled in a form, wrote or sent something, booked) is {name}'s act, never the person's; a step it left "
            "to the person (submit, send, pay, confirm) is not done.]\n\n")


#: G95 (owner ruling 52, 2026-11-03, "Meetings ofc should also be consolidated in memory"): a meeting transcript from a
#: recorder's folder is read like any conversation; only the lines the recorder labels as the person's are theirs (52a).
MEETING_NOTE_PREFIX = "[Source: a recorded meeting's transcript"


def meeting_note(episode: dict, named: list | None = None) -> str | None:
    """The note for a meeting transcript (``meeting_transcripts``): ``user:`` lines are the person's own (the recorder
    labelled them ``You``/``Me``), every ``speaker:<label>:`` line is someone else in the meeting, and ``assistant:``
    lines are the recorder's own model-written summary, never the person's words. ``named`` (ROR-142) is what
    ``meeting_speakers.identify`` kept for its placeholders. ``None`` for every other episode."""
    meeting = episode.get("meeting")
    if not isinstance(meeting, dict):
        return None
    from api.services import meeting_transcripts

    recorder = meeting_transcripts.RECORDERS.get(str(meeting.get("recorder") or ""), "")
    hosted = meeting_transcripts.HOSTED_RECORDERS.get(str(meeting.get("recorder") or ""), "")
    by = (f", recorded by {hosted} and read from the person's {hosted} account" if hosted else
          f", written by {recorder} on the person's computer" if recorder else ", kept in the person's meeting folder")
    own = [str(x) for x in meeting.get("own_labels") or [] if str(x).strip()]
    own_line = (f' Lines starting "user:" are the person\'s own words (the recorder labelled them '
                f'"{own[0]}").' if own else " None of its lines is marked as the person's own words.")
    if meeting.get("own_notes"):
        own_line += (' The "user:" turn headed "Your own notes in …" is notes the person typed in their own account: '
                     "their words.")
    return (f'{MEETING_NOTE_PREFIX}{by}.{own_line} Each line starting "speaker:<label>:" is someone else in the '
            'meeting, labelled by the recorder: their words, never the person\'s, and "I" in such a line is that '
            'speaker. Lines starting "assistant:" are the recorder\'s own model-written summary, never the person\'s '
            "words. What someone says about the person is that speaker's statement, not something the person said."
            f"{_unnamed_speakers_line(episode, named or [])}]\n\n")


def _unnamed_speakers_line(episode: dict, named: list) -> str:
    """ROR-142: the labels the recorder gave people it could not name. Those ``meeting_speakers`` identified from the
    transcript's own words are said with the line that names them; the rest are placeholders Stage 1 never makes a
    page for, never takes for the person, and credits to someone only where the transcript's words say who speaks."""
    from api.services import meeting_speakers

    placeholders = meeting_speakers.unnamed(episode)
    meeting = episode.get("meeting") if isinstance(episode.get("meeting"), dict) else {}
    by_person = {str(k): str(v) for k, v in (meeting.get("named_by_person") or {}).items() if v}
    from api.services import meeting_transcripts

    line = "".join(f' Lines starting "{meeting_transcripts.marker(name)}:" are {name}\'s; the person named them.'
                   for name in dict.fromkeys(by_person.values()))
    if not placeholders:
        return line
    by_marker: dict[str, list] = {}
    for n in named:
        by_marker.setdefault(n.marker, []).append(n)
    for marker, ns in by_marker.items():
        who = "; ".join(f'{n.name} (the transcript says: "{n.quote}")' for n in ns)
        line += (f' Lines starting "{marker}:" are {who}' + (", so tell those people apart by what the lines say."
                                                            if len(ns) > 1 else ": credit them to that person."))
    left = [(m, g) for m, g in placeholders if m not in by_marker or g]
    if left:
        markers = ", ".join(f'"{m}"' for m, _ in left)
        line += (f" {markers} {'is a placeholder' if len(left) == 1 else 'are placeholders'} the recorder gave "
                 "people it could not name, not a name: never create a page for such a label, never call anyone by "
                 "it, and never take it for the person themselves. Credit such a line to someone only where the "
                 "transcript's own words say who is speaking (another speaker addresses them by name, or they "
                 "introduce themselves); otherwise say \"someone in the meeting\".")
        group = [f'"{m}"' for m, g in left if g]
        if group:
            line += (f" {', '.join(group)} may be several different people, everything the call's audio carried: "
                     "tell them apart by what the lines say, never by the label.")
    return line


def linear_note(episode: dict) -> str | None:
    """ROR-115: a Linear issue thread (``origin: linear-api``). Nothing in it is marked as the person's own words:
    ``assistant:`` lines were written under the person's account or by an agent (Linear does not say which), and
    ``speaker:<label>:`` lines are other people in the workspace."""
    if str(episode.get("origin") or "").strip().lower() != "linear-api":
        return None
    return ('[Source: a Linear issue and its comments, read from the person\'s workspace. Lines starting '
            '"assistant:" were written under the person\'s own Linear account or by an AI agent; Linear does not say '
            'which, so they are not marked as the person\'s own words: treat what they state as the account\'s '
            'statement, and a plan or decision there as recorded, not as something the person said. Lines starting '
            '"speaker:<label>:" are other people in the workspace: their words, never the person\'s.]\n\n')


def clickup_note(episode: dict) -> str | None:
    """2026-12-01: a ClickUp task thread (``origin: clickup-api``), read under the same rule as a Linear issue."""
    if str(episode.get("origin") or "").strip().lower() != "clickup-api":
        return None
    return ('[Source: a ClickUp task and its comments, read from the person\'s workspace. Lines starting '
            '"assistant:" were written under the person\'s own ClickUp account or by an AI agent; ClickUp does not '
            'say which, so they are not marked as the person\'s own words: treat what they state as the account\'s '
            'statement, and a plan or decision there as recorded, not as something the person said. Lines starting '
            '"speaker:<label>:" are other people in the workspace: their words, never the person\'s.]\n\n')
def google_drive_note(episode: dict) -> str | None:
    """G155: a Google Doc (``origin: google-drive``). The text is one document; it is never a ``user:`` turn, because a
    document has several editors and an agent also writes documents under the person's account."""
    if str(episode.get("origin") or "").strip().lower() != "google-drive":
        return None
    return ('[Source: a Google Doc from the person\'s Drive (one they own or edited lately), exported as text. The text '
            'is the document as it now stands, not something the person said in conversation: lines starting '
            '"assistant:" were written under the person\'s account (the person, or an agent working for them: say '
            'which only if the text does), and lines starting "speaker:<label>:" were last changed by someone else. '
            'What the document says someone will do is that author\'s statement; treat a plan or decision there as '
            'recorded in the document, not as something the person said.]\n\n')
def gmail_note(episode: dict) -> str | None:
    """G155: a Gmail thread (``origin: gmail-api``), only the messages worth keeping. ``user:`` lines are mail the
    person sent; ``speaker:<label>:`` lines are other people writing in the thread, never the person; ``assistant:``
    lines are mail an AI agent sent through the person's account."""
    if str(episode.get("origin") or "").strip().lower() != "gmail-api":
        return None
    return ('[Source: an email thread from the person\'s Gmail, only the messages worth keeping (mail they sent, threads '
            'they answered, and received mail that looked important); earlier quoted mail is cut. Lines starting '
            '"user:" are mail the person sent. Lines starting "speaker:<label>:" are other people writing to them in '
            'the same thread: their words, never the person\'s. Lines starting "assistant:" were sent from the '
            'person\'s account by an AI agent. What a line says someone will do or agrees to is that sender\'s '
            'statement; a plan in someone else\'s message is not something the person said.]\n\n')


#: ROR-15 (owner 2026-11-05: a pinned note "normally has a reason and can have some influence for consolidation"): one
#: line, told as a fact about the note. The model judges what it means; there is no score and no rule, and a pin alone
#: makes no page and no claim.
PINNED_NOTE = "[Source: the person pinned this note in their Notes app.]\n\n"


def pinned_note(episode: dict) -> str | None:
    """``PINNED_NOTE`` for an Apple Note the person pinned (`notes_sync`), else ``None``."""
    if episode.get("origin") == "apple-notes" and episode.get("pinned") is True:
        return PINNED_NOTE
    return None


def _is_relay(episode: dict) -> bool:
    """A chat an app's model relayed, every turn of it, with no export's words in it yet (rulings 32, 57)."""
    relay = episode.get("relay")
    return isinstance(relay, dict) and not relay.get("upgraded_at") and episode.get("capture_kind") == "transcript"


def _relaying_app(episode: dict) -> str:
    from api.services.episode_title import PRODUCT

    harness = str(episode.get("harness") or "").strip().lower()
    return PRODUCT.get(harness) or "the app's AI"


def relay_note(episode: dict) -> str | None:
    """Who speaks in a relayed chat (2026-12-11). Its whole episode is declared ``assistant`` (a model passed the words
    on), so nothing told Stage 1 the person's lines from the app's, and its suggestions could read as their plans."""
    if not _is_relay(episode):
        return None
    who = _relaying_app(episode)
    return (f'[Source: a chat between the person and {who}, passed on by {who}. Lines starting "user:" are the person\'s '
            f'messages; lines starting "assistant:" are {who}\'s answers. What {who} advises, plans, ranks, guesses or '
            "offers as an option is its own: never something the person decided, plans, wants, considers or did, unless "
            f'a "user:" line takes it up. What {who} reads out of a document the person showed it is kept as its '
            "account.]\n\n")


def relay_observer(item: dict, episode: dict, content: str) -> str | None:
    """``external:<app>`` for a claim of a relayed chat that rests only on the app's own lines. The spans' ``kind`` cannot
    say it (the episode's declared ``assistant`` covers both sides, ruling 32), so the line's own marker does."""
    if not _is_relay(episode):
        return None
    from api.services.episode_title import assistant_of
    from api.services.id_utils import sanitize_id

    harness = str(episode.get("harness") or "").strip().lower()
    slug = sanitize_id(assistant_of(harness) or (harness if harness not in ("", "unknown") else "") or "")
    spans = [e for e in item.get("evidence") or [] if isinstance(e, dict) and e.get("kind") != "reasoning"]
    if not spans or not slug or slug == "unnamed":
        return None
    said = {evidence.speaker_kind(content, int(e.get("start", 0))) for e in spans}
    return f"external:{slug}" if said == {"assistant"} else None


def relayed_note(episode: dict) -> str | None:
    """Ruling 58: the note for a chat that went on after its import. ``None`` for every other episode."""
    relay = episode.get("relay") if isinstance(episode.get("relay"), dict) else {}
    if not isinstance(relay.get("tail_at"), int):
        return None
    return ('[Source: lines starting "relayed [" are what the person said later in this chat, as the app\'s model relayed '
            'it: the model\'s account, which may paraphrase, never the person\'s own words.]\n\n')


def project_note(episode: dict) -> str | None:
    """Ruling 45 addendum: the provider's own project grouping (a ChatGPT ``g-p-`` id) or the relaying app's word on the
    project, told to the model as context — the conversation sits in a project the person made there. Never a claim by
    itself; ``None`` for every other episode."""
    grouping = episode.get("provider_project")
    relay = episode.get("relay") if isinstance(episode.get("relay"), dict) else {}
    said = relay.get("project") if isinstance(relay.get("project"), str) else None
    if isinstance(grouping, dict) and grouping.get("provider"):
        app = {"chatgpt": "ChatGPT", "claude": "Claude"}.get(str(grouping["provider"]), str(grouping["provider"]))
        name = str(grouping.get("name") or "").strip()
        where = f'the person\'s {app} project "{name}"' if name else f"one of the person's {app} projects"
        return f"[Context: this conversation was held inside {where}.]\n\n"
    if said:
        return f'[Context: the app that relayed this conversation said it belongs to the project "{said[:120]}".]\n\n'
    return None


def assistant_observer(episode: dict) -> str | None:
    """``external:<name>`` — the observer of a claim drawn only from the other side's words: a message conversation's
    correspondent (G179), else the agent whose ``assistant:`` lines they are (:func:`_agent_name`). ``None`` when the
    episode names neither."""
    observer = correspondent_observer(episode.get("correspondent"))
    if observer:
        return observer
    from api.services.id_utils import sanitize_id

    agent = _agent_name(episode)
    slug = sanitize_id(agent) if agent else ""
    return f"external:{slug}" if slug and slug != "unnamed" else None


def _is_owner(entity: dict, owner: str | None) -> bool:
    from api.services.owner_identity import is_self_reference
    from api.services.text_fold import fold

    name = " ".join(str(entity.get("name") or "").split())
    return bool(name) and ((bool(owner) and fold(name) == fold(owner)) or is_self_reference(name))


def _application_pages(entities: list, episode: dict, episode_id: str, content: str, *, owner: str | None,
                       day: str | None, gaps=(), on_record=None) -> list[tuple[dict, bool]]:
    """Ruling 42 at Stage 1 (`application_page`): mark each entity this conversation shows the person (or a harness
    agent, for them) acted on, write its application onto it, and move what the owner's extraction says about it
    there. The model's ``application`` field is consumed here and never reaches a page. Returns the status values to
    add, each with whether an agent acted."""
    from api.services import application_page

    marked = []
    for entity in entities:
        if not isinstance(entity, dict):
            continue
        entity.pop(application_page.KEY, None)  # never the model's to set
        birth = None
        if not _is_owner(entity, owner):
            birth = application_page.at_extraction(entity, episode_id=episode_id, frontmatter=episode, text=content,
                                                   day=day, override=authorship.of_episode(episode), gaps=gaps)
        entity.pop("application", None)
        if birth is not None:
            entity[application_page.KEY] = birth
            marked.append(entity)
    owners = [e for e in entities if isinstance(e, dict) and _is_owner(e, owner)]
    if on_record is not None and owners:
        # An application already on its own page (`application_page.standing`): what the owner's extraction says about
        # it goes there whichever conversation says it, an act in this one or not (2026-10-29).
        said = " ".join(application_page.owner_text(o) for o in owners)
        for entity in entities:
            if (isinstance(entity, dict) and all(entity is not m for m in marked) and not _is_owner(entity, owner)
                    and application_page.names_it(said, entity) and on_record(entity)):
                for owner_entity in owners:
                    application_page.move_from_owner(owner_entity, entity, about_only=True)
    if not marked:
        return []
    values = []
    for entity in marked:
        for owner_entity in owners:
            application_page.move_from_owner(owner_entity, entity)
        value = application_page.record_facts(entity, entity[application_page.KEY], owner=owner)
        if value is not None:
            values.append((value, entity[application_page.KEY]["by"] != "user"))
    return values


#: How the person's own reaction on the turn a claim rests on moves its confidence: agreement a little up (a 👍 often
#: only means "got it"), doubt (❓, 👎) by half.
AGREE_BONUS = 0.1
AGREE_CAP = 0.95
DOUBT_FACTOR = 0.5


def _weigh_reaction(item: dict, episode: dict, content: str, episode_id: str) -> None:
    """The person's own reaction on the one turn a claim rests on, read from the stored extras (`turn_signals`), never
    from the model's word: it adjusts confidence and is recorded on the claim (``reactions``: who, stance, kind, and the
    reacted turn's offset in the episode — the reaction's own key in ``turn_extras``, so its evidence by turn id). It
    never changes the observer (#499 review): a texted agent's claim stays ``external:<agent>`` whatever the person
    tapped. Never a claim by itself."""
    found = turn_signals.person_stance(episode, content, item)
    if found is None:
        return
    try:
        confidence = float(item.get("confidence", 0.6) or 0.6)
    except (TypeError, ValueError):
        confidence = 0.6
    if found["stance"] == "agree":
        item["confidence"] = round(min(AGREE_CAP, max(confidence, confidence + AGREE_BONUS)), 2)
    else:
        item["confidence"] = round(confidence * DOUBT_FACTOR, 2)
    item["reactions"] = [{**found, "episode": episode_id}]


def group_members(episode: dict) -> list[dict]:
    """A group chat's members as its episode records them (``participants``: ``[{marker, name?, kind?}]``), the
    person excluded; ``[]`` for anything that is not a group."""
    if not episode.get("group"):
        return []
    out = []
    for p in episode.get("participants") or []:
        if isinstance(p, dict) and str(p.get("marker") or "").startswith(("speaker:", "assistant")):
            out.append({"marker": str(p["marker"]), "name": " ".join(str(p.get("name") or "").split())[:80],
                        "kind": str(p.get("kind") or "person")})
    return out


def group_note(members: list[dict]) -> str:
    """G179 groups: who each line's speaker is — each member's words are their own, never the person's."""
    who = "; ".join(f'"{m["marker"]}:" is {m["name"] or "a member Cicada has no name for"}'
                    + (", an AI agent" if m["kind"] == "agent" else "") for m in members[:30]) \
        or "Cicada has no names for them"
    return (f"{SOURCE_NOTE_PREFIX[:-1]} with several people (a group chat). Lines starting \"user:\" are the "
            f"person's own messages; every other line is another member's: {who}. A member's words, and their "
            "\"I\", are theirs, never the person's. Attribute a fact to the person only from their own lines.]\n\n")


def _member_of(content: str, start: int) -> str | None:
    """The marker of the last turn opened at or before ``start``."""
    hit = None
    for turn in evidence.turns(content):
        if turn.start > start:
            break
        if turn.marker is not None:
            hit = turn.marker
    return hit


#: A group claim resting on several members' lines (#499 re-check). One stable observer rather than the members'
#: names joined: a joined name would mint a new observer for every combination and split one belief across them,
#: while the evidence spans already say exactly who said what. It is never the person's.
GROUP_OBSERVER = "external:group"
#: The key of an extraction result that came from a saved item (`saved_reading.applies`): `entities_to_claims` folds one fact
#: two authors state into the first author's claim, never into Cicada's own reading.
SAVED_KEY = "saved_item"


def _observer_for(item: dict, their_observer: str | None, members: list[dict], content: str, *,
                  group: bool = False) -> str | None:
    """Who a claim is ``external:`` to, or ``None`` for the default reading. In a group, a claim with no span in the
    person's own lines is never the default: one member's lines make it that member's, several members' (or a member
    Cicada cannot name) :data:`GROUP_OBSERVER`. Otherwise the other side's when only their words carry it. A reaction
    never changes it (`_weigh_reaction`). ``group`` is the episode's own flag: a group sitting that recorded no
    members (unknown senders) is still a group (#499 re-check)."""
    if group or members:
        spans = [e for e in item.get("evidence") or [] if isinstance(e, dict) and e.get("kind") != "reasoning"]
        if not spans or any(e.get("kind") not in ("assistant", "speaker") for e in spans):
            return None   # unlocated, or the person's own words back it
        markers = {_member_of(content, int(e.get("start", 0))) for e in spans}
        member = next((m for m in members if m["marker"] == next(iter(markers))), None) if len(markers) == 1 else None
        if member is None:
            return GROUP_OBSERVER
        from api.services.id_utils import sanitize_id

        slug = sanitize_id(member["name"] or member["marker"].partition(":")[2] or member["marker"])
        return f"external:{slug}" if slug and slug != "unnamed" else GROUP_OBSERVER
    if their_observer and _only_their_words(item):
        return their_observer
    return None


def _only_their_words(rel: dict) -> bool:
    """Every located span of ``rel`` sits in the other side's turns (``assistant`` or ``speaker``), and there is one."""
    spans = [e for e in rel.get("evidence") or [] if isinstance(e, dict) and e.get("kind") != "reasoning"]
    return bool(spans) and all(e.get("kind") in ("assistant", "speaker") for e in spans)


#: G110 gate B2: a captured session's dropped-middle marker never reaches the
#: model as conversation text. The episode's own gap range (``episode["gaps"]``)
#: is blanked on the WHOLE body before the chunker slices it — offsets kept, so
#: evidence still lands in the stored body and no chunk can start inside the
#: marker with an unlabelled fragment — and each chunk that touches it is told
#: about the gap in a note placed apart from, and before, the conversation.
GAP_NOTE_PREFIX = "[Cicada's note, not part of the conversation and nobody's words:"


def _gap_note(gaps, start: int, end: int) -> str | None:
    if not evidence.touches_gap(start, end, gaps):
        return None
    return (f"{GAP_NOTE_PREFIX} some conversation text (turns or parts of replies) was not captured; "
            "the blank line marks where. Never quote or attribute it.]\n\n")


async def _extract_chunk(
    ep_id: str,
    chunk: str,
    chunk_idx: int,
    total_chunks: int,
    settings: Settings,
    *,
    source: str | None = None,
    gap_note: str | None = None,
    date_note: str | None = None,
    owner: str | None = None,
    source_note: str | None = None,
    stage: str = "extraction",
    _attempt: int = 0,
) -> dict:
    """Extract entities from a single chunk via LLM.

    Reasoning is disabled and a hard timeout is set (see module constants). On a
    transient failure (rate limit / timeout / malformed-or-empty response) the
    call is retried ONCE with a short backoff; a second failure propagates so the
    episode is counted failed and requeued. JSON parsing is lenient to tolerate a
    reasoning model that wraps the object in fences or prose.
    """
    try:
        from api.services import engine_schemas
        from api.services.providers import resolve_llm_fn

        lt = _litellm()
        llm_fn = resolve_llm_fn(
            settings, model=settings.litellm_model, completion=lt.acompletion, stage=stage,
            # Stage 1's answer is what this call parses: it states it (the engines force it only for a caller that does)
            shape=stage if stage in engine_schemas.SHAPES else None,
        )
        with training_record.about(episodes=[ep_id]):
            response = await llm_fn(
                messages=[
                    {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT + owner_block(owner)},
                    # Cicada's notes first (the gap, then the date — G194 A1), the conversation last. The model sees
                    # this message only; evidence is verified against the stored body, so offsets never move.
                    {"role": "user", "content": (gap_note or "") + (date_note or "") + (source_note or "")
                     + ((MEMORY_SOURCE_NOTE + chunk) if source == "claude_memory" else chunk)},
                ],
                response_format={"type": "json_object"},
                extra_body=EXTRACTION_EXTRA_BODY,
                timeout=EXTRACTION_TIMEOUT_S,
            )
        raw = response.choices[0].message.content
        return _parse_json_lenient(raw)
    except engine_errors.EngineRefused:
        raise   # the model declined this text: asking again is paying twice for the same answer (G237)
    except _extract_retryable() as e:
        if _attempt >= 1:
            raise
        # Rate limits need a real cooldown; timeouts/parse failures retry fast.
        slow = isinstance(e, (_litellm().exceptions.RateLimitError, engine_errors.EngineTimeout))
        backoff = 10 if slow else 2
        logger.warning(
            f"  {ep_id} chunk {chunk_idx + 1}/{total_chunks}, "
            f"{type(e).__name__}, retrying in {backoff}s..."
        )
        await asyncio.sleep(backoff)
        return await _extract_chunk(
            ep_id, chunk, chunk_idx, total_chunks, settings, source=source, gap_note=gap_note, date_note=date_note,
            owner=owner, source_note=source_note, stage=stage,
            _attempt=_attempt + 1,
        )


def _worst_failure(failures: list[BaseException]) -> BaseException:
    """The one failure a conversation reports when several of its parts failed side by side: what stops the engine (a plan
    limit, a sign-out, a refused model), then the person's spending limit, then an outage or a timeout, then the
    conversation's own; the earliest part among equals. A limit met beside a part the model could not answer is a pause,
    never a mark against the conversation."""
    from api.services import sleep_drain

    def rank(exc: BaseException) -> int:
        if isinstance(exc, engine_errors.SpendLimitReached):
            return 1
        if sleep_drain.classify_episode(exc)[0] != "pause":
            return 3
        return 2 if isinstance(exc, engine_errors.TRANSIENT) else 0

    return min(failures, key=rank)


async def _extract_group(
    texts: list[str],
    settings: Settings,
    *,
    owner: str | None = None,
    stage: str = "extraction",
    _attempt: int = 0,
) -> list[dict] | None:
    """One call for several short saves of one origin (G246, Track 3; ``grouped_save_read``): the same Stage 1 prompt
    and the same model, one result per save, or ``None`` when the answer does not line up exactly (or the model declined
    the text, or the answer was malformed or timed out twice) — the caller then reads each save alone, so a bad grouped
    answer costs money, never facts. An engine's own trouble (a limit, a sign-out, the network) is raised as it is for a
    single read. Metered and limited under the same stage as a single read: no new stage."""
    try:
        from api.services.providers import resolve_llm_fn

        lt = _litellm()
        llm_fn = resolve_llm_fn(settings, model=settings.litellm_model, completion=lt.acompletion, stage=stage)
        response = await llm_fn(
            messages=[
                {"role": "system", "content": EXTRACTION_SYSTEM_PROMPT + grouped_save_read.GROUP_PROMPT + owner_block(owner)},
                {"role": "user", "content": grouped_save_read.render(texts)},
            ],
            response_format={"type": "json_object"},
            extra_body=EXTRACTION_EXTRA_BODY,
            timeout=grouped_save_read.TIMEOUT_S,
        )
        aligned = grouped_save_read.align(_parse_json_lenient(response.choices[0].message.content), len(texts))
    except ValueError:   # malformed (``EngineRefused`` is one too: the model declined this text, a read alone may not)
        return None
    except (_litellm().exceptions.RateLimitError, _litellm().exceptions.Timeout, *engine_errors.RETRYABLE) as e:
        if _attempt < 1:
            slow = isinstance(e, (_litellm().exceptions.RateLimitError, engine_errors.EngineTimeout))
            await asyncio.sleep(10 if slow else 2)
            return await _extract_group(texts, settings, owner=owner, stage=stage, _attempt=_attempt + 1)
        if isinstance(e, (engine_errors.EngineTimeout, engine_errors.EngineProtocolError, _litellm().exceptions.Timeout)):
            return None   # too much for one answer: each save may still read alone
        raise
    if aligned is not None:
        logger.info(f"  grouped read: {len(texts)} saves in one call, {grouped_save_read.lifted(aligned, texts)} quote(s) "
                    "taken from a neighbouring save")
    return aligned


async def extract(
    episodes: list[dict],
    settings: Settings,
    *,
    cancel_check: Callable[[], bool] | None = None,
    progress_callback: Callable[[], None] | None = None,
    on_episode_done: Callable[[dict], None] | None = None,
    on_episode_started: Callable[[dict], None] | None = None,
    on_episode_read: Callable[[dict], None] | None = None,
    on_episode_failed: Callable[[dict, BaseException], None] | None = None,
    on_episode_skipped: Callable[[dict], None] | None = None,
    on_sensitive: Callable[[dict, dict, str | None, dict], None] | None = None,
    stop_check: Callable[[], bool] | None = None,
    today: date | None = None,
    stage: str = "extraction",
) -> list[dict]:
    """Extract entities and relationships from unprocessed episodes (parallel).

    ``stage`` labels every call's usage event (G207: the quick read after capture is ``"quick_read"``); the prompt
    and everything it returns are the same.

    ``today`` (G194 A1): the day every chunk's date note calls today — fixed once for the whole fan-out, so a run
    that crosses midnight tells every conversation the same thing. ``None`` is the machine-local day
    (``claims.current_day``), the day claim readers use.

    ``cancel_check`` (sleep-control): an optional zero-arg predicate polled at
    the natural per-episode checkpoints in this fan-out — before an episode
    even queues for a semaphore slot, and again right after it acquires one
    (it may have waited a while). Once it starts returning ``True``, no
    NEW episode starts any work (no LLM call spent) — its slot in ``results``
    stays ``None``, so it comes back out of ``extract`` exactly like a failed
    episode: absent from the returned list, left ``processed: false`` by the
    caller. Episodes already mid-``_extract_chunk`` when the flag flips are
    NOT interrupted — they finish normally ("let in-flight work finish").
    ``None`` (the default, and every existing call site) means "never
    cancel" — behavior is unchanged.

    ``progress_callback`` (sleep debt, G106 amendment): an optional zero-arg
    callback fired exactly once per episode, the instant that episode is
    fully done with THIS stage — success, failure, empty-content fast path,
    or cancelled-skip all count (mirrors the existing ``tqdm`` bar's own
    ``update(1)``, which fires on every one of those paths already). This is
    what makes ``SleepStatusResponse``'s live "Progress %" during Stage 1
    possible without waiting for the whole fan-out to finish.

    ``on_episode_done`` (G125 R3): an optional one-arg callback fired with
    the episode dict itself, on every one of the same outcomes as
    ``progress_callback`` above (right after it, in ``process_one``'s
    ``finally``) — the study list's per-source countdown needs the
    episode's ``origin`` to know WHICH source just finished, which the
    zero-arg ``progress_callback`` can't carry without breaking its
    existing callers.

    Sleep page v5 — per-conversation outcomes, all optional and ``None`` by default
    so every existing caller and test is byte-identical: ``on_episode_started`` fires
    when an episode begins real work (it took a slot), ``on_episode_read`` when it
    succeeded, ``on_episode_failed(episode, exc)`` where the exception is swallowed
    below (the drain classifies it — an engine's trouble is not the conversation's),
    and ``on_episode_skipped`` for one never started because ``stop_check`` (the
    reserve line or an engine interruption) said stop starting new reads. Reads
    already running finish either way; the caller decides whether to discard the batch.
    """
    from api.services.claims import current_day

    today = today or current_day()
    # G264: the labels this batch's agent sessions give themselves and their workers (a worker named in its
    # orchestrator's session, read in the same Sleep), taken out of every agent session's read below.
    batch_labels: set[str] = set()
    for item in episodes:
        if isinstance(item, dict) and agent_labels.is_agent_session(item):
            batch_labels |= agent_labels.own_labels(item, str(item.get("content") or ""))
    semaphore = asyncio.Semaphore(MAX_CONCURRENCY)
    lanes = side_by_side.Lanes(PARTS_TOGETHER)
    themes_read: list[list[str]] = []
    #: Ruling 64: one book at a time, each told the themes the last ones named, so two books can land on one name and
    #: the 2+ rule can count them. A read at once saw nothing, and five themes across three books never met.
    book_turn = asyncio.Lock()

    def book_themes() -> list[str]:
        """Theme names on the record plus this fan-out's so far, only if it holds a book's record."""
        if not themes_read:
            bank = getattr(settings, "memory_path", None)
            themes_read.append(book_marks.theme_hints(Path(bank)) if bank else [])
        return themes_read[0]
    results: list[dict | None] = [None] * len(episodes)
    success = 0
    failed = 0
    total = len(episodes)

    progress = tqdm(
        total=total,
        desc="Stage 1: extract",
        unit="ep",
        file=sys.stderr,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}, {rate_fmt}{postfix}]",
        leave=True,
    )
    # G169: read once per extraction — what every chunk's prompt calls the person.
    from api.services import owner_identity

    try:
        owner = owner_identity.owner_name(getattr(settings, "memory_path", None), settings)
    except Exception:  # noqa: BLE001 - a missing name costs the prompt line, never the read
        owner = None
    owner_held: list[dict | None] = []

    def owner_fm() -> dict | None:
        """The owner page's frontmatter, read once and only for a book's record (ruling 64)."""
        if not owner_held:
            from api.services import role_people

            bank = getattr(settings, "memory_path", None)
            try:
                owner_held.append(role_people.owner_frontmatter(Path(bank), settings) if bank else None)
            except Exception:  # noqa: BLE001 - the read keeps less rather than fail: the name alone still decides
                owner_held.append(None)
            owner_held[0] = owner_held[0] or ({"name": owner} if owner else None)
        return owner_held[0]

    # R-E22: the per-episode reasons name the engine that actually ran.
    from api.services import engine_select

    _engine = engine_select.engine_label(settings)
    # Ruling 42 (2026-10-29): which things already hold their application on a page of their own.
    from api.services import application_page as _application_page

    on_record = _application_page.standing(getattr(settings, "memory_path", None))
    plan_name = engine_select.PLAN_NAMES.get(_engine, "The API key")
    from api.services import cli_engines

    _cli_spec = cli_engines.spec_for(_engine)
    tool_name = _cli_spec.name if _cli_spec else ("Codex" if _engine == "codex-cli" else "Claude Code")
    entities_so_far = 0
    # Perf report 2026-10-24, item 1: the plan account's email rides the CLI's own context. It is read once here and
    # kept only in memory; an item carrying it is dropped below unless the conversation itself says it.
    from api.services import engine_identity

    plan_ids = await engine_identity.aidentities(settings)

    # G246 Track 3 (off until measured, `grouped_save_read.ON`): short saves of one origin read in one call. Each save is
    # still prepared and finished alone below; only the model call is shared, and a group that does not answer exactly
    # falls back to one call per save.
    async def _read_group(members: list[tuple[int, str]]) -> grouped_save_read.Outcome:
        if len(members) < 2:
            return grouped_save_read.Outcome()
        async with semaphore:
            if cancel_check is not None and cancel_check():
                return grouped_save_read.Outcome(skipped="cancel")
            if stop_check is not None and stop_check():
                return grouped_save_read.Outcome(skipped="stop")
            with training_record.about(episodes=[str(episodes[i].get("id") or "") for i, _t in members]):
                aligned = await _extract_group([text for _i, text in members], settings, owner=owner, stage=stage)
        if aligned is None:
            logger.info(f"  grouped read of {len(members)} saves did not line up: reading each alone")
            return grouped_save_read.Outcome()
        return grouped_save_read.Outcome(parsed={i: result for (i, _t), result in zip(members, aligned)})

    group_of: dict[int, grouped_save_read.Group] = {}
    if stage == "extraction":
        for indexes in grouped_save_read.plan(episodes):
            meeting = grouped_save_read.Group(indexes, _read_group)
            group_of.update({i: meeting for i in indexes})

    def _note_failed(episode: dict, exc: BaseException) -> None:
        if on_episode_failed is not None:
            try:
                on_episode_failed(episode, exc)
            except Exception:  # a progress hook must never fail the read
                pass

    def _note_skipped(episode: dict) -> None:
        if on_episode_skipped is not None:
            try:
                on_episode_skipped(episode)
            except Exception:
                pass

    async def _do_process(i: int, episode: dict) -> None:
        nonlocal success, failed, entities_so_far
        ep_id = episode["id"]
        content = episode["content"]

        # The drain's reserve line or engine interruption stops new episode reads.
        if stop_check is not None and stop_check():
            _note_skipped(episode)
            return

        # Sleep-control checkpoint 1: before this episode even queues for a
        # semaphore slot. A cancel requested any time before this task got
        # its turn on the event loop means it never spends a call.
        if cancel_check is not None and cancel_check():
            return

        if not content.strip():
            # No LLM call needed, but record a zero-entity result so the Sleep
            # cycle marks this episode processed (done — nothing to extract)
            # instead of leaving it queued and re-scanning it every run.
            results[i] = {
                "episode_id": ep_id,
                "episode_timestamp": episode.get("timestamp"),
                "origin": episode.get("origin", "unknown"),
                "entities": [],
                "relationships": [],
            }
            success += 1
            return

        # Ruling 80 (G246): a saved link that holds nothing but a title, a link, a site and a day has nothing for a model
        # to read — a call could only restate its title (ruling 62 measured 25 bookmarks costing 56 calls for that).
        # It is filed with no entities and no call; what a public page says of itself is read by the page read
        # (`link_enrichment`), and what the person says of it by the conversation that names it.
        if saved_reading.nothing_to_read(episode):
            results[i] = {
                "episode_id": ep_id,
                "episode_timestamp": episode.get("timestamp"),
                "origin": episode.get("origin", "unknown"),
                "entities": [],
                "relationships": [],
            }
            success += 1
            return

        # G104 (owner 2026-11-03): a conversation read before and edited since is read where it changed; one whose
        # edit changed nothing but whitespace, or only removed lines, needs no call (`episode_revision`).
        revision = episode.get(episode_revision.KEY)
        if revision is not None and not revision.windows:
            results[i] = {
                "episode_id": ep_id,
                "episode_timestamp": episode.get("timestamp"),
                "origin": episode.get("origin", "unknown"),
                "entities": [],
                "relationships": [],
            }
            success += 1
            return

        spans = _chunk_spans(content) if revision is None else [
            (lo + s, lo + e) for lo, hi in revision.windows for s, e in _chunk_spans(content[lo:hi])]
        # Ruling 64: a book's record is read for what its marks share, in one chunk whatever its size (`book_marks`).
        book = book_marks.holds_marks(episode)
        book_plan = book_marks.plan_read(content, revision.windows if revision is not None else None) if book else None
        if book_plan is not None:
            spans = book_plan[0]
        # G110 gate B2: blank the episode's own gap range on the WHOLE body, then slice.
        gaps = tuple(episode.get("gaps") or ())
        masked = evidence.mask_gaps(content, gaps)
        # `who_typed`: a turn another agent typed is shown under its own word, as long as "user", so offsets hold.
        masked = evidence.relabel_agent_turns(masked, authorship.of_episode(episode))
        if book:
            masked = book_marks.mask_status(masked)   # already records: Stage 1 never restates them
        if saved_reading.applies(episode):
            # G245 (2026-12-21): the folder a save sits in is filing, whoever named it (his folders were made by an agent he
            # asked). A name is no word of the post's and none of his, so the model never sees one; a folder's reason is
            # his, and is read as his (`saved_why`).
            masked = evidence.mask_labels(masked)
        # G235: what these windows hold that is likely sensitive, found with no model before any is sent. Ruling 60: the
        # engine reads a typed mark where a confident hit was; the stored body and every offset stay as they are.
        guard = sensitive_flags.Guard.of(episode, spans)
        chunks = [guard.chunk(masked, s, e) for s, e in spans]
        if book_plan is not None:   # one chunk, located over the whole body
            chunks, spans = ["\n\n".join(chunks)], [(0, len(content))]
        # G194 A1: every chunk is told when the conversation took place and what day it is now.
        ep_day = source_dates.episode_day(episode)
        # "Facts yes, activity no" (owner 2026-10-08): a memory export entry's date is the summary's, not a
        # mention's — its pages keep the facts and the source, never its date as when the thing came up.
        untimed = not episode_time.counts_as_activity(episode)
        # G245 (owner 2026-11-24): a saved item is the author's text, dated by when it was posted — never the day the
        # person saved it, or Cicada took it in (`saved_reading`).
        saved = saved_reading.applies(episode)
        post_day = saved_reading.post_day(episode) if saved else None
        if post_day is not None and post_day > today:
            post_day = None   # a post "from the future" is no date
        person_ranges = saved_reading.person_ranges(content) if saved else []
        # Ruling 39: a feed item is untimed too (no mention by the person), but its date is its publisher's, so the
        # model is told when it was published rather than that it is an assistant's summary.
        if episode_time.is_feed_item(episode):
            date_note = source_dates.feed_note(ep_day, today)
        elif saved:
            date_note = source_dates.saved_note(post_day, today)
        elif untimed:
            date_note = source_dates.summary_note(ep_day, today)
        else:
            date_note = source_dates.date_note(ep_day, today)
        # G179: a message conversation says who its other side is, before every chunk.
        # A harness session says whose its assistant lines are, and that their acts are not the person's.
        source_note = (correspondent_note(episode.get("correspondent")) or memory_import_note(episode)
                       or agent_session_note(episode) or relay_note(episode)
                       or agent_save_note(episode) or saved_reading.note(episode, content) or meeting_note(episode)
                       or linear_note(episode) or clickup_note(episode) or gmail_note(episode)
                       or google_drive_note(episode)
                       or book_marks.note(episode, themes=book_themes() if book else (),
                                          shown=(book_plan[1], book_plan[2]) if book_plan else None))
        # 2026-12-11: an agent's note is read beside the conversation it was saved in, for what that does not say.
        if (beside := note_conversation.prompt_note(getattr(settings, "memory_path", None), episode)) is not None:
            source_note = (source_note or "") + beside
        # Ruling 45 addendum: the provider's project grouping, or the relaying app's word on it, as context.
        if (pinned := pinned_note(episode)) is not None:
            source_note = (source_note or "") + pinned
        if (went_on := relayed_note(episode)) is not None:
            source_note = (source_note or "") + went_on
        if (in_project := project_note(episode)) is not None:
            source_note = (source_note or "") + in_project
        # G179 groups: who each member is, before every chunk; a claim resting on one member's lines is theirs.
        members = group_members(episode)
        in_group = bool(episode.get("group"))
        if in_group:
            source_note = group_note(members) + (source_note or "")
        if revision is not None:
            source_note = (source_note or "") + episode_revision.REVISION_NOTE
        if phone_numbers.has_token(episode.get("content")):
            source_note = (source_note or "") + phone_numbers.NOTE   # ruling 55: only with a token to explain
            source_note += phone_numbers.card_note(episode.get("content"), getattr(settings, "memory_path", None) or "")
        their_observer = assistant_observer(episode)
        session_id = str(episode.get("session_id") or "").strip() or None
        # The owner, 2026-10-28: replies, reactions, forwards and unsends, told to each chunk they fall in.
        signals = list(episode.get("signals") or [])

        # A group's member whose own preparation says it needs a read of its own (more than one chunk, an edit since it
        # was read, a book's marks) reads alone, and the others no longer wait for it.
        shared = group_of.get(i)
        if shared is not None and (len(chunks) != 1 or revision is not None or book or gaps or signals):
            shared.leave(i)
            shared = None
        # A member waits for its group's one call without holding a slot (the call holds one); a read of its own does.
        slot = contextlib.nullcontext() if shared is not None else semaphore

        async with slot:
            # Sleep-control checkpoint 2: this task may have waited a while
            # for a slot to free up — re-check right after acquiring one, so
            # a cancel that arrived during that wait still stops it before
            # its first (real) LLM call.
            if cancel_check is not None and cancel_check():
                return
            if stop_check is not None and stop_check():
                _note_skipped(episode)
                return
            if on_episode_started is not None:
                on_episode_started(episode)
            if guard.hits and on_sensitive is not None:
                on_sensitive(episode, guard.kinds(), _engine, guard.held())   # before the send: the record outlives a crash
            # ROR-142: one call names a meeting's placeholder speakers from the transcript's own words, over the
            # same masked text the chunks send; the note then says who they are. A failure reads it as labelled.
            named: list = []
            placeholders = meeting_speakers.unnamed(episode)
            if placeholders:
                meeting = episode.get("meeting") or {}
                named = await meeting_speakers.identify(
                    ep_id, "\n\n".join(chunks), placeholders, settings, owner=owner,
                    attendees=[str(a) for a in meeting.get("attendees") or [] if str(a).strip()])
                if named and source_note:
                    source_note = source_note.replace(meeting_note(episode), meeting_note(episode, named), 1)
            try:
                # Extract from all chunks and merge results
                all_entities = []
                all_relationships = []
                all_values = []
                held_participation = 0
                together: dict | None = None
                if shared is not None:
                    # One call for the group, its answer split per save: this save's own result, or none when the group's
                    # answer did not line up (then it is read alone below, exactly as ever).
                    outcome = await shared.join(i, (date_note or "") + (source_note or "") + chunks[0])
                    if outcome.skipped == "cancel":
                        return
                    if outcome.skipped == "stop":
                        _note_skipped(episode)
                        return
                    together = (outcome.parsed or {}).get(i)

                async def read_part(ci: int) -> dict:
                    note = _gap_note(gaps, *spans[ci])
                    signal_note = turn_signals.chunk_note(signals, *spans[ci]) if signals else None
                    chunk_note = (source_note or "") + (signal_note or "")
                    return await _extract_chunk(
                        ep_id, chunks[ci], ci, len(chunks), settings,
                        # Only a memory episode carries a note; every other call keeps its shape.
                        **({"source": "claude_memory"} if episode.get("source") in MEMORY_SOURCES else {}),
                        **({"gap_note": note} if note else {}),
                        **({"date_note": date_note} if date_note else {}),
                        **({"owner": owner} if owner else {}),
                        **({"source_note": chunk_note} if chunk_note else {}),
                        **({"stage": stage} if stage != "extraction" else {}),
                    )

                # No part's prompt holds another part's answer, so they are read side by side and joined in the
                # conversation's order below. One part that fails fails the conversation: nothing of it is kept.
                if together is not None:
                    answers = [together]
                else:
                    async with (semaphore if shared is not None else contextlib.nullcontext()):
                        answers = await lanes.read(read_part, len(chunks), worst=_worst_failure)
                for ci, parsed in enumerate(answers):
                    all_entities.extend(parsed.get("entities", []))
                    chunk_rels = [r for r in (parsed.get("relationships", []) or []) if isinstance(r, dict)]
                    # G118: verify the cited passage against the body this
                    # chunk came from, preferring the chunk window (R11). The
                    # quote is consumed here — nothing downstream sees it.
                    for rel in chunk_rels:
                        # A relationship tagged with a reply or a reaction is located in that turn first (`turn_signals`).
                        window, _ = turn_signals.anchor(rel, signals, content, spans[ci])
                        evidence.attach_relationship_evidence(rel, ep_id, content, window=window, kind_override=authorship.of_episode(episode),
                                                              gaps=gaps)
                        # 2026-10-27: "competed in", "won", "worked at"… need the located words to say that role;
                        # "a story about", a topic or a mention stays a mention (`participation`).
                        if participation.hold(rel, content) is not None:
                            held_participation += 1
                    all_relationships.extend(chunk_rels)
                    chunk_values = [v for v in (parsed.get("values", []) or []) if isinstance(v, dict)]
                    for value in chunk_values:
                        window, _ = turn_signals.anchor(value, signals, content, spans[ci])
                        evidence.attach_relationship_evidence(value, ep_id, content, window=window,
                                                              kind_override=authorship.of_episode(episode), gaps=gaps)
                    all_values.extend(chunk_values)

                # Ruling 55: what the model made of a number, resting on the person's own line or dropped;
                # no token reaches a page's prose. Before any reading of these lists below.
                phone_numbers.take(all_entities, all_relationships, all_values, content, ep_id,
                                   bank=getattr(settings, "memory_path", None) or "",
                                   override=authorship.of_episode(episode), gaps=gaps)

                # 2026-10-28 (ruling 42): "signed up for an <event> at the <venue>" is an act on the event; the
                # venue or organiser gets the event's link, never the act (`act_object`).
                moved_acts = act_object.hold(all_relationships, content)
                if moved_acts:
                    logger.info(f"  {ep_id}: {moved_acts} act(s) on an application moved off its venue or organiser")
                if held_participation:
                    logger.info(f"  {ep_id}: {held_participation} relationship(s) of taking part kept as a mention: "
                                "the cited words state no such role")
                if revision is not None:
                    # What the unchanged lines say is the first read's: never written twice, never a second
                    # chance at a page for a name only they name. First, a name the re-read gave with only a
                    # note added is the entity this conversation's first read made (G104 slice 3).
                    episode_revision.canonical_names(getattr(settings, "memory_path", None), revision,
                                                     all_entities, all_relationships, all_values)
                    all_entities, all_relationships, all_values, left = episode_revision.keep_changed(
                        revision, all_entities, all_relationships, all_values)
                    if left:
                        logger.info(f"  {ep_id}: revision: {left} item(s) from unchanged lines left as first read")
                if book:
                    # What a read of a book's record may add is its themes and the person's own notes (ruling 64).
                    all_entities, all_relationships, all_values = book_marks.of_a_read(
                        all_entities, all_relationships, all_values, episode, owner_fm=owner_fm())
                # G235: a value is taken back out of what the model answered, whatever it was shown; a page never
                # repeats it. After the spans above: a quote is consumed there and never stored.
                all_entities, all_relationships, all_values = guard.clean(all_entities, all_relationships, all_values)
                if saved:
                    # G245: nothing a post says lands on the owner's page or as an alias on a person's; a save asks
                    # nothing (nobody talked about it) and yields at most `MAX_ENTITIES` entities.
                    all_entities, all_relationships, all_values = saved_reading.clean(
                        all_entities, all_relationships, all_values, content, owner=owner)
                # What the model was given counts as said: the conversation, the owner's name and the source note.
                given = "\n".join(t for t in (masked, owner or "", source_note or "") if t)
                if plan_ids and engine_identity.scrub_extraction(all_entities, all_relationships, all_values,
                                                                 given, plan_ids):
                    logger.info(f"  {ep_id}: dropped what the engine took from its own account, not the conversation")
                # G264: an agent's own label (a session's name, a worker's window, a team role) is never a page.
                labels = agent_labels.labels_for(episode, content, memory_path=getattr(settings, "memory_path", None),
                                                 batch=batch_labels, owner=owner)
                if dropped_labels := agent_labels.scrub(all_entities, all_relationships, all_values, labels):
                    logger.info(f"  {ep_id}: {dropped_labels} item(s) named an agent's own label, never a page")

                ep_origin = episode.get("origin", "unknown")
                # The promotion rule's "more than 3 exchanges" and "the person's own words", counted on the
                # conversation itself (`promotion`), never guessed from what the model wrote about it.
                units = promotion.exchanges(content, override=authorship.of_episode(episode), gaps=gaps,
                                            persons=promotion.person_kinds(episode))
                # Ruling 42: a specific event, program or application the person (or an agent, for them) acted on
                # gets its page from this one conversation, and the application lives there, not on the owner's.
                app_values = _application_pages(all_entities, episode, ep_id, content, owner=owner, on_record=on_record,
                                                day=ep_day.isoformat() if ep_day and not untimed else None, gaps=gaps)
                # Ruling 61: what the person said about a book's status — the model's reading, checked on the record
                # and carried on the result, never on the entity (`book_said`).
                from api.services import book_said

                said_books = [m for m in (book_said.at_extraction(
                    entity, episode_id=ep_id, frontmatter=episode, text=content,
                    day=ep_day.isoformat() if ep_day and not untimed else None,
                    override=authorship.of_episode(episode), gaps=gaps)
                    for entity in all_entities if isinstance(entity, dict)) if m]
                booked_names = {m["name"] for m in said_books}
                narration = 0
                coined_reading = None
                for entity in all_entities:
                    facts = entity.get("key_facts")
                    if isinstance(facts, list):
                        aliases = entity.get("aliases") if isinstance(entity.get("aliases"), list) else []
                        names = [entity.get("name"), *aliases]
                        kept = [f for f in facts
                                if not (isinstance(f, str) and (fact_policy.about_the_conversation(f, names)
                                                                or fact_policy.only_a_question(f)))]
                        narration += len(facts) - len(kept)
                        entity["key_facts"] = kept
                    entity["mention_exchanges"], entity["named_by_person"] = promotion.measure(entity, units)
                    asked = entity.pop("ask_person", None)
                    if isinstance(asked, str) and asked.strip():
                        entity["ask_person"] = " ".join(asked.split())[:MAX_ASK_REASON]
                    if promotion.label_only(entity, content):
                        entity[promotion.LABEL_ONLY] = True   # named only by a folder, a list, a calendar
                    sanitize_entity_type(entity)
                    entity.pop("project_birth", None)   # computed here from the conversation, never the model's to say
                    if entity.get("type") == "project":
                        # Ruling 36 D4: where this conversation could give the project its page (`project_birth`).
                        born = project_birth.at_extraction(
                            entity, episode_id=ep_id, frontmatter=episode, text=content,
                            day=ep_day.isoformat() if ep_day and not untimed else None,
                            override=authorship.of_episode(episode), gaps=gaps)
                        if born is not None:
                            entity["project_birth"] = born
                    section_provenance.attach(entity, ep_id, content)
                    entity["source_episode"] = ep_id
                    entity["source_episode_timestamp"] = None if untimed else episode.get("timestamp")
                    # G194 fix 1: the day the date note gave (timestamp, else the id's date) rides along for Stage
                    # 3's prompts only — never written, so no stored timestamp is invented from an id.
                    entity["source_episode_day"] = (post_day or ep_day).isoformat() if (post_day or ep_day) and not untimed \
                        else None
                    if untimed:
                        entity["untimed"] = True
                    entity["origin"] = ep_origin
                    sanitize_entity_type(entity)
                    sanitize_decay_class(entity)
                    sanitize_website(entity)
                    # 2026-11-25 (G148): a concept or project whose name no text of the conversation says is a label the model
                    # wrote, not a name — marked from the text, never the model's to say. It asks the person nothing, and
                    # Stage 2 never gives it a page from this one conversation (`coined_names`).
                    entity.pop(coined_names.COINED, None)
                    if coined_reading is None:   # the conversation read once for every entity of this episode
                        coined_reading = coined_names.Reading(
                            content, override=authorship.of_episode(episode), gaps=gaps, persons=promotion.person_kinds(episode),
                            extra="\n".join(t for t in (owner or "", source_note or "") if t))
                    if coined_names.coined(entity, content, reading=coined_reading,
                                           booked=" ".join(str(entity.get("name") or "").split()) in booked_names):
                        entity[coined_names.COINED] = True
                        entity.pop("ask_person", None)
                if narration:
                    # "X was mentioned in a conversation": the page's sources already say so.
                    logger.debug(f"  {ep_id}: {narration} fact(s) that only said the thing came up were left out")
                # A saved item's claims are dated by its post day when it has one (`_claim_date` reads this stamp).
                claim_stamp = post_day.isoformat() if post_day is not None else episode.get("timestamp")
                for rel in all_relationships:
                    rel["source_episode"] = ep_id
                    rel["source_episode_timestamp"] = claim_stamp
                    rel["origin"] = ep_origin
                    # The observer is never the model's to set; G179: a claim resting only on the other side's
                    # words is theirs (`external:<name>`), never the person's and never Cicada's own reading —
                    # a texted agent's, a harness session's agent's or a chat export's assistant's alike.
                    rel.pop("observer", None)
                    if signals:
                        _weigh_reaction(rel, episode, content, ep_id)
                    if (observer := (saved_reading.observer_for(rel, episode, content, person_ranges) if saved else None)
                            or _observer_for(rel, their_observer, members, content, group=in_group)
                            or relay_observer(rel, episode, content)) is not None:
                        rel["observer"] = observer
                for value in all_values:
                    value["source_episode"] = ep_id
                    value["source_episode_timestamp"] = claim_stamp
                    value["origin"] = ep_origin
                    value.pop("observer", None)
                    if signals:
                        _weigh_reaction(value, episode, content, ep_id)
                    if (observer := (saved_reading.observer_for(value, episode, content, person_ranges) if saved else None)
                            or _observer_for(value, their_observer, members, content, group=in_group)
                            or relay_observer(value, episode, content)) is not None:
                        value["observer"] = observer
                for value, by_agent in app_values:
                    value["source_episode"] = ep_id
                    value["source_episode_timestamp"] = episode.get("timestamp")
                    value["origin"] = ep_origin
                    if by_agent and their_observer:
                        value["observer"] = their_observer  # the agent's act, as the agent reported it
                    all_values.append(value)

                results[i] = {
                    "episode_id": ep_id,
                    "episode_timestamp": episode.get("timestamp"),
                    "origin": ep_origin,
                    "entities": all_entities,
                    "relationships": all_relationships,
                    "values": all_values,
                }
                if saved:
                    results[i][SAVED_KEY] = True   # a saved item's claims fold across authors (`entities_to_claims`)
                if said_books:
                    results[i][book_said.KEY] = said_books
                if placeholders:
                    # ROR-142: who the identification named, and the voices it left for the person (Stage 5.4c asks).
                    results[i][meeting_speakers.RESULT_KEY] = meeting_speakers.result_record(placeholders, named)
                if session_id:
                    # The session it was said in, from the episode's own record: every claim read from it carries
                    # it (`entities_to_claims`), so an agent's act names the session that did it.
                    results[i]["session_id"] = session_id
                # G179: the other side of a message conversation is its own page, of its own type — the entity
                # that names them is marked (and typed) here, from the episode's own record (`correspondents`).
                correspondents.mark_extraction(results[i], episode.get("correspondent"))
                # One person across sources (owner 2026-10-28): a participant with an address-book card is marked
                # with its id, which Stage 2 reads before any name (`contact_identity`).
                contact_identity.mark(results[i], episode)

                success += 1
                if on_episode_read is not None:
                    on_episode_read(episode)
                entities_so_far += len(all_entities)
                progress.set_postfix_str(
                    f"ok={success} fail={failed} entities={entities_so_far}",
                    refresh=False,
                )

            # NOTE: transient failures (rate limit / timeout / malformed JSON)
            # are already retried once INSIDE _extract_chunk; anything reaching
            # here is a final failure. The episode is left out of `results`
            # (results[i] stays None) so the Sleep cycle requeues it.
            except _litellm().exceptions.AuthenticationError as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: auth error (check API key): {e}")
            except _litellm().exceptions.NotFoundError as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: model not found: {settings.litellm_model}")
            # G74(a): the agent rung's failures are subprocess-shaped. Each one
            # names its own fix so the Sleep page never says "check API credits"
            # for a plan that has no credits to check.
            except engine_errors.SpendLimitReached:
                _note_skipped(episode)   # never sent past the person's limit: nobody's failure, it goes back to wait
            except engine_errors.EngineThrottled as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: {plan_name} throttled: {e}")
            except engine_errors.EngineExhausted as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: {plan_name} budget exhausted: {e}")
            except engine_errors.EngineUnavailable as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: {tool_name} is signed out or missing: {e}")
            except engine_errors.EngineModelNotFound as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(
                    f"  [{i+1}/{total}] {ep_id}: model not accepted by the {tool_name} CLI "
                    f"({engine_select.author_model(settings)}): {e}"
                )
            except engine_errors.EngineError as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: engine failure: {type(e).__name__}: {e}")
            except Exception as e:
                failed += 1
                _note_failed(episode, e)
                logger.error(f"  [{i+1}/{total}] {ep_id}: {type(e).__name__}: {e}")

    async def process_one(i: int, episode: dict) -> None:
        try:
            if book_marks.holds_marks(episode):
                async with book_turn:
                    await _do_process(i, episode)
                    book_themes().extend(book_marks.new_themes(results[i], book_themes()))
            else:
                await _do_process(i, episode)
        finally:
            if (shared_group := group_of.get(i)) is not None:
                shared_group.leave(i)   # a member that never reached its group's call must not hold the others up
            progress.update(1)
            if progress_callback is not None:
                progress_callback()
            if on_episode_done is not None:
                on_episode_done(episode)

    # Fire all tasks with semaphore-controlled concurrency
    try:
        tasks = [process_one(i, ep) for i, ep in enumerate(episodes)]
        await asyncio.gather(*tasks)
    finally:
        progress.close()

    all_extracted = [r for r in results if r is not None]
    logger.info(f"Extraction done: {success} succeeded, {failed} failed out of {total}")
    return all_extracted


# --------------------------------------------------------------------------- #
# M5e Stage-1: claim emission (back-compatible projection of the extract shape)
# --------------------------------------------------------------------------- #
#
# The existing entity/relationship extraction shape is the
# ``observer=agent, context=general, epistemic=explicit, source_trust=
# agent_extracted`` special case (D2 ADDENDUM (4) + sleep-trust §1). Rather than
# rewrite the prompt, we deterministically project the already-extracted
# relationship dicts into perspectival ``Claim`` objects, with ``origin``
# propagated from the episode (origin-and-harness-sync.md). Routine extraction
# defaults to ``observer=agent``; manual-edit / clarification paths set
# ``source_trust=user_stated, origin=manual_edit|clarification`` upstream.


def _claim_date(timestamp: str | None, episode_id: str) -> str:
    """A claim's ``valid_from``: the conversation's day in the person's zone (``source_dates.episode_day``, ruling
    34) — its timestamp, falling back to the date in its id; ``""`` when neither dates it."""
    day = source_dates.episode_day({"timestamp": timestamp, "id": episode_id})
    return day.isoformat() if day is not None else ""


_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_ISO_MONTH = re.compile(r"(\d{4})-(\d{2})")


def _stated_day(raw, *, end: bool = False) -> str | None:
    """A relationship's ``starts`` or ``ends`` as an ISO day, or ``None``: only an absolute date that exists — nothing
    relative is stored (W7, 2026-10-23); the prompt resolves "a week from today" against the conversation's day. A month
    alone ("2025-06", owner 2026-12-03: an imported memory states periods by the month) is its first day, or its last
    as an ``end``."""
    text = str(raw or "").strip()
    month = _ISO_MONTH.fullmatch(text)
    if month:
        y, m = int(month.group(1)), int(month.group(2))
        if not (1 <= m <= 12 and 1900 <= y <= 2100):
            return None
        return date(y, m, calendar.monthrange(y, m)[1] if end else 1).isoformat()
    if not _ISO_DAY.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _emit_claim_id(subject: str, predicate: str, obj: str, valid_from: str) -> str:
    digest = hashlib.sha1(
        f"{subject}\x00{predicate}\x00{obj}\x00{valid_from}".encode("utf-8")
    ).hexdigest()[:8]
    base = valid_from or "undated"
    return f"clm_{base}_{digest}"


#: The non-explicit epistemic values a relationship may carry (`claims.Claim.epistemic`).
_INFERRED = frozenset({"deductive", "inductive", "abductive"})


def entities_to_claims(
    extracted: list[dict], memory_path: Path | None, *, resolve_id: Callable[[str], str] | None = None,
) -> list:
    """Project Stage-1 extraction output into perspectival ``Claim`` objects.

    Each relationship ``{source, target, label}`` becomes one claim
    ``(subject=slug(source), predicate=normalize(label), object=slug(target))``
    with the agent/general/explicit/agent_extracted defaults and the episode's
    ``origin``. The raw label is carried on ``claim.predicate_raw`` so Stage 3 can
    emit the mandatory ``normalization-audit`` nudge when a fold happened.

    ``memory_path`` resolves the predicate normalizer; ``None`` slugifies labels
    deterministically (used by hermetic tests). Deterministic claim ids keep the
    projection idempotent across Sleep cycles.

    ``resolve_id`` (G141 PJ-0, R-CS1) maps an endpoint's raw name to a page id:
    Sleep passes ``claim_pipeline.subject_resolver`` over Stage 2's own
    ``name_to_id``, so a claim lands on the page its edge does. Without it the
    id is ``sanitize_id(name)`` — the pre-PJ-0 key every hermetic caller keeps.
    """
    from api.services import predicates, replaced_relations
    from api.services.claims import Claim, Evidence, clean_reactions
    from api.services.id_utils import sanitize_id

    to_id = resolve_id or sanitize_id

    normalize = predicates.load_normalizer(memory_path) if memory_path is not None else None
    endings = predicates.build_endings_fn(memory_path)
    depends_on = getattr(endings, "depends_on", lambda _p: None)

    claims: list = []
    by_id: dict[str, Claim] = {}
    from_saves: set[str] = set()   # ids of claims a saved item's author made (an `external:` observer from a save)
    for extraction in extracted:
        episode_id = str(extraction.get("episode_id", "") or "")
        origin = str(extraction.get("origin") or "unknown")
        # The session the episode was captured in (its own record): which session said, or did, what a claim holds.
        sessions = [str(extraction["session_id"])] if extraction.get("session_id") else []
        for rel in extraction.get("relationships", []) or []:
            source = str(rel.get("source", "") or "").strip()
            target = str(rel.get("target", "") or "").strip()
            raw_label = str(rel.get("label", "") or "").strip() or "relates to"
            if not source or not target:
                continue
            # G179: an endpoint Stage 2 pinned to a message conversation's correspondent page lands there, whatever
            # page the same letters key to elsewhere (`correspondents`).
            subject = str(rel.get("source_page") or "") or to_id(source)
            obj = str(rel.get("target_page") or "") or to_id(target)
            if subject == obj:
                continue
            if normalize is not None:
                predicate = normalize(raw_label) or "relates-to"
            else:
                predicate = _slug_label(raw_label)
            ep = str(rel.get("source_episode", "") or episode_id)
            valid_from = _claim_date(rel.get("source_episode_timestamp"), ep)
            # W7 (2026-10-23): a stated day. On an ending ("left", "dropped") it is the day it ended, so the
            # belief it closes closes then, not on the day it was said; on any other label it is a stated end.
            ends = _stated_day(rel.get("ends"), end=True)
            expected_end = None
            hit = endings(raw_label)
            starts = _stated_day(rel.get("starts"))
            if starts and hit is None and (not ends or starts <= ends):
                # 2026-10-27: when it became true, as said ("as of yesterday, joined" is the day before) — never on an
                # ending or a past tense, whose record is history dated when it was said.
                valid_from = starts
            if ends:
                if hit is not None:
                    # An ending ("left") and a past state ("worked at") alike are history dated the day it ended, when
                    # that day is said (owner 2026-12-03: an imported past job was dated the day of the import).
                    valid_from = ends
                elif not valid_from or ends >= valid_from:
                    expected_end = ends
                elif not starts:
                    # Already over when it was said, whatever its verb ("works at Acme, until August 2024" on a CV,
                    # 2026-12-22): history dated the day it ended, as a past tense is. Stage 3 closes it
                    # (`claim_reconciler._place_over`). A start after the end is no period: neither day is kept.
                    valid_from = expected_end = ends
            cid = _emit_claim_id(subject, predicate, obj, valid_from)
            rel_evidence = [
                Evidence.from_dict(e) for e in (rel.get("evidence") or []) if isinstance(e, dict)
            ]
            raw_observer = str(rel.get("observer") or "")
            observer = raw_observer if raw_observer.startswith("external:") else "agent"
            if cid in by_id:
                # Overlapping chunks re-emit the same triple; the first claim
                # wins and only gains the later chunk's evidence (G118).
                first = by_id[cid]
                for ev in rel_evidence:
                    if ev not in first.evidence:
                        first.evidence.append(ev)
                first.reactions = clean_reactions(first.reactions + list(rel.get("reactions") or []))
                if hit is None:
                    setattr(first, "replaces", replaced_relations.replaces(first) or replaced_relations.note_of(rel))
                if first.observer != observer:
                    if cid in from_saves and extraction.get(SAVED_KEY) and observer.startswith("external:"):
                        # Two authors state one fact (two saved posts, G246): it stays the first author's with both
                        # sources, as Stage 3 folds it (`saves_bounded.fold_target`) — never Cicada's own reading, which
                        # would take it out of the saves' bound.
                        if ep and ep not in first.source_episodes:
                            first.source_episodes.append(ep)
                    else:
                        # G179: the person's own words (or Cicada's reading) back it too — no longer only theirs.
                        first.observer = "agent"
                first.expected_end = first.expected_end or expected_end
                continue
            claim = Claim(
                id=cid,
                text=f"{source} {raw_label} {target}",
                subject=subject,
                predicate=predicate,
                object=obj,
                object_kind="node",
                observer=observer,
                context="general",
                # A relation Stage 2's judge inferred from two descriptions (`entity_relations`, review of #545) is an
                # inference, never something a conversation stated: the vocabulary's ``abductive``.
                epistemic=str(rel.get("epistemic")) if rel.get("epistemic") in _INFERRED else "explicit",
                source_trust="agent_extracted",
                confidence=float(rel.get("confidence", 0.6) or 0.6),
                valid_from=valid_from or None,
                source_episodes=[ep] if ep else [],
                origin=origin,
                evidence=rel_evidence,
                expected_end=expected_end,
                session_ids=list(sessions),
                reactions=clean_reactions(rel.get("reactions")),
                **_fact_class_kwargs(rel),
            )
            # The pre-normalization label (for the Stage-3 normalization audit).
            setattr(claim, "predicate_raw", raw_label)
            # G289: the words say this took something's place; carried to `replaced_relations.plan`, never stored.
            setattr(claim, "replaces", "" if hit is not None else replaced_relations.note_of(rel))
            at = str(rel.get("at", "") or "").strip()
            if at and depends_on(predicate):
                # W7: the organisation a working relationship belongs to — Stage 3 ties it to that job's claim.
                setattr(claim, "premise_at", to_id(at))
            by_id[cid] = claim
            claims.append(claim)
            if extraction.get(SAVED_KEY) and observer.startswith("external:"):
                from_saves.add(cid)
        for value in extraction.get("values", []) or []:
            claim = _value_claim(value, episode_id, origin, to_id)
            if claim is None:
                continue
            claim.session_ids = list(sessions)
            setattr(claim, "replaces", replaced_relations.note_of(value))
            if claim.id in by_id:
                first = by_id[claim.id]
                for ev in claim.evidence:
                    if ev not in first.evidence:
                        first.evidence.append(ev)
                continue
            by_id[claim.id] = claim
            claims.append(claim)
    return claims


def _value_claim(value: dict, episode_id: str, origin: str, to_id: Callable[[str], str]):
    """One stated value (``values[]``, 2026-10-17) as a literal claim on its entity: predicate
    ``claims.value_predicate(attribute)``, object the value as stated. A value predicate is single-valued
    (``claims.is_value_claim``), so a later value of the same thing supersedes the earlier one in Stage 3 instead of
    sitting beside it in prose — the LongMemEval knowledge-update misses of 2026-10-17 had no claim to supersede."""
    from api.services.claims import Claim, Evidence, clean_reactions, value_predicate

    entity = str(value.get("entity", "") or "").strip()
    attribute = str(value.get("attribute", "") or "").strip()
    stated = " ".join(str(value.get("value", "") or "").split())
    # Ruling 55: a number is a fact of its own, not a value one later value replaces (a person has several).
    predicate = "phone" if value.get("number_token") else value_predicate(attribute)
    if not entity or not predicate or not stated or len(stated) > 120:
        return None
    subject = str(value.get("source_page") or "") or to_id(entity)
    if not subject:
        return None
    ep = str(value.get("source_episode", "") or episode_id)
    valid_from = _claim_date(value.get("source_episode_timestamp"), ep)
    raw_observer = str(value.get("observer") or "")
    return Claim(
        id=_emit_claim_id(subject, predicate, stated, valid_from),
        text=f"{entity} {attribute}: {stated}",
        subject=subject, predicate=predicate, object=stated, object_kind="literal",
        observer=raw_observer if raw_observer.startswith("external:") else "agent",
        context="general", epistemic="explicit", source_trust="agent_extracted", confidence=0.6,
        valid_from=valid_from or None, source_episodes=[ep] if ep else [], origin=origin,
        evidence=[Evidence.from_dict(e) for e in (value.get("evidence") or []) if isinstance(e, dict)],
        reactions=clean_reactions(value.get("reactions")),
        **_fact_class_kwargs(value),
    )


def _fact_class_kwargs(item: dict) -> dict:
    """ROR-129: the extraction model's class for one fact (any of the four, any language), or nothing."""
    from api.services import decay_policy

    cls = decay_policy.fact_class_proposal(item.get("fact_class"))
    # Read by the model either way: no class is its "active, the default" (ruling 94), so the fact fades by its page's
    # class, which on a page that never fades is ``active`` (`decay_policy.fact_class`).
    return {"decay_class": cls.value if cls is not None else None, "class_by": "model"}


def _slug_label(label: str) -> str:
    import re

    s = (label or "").strip().lower()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"[^a-z0-9\-]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s or "relates-to"
