/** How a request goes out.  In the app its own copy stands between
 *  (`offline/link.svelte.ts`), and is forgotten when somebody signs out.
 *  A module of its own: `desk.ts`, which `client.svelte.ts` makes, uses it. */
export const way = {
  fetch: (input: string, init?: RequestInit): Promise<Response> => fetch(input, init),
  /** What the app's copy has kept of an answer and can vouch for; none in a
   *  browser, which has no copy (`lib/first.ts`). */
  kept: async (_path: string): Promise<Response | null> => null,
  forget: async (): Promise<void> => {},
  entered: (): void => {},
};
