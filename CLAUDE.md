# CLAUDE.md

**Cicada**: a personal memory for AI agents. Capture (Awake) writes raw episodes with no model; a nightly batch (Sleep)
consolidates them into a git-versioned markdown knowledge graph, served over MCP. Why it exists and the design
principles: [`docs/goals/mission.md`](docs/goals/mission.md).

## Before you change something

- **The rails are binding:** [`docs/architecture/rails.md`](docs/architecture/rails.md), one section per area. Read the
  section for the area you touch; `api/tests/crucial.txt` names the tests that guard each one.
- **A ruling is binding** ([`docs/goals/TODO.md`](docs/goals/TODO.md)): revisit one only on the trigger its row names,
  and only after reading why it was made. Several were reached by disproving the obvious answer.
- **The backlog** is [`docs/goals/memory-evolution.md`](docs/goals/memory-evolution.md): one `G<n>` row per idea, never
  renumbered; cite the id in commits and PR bodies; when you learn something, edit the row, never open a second one.
  How the work is run: [`docs/goals/working-method.md`](docs/goals/working-method.md).

## Where the detail lives (read the doc for the area you touch)

| Area | Doc |
|---|---|
| Capture (Awake), the Sleep cycle, the drain, entity promotion, temporal decay | [`docs/architecture/capture-and-sleep.md`](docs/architecture/capture-and-sleep.md) |
| Markdown + git storage, the entity schema, decay classes, claims and evidence, sources (G61), pictures and logos, backlogs, `_state.md` and the handshake, the derived indexes, the telemetry ledger, git trailers and commits | [`docs/architecture/storage.md`](docs/architecture/storage.md) |
| The MCP tools, recall, implicit recall, video watch, reading with the person's own agent | [`docs/architecture/mcp.md`](docs/architecture/mcp.md) |
| The companion app: shell, Settings, Home, onboarding, engines, integrations, agents, skills, Sources, Clusters, the Feed, Projects, the Sleep page, the find palette, the demo, brand marks, design direction D, the Reader | [`docs/architecture/app.md`](docs/architecture/app.md) |
| API auth, ETags and their client mappings, endpoint traps | [`docs/architecture/api.md`](docs/architecture/api.md) |
| The graph explorer, the entity card, the unified inbox, the Sleep trigger and schedule, conversation upload | [`docs/architecture/features.md`](docs/architecture/features.md) |
| The three network gates, the remote connector, the ToS rail, credentials, video | [`docs/architecture/network.md`](docs/architecture/network.md) |
| Headless: the server without the app, its systemd unit, the primary-writer topology (G181) | [`docs/architecture/headless.md`](docs/architecture/headless.md) |
| The binding rails of every area, in short form | [`docs/architecture/rails.md`](docs/architecture/rails.md) |

A PR updates the area doc its change makes wrong and its line in
[`docs/goals/feature-status.md`](docs/goals/feature-status.md); it touches `rails.md` only when a rail changes.

## Working here

`api/` FastAPI backend, `app/` SwiftUI macOS app, `mcp/` the MCP server, `memory/` the runtime bank (gitignored).
Branch from `dev`; PRs go to `dev`; a release is a PR from `dev` to `main` (ruling 19). Tests: `make test-changed`
runs what your change affects, `api/.venv/bin/python -m pytest -q api/tests/<file>` one file.

**Privacy rule (standing, 2026-09-02).** Nothing personal about the owner or anyone in their life
goes into `docs/goals/`, this file, a plan, a commit message, or a PR body: no names of other
people, employers, clients or companies from the bank; no episode or inbox titles; no quoted
conversation or claim text; no URLs, handles or contact details. The owner's own *thoughts and
ideas* are fine to quote — a row starting "Rodrigo 2026-09-01: …" carrying a design opinion is the
intended voice. When a row needs an example, use placeholders (`<surname-a>`, `alpha-project`,
`bob-example`) and say "real values redacted". **The repo is public; the bank is not, and the line
between them is this rule.**

