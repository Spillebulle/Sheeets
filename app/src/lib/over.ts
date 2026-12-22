// A dialog over the screen, without the browser's `showModal()`: that makes
// everything behind it inert, which restyles every element of the screen
// (2,116 of the library's: 231 ms at x6 on the PC, in the frame that answers
// the press, and again as it closes; 2026-12-22).
//
// What `showModal` gave is given here: the dialog lies over all else (its
// scrim is put last in the body), nothing behind it can be pressed (the
// scrim covers it) or reached by Tab (kept inside), Escape and the device's
// Back close it, and what had the focus gets it back.
import type { Action } from "svelte/action";

const REACHED = "a[href], button, input, select, textarea, [tabindex]";
type Watcher = { onclose: (() => void) | null; destroy(): void };

/** On the scrim round a `<dialog open>`; `close` is asked by Escape, Back and a press beside the dialog. */
export const over: Action<HTMLElement, () => void> = (scrim, close) => {
  let shut = close;
  const before = document.activeElement as HTMLElement | null;
  document.body.append(scrim);
  const dialog = scrim.querySelector<HTMLElement>("dialog") ?? scrim;
  dialog.setAttribute("aria-modal", "true");
  if (!dialog.hasAttribute("tabindex")) dialog.tabIndex = -1;
  (dialog.querySelector<HTMLElement>("[autofocus]") ?? dialog).focus({ preventScroll: true });

  const key = (e: KeyboardEvent) => {
    // (keys stay in the dialog: the editor behind it writes a note for a letter)
    e.stopPropagation();
    if (e.key === "Escape" && !watcher) { e.preventDefault(); shut(); return; }
    if (e.key !== "Tab") return;
    const all = [...dialog.querySelectorAll<HTMLElement>(REACHED)].filter((el) => el.tabIndex >= 0 && !(el as HTMLButtonElement).disabled && el.getClientRects().length);
    if (!all.length) { e.preventDefault(); return; }
    const at = document.activeElement, first = all[0], last = all.at(-1)!;
    if (e.shiftKey ? at === first || at === dialog : at === last) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
  };
  // The focus gone from it by a press on nothing: back, or the keys would reach the screen behind.
  const left = () => { setTimeout(() => { if (scrim.isConnected && !scrim.contains(document.activeElement)) dialog.focus({ preventScroll: true }); }, 0); };
  const beside = (e: MouseEvent) => { if (e.target === scrim) shut(); };
  scrim.addEventListener("keydown", key);
  scrim.addEventListener("keyup", stop);
  scrim.addEventListener("focusout", left);
  scrim.addEventListener("click", beside);
  const Made = (globalThis as { CloseWatcher?: new () => Watcher }).CloseWatcher;
  let watcher: Watcher | null = null;
  try { if (Made) { watcher = new Made(); watcher.onclose = () => { watcher = null; shut(); }; } } catch { watcher = null; }
  return {
    update(to) { shut = to; },
    destroy() {
      if (watcher) { watcher.onclose = null; watcher.destroy(); }
      scrim.remove();
      if (before?.isConnected) before.focus({ preventScroll: true });
    },
  };
};
function stop(e: Event) { e.stopPropagation(); }
