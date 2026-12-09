//! Cicada for Windows (G187, slice 2): the web UI the backend serves at `/ui`, in a window of its own, with a tray.
//!
//! The shell is "the app" the rails mean: it reads Cicada's own token (`<CICADA_HOME>/api_token`, the file the
//! backend wrote) and hands it to the page for this session only (`sessionStorage`, on the backend's origin and no
//! other), so there is nothing to pair and no copy of the token is written anywhere. The window opens on a small
//! bundled page that waits for the backend (`launcher/`), then moves to `/ui/`. Every other address opens in the
//! person's own browser; the window never shows another site. No IPC is exposed to any page (no capabilities).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{env, fs, path::PathBuf};

use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::NewWindowResponse,
    AppHandle, Manager, Url, WebviewUrl, WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_opener::OpenerExt;

/// Started by "Start at sign-in": the window stays hidden, the tray is there.
const HIDDEN_ARG: &str = "--hidden";

fn cicada_home() -> PathBuf {
    if let Some(home) = env::var_os("CICADA_HOME").filter(|h| !h.is_empty()) {
        return PathBuf::from(home);
    }
    let user = env::var_os("USERPROFILE").or_else(|| env::var_os("HOME")).map(PathBuf::from).unwrap_or_default();
    user.join(".cicada")
}

/// The backend's port: `CICADA_PORT`, as the installer and the backend read it, else 8000.
fn port() -> u16 {
    env::var("CICADA_PORT").ok().and_then(|p| p.trim().parse().ok()).filter(|p| *p > 0).unwrap_or(8000)
}

fn token() -> String {
    fs::read_to_string(cicada_home().join("api_token")).map(|t| t.trim().to_string()).unwrap_or_default()
}

/// Runs before any script of every page the window loads. Names the backend for the launcher, and puts the token in
/// session storage only when the page IS the backend (`api.js` reads it there first).
fn init_script(base: &str, token: &str) -> String {
    let base_js = serde_json::to_string(base).unwrap_or_else(|_| "\"\"".into());
    let token_js = serde_json::to_string(token).unwrap_or_else(|_| "\"\"".into());
    format!(
        r#"(function () {{
  var base = {base_js};
  window.__CICADA__ = {{ base: base, shell: true }};
  if (window.location.origin === base && {token_js}) {{
    try {{ window.sessionStorage.setItem("cicada.webui.token", {token_js}); }} catch (e) {{}}
  }}
}})();"#
    )
}

/// The window's own pages: the bundled launcher (`tauri://localhost` on macOS and Linux, `http://tauri.localhost` on
/// Windows) and the backend itself.
fn is_own(url: &Url, base: &str) -> bool {
    url.scheme() == "tauri" || url.host_str() == Some("tauri.localhost") || url.origin().ascii_serialization() == base
}

fn open_outside(app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "http" | "https" | "mailto") {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.unminimize();
        let _ = window.show();
        let _ = window.set_focus();
    }
}

fn main() {
    let base = format!("http://127.0.0.1:{}", port());
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| show_main(app)))
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, Some(vec![HIDDEN_ARG])))
        .setup(move |app| {
            let hidden = env::args().any(|a| a == HIDDEN_ARG);
            let nav_base = base.clone();
            let nav_app = app.handle().clone();
            let new_app = app.handle().clone();
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Cicada")
                .inner_size(1100.0, 760.0)
                .min_inner_size(480.0, 520.0)
                .center()
                .visible(!hidden)
                .initialization_script(init_script(&base, &token()))
                .on_navigation(move |url| {
                    if is_own(url, &nav_base) {
                        return true;
                    }
                    open_outside(&nav_app, url);
                    false
                })
                .on_new_window(move |url, _features| {
                    open_outside(&new_app, &url);
                    NewWindowResponse::Deny
                })
                .build()?;

            // Closing the window keeps Cicada in the tray; Quit is in the tray's menu.
            let hide = window.clone();
            window.on_window_event(move |event| {
                if let WindowEvent::CloseRequested { api, .. } = event {
                    api.prevent_close();
                    let _ = hide.hide();
                }
            });

            let open_item = MenuItem::with_id(app, "open", "Open Cicada", true, None::<&str>)?;
            let at_sign_in = app.autolaunch().is_enabled().unwrap_or(false);
            let login_item = CheckMenuItem::with_id(app, "login", "Start at sign-in", true, at_sign_in, None::<&str>)?;
            let quit_item = MenuItem::with_id(app, "quit", "Quit Cicada", true, None::<&str>)?;
            let separator = PredefinedMenuItem::separator(app)?;
            let menu = Menu::with_items(app, &[&open_item, &login_item, &separator, &quit_item])?;
            let login = login_item.clone();
            let mut tray = TrayIconBuilder::with_id("main")
                .tooltip("Cicada")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .on_menu_event(move |app, event| match event.id().as_ref() {
                    "open" => show_main(app),
                    "login" => {
                        let auto = app.autolaunch();
                        let _ = if auto.is_enabled().unwrap_or(false) { auto.disable() } else { auto.enable() };
                        let _ = login.set_checked(auto.is_enabled().unwrap_or(false));
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .on_tray_icon_event(|tray, event| {
                    if let TrayIconEvent::Click { button: MouseButton::Left, button_state: MouseButtonState::Up, .. } =
                        event
                    {
                        show_main(tray.app_handle());
                    }
                });
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.build(app)?;
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Cicada's window could not start");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_token_goes_only_to_the_backends_origin() {
        let script = init_script("http://127.0.0.1:8000", "tok\"en");
        assert!(script.contains("window.location.origin === base"));
        assert!(script.contains(r#""tok\"en""#), "the token is a JSON string, never raw script");
    }

    #[test]
    fn only_the_launcher_and_the_backend_are_the_windows_own() {
        let base = "http://127.0.0.1:8000";
        for own in ["http://127.0.0.1:8000/ui/", "http://tauri.localhost/index.html", "tauri://localhost/index.html"] {
            assert!(is_own(&Url::parse(own).unwrap(), base), "{own}");
        }
        for other in ["http://127.0.0.1:8001/ui/", "http://localhost:8000/ui/", "https://example.org/", "file:///c:/x"] {
            assert!(!is_own(&Url::parse(other).unwrap(), base), "{other}");
        }
    }
}
