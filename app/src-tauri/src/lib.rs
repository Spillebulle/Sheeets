//! The desktop and Android shell: a window with the web interface in it.
//!
//! Everything a user sees is the interface in `app/`, the same files the
//! server gives a browser. It talks to a Sheeets server over that server's
//! public HTTP API, from the page itself; nothing goes through Rust. This
//! side opens the window, hands links that leave the app to the system's
//! browser, and updates the app (`update.rs`). No page is read here and
//! nothing is kept offline yet (`docs/apps.md` says what is and is not in the
//! shell).

mod update;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(update::Ready::default())
        .invoke_handler(tauri::generate_handler![
            update::update_means,
            update::update_download,
            update::update_install
        ]);
    #[cfg(target_os = "android")]
    let app = app.plugin(tauri_plugin_sheeets_update::init());
    app.run(tauri::generate_context!())
        .expect("Sheeets could not start");
}
