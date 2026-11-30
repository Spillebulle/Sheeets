import { CircleCheck, Settings, Upload } from "@lucide/svelte";

// Three destinations in milestone 1; the same list feeds the sidebar and the
// bottom bar so the two can never disagree.
export const destinations = [
  { id: "upload", label: "Upload", icon: Upload },
  { id: "review", label: "Review", icon: CircleCheck },
  { id: "settings", label: "Settings", icon: Settings },
] as const;
