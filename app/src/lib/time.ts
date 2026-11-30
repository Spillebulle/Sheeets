// "3 min ago" under a day, else the date (STYLE-GUIDE §12).
export function relative(seconds: number | null | undefined, now = Date.now() / 1000): string {
  if (!seconds) return "never";
  const ago = Math.max(0, now - seconds);
  if (ago < 60) return "just now";
  if (ago < 3600) return `${Math.floor(ago / 60)} min ago`;
  if (ago < 86400) return `${Math.floor(ago / 3600)} h ago`;
  return new Date(seconds * 1000).toLocaleDateString("en-GB",
    { day: "numeric", month: "short", year: "numeric" });
}

export function full(seconds: number | null | undefined): string {
  return seconds ? new Date(seconds * 1000).toLocaleString("en-GB") : "";
}
