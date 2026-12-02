//! The Android half of the app updating itself (`../src/update.rs` is the
//! rest, and `docs/apps.md` says how it all goes). Kotlin fetches the APK and
//! hands it to the system's installer; this is the way in to it.
#![cfg(target_os = "android")]

use serde::Serialize;
use tauri::{
    ipc::Channel,
    plugin::{Builder, PluginHandle, TauriPlugin},
    AppHandle, Manager, Runtime,
};

pub struct Updater<R: Runtime>(PluginHandle<R>);

#[derive(Serialize)]
#[serde(bound = "")]
struct Fetch<'a, P> {
    url: &'a str,
    file: &'a str,
    progress: &'a Channel<P>,
}

#[derive(Serialize)]
struct Install<'a> {
    file: &'a str,
}

#[derive(Serialize)]
struct Bars {
    red: u8,
    green: u8,
    blue: u8,
}

#[derive(Serialize)]
struct Whole {
    on: bool,
}

impl<R: Runtime> Updater<R> {
    /// Give the page the whole screen, or the system its two bars back.
    pub fn whole(&self, on: bool) -> Result<(), String> {
        self.run("whole", Whole { on })
    }

    /// Paint what is behind the status bar and the navigation bar.
    pub fn bars(&self, red: u8, green: u8, blue: u8) -> Result<(), String> {
        self.run("bars", Bars { red, green, blue })
    }

    /// Download `url` to the app's cache as `file`. Returns when it is whole.
    pub fn fetch<P>(&self, url: &str, file: &str, progress: &Channel<P>) -> Result<(), String> {
        self.run(
            "fetch",
            Fetch {
                url,
                file,
                progress,
            },
        )
    }

    /// Open the system's installer on a fetched file.
    pub fn install(&self, file: &str) -> Result<(), String> {
        self.run("install", Install { file })
    }

    fn run(&self, command: &str, payload: impl Serialize) -> Result<(), String> {
        self.0
            .run_mobile_plugin::<()>(command, payload)
            .map_err(|e| match e {
                tauri::plugin::mobile::PluginInvokeError::InvokeRejected(said) => said
                    .message
                    .unwrap_or_else(|| "Android gave no reason.".into()),
                other => other.to_string(),
            })
    }
}

pub fn updater<R: Runtime>(app: &AppHandle<R>) -> tauri::State<'_, Updater<R>> {
    app.state::<Updater<R>>()
}

pub fn init<R: Runtime>() -> TauriPlugin<R> {
    Builder::new("sheeets-update")
        .setup(|app, api| {
            app.manage(Updater(api.register_android_plugin(
                "io.github.spillebulle.sheeets.update",
                "UpdatePlugin",
            )?));
            Ok(())
        })
        .build()
}
