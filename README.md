<p align="center">
  <a href="https://cicada.rorosaga.com"><picture>
    <source media="(max-width: 767px) and (prefers-color-scheme: dark)" srcset="docs/brand/diagrams/top-narrow-dark.png" />
    <source media="(max-width: 767px)" srcset="docs/brand/diagrams/top-narrow-light.png" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/diagrams/top-wide-dark.png" />
    <img src="docs/brand/diagrams/top-wide-light.png" alt="Cicada: the green pixel head of its bookworm, in a burst of green dots" width="880" />
  </picture></a>
</p>

<h1 align="center">One memory for every AI you talk to</h1>

<p align="center">
  <strong>Cicada is open-source memory for you and your AI agents.</strong><br />
  It remembers what you say, save and decide, as plain markdown files on your own computer,
  and shares them with Claude Code, Codex, Cursor, ChatGPT and others over <a href="https://modelcontextprotocol.io">MCP</a>.
</p>

<p align="center">
  <a href="https://github.com/rorosaga/cicada/releases/latest"><b>Download for Mac</b></a> ·
  <a href="https://cicada.rorosaga.com"><b>Website</b></a> ·
  <a href="#connect-your-agents">Connect an agent</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="docs/architecture">Docs</a>
</p>

<p align="center">
  <a href="https://github.com/rorosaga/cicada/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/rorosaga/cicada?style=flat-square&color=7fc43a" /></a>
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/rorosaga/cicada?style=flat-square&color=7fc43a" /></a>
</p>

<!-- App picture 1 of 2: Home, on the demo memory. To change it, replace home-light.png and home-dark.png (1760 px wide). -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/home-dark.png" />
    <img src="docs/screenshots/home-light.png" alt="Cicada's Home page with made-up memories: one box to search or ask, and one question waiting for an answer" width="880" />
  </picture>
</p>

- **Tell one assistant, and the others know.** The ones you connect read the same memory.
- **Every page is a file.** Markdown with links, in a folder with its git history. No Cicada cloud, no account.
- **You can check it.** Cicada keeps the words a fact came from, who said them and when.
- **It lets go.** What you stop mentioning fades. Mention it again and it comes back.

Cicada is free, MIT licensed and in beta: expect rough edges.

## How it works

Cicada handles a day the way a brain does: it takes things in while you are awake and sorts them out while you sleep.

<p align="center">
  <picture>
    <source media="(max-width: 767px) and (prefers-color-scheme: dark)" srcset="docs/brand/diagrams/loop-narrow-dark.svg" />
    <source media="(max-width: 767px)" srcset="docs/brand/diagrams/loop-narrow-light.svg" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/diagrams/loop-wide-dark.svg" />
    <img src="docs/brand/diagrams/loop-wide-light.svg" alt="Four steps in a circle. Awake: what you say and save is written down as it is, and no model runs. Sleep: an engine you choose reads it and sorts it into pages. Memory: markdown files in a folder you own, linked, with their sources. Your assistants: the ones you connect can read it, and add to it, if you allow it. The next conversation comes in the same way." />
  </picture>
</p>

**Awake.** In Claude Code, Codex, Cursor and others a hook saves each conversation as it happens, so saving does not depend
on a model remembering to do it. Apps with no hook, like ChatGPT, pass their turns on themselves. Links, notes and meetings
come in too, each as a dated file in `episodes/`. The keys, tokens and one-time codes Cicada recognizes are taken out first.

**Sleep.** On a schedule, or when you press the button, the new episodes go through five stages.

<p align="center">
  <picture>
    <source media="(max-width: 767px) and (prefers-color-scheme: dark)" srcset="docs/brand/diagrams/sleep-narrow-dark.svg" />
    <source media="(max-width: 767px)" srcset="docs/brand/diagrams/sleep-narrow-light.svg" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/diagrams/sleep-wide-dark.svg" />
    <img src="docs/brand/diagrams/sleep-wide-light.svg" alt="The five stages of Sleep, following one sentence: the launch moved to March. 1, Extract: it picks out who and what, and the facts about them. 2, Resolve: the launch is the page you already have, not a new one. 3, Settle: new replaces old, February gives way to March, and the old is kept as the past. 4, Patterns: a habit seen more than once gets a skill page of its own. 5, Questions: what it can't tell, it asks you, and then it saves its work in git." />
  </picture>
</p>

**Every page can be checked.** A fact keeps the exact stretch of the conversation behind it. If the words can't be found,
the fact is kept without a quote; Cicada never makes one up. What an agent adds is signed with that agent's name.

<p align="center">
  <picture>
    <source media="(max-width: 767px) and (prefers-color-scheme: dark)" srcset="docs/brand/diagrams/words-narrow-dark.svg" />
    <source media="(max-width: 767px)" srcset="docs/brand/diagrams/words-narrow-light.svg" />
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/diagrams/words-wide-dark.svg" />
    <img src="docs/brand/diagrams/words-wide-light.svg" alt="A page, launch.md, says the launch is in March. It points at the words it came from, said by you on 18 December, in the file ep_2026-12-18_001.md: The launch moved to March, the printer needs two more weeks." />
  </picture>
</p>

**And it fades.** A trip fades in weeks, a preference slowly, and a link you saved not at all. What came up often lasts
longer. Nothing is deleted: a page that fades is put away, and comes back when you mention it.

**Then ask.** From an assistant you connected, or in the app. The answer shows what it rests on.

<!-- App picture 2 of 2: an answer with the words behind it. To change it, replace answer-light.png and answer-dark.png (1760 px wide). -->
<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/answer-dark.png" />
    <img src="docs/screenshots/answer-light.png" alt="A question asked in Cicada, on made-up memories: a short answer, and below it the pages and the quoted words it rests on" width="880" />
  </picture>
</p>

## Install

**Ask your agent.** Paste this into Claude Code, Codex, Cursor, Gemini CLI or any agent that can run commands on your
computer. It asks you before it installs anything and before it connects itself, and ends with what is left for you.
[What each step does](install.md#ask-your-agent).

```text
Set up Cicada on this computer for me. It is an open-source memory that my AI agents share, kept on this computer: https://github.com/rorosaga/cicada

Use only the commands below. Never use sudo, and never ask me for a key or a password. If a step fails, stop and show me the error.

1. If ~/.cicada/bin/cicada or ~/.local/bin/cicada is already here, go to step 4.
2. Tell me what you will install and where, and wait for my yes. On a Mac with Apple silicon: the Cicada app, in ~/Applications (a 230 MB download). On Linux: its server, in ~/.local/share/cicada (about 0.5 GB). On anything else, stop and tell me.
3. Download the installer, then run it.
   Mac: f=$(mktemp) && curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh -o "$f" && bash "$f"
   Linux: f=$(mktemp) && curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh -o "$f" && bash "$f" --no-agents --fetch-uv
4. Connect yourself. Run ~/.cicada/bin/cicada connect on a Mac, or ~/.local/bin/cicada connect on Linux. It changes nothing yet: it shows what would connect you, and no other agent. Show me, and when I say yes, run it again with --yes.
5. Tell me what it says is left for me to do.

What each step does: https://github.com/rorosaga/cicada/blob/main/install.md
```

**Mac** (Apple silicon, macOS 14 or later). [Download the latest release](https://github.com/rorosaga/cicada/releases/latest),
open the disk image and drag Cicada onto Applications. It is signed and notarized by Apple, brings its own Python,
git and search, and updates itself.

Or with Homebrew:

```sh
brew tap rorosaga/cicada https://github.com/rorosaga/cicada
brew install --cask rorosaga/cicada/cicada
```

Cicada needs an engine to read with, and you choose it: a Claude or ChatGPT plan you already have, through Claude Code or
Codex, or an API key. The first launch walks you through it. *Try the demo* lets you look around first.

<details>
<summary><strong>One line in Terminal, a Linux server, or from source</strong></summary>

**A Mac, in Terminal.** Installs the latest release into `~/Applications` and opens it.

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-release.sh | bash
```

**Linux with systemd, no app.** Run as the user who will own the memory. It needs `git`, `curl` and
[uv](https://github.com/astral-sh/uv), and says which one is missing.

```sh
curl -fsSL https://raw.githubusercontent.com/rorosaga/cicada/main/scripts/install-server.sh | bash
```

The service binds to `127.0.0.1` only. Run the same line to update; add `-s -- --uninstall` after `bash` to remove
everything but the memory. Reaching it from your other machines: [`docs/architecture/headless.md`](docs/architecture/headless.md).

**Homebrew** (Mac or Linux): the backend, the `cicada` command and the MCP server, without the app.

```sh
brew tap rorosaga/cicada https://github.com/rorosaga/cicada
brew install rorosaga/cicada/cicada
cicada-setup
```

**From source.** Needs Python 3.12, [uv](https://github.com/astral-sh/uv) and the Xcode command line tools.

```sh
git clone https://github.com/rorosaga/cicada.git && cd cicada
./install.sh     # venv, memory folder, MCP registration, background service
make dev         # build the app, install it, launch
make doctor      # health checks, any time
```

`install.sh` is idempotent. Read [`CLAUDE.md`](CLAUDE.md) before changing anything. Never `swift run` the app: it has no
bundle, so its window never takes focus.

</details>

## Connect your agents

**Claude Code** has a plugin: the memory tools, a skill, and hooks that save each session and add what Cicada remembers
before you ask.

```
/plugin install cicada --marketplace rorosaga/cicada
```

Leave the plugin's settings empty if the app is installed. From a source checkout, set `cicada_repo` to the checkout.

**Everything else** is on the app's Agents page, which gives you the text to paste into each one.

| How it connects | Agents |
|---|---|
| Hooks that save every turn, plus MCP | Claude Code, Codex, Cursor, Gemini CLI, Antigravity, T3 Code |
| MCP on this computer | Claude Desktop, OpenCode, Hermes, OpenClaw, Grok Build, GitHub Copilot, Zed, Devin, Warp, Amp |
| Through the remote connector | claude.ai, ChatGPT, Grok, the Gemini app, Muse |

The remote connector is off until you turn it on. It serves only the memory tools, through an address you open yourself:
[`docs/connect-remote-apps.md`](docs/connect-remote-apps.md).

## What you can bring in

- **Conversations** from your coding agents, claude.ai and ChatGPT, exports from AI providers, and meeting transcripts.
- **What you save:** links, articles, papers, browser bookmarks and tab groups, RSS, and saved lists from YouTube, X,
  Instagram, LinkedIn, Reddit, Pinterest, TikTok, Spotify and Goodreads.
- **What is on your Mac:** Notes (never a locked one), Calendar, Contacts, folders you pick, voice memos and photos, and
  the Messages, WhatsApp and Telegram chats you tick.
- **Books and code:** a page for each book with your highlights, and, once you connect GitHub, a page for each of your repositories.

## Privacy

- Your memory is a folder on your disk. Nothing syncs unless you set it up, and nothing outside your
  computer can reach it unless you turn on the remote connector or connect a device.
- The engine you choose reads the text it works on, and an assistant you connect reads what it looks up. Text that looks
  like a secret is held back from the engine and shown to you.
- By default Cicada also asks public services for things like logos, link titles, weather and updates. The
  [privacy policy](https://cicada.rorosaga.com/privacy) lists each one and how to stop it.
- This repository never holds anyone's memory. Every example and picture in it is made up.

## Measured

Early results from our own runs of two public benchmarks, set against other memory systems. The other systems ran behind
the benchmark's own agent loop. Cicada ran as shipped, with its own. The model name and the judge were the same.

| | Cicada (`cicada_ask`, as shipped), runs on 9 to 12 Dec | Other memory systems, measured once on 9 Dec |
|---|---|---|
| **LoCoMo**: 200 questions about 5 long conversations, banks slept | 173 to 184 right (87 to 92%), average 177.1 | 177, 171 and 169 |
| **LongMemEval_S**: 100 questions, nothing slept | 78 to 88 right, average 82.5 | 86 and 83 |

The same Cicada code swung by up to 11 questions on LoCoMo between runs on different days, so a single run says less
than the range does. We make no claim of being ahead on either benchmark. On LongMemEval_S Cicada's average is below
both other systems.

<details>
<summary><strong>How this was measured, and what it does not cover</strong></summary>

Cicada is shown as a range and an average: the app's own version, 13 runs of LoCoMo and 10 of LongMemEval_S from 9 to 12
December 2026, every complete one stored as of 14 December. The other memory systems were measured once, on 9 December
2026. The harness is in [`benchmarks/public`](benchmarks/public), and the home page of the site draws the same numbers.

What this does not cover. LoCoMo banks hold 3 to 11 pages. The one larger test, 3,128 conversations, had only 33 pages.
These are retrieval benchmarks, not a test of a real bank at its full size.

Older runs of the same benchmarks, which README versions before this one quoted (163 of 200 and 79 of 100), used a
smaller model to answer and a different, earlier harness. They are not comparable with the table. Their notes, which also
hold the tool list's token cost, the languages tried (German, Arabic, Japanese, Chinese) and what was dropped:
[`2026-11-09-why-full-context-wins-on-locomo.md`](docs/research/2026-11-09-why-full-context-wins-on-locomo.md),
[`2026-11-06-memory-before-sleep.md`](docs/research/2026-11-06-memory-before-sleep.md).

</details>

## Questions

**Can ChatGPT and Claude Code share one memory?** Yes. Claude Code connects through a plugin and hooks, ChatGPT through
the remote connector.

**Do I need an API key?** No. A signed-in Claude Code or Codex plan works too. With nothing chosen, Cicada uses a plan it
finds and says which. A local model runs only if you choose one.

**What does it run on?** The app needs an Apple silicon Mac with macOS 14 or later. A server without the app runs on
Linux with systemd, on x86_64 and arm64.

**Is it a local-first MCP memory server?** Yes. The files, the search index and the MCP server are on your own computer.

**Why build it?** An assistant knows a conversation, and a life is much longer than that. Cicada began as a bachelor's
thesis at IE University, shaped by *Welcome to the Era of Experience* (Silver and Sutton, 2025) and *WikiSkill* (Tang et
al., 2026).

## Docs

| Area | Read |
|---|---|
| Capture, Sleep, fading | [`capture-and-sleep.md`](docs/architecture/capture-and-sleep.md) |
| Files, git, facts and their sources | [`storage.md`](docs/architecture/storage.md) |
| MCP tools and the command line | [`mcp.md`](docs/architecture/mcp.md) |
| The app, its HTTP API | [`app.md`](docs/architecture/app.md), [`api.md`](docs/architecture/api.md) |
| What goes over the network, running without the app | [`network.md`](docs/architecture/network.md), [`headless.md`](docs/architecture/headless.md) |
| Releases, design rules, research | [`RELEASING.md`](docs/RELEASING.md), [`design`](docs/design/DESIGN_RULES.md), [`research`](docs/research) |
| The backlog and what is settled | [`memory-evolution.md`](docs/goals/memory-evolution.md), [`TODO.md`](docs/goals/TODO.md) |

## Contributing

Pull requests are welcome, against `dev`. Read the backlog in [`docs/goals/`](docs/goals/) before proposing something, and
[`CLAUDE.md`](CLAUDE.md) before changing something: it lists the rules a change must not break. Update an area's doc in
the same pull request, and keep anything personal out of the repository.

To report a bug, use Help, then *Report a Problem…* in the app, which shows you the report before anything is sent, or
[open an issue](https://github.com/rorosaga/cicada/issues).

Cicada is free. If it is useful to you, you can [help keep it going](https://github.com/sponsors/rorosaga).

<!-- sponsors:start (shows only when there is someone to name) -->
<!-- sponsors:end -->

## License

[MIT](LICENSE), © 2026 Rodrigo Sagastegui.
