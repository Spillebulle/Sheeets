// A page of the original as a finished picture, the size it is shown, before
// its piece is opened (`firstcover.svelte.ts`).  Painted as `ScanLeaf` paints
// it: the same picture, the same size, the same smoothing.
import { way } from "../way";

const sheetOf = async (path: string): Promise<Blob | null> => { const r = await way.kept(path).catch(() => null); return r ? r.blob() : null; };

/** How large a PNG says it is, in its first 24 bytes; null for anything else. */
export function pngSize(head: Uint8Array): { width: number; height: number } | null {
  if (head.length < 24 || head[0] !== 0x89 || head[1] !== 0x50 || head[2] !== 0x4E || head[3] !== 0x47) return null;
  const at = (k: number) => ((head[k] << 24) | (head[k + 1] << 16) | (head[k + 2] << 8) | head[k + 3]) >>> 0, width = at(16), height = at(20);
  return width && height ? { width, height } : null;
}
const shapes = new Map<string, { of: object; is: { width: number; height: number } }>();
/** The size of a page of the original as the device has it. */
export async function scanShape(path: string): Promise<{ width: number; height: number } | null> {
  const of = way.stands(path), had = shapes.get(path);
  if (!of) return null;
  if (had?.of === of) return had.is;
  const sheet = await sheetOf(path);
  if (!sheet) return null;
  let is = pngSize(new Uint8Array(await sheet.slice(0, 24).arrayBuffer()));
  if (!is) { const b = await createImageBitmap(sheet).catch(() => null); if (!b) return null; is = { width: b.width, height: b.height }; b.close(); }
  shapes.set(path, { of, is });
  return is;
}
export async function scanPicture(path: string, width: number, height: number): Promise<ImageBitmap | null> {
  const sheet = typeof OffscreenCanvas === "undefined" ? null : await sheetOf(path), whole = sheet && await createImageBitmap(sheet).catch(() => null);
  if (!whole) return null;
  const canvas = new OffscreenCanvas(width, height), ctx = canvas.getContext("2d");
  if (!ctx) { whole.close(); return null; }
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(whole, 0, 0, width, height);
  whole.close();
  return canvas.transferToImageBitmap();
}
