// The remembered speaker name, and nothing else.
//
// A learner is one person on their own machine, so retyping a name before
// every session is friction with no purpose. Browser-local by design: this is
// a convenience, not research data - speakers.json is where a speaker actually
// exists, and this only remembers which of them is sitting here.
//
// Its own module so the shell and the calibration screen can both reach it
// without importing each other's values, which would be a real runtime cycle.

const KEY = "ipa-coach.speaker";

export function speakerName(): string {
  try {
    return localStorage.getItem(KEY) ?? "";
  } catch {
    return "";   // a private window throws rather than returning null
  }
}

export function rememberSpeaker(name: string): void {
  try {
    localStorage.setItem(KEY, name);
  } catch { /* not worth failing a calibration over */ }
}
