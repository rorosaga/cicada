PYTHON := api/.venv/bin/python
MEMORY ?= memory
QUESTIONS ?= benchmarks/questions.local.yaml
QUERIES ?= benchmarks/queries.local.txt
OUT ?= benchmark_results
MCP_CONFIG ?= benchmarks/mcp-eval.local.json
EPISODE_LIMIT ?=
ABLATIONS ?= default promotion_1 promotion_3 decay_aggressive decay_loose

INSTALL_FLAGS ?=

.PHONY: help hooks enclave tailnet test-tailnet test test-changed test-slow test-bench test-crucial test-crucial-backend test-crucial-swift install cli doctor signing-identity embedding-model embedding-model-gemma2 embedding-model-vision app run-app install-app release-app release release-pr dev login-item no-login-item backfill-structural rebuild-episodes table1 table3 table3-sleep table3-sleep-smoke ablation ablation-smoke eval all-safe all-full

help:
	@printf '%s\n' \
	  'Targets:' \
	  '  make install               # plug-and-play install (install.sh)' \
	  '  make doctor                # health checks (scripts/doctor.sh)' \
	  '  make test-changed          # while building: only the tests this branch can break (SLOW=1 adds `slow`, BENCH=1 `bench`)' \
	  '  make test-crucial          # the daily tier: the tests that guard the rails (~2 min backend + Swift)' \
	  '  make test                  # every backend and Swift test but the benchmarks (before a release)' \
	  '  make test-bench            # the wall-clock budgets alone (the `bench` marker; quiet machine)' \
	  '  make test-slow             # the multi-machine and demo-bank runs alone (the `slow` marker)' \
	  '  make embedding-model       # fetch the on-device search model the release app ships (~130 MB, once)' \
	  '  make embedding-model-gemma2 # EmbeddingGemma 2 on the Neural Engine, macOS 15+ (~585 MB + ~90 s, once)' \
	  '  make embedding-model-vision # its image encoder, to search saved looks by picture (~309 MB, once)' \
	  '  make install-app           # release-build, install ~/Applications/Cicada.app' \
	  '  make signing-identity      # once per Mac: a local signing certificate, so updates keep Full Disk Access' \
	  '  make dev                   # rebuild (debug) + reinstall + relaunch the app — the devloop command' \
	  '  make release-app           # build the installable app with its backend (G182; nothing installed)' \
	  '  make release VERSION=x.y.z # owner only: PR the version bump to dev (G182)' \
	  '  make release-pr            # owner only: PR dev → main; merging it is the release (CI tags + publishes)' \
	  '  make login-item            # add Cicada to macOS Login Items (opt-in)' \
	  '  make no-login-item         # remove Cicada from macOS Login Items' \
	  '  make backfill-structural MEMORY=/path/to/memory  # structural entity backfill' \
	  '  make rebuild-episodes      # rebuild the episode vector index in MEMORY' \
	  '  make table1                # run Table 1 using QUESTIONS=$(QUESTIONS)' \
	  '  make table3                # static metrics + recall latency using QUERIES=$(QUERIES)' \
	  '  make table3-sleep          # full Table 3 including fresh sleep-cycle timing' \
	  '  make table3-sleep-smoke    # 5-episode smoke test for sleep timing' \
	  '  make ablation              # full Table 2 threshold sweep' \
	  '  make ablation-smoke        # cheap Table 2 smoke test on 5 episodes' \
	  '  make eval                  # retrieval eval using QUESTIONS + MCP_CONFIG' \
	  '  make all-safe              # rebuild episodes + table1 + table3 (no sleep-cycle spend)' \
	  '  make all-full              # rebuild episodes + table1 + table3-sleep + ablation' \
	  '' \
	  'Variables:' \
	  '  QUESTIONS=benchmarks/questions.local.yaml' \
	  '  QUERIES=benchmarks/queries.local.txt' \
	  '  MEMORY=memory' \
	  '  OUT=benchmark_results' \
	  '  EPISODE_LIMIT=5'

install:
	bash install.sh $(INSTALL_FLAGS)

# The test tiers (owner 2026-10-19, docs/goals/working-method.md). `test-crucial` is the daily tier: the tests that guard
# CLAUDE.md's rails, listed in api/tests/crucial.txt and app/CicadaApp/Tests/crucial-tests.txt, niced so a shared Mac
# stays usable. `test` is every test, run once before a release. The suite gives itself its own HOME and CICADA_HOME.
# The default pytest run leaves out the `bench` and `slow` markers (api/pyproject.toml's addopts: wall-clock budgets
# flake on a busy Mac; a `slow` test takes 5 s or more, most of them several backends talking); `test-bench` and
# `test-slow` run only those; CI's shards and `test` pass `-m 'not bench'`, so they run `slow` and never `bench`, whose
# stopwatches hang or fail under a full suite's load (`test-bench` alone, on a quiet machine).
# `test-changed` (owner 2026-11-24) runs what this branch can break, chosen by api/tests/_affected.py from the diff
# against origin/dev: the tests that use a changed function, its callers', the routes and files it names, the gates.
# pytest runs on up to 4 processes with a 300 s timeout per test, so a hang names its test; `SLOW=1` adds `slow`,
# `BENCH=1` runs the chosen files' `bench` tests afterwards, one at a time with 900 s each.
# The helper that keeps the saved keys behind this Mac's Secure Enclave (G281), found by `connections/enclave.py`.
enclave:
	mkdir -p enclave/bin && xcrun swiftc -O -target arm64-apple-macos14 -o enclave/bin/cicada-enclave enclave/main.swift

# Cicada's embedded Tailscale node (ruling 51g): tailnet/bin/cicada-tailnet, found by the backend's tailnet_node.
# Ruling 51g: log upload, the peer API and router port mapping are compiled out (tailnet/build-tags).
TAILNET_TAGS := $(shell cat tailnet/build-tags)

tailnet:
	cd tailnet && CGO_ENABLED=0 go build -tags $(TAILNET_TAGS) -trimpath -ldflags="-s -w" -o bin/cicada-tailnet .

# Its tests run on Tailscale's in-memory control server: a scratch tailnet, never the person's.
test-tailnet:
	cd tailnet && go vet -tags $(TAILNET_TAGS) ./... && go test -tags $(TAILNET_TAGS) -count=1 ./...

# The list-keeping tests before every push, in this clone and its worktrees (`scripts/dev/pre-push`).
hooks:
	@bash scripts/dev/install-hooks

test-changed: hooks
	$(PYTHON) api/tests/_affected.py --run $(if $(SLOW),--slow) $(if $(BENCH),--bench)

test-slow:
	nice -n 10 $(PYTHON) -m pytest -m slow -q -p no:cacheprovider api/tests

test-crucial: test-crucial-backend test-crucial-swift

test-crucial-backend:
	nice -n 10 $(PYTHON) -m pytest -m crucial -q -p no:cacheprovider $$($(PYTHON) api/tests/_crucial.py --files)

test-crucial-swift:
	cd app/CicadaApp && nice -n 10 swift test --filter "$$(python3 ../../api/tests/_crucial.py --swift-filter)"

test-bench:
	nice -n 10 $(PYTHON) -m pytest -m bench -q -p no:cacheprovider api/tests

test:
	nice -n 10 $(PYTHON) -m pytest -m 'not bench' -q -p no:cacheprovider api/tests
	cd app/CicadaApp && nice -n 10 swift test

# G180 — link ~/.local/bin/cicada to this checkout's `scripts/cicada` (no admin; never replaces a working link).
cli:
	@scripts/install-cli.sh

doctor:
	bash scripts/doctor.sh

# The release app's own search model (pinned + sha256-checked in scripts/release/inputs.env) into
# $${CICADA_HOME:-~/.cicada}/models: a checkout then embeds as a release does — onnxruntime, no torch.
embedding-model:
	bash scripts/fetch-embedding-model.sh

# EmbeddingGemma 2 on the Neural Engine (macOS 15+, owner 2026-10-09): its pinned files (api/data/
# embeddinggemma-2.lock.json, each sha256-checked) into $${CICADA_HOME:-~/.cicada}/models, compiled and warmed
# once. The same code the app's Settings → Privacy & data runs. A running backend then moves the active
# bank to it in the background (restart it, or pick the model in Settings).
embedding-model-gemma2:
	$(PYTHON) -m api.services.model_fetch

embedding-model-vision:
	$(PYTHON) -m api.services.model_fetch --vision

# Build the macOS app as a proper .app bundle (NOT `swift run`, which produces
# a bundle-less executable whose window never becomes key — that breaks graph
# node clicks and text-field focus). `make run-app` also launches it.
app:
	cd app/CicadaApp && ./bundle.sh

run-app:
	cd app/CicadaApp && ./bundle.sh --run

# Install a release build as a real ~/Applications/Cicada.app — code-signed
# with "Cicada Local" when `make signing-identity` made it, else ad hoc;
# deterministic replace-while-running (quits any live instance first; aborts
# rather than half-copying). Run this occasionally; `make dev` below is the
# everyday loop.
install-app:
	cd app/CicadaApp && ./install_app.sh --release

# Once per Mac: the self-signed "Cicada Local" code-signing identity in the login
# keychain, so every local build keeps macOS's privacy grants (scripts/dev/README.md).
signing-identity:
	scripts/dev/make-signing-identity.sh

# G182 — the installable app (its own Python, code, git and model), built into
# app/CicadaApp/.build/release/Cicada.app and smoke-tested in a temp folder.
# Installs nothing and never opens the app.
release-app:
	cd app/CicadaApp && ./bundle.sh --release --with-backend
	scripts/release/smoke-test.sh app/CicadaApp/.build/release/Cicada.app

# G182 / TODO ruling 19 — a release is a dev → main PR, and merging it is the
# release: CI tags vX.Y.Z at the merge and publishes the GitHub Release.
# `make release VERSION=x.y.z` opens the version-bump PR to dev; once it is
# merged, `make release-pr` opens the dev → main PR. Neither pushes main or
# tags. The owner runs these; see docs/RELEASING.md.
release:
	@if [ -z "$(VERSION)" ]; then echo "usage: make release VERSION=x.y.z"; exit 2; fi
	scripts/release/release.sh bump $(VERSION)

release-pr:
	scripts/release/release.sh pr

# The everyday devloop command (G88): rebuild debug (fast), reinstall over
# ~/Applications/Cicada.app, relaunch. This replaces `swift build &&
# .build/debug/CicadaApp` — that path produces a bundle-less executable whose
# window never becomes key (see bundle.sh's header), so it's strictly worse
# than this even before counting the two-terminal backend juggling it also
# implies. The backend itself does not need restarting here — it runs
# separately under launchd (`com.cicada.backend`) and `make dev` never
# touches it.
dev:
	cd app/CicadaApp && ./install_app.sh --debug --relaunch

# Opt-in: add/remove Cicada from macOS's own Login Items list (System
# Events) — see login_item.sh for why this isn't a hand-rolled LaunchAgent.
login-item:
	cd app/CicadaApp && ./login_item.sh add

no-login-item:
	cd app/CicadaApp && ./login_item.sh remove

# Structural (free, no-LLM) entity-page backfill. MEMORY must be passed
# explicitly on the command line; we refuse the bare default to avoid silently
# rewriting the live memory dir. e.g. make backfill-structural MEMORY=/tmp/m
backfill-structural:
	@if [ "$(origin MEMORY)" != "command line" ]; then \
		echo "MEMORY must be passed explicitly: make backfill-structural MEMORY=/path/to/memory"; \
		exit 2; \
	fi
	$(PYTHON) -m scripts.backfill_entity_pages --memory $(MEMORY) --structural

# The episode vector index (sqlite-vec). benchmarks.rebuild_leann went with LEANN (5e8c5281c), which left this
# target and all-safe/all-full failing on a missing module (G19).
rebuild-episodes:
	$(PYTHON) -c 'import sys; from pathlib import Path; from api.services.vector_index import SqliteVecIndexer; print(SqliteVecIndexer(Path(sys.argv[1])).index_episodes(), "episodes indexed")' '$(MEMORY)'

table1:
	$(PYTHON) -m benchmarks.run_table1 \
		--questions $(QUESTIONS) \
		--memory $(MEMORY) \
		--out $(OUT)/table1

table3:
	$(PYTHON) -m benchmarks.run_table3 \
		--memory $(MEMORY) \
		--queries $(QUERIES) \
		--out $(OUT)/table3

table3-sleep:
	$(PYTHON) -m benchmarks.run_table3 \
		--memory $(MEMORY) \
		--queries $(QUERIES) \
		--sleep-cycle-time \
		$(if $(EPISODE_LIMIT),--episode-limit $(EPISODE_LIMIT),) \
		--out $(OUT)/table3

table3-sleep-smoke:
	$(MAKE) table3-sleep EPISODE_LIMIT=5

ablation:
	$(PYTHON) -m benchmarks.run_ablation \
		--memory $(MEMORY) \
		$(if $(EPISODE_LIMIT),--episode-limit $(EPISODE_LIMIT),) \
		--out $(OUT)/table2

ablation-smoke:
	$(MAKE) ablation EPISODE_LIMIT=5

eval:
	$(PYTHON) -m benchmarks.run_retrieval_eval \
		--questions $(QUESTIONS) \
		--mcp-config $(MCP_CONFIG) \
		--out $(OUT)/retrieval_eval

all-safe: rebuild-episodes table1 table3

all-full: rebuild-episodes table1 table3-sleep ablation
