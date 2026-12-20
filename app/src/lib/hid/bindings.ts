// A keyboard's own buttons (the HID tier of `controllers.ts`) with what was
// learnt laid over them.  Apart from `controllers.ts` so that what the editor
// loads at start (it reads knobs' roles) does not bring the M32's driver.
import type { Input, Learnt, Role } from "../controllers";
import { M32_CONTROLS, type HidControl } from "./driver";

/** The buttons' controls with what was learnt laid over them: a learnt
 *  input does its role and nothing else does it. */
export function hidControls(base: readonly HidControl[], learnt: Learnt): HidControl[] {
  const taken = new Set(Object.values(learnt).filter(Boolean));
  const out: HidControl[] = base.map((c) => c.in in learnt ? { ...c, role: learnt[c.in] as HidControl["role"] }
    : c.role && taken.has(c.role) ? { ...c, role: null } : c);
  for (const [input, role] of Object.entries(learnt)) if (!out.some((c) => c.in === input)) out.push({ id: input, label: hidLabel(input), in: input, role: role as HidControl["role"] });
  return out;
}

/** Learn: a button (its input, "hid scale") now does `role`, and nothing else does it. */
export function learnHid(learnt: Learnt, input: Input, role: Role, base: readonly HidControl[]): Learnt {
  const out: Learnt = {};
  for (const [k, v] of Object.entries(learnt)) if (v !== role) out[k] = v;
  for (const c of base) if (c.role === role && c.in !== input && !(c.in in out)) out[c.in] = null;
  out[input] = role;
  return out;
}

/** A button's input in words: "hid shift+undo" is "Shift + Undo". */
export function hidLabel(input: Input): string {
  const own = M32_CONTROLS.find((c) => c.in === input);
  if (own) return own.label;
  const name = (b: string) => M32_CONTROLS.find((c) => c.in === `hid ${b}`)?.label ?? (b.charAt(0).toUpperCase() + b.slice(1));
  const plain = input.replace(/^hid /, "");
  return plain.startsWith("shift+") ? `Shift + ${name(plain.slice(6))}` : name(plain);
}
