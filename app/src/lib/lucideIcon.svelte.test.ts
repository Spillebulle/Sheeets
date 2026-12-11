// @vitest-environment jsdom
// The light icon follows its props when they change, to Lucide's own markup and back.
import { describe, expect, it } from "vitest";
import { flushSync, mount, unmount } from "svelte";
import Lucide from "../../node_modules/@lucide/svelte/dist/Icon.svelte";
import Light from "./LucideIcon.svelte";
import { __iconData as bookData } from "../../node_modules/@lucide/svelte/dist/icons/book-open.svelte";
import { __iconData as gearData } from "../../node_modules/@lucide/svelte/dist/icons/settings-2.svelte";

const bare = (el: Element) => el.innerHTML.replace(/<!--[^]*?-->/g, "");

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function lucide(props: Record<string, any>): string {
  const target = document.createElement("div");
  const made = mount(Lucide, { target, props: props as never });
  flushSync();
  const html = bare(target);
  unmount(made);
  return html;
}

describe("the light icon, changed", () => {
  it("draws what Lucide draws after each change", () => {
    const props = $state<Record<string, unknown>>({ icon: bookData, size: 16, strokeWidth: 1.5 });
    const target = document.createElement("div");
    const made = mount(Light, { target, props });
    flushSync();
    expect(bare(target)).toBe(lucide({ icon: bookData, size: 16, strokeWidth: 1.5 }));
    props.size = 24; props["aria-label"] = "Books";
    flushSync();
    expect(bare(target)).toBe(lucide({ icon: bookData, size: 24, strokeWidth: 1.5, "aria-label": "Books" }));
    props.icon = gearData; delete props["aria-label"]; props.class = "x";
    flushSync();
    expect(bare(target)).toBe(lucide({ icon: gearData, size: 24, strokeWidth: 1.5, class: "x" }));
    props.style = "color: red";      // to Lucide's own and back
    flushSync();
    expect(bare(target)).toBe(lucide({ icon: gearData, size: 24, strokeWidth: 1.5, class: "x", style: "color: red" }));
    delete props.style;
    flushSync();
    expect(bare(target)).toBe(lucide({ icon: gearData, size: 24, strokeWidth: 1.5, class: "x" }));
    unmount(made);
  });
});
