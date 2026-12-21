// Pages packed off the main thread, on their way to the device's store
// (`packing.ts`): a page is 0.4 MB of text and packing it takes about twice
// as long as reading it.
import { pack } from "../offline/shelf";

self.onmessage = async (event: MessageEvent<{ id: number; text: string }>) => {
  const { id, text } = event.data;
  try {
    const packed = await pack(new TextEncoder().encode(text).buffer as ArrayBuffer);
    self.postMessage({ id, packed }, { transfer: [packed] });
  } catch (error) { self.postMessage({ id, failed: String((error as Error)?.message ?? error) }); }
};
