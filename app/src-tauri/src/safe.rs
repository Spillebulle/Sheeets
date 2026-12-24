//! A second place for what the app keeps on the device: plain files in the
//! app's own folder, outside the webview's.
//!
//! The interface keeps its copy of the library, and what was said with no
//! network, in the webview's database. On 2026-12-24 the owner's tablet came
//! up with every one of those databases empty: the webview had let go of them,
//! and nothing says why. These files are not the webview's to let go of.
//!
//! Nothing is understood here. A record is a head (text) and a body (bytes)
//! under a name in a space, and `app/src/lib/offline/safe.ts` says what they
//! are. A record is written beside its name and then moved to it, so that one
//! cut short is not there at all.
//!
//! The body comes in as base64, a piece at a time: an Android webview cannot
//! hand bytes to a command, only text.

use std::fs;
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};

use tauri::ipc::Response;
use tauri::Manager;

const COMING: &str = ".coming";

/// Where it all lies. On Android in the folder the system leaves out of its
/// own backups, which would carry one person's music to another device.
fn root(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let data = app.path().app_local_data_dir().map_err(|e| e.to_string())?;
    Ok(if cfg!(target_os = "android") {
        data.join("no_backup").join("keep")
    } else {
        data.join("keep")
    })
}

/// A name that can only be a file in its own folder.
fn plain(name: &str) -> Result<&str, String> {
    let fits = |c: char| c.is_ascii_alphanumeric() || matches!(c, '-' | '_' | '.');
    if name.is_empty()
        || name.len() > 120
        || name.starts_with('.')
        || name.ends_with(COMING)
        || !name.chars().all(fits)
    {
        return Err(format!("{name:?} is no name for a file kept here."));
    }
    Ok(name)
}

fn said(e: std::io::Error) -> String {
    e.to_string()
}

fn from_base64(text: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(text.len() / 4 * 3);
    let (mut held, mut bits) = (0u32, 0);
    for c in text.bytes() {
        let six = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' => 62,
            b'/' => 63,
            b'=' => break,
            _ => return Err("That is not base64.".into()),
        };
        held = held << 6 | u32::from(six);
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((held >> bits) as u8);
        }
    }
    Ok(out)
}

/// One piece of a record's body, put after the `at` bytes that have come.
/// With the last one the record is there, in place of what had its name.
struct Piece<'a> {
    head: &'a str,
    data: &'a [u8],
    at: u64,
    last: bool,
    /// On the disk itself before this answers.
    sure: bool,
}

fn put(folder: &Path, name: &str, piece: Piece) -> Result<(), String> {
    let name = plain(name)?;
    fs::create_dir_all(folder).map_err(said)?;
    let coming = folder.join(format!("{name}{COMING}"));
    let start = 4 + piece.head.len() as u64;
    let mut file = if piece.at == 0 {
        let mut file = fs::File::create(&coming).map_err(said)?;
        file.write_all(&(piece.head.len() as u32).to_le_bytes())
            .map_err(said)?;
        file.write_all(piece.head.as_bytes()).map_err(said)?;
        file
    } else {
        let mut file = fs::OpenOptions::new()
            .write(true)
            .open(&coming)
            .map_err(said)?;
        if file.seek(SeekFrom::End(0)).map_err(said)? != start + piece.at {
            return Err("A piece of it is missing.".into());
        }
        file
    };
    file.write_all(piece.data).map_err(said)?;
    if !piece.last {
        return Ok(());
    }
    if piece.sure {
        file.sync_all().map_err(said)?;
    }
    drop(file);
    fs::rename(&coming, folder.join(name)).map_err(said)
}

fn names(folder: &Path) -> Vec<String> {
    let Ok(all) = fs::read_dir(folder) else {
        return Vec::new();
    };
    let mut found: Vec<String> = all
        .flatten()
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| plain(n).is_ok())
        .collect();
    found.sort();
    found
}

fn head(path: &Path) -> Option<String> {
    let mut file = fs::File::open(path).ok()?;
    let mut long = [0u8; 4];
    file.read_exact(&mut long).ok()?;
    let long = u64::from(u32::from_le_bytes(long));
    if long + 4 > file.metadata().ok()?.len() {
        return None;
    }
    let mut text = String::new();
    file.take(long).read_to_string(&mut text).ok()?;
    Some(text)
}

fn heads(folder: &Path) -> Vec<(String, String)> {
    names(folder)
        .into_iter()
        .filter_map(|name| head(&folder.join(&name)).map(|h| (name, h)))
        .collect()
}

fn drop_these(folder: &Path, names: &[String]) -> Result<(), String> {
    for name in names {
        match fs::remove_file(folder.join(plain(name)?)) {
            Err(e) if e.kind() != std::io::ErrorKind::NotFound => return Err(said(e)),
            _ => {}
        }
    }
    Ok(())
}

fn clear(folder: &Path) -> Result<(), String> {
    match fs::remove_dir_all(folder) {
        Err(e) if e.kind() != std::io::ErrorKind::NotFound => Err(said(e)),
        _ => Ok(()),
    }
}

#[tauri::command(async)]
#[allow(clippy::too_many_arguments)]
pub fn safe_put(
    app: tauri::AppHandle,
    space: &str,
    name: &str,
    head: &str,
    data: &str,
    at: u64,
    last: bool,
    sure: bool,
) -> Result<(), String> {
    let data = from_base64(data)?;
    put(
        &root(&app)?.join(plain(space)?),
        name,
        Piece {
            head,
            data: &data,
            at,
            last,
            sure,
        },
    )
}

/// A record whole: the length of its head (four bytes, the least first), the
/// head, the body.
#[tauri::command(async)]
pub fn safe_get(app: tauri::AppHandle, space: &str, name: &str) -> Result<Response, String> {
    fs::read(root(&app)?.join(plain(space)?).join(plain(name)?))
        .map(Response::new)
        .map_err(said)
}

#[tauri::command(async)]
pub fn safe_names(app: tauri::AppHandle, space: &str) -> Result<Vec<String>, String> {
    Ok(names(&root(&app)?.join(plain(space)?)))
}

#[tauri::command(async)]
pub fn safe_heads(app: tauri::AppHandle, space: &str) -> Result<Vec<(String, String)>, String> {
    Ok(heads(&root(&app)?.join(plain(space)?)))
}

#[tauri::command(async)]
pub fn safe_drop(app: tauri::AppHandle, space: &str, names: Vec<String>) -> Result<(), String> {
    drop_these(&root(&app)?.join(plain(space)?), &names)
}

#[tauri::command(async)]
pub fn safe_clear(app: tauri::AppHandle, space: &str) -> Result<(), String> {
    clear(&root(&app)?.join(plain(space)?))
}

/// Bytes free where it all lies.
#[tauri::command(async)]
pub fn safe_room(app: tauri::AppHandle) -> Result<u64, String> {
    let root = root(&app)?;
    fs::create_dir_all(&root).map_err(said)?;
    fs4::available_space(&root).map_err(said)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn folder(name: &str) -> PathBuf {
        let at = std::env::temp_dir().join(format!("sheeets-safe-{}-{name}", std::process::id()));
        clear(&at).unwrap();
        at
    }
    fn piece<'a>(head: &'a str, data: &'a [u8], at: u64, last: bool) -> Piece<'a> {
        Piece {
            head,
            data,
            at,
            last,
            sure: true,
        }
    }

    #[test]
    fn a_record_comes_back_as_it_went_in() {
        let at = folder("back");
        put(&at, "a.1", piece("{\"é\":1}", b"12", 0, false)).unwrap();
        put(&at, "a.1", piece("{\"é\":1}", b"345", 2, true)).unwrap();
        let whole = fs::read(at.join("a.1")).unwrap();
        assert_eq!(&whole[..4], &8u32.to_le_bytes());
        assert_eq!(&whole[4..], "{\"é\":1}12345".as_bytes());
        assert_eq!(heads(&at), vec![("a.1".into(), "{\"é\":1}".into())]);
        clear(&at).unwrap();
        assert!(names(&at).is_empty());
    }

    #[test]
    fn a_record_cut_short_is_not_there_and_leaves_the_one_before() {
        let at = folder("short");
        put(&at, "a", piece("old", b"", 0, true)).unwrap();
        put(&at, "a", piece("new", b"12", 0, false)).unwrap();
        assert_eq!(heads(&at), vec![("a".into(), "old".into())]);
        assert!(put(&at, "a", piece("new", b"5", 4, true)).is_err());
        assert_eq!(heads(&at), vec![("a".into(), "old".into())]);
        clear(&at).unwrap();
    }

    #[test]
    fn a_file_that_is_no_record_is_passed_over() {
        let at = folder("broken");
        put(&at, "good", piece("h", b"", 0, true)).unwrap();
        fs::write(at.join("empty"), b"").unwrap();
        fs::write(at.join("long"), [255, 255, 255, 255, 1]).unwrap();
        assert_eq!(heads(&at), vec![("good".into(), "h".into())]);
        clear(&at).unwrap();
    }

    #[test]
    fn letting_go_of_what_is_not_there_is_no_fault() {
        let at = folder("gone");
        assert!(drop_these(&at, &["a".into()]).is_ok());
        assert!(clear(&at).is_ok());
    }

    #[test]
    fn no_name_leads_out_of_the_folder() {
        for name in ["", "..", "../a", "a/b", "a\\b", "C:", ".hidden", "a.coming"] {
            assert!(plain(name).is_err(), "{name}");
        }
        assert!(plain("k3j2-1.x_y").is_ok());
    }

    #[test]
    fn base64_is_read_at_every_length() {
        for (text, bytes) in [
            ("", &b""[..]),
            ("TQ==", b"M"),
            ("TWE=", b"Ma"),
            ("TWFu", b"Man"),
            ("+/8=", &[251, 255]),
        ] {
            assert_eq!(from_base64(text).unwrap(), bytes);
        }
        assert!(from_base64("a b").is_err());
    }
}
