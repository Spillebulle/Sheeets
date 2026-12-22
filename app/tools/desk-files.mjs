// What the editor needs to run on the device, put where the build takes it
// from: Python for the browser as its package has it, and the editor's own
// code (`tools/desk_bundle.py`, by any Python: SHEEETS_PYTHON, or the one that
// is called `python3` or `python`).
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const app = fileURLToPath(new URL("..", import.meta.url));
const from = `${app}node_modules/pyodide/`;
const version = JSON.parse(readFileSync(`${from}package.json`, "utf8")).version;
const to = `${app}public/desk/pyodide-${version}/`;
if (!readFileSync(`${app}src/lib/desk.ts`, "utf8").includes(`desk/pyodide-${version}/`)) {
  throw new Error(`src/lib/desk.ts names another Pyodide than ${version}`);
}
mkdirSync(`${app}public/desk`, { recursive: true });
for (const old of readdirSync(`${app}public/desk`)) {
  if (old.startsWith("pyodide-") && old !== `pyodide-${version}`) rmSync(`${app}public/desk/${old}`, { recursive: true });
}
if (!existsSync(to)) {
  for (const file of ["pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) cpSync(from + file, to + file);
}
const named = process.env.SHEEETS_PYTHON ? [process.env.SHEEETS_PYTHON] : process.platform === "win32" ? ["python"] : ["python3", "python"];
if (!named.some((python) => spawnSync(python, ["tools/desk_bundle.py"], { cwd: `${app}..`, stdio: "inherit" }).status === 0)) {
  throw new Error("No Python packed the editor's code; set SHEEETS_PYTHON to one.");
}

// Verovio, its WebAssembly taken out of the script it is packed in: as text
// inside 7 MB of JavaScript it was read twice, by both workers, before the
// browser could compile it (200 ms each on the owner's tablet to read, and as
// much to take apart, 2026-12-22).  As a file of its own it is compiled as it
// comes.  Nothing else of the package is changed.
const engraver = `${app}node_modules/verovio/`, print = JSON.parse(readFileSync(`${engraver}package.json`, "utf8")).version, into = `${app}public/desk/verovio-${print}/`;
if (!readFileSync(`${app}src/lib/desk.ts`, "utf8").includes(`desk/verovio-${print}/`)) throw new Error(`src/lib/desk.ts names another Verovio than ${print}`);
for (const old of readdirSync(`${app}public/desk`)) if (old.startsWith("verovio-") && old !== `verovio-${print}`) rmSync(`${app}public/desk/${old}`, { recursive: true });
if (!existsSync(into)) {
  let script = readFileSync(`${engraver}dist/verovio-module.mjs`, "utf8");
  const swap = (from, to) => { if (script.split(from).length !== 2) throw new Error(`Verovio is packed another way: no single ${from.slice(0, 60)}`); script = script.replace(from, () => to); };
  const start = "function findWasmBinary(){return binaryDecode(", end = ")}function getBinarySync(", a = script.indexOf(start) + start.length, b = script.indexOf(end, a);
  if (a < start.length || b < a) throw new Error("Verovio's WebAssembly was not found in its script.");
  const text = new Function(`return ${script.slice(a, b)}`)(), bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) { const c = text.charCodeAt(i); bytes[i] = (~c >> 8) & c; }      // (as its `binaryDecode`)
  if (!WebAssembly.validate(bytes)) throw new Error("Verovio's WebAssembly came out broken.");
  script = `${script.slice(0, a)}""${script.slice(b)}`;
  const call = /async function instantiateArrayBuffer\(binaryFile,imports\)\{try\{/.exec(script)?.[0];
  if (!call) throw new Error("Verovio is started another way.");
  swap(call, `${call}try{return await WebAssembly.instantiateStreaming(fetch(new URL("verovio.wasm",import.meta.url)),imports)}catch(e){binaryFile=new Uint8Array(await(await fetch(new URL("verovio.wasm",import.meta.url))).arrayBuffer())}`);
  mkdirSync(into, { recursive: true });
  writeFileSync(`${into}verovio.wasm`, bytes);
  writeFileSync(`${into}verovio.mjs`, script);
}
