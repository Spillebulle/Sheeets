// What one mode hands the next on the piece screen: where Play was, so that
// Edit and Check open on that page and Play comes back to it.  This task has
// the shape only; Task 12 adds the functions that read it.
import type { Zoom } from "../viewer";

export type PlayPlace = { entry: number; page: number; surface: "score" | "scan"; zoom: Zoom; two: boolean };
