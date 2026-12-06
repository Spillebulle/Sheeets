// Where the bars are on the original (`/api/versions/<id>/bars`), with the
// version they are of.  Check asks for them again whenever the entry is on
// another version, whatever Checking's own version is: after a choice that
// puts a bar in or takes one out, Checking can be on the new version before
// the host's effect runs, and boxes keyed to it stayed the old version's
// (Task 14 review I6), so taps on the original chose the wrong bars.
import type { ScanBoxes } from "../feedback";

export class BarBoxes {
  boxes = $state.raw<ScanBoxes>({});
  /** The version `boxes` are of; "" before any came. */
  of = $state("");
  private asked = "";

  constructor(private get: (versionId: string) => Promise<ScanBoxes>) {}

  /** The boxes of `versionId`, fetched unless they are held or on their way.
   *  An answer for a version no longer wanted is dropped; a failure is asked
   *  again the next time. */
  async want(versionId: string): Promise<void> {
    if (!versionId || versionId === this.of || versionId === this.asked) return;
    this.asked = versionId;
    try {
      const got = await this.get(versionId);
      if (this.asked === versionId) { this.boxes = got; this.of = versionId; this.asked = ""; }
    } catch {
      if (this.asked === versionId) this.asked = "";
    }
  }
}
