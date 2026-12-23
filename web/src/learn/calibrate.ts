// Calibration: the learner says /i/, /a/, /u/ once each, and those three
// points fix the extremes of their personal vowel space.
//
// /a/ is not one of the nine vowels this tool coaches, but it is on the charts
// and nearest() can name it. It is collected here because the normalisation has
// no open anchor without it: F1's range needs a bottom, and /a/ is the only open
// vowel. A calibration missing it is refused server-side.
//
// Every number on this screen comes from Praat via /api/formants, and whether
// the three form a usable space is decided by set_calibration server-side. The
// screen asks and displays; it does not judge.

import { api, type SpeakerSettings } from "../api";
import { Recorder } from "../audio";
import type { Screen } from "./main";
import { rememberSpeaker } from "./speaker";

const CORNERS = [
  { ipa: "i", word: "si", hint: "like “see” — tongue high and forward" },
  { ipa: "a", word: "patte", hint: "open wide, jaw down" },
  { ipa: "u", word: "sou", hint: "like “Sue” — tongue back, lips rounded" },
] as const;

const SECONDS = 3;

export const renderCalibrate: Screen = (host, ctx) => {
  host.innerHTML = `
    <div class="page">
      <header>
        <h1>calibrate</h1>
        <p>Say three vowels once each. They fix the corners of your own vowel
           space, which is what lets a published French target be placed inside
           it — a deep voice and a high voice produce the same vowel at very
           different frequencies.</p>
      </header>

      <div class="card">
        <h2>who is speaking</h2>
        <div class="toolbar">
          <label class="field">name
            <input type="text" id="speaker" list="known" placeholder="your name"
                   style="width:170px" />
            <datalist id="known"></datalist>
          </label>
          <label class="field">ceiling hz
            <select id="ceil">
              <option value="5500">5500 higher voice</option>
              <option value="5000">5000 low voice</option>
            </select>
          </label>
        </div>
        <div class="note" id="ceilnote">The ceiling belongs to your voice, not to
          this run: set too high, Praat fits a formant that is not there and
          reports your F2 as F3.</div>
      </div>

      <div class="card" style="margin-top:14px">
        <h2>the three corners</h2>
        <div class="corners" id="corners">
          ${CORNERS.map((c) => `
            <div class="corner" data-corner="${c.ipa}" data-done="false">
              <div class="glyph">/${c.ipa}/</div>
              <div class="word">as in “${c.word}”</div>
              <div class="note">${c.hint}</div>
              <div class="toolbar" style="margin-top:10px">
                <button class="btn" data-rec="${c.ipa}">record ${SECONDS}s</button>
              </div>
              <div data-out="${c.ipa}" class="note"></div>
            </div>`).join("")}
        </div>
        <div class="toolbar" style="margin-top:14px">
          <button class="btn primary" id="store" disabled>save calibration</button>
          <span class="note" id="storenote">Record all three, then save.</span>
        </div>
      </div>
    </div>`;

  const $ = <T extends HTMLElement>(sel: string) => host.querySelector<T>(sel)!;
  const mic = new Recorder();
  const measured: Record<string, [number, number]> = {};
  let settings: SpeakerSettings | null = null;

  const speakerInput = $<HTMLInputElement>("#speaker");
  const ceil = $<HTMLSelectElement>("#ceil");
  if (ctx.speaker) speakerInput.value = ctx.speaker;

  function applySpeaker() {
    const name = speakerInput.value.trim();
    const entry = name ? settings?.speakers[name] : undefined;
    const hz = entry?.maxFormant ?? settings?.default ?? 5500;
    ceil.value = String(hz);
    $("#ceilnote").textContent = entry?.saved
      ? `${name}: ${hz} Hz saved — every analysis of your voice uses this.`
      : "The ceiling belongs to your voice, not to this run: set too high, Praat "
        + "fits a formant that is not there and reports your F2 as F3.";
    refreshStore();
  }

  function refreshStore() {
    const have = CORNERS.every((c) => c.ipa in measured);
    const named = speakerInput.value.trim().length > 0;
    $<HTMLButtonElement>("#store").disabled = !(have && named);
    $("#storenote").textContent = !named ? "Type your name first."
      : have ? "All three recorded."
      : `${Object.keys(measured).length} of ${CORNERS.length} recorded.`;
  }

  async function record(ipa: string) {
    const btn = $<HTMLButtonElement>(`[data-rec="${ipa}"]`);
    const out = $(`[data-out="${ipa}"]`);
    btn.disabled = true;
    try {
      if (!mic.isOpen) await mic.open();
      for (let n = SECONDS; n > 0; n--) {
        btn.textContent = `hold /${ipa}/ · ${n}`;
        if (n === SECONDS) mic.start();
        await new Promise((r) => setTimeout(r, 1000));
      }
      const cap = mic.stop();
      btn.textContent = "measuring";
      const res = await api.formants(cap.wav, speakerInput.value.trim(),
                                     Number(ceil.value));
      if (!res.ok || res.F1 == null || res.F2 == null) {
        delete measured[ipa];
        out.className = "note warn";
        out.textContent = res.message ?? "no formants found";
      } else {
        measured[ipa] = [res.F1, res.F2];
        out.className = "note";
        out.textContent = `F1 ${res.F1.toFixed(0)} · F2 ${res.F2.toFixed(0)} Hz`;
      }
      $(`[data-corner="${ipa}"]`).dataset["done"] = String(ipa in measured);
    } catch (err) {
      out.className = "note warn";
      out.textContent = (err as Error).message;
    } finally {
      btn.disabled = false;
      btn.textContent = `record ${SECONDS}s`;
      refreshStore();
    }
  }

  async function store() {
    const name = speakerInput.value.trim();
    const btn = $<HTMLButtonElement>("#store");
    btn.disabled = true;
    try {
      // Save the ceiling first: it is what every later analysis of this voice
      // will be measured at, and a calibration stored under a different
      // ceiling than the tuner uses would be comparing two different things.
      await api.setSpeaker(name, Number(ceil.value));
      const saved = await api.setCalibration(name, measured);
      rememberSpeaker(name);
      ctx.setStatus(`${name} · ${saved.row}`, "ok");
      await ctx.refresh();
    } catch (err) {
      // The server's own words: set_calibration owns what a usable vowel space
      // is, and paraphrasing its refusal here would be a second opinion.
      $("#storenote").className = "note warn";
      $("#storenote").textContent = (err as Error).message;
      btn.disabled = false;
    }
  }

  for (const c of CORNERS) {
    $(`[data-rec="${c.ipa}"]`).addEventListener("click", () => void record(c.ipa));
  }
  speakerInput.addEventListener("input", applySpeaker);
  $("#store").addEventListener("click", () => void store());

  void api.speakers().then((s) => {
    settings = s;
    $("#known").innerHTML = Object.keys(s.speakers)
      .map((n) => `<option value="${n}"></option>`).join("");
    applySpeaker();
  }).catch(() => { /* a missing settings file is not an error */ });

  refreshStore();
  return () => { void mic.close(); };
};
