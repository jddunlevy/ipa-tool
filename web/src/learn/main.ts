// Learner shell. Separate from the research console on purpose: a learner
// never sees an F-ratio or a flagged token, so this imports api, audio and
// style but nothing from src/tabs/.
//
// One screen at a time, each returning a teardown, matching the console's
// convention - the microphone must be released when a screen goes away.

import "../style.css";
import { api, type CalibrationState } from "../api";
import { renderCalibrate } from "./calibrate";
import { renderTuner } from "./tuner";
import { speakerName } from "./speaker";

export interface LearnContext {
  speaker: string;
  state: CalibrationState;
  setStatus(text: string, kind?: "" | "ok" | "bad"): void;
  /** Re-read the server's calibration state and re-route. */
  refresh(): Promise<void>;
  /** Send this speaker back to the calibration screen. */
  recalibrate(): void;
}
export type Screen = (host: HTMLElement, ctx: LearnContext) => () => void;

const main = document.querySelector<HTMLElement>("#main")!;
const statusEl = document.querySelector<HTMLElement>("#status")!;

let teardown: () => void = () => {};
// Set when the learner asks to recalibrate: without it, route() would see a
// calibrated speaker and send them straight back to the ready screen.
let forceCalibrate = false;

function setStatus(text: string, kind: "" | "ok" | "bad" = "") {
  statusEl.className = `status ${kind}`;
  statusEl.innerHTML = `<span class="dot"></span><span>${text}</span>`;
}

async function route(): Promise<void> {
  teardown();
  teardown = () => {};

  const speaker = speakerName();
  if (!speaker) {
    // No speaker yet, so no state to fetch. The calibration screen asks.
    const ctx = makeContext("", { speaker: "", calibrated: false,
                                  maxFormant: 0, vowels: ["i", "a", "u"] });
    teardown = renderCalibrate(main, ctx);
    setStatus("who is speaking?", "");
    return;
  }

  const state = await api.calibration(speaker);
  const ctx = makeContext(speaker, state);
  if (!state.calibrated || forceCalibrate) {
    // The instrument refuses to open rather than placing targets in a box it
    // does not have - the spec's failure mode, enforced here as well as on
    // the socket, so a learner gets a screen instead of a closed connection.
    setStatus(state.calibrated ? `${speaker} · recalibrating`
                               : `${speaker} · not calibrated`,
              state.calibrated ? "" : "bad");
    forceCalibrate = false;
    teardown = renderCalibrate(main, ctx);
    return;
  }

  setStatus(`${speaker} · ${state.row} · ${state.maxFormant} Hz`, "ok");
  teardown = renderTuner(main, ctx);
}

function makeContext(speaker: string, state: CalibrationState): LearnContext {
  return {
    speaker, state, setStatus, refresh: route,
    recalibrate: () => { forceCalibrate = true; void route(); },
  };
}

async function boot() {
  try {
    await route();
  } catch (err) {
    setStatus("server unreachable", "bad");
    main.innerHTML = `<div class="page"><div class="card"><h1>cannot reach the server</h1>
      <p>Start it with:</p>
      <pre style="background:var(--surface-2);padding:9px;border:1px solid var(--rule)">python research/server/app.py</pre>
      <p style="color:var(--faint)">${(err as Error).message}</p></div></div>`;
  }
}

void boot();
