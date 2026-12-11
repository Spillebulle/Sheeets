// Pages drawn as pictures off the main thread (`flat.ts`, `flatpic.ts`).
import { drawFlat, facesIn, fontBytes } from "./flat";

type Ask = { id: number; svg: string; width: number; height: number };
type Fonts = { add(face: FontFace): void };

// The fonts drawings carry, loaded once each: by their source, so that two
// drawings carrying different fonts under one name do not share one.
const loaded = new Map<string, string>();

self.onmessage = async (e: MessageEvent<Ask>) => {
  const { id, svg, width, height } = e.data;
  try {
    if (typeof OffscreenCanvas === "undefined") throw new Error("no OffscreenCanvas in a worker");
    const names: Record<string, string> = {};
    for (const face of facesIn(svg)) {
      let name = loaded.get(face.src);
      if (!name) {
        name = `carried${loaded.size}`;
        // (from its bytes, never its data: url, which kills the tab in Edge 160: `fontBytes`)
        const font = new FontFace(name, fontBytes(face.src));
        await font.load();
        (self as unknown as { fonts: Fonts }).fonts.add(font);
        loaded.set(face.src, name);
      }
      names[face.family] = name;
    }
    const began = performance.now();
    const canvas = new OffscreenCanvas(width, height);
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("no 2d canvas in a worker");
    drawFlat(svg, ctx, width, height, names);
    const bitmap = canvas.transferToImageBitmap();
    (self as unknown as Worker).postMessage({ id, bitmap, ms: performance.now() - began }, [bitmap]);
  } catch (error) {
    (self as unknown as Worker).postMessage({ id, refused: error instanceof Error ? error.message : String(error) });
  }
};
