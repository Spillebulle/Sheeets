//! A HID device's reports, for the interface, on the desktop.
//!
//! The browser half reaches a controller's own USB interface through WebHID
//! (`app/src/lib/hid/link.ts`), but WebView2 has no documented way for a host
//! to answer its device chooser, and WebKitGTK has no WebHID at all. So the desktop app opens the
//! device here, with hidapi, and the page gets the same thing WebHID would
//! give it: every input report, and a way to send output reports.
//!
//! Only devices on the list below may be opened, so a page cannot reach an
//! arbitrary HID device (a keyboard, a security key) through these commands,
//! and only by the usage page of their vendor-defined interface: the M32's
//! firmware updater (interface 3) is not HID and is never touched.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use tauri::ipc::Channel;

/// (vendor, product, usage page) a page may open.
const ALLOWED: &[(u16, u16, u16)] = &[
    // Native Instruments Komplete Kontrol M32, interface 2 (buttons, encoder, lights, screen)
    (0x17cc, 0x1860, 0xff01),
];

/// Output reports a page may send, by report id: lights (0x80), the
/// keyboard's mode (0xA0) and the screen (0xE0). Nothing else, so no feature
/// report and no command the firmware has for anything but these.
const SENDABLE: &[u8] = &[0x80, 0xa0, 0xe0];

struct Open {
    device: Arc<Mutex<hidapi::HidDevice>>,
    stop: Arc<AtomicBool>,
}

#[derive(Default)]
pub struct Hid(Mutex<Option<Open>>);

#[derive(serde::Serialize)]
pub struct Opened {
    name: String,
}

/// Open the device and send every input report (report id first) down `reports`.
#[tauri::command]
pub async fn hid_open(
    state: tauri::State<'_, Hid>,
    vendor: u16,
    product: u16,
    usage_page: u16,
    reports: Channel<Vec<u8>>,
) -> Result<Opened, String> {
    if !ALLOWED.contains(&(vendor, product, usage_page)) {
        return Err("This device is not one Sheeets knows.".into());
    }
    hid_stop(&state);
    let api = hidapi::HidApi::new().map_err(|e| e.to_string())?;
    let info = api
        .device_list()
        .find(|d| {
            d.vendor_id() == vendor && d.product_id() == product && d.usage_page() == usage_page
        })
        .ok_or("The controller is not plugged in.")?;
    let name = info.product_string().unwrap_or("HID device").to_string();
    let device = info.open_device(&api).map_err(|e| e.to_string())?;
    let device = Arc::new(Mutex::new(device));
    let stop = Arc::new(AtomicBool::new(false));
    let (d, s) = (device.clone(), stop.clone());
    std::thread::spawn(move || {
        let mut buf = [0u8; 512];
        while !s.load(Ordering::Relaxed) {
            // a short wait, so a write never waits long for the lock
            let got = match d.lock() {
                Ok(dev) => dev.read_timeout(&mut buf, 20),
                Err(_) => break,
            };
            match got {
                Ok(0) => {}
                Ok(n) => {
                    if reports.send(buf[..n].to_vec()).is_err() {
                        break;
                    }
                }
                Err(_) => {
                    // unplugged: an empty message says so
                    let _ = reports.send(Vec::new());
                    break;
                }
            }
            std::thread::sleep(Duration::from_millis(1));
        }
    });
    *state.0.lock().map_err(|e| e.to_string())? = Some(Open { device, stop });
    Ok(Opened { name })
}

/// Send one output report: `id` first on the wire, then `data`.
#[tauri::command]
pub async fn hid_send(state: tauri::State<'_, Hid>, id: u8, data: Vec<u8>) -> Result<(), String> {
    if !SENDABLE.contains(&id) {
        return Err(format!("Report {id:#04x} is not one Sheeets sends."));
    }
    let device = state
        .0
        .lock()
        .map_err(|e| e.to_string())?
        .as_ref()
        .map(|o| o.device.clone())
        .ok_or("No controller is open.")?;
    let mut bytes = Vec::with_capacity(data.len() + 1);
    bytes.push(id);
    bytes.extend(data);
    let dev = device.lock().map_err(|e| e.to_string())?;
    dev.write(&bytes).map(|_| ()).map_err(|e| e.to_string())
}

#[tauri::command]
pub async fn hid_close(state: tauri::State<'_, Hid>) -> Result<(), String> {
    hid_stop(&state);
    Ok(())
}

fn hid_stop(state: &Hid) {
    if let Ok(mut open) = state.0.lock() {
        if let Some(o) = open.take() {
            o.stop.store(true, Ordering::Relaxed);
        }
    }
}
