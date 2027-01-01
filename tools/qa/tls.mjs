// https in front of a plain local server, with a certificate made for the run: the released Android app takes nothing else.
//   node tools/qa/tls.mjs <key.pem> <cert.pem> <https port> <http port>
import { existsSync, readFileSync } from "node:fs"; import net from "node:net"; import tls from "node:tls";
const [key, cert, from, to] = process.argv.slice(2);
// While a file "hold" lies in this folder, what an app says is taken and never passed on nor answered: a network that is there and leads nowhere.
tls.createServer({ key: readFileSync(key), cert: readFileSync(cert) }, (a) => { const b = net.connect(+to, "127.0.0.1"); let held = false; const over = setInterval(() => { if (held && !existsSync("hold")) a.destroy(); }, 200);
  a.on("data", (d) => { if (held || (held = existsSync("hold"))) return; b.write(d); }); b.on("data", (d) => { if (!held) a.write(d); }); a.on("end", () => b.end()); b.on("end", () => a.end());
  for (const [x, y] of [[a, b], [b, a]]) { x.on("error", () => y.destroy()); x.on("close", () => { clearInterval(over); y.destroy(); }); } }).listen(+from, "127.0.0.1");
