//! The app updating itself.
//!
//! The page finds out that there is a newer release and asks; what is
//! fetched, from where, and what is done with it is decided here. The page
//! hands over a version and nothing else: the address is built from it, so
//! nothing the page could be made to say installs anything but a newer
//! release of this app.
//!
//! What can be done depends on how this copy was installed. The Windows setup
//! program and the AppImage are replaced here, and Android's installer is
//! handed the APK. A `.deb` or `.rpm` belongs to the system's package manager,
//! so for those the page is told the file to fetch and no more.

use serde::Serialize;
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::{ipc::Channel, AppHandle, Manager, State};

const RELEASES: &str = "https://github.com/Spillebulle/Sheeets/releases";

/// How this copy came to be here.
#[derive(Clone, Copy, Debug, PartialEq)]
#[allow(dead_code)] // each system makes only its own
enum Package {
    Setup,
    /// An AppImage in a folder that can be written to, and one that is not.
    AppImage,
    FixedAppImage,
    Deb,
    Rpm,
    Apk,
    Unknown,
}

/// What the page may offer.
#[derive(Debug, PartialEq, Serialize)]
pub struct Means {
    /// `install`: here, by the app. `file`: that file, by hand. `page`: the
    /// releases page, because no file is known to be the right one.
    how: &'static str,
    file: Option<String>,
    /// Where the file, or the page, is.
    url: String,
}

#[derive(Clone, Serialize)]
pub struct Progress {
    done: u64,
    total: u64,
}

/// The release that has been downloaded and not yet installed: where it is,
/// or on Android its name in the app's cache.
#[derive(Default)]
pub struct Ready(Mutex<Option<PathBuf>>);

fn triple(version: &str) -> Option<[u32; 3]> {
    let mut parts = version.split('.').map(|p| {
        (!p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()))
            .then(|| p.parse().ok())
            .flatten()
    });
    let out = [parts.next()??, parts.next()??, parts.next()??];
    parts.next().is_none().then_some(out)
}

/// The file of a release that is this kind of package for this processor.
/// The names are `release.yml`'s.
fn asset(package: Package, arch: &str, v: &str) -> Option<String> {
    let arm = match arch {
        "aarch64" => true,
        "x86_64" => false,
        _ if package == Package::Apk => true, // one APK holds both ARMs
        _ => return None,
    };
    let of = |x86: &str, on_arm: &str| (if arm { on_arm } else { x86 }).to_string();
    match package {
        Package::Setup => Some(format!("sheeets-setup-{v}-{}.exe", of("x64", "arm64"))),
        Package::AppImage | Package::FixedAppImage => Some(format!("Sheeets-{v}-{arch}.AppImage")),
        Package::Deb => Some(format!("sheeets_{v}_{}.deb", of("amd64", "arm64"))),
        Package::Rpm => Some(format!("sheeets-{v}-1.{arch}.rpm")),
        Package::Apk => Some(format!("sheeets-{v}.apk")),
        Package::Unknown => None,
    }
}

fn means(package: Package, arch: &str, version: &str) -> Means {
    let file = asset(package, arch, version);
    let how = match (package, &file) {
        (_, None) => "page",
        (Package::Setup | Package::AppImage | Package::Apk, _) => "install",
        _ => "file",
    };
    let url = match &file {
        Some(file) => format!("{RELEASES}/download/v{version}/{file}"),
        None => format!("{RELEASES}/tag/v{version}"),
    };
    Means { how, file, url }
}

#[cfg(target_os = "android")]
fn installed() -> Package {
    Package::Apk
}

#[cfg(windows)]
fn installed() -> Package {
    // The setup program leaves its uninstaller beside the app. A copy without
    // one was not put there by it, and running it would make a second copy.
    let beside = std::env::current_exe()
        .ok()
        .and_then(|exe| Some(exe.parent()?.join("uninstall.exe")));
    match beside {
        Some(path) if path.is_file() => Package::Setup,
        _ => Package::Unknown,
    }
}

#[cfg(all(not(windows), not(target_os = "android")))]
fn installed() -> Package {
    if let Some(image) = appimage() {
        let beside = image.with_extension("write-test");
        let writable = std::fs::File::create(&beside).is_ok();
        let _ = std::fs::remove_file(&beside);
        return if writable {
            Package::AppImage
        } else {
            Package::FixedAppImage
        };
    }
    let ours = std::env::current_exe().is_ok_and(|exe| exe.starts_with("/usr"));
    if ours && Path::new("/var/lib/dpkg/info/sheeets.list").exists() {
        Package::Deb
    } else if ours
        && (Path::new("/usr/lib/sysimage/rpm").exists() || Path::new("/var/lib/rpm").exists())
    {
        Package::Rpm
    } else {
        Package::Unknown
    }
}

#[cfg(all(not(windows), not(target_os = "android")))]
fn appimage() -> Option<PathBuf> {
    std::env::var_os("APPIMAGE")
        .map(PathBuf::from)
        .filter(|p| p.is_file())
}

/// A version the page asked for, if it is one and newer than this.
fn wanted(version: &str) -> Result<(), String> {
    match (triple(version), triple(env!("CARGO_PKG_VERSION"))) {
        (Some(asked), Some(mine)) if asked > mine => Ok(()),
        _ => Err("That is not a newer version of Sheeets.".into()),
    }
}

#[tauri::command]
pub fn update_means(version: String) -> Result<Means, String> {
    wanted(&version)?;
    Ok(means(installed(), std::env::consts::ARCH, &version))
}

#[tauri::command]
pub async fn update_download(
    app: AppHandle,
    version: String,
    progress: Channel<Progress>,
) -> Result<(), String> {
    wanted(&version)?;
    let found = means(installed(), std::env::consts::ARCH, &version);
    let (Some(file), "install") = (found.file, found.how) else {
        return Err(
            "This copy of Sheeets was not installed in a way it can update by itself.".into(),
        );
    };
    tauri::async_runtime::spawn_blocking(move || {
        *app.state::<Ready>().0.lock().unwrap() = None;
        let at = fetch(&app, &version, &found.url, &file, &progress)?;
        *app.state::<Ready>().0.lock().unwrap() = Some(at);
        Ok(())
    })
    .await
    .map_err(|e| e.to_string())?
}

#[tauri::command]
pub async fn update_install(app: AppHandle, ready: State<'_, Ready>) -> Result<(), String> {
    let download = ready.0.lock().unwrap().clone();
    let download = download.ok_or("Nothing has been downloaded yet.")?;
    tauri::async_runtime::spawn_blocking(move || install(&app, &download))
        .await
        .map_err(|e| e.to_string())?
}

#[cfg(target_os = "android")]
fn fetch(
    app: &AppHandle,
    _version: &str,
    url: &str,
    file: &str,
    progress: &Channel<Progress>,
) -> Result<PathBuf, String> {
    tauri_plugin_sheeets_update::updater(app).fetch(url, file, progress)?;
    Ok(file.into())
}

#[cfg(target_os = "android")]
fn install(app: &AppHandle, download: &Path) -> Result<(), String> {
    tauri_plugin_sheeets_update::updater(app).install(&download.to_string_lossy())
}

#[cfg(desktop)]
mod desktop {
    use super::*;
    use serde::Deserialize;
    use sha2::{Digest, Sha256};
    use std::io::{Read, Write};
    use std::time::Duration;

    const API: &str = "https://api.github.com/repos/Spillebulle/Sheeets/releases/tags";

    #[derive(Deserialize)]
    struct Release {
        assets: Vec<Asset>,
    }

    #[derive(Deserialize)]
    struct Asset {
        name: String,
        size: u64,
        digest: Option<String>,
    }

    /// Where the download goes: beside the AppImage, so that putting it in
    /// the old one's place is one rename, and for Windows the temporary folder.
    fn place(file: &str) -> Result<PathBuf, String> {
        #[cfg(not(windows))]
        if let Some(image) = appimage() {
            let mut name = image.file_name().unwrap_or_default().to_os_string();
            name.push(".update");
            return Ok(image.with_file_name(name));
        }
        let folder = std::env::temp_dir().join("sheeets-update");
        std::fs::create_dir_all(&folder)
            .map_err(|e| format!("The update could not be saved: {e}"))?;
        Ok(folder.join(file))
    }

    pub fn fetch(
        version: &str,
        url: &str,
        file: &str,
        progress: &Channel<Progress>,
    ) -> Result<PathBuf, String> {
        let client = reqwest::blocking::Client::builder()
            .user_agent(concat!("sheeets-app/", env!("CARGO_PKG_VERSION")))
            .connect_timeout(Duration::from_secs(15))
            .timeout(None)
            .build()
            .map_err(|e| e.to_string())?;
        let get = |url: &str| {
            client
                .get(url)
                .send()
                .and_then(|r| r.error_for_status())
                .map_err(|e| match e.status() {
                    Some(status) => format!("GitHub answered {status}."),
                    None => "GitHub could not be reached. Check that this device is online.".into(),
                })
        };
        let release: Release = get(&format!("{API}/v{version}"))?
            .json()
            .map_err(|_| "GitHub's answer could not be read.")?;
        let asset = release
            .assets
            .into_iter()
            .find(|a| a.name == file)
            .ok_or_else(|| format!("This release has no {file}."))?;
        let digest = asset
            .digest
            .as_deref()
            .and_then(|d| d.strip_prefix("sha256:"))
            .ok_or("GitHub does not say what the file should be, so it is not installed.")?
            .to_lowercase();
        let at = place(file)?;
        let result = copy(get(url)?, &at, asset.size, progress).and_then(|got| {
            (got == digest)
                .then_some(())
                .ok_or("What arrived is not the file GitHub has. Try again.".into())
        });
        if result.is_err() {
            let _ = std::fs::remove_file(&at);
        }
        result.map(|()| at)
    }

    /// Everything from `from` to the file, telling how far; the SHA-256 of it.
    pub(super) fn copy(
        mut from: impl Read,
        at: &Path,
        total: u64,
        progress: &Channel<Progress>,
    ) -> Result<String, String> {
        let unsaved = |e: std::io::Error| format!("The update could not be saved: {e}");
        let mut into = std::fs::File::create(at).map_err(unsaved)?;
        let (mut hash, mut done, mut told) = (Sha256::new(), 0u64, 0u64);
        let mut buffer = vec![0u8; 64 * 1024];
        loop {
            let read = from
                .read(&mut buffer)
                .map_err(|_| "The download stopped before the end.".to_string())?;
            if read == 0 {
                break;
            }
            hash.update(&buffer[..read]);
            into.write_all(&buffer[..read]).map_err(unsaved)?;
            done += read as u64;
            if done > total {
                return Err("What arrived is not the file GitHub has. Try again.".into());
            }
            if done - told >= 256 * 1024 || done == total {
                told = done;
                let _ = progress.send(Progress { done, total });
            }
        }
        into.sync_all().map_err(unsaved)?;
        Ok(hash.finalize().iter().map(|b| format!("{b:02x}")).collect())
    }

    #[cfg(windows)]
    pub fn install(app: &AppHandle, at: &Path) -> Result<(), String> {
        // Passive (a progress bar and no questions), start the app again
        // after, and keep the shortcuts as they are: the switches of Tauri's
        // own setup program.
        std::process::Command::new(at)
            .args(["/P", "/R", "/UPDATE"])
            .spawn()
            .map_err(|e| format!("The setup program could not be started: {e}"))?;
        app.exit(0);
        Ok(())
    }

    #[cfg(not(windows))]
    pub fn install(app: &AppHandle, at: &Path) -> Result<(), String> {
        let image = appimage().ok_or("The AppImage is no longer where it was.")?;
        put_in_place(at, &image)?;
        app.restart()
    }

    #[cfg(not(windows))]
    pub(super) fn put_in_place(at: &Path, image: &Path) -> Result<(), String> {
        use std::os::unix::fs::PermissionsExt;
        let unplaced =
            |e: std::io::Error| format!("The new AppImage could not be put in place: {e}");
        std::fs::set_permissions(at, std::fs::Permissions::from_mode(0o755)).map_err(unplaced)?;
        std::fs::rename(at, image).map_err(unplaced)
    }
}

#[cfg(desktop)]
fn fetch(
    _app: &AppHandle,
    version: &str,
    url: &str,
    file: &str,
    progress: &Channel<Progress>,
) -> Result<PathBuf, String> {
    desktop::fetch(version, url, file, progress)
}

#[cfg(desktop)]
fn install(app: &AppHandle, download: &Path) -> Result<(), String> {
    desktop::install(app, download)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_a_plain_newer_version_is_wanted() {
        assert_eq!(triple("0.1.10"), Some([0, 1, 10]));
        for bad in [
            "",
            "1.2",
            "1.2.3.4",
            "v1.2.3",
            "1.2.x",
            "1..3",
            "+1.2.3",
            "1.2.3/../../x",
        ] {
            assert_eq!(triple(bad), None, "{bad}");
        }
        assert!(wanted("999.0.0").is_ok());
        assert!(wanted(env!("CARGO_PKG_VERSION")).is_err());
        assert!(wanted("0.0.1").is_err());
    }

    #[test]
    fn the_files_are_named_as_the_release_names_them() {
        // The list a release carries, from `docs/apps.md`.
        let docs = include_str!("../../../docs/apps.md");
        assert!(docs.contains("`sheeets-setup-<v>-x64.exe`"));
        let name = |p, a| asset(p, a, "1.2.3").unwrap();
        assert_eq!(
            name(Package::Setup, "x86_64"),
            "sheeets-setup-1.2.3-x64.exe"
        );
        assert_eq!(
            name(Package::Setup, "aarch64"),
            "sheeets-setup-1.2.3-arm64.exe"
        );
        assert_eq!(
            name(Package::AppImage, "x86_64"),
            "Sheeets-1.2.3-x86_64.AppImage"
        );
        assert_eq!(
            name(Package::AppImage, "aarch64"),
            "Sheeets-1.2.3-aarch64.AppImage"
        );
        assert_eq!(name(Package::Deb, "x86_64"), "sheeets_1.2.3_amd64.deb");
        assert_eq!(name(Package::Deb, "aarch64"), "sheeets_1.2.3_arm64.deb");
        assert_eq!(name(Package::Rpm, "x86_64"), "sheeets-1.2.3-1.x86_64.rpm");
        assert_eq!(name(Package::Apk, "aarch64"), "sheeets-1.2.3.apk");
        assert_eq!(name(Package::Apk, "arm"), "sheeets-1.2.3.apk");
    }

    #[test]
    fn a_package_managers_files_are_named_and_never_installed_here() {
        for package in [Package::Deb, Package::Rpm, Package::FixedAppImage] {
            assert_eq!(means(package, "x86_64", "1.2.3").how, "file");
        }
        for package in [Package::Setup, Package::AppImage, Package::Apk] {
            assert_eq!(means(package, "x86_64", "1.2.3").how, "install");
        }
        let unknown = means(Package::Unknown, "x86_64", "1.2.3");
        assert_eq!((unknown.how, unknown.file), ("page", None));
        assert!(unknown.url.ends_with("/releases/tag/v1.2.3"));
        // no file is invented for a processor there is no file for
        assert_eq!(means(Package::Deb, "riscv64", "1.2.3").how, "page");
    }

    #[cfg(desktop)]
    #[test]
    fn a_download_is_hashed_as_it_is_written_and_stops_at_the_size_it_should_be() {
        let at = std::env::temp_dir().join(format!("sheeets-update-test-{}", std::process::id()));
        let told = Channel::new(|_| Ok(()));
        let got = desktop::copy(&b"abc"[..], &at, 3, &told).unwrap();
        assert_eq!(
            got,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        assert_eq!(std::fs::read(&at).unwrap(), b"abc");
        assert!(desktop::copy(&b"abcd"[..], &at, 3, &told).is_err());
        std::fs::remove_file(&at).unwrap();
    }

    /// Needs the network: `cargo test -- --ignored`, which
    /// `.github/workflows/android-update.yml` runs on Linux.
    #[cfg(desktop)]
    #[test]
    #[ignore]
    fn a_published_release_is_fetched_whole_and_put_in_the_old_ones_place() {
        let version = "0.1.1";
        let told = Channel::new(|_| Ok(()));
        #[cfg(windows)]
        let package = Package::Setup;
        #[cfg(not(windows))]
        let package = {
            let image = std::env::temp_dir().join("Sheeets-old.AppImage");
            std::fs::write(&image, b"old").unwrap();
            std::env::set_var("APPIMAGE", &image);
            assert_eq!(installed(), Package::AppImage);
            installed()
        };
        let found = means(package, std::env::consts::ARCH, version);
        let file = found.file.unwrap();
        let at = desktop::fetch(version, &found.url, &file, &told).unwrap();
        assert!(std::fs::metadata(&at).unwrap().len() > 1_000_000);
        #[cfg(not(windows))]
        {
            use std::os::unix::fs::PermissionsExt;
            let image = appimage().unwrap();
            desktop::put_in_place(&at, &image).unwrap();
            let now = std::fs::metadata(&image).unwrap();
            assert!(now.len() > 1_000_000 && now.permissions().mode() & 0o111 != 0 && !at.exists());
        }
        // a file the release does not have is said, and nothing is left behind
        assert!(desktop::fetch(version, &found.url, "no-such-file", &told).is_err());
    }
}
