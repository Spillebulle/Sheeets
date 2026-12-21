// Who plays the keyboard now.  The Instruments tab and Play's keys panel each
// play live from the same MIDI keyboard and M32 (`liveplay.svelte.ts`); while
// both are there (Play kept under another screen, a panel opened over it) only
// the last to claim it hears the keys, turns the knobs and writes the screen,
// and when it lets go the one before has it again.  Pure.

export class Owner<T> {
  private held: T[] = [];
  private told = new Map<T, (on: boolean) => void>();

  /** `who` has it from now until the returned function is called; `told`
   *  hears each time it gains or loses it. */
  claim(who: T, told?: (on: boolean) => void): () => void {
    const was = this.current;
    this.held = [...this.held.filter((w) => w !== who), who];
    if (told) this.told.set(who, told);
    if (was !== who) { if (was !== null) this.told.get(was)?.(false); this.told.get(who)?.(true); }
    return () => this.release(who);
  }

  release(who: T) {
    if (!this.held.includes(who)) return;
    const was = this.current;
    this.held = this.held.filter((w) => w !== who);
    if (was === who) { this.told.get(who)?.(false); const now = this.current; if (now !== null) this.told.get(now)?.(true); }
    this.told.delete(who);
  }

  get current(): T | null { return this.held[this.held.length - 1] ?? null; }
  holds(who: T): boolean { return this.current === who; }
  /** How many are waiting for it, the one that has it included. */
  get count(): number { return this.held.length; }
}
