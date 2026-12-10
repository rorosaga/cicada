"""What a model is asked: what does this message tell the assistant, did Cicada already hold it, and is that so.

A small model reads every message and every candidate. Its "yes, held" answers are then checked by a larger one with the
whole message in view, because the small one takes a thing used in a request for a thing explained.

Answers are checked without a model where they can be: a statement needs a verbatim quote from the message, and a
match needs the id of a claim that was offered. An answer that fails its check is dropped and counted.
"""
from __future__ import annotations

import json
from datetime import date

TELLS = """You read messages a person typed to an AI assistant. List what each message TELLS the assistant that would \
still be worth knowing in a different conversation weeks later: facts about the person, their life, people, projects, \
tools, plans and decisions, and standing preferences or rules for how to work with them.

The person has to SAY it. Leave out, always:
- what you can only infer from a request: "can you look in my repo" does not tell that they have a repo
- what they ask for now: a task, a question, an instruction or a choice that only concerns this piece of work
- reactions to what the assistant just did, bug reports and the state of this moment ("the button is too big", "it failed")
- a name that only appears inside a request: it is told only if the message explains something about it
- general knowledge, and anything the person is asking rather than stating
- text the person did not write themselves: logs, articles, a report, instructions written by another AI agent
Most messages tell nothing lasting: return nothing for those. Do not guess and do not stretch.

Make ONE point per entry, in as few words as it takes, and split a sentence that makes two: "I'm in Spain and use an \
iPhone" is two entries. For each:
- "m": the message's number
- "fact": one short sentence that stands alone, naming who and what it is about. The person is "{owner}". Leave out \
details, reasons and mood that are not the point.
- "quote": the words of the message it rests on, copied exactly, at most 25 words
- "kind": "fact", "decision" or "preference" ("preference": a standing wish for how assistants work with them, or a taste)
Also list in "not_typed" the numbers of messages that read as written by an AI agent or a script rather than typed or \
dictated by a person (a formatted brief, a status report, "You are worker X").

Answer with JSON only: {{"told": [{{"m": 1, "fact": "...", "quote": "...", "kind": "fact"}}], "not_typed": []}}

{messages}"""

HELD = """An AI assistant was told each STATEMENT below by {owner}. Under each are notes a memory system already held at \
that moment. Decide whether the notes already said it, so that {owner} would not have needed to say it again.

Read the notes as terse records: "{owner} uses Hex" and "Hex used by {owner}" say the same as "I use Hex". Notes may be \
taken together. Judge only the statement's point, not its wording.
- "same": the notes say it. An assistant that had read only these notes would already know it. List the notes that say it, \
and only those.
- "changed": a note gives a different or older value for the same thing.
- "part": the notes say some of it, but not its point.
- "no": the notes are about the same topic or the same names, or about something else, and do not say it.
Sharing a name or a subject is not enough for "same": point to the words that say it. Asking about a thing, trying it or \
planning it is not having, using or preferring it.

First write in "says" the words of the note that carry the statement's point, or "nothing". Then the verdict.
Answer with JSON only: {{"answers": [{{"s": 1, "says": "...", "verdict": "same", "notes": ["n3"]}}]}} with one answer per \
statement and "notes" empty unless the verdict is "same" or "changed".

{statements}"""


CHECK = """{owner} typed each MESSAGE below to an AI assistant that has a memory system. A first reader says the message \
tells the STATEMENT, and that the NOTES, held in the memory at that moment, already said it. Check both, strictly: when you are not sure, answer false.

1. "explains": does {owner} spend words to INFORM the assistant of the statement? True when a part of the message is \
there so that the assistant knows it ("her name is X", "I don't use Codex", "remember the goal is Y", "always open one \
PR per feature"), and could be left out if the assistant already knew. False when the message:
   - only uses the thing on the way to something else ("clone it to my mac", "I see two accounts in my password manager"),
   - asks about it, or decides something about the work at hand,
   - reports the state of this moment, which no memory could have known ("I'm logged in now", "he is running in the next tab"),
   - is text written for somebody else: a draft of an email, a form, a post. A sign: it addresses another reader.
2. "held": do the notes alone give the statement, with its own subject and value? Compare the dates. False when:
   - the note is about another one of the same kind: another trip, event, purchase or file, or an old one of many,
   - it is the same project or tool but another point, a plan where the statement says it is done, or done where it is a plan,
   - it is a general note where the statement is a particular, or the other way round.

First write in "why" at most 15 words. Answer with JSON only:
{{"answers": [{{"c": 1, "why": "...", "explains": true, "held": true}}]}} with one answer per case.

{cases}"""


def _loads(reply: str) -> dict:
    from api.services import json_parse

    parsed = json_parse.parse_json_object(reply or "")
    if not isinstance(parsed, dict):
        raise ValueError("not a JSON object")
    return parsed


def _squash(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def tells_prompt(owner: str, batch: list[dict]) -> str:
    parts = []
    for i, t in enumerate(batch, 1):
        before = f"(the assistant had just said: …{' '.join(t['before'].split())})\n" if t.get("before") else ""
        parts.append(f"=== MESSAGE {i} ===\n{before}{t['text']}")
    return TELLS.format(owner=owner, messages="\n\n".join(parts))


def read_tells(reply: str, batch: list[dict]) -> tuple[list[dict], list[int], int]:
    """``(statements, not typed, dropped)``, the numbers from 0. A statement with no exact quote is dropped."""
    data = _loads(reply)
    if not isinstance(data.get("told"), list):
        raise ValueError("no list of statements")
    out, dropped = [], 0
    for item in data["told"]:
        try:
            i = int(item["m"]) - 1
            fact, quote = str(item["fact"]).strip(), _squash(item["quote"]).strip(" .…\"'")
        except (KeyError, TypeError, ValueError):
            dropped += 1
            continue
        if not (0 <= i < len(batch)) or not fact or not quote or quote not in _squash(batch[i]["text"]):
            dropped += 1
            continue
        kind = item.get("kind") if item.get("kind") in ("fact", "decision", "preference") else "fact"
        out.append({"turn": i, "fact": fact, "quote": quote, "kind": kind})
    agent = [int(n) - 1 for n in data.get("not_typed") or [] if str(n).isdigit() and 0 < int(n) <= len(batch)]
    return out, agent, dropped


def held_prompt(owner: str, batch: list[dict]) -> str:
    parts = []
    for i, s in enumerate(batch, 1):
        notes = "\n".join(f"n{k} [{c['page']}] {c['text']}" for k, c in enumerate(s["candidates"], 1)) or "(none)"
        parts.append(f"=== STATEMENT {i} ===\n{s['fact']}\n(their words: \"{s['quote']}\")\nNotes held:\n{notes}")
    return HELD.format(owner=owner, statements="\n\n".join(parts))


def read_held(reply: str, batch: list[dict]) -> list[dict]:
    """One ``{verdict, notes: [candidate index]}`` per statement; ``verdict: unread`` where the reply gave none."""
    data = _loads(reply)
    if not isinstance(data.get("answers"), list):
        raise ValueError("no list of answers")
    out = [{"verdict": "unread", "notes": []} for _ in batch]
    for item in data["answers"]:
        try:
            i = int(item["s"]) - 1
            verdict = str(item["verdict"])
        except (KeyError, TypeError, ValueError):
            continue
        if not 0 <= i < len(batch) or verdict not in ("same", "changed", "part", "no"):
            continue
        ids = [int(str(n)[1:]) - 1 for n in item.get("notes") or [] if str(n)[:1] == "n" and str(n)[1:].isdigit()]
        ids = [k for k in ids if 0 <= k < len(batch[i]["candidates"])]
        if verdict == "same" and not ids:      # a match that names no note is not one
            verdict = "part"
        out[i] = {"verdict": verdict, "notes": ids}
    return out


def _day(when: int) -> str:
    return date.fromtimestamp(when).isoformat()


def check_prompt(owner: str, batch: list[dict]) -> str:
    parts = []
    for i, c in enumerate(batch, 1):
        before = f"(the assistant had just said: …{' '.join(c['before'].split())})\n" if c.get("before") else ""
        notes = "\n".join(f"- [{n['page']}, held since {_day(n['first'])}] {n['text']}" for n in c["notes"])
        parts.append(f"=== CASE {i} ===\nMESSAGE ({_day(c['when'])}):\n{before}{c['text']}\nSTATEMENT: {c['fact']}\n"
                     f"(from the words: \"{c['quote']}\")\nNOTES:\n{notes}")
    return CHECK.format(owner=owner, cases="\n\n".join(parts))


def read_check(reply: str, batch: list[dict]) -> list[dict]:
    """One ``{explains, held}`` per case. An answer missing one is asked for again, never assumed."""
    out: dict[int, dict] = {}
    for item in _loads(reply).get("answers") or []:
        if isinstance(item.get("explains"), bool) and isinstance(item.get("held"), bool):
            out[int(item["c"]) - 1] = {"explains": item["explains"], "held": item["held"]}
    if set(out) != set(range(len(batch))):
        raise ValueError("a case has no answer")
    return [out[i] for i in range(len(batch))]


def plan_model(model: str):
    """``prompt -> reply`` on the signed-in Claude plan, never a key."""
    import os

    os.environ.pop("ANTHROPIC_API_KEY", None)
    os.environ.update(CICADA_CAPTURE="off", CICADA_RECALL="off", CICADA_TELEMETRY="off")
    from api.config import Settings
    from api.services import providers

    fn = providers.resolve_llm_fn(Settings(_env_file=None, llm_mode="agent", agent_model=model), stage="judge",
                                  is_async=False)
    return lambda prompt: fn(messages=[{"role": "user", "content": prompt}]).choices[0].message.content or ""


def dumps(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False)
