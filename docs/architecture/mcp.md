# The MCP surface

Moved word for word from `CLAUDE.md` on 2026-10-01, when that file passed Claude Code's size limit (it is loaded into every
session). **`rails.md` keeps the rails, `CLAUDE.md` the map; this file keeps the detail.** A rail stated there binds here too. When
a change makes this file wrong, update it in the same PR (repository paths below are relative to the repository root).

## Where the detail is

Read the topic you are touching. A change that makes a topic file wrong updates that file; a new heading
gets its line here. A note elsewhere that quotes this file and a title means the topic file that holds it:
`grep -rn "<title>" docs/architecture/mcp/`.

### [Recall, search and reading a page](mcp/recall.md)

Read when changing what recall, detail, search or a pending read returns, or a join made in conversation.


### [Continue, projects, checks, backlog and design](mcp/work.md)

Read when changing `cicada_continue`, a project, record-check, backlog or design tool.


### [Reading in the person's browser and exploring sites](mcp/browser.md)

Read when changing the reading queue, the browser tools, saved lists on a site or site exploration.


### [Saves and lists from connected sources](mcp/saves.md)

Read when changing what an agent records for a list, a capture or an explored page.


### [The plugin, hooks and notes](mcp/hooks.md)

Read before changing a hook, the plugin or the note added to a prompt.


### [Antigravity, continuity and questions in conversation](mcp/conversation.md)

Read when changing session resume or how and when a question is asked in a chat.


### [Ask](mcp/ask.md)

Read when changing `cicada_ask` or `/ask`.


### [Skill proposals, clients and the CLI](mcp/cli.md)

Read when changing the `cicada` command, a client machine's tool door or hook status.


### [Stdio, the tool-call contract, triggers, remote and reminders](mcp/contract.md)

Read before adding or changing any tool, on either door.

- <a id="stdio-hygiene-the-2026-10-22-hyrum-audit-g199s-integrity-cases-g200-a8a10a11"></a>[Stdio hygiene (the 2026-10-22 Hyrum audit: G199's integrity cases, G200 A8/A10/A11)](mcp/contract.md#stdio-hygiene-the-2026-10-22-hyrum-audit-g199s-integrity-cases-g200-a8a10a11)
- <a id="the-tool-call-contract-g199-g200-a7a9-hyrum-audit-a1a4a6-2026-10-22"></a>[The tool-call contract (G199, G200 A7/A9, Hyrum audit A1/A4/A6; 2026-10-22)](mcp/contract.md#the-tool-call-contract-g199-g200-a7a9-hyrum-audit-a1a4a6-2026-10-22)
- <a id="trigger-traces-the-call-that-made-a-write-g118-slice-3-2026-12-07"></a>[Trigger traces: the call that made a write (G118 slice 3, 2026-12-07)](mcp/contract.md#trigger-traces-the-call-that-made-a-write-g118-slice-3-2026-12-07)
- <a id="a-hookless-apps-own-connection-ruling-57-owner-2026-11-04"></a>[A hookless app's own connection (ruling 57, owner 2026-11-04)](mcp/contract.md#a-hookless-apps-own-connection-ruling-57-owner-2026-11-04)
- <a id="the-meaning-leg-fills-the-prompts-room-g148-2026-11-07"></a>[The meaning leg fills the prompt's room (G148, 2026-11-07)](mcp/contract.md#the-meaning-leg-fills-the-prompts-room-g148-2026-11-07)
- <a id="recording-tools-join-the-list-when-theyre-needed-g148-owner-2026-11-06"></a>[Recording tools join the list when they're needed (G148, owner 2026-11-06)](mcp/contract.md#recording-tools-join-the-list-when-theyre-needed-g148-owner-2026-11-06)
- <a id="the-remote-connectors-sign-in-and-capture-ruling-32-owner-2026-10-19"></a>[The remote connector's sign-in and capture (ruling 32, owner 2026-10-19)](mcp/contract.md#the-remote-connectors-sign-in-and-capture-ruling-32-owner-2026-10-19)
- <a id="remote-speed-mcp_speed-2026-12-02"></a>[Remote speed (mcp_speed, 2026-12-02)](mcp/contract.md#remote-speed-mcp_speed-2026-12-02)
- <a id="reminders-g272-ruling-108-owner-2026-12-09"></a>[Reminders (G272, ruling 108, owner 2026-12-09)](mcp/contract.md#reminders-g272-ruling-108-owner-2026-12-09)

### [Cicada's own agent](mcp/agent.md)

Read when changing the agent that works open questions, its compartments or gates.

- <a id="cicadas-own-agent-ruling-84-owner-2026-11-25"></a>[Cicada's own agent (ruling 84, owner 2026-11-25)](mcp/agent.md#cicadas-own-agent-ruling-84-owner-2026-11-25)
