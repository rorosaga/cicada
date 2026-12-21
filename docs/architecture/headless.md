# Headless: Cicada on a server, without the app (G181)

The backend, Sleep, the CLI and the MCP server run on a Linux (or macOS) machine with no companion app. The topology,
the options it was chosen over, and the later phases are in
[`docs/research/2026-10-15-headless-server.md`](../research/2026-10-15-headless-server.md). This page describes what
ships.

## Where the detail is

Read the topic you are touching. A change that makes a topic file wrong updates that file; a new heading
gets its line here.

### [Installing a server](headless/install.md)

Read when changing how a server is installed, or what it keeps in `~/.cicada`.

- <a id="the-topology"></a>[The topology](headless/install.md#the-topology)
- <a id="install"></a>[Install](headless/install.md#install)
- <a id="one-line-on-linux"></a>[One line, on Linux](headless/install.md#one-line-on-linux)
- <a id="a-release-bundle-linux-x86_64-and-arm64-macos-arm64"></a>[A release bundle (Linux x86_64 and arm64, macOS arm64)](headless/install.md#a-release-bundle-linux-x86_64-and-arm64-macos-arm64)
- <a id="homebrew-macos-and-linux"></a>[Homebrew (macOS and Linux)](headless/install.md#homebrew-macos-and-linux)
- <a id="from-a-clone"></a>[From a clone](headless/install.md#from-a-clone)
- <a id="cicada-on-a-server"></a>[`~/.cicada` on a server](headless/install.md#cicada-on-a-server)

### [Running a server and its clients](headless/running.md)

Read when changing Sleep or plan setup on a server, its commits, or how the Mac and other machines call it.

- <a id="sleep-on-a-server"></a>[Sleep on a server](headless/running.md#sleep-on-a-server)
- <a id="setting-a-plan-up-on-a-server"></a>[Setting a plan up on a server](headless/running.md#setting-a-plan-up-on-a-server)
- <a id="commits-with-no-git-identity"></a>[Commits with no git identity](headless/running.md#commits-with-no-git-identity)
- <a id="clients-on-other-machines-phase-2"></a>[Clients on other machines (phase 2)](headless/running.md#clients-on-other-machines-phase-2)
- <a id="the-mac-app-as-a-client-phase-3"></a>[The Mac app as a client (phase 3)](headless/running.md#the-mac-app-as-a-client-phase-3)
- <a id="what-works-headless-today-and-what-waits"></a>[What works headless today, and what waits](headless/running.md#what-works-headless-today-and-what-waits)

### [Copies and moving the home](headless/replicas.md)

Read when changing the published log, a computer's copy of the memory, or moving the home.

- <a id="the-home-publishes-its-log-g132-phase-1-ruling-51ade--built-off-by-default"></a>[The home publishes its log (G132 phase 1, ruling 51a/d/e — built, off by default)](headless/replicas.md#the-home-publishes-its-log-g132-phase-1-ruling-51ade--built-off-by-default)
- <a id="a-computer-keeps-a-copy-g132-phase-1-b-ruling-51ade2--built-off-unless-set"></a>[A computer keeps a copy (G132 phase 1 B, ruling 51a/d/e2 — built, off unless set)](headless/replicas.md#a-computer-keeps-a-copy-g132-phase-1-b-ruling-51ade2--built-off-unless-set)
- <a id="moving-the-home-g132-phase-2-ruling-51a--built-only-while-a-memory-is-shared"></a>[Moving the home (G132 phase 2, ruling 51a — built, only while a memory is shared)](headless/replicas.md#moving-the-home-g132-phase-2-ruling-51a--built-only-while-a-memory-is-shared)

### [Second home, ways to reach the home, and backup](headless/reach.md)

Read when bringing in a second home, or changing the relay, the tailnet node, the routes or backups.

- <a id="bringing-in-a-second-home-g132-ruling-109--built-the-plan-apply-journal-and-undo-the-seal-and-the-stores-the-paired-path"></a>[Bringing in a second home (G132, ruling 109 — built: the plan; apply, journal and undo; the seal and the stores; the paired path)](headless/reach.md#bringing-in-a-second-home-g132-ruling-109--built-the-plan-apply-journal-and-undo-the-seal-and-the-stores-the-paired-path)
- <a id="direct-first-the-relay-as-fallback-g132-phase-3b--built-off-unless-a-relay-is-set"></a>[Direct first, the relay as fallback (G132 phase 3b — built, off unless a relay is set)](headless/reach.md#direct-first-the-relay-as-fallback-g132-phase-3b--built-off-unless-a-relay-is-set)
- <a id="cicadas-own-tailnet-node-g132-ruling-51g-2026-12-04--the-homes-node-built"></a>[Cicada's own tailnet node (G132 ruling 51g, 2026-12-04 — the home's node built)](headless/reach.md#cicadas-own-tailnet-node-g132-ruling-51g-2026-12-04--the-homes-node-built)
- <a id="the-route-list-and-the-home-network-door-g132-ruling-51f--built-on-while-a-memory-is-shared"></a>[The route list and the home-network door (G132 ruling 51f — built; on while a memory is shared)](headless/reach.md#the-route-list-and-the-home-network-door-g132-ruling-51f--built-on-while-a-memory-is-shared)
- <a id="backup-to-one-of-your-computers-g282--built-off-by-default"></a>[Backup to one of your computers (G282 — built, off by default)](headless/reach.md#backup-to-one-of-your-computers-g282--built-off-by-default)

### [Windows, and what is decided but not built](headless/windows.md)

Read when working on Windows, or before building a part of ruling 51 that does not exist yet.

- <a id="windows-g187-in-progress"></a>[Windows (G187, in progress)](headless/windows.md#windows-g187-in-progress)
- <a id="decided-not-built-g132-ruling-51"></a>[Decided, not built (G132, ruling 51)](headless/windows.md#decided-not-built-g132-ruling-51)
