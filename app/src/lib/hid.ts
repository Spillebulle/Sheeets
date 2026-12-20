// Reading a controller's own USB interface (WebHID, Chromium and WebView2):
// what its buttons, encoder and touch-sensitive knobs send, where they send
// nothing over MIDI (the Komplete Kontrol keyboards without Native
// Instruments' software).  Read only: nothing is ever sent to the device here.
// This is the capture page's half of the third tier in `controllers.ts`; once
// the reports are known, a profile can read them.

export type Report = { id: number; data: number[]; time: number; changed: number[] };

type HidDevice = { vendorId: number; productId: number; productName: string; opened: boolean; collections: { usagePage: number; usage: number }[];
  open: () => Promise<void>; close: () => Promise<void>; addEventListener: (k: "inputreport", f: (e: { reportId: number; data: DataView; timeStamp: number }) => void) => void };
type HidApi = { requestDevice: (o: { filters: { vendorId?: number }[] }) => Promise<HidDevice[]>; getDevices: () => Promise<HidDevice[]> };

const api = (): HidApi | null => (typeof navigator !== "undefined" && (navigator as unknown as { hid?: HidApi }).hid) || null;
export const hidThere = (): boolean => !!api();

/** Which bytes differ from the report before of the same id. */
export function changes(before: number[] | undefined, now: number[]): number[] {
  if (!before) return [];
  const out: number[] = [];
  for (let k = 0; k < Math.max(before.length, now.length); k++) if (before[k] !== now[k]) out.push(k);
  return out;
}

/** Ask the person to pick a device (a press is needed), open it, and hear its reports. */
export async function listen(vendorId: number | null, heard: (device: string, r: Report) => void): Promise<string[]> {
  const hid = api();
  if (!hid) return [];
  const picked = await hid.requestDevice({ filters: vendorId === null ? [] : [{ vendorId }] });
  const last = new Map<string, number[]>(), names: string[] = [];
  for (const d of picked) {
    if (!d.opened) await d.open();
    const name = `${d.productName} (${d.vendorId.toString(16).padStart(4, "0")}:${d.productId.toString(16).padStart(4, "0")})`;
    names.push(name);
    d.addEventListener("inputreport", (e) => {
      const data = Array.from(new Uint8Array(e.data.buffer, e.data.byteOffset, e.data.byteLength)), key = `${name} ${e.reportId}`;
      heard(name, { id: e.reportId, data, time: e.timeStamp, changed: changes(last.get(key), data) });
      last.set(key, data);
    });
  }
  return names;
}
