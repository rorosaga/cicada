"""Run a public memory benchmark end to end through Cicada, on the person's Claude plan (standard library only).

    api/.venv/bin/python -m benchmarks.public.run prepare --cache ~/code/cicada-work/bench --dataset locomo
    api/.venv/bin/python -m benchmarks.public.run run --cache ~/code/cicada-work/bench --dataset locomo \\
        --units 1 --per-category 10                      # a small slice: one conversation, 10 questions a category
    api/.venv/bin/python -m benchmarks.public.run run --cache ~/code/cicada-work/bench --resume <run dir>   # continue
    api/.venv/bin/python -m benchmarks.public.run report --run <run dir>

``prepare`` is the only step that touches the network: the pinned dataset file (sha256-checked) and the on-device
search model into the benchmark home. ``run`` then never fetches anything (``HF_HUB_OFFLINE``), never reads the
person's bank, ``~/.cicada`` or ``api/.env``: every unit gets its own marked throwaway bank under the run folder and
a child process whose environment is built from an allowlist — ``HOME``/``CICADA_HOME`` the benchmark home,
``CICADA_MEMORY_PATH`` the unit's bank, capture/telemetry/connector/feed/logo fetches off, no provider keys,
``CICADA_LLM_MODE=agent`` (every model call a ``claude -p`` on the plan). The ``claude`` children alone find the
person's sign-in (``--claude-home``, default: this user's home folder; see ``unit.py``).

Resumable at every step: a unit that finished is skipped; a unit stopped mid-Sleep (a plan limit pauses it) continues
from its paused record; answers and judgments already written are never redone. ``--limit``/``--per-category``/
``--units`` slice deterministically (first N), so a resumed or repeated slice is the same questions.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from benchmarks.public import datasets, report
from benchmarks.system.runner import MARKER, REPO, _no_symlinks

HOME_MARKER = "_bench_home.yaml"
BANK_MARKER = "_bench.yaml"
RUN_MARKER = "_bench_run.yaml"
PATHS = ("ask", "full-context", "closed-book", "wrong-bank", "recall", "hook", "agent-recall", "agent-hook", "doors", "reach",
         "loop-raw", "loop-pages", "loop-both", "ask-loop", "turns-fused", "turns-rerank-minilm", "turns-rerank-bge",
         "picker-local", "picker-haiku", "arena-openclaw", "arena-hermes", "arena-mem0", "arena-optmem")
#: The run's settings that must match on --resume (anything else would mix two experiments in one table).
PINNED = ("dataset", "sleep_model", "disambiguation_model", "answer_model", "judge_model", "paths",
          "sleep_schedule", "batch_size", "embedding_model", "units", "only", "per_category", "limit",
          "include_adversarial", "questions", "questions_lang", "turns", "loop_model", "loop_cap", "loop_effort", "picker_model",
          "arena_ingest_model", "arena_embedder", "articles", "writer_model",
          "arena_optmem_parallel")


#: What a child on Windows cannot start without (asyncio's sockets need ``SYSTEMROOT``) and its temp folder (G187).
#: None of them is set on a Mac or Linux, so the allowlists below are unchanged there.
_WINDOWS_KEEP = ("SYSTEMROOT", "TEMP", "TMP")


def _windows_home(home: Path) -> dict[str, str]:
    """Windows reads ``~`` from ``USERPROFILE``, not ``HOME``: the benchmark home there too, never the person's."""
    return {"USERPROFILE": str(home)} if os.name == "nt" else {}


def _account_home() -> str:
    """The account's own home, whatever ``HOME`` says: the user database on POSIX, the profile on Windows (no ``pwd``)."""
    if os.name == "nt":
        return os.environ.get("USERPROFILE", "")
    import pwd

    return pwd.getpwuid(os.getuid()).pw_dir


def _mark(path: Path, marker: str) -> None:
    path.mkdir(parents=True, exist_ok=True)
    (path / marker).write_text(json.dumps({"kind": MARKER}) + "\n", encoding="utf-8")


def _check_marked(path: Path, marker: str) -> None:
    try:
        ok = json.loads((path / marker).read_text(encoding="utf-8")) == {"kind": MARKER}
    except (OSError, ValueError):
        ok = False
    if not ok:
        raise SystemExit(f"{path} is not a benchmark-owned folder (no {marker} marker) — refusing it")


def cache_layout(cache: Path) -> dict[str, Path]:
    cache = cache.expanduser().absolute()
    _no_symlinks(cache)
    return {"cache": cache, "data": cache / "data", "home": cache / "home", "runs": cache / "runs",
            "release_cache": cache / "release-cache"}


def _guard_cache(cache: Path) -> None:
    """The cache holds banks with their own git: never the person's home itself, their Cicada folders or this repo."""
    real_home = Path(_account_home()).resolve()
    resolved = cache.resolve()
    if resolved == real_home:
        raise SystemExit("--cache must be a folder of its own, not your home folder")
    for forbidden in (real_home / ".cicada", real_home / "cicada", REPO.resolve()):
        if resolved == forbidden or forbidden in resolved.parents or resolved in forbidden.parents:
            raise SystemExit(f"--cache {cache} overlaps {forbidden} — pick a folder of its own")


# --------------------------------------------------------------------------------------------------------------- #
# prepare
# --------------------------------------------------------------------------------------------------------------- #

def prepare(args) -> int:
    lay = cache_layout(args.cache)
    _guard_cache(lay["cache"])
    path = datasets.fetch(args.dataset, lay["data"])
    print(f"dataset {args.dataset}: {path} (sha256 verified)")
    home = lay["home"]
    if not home.exists():
        _mark(home, HOME_MARKER)
    _check_marked(home, HOME_MARKER)
    models = home / "models"
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG", *_WINDOWS_KEEP) if k in os.environ}
    env.update({"HOME": str(home), "CICADA_HOME": str(home), "CICADA_RELEASE_CACHE": str(lay["release_cache"]),
                "PYTHONPATH": str(REPO), **_windows_home(home)})
    if args.embedding in ("small", "both"):
        subprocess.run(["bash", str(REPO / "scripts" / "fetch-embedding-model.sh"), str(models)], env=env, check=True)
    if args.embedding in ("gemma2", "both"):
        # The fetcher reads no api/.env either: only the pinned files, into this benchmark home.
        code = ("from api import settings_file; from api.config import disable_dotenv; settings_file.disable(); "
                "disable_dotenv(); import runpy; runpy.run_module('api.services.model_fetch', run_name='__main__')")
        subprocess.run([sys.executable, "-P", "-c", code], env=env, cwd=REPO, check=True)
    print(f"benchmark home {home} (models: {', '.join(sorted(p.name for p in models.iterdir())) if models.is_dir() else 'none'})")
    return 0


# --------------------------------------------------------------------------------------------------------------- #
# run
# --------------------------------------------------------------------------------------------------------------- #

def unit_env(home: Path, bank: Path, cfg: dict, claude_home: str) -> dict[str, str]:
    # USER/LOGNAME: the `claude` CLI finds its sign-in in the login keychain by the account name; without them a
    # signed-in plan reads as signed out. Neither is a secret.
    # Thread caps pass through so an eval can keep to a few cores on a shared machine.
    env = {k: os.environ[k] for k in ("PATH", "TMPDIR", "LANG", "LC_ALL", "USER", "LOGNAME", "OMP_NUM_THREADS",
                                      "VECLIB_MAXIMUM_THREADS", "RAYON_NUM_THREADS", "TOKENIZERS_PARALLELISM",
                                      "CICADA_BENCH_LOOP_TRANSCRIPTS", *_WINDOWS_KEEP)
           if k in os.environ}
    env.update({
        "HOME": str(home), "CICADA_HOME": str(home), "CICADA_MEMORY_PATH": str(bank),
        "CICADA_CAPTURE": "off", "CICADA_TELEMETRY": "off",
        "CICADA_ALLOW_CONNECTOR_FETCH": "off", "CICADA_ALLOW_FEED_FETCH": "off", "CICADA_ALLOW_LOGO_FETCH": "off",
        "CICADA_LLM_MODE": "agent", "CICADA_AGENT_MODEL": cfg["answer_model"],
        "CICADA_AGENT_DISAMBIGUATION_MODEL": cfg["disambiguation_model"],
        "CICADA_AGENT_MAX_CONCURRENCY": str(cfg["concurrency"]),
        "CICADA_EMBEDDING_MODE": "local", "LITELLM_MODE": "PRODUCTION",
        "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "PYTHONPATH": str(REPO), "PYTHONHASHSEED": "0",
        "CICADA_BENCH_CLAUDE_HOME": claude_home, **_windows_home(home),
    })
    if cfg.get("embedding_model"):
        env["CICADA_EMBEDDING_MODEL_LOCAL"] = cfg["embedding_model"]
    return env


def _config(args) -> dict:
    return {
        "dataset": args.dataset, "sleep_model": args.sleep_model, "disambiguation_model": args.disambiguation_model,
        "answer_model": args.answer_model, "judge_model": args.judge_model,
        "paths": [p.strip() for p in args.paths.split(",") if p.strip()],
        "sleep_schedule": args.sleep_schedule, "batch_size": args.batch_size,
        "embedding_model": args.embedding_model or "", "units": args.units, "only": args.only or [],
        "per_category": args.per_category, "limit": args.limit, "include_adversarial": args.include_adversarial,
        "questions": str(Path(args.questions).absolute()) if args.questions else "",
        "questions_lang": args.questions_lang or "",
        "turns": str(Path(args.turns).absolute()) if args.turns else "",
        "concurrency": args.concurrency, "fake_engine": bool(args.fake_engine),
        "dataset_file": str(args.dataset_file) if args.dataset_file else "",
        "banks_from": str(Path(args.banks_from).absolute()) if args.banks_from else "",
        "reuse_from": str(Path(args.reuse_from).absolute()) if args.reuse_from else "",
        "wrong_bank": str(Path(args.wrong_bank).absolute()) if args.wrong_bank else "",
        "loop_model": args.loop_model or args.answer_model, "loop_cap": args.loop_cap,
        "loop_effort": args.loop_effort or "", "picker_model": args.picker_model, "picker_url": args.picker_url,
        "arena_bettermemory": str(Path(args.arena_bettermemory).expanduser().absolute()) if args.arena_bettermemory else "",
        "arena_mem0_python": str(Path(args.arena_mem0_python).expanduser().absolute()) if args.arena_mem0_python else "",
        "arena_hf_home": str(Path(args.arena_hf_home).expanduser().absolute()) if args.arena_hf_home else "",
        "arena_ingest_model": args.arena_ingest_model or "", "arena_embedder": args.arena_embedder,
        "arena_from": str(Path(args.arena_from).absolute()) if args.arena_from else "",
        "arena_optmem": str(Path(args.arena_optmem).expanduser().absolute()) if args.arena_optmem else "",
        "arena_optmem_parallel": args.arena_optmem_parallel,
        "articles": args.articles, "writer_model": args.writer_model or args.sleep_model,
    }


def run(args) -> int:
    lay = cache_layout(args.cache)
    _guard_cache(lay["cache"])
    home = lay["home"]
    _check_marked(home, HOME_MARKER)
    if getattr(args, "dataset_file", None) and not args.fake_engine:
        raise SystemExit("--dataset-file is for the offline harness test (with --fake-engine) only")
    if args.resume:
        run_dir = Path(args.resume).expanduser().absolute()
        _check_marked(run_dir, RUN_MARKER)
        cfg = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
        cfg["concurrency"] = args.concurrency
    else:
        cfg = _config(args)
        bad = [p for p in cfg["paths"] if p not in PATHS]
        if bad or not cfg["paths"]:
            raise SystemExit(f"--paths takes {', '.join(PATHS)}")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_dir = lay["runs"] / f"{cfg['dataset']}-{stamp}"
        lay["runs"].mkdir(parents=True, exist_ok=True)
        try:
            run_dir.mkdir()   # atomic: two runs started in one second would mix their results in one table
        except FileExistsError:
            raise SystemExit(f"{run_dir.name} already exists: start again") from None
        _mark(run_dir, RUN_MARKER)
        cfg["created"] = stamp
        cfg["revision"] = _git_rev()
        cfg["claude_version"] = _claude_version()
        cfg["dataset_sha256"] = "unpinned" if cfg["dataset_file"] else datasets.SOURCES[cfg["dataset"]]["sha256"]
        (run_dir / "config.json").write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    claude_home = str(Path(args.claude_home).expanduser()) if args.claude_home else _account_home()

    if cfg.get("dataset_file"):   # the harness's own offline test: an unpinned synthetic file, never a score
        path = Path(cfg["dataset_file"])
        units = (datasets.locomo_units(path) if cfg["dataset"] == "locomo"
                 else datasets.longmemeval_units(path, cfg["dataset"].split("-", 1)[1]))
    else:
        units = datasets.load_units(cfg["dataset"], lay["data"])
    if cfg.get("turns"):   # a turn fixture: some conversations reworded (e.g. held in Spanish), the questions not
        units = datasets.apply_turns(units, json.loads(Path(cfg["turns"]).read_text(encoding="utf-8")))
    if cfg.get("questions"):   # a question fixture: its questions only, in its wording, every category it lists
        fixture = json.loads(Path(cfg["questions"]).read_text(encoding="utf-8"))
        units = datasets.apply_questions(units, fixture, cfg.get("questions_lang") or "")
    units = datasets.select(units, units_limit=cfg["units"], only=cfg["only"] or None,
                            per_category=cfg["per_category"], limit=cfg["limit"],
                            skip_categories=() if cfg["include_adversarial"] or cfg.get("questions")
                            else ("adversarial",))
    print(f"run {run_dir}\n  {len(units)} unit(s), {sum(len(u['questions']) for u in units)} question(s) · "
          f"Sleep {cfg['sleep_model']} (+{cfg['disambiguation_model']}) · answer {cfg['answer_model']} · "
          f"judge {cfg['judge_model']} · paths {','.join(cfg['paths'])}", flush=True)
    status = 0
    for unit in units:
        uid = unit["unit_id"].replace(":", "_").replace("/", "_")
        out = run_dir / "units" / uid
        state = out / "state.json"
        if state.is_file() and json.loads(state.read_text(encoding="utf-8")).get("done"):
            continue
        out.mkdir(parents=True, exist_ok=True)
        (out / "unit.json").write_text(json.dumps(unit), encoding="utf-8")
        bank = run_dir / "banks" / uid
        if not bank.exists() and cfg.get("banks_from"):
            # The banks an earlier run built, cloned: a retrieval change needs no new intake (or no new Sleep).
            source = Path(cfg["banks_from"])
            _check_marked(source, RUN_MARKER)
            shutil.copytree(source / "banks" / uid, bank, symlinks=True)
            old = json.loads((source / "units" / uid / "state.json").read_text(encoding="utf-8"))
            state.write_text(json.dumps({k: old[k] for k in ("slept", "sleep", "bank") if k in old}), encoding="utf-8")
        if not bank.exists():
            _mark(bank, BANK_MARKER)
        _check_marked(bank, BANK_MARKER)
        job = {"unit_path": str(out / "unit.json"), "bank": str(bank), "out_dir": str(out),
               **{k: cfg[k] for k in ("sleep_model", "disambiguation_model", "answer_model", "judge_model", "paths",
                                      "sleep_schedule", "batch_size", "concurrency")},
               **{k: cfg.get(k) for k in ("loop_model", "loop_cap", "loop_effort", "picker_model", "picker_url",
                                          "arena_bettermemory", "arena_mem0_python", "arena_hf_home",
                                          "arena_ingest_model", "arena_embedder", "arena_from", "articles",
                                          "arena_optmem", "arena_optmem_parallel",
                                          "writer_model")},
               "fake_engine": bool(cfg.get("fake_engine")),
               "reuse_from": str(Path(cfg["reuse_from"]) / "units" / uid) if cfg.get("reuse_from") else "",
               "wrong_bank": cfg.get("wrong_bank") or _other_bank(run_dir, cfg, uid)}
        if args.gate:
            while subprocess.run(args.gate, shell=True, check=False).returncode != 0:   # noqa: S602 — the person's own
                time.sleep(60)
        started = time.perf_counter()
        print(f"  unit {unit['unit_id']}: {len(unit['sessions'])} sessions, {len(unit['questions'])} questions …",
              flush=True)
        with (out / "child.log").open("a", encoding="utf-8") as log:
            rc = subprocess.run([sys.executable, "-P", "-m", "benchmarks.public.unit"], input=json.dumps(job),
                                text=True, cwd=home, env=unit_env(home, bank, cfg, claude_home),
                                stdout=log, stderr=log, check=False).returncode
        print(f"    -> exit {rc} in {time.perf_counter() - started:.0f} s", flush=True)
        if rc == 3:
            print("  paused on a plan limit — re-run with --resume to continue", flush=True)
            status = 3
            break
        if rc == 4:
            print(f"  Sleep stopped (not a plan limit; reason in {out / 'child.log'}) — fix it, then --resume",
                  flush=True)
            status = 4
            break
        if rc == 5:
            print("  some answers or judgments failed — --resume retries exactly those", flush=True)
            status = 1
            continue
        if rc != 0:
            print(f"  unit failed — see {out / 'child.log'}", flush=True)
            status = 1
    summary = report.summarize(run_dir)
    (run_dir / "report.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(report.render(summary))
    return status


def _claude_version() -> str | None:
    from api.services.connections import base

    found = base.resolve_binary("claude")
    try:
        return subprocess.run([found, "--version"], capture_output=True, text=True, timeout=20).stdout.strip() if found else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _git_rev() -> str:
    try:
        return subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], text=True,
                              capture_output=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def report_cmd(args) -> int:
    run_dir = Path(args.run).expanduser().absolute()
    summary = report.summarize(run_dir)
    (run_dir / "report.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(report.render(summary))
    return 0


def _other_bank(run_dir: Path, cfg: dict, uid: str) -> str | None:
    """Another unit's bank for the wrong-bank control: one this run built, else one ``--banks-from`` holds, so the
    run's first unit has one too."""
    roots = [run_dir / "banks"] + ([Path(cfg["banks_from"]) / "banks"] if cfg.get("banks_from") else [])
    for root in roots:
        for bank in sorted(root.glob("*")):
            if bank.name != uid and bank.is_dir() and (bank / "episodes").is_dir():
                return str(bank)
    return None


def leaks_cmd(args) -> int:
    """What the choices alone score, with no model and no memory (a personalization dataset): the longest choice, the
    shortest, a seeded random pick and the exact chance level. A rule far above chance means the questions leak, and any
    gain a memory shows must be read above it."""
    lay = cache_layout(args.cache)
    for name in datasets.PERSONAL_DATASETS if args.dataset == "all" else [args.dataset]:
        sets = datasets.choice_sets(name, lay["data"])
        res = datasets.leak_check(sets, seed=args.seed, slots=name == "personalizationv4")
        print(f"{name}: {res['n']} questions · longest choice {res['longest']}% (by words {res['longest_words']}%) · "
              f"shortest {res['shortest']}% · random pick (seed {args.seed}) {res['random']}% · chance {res['chance']}%"
              + (f" · reference in slot {res['reference_slot']}" if res["reference_slot"] else ""))
        hard = [q for q in sets if q.get("hard")]
        if hard:
            sub = datasets.leak_check(hard, seed=args.seed)
            print(f"  hard subset: {sub['n']} questions · longest {sub['longest']}% · random {sub['random']}% · "
                  f"chance {sub['chance']}%")
    return 0


def compare_cmd(args) -> int:
    """Per question, which of two runs (or two paths of one run) got what right. No model call."""
    a_run, b_run = Path(args.a).expanduser().absolute(), Path(args.b or args.a).expanduser().absolute()
    a_path, b_path = args.a_path, args.b_path or args.a_path
    if a_run == b_run and a_path == b_path:
        raise SystemExit("compare two runs, or two paths of one run (--a-path, --b-path)")
    a_name, b_name = "A", "B"
    print(f"A = {a_run.name} {a_path}\nB = {b_run.name} {b_path}")
    print(report.render_compare(report.compare(report.per_question(a_run, a_path), report.per_question(b_run, b_path),
                                               a_name=a_name, b_name=b_name), a_name, b_name))
    return 0


def repeats_cmd(args) -> int:
    """Several runs of the same questions: each path's mean and range, and its noise. No model call."""
    found = report.repeats([Path(r).expanduser().absolute() for r in args.runs], base=args.base)
    if args.json:
        args.json.write_text(json.dumps(found, indent=1), encoding="utf-8")
    print(report.render_repeats(found))
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare", help="fetch the pinned dataset and the on-device search model (the only network step)")
    p.add_argument("--cache", type=Path, required=True, help="a folder of its own: data, benchmark home, runs")
    p.add_argument("--dataset", choices=sorted(datasets.SOURCES), required=True)
    p.add_argument("--embedding", choices=("small", "gemma2", "both", "none"), default="small",
                   help="small = the multilingual model a release bundles (~130 MB); gemma2 = EmbeddingGemma 2 "
                        "(the preferred model on macOS 15+, ~585 MB)")
    r = sub.add_parser("run", help="ingest → Sleep → answer → judge, unit by unit; resumable")
    r.add_argument("--cache", type=Path, required=True)
    r.add_argument("--dataset", choices=sorted(datasets.SOURCES), default="locomo")
    r.add_argument("--resume", help="a run folder to continue (its saved settings are used)")
    r.add_argument("--units", type=int, help="first N units (LoCoMo: conversations)")
    r.add_argument("--only", nargs="*", help="these unit ids only")
    r.add_argument("--per-category", type=int, help="first N questions of each category (stratified slice)")
    r.add_argument("--limit", type=int, help="at most N questions per unit (LongMemEval: N units)")
    r.add_argument("--include-adversarial", action="store_true",
                   help="LoCoMo category 5 too (scored apart with the abstention judge; never in the headline)")
    r.add_argument("--questions", help="a question fixture (benchmarks/public/fixtures/): only its questions, in its "
                                       "wording — e.g. locomo-es.json, LoCoMo questions in Spanish")
    r.add_argument("--questions-lang", help="the fixture wording to ask (default: the fixture's own language; 'en' "
                                            "asks the same questions in the dataset's English)")
    r.add_argument("--turns", help="a turn fixture (benchmarks/public/fixtures/): those conversation turns reworded — "
                                   "e.g. locomo-es-turns.json, LoCoMo sessions held in Spanish")
    r.add_argument("--sleep-model", default="sonnet", help="Sleep's model on the plan (CICADA_AGENT_MODEL)")
    r.add_argument("--disambiguation-model", default="haiku")
    r.add_argument("--answer-model", default="sonnet")
    r.add_argument("--judge-model", default="sonnet")
    r.add_argument("--paths", default="ask", help="comma list: ask (cicada_ask); controls full-context (the whole "
                   "history), closed-book (no memory), wrong-bank (another unit's memory); recall, hook (an agent holding only "
                   "that door's words answers); agent-recall, agent-hook (the same words, with leave to use general knowledge); doors (what Ask, recall, the "
                   "hook and pending hand over per question: no model call, no judge); reach (only Ask's prompt per question and which answer turns it holds: no model call, no judge); "
                   "ask-loop (Ask as shipped: the production loop, `ask_loop`, on --loop-model); "
                   "loop-raw, loop-pages, loop-both (an agent that calls Cicada's tools in a loop: the stored "
                   "conversations, the pages and Ask, or both; see agent_loop); turns-fused, turns-rerank-minilm, "
                   "turns-rerank-bge, picker-local, picker-haiku (small fast models over the turn search: a "
                   "cross-encoder reranker, an evidence picker; see retrieval_arms); arena-openclaw, arena-hermes, "
                   "arena-mem0, arena-optmem (another memory system behind the same loop; see arena)")
    r.add_argument("--loop-model", help="the loop-* paths' model on the plan (default: --answer-model, which a "
                                        "cicada_ask inside a loop keeps)")
    r.add_argument("--loop-cap", type=int, default=10, help="tool calls per question on a loop-* path")
    r.add_argument("--loop-effort", help="the loop-* paths' --effort (default: the CLI's own)")
    r.add_argument("--picker-model", default="ministral-3:8b", help="picker-local's model on the local server")
    r.add_argument("--picker-url", default="http://127.0.0.1:11434/v1",
                   help="picker-local's OpenAI-compatible server (loopback only)")
    r.add_argument("--arena-bettermemory", help="arena-openclaw/-hermes: a built bettermemory package folder")
    r.add_argument("--arena-mem0-python", help="arena-mem0: the python of a venv holding mem0ai[extras,nlp]")
    r.add_argument("--arena-hf-home", help="arena-mem0: the HF_HOME holding its embedder (fetched beforehand)")
    r.add_argument("--arena-ingest-model", help="arena-mem0's intake model on the plan (default: --sleep-model)")
    r.add_argument("--arena-from", help="an earlier run folder whose arena intake to copy instead of redoing it")
    r.add_argument("--arena-optmem", help="arena-optmem: OptMem's memo file, pinned (arena/README.md)")
    r.add_argument("--arena-optmem-parallel", type=int, default=1,
                   help="arena-optmem: sessions noted at once from one wake (1 = strictly in order)")
    r.add_argument("--arena-embedder", default="BAAI/bge-base-en-v1.5", help="arena-mem0's sentence-transformers model")
    r.add_argument("--sleep-schedule", choices=("once", "per-session", "none"), default="once",
                   help="none: stage and index only, no Sleep (Ask over the raw conversations' search leg); "
                        "once: one drain after everything is staged; per-session: a drain after each session, "
                        "on that session's day (the nightly rhythm; more Sleep calls)")
    r.add_argument("--batch-size", type=int, default=25)
    r.add_argument("--articles", choices=("off", "written"), default="off",
                   help="off: Sleep as a default install does (no article writer: every page is its record, as a page "
                        "whose article is not written yet reads, G256); written: after Sleep, every page the writer "
                        "takes gets its article from the same record (`page_article_rebuild`, on --writer-model), so "
                        "a pair of runs on the same banks differs only in the prose")
    r.add_argument("--writer-model", help="--articles written: the writer's model on the plan (default: --sleep-model)")
    r.add_argument("--banks-from", help="an earlier run folder whose banks to clone instead of building them")
    r.add_argument("--reuse-from", help="an earlier run folder: a question whose Ask prompt is byte-identical keeps "
                   "that run's answer and verdict (no call); only the changed prompts are read again")
    r.add_argument("--wrong-bank", help="the wrong-bank control reads this bank instead of another unit's")
    r.add_argument("--embedding-model", default="", help="pin the search model id (default: what the home has)")
    r.add_argument("--concurrency", type=int, default=3, help="concurrent plan calls (CICADA_AGENT_MAX_CONCURRENCY)")
    r.add_argument("--gate", help="a shell command run before each unit; the unit starts once it exits 0 (e.g. a "
                                   "script that waits while another Sleep shares the plan). Never pinned.")
    r.add_argument("--claude-home", help="the home folder whose `claude` sign-in the plan calls use "
                                         "(default: yours; a separate signed-in folder works too)")
    r.add_argument("--fake-engine", action="store_true", help=argparse.SUPPRESS)   # offline test of the harness
    r.add_argument("--dataset-file", type=Path, help=argparse.SUPPRESS)          # with --fake-engine only
    lk = sub.add_parser("leaks", help="what a personalization dataset's choices score with no model (no network)")
    lk.add_argument("--cache", type=Path, required=True)
    lk.add_argument("--dataset", choices=(*datasets.PERSONAL_DATASETS, "all"), default="all")
    lk.add_argument("--seed", type=int, default=0)
    rep = sub.add_parser("report", help="re-aggregate a run folder")
    rep.add_argument("--run", required=True)
    many = sub.add_parser("repeats", help="several runs of the same questions: each path's mean, range and noise")
    many.add_argument("--runs", nargs="+", required=True, help="run folders, one per round")
    many.add_argument("--base", default="ask-loop", help="the path the others are read beside")
    many.add_argument("--json", type=Path, help="also write the numbers here")
    cmp = sub.add_parser("compare", help="per question, which of two runs or paths got what right (no model call)")
    cmp.add_argument("--a", required=True, help="a run folder")
    cmp.add_argument("--b", help="a second run folder (default: --a, comparing two of its paths)")
    cmp.add_argument("--a-path", default="ask")
    cmp.add_argument("--b-path", help="default: --a-path")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return {"prepare": prepare, "run": run, "report": report_cmd, "compare": compare_cmd, "repeats": repeats_cmd,
            "leaks": leaks_cmd}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
