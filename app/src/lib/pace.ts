// How fast a list is being scrolled: whether it is a flick, in which what
// passes is not worth making (2026-12-22).

const FAST = 2;           // px a ms: 45 a frame of the tablet in battery saver.  A flick begins at 13
const GONE = 80;          // ms without a scroll event: it has stopped

export class Pace {
  private top = 0;
  private when = -Infinity;
  private speed = 0;

  /** Told at every scroll event. */
  at(top: number, now = performance.now()): void {
    const gone = now - this.when;
    // (the first event after a rest says where it is, not how fast; two in one moment say nothing new)
    if (gone >= GONE) this.speed = 0; else if (gone > 0) this.speed = Math.abs(top - this.top) / gone; else return;
    this.top = top;
    this.when = now;
  }

  /** Scrolled a moment ago: a finger that is down is dragging, not pressing. */
  moving(now = performance.now()): boolean { return now - this.when < 500; }

  fast(now = performance.now()): boolean { return now - this.when < GONE && this.speed > FAST; }
}
