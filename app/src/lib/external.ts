// Links that leave the interface.  A browser opens them in a new tab by
// itself; the app's window has no tabs, so there the address is handed to
// the system's own browser.
import { inShell } from "./server";

type Opener = (url: string) => Promise<void>;

async function systemBrowser(url: string): Promise<void> {
  const { openUrl } = await import("@tauri-apps/plugin-opener");
  await openUrl(url);
}

/** `use:external` on an `<a href target="_blank">`. */
export function external(node: HTMLAnchorElement, options: { shell?: boolean; open?: Opener } = {}) {
  const shell = options.shell ?? inShell();
  const open = options.open ?? systemBrowser;
  const clicked = (event: MouseEvent) => {
    if (!shell) return;
    event.preventDefault();
    open(node.href).catch(() => { /* no browser to hand it to: nothing to show for a link */ });
  };
  node.addEventListener("click", clicked);
  return { destroy: () => node.removeEventListener("click", clicked) };
}
