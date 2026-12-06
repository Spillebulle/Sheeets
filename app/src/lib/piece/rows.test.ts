import { describe, expect, it } from "vitest";
import { rowUntil } from "./rows";

describe("a version's row fetched in the background", () => {
  it("is fetched again after a failed first fetch, and arrives", async () => {
    let calls = 0;
    const waited: number[] = [];
    const got = await rowUntil(async () => { if (++calls === 1) throw new Error("502"); return { id: "v5" }; }, () => true,
      [1000, 2000], async (ms) => { waited.push(ms); });
    expect([got, calls, waited]).toEqual([{ id: "v5" }, 2, [1000]]);
  });

  it("waits longer each time, then keeps the last wait", async () => {
    let calls = 0;
    const waited: number[] = [];
    await rowUntil(async () => { if (++calls < 5) throw new Error("offline"); return 1; }, () => true, [1, 2, 4], async (ms) => { waited.push(ms); });
    expect(waited).toEqual([1, 2, 4, 4]);
  });

  it("stops when it is no longer wanted", async () => {
    let calls = 0, wanted = true;
    const got = await rowUntil(async () => { calls++; throw new Error("down"); }, () => wanted, [1], async () => { wanted = false; });
    expect([got, calls]).toEqual([null, 1]);
  });
});
