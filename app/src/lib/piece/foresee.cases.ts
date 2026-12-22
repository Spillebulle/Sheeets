// The cases `tools/foresee_fixture.py` wrote, with the fields it writes once put back.
import type { Bar, Op } from "../editor";
import fixture from "./foresee.fixture.json";

export type Case = { bar: Bar; op: Op; after: Bar; select: string[]; voices: Record<string, string>; beside: [Bar | null, Bar | null];
  row?: number; others?: Bar[]; line?: [boolean, boolean]; was?: string; now?: string };

export function cases(): Case[] {
  const { usual, cases } = fixture as unknown as { usual: object; cases: Case[] };
  const whole = <T extends Bar | null>(b: T): T => (b ? { ...b, events: b.events.map((e) => ({ ...usual, ...e })) } : b);
  return cases.map((c) => ({ ...c, bar: whole(c.bar), after: whole(c.after), beside: [whole(c.beside[0]), whole(c.beside[1])], others: c.others?.map(whole) }));
}
/** Ties over a barline: `next` is the bar after once tied, `wasNext` and `nowNext` its drawing before and after
 *  (`wasHalf`, `nowHalf`: where it begins a line, the ends of ties that hang from the line itself). */
export type Over = Case & { next: Bar; wasNext: string; nowNext: string; wasHalf: string; nowHalf: string };
export function overs(): Over[] {
  const { usual, over } = fixture as unknown as { usual: object; over: Over[] };
  const whole = <T extends Bar | null>(b: T): T => (b ? { ...b, events: b.events.map((e) => ({ ...usual, ...e })) } : b);
  return over.map((c) => ({ ...c, bar: whole(c.bar), after: whole(c.after), next: whole(c.next), beside: [whole(c.beside[0]), whole(c.beside[1])], others: c.others?.map(whole) }));
}
/** Presses the Python code refuses, with what it says. */
export function refusals(): { bar: Bar; op: Op; said: string }[] {
  const { usual, refused } = fixture as unknown as { usual: object; refused: { bar: Bar; op: Op; said: string }[] };
  return refused.map((c) => ({ ...c, bar: { ...c.bar, events: c.bar.events.map((e) => ({ ...usual, ...e })) } }));
}
export const voiceOf = (c: Case) => (staff: number, layer: number) => c.voices[`${staff} ${layer}`] ?? null;
export const besideOf = (c: Case) => (by: -1 | 1) => c.beside[by < 0 ? 0 : 1];
export const said = (c: Case) => `${JSON.stringify(c.op)} on ${c.bar.events.map((e) => `${e.onset}:${e.spelled}:${e.type}${".".repeat(e.dots)}`).join(" ")}`;
