// @vitest-environment jsdom
// What was done to a set list and not sent: kept, sent later, on top of what another device did.
import { beforeEach, expect, it } from "vitest";
import { forgetLists, holdList, keepList, leftOf, sendLists, sentList, withLeft } from "./listkeep";
import type { Setlist } from "./setlists";

const list = (ids: string, name = "Friday"): Setlist => ({ id: "s1", name, created: 0, updated: 0, revision: 1,
  items: [...ids].map((id) => ({ id, piece_id: `p-${id}`, note: "" })) });
const names = (l: { items: { id: string }[] } | undefined) => l?.items.map((i) => i.id).join("");
const refused = (status: number) => Object.assign(new Error("no"), { status });
let puts: string[];
const server = (now: Setlist | number, put = 200) => ({
  get: async () => { if (typeof now === "number") throw refused(now); return now as never; },
  put: async (_: string, body?: unknown) => { if (put !== 200) throw refused(put); puts.push(names(body as Setlist)!); return {} as never; },
});
beforeEach(() => { localStorage.clear(); puts = []; });

it("what was left is sent on top of what another device did since", async () => {
  keepList(list("ab"), list("abn"));
  keepList(list("abn"), list("bn"));                          // the first `was` stands until it is sent
  expect(names(withLeft([list("abx")])[0])).toBe("bnx");
  await sendLists(server(list("abx")));
  expect([puts, leftOf("s1")]).toEqual([["bnx"], null]);
});
it("with the server away it stays, and goes as it was left where only the queue takes it", async () => {
  keepList(list("ab"), list("b"));
  await sendLists(server(0, 0));
  expect(names(leftOf("s1")?.mine)).toBe("b");
  await sendLists(server(0));
  expect([puts, leftOf("s1")]).toEqual([["b"], null]);
});
it("signed out it stays; deleted on another device there is nothing to send it to", async () => {
  keepList(list("ab"), list("b"));
  await sendLists(server(401, 401));
  expect(leftOf("s1")).not.toBeNull();
  await sendLists(server(404));
  expect([puts, leftOf("s1")]).toEqual([[], null]);
});
it("one a screen has open is that screen's to send", async () => {
  keepList(list("ab"), list("b"));
  const letGo = holdList("s1");
  await sendLists(server(list("ab")));
  expect(puts).toEqual([]);
  letGo();
  await sendLists(server(list("ab")));
  expect(puts).toEqual(["b"]);
});
it("changed while it was sent: the newer change stays, counted from what was sent", () => {
  const first = keepList(list("ab"), list("b"));
  const second = keepList(list("b"), list("bn"));
  expect(sentList("s1", first, list("b"))).toBe(false);
  expect([names(leftOf("s1")?.was), names(leftOf("s1")?.mine)]).toEqual(["b", "bn"]);
  expect(sentList("s1", second, list("bn"))).toBe(true);
  expect(leftOf("s1")).toBeNull();
});
it("goes when somebody signs out, and a piece's edits are not taken for a list", () => {
  keepList(list("ab"), list("b"));
  localStorage.setItem("sheeets.unsent.p", "{}");
  forgetLists();
  expect(Object.keys(localStorage)).toEqual(["sheeets.unsent.p"]);
});
