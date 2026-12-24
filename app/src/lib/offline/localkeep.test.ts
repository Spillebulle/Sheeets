// @vitest-environment jsdom
import { afterEach, beforeEach, expect, it } from "vitest";
import { followLocal, localBack } from "./localkeep";
import { losses, memorySafe } from "./safe";

const proto = Object.getPrototypeOf(localStorage) as Storage, own = { setItem: proto.setItem, removeItem: proto.removeItem };
beforeEach(() => localStorage.clear());
afterEach(() => { Object.assign(proto, own); });

it("who is signed in and the edits not sent come back when localStorage is lost", async () => {
  const safe = memorySafe();
  localStorage.setItem("sheeets.server", "https://s");
  expect(await localBack(safe)).toBe(false);
  const follow = followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  localStorage.setItem("sheeets.unsent.v1", "[1]");
  localStorage.setItem("sheeets.unsent.v2", "[2]");
  localStorage.removeItem("sheeets.unsent.v2");
  localStorage.setItem("sheeets.pictures.drawing", "3");
  localStorage.setItem("other", "x");
  await follow.flush();
  localStorage.clear();
  expect(await localBack(safe)).toBe(true);
  expect(Object.fromEntries(Array.from({ length: localStorage.length }, (_, i) => [localStorage.key(i), localStorage.getItem(localStorage.key(i)!)])))
    .toMatchObject({ "sheeets.server": "https://s", "sheeets.token": "t", "sheeets.unsent.v1": "[1]" });
  expect([localStorage.getItem("sheeets.unsent.v2"), localStorage.getItem("sheeets.pictures.drawing")]).toEqual([null, null]);
  expect(losses().map((l) => l.what)).toEqual(["local"]);
  // Once: the page is started again after it, and is not to be for ever.
  expect(await localBack(safe)).toBe(false);
});

it("somebody signed out is not signed in again by it", async () => {
  const safe = memorySafe();
  await localBack(safe);
  const follow = followLocal(safe);
  localStorage.setItem("sheeets.token", "t");
  await follow.flush();
  localStorage.removeItem("sheeets.token");
  await follow.flush();
  localStorage.clear();
  await localBack(safe);
  expect(localStorage.getItem("sheeets.token")).toBeNull();
});
