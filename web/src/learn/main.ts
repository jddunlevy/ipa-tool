// Learner shell. Separate from the research console on purpose: a learner
// never sees an F-ratio or a flagged token, so this imports api, audio and
// style but nothing from src/tabs/.
//
// One screen at a time, each returning a teardown, matching the console's
// convention - the microphone must be released when a screen goes away.

import "../style.css";
import { api, type CalibrationState } from "../api";
import { renderCalibrate } from "./calibrate";
import { speakerName } from "./speaker";

export interface LearnContext {
  speaker: string;
  state: CalibrationState;
  setStatus(text: string, kind?: "" | "ok" | "bad"): void;
  /** Re-read the server's calibration state and re-route. */
  refresh(): Promise<void>;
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
  teardown = renderReady(main, ctx);
}

function makeContext(speaker: string, state: CalibrationState): LearnContext {
  return { speaker, state, setStatus, refresh: route };
}

/** Placeholder until Phase 3b builds the instrument. Deliberately says so
 *  rather than pretending to be a tuner that does nothing. */
const renderReady: Screen = (host, ctx) => {
  const t = ctx.state.targets ?? {};
  host.innerHTML = `
    <div class="page">
      <header><h1>ready</h1>
        <p>${ctx.speaker} is calibrated against the <strong>${ctx.state.row}</strong>
           reference row. The tuner itself lands in the next phase; until then this
           screen shows the box it will place targets in.</p>
      </header>
      <div class="card">
        <h2>your vowel space</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>corner</th><th>F1</th><th>F2</th></tr></thead>
            <tbody>${Object.entries(ctx.state.measured ?? {}).map(([v, pair]) =>
              `<tr><td>/${v}/</td><td>${pair[0].toFixed(0)}</td>
               <td>${pair[1].toFixed(0)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>
      <div class="card" style="margin-top:14px">
        <h2>targets in that space</h2>
        <div class="table-wrap">
          <table>
            <thead><tr><th>vowel</th><th>height</th><th>frontness</th></tr></thead>
            <tbody>${Object.entries(t).map(([v, p]) =>
              `<tr><td>/${v}/</td><td>${p.height.toFixed(3)}</td>
               <td>${p.frontness.toFixed(3)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
        <div class="note">0 is as close or as back as you get; 1 is as open as
          your /a/ or as front as your /i/.</div>
      </div>
      <div class="toolbar" style="margin-top:14px">
        <button class="btn" id="recal">recalibrate</button>
      </div>
    </div>`;
  host.querySelector<HTMLButtonElement>("#recal")!
      .addEventListener("click", () => { forceCalibrate = true; void ctx.refresh(); });
  return () => {};
};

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
