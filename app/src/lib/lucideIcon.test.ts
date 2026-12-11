// @vitest-environment jsdom
// Our light icon (`LucideIcon.svelte`, put in Lucide's place by
// `vite.config.ts`) against Lucide's own `Icon.svelte`: the same markup for
// every way the app draws an icon, and for the ways it might.  Svelte's
// anchors (empty comments) aside, which no one sees.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { createRawSnippet, flushSync, mount, unmount } from "svelte";
import Lucide from "../../node_modules/@lucide/svelte/dist/Icon.svelte";
import Light from "./LucideIcon.svelte";
import { lightIconSource } from "./iconsource";
// (one file each, as the barrel would be the same files: importing all of it took 50 s)
import BookOpen from "@lucide/svelte/icons/book-open";
import ChevronRight from "@lucide/svelte/icons/chevron-right";
import CopyPlus from "@lucide/svelte/icons/copy-plus";
import Settings2 from "@lucide/svelte/icons/settings-2";
import Trash2 from "@lucide/svelte/icons/trash-2";
import X from "@lucide/svelte/icons/x";
import { __iconData as bookData } from "../../node_modules/@lucide/svelte/dist/icons/book-open.svelte";
import { __iconData as gearData } from "../../node_modules/@lucide/svelte/dist/icons/settings-2.svelte";
import { __iconData as binData } from "../../node_modules/@lucide/svelte/dist/icons/trash.svelte";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function drawn(component: any, props: Record<string, unknown>): string {
  const target = document.createElement("div");
  const made = mount(component, { target, props });
  flushSync();
  const html = target.innerHTML.replace(/<!--[^]*?-->/g, "");
  unmount(made);
  return html;
}

const WAYS: Record<string, unknown>[] = [
  {},
  { size: 16, strokeWidth: 1.5 },
  { size: 18, strokeWidth: 1.5 },
  { size: 20, color: "red" },
  { class: "spin big" },
  { "aria-label": "Books" },
  { title: "x", role: "img" },
  { absoluteStrokeWidth: true, size: 32 },
  { nonScalingStroke: true },
  { width: 10, height: 30 },
  { "data-x": "a\"b&c<d", id: "one" },
  { fill: "blue" },
];

describe("the light icon draws what Lucide draws", () => {
  for (const [name, data] of [["book-open", bookData], ["settings-2", gearData], ["trash (with an alias)", binData]] as const) {
    for (const props of WAYS) {
      it(`${name} ${JSON.stringify(props)}`, () => {
        const ours = drawn(Light, { ...props, icon: data });
        expect(ours).toBe(drawn(Lucide, { ...props, icon: data }));
        expect(ours.startsWith("<svg")).toBe(true);
      });
    }
  }

  it("an icon with children is Lucide's own, children and all", () => {
    const children = createRawSnippet(() => ({ render: () => "<title>Books</title>" }));
    const ours = drawn(Light, { icon: bookData, children });
    expect(ours).toBe(drawn(Lucide, { icon: bookData, children }));
    expect(ours).toContain("<title>Books</title>");
  });

  it("a style or a handler goes to Lucide's own too", () => {
    expect(drawn(Light, { icon: bookData, style: "color: red" })).toBe(drawn(Lucide, { icon: bookData, style: "color: red" }));
    expect(drawn(Light, { icon: bookData, onclick: () => {} })).toBe(drawn(Lucide, { icon: bookData, onclick: () => {} }));
  });

});

// The icon files as rewritten for the build (`iconsource.ts`): Svelte writes
// the attributes that depend on props after the fixed ones, so the order of
// the svg's attributes differs from Lucide's; their names and values, and the
// paths inside, do not.
function sameDrawing(ours: string, theirs: string): void {
  const read = (html: string) => {
    const box = document.createElement("div");
    box.innerHTML = html;
    const svg = box.firstElementChild!;
    return { tag: svg.tagName, attrs: [...svg.attributes].map((a) => `${a.name}=${a.value}`).sort(), inside: svg.innerHTML, count: box.childNodes.length };
  };
  expect(read(ours)).toEqual(read(theirs));
}

describe("the icons the app imports draw what Lucide draws", () => {
  const ICONS = [[BookOpen, bookData], [Settings2, gearData], [Trash2, binData]] as const;
  for (const props of [{}, { size: 16, strokeWidth: 1.5 }, { size: 18, strokeWidth: 1.5 }, { size: 20, color: "red" }, { class: "spin big" },
    { absoluteStrokeWidth: true, size: 32 }, { width: 10, height: 30 }, { color: "" }, { "aria-label": "Books" }, { "data-x": "1" }, { nonScalingStroke: true }]) {
    it(JSON.stringify(props), () => {
      for (const [Icon, data] of ICONS) sameDrawing(drawn(Icon, props), drawn(Lucide, { ...props, icon: data }));
    });
  }

  it("with the svg in their own markup, where the props allow", () => {
    // Lucide's draws Svelte anchors inside the svg; neither of ours does.  The
    // icon's own markup has its fixed attributes first and `class` last;
    // LucideIcon.svelte, for a prop that markup cannot say, keeps Lucide's order.
    const drawnBy = (Icon: unknown, props: Record<string, unknown>) => {
      const target = document.createElement("div");
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const made = mount(Icon as any, { target, props });
      flushSync();
      const svg = target.querySelector("svg")!;
      const said = { comments: [...svg.childNodes].filter((n) => n.nodeType === Node.COMMENT_NODE).length, last: svg.attributes[svg.attributes.length - 1].name };
      unmount(made);
      return said;
    };
    expect(drawnBy(Lucide, { icon: bookData }).comments).toBeGreaterThan(0);
    for (const Icon of [BookOpen, ChevronRight, CopyPlus, Settings2, Trash2, X]) {
      expect(drawnBy(Icon, { size: 16, strokeWidth: 1.5 })).toEqual({ comments: 0, last: "class" });
      expect(drawnBy(Icon, { size: 16, "aria-label": "x" })).toEqual({ comments: 0, last: "aria-label" });
    }
  });
});

describe("rewriting an icon file", () => {
  const FILE = `<script module lang="ts">export const __iconData = { "name": "x", "size": 24, "node": [["path", { "d": "M18 6 6 18" }], ["path", { "d": "m6 6 12 12" }]] };
export const __iconNode = __iconData.node;
</script>

<script lang="ts">import Icon from '../Icon.svelte';
let props = $props();
</script>

<Icon {...props} icon={__iconData} />
`;
  it("puts the svg in the file's own markup and keeps Lucide's way for the rest", () => {
    const out = lightIconSource(FILE)!;
    expect(out).toContain(`viewBox="0 0 24 24"`);
    expect(out).toContain(`<path d="M18 6 6 18" /><path d="m6 6 12 12" />`);
    expect(out).toContain(`{:else}<Icon {...props} icon={__iconData} />{/if}`);
    expect(out).toContain(`"lucide lucide-x lucide-icon"`);
  });
  it("fits every icon file of the Lucide installed, so a new Lucide of another shape is noticed", () => {
    const dir = join(process.cwd(), "node_modules/@lucide/svelte/dist/icons");
    const files = readdirSync(dir).filter((f) => f.endsWith(".svelte"));
    expect(files.length).toBeGreaterThan(1000);
    expect(files.filter((f) => lightIconSource(readFileSync(join(dir, f), "utf8")) === null)).toEqual([]);
  });
  it("leaves a file of another shape as it is", () => {
    expect(lightIconSource(FILE.replace("<Icon {...props} icon={__iconData} />", "<Icon {...props} />"))).toBeNull();
    expect(lightIconSource(FILE.replace(`["path", { "d": "m6 6 12 12" }]`, `["path", { "d": "m6 6 12 12" }, []]`))).toBeNull();
    expect(lightIconSource("<p>nothing</p>")).toBeNull();
  });
  it("keeps a brace in a value from starting an expression", () => {
    expect(lightIconSource(FILE.replace("M18 6 6 18", "a{b}&c"))).toContain(`d="a&#123;b&#125;&amp;c"`);
  });
});
