// What the editor needs to run on the device, put where the build takes it
// from: Python for the browser as its package has it, and the editor's own
// code (`tools/desk_bundle.py`, by any Python: SHEEETS_PYTHON, or the one that
// is called `python3` or `python`).
import { spawnSync } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync } from "node:fs";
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
