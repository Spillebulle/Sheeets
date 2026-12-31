// https in front of a plain local server, with a certificate made for the run: the released Android app takes nothing else.
//   node tools/qa/tls.mjs <key.pem> <cert.pem> <https port> <http port>
import { readFileSync } from "node:fs"; import net from "node:net"; import tls from "node:tls";
const [key, cert, from, to] = process.argv.slice(2);
tls.createServer({ key: readFileSync(key), cert: readFileSync(cert) }, (a) => { const b = net.connect(+to, "127.0.0.1"); a.pipe(b).pipe(a); for (const [x, y] of [[a, b], [b, a]]) { x.on("error", () => y.destroy()); x.on("close", () => y.destroy()); } })
  .on("tlsClientError", (e) => console.log("refused:", e.message)).listen(+from, "127.0.0.1", () => console.log("https on", from));
