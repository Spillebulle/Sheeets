// @vitest-environment jsdom
import { flushSync, mount, unmount } from "svelte";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "../lib/client.svelte";
import TopBar from "./TopBar.svelte";

let shown: Record<string, unknown> | null = null;
afterEach(() => { if (shown) unmount(shown); shown = null; document.body.innerHTML = ""; vi.restoreAllMocks(); });

async function bar(card: string | null) {
  vi.spyOn(api, "get").mockResolvedValue({ queued: 0, running: 1, version: "0", card } as never);
  shown = mount(TopBar as never, { target: document.body, props: {} as never }) as Record<string, unknown>;
  await vi.waitFor(() => { flushSync(); expect(document.body.textContent).toContain("1 reading"); });
  return document.body.querySelector(".badge.caution");
}

it("a reader that lost its graphics card is said beside what is being read", async () => {
  expect((await bar("missing"))?.textContent).toBe("No graphics card");
});

it("nothing is said while the card is there", async () => {
  expect(await bar("ok")).toBeNull();
});
