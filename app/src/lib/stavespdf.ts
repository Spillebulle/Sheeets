/**
 * A PDF of `pages` A4 pages of ten empty five-line staves, four bars to a
 * staff: an original for a piece made on the device, so that Check can be
 * entered and timed (the measuring run, review I2).  The same drawing as
 * `tools/walk-pieces.mjs` `stavesPdf`, so the walks' bar boxes fit it too.
 */
export function stavesPdf(pages: number): Uint8Array {
  const objects: string[] = [];
  const kids: string[] = [];
  for (let p = 0; p < pages; p++) {
    let draw = "1 w\n";
    for (let s = 0; s < 10; s++) for (let l = 0; l < 5; l++) { const y = 780 - s * 72 - l * 7; draw += `50 ${y} m 545 ${y} l S\n`; }
    for (let s = 0; s < 10; s++) for (const x of [50, 174, 298, 422, 545]) { const y = 780 - s * 72; draw += `${x} ${y} m ${x} ${y - 28} l S\n`; }
    const content = 3 + p * 2, page = content + 1;
    objects[content] = `<< /Length ${draw.length} >>\nstream\n${draw}endstream`;
    objects[page] = `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents ${content} 0 R >>`;
    kids.push(`${page} 0 R`);
  }
  objects[1] = "<< /Type /Catalog /Pages 2 0 R >>";
  objects[2] = `<< /Type /Pages /Kids [${kids.join(" ")}] /Count ${pages} >>`;
  let pdf = "%PDF-1.4\n";
  const offsets: number[] = [];
  for (let i = 1; i < objects.length; i++) { offsets[i] = pdf.length; pdf += `${i} 0 obj\n${objects[i]}\nendobj\n`; }
  const xref = pdf.length;
  pdf += `xref\n0 ${objects.length}\n0000000000 65535 f \n`;
  for (let i = 1; i < objects.length; i++) pdf += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  // (every character is ASCII: one byte each)
  return Uint8Array.from(pdf, (c) => c.charCodeAt(0));
}
