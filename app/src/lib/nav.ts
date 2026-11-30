import { CircleCheck, Library, Settings, Upload } from "@lucide/svelte";

// The same list feeds the sidebar and the bottom bar so the two can never
// disagree.
export const destinations = [
  { id: "library", label: "Library", icon: Library },
  { id: "upload", label: "Upload", icon: Upload },
  { id: "review", label: "Review", icon: CircleCheck },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

/** Which destination a route belongs under: the editor is opened from the library. */
export function section(first: string | undefined): string {
  return first === "edit" ? "library" : first ?? "library";
}
