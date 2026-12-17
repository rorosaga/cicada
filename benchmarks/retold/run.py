"""Count the times the person told an assistant something Cicada already held (G274). README.md says what counts.

    python -m benchmarks.retold.run held   --bank COPY --out DIR
    python -m benchmarks.retold.run turns  --bank COPY --out DIR --since 2026-10-07
    python -m benchmarks.retold.run tells  --out DIR --owner NAME [--workers 4] [--sample N]
    python -m benchmarks.retold.run match  --out DIR --owner NAME
    python -m benchmarks.retold.run check  --out DIR --owner NAME
    python -m benchmarks.retold.run report --out DIR
    python -m benchmarks.retold.run sheet  --out DIR --verdict same --n 30

``--out`` holds the person's words: it must be outside every git checkout. ``report`` prints counts and nothing else.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
import threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path

from benchmarks.retold import held as held_mod, judge, turns as turns_mod

TELLS_BATCH, TELLS_CHARS = 10, 12_000
HELD_BATCH = 4
CANDIDATES, NOTES, SAID = 14, 4, 3
ATTEMPTS = 3


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _day_start(day: str) -> int:
    return int(datetime.combine(date.fromisoformat(day), datetime.min.time()).timestamp())


def check_out(out: Path) -> Path:
    """The folder for the person's words. Never inside a git checkout, so nothing of theirs can be committed."""
    out = Path(out).expanduser().resolve()
    if any((p / ".git").exists() for p in (out, *out.parents)):
        raise SystemExit(f"{out} is inside a git checkout: pick a folder outside every repository")
    out.mkdir(parents=True, exist_ok=True)
    return out


def check_bank(bank: Path, live: Path | None = None) -> Path:
    """A copy, never the bank the app serves: the live one lies under ``memory`` in a checkout, or where the settings say."""
    bank = Path(bank).expanduser().resolve()
    if not (bank / ".git").exists() or not (bank / "episodes").is_dir():
        raise SystemExit(f"{bank} is not a bank with its history")
    if live is None:
        from api.config import Settings

        live = Path(Settings().memory_path)
    live = live.expanduser().resolve()
    if bank == live or live in bank.parents or "memory" in bank.parts:
        raise SystemExit("this is the live bank: copy it first (README.md)")
    return bank


def _many(jobs: list, work, workers: int) -> None:
    done, lock = Counter(), threading.Lock()

    def one(job):
        ok = work(job)
        with lock:
            done["ok" if ok else "failed"] += 1
            n = sum(done.values())
            if n % 25 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} calls, {done['failed']} failed", flush=True)

    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, jobs))


def _ask(model, prompt: str, read):
    """The reply read by ``read``, asked again when it can't be; ``None`` after :data:`ATTEMPTS`."""
    for _ in range(ATTEMPTS):
        try:
            return read(model(prompt))
        except Exception as exc:  # noqa: BLE001 — the kind only: an engine's message can carry the prompt
            print(f"retry: {type(exc).__name__}", file=sys.stderr, flush=True)
    return None


def batches(rows: list[dict], size: int, chars: int | None = None) -> list[list[dict]]:
    out: list[list[dict]] = []
    used = 0
    for r in rows:
        n = len(r.get("text", "")) + len(r.get("before", ""))
        if not out or len(out[-1]) == size or (chars and used + n > chars):
            out.append([])
            used = 0
        out[-1].append(r)
        used += n
    return out


def tells(out: Path, owner: str, model, *, workers: int, sample: int | None = None, seed: int = 1) -> None:
    rows = _rows(out / "turns.jsonl")
    if sample:
        rows = sorted(random.Random(seed).sample(rows, min(sample, len(rows))), key=lambda r: (r["when"], r["key"]))
    done = {r["key"] for r in _rows(out / "read.jsonl")}
    todo = batches([r for r in rows if r["key"] not in done], TELLS_BATCH, TELLS_CHARS)
    lock = threading.Lock()

    def work(batch):
        got = _ask(model, judge.tells_prompt(owner, batch), lambda reply: judge.read_tells(reply, batch))
        if got is None:
            return False
        told, agent, dropped = got
        with lock, open(out / "told.jsonl", "a", encoding="utf-8") as fh, \
                open(out / "read.jsonl", "a", encoding="utf-8") as done_fh:
            for s in told:
                t = batch[s["turn"]]
                if s["turn"] not in agent:
                    key = hashlib.sha256(f"{t['key']}|{s['quote']}|{s['fact']}".encode()).hexdigest()[:16]
                    fh.write(judge.dumps({"key": key, "turn": t["key"], "episode": t["episode"], "when": t["when"],
                                          "session": t["session"], "assistant": t["assistant"], "fact": s["fact"],
                                          "quote": s["quote"], "kind": s["kind"]}) + "\n")
            for i, t in enumerate(batch):
                done_fh.write(judge.dumps({"key": t["key"], "not_typed": i in agent,
                                           "dropped": dropped if i == 0 else 0}) + "\n")
        return True

    _many(todo, work, workers)


def candidates(told: list[dict], ledger: "held_mod.Held", notes: "held_mod.Held", touches: dict[str, list[int]], same_session: dict) -> None:
    """Give every statement what Cicada held then: claims, agents' saved notes, and what the person had told in an earlier captured
    conversation (held there word for word, whether or not Sleep had made a claim of it)."""
    earlier = []
    for t in told:
        kept = next((w for w in touches.get(t["episode"], ()) if w >= t["when"]), None)
        if kept is not None:
            earlier.append(held_mod.Stretch(page=f"told in {t['episode']}", id=t["key"], text=t["fact"], since=kept,
                                            first=kept, sources=[t["episode"]],
                                            sessions=[t["session"]] if t["session"] else []))
    said = held_mod.Held(earlier)
    for t in told:
        own = same_session.get(t["session"]) or {t["episode"]}
        t["candidates"] = [
            {"tier": name, "page": s.page, "id": s.id, "text": s.text, "first": s.first}
            for name, index, limit in (("claim", ledger, CANDIDATES), ("note", notes, NOTES), ("conversation", said, SAID))
            for s in index.search(t["fact"] + " " + t["quote"], t["when"], episodes=own, session=t["session"], limit=limit)]


def match(out: Path, owner: str, model, *, workers: int) -> None:
    told = _rows(out / "told.jsonl")
    sessions: dict[str, set[str]] = defaultdict(set)
    for r in _rows(out / "turns.jsonl"):
        if r["session"]:
            sessions[r["session"]].add(r["episode"])
    candidates(told, held_mod.Held(held_mod.load(out / "held.jsonl")),
               held_mod.Held(held_mod.load(out / "notes.jsonl")),
               json.loads((out / "touches.json").read_text()), sessions)
    done = {r["key"] for r in _rows(out / "matched.jsonl")}
    todo = batches([t for t in told if t["key"] not in done], HELD_BATCH)
    lock = threading.Lock()

    def work(batch):
        got = _ask(model, judge.held_prompt(owner, batch), lambda reply: judge.read_held(reply, batch))
        if got is None:
            return False
        with lock, open(out / "matched.jsonl", "a", encoding="utf-8") as fh:
            for t, answer in zip(batch, got):
                if answer["verdict"] != "unread":
                    fh.write(judge.dumps({**t, "verdict": answer["verdict"],
                                          "notes": [t["candidates"][k] for k in answer["notes"]]}) + "\n")
        return True

    _many(todo, work, workers)


def check(out: Path, owner: str, model, *, workers: int) -> None:
    """The matches read again with the whole message in view (``judge.CHECK``): only those that hold are counted."""
    text = {t["key"]: t for t in _rows(out / "turns.jsonl")}
    done = {r["key"] for r in _rows(out / "checked.jsonl")}
    cases = [{**r, "text": text[r["turn"]]["text"], "before": text[r["turn"]]["before"]}
             for r in _rows(out / "matched.jsonl") if r["verdict"] == "same" and r["key"] not in done]
    lock = threading.Lock()

    def work(batch):
        got = _ask(model, judge.check_prompt(owner, batch), lambda reply: judge.read_check(reply, batch))
        if got is None:
            return False
        with lock, open(out / "checked.jsonl", "a", encoding="utf-8") as fh:
            for c, answer in zip(batch, got):
                fh.write(judge.dumps({"key": c["key"], **answer}) + "\n")
        return True

    _many(batches(cases, HELD_BATCH), work, workers)


def checked(out: Path) -> list[dict]:
    """The matches as counted: one the check refused is ``mentioned`` (used, not explained) or ``near`` (not really held)."""
    said = {r["key"]: r for r in _rows(out / "checked.jsonl")}
    rows = _rows(out / "matched.jsonl")
    for r in rows:
        if r["verdict"] == "same":
            c = said.get(r["key"])
            r["verdict"] = "unchecked" if c is None else "near" if not c["held"] else "same" if c["explains"] else "mentioned"
    return rows


def tier(row: dict) -> str | None:
    """What held it: a ``claim`` on a page, else an agent's saved ``note``, else only an earlier ``conversation``."""
    if row["verdict"] != "same":
        return None
    return next(name for name in ("claim", "note", "conversation") if any(n["tier"] == name for n in row["notes"]))


def kept(row: dict) -> bool:
    """Held where Cicada hands it out by itself (a claim or a note), not only somewhere in the conversations."""
    return tier(row) in ("claim", "note")


def summary(read: list[dict], turns: list[dict], rows: list[dict]) -> dict:
    """The counts. A fact repeated inside one conversation is one re-telling."""
    typed = {r["key"] for r in read if not r["not_typed"]}
    turns = [t for t in turns if t["key"] in typed]
    messages = {t["key"].split(".")[0] for t in turns}
    hits, seen = [], set()
    for r in sorted(rows, key=lambda r: (r["when"], r["key"])):
        if tier(r) and r["turn"] in typed:
            ids = {(n["page"], n["id"]) for n in r["notes"]}
            where = r["session"] or r["episode"]
            if any((where, i) in seen for i in ids):
                continue
            seen |= {(where, i) for i in ids}
            hits.append(r)
    told = [r for r in rows if r["turn"] in typed]

    def block(ts: list[dict], rs: list[dict], hs: list[dict]) -> dict:
        n = len({t["key"].split(".")[0] for t in ts})
        held = [h for h in hs if kept(h)]
        with_hit = {h["turn"].split(".")[0] for h in held}
        return {"messages": n, "told": len(rs), "retold": len(held), "from_a_note": sum(tier(h) == "note" for h in held),
                "retold_conversation_only": len(hs) - len(held),
                "messages_with_a_retold_fact": len(with_hit),
                "per_100_messages": round(100 * len(with_hit) / n, 2) if n else None,
                "share_of_told": round(len(held) / len(rs), 3) if rs else None}

    def split(key) -> dict:
        groups = sorted({key(t) for t in turns})
        return {g: block([t for t in turns if key(t) == g], [r for r in told if key(r) == g],
                         [h for h in hits if key(h) == g]) for g in groups}

    def week(r: dict) -> str:
        d = date.fromtimestamp(r["when"])
        return (d - timedelta(days=d.weekday())).isoformat()

    ages = sorted((h["when"] - min(n["first"] for n in h["notes"] if n["tier"] != "conversation")) / 86400
                  for h in hits if kept(h))
    return {"all": block(turns, told, hits), "by_week": split(week), "by_assistant": split(lambda r: r["assistant"]),
            "by_kind": {k: sum(1 for h in hits if kept(h) and h["kind"] == k)
                        for k in ("fact", "decision", "preference")},
            "verdicts": dict(Counter(r["verdict"] for r in told)),
            "days_held_median": round(ages[len(ages) // 2], 1) if ages else None,
            "not_typed": len({r["key"].split(".")[0] for r in read if r["not_typed"]}), "messages_read": len(messages)}


def sheet(out: Path, verdict: str, n: int, seed: int) -> Path:
    """A random sample to read by hand: each row's words beside what was held, to be marked ``right: true|false``."""
    rows = [r for r in checked(out) if (kept(r) if verdict == "same" else r["verdict"] == verdict)]
    text = {t["key"]: t for t in _rows(out / "turns.jsonl")}
    path = out / f"sheet-{verdict}-{seed}.jsonl"
    with open(path, "w", encoding="utf-8") as fh:
        for r in random.Random(seed).sample(rows, min(n, len(rows))):
            fh.write(judge.dumps({"key": r["key"], "day": date.fromtimestamp(r["when"]).isoformat(), "fact": r["fact"],
                                  "kind": r["kind"], "message": text[r["turn"]]["text"], "held": r["notes"] or r["candidates"],
                                  "right": None}) + "\n")
    return path


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("step", choices=("held", "turns", "tells", "match", "check", "report", "sheet"))
    p.add_argument("--bank", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--owner", default="the person")
    p.add_argument("--since", default=None)
    p.add_argument("--until", default=None)
    p.add_argument("--model", default=None, help="haiku for tells and match, sonnet for check, unless named")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--sample", type=int, default=None)
    p.add_argument("--verdict", default="same", choices=("same", "mentioned", "near", "changed", "part", "no"))
    p.add_argument("--n", type=int, default=30)
    p.add_argument("--seed", type=int, default=1)
    a = p.parse_args(argv)
    out = check_out(a.out)
    if a.step in ("held", "turns"):
        if not a.bank:
            p.error("--bank is needed here")
        bank = check_bank(a.bank)
    if a.step == "held":
        n = held_mod.dump(held_mod.read(bank, progress=lambda m: print(m, flush=True)), out / "held.jsonl")
        notes = held_mod.dump(held_mod.read_notes(bank), out / "notes.jsonl")
        (out / "touches.json").write_text(json.dumps(held_mod.episode_touches(bank)))
        print(json.dumps({"stretches": n, "notes": notes}))
    elif a.step == "turns":
        rows, count = turns_mod.read(bank, since=_day_start(a.since) if a.since else 0,
                                     until=_day_start(a.until) if a.until else None)
        with open(out / "turns.jsonl", "w", encoding="utf-8") as fh:
            for t in rows:
                fh.write(judge.dumps({**asdict(t), "key": t.key}) + "\n")
        print(json.dumps({"messages": len({(t.episode, t.number) for t in rows}), "pieces": len(rows),
                          "by_assistant": Counter(t.assistant for t in rows), "left_out": count.left_out}))
    elif a.step == "tells":
        tells(out, a.owner, judge.plan_model(a.model or "haiku"), workers=a.workers, sample=a.sample, seed=a.seed)
    elif a.step == "match":
        match(out, a.owner, judge.plan_model(a.model or "haiku"), workers=a.workers)
    elif a.step == "check":
        check(out, a.owner, judge.plan_model(a.model or "sonnet"), workers=a.workers)
    elif a.step == "sheet":
        print(sheet(out, a.verdict, a.n, a.seed))
    else:
        print(json.dumps(summary(_rows(out / "read.jsonl"), _rows(out / "turns.jsonl"), checked(out)),
                         indent=1))


if __name__ == "__main__":
    main()
