// The formatters are made once: `toLocaleDateString` with options builds one
// on every call, 86 ms over the library's 171 rows on the tablet (CPU profile,
// 2026-12-11).  `time.test.ts` holds the text to what those calls said.
const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
// (what `toLocaleString` uses when given no options: every field, numeric)
const FULL = new Intl.DateTimeFormat("en-GB",
  { year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric" });

// "3 min ago" under a day, else the date (STYLE-GUIDE §12).
export function relative(seconds: number | null | undefined, now = Date.now() / 1000): string {
  if (!seconds) return "never";
  const ago = Math.max(0, now - seconds);
  if (ago < 60) return "just now";
  if (ago < 3600) return `${Math.floor(ago / 60)} min ago`;
  if (ago < 86400) return `${Math.floor(ago / 3600)} h ago`;
  return DATE.format(seconds * 1000);
}

export function full(seconds: number | null | undefined): string {
  return seconds ? FULL.format(seconds * 1000) : "";
}
