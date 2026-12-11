<!--
  Every Lucide icon in the app is drawn by this, not by Lucide's own
  `Icon.svelte`: `vite.config.ts` (`lightIcons`) points the `../Icon.svelte`
  import of each file in `@lucide/svelte/dist/icons/` here.  Lucide's builds
  its markup afresh for every icon, with spreads and a `<svelte:element>` per
  path: 162 ms of the 213 ms the tablet spent making the library's first 24
  rows, nine icons a row (CPU profile, 2026-12-11).  This works out the same
  attributes and paths once per icon, size, stroke, colour and class, and
  each icon copies them: the paths as a copy of nodes made once.  (Not as
  text with `{@html}`: parsing it was 0.36 ms an icon at 6x slowdown.)  What
  that cannot carry (children, a handler, a class given as a list, a style,
  Lucide's context) goes to Lucide's own component, so nothing is lost.
  `lucideIcon.test.ts` holds the markup to Lucide's.
-->
<script module lang="ts">
  import Slow from "../../node_modules/@lucide/svelte/dist/Icon.svelte";
  import buildLucideIconNode from "../../node_modules/@lucide/svelte/dist/utils/buildLucideIconNode.js";
  import { hasA11yProp } from "../../node_modules/@lucide/svelte/dist/utils/hasA11yProp.js";
  import { getLucideContext } from "../../node_modules/@lucide/svelte/dist/context.js";

  type IconData = { name?: string; size?: number; width?: number; height?: number; aliases?: string[]; node: [string, Record<string, string | number>][] };
  type Drawing = { attrs: [string, string][]; paths: DocumentFragment };
  type Asked = { color: unknown; width: unknown; height: unknown; strokeWidth: unknown; absoluteStrokeWidth: boolean; nonScalingStroke: boolean; cls: string | undefined; rest: Record<string, unknown> };

  const SVG = "http://www.w3.org/2000/svg";
  // What Lucide's component takes by name; every other prop is an attribute.
  const NAMED = new Set(["color", "size", "width", "height", "strokeWidth", "absoluteStrokeWidth", "nonScalingStroke", "iconNode", "icon", "class", "children"]);
  const made = new Map<string, Drawing>();

  /** Lucide's attributes in Lucide's order (`Icon.svelte`, `buildLucideIconNode`), and its paths. */
  function drawingOf(icon: IconData, o: Asked): Drawing {
    const [, attrs, nodes = []] = buildLucideIconNode(icon as never, {
      color: o.color as string, width: o.width as number, height: o.height as number, strokeWidth: o.strokeWidth as number,
      absoluteStrokeWidth: o.absoluteStrokeWidth, nonScalingStroke: o.nonScalingStroke,
      className: "lucide-icon", hasA11yProp: hasA11yProp(o.rest), attributes: o.rest,
    }) as [string, Record<string, unknown>, [string, Record<string, unknown>][]];
    // (Lucide's own class is a list of its classes and the one given, joined as Svelte's clsx joins it)
    const all: Record<string, unknown> = { ...attrs, class: [...String(attrs.class).split(" "), o.cls].filter(Boolean).join(" ") };
    const paths = document.createDocumentFragment();
    for (const [tag, a] of nodes) {
      const el = document.createElementNS(SVG, tag);
      for (const k in a) if (a[k] != null) el.setAttribute(k, String(a[k]));
      paths.append(el);
    }
    return { attrs: Object.entries(all).filter(([, v]) => v != null).map(([k, v]) => [k, String(v)]), paths };
  }

  function fill(svg: SVGElement, d: Drawing): void {
    while (svg.attributes.length) svg.removeAttribute(svg.attributes[0].name);
    for (const [k, v] of d.attrs) svg.setAttribute(k, v);
    svg.replaceChildren(d.paths.cloneNode(true));
  }

  // ------------------------------------------- for the icons' own markup

  /** Lucide's context, read where an icon is made (`lib/iconsource.ts`). */
  export const lucideContext = (): unknown => getLucideContext();

  type Plain = { width: number | string; height: number | string; stroke: string; strokeWidth: number | string; cls: string };

  /** The five attributes an icon's own markup sets (`lib/iconsource.ts`), as
   *  Lucide works them out; null for any prop that markup cannot say, which
   *  then goes to this component.  `box` is the icon's own size. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  export function plainIcon(p: Record<string, any>, context: unknown, box: number): Plain | null {
    if (context) return null;
    for (const k in p) {
      const v = p[k];
      if (k === "size" || k === "width" || k === "height" || k === "strokeWidth") { if (typeof v !== "number" && typeof v !== "string") return null; }
      else if (k === "color" || k === "class") { if (typeof v !== "string") return null; }
      else if (k === "absoluteStrokeWidth") { if (typeof v !== "boolean") return null; }
      else return null;
    }
    const size = p.size ?? 24, width = p.width ?? size, height = p.height ?? size, given = p.strokeWidth ?? 2;
    return {
      width, height, stroke: p.color || "currentColor", cls: p.class ?? "",
      strokeWidth: p.absoluteStrokeWidth ? (Number(given) * box) / Number(width) : given,
    };
  }

  /** The drawing for these props, or null where Lucide's own component must draw it. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  function drawingFor(p: Record<string, any>): Drawing | null {
    if (p.children || (p.class != null && typeof p.class !== "string")) return null;
    const rest: Record<string, unknown> = {};
    let said = "";
    for (const k in p) {
      if (NAMED.has(k)) continue;
      const v = p[k];
      if (k === "style" || k.startsWith("on") || k.startsWith("$$")) return null;
      if (v != null && typeof v !== "string" && typeof v !== "number") return null;
      rest[k] = v;
      said += `|${k}=${typeof v}:${v}`;
    }
    const icon: IconData = p.icon ?? { node: p.iconNode ?? [], aliases: [], size: 24 };
    const size = p.size ?? 24;
    const o: Asked = {
      color: p.color ?? "currentColor", width: p.width ?? size, height: p.height ?? size,
      strokeWidth: p.strokeWidth ?? 2, absoluteStrokeWidth: p.absoluteStrokeWidth ?? false,
      nonScalingStroke: p.nonScalingStroke ?? false, cls: p.class, rest,
    };
    // (each icon's data names it; data given without a name is told apart by its paths)
    const which = icon.name ?? JSON.stringify(icon.node);
    const key = `${which}|${o.color}|${o.width}|${o.height}|${o.strokeWidth}|${o.absoluteStrokeWidth}|${o.nonScalingStroke}|${o.cls}${said}`;
    let d = made.get(key);
    if (d === undefined) { d = drawingOf(icon, o); made.set(key, d); }
    return d;
  }
</script>

<script lang="ts">
  const all = $props();
  const context = getLucideContext();
  const drawing = $derived(context ? null : drawingFor(all));
</script>

{#if drawing}<svg {@attach (svg: SVGElement) => fill(svg, drawing)}></svg>{:else}<Slow {...all} />{/if}
