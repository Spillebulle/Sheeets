fn main() {
    // No commands of its own: the page asks the app (`src/update.rs`), and
    // only the app asks this.
    tauri_plugin::Builder::new(&[])
        .android_path("android")
        .build();
}
