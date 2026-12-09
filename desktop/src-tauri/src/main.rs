//! Cicada for Windows (G187, slice 2): the web UI the backend serves at `/ui`, in a window of its own, with a tray.
//!
//! The shell is "the app" the rails mean: it reads Cicada's own token (`<CICADA_HOME>/api_token`, the file the
//! backend wrote) and hands it to the page for this session only (`sessionStorage`, on the backend's origin and no
//! other), so there is nothing to pair and no copy of the token is written anywhere. The window opens on a small
//! bundled page that waits for the backend (`launcher/`), then moves to `/ui/`. Every other address opens in the
//! person's own browser; the window never shows another site. No IPC is exposed to any page (no capabilities).

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::{
    env, fs,
    path::PathBuf,
    sync::{Arc, Mutex},
};

use tauri::{
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent},
    webview::NewWindowResponse,
    AppHandle, LogicalSize, Manager, PhysicalPosition, PhysicalSize, Runtime, Url, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder, WindowEvent,
};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt};
use tauri_plugin_opener::OpenerExt;

/// Writes the window's place to disk; held by the app so Quit can call it too.
struct Keep(Box<dyn Fn() + Send + Sync>);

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

/// The size the window opens at the first time, in logical pixels; `fit` shrinks it on a smaller screen.
const FIRST_SIZE: (f64, f64) = (1100.0, 760.0);
/// Where the window's size and place are kept between launches, in the shell's own config folder.
const PLACE_FILE: &str = "window.json";

/// A rectangle in physical pixels: the monitor's work area, or the window with its frame.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Rect {
    x: i32,
    y: i32,
    w: u32,
    h: u32,
}

/// Where the window goes: inside the work area (the screen less the taskbar), never wider or taller than it, so the
/// composer at the bottom of the chat is never behind the taskbar. A first launch is centred; a remembered place is
/// kept, only moved as far as it takes to be fully on the screen.
fn fit(work: Rect, outer: Rect, centre: bool) -> Rect {
    let (w, h) = (outer.w.min(work.w), outer.h.min(work.h));
    let (right, bottom) = (work.x + (work.w - w) as i32, work.y + (work.h - h) as i32);
    if centre {
        return Rect { x: work.x + (work.w - w) as i32 / 2, y: work.y + (work.h - h) as i32 / 2, w, h };
    }
    Rect { x: outer.x.clamp(work.x, right), y: outer.y.clamp(work.y, bottom), w, h }
}

/// The window's size (logical, so it survives a change of display scaling) and place (physical, as Windows gives it).
#[derive(Clone, Copy, Debug, PartialEq)]
struct Place {
    width: f64,
    height: f64,
    x: i32,
    y: i32,
    maximized: bool,
}

impl Place {
    fn to_json(self) -> String {
        serde_json::json!({
            "width": self.width, "height": self.height, "x": self.x, "y": self.y, "maximized": self.maximized,
        })
        .to_string()
    }

    fn from_json(text: &str) -> Option<Place> {
        let v: serde_json::Value = serde_json::from_str(text).ok()?;
        let int = |k: &str| v.get(k)?.as_i64().and_then(|n| i32::try_from(n).ok());
        let place = Place {
            width: v.get("width")?.as_f64()?,
            height: v.get("height")?.as_f64()?,
            x: int("x")?,
            y: int("y")?,
            maximized: v.get("maximized").and_then(|m| m.as_bool()).unwrap_or(false),
        };
        (place.width >= 1.0 && place.height >= 1.0).then_some(place)
    }
}

fn place_path<R: Runtime>(app: &AppHandle<R>) -> Option<PathBuf> {
    app.path().app_config_dir().ok().map(|dir| dir.join(PLACE_FILE))
}

fn read_place<R: Runtime>(app: &AppHandle<R>) -> Option<Place> {
    Place::from_json(&fs::read_to_string(place_path(app)?).ok()?)
}

fn write_place<R: Runtime>(app: &AppHandle<R>, place: &Place) {
    if let Some(path) = place_path(app) {
        if let Some(dir) = path.parent() {
            let _ = fs::create_dir_all(dir);
        }
        let _ = fs::write(path, place.to_json());
    }
}

/// The window's normal size and place right now, or None while it is hidden, minimized or maximized (a maximized
/// window's size is the screen's, not the one the person picked).
fn normal_place<R: Runtime>(window: &WebviewWindow<R>) -> Option<Place> {
    let shown = window.is_visible().unwrap_or(false);
    if !shown || window.is_minimized().unwrap_or(false) || window.is_maximized().unwrap_or(false) {
        return None;
    }
    let scale = window.scale_factor().ok()?;
    let size = window.inner_size().ok()?.to_logical::<f64>(scale);
    let at = window.outer_position().ok()?;
    Some(Place { width: size.width, height: size.height, x: at.x, y: at.y, maximized: false })
}

/// Size and place the window before it is shown: the remembered ones if any, then fitted to its monitor's work area.
fn place_window<R: Runtime>(window: &WebviewWindow<R>, remembered: Option<Place>) -> tauri::Result<()> {
    if let Some(place) = remembered {
        // Moved first, so the logical size is scaled for the monitor it will be on.
        window.set_position(PhysicalPosition::new(place.x, place.y))?;
        window.set_size(LogicalSize::new(place.width, place.height))?;
    }
    let monitor = match window.current_monitor()? {
        Some(m) => Some(m),
        None => window.primary_monitor()?,
    };
    if let Some(monitor) = monitor {
        let area = monitor.work_area();
        let work = Rect { x: area.position.x, y: area.position.y, w: area.size.width, h: area.size.height };
        let (at, outer, inner) = (window.outer_position()?, window.outer_size()?, window.inner_size()?);
        let now = Rect { x: at.x, y: at.y, w: outer.width, h: outer.height };
        let to = fit(work, now, remembered.is_none());
        if (to.w, to.h) != (now.w, now.h) {
            // The frame (title bar and borders) stays; only the page inside gives up the difference.
            let inner_w = inner.width.saturating_sub(now.w - to.w);
            let inner_h = inner.height.saturating_sub(now.h - to.h);
            window.set_size(PhysicalSize::new(inner_w, inner_h))?;
        }
        window.set_position(PhysicalPosition::new(to.x, to.y))?;
    }
    if remembered.map_or(false, |p| p.maximized) {
        window.maximize()?;
    }
    Ok(())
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
            // Built hidden, so it is sized and placed before anyone sees it.
            let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                .title("Cicada")
                .inner_size(FIRST_SIZE.0, FIRST_SIZE.1)
                .min_inner_size(480.0, 520.0)
                .visible(false)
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
            let remembered = read_place(app.handle());
            let _ = place_window(&window, remembered);
            if !hidden {
                let _ = window.show();
            }

            // The last normal size and place the person gave the window, kept on disk when it closes or Cicada quits.
            // A window never shown (started at sign-in, then quit) writes nothing, so the next launch still centres.
            let last = Arc::new(Mutex::new(remembered));
            let keep = {
                let last = last.clone();
                let window = window.clone();
                move || {
                    let mut place = last.lock().unwrap_or_else(|e| e.into_inner());
                    if window.is_visible().unwrap_or(false) {
                        if let Some(now) = normal_place(&window) {
                            *place = Some(now);
                        }
                        if let Some(p) = place.as_mut() {
                            p.maximized = window.is_maximized().unwrap_or(false);
                        }
                    }
                    if let Some(p) = *place {
                        write_place(window.app_handle(), &p);
                    }
                }
            };
            app.manage(Keep(Box::new(keep.clone())));

            // Closing the window keeps Cicada in the tray; Quit is in the tray's menu.
            let hide = window.clone();
            window.on_window_event(move |event| match event {
                WindowEvent::Resized(_) | WindowEvent::Moved(_) => {
                    if let Some(now) = normal_place(&hide) {
                        *last.lock().unwrap_or_else(|e| e.into_inner()) = Some(now);
                    }
                }
                WindowEvent::CloseRequested { api, .. } => {
                    api.prevent_close();
                    keep();
                    let _ = hide.hide();
                }
                _ => {}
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
                    "quit" => {
                        if let Some(keep) = app.try_state::<Keep>() {
                            (keep.0)();
                        }
                        app.exit(0)
                    }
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

    const SCREEN_768: Rect = Rect { x: 0, y: 0, w: 1024, h: 720 }; // 1024x768 less a 48 px taskbar

    #[test]
    fn a_first_window_taller_than_the_screen_fits_above_the_taskbar() {
        // The runner's capture: 1100x760 inside a frame is taller than a 768 px screen.
        let to = fit(SCREEN_768, Rect { x: -50, y: -16, w: 1116, h: 799 }, true);
        assert_eq!(to, Rect { x: 0, y: 0, w: 1024, h: 720 });
    }

    #[test]
    fn a_first_window_that_fits_is_centred_in_the_work_area() {
        let work = Rect { x: 0, y: 0, w: 1920, h: 1032 };
        assert_eq!(fit(work, Rect { x: 0, y: 0, w: 1116, h: 799 }, true), Rect { x: 402, y: 116, w: 1116, h: 799 });
    }

    #[test]
    fn a_remembered_place_is_kept_and_only_pulled_back_on_screen() {
        let kept = Rect { x: 40, y: 30, w: 900, h: 600 };
        assert_eq!(fit(SCREEN_768, kept, false), kept);
        let below = Rect { x: 300, y: 400, w: 900, h: 600 };
        assert_eq!(fit(SCREEN_768, below, false), Rect { x: 124, y: 120, w: 900, h: 600 });
        // A second monitor's work area starts where the first ends.
        let right = Rect { x: 1024, y: 0, w: 1280, h: 984 };
        assert_eq!(fit(right, Rect { x: 0, y: 0, w: 800, h: 600 }, false), Rect { x: 1024, y: 0, w: 800, h: 600 });
    }

    #[test]
    fn a_saved_place_reads_back_and_a_broken_one_is_ignored() {
        let place = Place { width: 900.5, height: 600.0, x: -7, y: 12, maximized: true };
        assert_eq!(Place::from_json(&place.to_json()), Some(place));
        let old = Place::from_json(r#"{"width":800,"height":600,"x":1,"y":2}"#).unwrap();
        assert!(!old.maximized);
        for broken in ["{}", "not json", r#"{"width":0,"height":600,"x":1,"y":2}"#, r#"{"width":8,"height":6,"x":1}"#] {
            assert_eq!(Place::from_json(broken), None, "{broken}");
        }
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
