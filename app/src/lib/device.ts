// A name for this device in the server's device list, so the owner can tell
// the tablet from the laptop when signing one out.
import { inShell } from "./server";

export function deviceLabel(agent = navigator.userAgent, shell = inShell()): string {
  // The app's window is a WebView that names itself as a browser it is not.
  const browser = shell ? "Sheeets app" : /Edg\//.test(agent) ? "Edge" : /Chrome\//.test(agent) ? "Chrome"
    : /Firefox\//.test(agent) ? "Firefox" : /Safari\//.test(agent) ? "Safari" : "Browser";
  const system = /Android/.test(agent) ? "Android" : /Windows/.test(agent) ? "Windows"
    : /Mac OS X/.test(agent) ? "Mac" : /Linux/.test(agent) ? "Linux" : "";
  return system ? `${browser} on ${system}` : browser;
}
