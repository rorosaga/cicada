# Cicada for Windows (G187)

A Tauri shell around the web UI the backend serves at `/ui` (`api/web/`). It adds what a browser tab cannot: a window
of its own, a tray, and starting at sign-in. Design and rails: `docs/architecture/headless.md`, "The desktop shell".

- `src-tauri/src/main.rs`: the window (fitted to the screen's work area, its size remembered), the tray, and the token
  handed to the page for the session.
- `test/window.ps1`: the runner's check of the built window, with the screen captured.
- `launcher/`: the page the window opens on; it waits for the backend, then moves to `/ui/`.
- Icons are made on the runner from the Mac app's own art (`tauri icon`), never committed.

Built only on CI (`.github/workflows/desktop.yml`, `windows-latest`): an unsigned `cicada-desktop.exe` and an
unsigned per-user NSIS installer as artifacts. Nothing is signed and no release is published.

To build by hand on Windows (Rust and Node installed):

```
cd desktop/src-tauri
npx @tauri-apps/cli@2 icon ../../app/CicadaApp/Art/AppIcon/Cicada-1024.png -o icons
cd ..
npx @tauri-apps/cli@2 build --bundles nsis
```
