//! The desktop and Android shell: a window with the web interface in it.
//!
//! Everything a user sees is the interface in `app/`, the same files the
//! server gives a browser. It talks to a Sheeets server over that server's
//! public HTTP API, from the page itself; nothing goes through Rust. This
//! side opens the window and hands links that leave the app to the system's
//! browser. No page is read here and nothing is kept offline yet
//! (`docs/apps.md` says what is and is not in the shell).

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .run(tauri::generate_context!())
        .expect("Sheeets could not start");
}
