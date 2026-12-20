import { ListChecks, Library, ListMusic, Piano, Settings, Upload } from "@lucide/svelte";

// The same list feeds the sidebar and the bottom bar so the two can never
// disagree.
export const destinations = [
  { id: "library", label: "Library", icon: Library },
  { id: "setlists", label: "Set lists", icon: ListMusic },
  { id: "upload", label: "Upload", icon: Upload },
  { id: "review", label: "Review", icon: ListChecks },
  { id: "instruments", label: "Instruments", icon: Piano },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

/** Which destination a route belongs under: the editor and the viewer are
 *  opened from the library, and a set list is played from Set lists. */
export function section(first: string | undefined): string {
  if (first === "edit" || first === "view" || first === "new" || first === "piece") return "library";
  if (first === "play") return "setlists";
  return first ?? "library";
}
