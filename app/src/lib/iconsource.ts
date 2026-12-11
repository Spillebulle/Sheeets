// Each Lucide icon file rewritten, as it is built, to draw itself (used by
// `vite.config.ts`, `lightIcons`).  Lucide's file hands its paths to a shared
// component that makes the svg element by element; here the svg and its
// paths are written into the icon's own markup, which Svelte parses once per
// icon and copies for every use, setting only the five attributes that
// depend on the props (`LucideIcon.svelte`, `plainIcon`).  Props it cannot
// say that way go to the shared component as before.
//
// Pure text: nothing here touches a document.  Null where the file is not
// the shape it was written for, which leaves the file as Lucide wrote it.

const DATA = /export const __iconData = (\{.*?\});\s*\n/s;
const IMPORT = "import Icon from '../Icon.svelte';";
const PROPS = "let props = $props();";
const USE = "<Icon {...props} icon={__iconData} />";

type Data = { name?: string; size?: number; width?: number; height?: number; aliases?: unknown[]; node: [string, Record<string, unknown>][] };

/** As text in a Svelte attribute: braces would start an expression. */
const quoted = (v: unknown) => `"${String(v).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/\{/g, "&#123;").replace(/\}/g, "&#125;")}"`;

export function lightIconSource(code: string): string | null {
  const found = DATA.exec(code);
  if (!found || !code.includes(IMPORT) || !code.includes(PROPS) || !code.includes(USE)) return null;
  let data: Data;
  try { data = JSON.parse(found[1]); } catch { return null; }
  if (!Array.isArray(data.node) || data.node.some((n) => !Array.isArray(n) || typeof n[0] !== "string" || !/^[a-z]+$/.test(n[0]) || n.length > 2)) return null;
  const box = Number(data.size ?? data.width ?? 24), high = Number(data.size ?? data.height ?? 24);
  // Lucide's classes for the icon (`buildLucideIconNode`: `mergeClasses`, which drops repeats), its own last
  const names = ["lucide", ...(data.name ? [`lucide-${data.name}`] : []),
    ...(data.aliases ?? []).filter((a): a is string => typeof a === "string" && a.trim() !== "").map((a) => `lucide-${a}`), "lucide-icon"];
  const classes = names.filter((c, i) => names.indexOf(c) === i).join(" ");
  const paths = data.node.map(([tag, attrs]) =>
    `<${tag}${Object.entries(attrs).filter(([, v]) => v != null).map(([k, v]) => ` ${k}=${quoted(v)}`).join("")} />`).join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width={p.width} height={p.height} viewBox=${quoted(`0 0 ${box} ${high}`)}` +
    ` fill="none" stroke={p.stroke} stroke-width={p.strokeWidth} stroke-linecap="round" stroke-linejoin="round"` +
    ` class={p.cls ? ${JSON.stringify(classes + " ")} + p.cls : ${JSON.stringify(classes)}} aria-hidden="true">${paths}</svg>`;
  return code
    .replace(IMPORT, "import Icon, { lucideContext, plainIcon } from '../Icon.svelte';")
    .replace(PROPS, `${PROPS}\nconst context = lucideContext();\nconst p = $derived(plainIcon(props, context, ${box}));`)
    .replace(USE, `{#if p}${svg}{:else}${USE}{/if}`);
}
