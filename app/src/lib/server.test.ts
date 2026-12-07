// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
import { Api } from "./api";
import { clearServer, inShell, loadServer, NOT_REACHED, NOT_SHEEETS, probe, saveServer, tidy, TOO_OLD } from "./server";

afterEach(() => { vi.restoreAllMocks(); clearServer(); });

describe("where the interface is running", () => {
  it("a page served by its server is not the app", () => {
    expect(inShell({ protocol: "https:", hostname: "sheeets.example.com" }, {})).toBe(false);
    expect(inShell({ protocol: "http:", hostname: "localhost" }, {})).toBe(false);
  });

  it("Windows and Android serve the app from tauri.localhost, Linux from tauri:", () => {
    expect(inShell({ protocol: "http:", hostname: "tauri.localhost" }, {})).toBe(true);
    expect(inShell({ protocol: "https:", hostname: "tauri.localhost" }, {})).toBe(true);
    expect(inShell({ protocol: "tauri:", hostname: "localhost" }, {})).toBe(true);
  });

  it("the app's development server is the app too", () => {
    expect(inShell({ protocol: "http:", hostname: "localhost" }, { __TAURI_INTERNALS__: {} })).toBe(true);
  });
});

describe("a server address as typed", () => {
  const url = (typed: string) => { const t = tidy(typed); return "url" in t ? t.url : `error: ${t.error}`; };

  it("gets https when no scheme was typed", () => {
    expect(url("sheeets.example.com")).toBe("https://sheeets.example.com");
    expect(url("  sheeets.example.com/  ")).toBe("https://sheeets.example.com");
  });

  it("loses its trailing slash, a page's hash and /api", () => {
    expect(url("https://sheeets.example.com/")).toBe("https://sheeets.example.com");
    expect(url("https://sheeets.example.com/#/library")).toBe("https://sheeets.example.com");
    expect(url("https://sheeets.example.com/api/")).toBe("https://sheeets.example.com");
    expect(url("https://example.com/sheeets/?x=1")).toBe("https://example.com/sheeets");
  });

  it("keeps a port", () => {
    expect(url("https://example.com:8443")).toBe("https://example.com:8443");
  });

  it("this machine may be plain http, and is when nothing else was said", () => {
    expect(url("localhost:8765")).toBe("http://localhost:8765");
    expect(url("127.0.0.1:8765")).toBe("http://127.0.0.1:8765");
    expect(url("http://localhost:8765/")).toBe("http://localhost:8765");
  });

  it("another machine may not be plain http", () => {
    expect(url("http://192.168.0.4:8765")).toMatch(/^error: .*https:\/\//);
    expect(url("http://sheeets.example.com")).toMatch(/^error: /);
  });

  it("refuses what is not a web address, and a password in one", () => {
    expect(url("")).toMatch(/^error: /);
    expect(url("ftp://example.com")).toMatch(/^error: /);
    expect(url("https://")).toMatch(/^error: /);
    expect(url("https://me:secret@example.com")).toMatch(/^error: .*sign in/);
  });
});

describe("the address kept on this device", () => {
  it("is kept between starts", () => {
    expect(loadServer()).toBe("");
    expect(saveServer("https://sheeets.example.com")).toBe(true);
    expect(loadServer()).toBe("https://sheeets.example.com");
    clearServer();
    expect(loadServer()).toBe("");
  });

  it("something that is not an address counts as none", () => {
    localStorage.setItem("sheeets.server", "javascript:alert(1)");
    expect(loadServer()).toBe("");
  });

  it("a blocked storage says the address was not kept", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("blocked"); });
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); });
    expect(saveServer("https://sheeets.example.com")).toBe(false);
    expect(loadServer()).toBe("");
  });
});

describe("asking an address whether it is a server", () => {
  const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

  it("a Sheeets server says its version", async () => {
    const fetcher = vi.fn(async () => json(200, { ok: true, version: "0.1.0", queued: 0, running: 0 }));
    expect(await probe("https://s.example", fetcher)).toEqual({ ok: true, version: "0.1.0" });
    expect((fetcher.mock.calls[0] as unknown as [string])[0]).toBe("https://s.example/api/health");
  });

  it("another site's page is not a server", async () => {
    expect(await probe("https://s.example", async () => new Response("<html>", { status: 200 }))).toEqual({ ok: false, why: NOT_SHEEETS });
    expect(await probe("https://s.example", async () => json(404, { detail: "Not Found" }))).toEqual({ ok: false, why: NOT_SHEEETS });
    expect(await probe("https://s.example", async () => json(200, { status: "up" }))).toEqual({ ok: false, why: NOT_SHEEETS });
  });

  it("nothing answering is said as that", async () => {
    const fetcher = vi.fn(async () => { throw new TypeError("Failed to fetch"); });
    expect(await probe("https://s.example", fetcher)).toEqual({ ok: false, why: NOT_REACHED });
  });

  it("a server that answers but does not name the app's origin is told apart from no server", async () => {
    // A browser reports a refused cross-origin answer exactly as it reports
    // none.  Asked again with no-cors the answer is opaque, but it is there.
    const fetcher = vi.fn(async (_input: string, init?: RequestInit) => {
      if (init?.mode === "no-cors") return new Response(null, { status: 200 });
      throw new TypeError("Failed to fetch");
    });
    expect(await probe("https://s.example", fetcher)).toEqual({ ok: false, why: TOO_OLD });
    expect(fetcher).toHaveBeenCalledTimes(2);
  });
});

describe("Api with a server chosen later", () => {
  it("puts the address in force at the time in front of every path", async () => {
    let base = "";
    const fetcher = vi.fn(async (_input: string, _init?: RequestInit) => new Response("{}", { status: 200 }));
    const api = new Api(() => base, () => null, vi.fn(), fetcher);
    await api.get("/api/setup");
    base = "https://s.example";
    await api.get("/api/setup");
    api.follow("/api/jobs/j/events", () => {})();
    expect(fetcher.mock.calls.map((c) => c[0])).toEqual(["/api/setup", "https://s.example/api/setup", "https://s.example/api/jobs/j/events"]);
    expect(api.url("/api/x")).toBe("https://s.example/api/x");
  });
});

describe("this device's name in the server's list", () => {
  it("says the app where it is the app, not the browser its window claims to be", async () => {
    const { deviceLabel } = await import("./device");
    const edge = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0";
    expect(deviceLabel(edge, false)).toBe("Edge on Windows");
    expect(deviceLabel(edge, true)).toBe("Sheeets app on Windows");
    expect(deviceLabel("Mozilla/5.0 (Linux; Android 14; TB330FU) AppleWebKit/537.36 Chrome/142.0.0.0 Safari/537.36", true)).toBe("Sheeets app on Android");
  });
});
