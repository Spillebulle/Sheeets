import { expect, it, vi } from "vitest";
import { NOTHING, groups, kitOf, leaveOut, left, lineOf, madeSaid, make, mayChoose, missedOf, open, others, placeOf, statesOf, summary, tick, ticked, whyNot, type Choice, type Made, type Row } from "./some";

const row = (key: string, name: string, more: Partial<Row> = {}): Row => ({ key, name, sure: true, known: true, where: "", under: "", staff: 1, kit: false,
  bars: [[0, 3]], from: "1", to: "4", notes: 12, missed: [], ...more });
const snare = row("is:snare", "Snare drum"), bass = row("is:bass", "Bass drum"), triangle = row("is:triangle", "Triangle");
const third = row("at:1:1:5:normal", "Snare drum", { sure: false, where: "third space", under: "S.D. + B.D.", bars: [[11, 20], [30, 87]], from: "12", to: "88", notes: 135 });
const space = row("at:1:1:1:normal", "Bass drum", { sure: false, where: "lowest space", bars: [[11, 11]], from: "12", to: "12", notes: 1 });
const all = [snare, bass, triangle, third, space];
const states = (rows: Row[], c: Choice) => [...statesOf(rows, c).values()];
const stateOf = (r: Row, c: Choice) => statesOf([...all.filter((one) => one.key !== r.key), r], c).get(r.key);

it("leaves out what the page names once something is chosen, and decides no guess by itself", () => {
  expect(states(all, NOTHING)).toEqual(["", "", "", "", ""]);
  const c = tick([snare], NOTHING);
  expect(states(all, c)).toEqual(["play", "out", "out", "open", "open"]);
  expect(summary(all, c)).toBe("1 chosen, 2 left out. 2 not decided: they stay in, each with a doubt.");
});

it("four rows take two presses: what is played, and the others left out", () => {
  const four = [triangle, bass, third, space];
  let c = tick([triangle], NOTHING);
  c = leaveOut(others(four, c), c);
  expect(states(four, c)).toEqual(["play", "out", "out", "out"]);
  expect([summary(four, c), whyNot(four, c)]).toEqual(["1 chosen, 3 left out.", ""]);
});

it("never sweeps out what may be the very instrument that was ticked", () => {
  let c = tick([snare], NOTHING);
  expect(others(all, c)).toEqual([space]);
  c = leaveOut(others(all, c), c);
  expect(states(all, c)).toEqual(["play", "out", "out", "open", "out"]);
  // and a named one is not left out by itself where the same was ticked as a guess
  expect(states(all, tick([third], NOTHING))).toEqual(["open", "out", "out", "play", "open"]);
});

it("takes a tick and a leaving out back", () => {
  let c: Choice = leaveOut([third], tick([snare], NOTHING));
  expect(stateOf(third, c)).toBe("out");
  c = leaveOut([third], c);
  expect(stateOf(third, c)).toBe("open");
  c = tick([third], leaveOut([third], c));
  expect([stateOf(third, c), ticked([snare, third], c), ticked([third, space], c)]).toEqual(["play", "all", "some"]);
  c = tick([snare, third], c);
  expect([c.play.size, c.out.size]).toEqual([0, 0]);
});

it("says why nothing can be made yet", () => {
  expect(whyNot(all, NOTHING)).toBe("Tick what you play first.");
  expect(whyNot([snare, third], tick([snare], NOTHING))).toContain("Nothing is left out yet");
});

it("puts the places with one guess under one name, apart from the same name said by the page", () => {
  const again = { ...third, key: "at:4:1:5:normal" }, slash = row("at:2:1:4:slash", "Middle line, slashes", { sure: false, known: false });
  expect(groups([...all, again, slash]).map((g) => [g.name, g.sure, g.rows.length])).toEqual([
    ["Snare drum", true, 1], ["Snare drum", false, 2], ["Bass drum", true, 1], ["Bass drum", false, 1], ["Triangle", true, 1], ["Middle line, slashes", false, 1]]);
});

it("offers a whole drum kit at once where there are three of its pieces", () => {
  const kit = ["Snare drum", "Bass drum", "Hi-hat"].map((name, k) => row(`at:0:1:${k}:normal`, name, { sure: false, kit: true }));
  expect(kitOf(groups([...kit, triangle])).length).toBe(3);
  expect(kitOf(groups([...kit.slice(1), triangle]))).toEqual([]);
});

it("says where a row is, and a change that may have been missed", () => {
  expect([lineOf([third]), lineOf([space]), lineOf([space, snare, third])]).toEqual(["bars 12 to 88 · 135 notes", "bar 12 · 1 note", "bars 1 to 88 · 148 notes"]);
  expect([placeOf(third), placeOf(space), placeOf(snare)]).toEqual(["third space, under “S.D. + B.D.”", "lowest space", ""]);
  const said = { ...third, missed: [{ bar: "34", text: "Temple B." }] };
  expect(missedOf([said])).toBe("“Temple B.” at bar 34 may name another instrument.");
  expect(missedOf([said, { ...space, missed: [{ bar: "34", text: "Temple B." }, { bar: "60", text: "Tpl." }] }])).toContain("and so may 1 more word");
  expect(missedOf([{ ...third, odd: 406 }, space])).toContain("406 notes may have another notehead on the original");
});

it("sends every row that is not played as left out or not decided, and the version it was chosen in", async () => {
  const post = vi.fn(async (_path: string, _body: unknown) => ({} as never));
  await make({ post }, "p1", { version: "v1", part: "P1", name: "", title: "", bars: 88, rows: all }, tick([snare], NOTHING), "new-one");
  expect(post.mock.calls[0]).toEqual(["/api/pieces/p1/split", { part: "P1", id: "new-one", version: "v1", leave: ["is:bass", "is:triangle"], undecided: [third.key, space.key] }]);
  expect(left(all, tick([snare], NOTHING)).length).toBe(2);
});

it("says what was made", () => {
  const made: Made = { piece: "x", name: "Snare drum", kept: 264, left: 138, rests: 34, markings: 5, at_rests: 2, asked: 3 };
  expect(madeSaid(made)).toEqual(["264 notes are in it and 138 are left out. Together that is every note of this part.", "34 bars are rests now.",
    "Your markings came along, 2 of them at bars that are rests now.", "3 things to look at are among its doubts."]);
  expect(madeSaid({ ...made, rests: 0, markings: 0, at_rests: 0, asked: 1 })).toEqual([expect.any(String), "1 thing to look at is among its doubts."]);
});

it("is offered for what may hold several instruments, not for a clarinet", () => {
  expect([{}, { part: "Percussion 2" }, { instrument: "Snare Drum, Triangle" }, { part: "Drums" }, { part: "Flute & Piccolo" }].map(mayChoose)).toEqual([true, true, true, true, true]);
  expect([{ part: "Clarinet in Bb" }, { instrument: "Trumpet" }].map(mayChoose)).toEqual([false, false]);
});
