//! The desktop and Android shell: a window with the web interface in it.
//!
//! Everything a user sees is the interface in `app/`, the same files the
//! server gives a browser. It talks to a Sheeets server over that server's
//! public HTTP API, from the page itself; nothing goes through Rust. This
//! side opens the window, hands links that leave the app to the system's
//! browser, gives a piece the whole screen, and updates the app
//! (`update.rs`). No page is read here, and the copy kept for when there is no
//! network is the interface's own (`app/src/lib/offline`); this side only holds
//! a second one of it in files (`safe.rs`).

#[cfg(not(target_os = "android"))]
mod hid;
mod safe;
mod update;

use std::sync::atomic::{AtomicBool, Ordering};

/// Whether the page in the window is the app's own, kept as each page loads.
static OWN_PAGE: AtomicBool = AtomicBool::new(false);

/// The app's own pages, by their address.
fn own_page(url: &tauri::Url) -> bool {
    matches!(url.host_str(), Some("localhost") | Some("tauri.localhost"))
}

/// The interface's own colour behind Android's status and navigation bars,
/// which lie outside the page there. Nothing to do anywhere else.
#[tauri::command]
async fn bars(app: tauri::AppHandle, red: u8, green: u8, blue: u8) -> Result<(), String> {
    #[cfg(target_os = "android")]
    tauri_plugin_sheeets_update::updater(&app).bars(red, green, blue)?;
    #[cfg(not(target_os = "android"))]
    let _ = (app, red, green, blue);
    Ok(())
}

/// The whole screen for a piece on the stand. An Android WebView does not give
/// a page that by itself, and a window has a frame only the window can drop.
#[tauri::command]
async fn fullscreen(app: tauri::AppHandle, on: bool) -> Result<(), String> {
    #[cfg(target_os = "android")]
    return tauri_plugin_sheeets_update::updater(&app).whole(on);
    #[cfg(not(target_os = "android"))]
    {
        use tauri::Manager;
        let window = app
            .get_webview_window("main")
            .ok_or("There is no window.")?;
        window.set_fullscreen(on).map_err(|e| e.to_string())
    }
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        // MIDI keyboards for the Instruments tab: the app's own pages may use
        // them without a question (WebView2 asks for MIDI and its system
        // exclusive messages as one kind; Android's WebView grants plain MIDI
        // itself). Anything else, and any other page, is asked as the webview
        // would.
        //
        // Never ask the webview for anything in here (`webview.url()`): on
        // Android this runs on the thread that would have to answer, and the
        // app hangs and is ended (the owner's tablet, 2026-12-22).
        .on_page_load(|_, page| OWN_PAGE.store(own_page(page.url()), Ordering::Relaxed))
        .on_permission_request(|_, kind| {
            use tauri::webview::{PermissionKind, PermissionResponse};
            match kind {
                PermissionKind::Midi if OWN_PAGE.load(Ordering::Relaxed) => {
                    PermissionResponse::Allow
                }
                _ => PermissionResponse::Default,
            }
        })
        .plugin(tauri_plugin_opener::init())
        .manage(update::Ready::default());
    #[cfg(not(target_os = "android"))]
    let app = app
        .manage(hid::Hid::default())
        .invoke_handler(tauri::generate_handler![
            bars,
            fullscreen,
            safe::safe_put,
            safe::safe_get,
            safe::safe_names,
            safe::safe_heads,
            safe::safe_drop,
            safe::safe_clear,
            safe::safe_room,
            update::update_means,
            update::update_download,
            update::update_install,
            hid::hid_open,
            hid::hid_send,
            hid::hid_close
        ]);
    #[cfg(target_os = "android")]
    let app = app.invoke_handler(tauri::generate_handler![
        bars,
        fullscreen,
        safe::safe_put,
        safe::safe_get,
        safe::safe_names,
        safe::safe_heads,
        safe::safe_drop,
        safe::safe_clear,
        safe::safe_room,
        update::update_means,
        update::update_download,
        update::update_install
    ]);
    #[cfg(target_os = "android")]
    let app = app.plugin(tauri_plugin_sheeets_update::init());
    app.run(tauri::generate_context!())
        .expect("Sheeets could not start");
}

#[cfg(test)]
mod tests {
    use super::own_page;

    #[test]
    fn only_the_apps_own_pages_are_its_own() {
        for (url, own) in [
            ("http://tauri.localhost/", true),
            ("https://tauri.localhost/#/piece/x/edit", true),
            ("tauri://localhost/", true),
            ("https://example.org/", false),
            ("https://tauri.localhost.example.org/", false),
        ] {
            assert_eq!(own_page(&url.parse().unwrap()), own, "{url}");
        }
    }
}
