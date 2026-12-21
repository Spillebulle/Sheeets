// The one way the interface talks to the server: the same public routes a
// desktop or Android client uses.  Every error carries a sentence to show.

import { Unreachable } from "./offline/unreachable";

export class ApiError extends Error {
  /** `detail` is what the server sent where that was more than a sentence. */
  constructor(message: string, readonly status: number, readonly detail?: unknown) { super(message); }
}

type Fetcher = (input: string, init?: RequestInit) => Promise<Response>;

export const SIGNED_OUT = "You have been signed out. Sign in again.";

export class Api {
  /** `base` is the server's address, or a function giving it where it can
   *  change while the app runs (the desktop and Android apps); "" is the
   *  server this page was served by. */
  constructor(
    private where: string | (() => string),
    private token: () => string | null,
    private onSignedOut: (why: string) => void,
    private fetcher: Fetcher = (input, init) => fetch(input, init),
  ) {}

  get base(): string { return typeof this.where === "string" ? this.where : this.where(); }

  url(path: string): string { return this.base + path; }

  private headers(extra?: HeadersInit): Headers {
    const headers = new Headers(extra);
    const token = this.token();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    return headers;
  }

  /** `fresh` asks the server even where the browser holds an answer it was
   *  once told to keep.  "now": the server's own answer and nothing else, for
   *  a screen already showing the app's copy (`lib/first.ts`). */
  async request(method: string, path: string, body?: unknown, fresh: boolean | "now" = false, extra?: HeadersInit): Promise<Response> {
    const init: RequestInit = { method, headers: this.headers(extra) };
    if (fresh) init.cache = fresh === "now" ? "no-store" : "no-cache";
    if (body instanceof FormData || body instanceof Blob) init.body = body;
    else if (body !== undefined) {
      (init.headers as Headers).set("Content-Type", "application/json");
      init.body = JSON.stringify(body);
    }
    let response: Response;
    try {
      response = await this.fetcher(this.url(path), init);
    } catch (error) {
      // The app's own copy says it its own way (`offline/local.ts`).
      throw new ApiError(error instanceof Unreachable ? error.message : "The server could not be reached.", 0);
    }
    if (response.status === 401 && this.token()) {
      this.onSignedOut(SIGNED_OUT);
      throw new ApiError(SIGNED_OUT, 401);
    }
    if (!response.ok) {
      let detail = `The server answered ${response.status}.`;
      let more: unknown;
      try {
        const parsed = await response.json();
        if (typeof parsed.detail === "string") detail = parsed.detail;
        else if (typeof parsed.detail?.message === "string") { detail = parsed.detail.message; more = parsed.detail; }
      } catch { /* not JSON */ }
      throw new ApiError(detail, response.status, more);
    }
    return response;
  }

  private async json<T>(response: Response): Promise<T> {
    return response.status === 204 ? (undefined as T) : response.json();
  }

  async get<T>(path: string, fresh: boolean | "now" = false): Promise<T> { return this.json<T>(await this.request("GET", path, undefined, fresh)); }
  async post<T>(path: string, body?: unknown): Promise<T> { return this.json<T>(await this.request("POST", path, body)); }
  async put<T>(path: string, body?: unknown): Promise<T> { return this.json<T>(await this.request("PUT", path, body)); }
  async del(path: string): Promise<void> { await this.request("DELETE", path); }

  /** A large file sent as the request's whole body, saying how much has gone
   *  (which `fetch` cannot): a library brought in from another app. */
  upload<T>(path: string, file: Blob, onProgress?: (sent: number, total: number) => void): Promise<T> {
    return new Promise<T>((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", this.url(path));
      this.headers().forEach((value, key) => xhr.setRequestHeader(key, value));
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.upload.onprogress = (e) => onProgress?.(e.loaded, e.lengthComputable ? e.total : file.size);
      xhr.onerror = () => reject(new ApiError("The server could not be reached.", 0));
      xhr.onload = () => {
        if (xhr.status === 401 && this.token()) {
          this.onSignedOut(SIGNED_OUT);
          reject(new ApiError(SIGNED_OUT, 401));
          return;
        }
        let parsed: { detail?: unknown } | null = null;
        try { parsed = JSON.parse(xhr.responseText); } catch { /* not JSON */ }
        if (xhr.status < 200 || xhr.status >= 300) {
          const detail = typeof parsed?.detail === "string" ? parsed.detail : `The server answered ${xhr.status}.`;
          reject(new ApiError(detail, xhr.status));
          return;
        }
        resolve(parsed as T);
      };
      xhr.send(file);
    });
  }

  /** A binary resource (image, SVG) as an object URL, fetched with the token. */
  async blobUrl(path: string): Promise<string> {
    const response = await this.request("GET", path);
    return URL.createObjectURL(await response.blob());
  }

  async text(path: string): Promise<string> {
    return (await this.request("GET", path)).text();
  }

  /**
   * Follow a job.  EventSource cannot send a bearer header, so this reads the
   * event stream with fetch.  A stream that ends before the job does (a proxy
   * closing a quiet response, a dropped connection) is opened again, waiting
   * longer each time.  Returns a function that stops following.
   */
  follow<T>(path: string, onEvent: (name: string, data: T) => void, retryMs = 2000): () => void {
    const stop = new AbortController();
    const once = async (): Promise<boolean> => {
      const response = await this.fetcher(this.url(path), { headers: this.headers(), signal: stop.signal });
      if (response.status === 401) { this.onSignedOut(SIGNED_OUT); return true; }
      if (!response.ok || !response.body) return false;
      const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) return false;
        buffer += value;
        let end;
        while ((end = buffer.indexOf("\n\n")) >= 0) {
          const block = buffer.slice(0, end);
          buffer = buffer.slice(end + 2);
          const name = /^event: (.*)$/m.exec(block)?.[1] ?? "message";
          const data = /^data: (.*)$/m.exec(block)?.[1];
          if (data) onEvent(name, JSON.parse(data) as T);
          if (name === "done" || name === "failed") return true;
        }
      }
    };
    (async () => {
      let wait = retryMs;
      while (!stop.signal.aborted) {
        let finished = false;
        try { finished = await once(); } catch { /* dropped; try again */ }
        if (finished || stop.signal.aborted) return;
        await new Promise((resolve) => setTimeout(resolve, wait));
        wait = Math.min(wait * 2, 60000);
      }
    })();
    return () => stop.abort();
  }
}
