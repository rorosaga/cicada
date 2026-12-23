# Working method + paused queue

> **For an agent picking this up cold.** [`TODO.md`](TODO.md) says *what the project's state is*.
> [`memory-evolution.md`](memory-evolution.md) says *why each idea exists*. This file says **how the
> work is actually run, what "done" means here, and what the queue is** — including the tracks that
> are deliberately paused and how to restart one. Written 2026-09-03, at the owner's request, so that
> a session that ends mid-flight loses nothing but time.

---

## 1. The bar

A change is not done when it compiles. It is done when **every one of these is true**, and the same
list is what a reviewer checks:

1. **A plan exists before code.** One markdown plan per track under `docs/plans/`,
   committed. It carries Global Constraints, numbered **Rulings** (decisions with their reason), a
   file map, and per-task Files / Interfaces / Steps with the *exact* code and the *exact* commands.
   No placeholders — "add appropriate error handling" is a plan defect, not a shortcut.
2. **A critic has read the plan against the code.** Every `file:line` the plan cites is opened and
   confirmed; every API it assumes is grepped; broken fixtures are fixed *in the plan* before an
   implementer ever runs.
3. **Each task is one reviewable commit** built test-first: write the failing test, watch it fail,
   implement, watch it pass, run the test files of the modules it touched plus their direct callers and
   `make test-crucial`, commit with the message the plan names (see *Test tiers* below).
4. **Each task is reviewed by a separate agent** that re-runs the tests itself rather than trusting
   the report, with a bounded fix loop (max 3 rounds) before it is recorded as unresolved.
5. **Two whole-branch lenses at the end** — correctness/regression and rails/privacy/docs — then one
   fix pass and a scoped re-review.
6. **The orchestrator verifies again** before merging: `make test-crucial` and the touched files, by hand, with the
   real numbers quoted in the PR. The full suites run once before each release.
7. **Docs move with the code.** The area's doc in `docs/architecture/` for how a subsystem works (updated in the
   same PR that makes it wrong), `docs/architecture/rails.md` only when a *rail* changes — one or two lines pointing at the doc; it is
   loaded into every session and `test_claude_md_size.py` fails above 60,000 characters (2026-10-01: it had grown to
   203,000 by carrying every feature's detail) — the `G` row marked shipped with what stays open, `TODO.md` for state.
   A stale handoff is worse than none, because it is trusted.

### Test baselines (memorise these, they are not failures)

| Suite | Command | Expected |
|---|---|---|
| Changed | `make test-changed` | **0 failures** in what it chose; a branch's own selection, so no fixed count (`--explain`) |
| Crucial tier | `make test-crucial` | **0 failures** — 247 backend tests in ~16 s, 47 Swift tests in ~4 s (+ build), 2026-10-19 |
| Dev CI | `.github/workflows/dev-ci.yml` (`make test-crucial-backend`, then the whole backend suite in six shards, on `ubuntu-latest`) | **0 failures** — crucial ~2 min; whole suite 16,500+ tests, slowest shard ~9 min with the venv, 2026-11-06. The same whole suite before a merge, off the owner's Mac: push the commit to `full/<name>`, read that run, delete the branch (2026-12-21). A run there is the shards without the crucial jobs, which they hold, and a newer push to the branch cancels it (2026-12-22). `swift-lint` (the Lint tests, then the Swift crucial tier) takes ~8-10 min on a PR, 2026-12-21 |
| Bench tier | `make test-bench` | 12 tests, ~50 s, 2026-10-19: **1 known failure**, `test_projects_bench.py` (the 2,500-page project list's p95 is ~230 ms against its 80 ms budget; it was an unrun `CICADA_BENCH=1` opt-in until the marker). Run on a quiet machine. Every budget is CPU time with the wall under 4×, timed with the heap frozen out of the collector (`api/tests/_bench.py`: `measure`, `Timer`, `frozen`), so it holds inside the full suite too (2026-10-29) |
| Backend | `api/.venv/bin/python -m pytest api/tests -q -p no:cacheprovider` | October 5 audit on `4264e297`: 6,016 passed, **1 known G185 failure**, 1 skipped; rerun for the change |
| App | `cd app/CicadaApp && swift test` | **0 failures** |
| App, off the owner's Mac | `.github/workflows/swift-suite.yml`: push the commit to `swift/<name>`, only when `app/` changed, read that run, delete the branch | **0 failures** in ~15 min, 2026-12-22. It leaves out the few a hosted runner can't judge (scrolling, pixels, stopwatch budgets, the Mac's own appearance; named in the file): run those on a Mac before a release |
| Graph (JS) | `node --test app/CicadaApp/Tests/graph/*.test.js` | **0 failures.** Pass the glob, not the directory — a bare directory arg fails with a bare "test failed". |

**A checkout without its own `api/.venv` fails four tests by design (2026-10-22).** A scratch worktree run with the
main checkout's interpreter (`~/code/cicada/api/.venv/bin/python -m pytest`) fails
`test_backlog_import::test_the_script_runs_twice_and_the_second_run_changes_nothing`,
`test_check_census::test_the_script_prints_the_census_and_refuses_a_non_bank`,
`test_cli_launcher::test_a_two_link_chain_resolves_the_checkout_and_keeps_the_cwd` and
`test_prose_repair::test_cli_inventory_bootstraps_scratch_and_has_no_apply`: each runs a script or launcher that uses
*the checkout's own* `api/.venv` (the launcher refuses with "no Python environment", the scripts fall back to a bare
`python3` without `loguru`). All four pass once the worktree has `api/.venv` (a symlink to the main venv is enough:
`ln -s ~/code/cicada/api/.venv <worktree>/api/.venv`). Not a regression; link the venv before a full run.

**Current disclosed backend failure is G185** ([audit status](audit-2026-10-05/STATUS.md)); do not hide it or classify an unrelated regression as expected. Counts above are dated reported evidence. PR #50 removed the old twelve failures, including the following causes:

- **The developer's `api/.env` was leaking into the suite.** `litellm/__init__.py` calls `load_dotenv()`
  at import time, so the first test reaching `api.main` copied that machine's config into `os.environ`
  for the rest of the process, and every later bare `Settings()` read it. Order-dependent by
  construction: pass alone, fail in the run. A session fixture in `api/tests/conftest.py` drops those
  names now. Never assert on a bare `Settings()` expecting the developer's config.
- **Eight calendar tests were on a timer.** Their ICS fixtures carried fixed 2026-07 dates and fell out
  of the ±window about a month after they were written. They are built relative to today now, which is
  what a window test actually means. Use `_soon(days)`; pin a date only where the window boundary
  itself is under test (those pass their own `now` to `parse_ics`).
- **The suite wrote into the developer's real `~/.cicada` (2026-10-19).** The per-test `CICADA_HOME` covered only
  a test's own body: a `monkeypatch.undo()` mid-test (nine files), a module-scoped fixture, a thread outliving its
  test or a hook subprocess fell back to `~/.cicada` — write-admission locks (`sleep/<bank>-<hash>/admission.lock`),
  hook hints, the image cache, telemetry. `conftest.py` now pins `HOME` and `CICADA_HOME` for the whole process to a
  session tmp dir before anything is imported; `test_suite_home_isolation.py` holds it. A scratch HOME on the command
  line is still good practice, no longer the only guard.

### Test tiers (owner 2026-10-19: "only crucial stuff")

The Mac is shared, and the full suites cost ~22 min (10,065 backend tests, measured file by file 2026-10-19) plus
~3.5 min of Swift; by 2026-11-24 the backend had grown to 18,505 tests and ~60 min of test time (niced, on a busy Mac,
test by test). So the work runs in tiers, plus the benchmarks:

- **Every change:** `make test-changed` (owner 2026-11-24: "when developing features only relevant tests run").
  `api/tests/_affected.py` reads the diff against `origin/dev` (committed, staged, unstaged, untracked) and runs, niced:
  the test files that use a function, class or constant the diff touched (or a caller's that uses it, one hop), the
  tests that call a changed route through the app or name a changed file in a string, the repository-wide gates
  (`GATES`, ~30 s) when backend Python moved, the Swift classes that name a changed type plus every `*Lint*` class, and
  the graph JS tests when the graph moved. The backend files run on up to 4 processes with a 300 s timeout per test,
  so a hang names its test. `--explain` prints why each file was chosen; `SLOW=1` adds the `slow`
  tests of the chosen files, and `BENCH=1` runs their `bench` tests afterwards, one at a time, 900 s each. It replaces grepping for importers by hand. Measured on the 40 merges before
  2026-11-24: one changed source file chooses a median of 42 test files (~3 min of test time, niced on a busy Mac,
  against ~45 min for the default suite); a whole feature branch a median of 136 (~12 min), most of it the tests that
  run Sleep end to end, which any change inside `sleep_cycle` can break. Its blind spot is a test that drives a
  subprocess (`_stdio_server`, a hook, a second backend): CI's crucial tier on the PR and the whole suite on the push to
  `dev` still catch those. Never the whole backend suite, never `swift test` unfiltered. One run at a time.
- **Daily / before a PR:** `make test-crucial` — the tests that guard the rails (`docs/architecture/rails.md`), ~20 s of tests in all.
  The lists are `api/tests/crucial.txt` (the `crucial` pytest marker is put on what it names, so `pytest -m crucial`
  selects the same set) and `app/CicadaApp/Tests/crucial-tests.txt` (joined into one `--filter` regex), each grouped
  by the rail a test guards. `test_crucial_tier.py` fails when a line names a test that no longer exists, and pins the
  rails that are numbers (the 1,800-token handshake, the ToS rail's 4 s / 512 KB).
- **Before a release:** `make test` — every backend and Swift test but the benchmarks (`-m 'not bench'`, as CI's
  shards), once, by the coordinator; `make test-bench` on a quiet machine apart (2026-12-04: under a full suite's load
  the `bench` stopwatches hung or failed by design).
- **Benchmarks (`bench` marker):** a wall-clock budget (search, the SessionStart route, hook recall, the project list,
  the inbox at the owner's scale, a slow registry) or a benchmark-harness run. They flake on a busy Mac, so
  `api/pyproject.toml`'s addopts (`-m 'not bench'`) leaves them out of every default run, CI and `make test`, a bare `pytest` on their
  file included; `make test-bench` (`-m bench`) runs them alone on a quiet machine. A later `-m` replaces the addopts,
  so `-m crucial` selects exactly the crucial list, and `conftest.py` refuses a crucial line that names a `bench` test:
  a rail's guard asserts behaviour, never a stopwatch. A new wall-clock assertion is `@pytest.mark.bench` (the old
  `CICADA_BENCH=1` opt-in is gone).
- **Slow runs (`slow` marker, 2026-11-24):** a test that takes 5 s or more — mostly two or three real backends syncing
  (`*_three_machines`, `*_two_machines`, the relay and the door), and the demo bank built whole. 53 tests, a quarter
  of the suite's time (14.7 of ~60 min, measured test by test 2026-11-24). The addopts leave them out of every default
  run with `bench`; CI's six shards pass `-m 'not bench'`, so every push to `dev` still runs them; `make test-slow`
  runs them alone and `make test` runs them with everything. A crucial line wins: `-m crucial` selects its test
  whatever else it carries, so the two slow crucial tests carry no `slow` marker. Mark a new test `slow` when it
  measures 5 s or more on the Mac.

**Keeping the suite cheap (suite cuts, 2026-10-19).** A test that needs the demo scenario takes
`_demo_scenario.demo(tmp_path, …)`: a copy of a template built once per process for those flags (only the determinism
tests call `build`). An expensive fixture bank is built once per module and copied per test (`test_cli_app.py`'s
`_template`). A fake HTTP server polls at 10 ms (`serve_forever(poll_interval=0.01)`): the default 0.5 s is paid on
every `shutdown()`. Checks that mirror each other across connectors, registries or writers are one parametrized test.

**Joining the tier.** A test joins when it is the strongest guard of a rail `rails.md` states and no listed test already
guards it — one strong test per rail, not a file's worth. A new rail adds its line in the same PR. A test leaves only
with the rail. Speed is a tiebreak, never the reason.

Do not trust a remembered count. Compare the same command on a clean baseline in an isolated checkout when attribution is needed; preserve shared staged/unstaged work.

Any additional failure needs attribution against the current baseline. Never `swift run` the app (bundle-less binary, window never becomes key);
`make dev` is the only correct launch of the person's own app.

**Verifying a change end to end (2026-10-22).** `.claude/skills/verify-cicada/` runs the backend, the MCP server, a
Sleep cycle (Claude plan, haiku), the CLI and a second copy of the app (a per-run bundle id, on a scratch home through
`CFFIXED_USER_HOME`) on scratch state, never touching the live install, and keeps a feature map of every user-facing
feature with its recipe. `--checkout <path>` runs another worktree's branch. Use it instead of driving the person's
app or backend.

**PRs wait on the quick checks only (owner 2026-11-09):** "cut down on useless tests … simple things take so long now". `backend-shard` runs on a push to `dev` only; a PR waits on the crucial tier (which holds the route inventories and the rails), the graph's script tests (`graph-scripts`, on a push too) and `swift-lint`, which since 2026-12-21 also runs the app's crucial tier (`make test-crucial-swift`, ~30 s on the build the lint tests made; a test the hosted Mac cannot run would be set aside by name and reason, and none needs it). When `dev` is red nothing else merges until one named owner has fixed or reverted it (2026-12-22: one break stayed on `dev` through five merges). **Before every push** `scripts/dev/pre-push` runs the tests that keep a list (writing routes, rulings, provenance writers, ..., and the name guard's read of the area docs): ~10 s for docs, ~20 s for code; `make test-changed` or `make hooks` installs it once for a clone and its worktrees. **The whole suite on CI (2026-11-06).** A merge of two PRs put an `UnboundLocalError` on `dev` that 27 tests could see, and
no CI job ran any of them. `backend-shard` now runs every backend test file except the `bench` budgets, on every push and PR,
split by `api/tests/_ci_shard.py`. The shard split is by file size, a cheap guess at time. Selecting tests by what a PR changed
was tried and dropped: on the last 40 merges it ran a median of ~80 of 830 files and still couldn't see two PRs' interaction;
`swift-lint`'s 4-7 minutes would have capped what it saved. The Mac stays the only place the whole Swift suite, the `bench` tier and the tests that need `sips` or
the Mac's `openssl` run (skipped on Linux, each with its reason). A test that leaves a process-wide switch off is now undone by `conftest`'s
`_off_switches_stay_in_their_test`. **CI on `dev` (2026-10-22).** `.github/workflows/dev-ci.yml` runs the backend half of the crucial tier on every push to
`dev` and every PR into it: `ubuntu-latest`, Python 3.12.11 (the version `api/.venv` runs), `uv sync --frozen` from
`api/uv.lock`, then `make test-crucial-backend`; actions pinned to commit SHAs (Node 24 releases), checkout without
persisted credentials, 20-minute timeout; a newer push to a PR cancels its older run; on `dev` one run
finishes and only the newest commit waits behind it (2026-12-22: a run per commit had queued 12 suites). A red check on a background agent's PR means a rail's guard broke on a clean Linux box; read it before
reviewing the diff. The Swift half needs a Mac and stays a local step. **Cost:** the repo is public, so GitHub-hosted
standard runners cost nothing; the run is ~1.5 min, most of it the lock's wheels (torch among them, from PyPI each
time). **Known flaky or machine-bound in the tier:** none on the first runs (258 passed on the runner and on the Mac,
2026-10-22). The tier already leaves out the machine-bound tests: the `bench` marker never joins it (`conftest.py`
refuses one), and a systemd check skips itself where `systemd-analyze` cannot parse a unit. A test that turns flaky
there gets a line here with its cause and the run that showed it, never a silent skip.

**A Swift test that hangs inside an AppKit render is the machine, not the test (2026-10-20).** The first layer-backed
`NSView` in an `xctest` process runs `+[NSApplication initialize]`, which opens the general pasteboard over a
synchronous XPC call. When the system's `pboard` daemon is wedged (seen 2026-10-20: its general-pasteboard queue blocked
waiting on a remote pasteboard item's data), every such test waits forever: `ClustersGridTests` and `EntityHeaderTests`
(a picture's drop target is an AppKit view) and every `NSHostingView` render. The same tests pass in under a second once
`pboard` answers. Check before chasing it: `perl -e 'alarm 10; exec @ARGV' /usr/bin/pbpaste >/dev/null; echo $?` —
`142` means the pasteboard does not answer. The person restarts it (`launchctl kickstart -k gui/$(id -u)/com.apple.pboard`,
or logs out and back in); a worker never kills a process it did not start.

**No Swift expression near the type checker's limit (2026-10-22).** The 0.6.0 release build failed on the CI runner
("unable to type-check this expression in reasonable time", `SaveWhyPanel.swift`) while the same commit built on a
faster Mac: the limit is time, so an expression a dev Mac solves in about a second can fail there. `Package.swift` now
passes `-warn-long-expression-type-checking=150` to the app target, so every build warns on an expression over 150 ms;
a warning there is fixed before release by typed locals, a split modifier chain or an extracted subview (pure refactor).
To list function bodies too: `swift build -c release -Xswiftc -Xfrontend -Xswiftc -warn-long-function-bodies=300`.

**A Swift test never reads the machine's locale or lets a render pick its own pixel format (2026-10-22).** Four classes
failed on a Mac set to a non-US region at a commit that had passed: three asserted "Oct 2" through a formatter that read
`Locale.current` ("2 Oct" there). The product is right to follow the reader's locale; the formatter takes
`locale: Locale = .autoupdatingCurrent` (the `UsageFormat.count` convention) and the test passes `en_US` and also
asserts `en_GB`, so the seam is proved on any host. The fourth compared exact pixels from `ImageRenderer.cgImage`, which
chooses its output from the content: an installed app's icon (a book plate's mark) arrives as 16-bit extended-range
(first seen the day after a macOS point update), the whole render became 16-bit ITU-R 2100 PQ, and the read back to
8-bit sRGB moved one channel by one step. A pixel-exact test draws through `renderer.render` into its own 8-bit sRGB `CGContext`
(`PileRenderTests.render`). Neither failure is a baseline; both are fixed.

### Rails that override convenience

- **Privacy.** Nothing personal in `docs/goals/`, plans, commit messages or PR bodies: no other
  people's names, no episode or inbox titles, no quoted claim text, no URLs or handles. The owner's
  own ideas *are* the intended voice of the backlog. Fixtures use `alpha-project`, `bob-example`,
  `example.com`.
- **The bank is never read by a build agent.** `memory/`, `~/.cicada` and `~/.claude/projects` are
  off limits to planners, implementers and reviewers. The orchestrator measures the live bank when a
  brief needs a number, and passes the number in.
- **Transcripts.** Only the deterministic capture path (G105) reads a transcript, at the block level:
  the person's text turns and the agent's final reply per turn. Tool blocks, code and secrets never
  enter a bank.
- **Telemetry is ids and enums.** Never claim text, never answer text. Nothing learned from the
  ledger is auto-applied.
- **Sleep-safety.** Read paths are engine-free; no LLM at capture time; the engine-independent tail
  runs behind the clean-tree guard.
- **ETag ship-together.** A payload that gains a field fed by a new file needs the server component
  *and* the Swift `VersionVector` mapping in the same commit, or the app serves stale data forever.
- **Portability.** No owner name, no author-machine path in shipped code. (Committed plans currently
  do carry the worktree path — a known, disclosed inconsistency, not a licence to add more.)
- **Branching.** PRs open against `dev`. A release is a `dev` → `main` PR whose merge publishes it (TODO ruling 19). Devin's review
  comments are ignored by standing instruction (2026-09-01).

---

## 2. The machinery

Work runs as a **Workflow track**: one git worktree, one branch, one plan, agents doing
plan → critic → commit → (implement → review → fix)×N → two-lens final review → fix → re-review.

The reusable script is:

```
~/.claude/projects/-Users-rorosaga-Documents-roros-lab-cicada/1d742a99-90a0-46a2-a0d9-4642052335bf/workflows/scripts/track-plan-build-wf_bc906a18-ee3.js
```

It takes `args`: `{worktree, branch, base, name, planFile, fixTag, out, swift, python, brief}`.
The **brief** is the whole input — it names the rows to read, states what already exists with
verified anchors, lists what to build, and ends with the rails and an explicit "not in scope". A
brief that says "improve the inbox" produces nothing; a brief that says "close these two defects,
here are the file:line anchors, here is the ruling" produces a mergeable branch.

### Starting a track

```sh
cd <your cicada checkout>
git worktree add -q .worktrees/<name> -b feat/<branch> dev
ln -s "$PWD/api/.venv" .worktrees/<name>/api/.venv     # the venv is not per-worktree
mkdir -p "<scratchpad>/<name>"
```

Then call `Workflow` with the script path above and the args.

### Resuming a stopped track

A run stops for one reason in practice: the session or model limit. Completed agents are cached, so:

```sh
cd .worktrees/<name> && git stash -u          # implementers BLOCK on a dirty tree
```

then `Workflow({scriptPath, resumeFromRunId: "<run id>", args: <the same args>})`. Drop the stash
afterwards — it is a half-written task the resumed agent redoes from scratch.

### Landing a track

Verify the crucial tier and the touched files yourself → `git merge --no-edit origin/dev` in the worktree and resolve conflicts
(they are almost always a `docs/architecture/` doc, `TODO.md`, `memory-evolution.md`, and the telemetry kind tuples
where two tracks each added a kind — take the **union**) → push → `gh pr create --base dev` →
`gh pr merge --merge` → pull `dev` → replace `PR #88` in the docs → restart the backend
(`launchctl kickstart -k gui/$(id -u)/com.cicada.backend`) → `make dev` if Swift changed →
`git worktree remove` → update the handoff.

---

## 3. The queue

**Current execution order lives only in [TODO.md](TODO.md), updated 2026-10-06.** Detailed reasoning is in [memory-evolution.md](memory-evolution.md); completed scopes are in [DONE.md](DONE.md). The earlier round-2/round-3 paused queue is historical and remains in git, not a parallel list of next work.

Start from the named remaining scope in TODO, reproduce it against current `dev`, then use the method above. Preserve safe capture/write/consolidation while progressing the owner’s delivery deadline and hands-on memory trial; CLI and headless packaging follow. The owner’s explicit delivery priority for 2026-10-06 is G182: working releases, automatic release/main/website alignment and every-integration post-consolidation read/contribution checks, with applicable integrity/release gates. Selected iMessage capture (G179, minimal G188 source/detector seam) and rebuilding whole-system benchmarks from scratch (G148) are now P1 alongside trial/continuity work. Broader frontend/backend provider and source modularity is P2 with Cursor/headless work. Cross-model skills, design/mascot and sharing follow TODO order. Full-dataset comparisons and model changes follow the small system pilot; the full harness does not gate a hands-on trial.

## 4. Standing rulings that shape any new work

- **Provenance is the vision, not a feature** (owner, 2026-09-02). Spans, not copies; the contributor's
  reasoning is citable; the prompt that caused a write is part of the record. G118 is the spine.
- **World facts are a cache** (G121). A page is anchored on why it matters to the person; encyclopedia
  facts are dated, low-trust context an agent re-verifies. Not yet built.
- **No prices or tokens in the app, except on the Sleep page's Details and its engine menu** (G124, owner
  2026-09-03; narrowed by TODO ruling 12, 2026-09-28). Nowhere else: every other surface shows counts. There,
  a figure is measured or a list price and states its basis in words. The `/consumption/*` endpoints and
  the ledger are unchanged.
- **Capture is deterministic, not agent-judgment** (G105). The Stop hook fires after each completed agent reply; what is kept
  is a parser decision.
- **The inbox asks like Claude Code asks** (G115). One question object per item, the cause on the card,
  Sleep's proposal marked *(Recommended)*, never auto-applied.
- **Cicada never asks an agent to do what it may not do itself** (G61 phase 2, D-AC2). The ToS rail binds
  Cicada's own bytes; an agent in the person's own session is the person reading (the G140 precedent).
  Cicada never spawns, schedules or drives a browsing agent, never relays a credential, never searches
  for a person, and gives no `Check first:` line for a host it refuses to fetch (`_excluded_media`,
  `papers.never_scraped`).

## Implementation versus backlog labels (2026-10-06)

Use [the per-ID implementation review](BACKLOG_IMPLEMENTATION_REVIEW.md) before choosing a row. It separates implemented slices, missing workflows, acceptance and conditional/declined work. TODO is the execution order; earlier progress labels are history. Confirm relevant current call paths before reopening an audit fix or moving a whole idea to DONE.
