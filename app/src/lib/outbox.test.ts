import { describe, expect, it, vi } from "vitest";
import { Outbox, isNamed, newId, realId } from "./outbox";

const later = () => { let done!: (v?: unknown) => void; const p = new Promise((a) => { done = a; }); return { p, done }; };

describe("what was said, on its way to the server", () => {
  it("goes one at a time, in the order it was said", async () => {
    const settled = vi.fn(), box = new Outbox(settled), first = later(), order: string[] = [];
    box.send(() => { order.push("a"); return first.p; });
    box.send(async () => { order.push("b"); });
    await Promise.resolve(); await Promise.resolve();
    expect(order).toEqual(["a"]);
    expect(box.waiting).toBe(2);
    first.done();
    await box.idle();
    expect(order).toEqual(["a", "b"]);
    expect(settled.mock.calls).toEqual([[""]]);        // once, when all of it was there
  });

  it("goes on after a refusal and says the first one", async () => {
    const settled = vi.fn(), box = new Outbox(settled), sent = vi.fn(async () => {});
    box.send(async () => { throw new Error("There is no such bar."); });
    box.send(async () => { throw new Error("Another."); });
    box.send(sent);
    await box.idle();
    expect(sent).toHaveBeenCalled();
    expect(settled.mock.calls).toEqual([["There is no such bar."]]);
    box.send(sent);
    await box.idle();
    expect(settled).toHaveBeenLastCalledWith("");
  });

  it("takes back a remark by the name the server gave it meanwhile", () => {
    const id = newId();
    expect(realId(id)).toBe(id);
    isNamed(id, "Xk2");
    expect(realId(id)).toBe("Xk2");
    expect(newId()).not.toBe(id);
  });
});
