// Invented music for the tests: a flute part of quarter notes, and the notes of any part as a list.
const STEPS = "CDEFGAB";
export const invented = (title, bars = 24) => `<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0"><work><work-title>${title}</work-title></work><part-list><score-part id="P1"><part-name>Flute</part-name></score-part></part-list><part id="P1">${
  Array.from({ length: bars }, (_, m) => `<measure number="${m + 1}">${m ? "" : "<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>"}${
    [0, 1, 2, 3].map((k) => { const n = (m * 3 + k * 2) % 10; return `<note><pitch><step>${STEPS[n % 7]}</step><octave>${4 + Math.floor(n / 7)}</octave></pitch><duration>1</duration><type>quarter</type></note>`; }).join("")}</measure>`).join("")}</part></score-partwise>`;
export const pitches = (xml) => [...xml.matchAll(/<pitch>\s*<step>(\w)<\/step>\s*(?:<alter>[^<]*<\/alter>\s*)?<octave>(\d)<\/octave>/g)].map((m) => STEPS.indexOf(m[1]) + 7 * Number(m[2]));
/** [how many notes differ, by how many steps], or null where the counts differ. */
export const differ = (a, b) => (a.length !== b.length ? null : a.map((v, k) => b[k] - v).filter(Boolean));
export const client = (base, token) => {
  const auth = { Authorization: `Bearer ${token}` };
  const get = async (path) => { const r = await fetch(base + path, { headers: auth }); if (!r.ok) throw new Error(`${path}: ${r.status}`); return r; };
  return {
    json: async (path) => (await get(path)).json(), text: async (path) => (await get(path)).text(),
    post: async (path, body) => { const form = body instanceof FormData; const r = await fetch(base + path, { method: "POST", headers: form ? auth : { ...auth, "content-type": "application/json" }, body: form ? body : JSON.stringify(body ?? {}) }); if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`); return r.json().catch(() => null); },
    put: async (path, body) => { const r = await fetch(base + path, { method: "PUT", headers: { ...auth, "content-type": "application/json" }, body: JSON.stringify(body) }); if (!r.ok) throw new Error(`${path}: ${r.status} ${await r.text()}`); return r.json().catch(() => null); },
    del: (path) => fetch(base + path, { method: "DELETE", headers: auth }),
    async bring(title, bars) { const f = new FormData(); f.append("file", new Blob([invented(title, bars)], { type: "application/xml" }), `${title}.musicxml`); const r = await this.post("/api/pieces/import", f); return typeof r.piece === "string" ? r.piece : r.piece?.id ?? r.id; },
    async music(piece) { const p = await this.json(`/api/pieces/${piece}`); return pitches(await this.text(`/api/versions/${p.current_version_id}/files/score.musicxml`)); },
    async ink(piece) { return (await this.json(`/api/pieces/${piece}/annotations?after=0&history=0`)).added.filter((m) => m.kind === "ink"); },
  };
};
