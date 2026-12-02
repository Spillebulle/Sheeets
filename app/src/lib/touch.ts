// Whether this is a device held or stood in front of one, with fingers on it.
//
// `(pointer: coarse)` alone does not say: Android answers for whatever it
// counts as the main way of pointing, and a tablet with a pen or a keyboard
// cover, or an emulator, can say it is a mouse. The editor then kept a
// computer's two columns on a tablet. So `html.tablet` is set here, and the
// styles ask for that.
export const tablet: boolean = typeof navigator !== "undefined"
  && (/Android|iPad|iPhone/.test(navigator.userAgent) || !!globalThis.matchMedia?.("(pointer: coarse)").matches);

if (typeof document !== "undefined") document.documentElement.classList.toggle("tablet", tablet);
