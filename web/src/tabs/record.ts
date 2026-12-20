// Tab 2 - Record. Browser-side record_minimal_pairs.py: prompt, count in,
// capture synced video + audio + per-frame landmarks, post it labelled.

import { api, type Config, type VowelSpec } from "../api";
import { Recorder } from "../audio";
import { drawLips, initLandmarker, sampleFrame, startCamera, stopStream } from "../face";
import type { FrameSample } from "../face";
import { SET_COLOUR } from "../charts";

interface PlanItem extends VowelSpec { set: string; take: number }

export function renderRecord(host: HTMLElement, cfg: Config, onSaved: () => void): () => void {
  const setNames = Object.keys(cfg.sets);
  host.innerHTML = `
    <div class="page">
      <header>
        <h1>record</h1>
        <p>Each take is <strong>${cfg.takeSeconds}s</strong> of synced video and audio, saved with its label
           into <code>research/recordings/</code> — the same place the CLI recorder writes, so the
           notebook keeps working.</p>
      </header>

      <div class="card" id="setup">
        <div class="row" style="align-items:flex-end">
          <label class="field" style="flex:1 1 180px">speaker label
            <input type="text" id="speaker" placeholder="e.g. jaxon-natural" />
          </label>
          <label class="field">takes per vowel
            <input type="number" id="takes" value="3" min="1" max="10" style="width:84px" />
          </label>
          <label class="field">sets
            <span id="sets" style="display:flex;gap:10px;flex-wrap:wrap;padding-top:5px">
              ${setNames.map((s) => `
                <label style="display:flex;gap:5px;align-items:center;font-size:12.5px;color:var(--ink)">
                  <input type="checkbox" value="${s}" checked />
                  <span style="font-family:var(--mono)">${cfg.sets[s]!.map((v) => v.ipa).join(" ")}</span>
                  <span style="color:var(--faint)">${s}</span>
                </label>`).join("")}
            </span>
          </label>
          <button class="btn primary" id="begin">begin session</button>
        </div>
        <div class="note" style="margin-top:12px">
          Record one pass <em>deliberately exaggerated</em> and one <em>natural</em>, under different speaker
          labels. If a vowel pair overlaps in both, the features are blind; if it separates only in the
          exaggerated pass, the features work and the finding is about your pronunciation.
        </div>
      </div>

      <div id="session" hidden>
        <div class="row">
          <div class="grow" style="flex-basis:520px">
            <div class="stage" id="stage">
              <video id="vid" playsinline muted></video>
              <canvas id="overlay"></canvas>
              <div class="prompt" id="prompt"></div>
              <div class="countdown" id="count" hidden></div>
              <div class="rec-dot" id="dot" hidden></div>
            </div>
            <div class="toolbar" style="margin-top:12px">
              <button class="btn primary" id="go">record &nbsp;space</button>
              <button class="btn" id="skip">skip</button>
              <button class="btn danger" id="redo" disabled>redo last</button>
              <button class="btn" id="end" style="margin-left:auto">end session</button>
            </div>
            <div id="progress" style="font-size:12px;color:var(--faint)"></div>
          </div>
          <div class="grow">
            <div class="card">
              <h2 style="margin-top:0">saved takes</h2>
              <div class="table-wrap" style="max-height:420px;overflow-y:auto">
                <table><thead><tr>
                  <th>vowel</th><th>word</th><th>take</th><th>pucker</th><th>w/h</th><th>F2</th><th>peak</th>
                </tr></thead><tbody id="saved"></tbody></table>
              </div>
              <div class="empty" id="savedEmpty">nothing recorded yet</div>
            </div>
          </div>
        </div>
      </div>
    </div>`;

  const $ = <T extends HTMLElement>(id: string) => host.querySelector<T>(`#${id}`)!;
  const video = $<HTMLVideoElement>("vid");
  const canvas = $<HTMLCanvasElement>("overlay");

  let stream: MediaStream | null = null;
  let mic: Recorder | null = null;
  let raf = 0, running = false, busy = false;
  let plan: PlanItem[] = [];
  let at = 0;
  let session = "";
  let speaker = "";
  let collecting: FrameSample[] | null = null;
  let frameTimes: number[] = [];
  let lastSaved: string | null = null;
  const saved: { name: string; row: string }[] = [];

  function promptView() {
    const item = plan[at];
    if (!item) {
      $("prompt").innerHTML = `<div class="word">done</div>
        <div class="hint">${saved.length} takes saved — open the features tab next</div>`;
      $("progress").textContent = `${saved.length} saved`;
      $<HTMLButtonElement>("go").disabled = true;
      $<HTMLButtonElement>("skip").disabled = true;
      return;
    }
    const colour = SET_COLOUR[item.set] ?? "var(--series-1)";
    $("prompt").innerHTML = `
      <div class="word">${item.word}</div>
      <div class="ipa" style="color:${colour}">/${item.ipa}/ · ${item.set} · take ${item.take}</div>
      <div class="hint">${item.hint}</div>`;
    $("progress").textContent = `${at + 1} of ${plan.length} · ${saved.length} saved`;
  }

  async function begin() {
    speaker = ($("speaker") as HTMLInputElement).value.trim();
    if (!speaker) { ($("speaker") as HTMLInputElement).focus(); return; }
    const takes = Math.max(1, Number(($("takes") as HTMLInputElement).value) || 1);
    const chosen = [...host.querySelectorAll<HTMLInputElement>('#sets input:checked')].map((c) => c.value);
    if (!chosen.length) return;

    plan = [];
    for (const s of chosen) {
      for (const v of cfg.sets[s] ?? []) {
        // Takes of one vowel sit together so the contrast is felt within a set.
        for (let t = 1; t <= takes; t++) plan.push({ ...v, set: s, take: t });
      }
    }
    at = 0;
    // Matches the CLI recorder's folder naming: YYYYMMDD-HHMMSS_speaker
    const d = new Date();
    const p2 = (n: number) => String(n).padStart(2, "0");
    const stamp = `${d.getFullYear()}${p2(d.getMonth() + 1)}${p2(d.getDate())}`
                + `-${p2(d.getHours())}${p2(d.getMinutes())}${p2(d.getSeconds())}`;
    session = `${stamp}_${speaker}`;

    const btn = $<HTMLButtonElement>("begin");
    btn.disabled = true; btn.textContent = "starting";
    try {
      const lm = await initLandmarker();
      stream = await startCamera(video);
      mic = new Recorder();
      await mic.open(cfg.sampleRate);
      canvas.width = video.videoWidth || 1280;
      canvas.height = video.videoHeight || 720;
      const ctx = canvas.getContext("2d")!;
      running = true;
      $("setup").hidden = true;
      $("session").hidden = false;
      promptView();

      let last = -1;
      const loop = () => {
        if (!running) return;
        const t = performance.now();
        if (video.currentTime !== last) {
          last = video.currentTime;
          const res = lm.detectForVideo(video, t);
          const pts = res.faceLandmarks?.[0];
          if (pts) {
            drawLips(ctx, pts, canvas.width, canvas.height);
            if (collecting) {
              const s = sampleFrame(res, cfg.requiredIndices, cfg.blendshapes);
              if (s) { collecting.push(s); frameTimes.push(t); }
            }
          } else {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
          }
        }
        raf = requestAnimationFrame(loop);
      };
      loop();
    } catch (err) {
      alert(`Could not start: ${(err as Error).message}`);
      btn.disabled = false; btn.textContent = "begin session";
    }
  }

  async function doTake() {
    const item = plan[at];
    if (!item || busy || !mic) return;
    busy = true;
    $<HTMLButtonElement>("go").disabled = true;

    // count in
    const countEl = $("count");
    countEl.hidden = false;
    countEl.textContent = "1";
    await sleep(650);
    countEl.hidden = true;

    // capture
    collecting = [];
    frameTimes = [];
    mic.start();
    const vrec = tryVideoRecorder();
    $("dot").hidden = false;
    await sleep(cfg.takeSeconds * 1000);
    $("dot").hidden = true;
    const cap = mic.stop();
    const frames = collecting;
    collecting = null;
    const videoBlob = await vrec?.();

    // measured fps, not a nominal one
    const span = (frameTimes.at(-1)! - frameTimes[0]!) / 1000;
    const fps = frames.length > 1 && span > 0 ? frames.length / span : 30;

    try {
      const res = await api.saveToken({
        speaker, session, set: item.set, ipa: item.ipa, word: item.word,
        take: item.take, fps, landmarks: frames, wav: cap.wav, video: videoBlob,
        width: canvas.width, height: canvas.height,
      });
      lastSaved = res.saved;
      const f = res.features;
      saved.push({
        name: res.saved,
        row: `<td>/${item.ipa}/</td><td>${item.word}</td><td class="num">${item.take}</td>
              <td class="num">${fmt(f["mouthPucker"], 2)}</td>
              <td class="num">${fmt(f["lip_wh_ratio"], 2)}</td>
              <td class="num">${fmt(f["F2"], 0)}</td>
              <td class="num" style="${(res.peak < 0.01) ? "color:var(--bad)" : ""}">${res.peak.toFixed(3)}</td>`,
      });
      renderSaved();
      $<HTMLButtonElement>("redo").disabled = false;
      onSaved();
      at++;
    } catch (err) {
      alert(`Save failed: ${(err as Error).message}`);
    }

    promptView();
    busy = false;
    $<HTMLButtonElement>("go").disabled = at >= plan.length;
  }

  /** Optional webm of the take, for human review only. Never analysed. */
  function tryVideoRecorder(): (() => Promise<Blob | null>) | null {
    if (!stream || typeof MediaRecorder === "undefined") return null;
    try {
      const rec = new MediaRecorder(stream, { mimeType: "video/webm" });
      const chunks: Blob[] = [];
      rec.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
      rec.start();
      return () => new Promise((resolve) => {
        rec.onstop = () => resolve(chunks.length ? new Blob(chunks, { type: "video/webm" }) : null);
        rec.stop();
      });
    } catch { return null; }
  }

  function renderSaved() {
    $("savedEmpty").hidden = saved.length > 0;
    $("saved").innerHTML = saved.map((s) => `<tr>${s.row}</tr>`).join("");
  }

  async function redo() {
    if (!lastSaved) return;
    try {
      await api.deleteToken(session, lastSaved);
      saved.pop();
      renderSaved();
      at = Math.max(0, at - 1);
      lastSaved = null;
      $<HTMLButtonElement>("redo").disabled = true;
      $<HTMLButtonElement>("go").disabled = false;
      promptView();
      onSaved();
    } catch (err) {
      alert(`Could not undo: ${(err as Error).message}`);
    }
  }

  function endSession() {
    running = false;
    cancelAnimationFrame(raf);
    stopStream(stream); stream = null;
    void mic?.close(); mic = null;
    $("setup").hidden = false;
    $("session").hidden = true;
    $<HTMLButtonElement>("begin").disabled = false;
    $<HTMLButtonElement>("begin").textContent = "begin session";
    onSaved();
  }

  const onKey = (e: KeyboardEvent) => {
    if (e.code === "Space" && running && !busy
        && !(e.target instanceof HTMLInputElement)) {
      e.preventDefault();
      void doTake();
    }
  };

  $("begin").addEventListener("click", () => void begin());
  $("go").addEventListener("click", () => void doTake());
  $("skip").addEventListener("click", () => { at++; promptView(); });
  $("redo").addEventListener("click", () => void redo());
  $("end").addEventListener("click", endSession);
  window.addEventListener("keydown", onKey);

  return () => {
    running = false;
    cancelAnimationFrame(raf);
    stopStream(stream);
    void mic?.close();
    window.removeEventListener("keydown", onKey);
  };
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const fmt = (v: number | null | undefined, d: number) =>
  v === null || v === undefined || Number.isNaN(v) ? "–" : v.toFixed(d);
