// A way to a HID device's reports, whatever carries them: WebHID in Chrome and
// Edge, the desktop app's own HID commands (`src-tauri/src/hid.rs`) where its
// WebView2 offers no device chooser, and later an Android bridge (USB host
// API) where the WebView has no WebHID at all. The M32 driver (`m32.ts`) only
// ever sees this, so a new platform is only a byte pump.

export type Report = { id: number; data: Uint8Array };

export interface HidLink {
  /** A name for people: "KOMPLETE KONTROL M32 HID". */
  readonly name: string;
  /** Every input report, as it arrives. Returns a function that stops listening. */
  listen(heard: (r: Report) => void): () => void;
  /** An output report (`id` first on the wire, `data` after it). */
  send(id: number, data: Uint8Array): Promise<void>;
  /** Called once when the device goes away (unplugged, or closed). */
  gone(f: () => void): void;
  close(): Promise<void>;
}

export type Wanted = { vendorId: number; productId: number; usagePage?: number };

// ---- WebHID (Chromium browsers; secure contexts) ----

type HidDevice = {
  vendorId: number; productId: number; productName: string; opened: boolean;
  collections: { usagePage: number; usage: number }[];
  open(): Promise<void>; close(): Promise<void>;
  sendReport(id: number, data: BufferSource): Promise<void>;
  addEventListener(k: "inputreport", f: (e: { reportId: number; data: DataView }) => void): void;
  removeEventListener(k: "inputreport", f: (e: { reportId: number; data: DataView }) => void): void;
};
type Hid = {
  requestDevice(o: { filters: { vendorId?: number; productId?: number; usagePage?: number }[] }): Promise<HidDevice[]>;
  getDevices(): Promise<HidDevice[]>;
  addEventListener(k: "disconnect" | "connect", f: (e: { device: HidDevice }) => void): void;
  removeEventListener(k: "disconnect" | "connect", f: (e: { device: HidDevice }) => void): void;
};

const webHid = (): Hid | null => (typeof navigator !== "undefined" && (navigator as unknown as { hid?: Hid }).hid) || null;
export const webHidThere = (): boolean => !!webHid();

const fits = (d: HidDevice, w: Wanted) =>
  d.vendorId === w.vendorId && d.productId === w.productId && (w.usagePage === undefined || d.collections.some((c) => c.usagePage === w.usagePage));

function wrap(hid: Hid, d: HidDevice): HidLink {
  const goneFs: (() => void)[] = [];
  const disconnect = (e: { device: HidDevice }) => { if (e.device === d) { hid.removeEventListener("disconnect", disconnect); goneFs.splice(0).forEach((f) => f()); } };
  hid.addEventListener("disconnect", disconnect);
  return {
    name: d.productName,
    listen(heard) {
      const f = (e: { reportId: number; data: DataView }) => heard({ id: e.reportId, data: new Uint8Array(e.data.buffer.slice(e.data.byteOffset, e.data.byteOffset + e.data.byteLength)) });
      d.addEventListener("inputreport", f);
      return () => d.removeEventListener("inputreport", f);
    },
    send: (id, data) => d.sendReport(id, data as Uint8Array<ArrayBuffer>),
    gone: (f) => { goneFs.push(f); },
    async close() { hid.removeEventListener("disconnect", disconnect); if (d.opened) await d.close(); goneFs.splice(0).forEach((f) => f()); },
  };
}

/** A device this page was already allowed to use, opened, without asking:
 *  what a page does on load. Null when none is plugged in or allowed yet. */
export async function webHidKnown(w: Wanted): Promise<HidLink | null> {
  const hid = webHid();
  if (!hid) return null;
  const d = (await hid.getDevices()).find((x) => fits(x, w));
  if (!d) return null;
  if (!d.opened) await d.open();
  return wrap(hid, d);
}

/** Ask the person to pick the device (needs a press: a click or a key). */
export async function webHidAsk(w: Wanted): Promise<HidLink | null> {
  const hid = webHid();
  if (!hid) return null;
  const picked = (await hid.requestDevice({ filters: [{ vendorId: w.vendorId, productId: w.productId, ...(w.usagePage !== undefined ? { usagePage: w.usagePage } : {}) }] })).find((x) => fits(x, w));
  if (!picked) return null;
  if (!picked.opened) await picked.open();
  return wrap(hid, picked);
}

/** Call `f` when a device this page may use is plugged in (WebHID only). */
export function webHidPlugged(w: Wanted, f: () => void): () => void {
  const hid = webHid();
  if (!hid) return () => {};
  const h = (e: { device: HidDevice }) => { if (fits(e.device, w)) f(); };
  hid.addEventListener("connect", h);
  return () => hid.removeEventListener("connect", h);
}

// ---- The desktop app's own HID commands (src-tauri/src/hid.rs) ----

/** Open the device through the desktop app: no chooser, the app's list of
 *  devices is the permission. Throws with the app's words when it cannot. */
export async function shellHidOpen(w: Wanted & { usagePage: number }): Promise<HidLink> {
  const { invoke, Channel } = await import("@tauri-apps/api/core");
  const heard = new Set<(r: Report) => void>(), goneFs: (() => void)[] = [];
  let open = true;
  const end = () => { if (open) { open = false; goneFs.splice(0).forEach((f) => f()); } };
  const reports = new Channel<number[]>();
  reports.onmessage = (bytes) => {
    if (!bytes.length) { end(); return; }          // the app's word for "unplugged"
    const r = { id: bytes[0], data: Uint8Array.from(bytes.slice(1)) };
    heard.forEach((h) => h(r));
  };
  const { name } = await invoke<{ name: string }>("hid_open", { vendor: w.vendorId, product: w.productId, usagePage: w.usagePage, reports });
  return {
    name,
    listen: (h) => { heard.add(h); return () => heard.delete(h); },
    send: (id, data) => invoke("hid_send", { id, data: Array.from(data) }),
    gone: (f) => { if (open) goneFs.push(f); else f(); },
    async close() { await invoke("hid_close"); end(); },
  };
}

// ---- A fake, for tests and for looking at the driver without a keyboard ----

export class FakeLink implements HidLink {
  name = "fake";
  sent: Report[] = [];
  private heard: ((r: Report) => void)[] = [];
  private goneFs: (() => void)[] = [];
  listen(h: (r: Report) => void) { this.heard.push(h); return () => { this.heard = this.heard.filter((x) => x !== h); }; }
  async send(id: number, data: Uint8Array) { this.sent.push({ id, data: data.slice() }); }
  gone(f: () => void) { this.goneFs.push(f); }
  async close() { this.goneFs.splice(0).forEach((f) => f()); }
  /** As if the device sent `bytes` (report id first). */
  input(bytes: number[]) { const r = { id: bytes[0], data: Uint8Array.from(bytes.slice(1)) }; this.heard.forEach((h) => h(r)); }
}
