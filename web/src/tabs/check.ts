// Tab 1 - Check. The browser-side equivalent of check_setup.py: live lip
// landmarks with blendshape meters, then a 3 s mic clip scored by Praat.

import { api, type Config } from "../api";
import { Recorder } from "../audio";
import { blendshapeMap, drawLips, initLandmarker, lipMetrics, startCamera, stopStream } from "../face";

export function renderCheck(host: HTMLElement, cfg: Config): () => void {
  host.innerHTML = `
    <div class="page">
      <header>
        <h1>check</h1>
        <p>Confirm the camera and microphone both work before collecting anything.
           Say “see”, then “Sue” — watch the width/height ratio drop and pucker rise.
           For French <code>/y/</code>: say “si”, then round your lips without moving your tongue.</p>
      </header>
      <div class="row">
        <div class="grow" style="flex-basis:460px">
          <div class="stage" id="stage">
            <video id="vid" playsinline muted></video>
            <canvas id="overlay"></canvas>
          </div>
          <div class="toolbar" style="margin-top:12px">
            <button class="btn primary" id="cam">start camera</button>
            <span id="camnote" style="font-size:11px;color:var(--faint)"></span>
          </div>
        </div>
        <div class="grow">
          <div class="card">
            <h2 style="margin-top:0">live lip features</h2>
            <div class="meters" id="meters"></div>
          </div>
          <div class="card" style="margin-top:14px">
            <h2 style="margin-top:0">microphone <span class="muted">→ praat formants</span></h2>
            <div class="meter" style="margin-bottom:10px">
              <span class="name">input level</span>
              <span class="track"><span class="fill" id="lvl" style="width:0%"></span></span>
              <span class="val" id="lvlv">0.00</span>
            </div>
            <div class="toolbar">
              <button class="btn primary" id="rec">record 3s</button>
              <label class="field">speaker
                <input type="text" id="speaker" list="known" placeholder="who is talking"
                       style="width:150px" />
                <datalist id="known"></datalist>
              </label>
              <label class="field">ceiling hz
                <select id="ceil">
                  <option value="5500">5500 higher voice</option>
                  <option value="5000">5000 low voice</option>
                </select>
              </label>
            </div>
            <div class="note" id="ceilnote">Hold one steady vowel for the whole 3 seconds. Silence is reported as a failure.</div>
            <div id="fres" style="margin-top:12px"></div>
          </div>
        </div>
      </div>
      <h2>log</h2>
      <div class="card"><div class="log" id="log"></div></div>
    </div>`;

  const $ = <T extends HTMLElement>(id: string) => host.querySelector<T>(`#${id}`)!;
  const video = $<HTMLVideoElement>("vid");
  const canvas = $<HTMLCanvasElement>("overlay");
  const logBox = $("log");
  const log = (msg: string, cls = "") => {
    const d = document.createElement("div");
    d.className = cls;
    d.textContent = `${new Date().toLocaleTimeString()}  ${msg}`;
    logBox.appendChild(d);
  };

  const METERS = [
    { key: "lip_wh_ratio", label: "w/h ratio", max: 6 },
    { key: "lip_width_norm", label: "width_norm", max: 1 },
    { key: "lip_aperture_norm", label: "aperture", max: 0.5 },
    ...cfg.blendshapes.map((b) => ({ key: b, label: b, max: 1 })),
  ];
  $("meters").innerHTML = METERS.map((m) => `
    <div class="meter">
      <span class="name">${m.label}</span>
      <span class="track"><span class="fill" data-fill="${m.key}" style="width:0%"></span></span>
      <span class="val" data-val="${m.key}">–</span>
    </div>`).join("");

  let stream: MediaStream | null = null;
  let raf = 0;
  let running = false;
  let seen = 0, withFace = 0;

  async function toggleCamera() {
    const btn = $<HTMLButtonElement>("cam");
    if (running) {
      running = false;
      cancelAnimationFrame(raf);
      stopStream(stream);
      stream = null;
      btn.textContent = "start camera";
      log(`camera stopped — face in ${withFace}/${seen} frames`);
      return;
    }
    btn.disabled = true;
    btn.textContent = "starting";
    try {
      const lm = await initLandmarker();
      stream = await startCamera(video);
      canvas.width = video.videoWidth || 1280;
      canvas.height = video.videoHeight || 720;
      const ctx = canvas.getContext("2d")!;
      running = true;
      seen = withFace = 0;
      btn.textContent = "stop camera";
      $("camnote").textContent = `${canvas.width}×${canvas.height}`;
      log(`camera started ${canvas.width}×${canvas.height}`, "ok");

      let last = -1;
      const loop = () => {
        if (!running) return;
        const t = performance.now();
        if (video.currentTime !== last) {
          last = video.currentTime;
          const res = lm.detectForVideo(video, t);
          seen++;
          const pts = res.faceLandmarks?.[0];
          if (pts) {
            withFace++;
            drawLips(ctx, pts, canvas.width, canvas.height);
            const geo = lipMetrics(pts, canvas.width, canvas.height);
            const bs = blendshapeMap(res);
            for (const m of METERS) {
              const v = (geo as Record<string, number>)[m.key] ?? bs[m.key];
              const fill = host.querySelector<HTMLElement>(`[data-fill="${m.key}"]`)!;
              const out = host.querySelector<HTMLElement>(`[data-val="${m.key}"]`)!;
              if (v === undefined || Number.isNaN(v)) { out.textContent = "–"; continue; }
              fill.style.width = `${Math.min(100, (v / m.max) * 100)}%`;
              out.textContent = v.toFixed(2);
            }
          } else {
            ctx.clearRect(0, 0, canvas.width, canvas.height);
          }
        }
        raf = requestAnimationFrame(loop);
      };
      loop();
    } catch (err) {
      log(`camera failed: ${(err as Error).message}`, "err");
      btn.textContent = "start camera";
    } finally {
      btn.disabled = false;
    }
  }

  $("cam").addEventListener("click", toggleCamera);

  // --- speaker ceiling ---------------------------------------------------
  // The ceiling belongs to the voice, not to the run: too high and Praat fits
  // a formant that is not there, so a back vowel's F2 is reported as its F3.
  // Saved server-side so extraction and the CLI use the same number.
  let settings: Awaited<ReturnType<typeof api.speakers>> | null = null;

  function applySpeaker() {
    const name = $<HTMLInputElement>("speaker").value.trim();
    const entry = name ? settings?.speakers[name] : undefined;
    const hz = entry?.maxFormant ?? settings?.default ?? 5500;
    $<HTMLSelectElement>("ceil").value = String(hz);
    $("ceilnote").textContent = !name
      ? "Hold one steady vowel for the whole 3 seconds. Silence is reported as a failure."
      : entry?.saved
        ? `${name}: ${hz} Hz saved — extraction will use this too.`
        : `${name}: no setting saved, using the ${hz} Hz default. Change the ceiling to save one.`;
  }

  async function saveCeiling() {
    const name = $<HTMLInputElement>("speaker").value.trim();
    const hz = Number($<HTMLSelectElement>("ceil").value);
    if (!name) {
      $("ceilnote").textContent = "Name the speaker first, then the ceiling can be saved.";
      return;
    }
    try {
      await api.setSpeaker(name, hz);
      settings = await api.speakers();
      applySpeaker();
      log(`${name}: ceiling saved as ${hz} Hz`, "ok");
    } catch (err) {
      log(`could not save ceiling: ${(err as Error).message}`, "err");
    }
  }

  void api.speakers().then((s) => {
    settings = s;
    $("known").innerHTML = Object.keys(s.speakers)
      .map((n) => `<option value="${n}"></option>`).join("");
    applySpeaker();
  }).catch(() => { /* a missing settings file is not an error */ });

  $("speaker").addEventListener("input", applySpeaker);
  $("ceil").addEventListener("change", () => void saveCeiling());

  // --- microphone ---
  const mic = new Recorder();
  let lvlTimer = 0;

  async function recordClip() {
    const btn = $<HTMLButtonElement>("rec");
    btn.disabled = true;
    try {
      if (!mic.isOpen) {
        await mic.open(cfg.sampleRate);
        log(`mic open @ ${mic.sampleRate} Hz`, "ok");
        lvlTimer = window.setInterval(() => {
          const v = mic.level();
          $("lvl").style.width = `${Math.min(100, v * 140)}%`;
          $("lvlv").textContent = v.toFixed(2);
        }, 80);
      }
      for (let n = 3; n > 0; n--) {
        btn.textContent = `speak ${n}`;
        if (n === 3) mic.start();
        await new Promise((r) => setTimeout(r, 1000));
      }
      const cap = mic.stop();
      btn.textContent = "analysing";
      const res = await api.formants(
        cap.wav, $<HTMLInputElement>("speaker").value.trim(),
        Number(($("ceil") as HTMLSelectElement).value));
      renderFormants(res);
      log(res.ok
        ? `F1 ${res.F1} Hz · F2 ${res.F2} Hz · F3 ${res.F3} Hz (peak ${res.peak})`
        : `audio FAIL: ${res.message}`, res.ok ? "ok" : "err");
    } catch (err) {
      log(`mic failed: ${(err as Error).message}`, "err");
    } finally {
      btn.disabled = false;
      btn.textContent = "record 3s";
    }
  }

  function renderFormants(r: Awaited<ReturnType<typeof api.formants>>) {
    $("fres").innerHTML = r.ok
      ? `<div class="kpis">
           ${[["F1", r.F1], ["F2", r.F2], ["F3", r.F3]].map(([k, v]) =>
             `<div class="kpi"><div class="k">${k}</div><div class="v">${v}<small> Hz</small></div></div>`).join("")}
           <div class="kpi"><div class="k">peak</div><div class="v">${r.peak}</div></div>
         </div>
         <div class="note" style="margin-top:10px">Steady “eeee” should land near F1 300 / F2 2200; “oooo” near F1 350 / F2 800.</div>`
      : `<div class="note warn">${r.message ?? "no result"} — peak ${r.peak}, rms ${r.rms}</div>`;
  }

  $("rec").addEventListener("click", recordClip);

  return () => {
    running = false;
    cancelAnimationFrame(raf);
    clearInterval(lvlTimer);
    stopStream(stream);
    void mic.close();
  };
}
