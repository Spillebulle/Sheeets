// @vitest-environment jsdom
// Playing live from two places (the Instruments tab, Play's keys): one has the
// keyboard at a time, and Play's sound follows the part unless one is picked.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LivePlay, PLAYING } from "./liveplay.svelte";
import { midi, type Message } from "./midi";
import { followedBar } from "./piece/playalong";

const hub = midi as unknown as { hearers: Set<unknown>; heard: (m: Message) => void };
const on = (a: number): Message => ({ kind: "on", channel: 1, a, b: 90, data: [0x90, a, 90], port: "", time: 0 });

let stops: (() => void)[] = [];
beforeEach(() => localStorage.clear());
afterEach(() => { stops.forEach((s) => s()); stops = []; });

describe("one place plays the keyboard", () => {
  it("is the last opened: the other hears nothing, and has it again when that closes", () => {
    const tab = new LivePlay({ where: "tab" }), keys = new LivePlay({ where: "play" });
    const tabPress = vi.spyOn(tab, "press").mockImplementation(() => {}), keysPress = vi.spyOn(keys, "press").mockImplementation(() => {});
    const offTab = tab.attach();
    stops.push(offTab);
    const offKeys = keys.attach();
    expect([tab.owning, keys.owning, PLAYING.current]).toEqual([false, true, keys]);
    expect(hub.hearers.size).toBe(1);                 // never two listening to the keys
    hub.heard(on(60));
    expect([tabPress.mock.calls.length, keysPress.mock.calls.length]).toEqual([0, 1]);
    offKeys();
    expect([tab.owning, keys.owning, hub.hearers.size]).toEqual([true, false, 1]);
    hub.heard(on(62));
    expect([tabPress.mock.calls.length, keysPress.mock.calls.length]).toEqual([1, 1]);
    offTab();
    expect([PLAYING.current, hub.hearers.size]).toEqual([null, 0]);
  });
});

describe("Play's sound", () => {
  it("follows the part, a sound picked wins until the part is followed again, and the tab's choice is kept", () => {
    const keys = new LivePlay({ where: "play" }), tabWas = keys.set.instrument;
    keys.follow = "glockenspiel";
    expect(keys.key).toBe("glockenspiel");
    keys.follow = "xylophone";                        // "To Xylo."
    expect(keys.key).toBe("xylophone");
    void keys.choose("marimba");
    keys.follow = "glockenspiel";
    expect(keys.key).toBe("marimba");
    keys.followPart();
    expect(keys.key).toBe("glockenspiel");
    expect(keys.set.instrument).toBe(tabWas);
  });
  it("on the tab is the one chosen there", () => {
    const tab = new LivePlay({ where: "tab" });
    tab.follow = "xylophone";
    expect(tab.key).toBe(tab.set.instrument);
  });
});

describe("the bar the keys follow", () => {
  it("in free play is the first in view, wherever playback was", () => {
    expect(followedBar({ playback: false, playing: 40, stopped: 30, inView: [12, 20] })).toBe(12);
  });
  it("with playback is the bar playing, else where it stopped or was tapped, else the first in view", () => {
    expect(followedBar({ playback: true, playing: 40, stopped: 30, inView: [12, 20] })).toBe(40);
    expect(followedBar({ playback: true, playing: null, stopped: 30, inView: [12, 20] })).toBe(30);
    expect(followedBar({ playback: true, playing: null, stopped: null, inView: [12, 20] })).toBe(12);
  });
});
