// The M32 screen's pictures, made from the app's own Lucide icons: each drawn
// once here in Edge at the screen's size, one bit a pixel, and written into
// `src/lib/hid/icons.gen.ts` as a packed table, so nothing is drawn at run time.
//
//   node tools/m32-icons.mjs [preview.png]
//
// Lucide draws 24 x 24 with a 2-unit stroke; at 15 px that is a one-pixel
// line that anti-aliases away, so the stroke is drawn wider (STROKE) and a
// pixel is lit at half cover or more. The transport signs are filled, as on
// the keyboard's own buttons. Look at the preview before committing a change.
import { readFileSync, writeFileSync } from "node:fs";
import { chromium } from "playwright-core";

const SIZE = 15, STROKE = 2.4, CUT = 0.45;
// screen name -> [lucide file, filled, stroke where the default blurs it]
const ICONS = {
  play: ["play", true], stop: ["square", true], record: ["circle", true], loop: ["repeat", false],
  metronome: ["metronome", false, 2], tempo: ["timer", false], undo: ["undo-2", false], redo: ["redo-2", false],
  octaveUp: ["arrow-up", false], octaveDown: ["arrow-down", false],
  piano: ["piano", false], keys: ["keyboard-music", false], drums: ["drum", false, 2], guitar: ["guitar", false, 2],
  voice: ["mic-vocal", false, 2], sound: ["audio-waveform", false, 2], bell: ["bell", false],
};

const dir = new URL("../node_modules/@lucide/svelte/dist/icons/", import.meta.url);
const svgOf = (file, filled, stroke = STROKE) => {
  const src = readFileSync(new URL(`${file}.svelte`, dir), "utf8");
  const node = JSON.parse(src.match(/__iconData = (\{.*?\});/s)[1]).node;
  const body = node.map(([tag, attrs]) => `<${tag} ${Object.entries(attrs).map(([k, v]) => `${k}="${v}"`).join(" ")}/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${SIZE}" height="${SIZE}" viewBox="0 0 24 24" fill="${filled ? "#000" : "none"}" stroke="#000" stroke-width="${stroke}" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
};

const browser = await chromium.launch({ channel: "msedge" });
const page = await browser.newPage();
const out = {};
for (const [name, [file, filled, stroke]] of Object.entries(ICONS)) {
  const svg = svgOf(file, filled, stroke);
  const alpha = await page.evaluate(async ({ svg, SIZE }) => {
    const img = new Image();
    img.src = "data:image/svg+xml;base64," + btoa(svg);
    await img.decode();
    const c = new OffscreenCanvas(SIZE, SIZE), g = c.getContext("2d");
    g.drawImage(img, 0, 0, SIZE, SIZE);
    return Array.from(g.getImageData(0, 0, SIZE, SIZE).data.filter((_, k) => k % 4 === 3));
  }, { svg, SIZE });
  // rows as 16-bit numbers, bit 0 the left column
  out[name] = Array.from({ length: SIZE }, (_, y) => {
    let r = 0;
    for (let x = 0; x < SIZE; x++) if (alpha[y * SIZE + x] / 255 >= (filled ? 0.6 : CUT)) r |= 1 << x;   // a filled sign without its lone edge pixels
    return r;
  });
}

const preview = process.argv[2];
if (preview) {
  const names = Object.keys(out), Z = 8, W = names.length * (SIZE + 3) * Z;
  await page.setContent(`<canvas id=c width=${W} height=${(SIZE + 2) * Z}></canvas>`);
  const png = await page.evaluate(({ out, SIZE, Z }) => {
    const c = document.getElementById("c"), g = c.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height); g.fillStyle = "#fff";
    Object.values(out).forEach((rows, k) => rows.forEach((r, y) => { for (let x = 0; x < SIZE; x++) if (r & (1 << x)) g.fillRect((k * (SIZE + 3) + 1 + x) * Z, (1 + y) * Z, Z - 1, Z - 1); }));
    return c.toDataURL("image/png").split(",")[1];
  }, { out, SIZE, Z });
  writeFileSync(preview, Buffer.from(png, "base64"));
  // and at true size, white on black, as the screen shows them
  await page.setContent(`<canvas id=c width=${names.length * (SIZE + 3)} height=${SIZE + 2}></canvas>`);
  const small = await page.evaluate(({ out, SIZE }) => {
    const c = document.getElementById("c"), g = c.getContext("2d");
    g.fillStyle = "#000"; g.fillRect(0, 0, c.width, c.height); g.fillStyle = "#fff";
    Object.values(out).forEach((rows, k) => rows.forEach((r, y) => { for (let x = 0; x < SIZE; x++) if (r & (1 << x)) g.fillRect(k * (SIZE + 3) + 1 + x, 1 + y, 1, 1); }));
    return c.toDataURL("image/png").split(",")[1];
  }, { out, SIZE });
  writeFileSync(preview.replace(/\.png$/, "-1x.png"), Buffer.from(small, "base64"));
  console.log(names.join(" "));
}
await browser.close();

const lines = Object.entries(out).map(([n, rows]) => `  ${n}: [${rows.map((r) => "0x" + r.toString(16).padStart(4, "0")).join(", ")}],`);
writeFileSync(new URL("../src/lib/hid/icons.gen.ts", import.meta.url),
  `// Made by tools/m32-icons.mjs from the app's Lucide icons (ISC licence): do not edit.\n` +
  `// ${SIZE} rows of ${SIZE} pixels each, bit 0 the left column.\n` +
  `export const ICON_SIZE = ${SIZE};\nexport const ICON_ROWS = {\n${lines.join("\n")}\n} as const;\n`);
