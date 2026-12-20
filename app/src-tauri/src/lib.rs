//! The desktop and Android shell: a window with the web interface in it.
//!
//! Everything a user sees is the interface in `app/`, the same files the
//! server gives a browser. It talks to a Sheeets server over that server's
//! public HTTP API, from the page itself; nothing goes through Rust. This
//! side opens the window, hands links that leave the app to the system's
//! browser, gives a piece the whole screen, and updates the app
//! (`update.rs`). No page is read here, and the copy kept for when there is no
//! network is the interface's own (`app/src/lib/offline`).

#[cfg(not(target_os = "android"))]
mod hid;
mod update;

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
        .on_permission_request(|webview, kind| {
            use tauri::webview::{PermissionKind, PermissionResponse};
            let own = webview
                .url()
                .map(|u| matches!(u.host_str(), Some("localhost") | Some("tauri.localhost")))
                .unwrap_or(false);
            match kind {
                PermissionKind::Midi if own => PermissionResponse::Allow,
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
        update::update_means,
        update::update_download,
        update::update_install
    ]);
    #[cfg(target_os = "android")]
    let app = app.plugin(tauri_plugin_sheeets_update::init());
    app.run(tauri::generate_context!())
        .expect("Sheeets could not start");
}
