// What a person said, on its way to the server.
//
// The screen shows a mark or an answer at once and this sends it behind it,
// one at a time and in the order they were made.  Waiting for the server
// after every tap was what made proofreading slow: half a second on a quiet
// server, ten where it was reading a piece.
//
// When everything is sent `settled` is called, with the first refusal or "",
// so that the screen can fetch what the server now has.  It is called only
// then: an answer to the first mark that arrived after the third was made
// would take the last two off the screen again.

let unsent = 0;

export class Outbox {
  waiting = 0;
  private last: Promise<void> = Promise.resolve();
  private failed = "";

  constructor(private settled: (failed: string) => void) {}

  send(work: () => Promise<unknown>): void {
    this.waiting++; unsent++;
    this.last = this.last.then(work).then(() => {}, (e) => { this.failed ||= (e as Error).message || "That could not be saved."; })
      .then(() => {
        this.waiting--; unsent--;
        if (this.waiting) return;
        const failed = this.failed;
        this.failed = "";
        this.settled(failed);
      });
  }

  /** When all that is waiting has been sent, or refused. */
  async idle(): Promise<void> { while (this.waiting) await this.last; }
}

/** Ask before the window closes on something not sent yet. */
export function guardUnsent(target: Window): void {
  target.addEventListener("beforeunload", (event) => { if (unsent) event.preventDefault(); });
}

// A remark made here has a name of ours until the server has given it one,
// and can be taken back before that.
const named = new Map<string, string>();
let count = 0;

export const newId = (): string => `new-${++count}`;
export function isNamed(id: string, real: string): void { named.set(id, real); }
export const realId = (id: string): string => named.get(id) ?? id;
