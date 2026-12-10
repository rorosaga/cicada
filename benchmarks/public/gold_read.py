"""Read a question set blind: answer from the conversation, write it down, and only then see the gold.

The protocol is ``gold_changes/README.md``. One *reader* is one pass over a whole set, in its own order, by fresh
``claude -p`` sessions on the plan (safe mode, no settings, no MCP; its file tools see only the sitting's own folder).
A *sitting* is a LoCoMo conversation with ten of its questions, or one LongMemEval question. Each has two steps in one
session: ``answer`` (the prompt holds no gold) and ``check`` (the gold, shown only once the first answer is on disk).

    python -m benchmarks.public.gold_read read --cache <cache> --set locomo-200 --reader a --out <private folder>
    python -m benchmarks.public.gold_read pairs --cache <cache> --set locomo-200 --out <private folder>

``pairs`` lists every question on which either reader asked for a change, with the mechanical checks (quotes word for
word, the searches each session really made); ``join`` writes the changes both asked for, and refuses the rest. Nothing
here reads a system's answer. Standard library only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from benchmarks.public import datasets

HERE = Path(__file__).resolve().parent
CHANGES = HERE / "gold_changes"
SETS = ("locomo-200", "longmemeval-s-100")
KINDS = ("keep", "wrong_value", "wrong_date", "several_right", "not_answerable")
QUESTIONS_PER_SITTING = 10


def load_set(name: str, cache: Path) -> list[dict]:
    """The set's units, as the arena asks them."""
    if name == "locomo-200":
        return datasets.select(datasets.load_units("locomo", cache), units_limit=5, limit=40,
                               skip_categories=("adversarial",))
    ids = (CHANGES / f"{name}.ids").read_text(encoding="utf-8").split()
    return datasets.select(datasets.load_units("longmemeval-s", cache), only=ids)


# --------------------------------------------------------------------------------------------------------------- #
# What a reader is given
# --------------------------------------------------------------------------------------------------------------- #

def _when(iso: str) -> str:
    return datetime.fromisoformat(iso).strftime("%a %d %b %Y %H:%M")


def turns(unit: dict) -> dict[str, dict]:
    """Every turn under the label a reader cites it by: LoCoMo's own dialogue id, or ``S<session>:T<turn>`` in date
    order for LongMemEval (its session ids would give the marked ones away)."""
    out: dict[str, dict] = {}
    names = {"user": (unit.get("owner") or {}).get("name") or "user",
             "other": (unit.get("other") or {}).get("name") or "other", "assistant": "assistant"}
    for n, s in enumerate(unit["sessions"], 1):
        for i, t in enumerate(s["turns"], 1):
            label = t.get("dia_id") or f"S{n:03d}:T{i}"
            out[label] = {"session": n, "source": s["source_id"].split(":", 2)[-1], "index": i - 1,
                          "when": s["date"], "speaker": names[t["speaker"]], "text": t["text"]}
    return out


def transcript(unit: dict, *, sessions: set[int] | None = None) -> str:
    """The conversation as plain text, each line carrying its turn's label so a search hit says where it is."""
    lines, last = [], None
    for label, t in turns(unit).items():
        if sessions is not None and t["session"] not in sessions:
            continue
        if t["session"] != last:
            lines.append(f"\n=== session {t['session']} · {_when(t['when'])} ===")
            last = t["session"]
        for part in t["text"].splitlines():
            if part.strip():
                lines.append(f"[{label} {t['when'][:10]} {t['speaker']}] {part.strip()}")
    return "\n".join(lines).strip() + "\n"


def sittings(units: list[dict], reader: str) -> list[dict]:
    """The reader's own order: questions shuffled inside a conversation, sittings shuffled over the set."""
    rng = random.Random(f"gold-{reader}")
    out = []
    for u in units:
        qs = list(u["questions"])
        rng.shuffle(qs)
        for i in range(0, len(qs), QUESTIONS_PER_SITTING):
            name = u["unit_id"] if len(qs) == 1 else f"{u['unit_id']}-{i // QUESTIONS_PER_SITTING + 1}"
            out.append({"name": name, "unit": u, "questions": qs[i:i + QUESTIONS_PER_SITTING]})
    rng.shuffle(out)
    return out


ANSWER_PROMPT = """You are reading a conversation to answer questions about it, as carefully as you can. Nobody will \
see a draft: take the time you need.

{given}

Rules
- Answer only from the conversation's words. Work out relative dates ("last Friday", "two weeks ago") from the date of \
the session they were said in, and check the arithmetic. A photo is only what its caption says.
- For a question that asks for a judgement ("would they likely..."), give the judgement the conversation supports best.
- For a count or a list, find every item and cite each one.
- If the conversation gives more than one right answer, put the best one in `answer` and the others in `other_answers`.
- If it does not say, or the question assumes something the conversation contradicts, set `answerable` to "no" and say \
what is missing in `answer`.
- Use Grep on {file} for EVERY question, with several different words (synonyms, the thing's other names), before you \
settle a count, a list or a "no". Put every word or pattern you searched in `searched`.
- Cite the turns you rely on: the label in brackets and the exact words, copied character for character.

{questions}

Return one entry per question."""

GIVEN_LOCOMO = """The whole conversation between {a} and {b} is below; it is also in the file conversation.txt, to \
search. The questions are asked just after the last session.

<conversation>
{text}</conversation>"""

GIVEN_LME = """A person's whole chat history with an assistant is in the file history.txt ({n} sessions; too long to \
read whole, so search it). Some sessions were marked as likely to matter and are below in full. The marks can be wrong \
or incomplete: something said in another session can matter just as much. The question is asked on {asked}.

<marked_sessions>
{text}</marked_sessions>"""

CHECK_PROMPT = """Your answers are saved. Here is the reference answer of each question, written by somebody else. Some \
reference answers are wrong. Compare each with the conversation, not with your own answer: your answer can be the wrong \
one, so look again at the turns before you decide.

{golds}

For each question give one `verdict`:
- "keep": the reference is right, or close enough that a person with the right answer would be marked right and one with \
a wrong answer would be marked wrong. Less or more detail, other wording, or a fuzzier date that contains the right one \
are all "keep".
- "wrong_value": the conversation's words contradict the reference, or it names something the conversation does not \
support. Give the right answer in `corrected`.
- "wrong_date": the reference gets a date or a length of time wrong (bad arithmetic, the session's date instead of the \
event's). Give the right one in `corrected`.
- "several_right": the reference is right, but the conversation gives at least one other answer that fits the question \
just as well, and somebody giving that one would be marked wrong. Put each in `also_accepted`.
- "not_answerable": the conversation does not say, or the question assumes something that is not so. If the reference \
itself says it cannot be answered and that is right, the verdict is "keep".

Rules
- Only the conversation's words change a reference. "My answer is also reasonable" is not a reason. A reference that is \
a judgement call stays, unless the conversation's words contradict it.
- A reference list that leaves an item out stays, unless somebody with the right answer would be marked wrong.
- Where the reference is a description of what a good reply would use, change it only if it says something about the \
person that the conversation contradicts or never says.
- If you are not sure, the verdict is "keep".
- `rests_on_absence` is true when your verdict depends on NOT having found something ("not_answerable", a lower count, \
an item that is not there). For those, run more Grep searches over the whole of {file} now, with new words, first.
- Every verdict other than "keep" needs `evidence`: turn labels and exact words, copied character for character. For \
"not_answerable", cite the nearest thing the conversation does say.

Return one entry per question."""


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_STR, _STRS = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
_CITES = {"type": "array", "items": _obj({"turn": _STR, "words": _STR})}
ANSWER_SCHEMA = _obj({"answers": {"type": "array", "items": _obj({
    "id": _STR, "answerable": {"type": "string", "enum": ["yes", "partly", "no"]}, "answer": _STR,
    "other_answers": _STRS, "evidence": _CITES, "searched": _STRS})}})
CHECK_SCHEMA = _obj({"checks": {"type": "array", "items": _obj({
    "id": _STR, "verdict": {"type": "string", "enum": list(KINDS)}, "corrected": _STR, "also_accepted": _STRS,
    "reason": _STR, "evidence": _CITES, "rests_on_absence": {"type": "boolean"}, "searched": _STRS})}})


def answer_prompt(sitting: dict) -> str:
    """The first step's prompt. It is built from the question texts alone: no gold, no evidence turns, no category."""
    unit = sitting["unit"]
    qs = "\n".join(f"{i}. [{i}] {q['question']}" for i, q in enumerate(sitting["questions"], 1))
    if unit["dataset"] == "locomo":
        given = GIVEN_LOCOMO.format(a=unit["owner"]["name"], b=unit["other"]["name"], text=transcript(unit))
    else:
        q = unit["questions"][0]
        marked = {n for n, s in enumerate(unit["sessions"], 1) if s["source_id"].split(":", 2)[-1] in q["evidence"]}
        given = GIVEN_LME.format(n=len(unit["sessions"]), asked=_when(q["question_date"]),
                                 text=transcript(unit, sessions=marked) if marked else "(none were marked)\n")
    return ANSWER_PROMPT.format(given=given, file=text_file(unit),
                                questions="Questions (use the number in brackets as `id`)\n" + qs)


def check_prompt(sitting: dict) -> str:
    golds = "\n".join(f"[{i}] {q['question']}\n    reference: {q['answer']}"
                      for i, q in enumerate(sitting["questions"], 1))
    return CHECK_PROMPT.format(golds=golds, file=text_file(sitting["unit"]))


def text_file(unit: dict) -> str:
    return "conversation.txt" if unit["dataset"] == "locomo" else "history.txt"


# --------------------------------------------------------------------------------------------------------------- #
# One sitting
# --------------------------------------------------------------------------------------------------------------- #

def _claude(prompt: str, schema: dict, folder: Path, log: Path, model: str, resume: str = "") -> tuple[dict, str]:
    cmd = ["claude", "-p", "--output-format", "stream-json", "--verbose", "--restricted", "--safe-mode",
           "--strict-mcp-config", "--setting-sources", "", "--disable-slash-commands", "--permission-mode", "dontAsk",
           "--tools", "Read,Grep", "--allowedTools", "Read,Grep", "--model", model, "--effort", "high",
           "--json-schema", json.dumps(schema)]
    if resume:
        cmd += ["--resume", resume]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC", "AI_AGENT", "CICADA"))}
    env.update(CICADA_CAPTURE="off", CICADA_RECALL="off")
    run = subprocess.run(cmd, input=prompt, text=True, capture_output=True, cwd=folder, env=env, timeout=3600, check=False)
    log.write_text(run.stdout, encoding="utf-8")
    events = [json.loads(line) for line in run.stdout.splitlines() if line.startswith("{")]
    result = next((e for e in reversed(events) if e.get("type") == "result"), {})
    data = result.get("structured_output")
    if result.get("is_error") or not data:
        raise RuntimeError(f"{str(result.get('result') or run.stderr)[:300]}")
    return data, result["session_id"]


def searches(log: Path) -> list[str]:
    """Every pattern the session really gave Grep, from its tool log."""
    out = []
    for line in log.read_text(encoding="utf-8").splitlines() if log.is_file() else []:
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("type") != "assistant":
            continue
        for block in event["message"].get("content") or []:
            if block.get("type") == "tool_use" and block.get("name") == "Grep":
                out.append(str(block["input"].get("pattern") or ""))
    return out


def room(out: Path, name: str) -> Path:
    """The folder a sitting works in. The reader sees its path, so the path says nothing: not the question's id (a
    LongMemEval id ending in "_abs" gives the answer away), not what the reading is for, not that there are two readers."""
    return Path(tempfile.gettempdir()) / "reading" / hashlib.sha256(f"{out}/{name}".encode()).hexdigest()[:12]


def sit(sitting: dict, out: Path, model: str) -> str:
    """Both steps of one sitting. A finished step is never asked again; the gold prompt needs the saved answer."""
    unit, done = sitting["unit"], out / f"{sitting['name']}.json"
    saved = json.loads(done.read_text(encoding="utf-8")) if done.is_file() else {}
    n = len(sitting["questions"])
    folder = room(out, sitting["name"])
    folder.mkdir(parents=True, exist_ok=True)
    (folder / text_file(unit)).write_text(transcript(unit), encoding="utf-8")
    logs = out / "logs"
    logs.mkdir(exist_ok=True)
    if "answers" not in saved:
        data, session = _claude(answer_prompt(sitting), ANSWER_SCHEMA, folder, logs / f"{sitting['name']}.answer.jsonl",
                                model)
        saved = {"session": session, "qids": [q["qid"] for q in sitting["questions"]],
                 "answers": _by_id(data["answers"], n, sitting["name"])}
        done.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
    if "checks" not in saved:
        data, _ = _claude(check_prompt(sitting), CHECK_SCHEMA, folder, logs / f"{sitting['name']}.check.jsonl", model,
                          resume=saved["session"])
        saved["checks"] = _by_id(data["checks"], n, sitting["name"])
        done.write_text(json.dumps(saved, indent=1, ensure_ascii=False), encoding="utf-8")
    return sitting["name"]


def _by_id(rows: list[dict], n: int, name: str) -> list[dict]:
    by = {int(re.sub(r"\D", "", r["id"]) or 0): r for r in rows}
    if sorted(by) != list(range(1, n + 1)):
        raise RuntimeError(f"{name}: asked {n} questions, got entries {sorted(by)}")
    return [by[i] for i in range(1, n + 1)]


def read_cmd(args) -> int:
    out = args.out / args.set / f"reader-{args.reader}"
    out.mkdir(parents=True, exist_ok=True)
    todo = sittings(load_set(args.set, args.cache), args.reader)
    todo = todo[:args.first] if args.first else todo
    failed = 0

    def one(s):
        try:
            return sit(s, out, args.model), None
        except Exception as exc:  # noqa: BLE001 — one bad sitting never stops the others; a re-run retries it
            return s["name"], f"{type(exc).__name__}: {exc}"[:300]

    with ThreadPoolExecutor(args.concurrency) as pool:
        for name, err in pool.map(one, todo):
            if err:
                failed += 1
                print(f"{name}: {err}", flush=True)
    print(f"{args.set} reader {args.reader}: {len(todo) - failed}/{len(todo)} sittings done", flush=True)
    return 1 if failed else 0


# --------------------------------------------------------------------------------------------------------------- #
# The two readers side by side
# --------------------------------------------------------------------------------------------------------------- #

def _squash(text: str) -> str:
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return " ".join(text.split()).lower()


def bad_quotes(evidence: list[dict], known: dict[str, dict]) -> list[str]:
    """The cited turns that do not exist or do not hold the quoted words (an ellipsis splits a quote in parts)."""
    bad = []
    for c in evidence:
        label = c["turn"].strip("[] ").split(" ")[0]
        text = _squash(known[label]["text"]) if label in known else None
        parts = [p for p in re.split(r"\.\.\.|…", c["words"]) if p.strip()]
        if text is None or not all(_squash(p) in text for p in parts):
            bad.append(c["turn"])
    return bad


def reader_rows(units: list[dict], out: Path) -> dict[str, dict]:
    """One reader's finished questions: the answer, the check, the searches its sitting made, the failed quotes."""
    known = {q["qid"]: turns(u) for u in units for q in u["questions"]}
    rows = {}
    for path in sorted(out.glob("*.json")):
        saved = json.loads(path.read_text(encoding="utf-8"))
        made = [searches(out / "logs" / f"{path.stem}.{step}.jsonl") for step in ("answer", "check")]
        for qid, a, c in zip(saved["qids"], saved["answers"], saved.get("checks") or []):
            rows[qid] = {"answer": a, "check": c, "searches": made[0] + made[1],
                         "bad_quotes": bad_quotes(c["evidence"], known[qid])}
    return rows


def pairs_cmd(args) -> int:
    units = load_set(args.set, args.cache)
    a, b = (reader_rows(units, args.out / args.set / f"reader-{r}") for r in ("a", "b"))
    qs = {q["qid"]: q for u in units for q in u["questions"]}
    both = [q for q in qs if q in a and q in b]
    asked = [q for q in both if a[q]["check"]["verdict"] != "keep" or b[q]["check"]["verdict"] != "keep"]
    agreed = [q for q in asked if a[q]["check"]["verdict"] != "keep" and b[q]["check"]["verdict"] != "keep"]
    print(f"{args.set}: {len(qs)} questions, {len(both)} read by both · a asked for "
          f"{sum(r['check']['verdict'] != 'keep' for r in a.values())} changes, b for "
          f"{sum(r['check']['verdict'] != 'keep' for r in b.values())} · both {len(agreed)}, one {len(asked) - len(agreed)}")
    for qid in agreed if args.agreed else asked:
        q = qs[qid]
        print(f"\n## {qid} ({q['category']}) {q['question']}\n   gold: {q['answer']}")
        for name, rows in (("a", a), ("b", b)):
            r = rows[qid]
            c = r["check"]
            print(f"   {name}: {c['verdict']} | corrected: {c['corrected']} | also: {c['also_accepted']} | absence: "
                  f"{c['rests_on_absence']} | searches: {len(r['searches'])} | bad quotes: {r['bad_quotes']}\n"
                  f"      first answer: {r['answer']['answer']}\n      reason: {c['reason']}")
            for e in c["evidence"]:
                print(f"      {e['turn']}: {e['words']}")
    return 0


def joined(q: dict, a: dict, b: dict, wording: dict, known: dict[str, dict]) -> dict:
    """One change row, from two readers who both asked for it and the joiner's wording of what they share. Refused when
    a rule of the protocol fails: the kinds differ, a quote is not in its turn, a "found nothing" was not searched."""
    checks = [a["check"], b["check"]]
    kind, other = (c["verdict"] for c in checks)
    if kind != other or kind == "keep":
        raise ValueError(f"{q['qid']}: the readers differ ({kind}, {other}); the original stays")
    if a["bad_quotes"] or b["bad_quotes"]:
        raise ValueError(f"{q['qid']}: a quote is not in its turn")
    # What each reader says it searched for this question, kept only where its session's tool log really holds it.
    words = {name: [w for w in dict.fromkeys(r["answer"]["searched"] + r["check"]["searched"])
                    if any(w.lower() in p.lower() for p in r["searches"])] for name, r in (("a", a), ("b", b))}
    absence = any(c["rests_on_absence"] for c in checks)
    if not all(words.values()):
        raise ValueError(f"{q['qid']}: a reader's searches are not in its tool log")
    evidence = []
    for cite in checks[0]["evidence"] + checks[1]["evidence"]:
        label = cite["turn"].strip("[] ").split(" ")[0]
        if label not in {e["turn"] for e in evidence}:
            at = {} if known[label]["source"].startswith("session-") else {
                "session": known[label]["source"], "index": known[label]["index"]}
            evidence.append({"turn": label, **at, "words": cite["words"]})
    return {"qid": q["qid"], "question": q["question"], "original": q["answer"], "kind": kind,
            "corrected": wording.get("corrected", ""), "also_accepted": wording.get("also_accepted", []),
            "reason": checks[0]["reason"], "evidence": evidence, "rests_on_absence": absence, "searched": words,
            "readers": {n: {"corrected": c["corrected"], "also_accepted": c["also_accepted"]}
                        for n, c in zip("ab", checks)}}


def join_cmd(args) -> int:
    units = load_set(args.set, args.cache)
    a, b = (reader_rows(units, args.out / args.set / f"reader-{r}") for r in ("a", "b"))
    wording = json.loads(args.wording.read_text(encoding="utf-8"))
    rows = [joined(q, a[q["qid"]], b[q["qid"]], wording[q["qid"]], turns(u))
            for u in units for q in u["questions"] if q["qid"] in wording]
    path = CHANGES / f"{args.set}.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(f"{path.name}: {len(rows)} changes")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("read", read_cmd), ("pairs", pairs_cmd), ("join", join_cmd)):
        p = sub.add_parser(name)
        p.add_argument("--cache", type=lambda s: Path(s).expanduser() / "data", required=True)
        p.add_argument("--set", choices=SETS, required=True)
        p.add_argument("--out", type=lambda s: Path(s).expanduser().absolute(), required=True)
        p.set_defaults(fn=fn)
        if name == "read":
            p.add_argument("--reader", choices=("a", "b"), required=True)
            p.add_argument("--model", default="claude-opus-5-5")
            p.add_argument("--concurrency", type=int, default=4)
            p.add_argument("--first", type=int, help="only the reader's first N sittings")
        elif name == "join":
            p.add_argument("--wording", type=Path, required=True, help="{qid: {corrected | also_accepted}}: the changes "
                           "to write, each worded as what both readers asked for")
        else:
            p.add_argument("--agreed", action="store_true", help="only the questions both readers would change")
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
