// The live tuner. Camera and microphone in, a named vowel and a moving dot out.
//
// Every number shown here was computed by the server: Praat owns the formants,
// lips.py owns the geometry, targets.py owns the placement. This file turns
// (height, frontness) into pixels and nothing else.
//
// The vowel is named from acoustics alone. The lip meters are a separate
// channel shown beside it, not part of the verdict - as of 2026-12-22, /oe/
// places 0 for 6 on acoustics even against the speaker's own box, so a learner
// reading one number would read the wrong one.

import type { FaceLandmarker } from "@mediapipe/tasks-vision";
import { Recorder } from "../audio";
import { initLandmarker, startCamera, stopStream, sampleFrame } from "../face";
import { place, TRAPEZOID, axisLabels } from "../vowelspace";
import { TuneSocket, type Tick, type Ready } from "./socket";
import type { Screen } from "./main";

const GLOSS: Record<string, string> = {
  i: "close front", y: "close front rounded", u: "close back rounded",
  e: "close-mid front", "ø": "close-mid front rounded", o: "close-mid back rounded",
  "ɛ": "open-mid front", "œ": "open-mid front rounded", "ɔ": "open-mid back rounded",
  a: "open — your calibration corner",
};

const TRAIL = 8;   // raw windows kept behind the dot: one second at HOP_S
const NS = "http://www.w3.org/2000/svg";
const svgEl = <K extends keyof SVGElementTagNameMap>(
  name: K, attrs: Record<string, string | number> = {},
): SVGElementTagNameMap[K] => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
};

export const renderTuner: Screen = (host, ctx) => {
  host.innerHTML = `
    <div class="page">
      <header><h1>tuner</h1>
        <p>Speak a French vowel and hold it. The letter is named from your
           voice; the lip meters are a separate channel and do not vote.</p>
      </header>
      <div class="tuner-grid">
        <div class="card">
          <div class="tuner-said">
            <span class="tuner-letter idle" id="letter">—</span>
            <span class="tuner-gloss" id="gloss">waiting for a voice</span>
          </div>
          <div id="chart"></div>
        </div>
        <div>
          <div class="card">
            <h2 style="margin-top:0">lips</h2>
            <div class="meter" id="m-round">
              <div class="meter-head"><span>rounding</span><span id="v-round">–</span></div>
              <div class="meter-track"><div class="meter-fill" id="f-round" style="width:0%"></div></div>
            </div>
            <div class="meter" id="m-open">
              <div class="meter-head"><span>aperture</span><span id="v-open">–</span></div>
              <div class="meter-track"><div class="meter-fill" id="f-open" style="width:0%"></div></div>
            </div>
            <div class="stage" id="stage" style="margin-bottom:9px">
              <video id="vid" playsinline muted></video>
            </div>
            <div class="note" id="lipnote">camera starting</div>
          </div>
          <div class="card" style="margin-top:14px">
            <h2 style="margin-top:0">signal</h2>
            <div class="table-wrap">
              <table><tbody>
                <tr><td>F1</td><td id="v-f1">–</td></tr>
                <tr><td>F2</td><td id="v-f2">–</td></tr>
                <tr><td>f0</td><td id="v-f0">–</td></tr>
              </tbody></table>
            </div>
          </div>
          <div class="toolbar" style="margin-top:14px">
            <button class="btn" id="reconnect" hidden>reconnect</button>
            <button class="btn" id="recal">recalibrate</button>
          </div>
        </div>
      </div>
    </div>`;

  const $ = <T extends HTMLElement = HTMLElement>(id: string) =>
    host.querySelector<T>(`#${id}`)!;

  // --- the chart, drawn once ------------------------------------------------
  const svg = svgEl("svg", {
    class: "chart", viewBox: "-70 -92 1090 812",
    role: "img", "aria-label": "your position in your own vowel space",
  });
  svg.appendChild(svgEl("path", { d: TRAPEZOID, fill: "none",
                                  stroke: "var(--rule)", "stroke-width": 1 }));
  // Appended before the specks so a moving dot is never painted under a label.
  for (const node of axisLabels(16)) svg.appendChild(node);
  const specks: SVGCircleElement[] = [];
  for (let i = 0; i < TRAIL; i++) {
    const c = svgEl("circle", { class: "tuner-speck", r: 5, cx: -999, cy: -999 });
    c.style.opacity = "0";
    svg.appendChild(c);
    specks.push(c);
  }
  const dot = svgEl("circle", { class: "tuner-dot idle", r: 11, cx: -999, cy: -999 });
  svg.appendChild(dot);
  $("chart").appendChild(svg);
  drawTargets(ctx.state.targets ?? {});

  // --- state ----------------------------------------------------------------
  const rec = new Recorder();
  const sock = new TuneSocket();
  const video = $<HTMLVideoElement>("vid");
  let stream: MediaStream | null = null;
  let landmarker: FaceLandmarker | null = null;
  let raf = 0;
  let stopStreaming: (() => void) | null = null;
  let dead = false;
  const trail: { height: number; frontness: number }[] = [];

  // One baseline for the life of the screen. RunningMode.VIDEO needs strictly
  // increasing timestamps for the landmarker's life, and push_audio rejects a
  // non-monotonic t_ms - so face and audio must share this, and a reconnect
  // must not reset it.
  const t0 = performance.now();
  const now = () => Math.round(performance.now() - t0);

  // Drawn at mount from the state the shell already fetched, not from the
  // socket's `ready`. Same numbers - both are the server's targets_for(row) -
  // but the chart is then complete the moment the screen opens, and a missing
  // microphone leaves an empty trapezoid rather than a labelled one.
  function drawTargets(targets: Record<string, { height: number; frontness: number }>) {
    for (const [v, p] of Object.entries(targets)) {
      const { x, y } = place(p.height, p.frontness);
      svg.insertBefore(svgEl("circle", { class: "tuner-target", r: 16, cx: x, cy: y }),
                       specks[0]!);
      const label = svgEl("text", { class: "tuner-target-label", x, y: y + 8 });
      label.textContent = v;
      svg.insertBefore(label, specks[0]!);
    }
  }

  function onTick(tick: Tick) {
    if (tick.position) {
      const { x, y } = place(tick.position.height, tick.position.frontness);
      dot.setAttribute("cx", String(x));
      dot.setAttribute("cy", String(y));
    }
    // Silence dims the dot and holds its place rather than hiding it: not
    // voiced is a normal state between words, not an error.
    dot.classList.toggle("idle", !tick.voiced);

    if (tick.raw) {
      trail.push(tick.raw);
      while (trail.length > TRAIL) trail.shift();
    }
    specks.forEach((c, i) => {
      const p = trail[trail.length - 1 - i];
      if (!p) { c.style.opacity = "0"; return; }
      const { x, y } = place(p.height, p.frontness);
      c.setAttribute("cx", String(x));
      c.setAttribute("cy", String(y));
      c.style.opacity = String(0.35 * (1 - i / TRAIL));
    });

    const v = tick.nearest?.vowel;
    $("letter").textContent = v ? `/${v}/` : "—";
    $("letter").classList.toggle("idle", !v);
    $("gloss").textContent = v ? (GLOSS[v] ?? "") : "waiting for a voice";

    $("v-f1").textContent = tick.F1 === null ? "–" : `${tick.F1.toFixed(0)} Hz`;
    $("v-f2").textContent = tick.F2 === null ? "–" : `${tick.F2.toFixed(0)} Hz`;
    $("v-f0").textContent = tick.f0 === null ? "–" : `${tick.f0.toFixed(0)} Hz`;

    // A lip frame older than one trail window is stale. Greyed, not zeroed.
    const stale = tick.lip.ageMs === null || tick.lip.ageMs > 1000;
    const m = tick.lip.metrics;
    $("m-round").classList.toggle("stale", stale);
    $("m-open").classList.toggle("stale", stale);
    $("lipnote").textContent = stale ? "no recent face - is the camera on?" : "";

    if (m && !stale) {
      // lip_wh_ratio FALLS as the lips round, so the meter is inverted: a full
      // meter must mean more rounding, not less. Range 1.0-3.0 covers a pursed
      // /u/ to a spread /i/ at inter-ocular normalisation.
      const wh = m["lip_wh_ratio"];
      if (wh !== null && wh !== undefined) {
        const pct = Math.max(0, Math.min(1, (3.0 - wh) / 2.0)) * 100;
        $("f-round").style.width = `${pct}%`;
        $("v-round").textContent = wh.toFixed(2);
      }
      const ap = m["lip_aperture_norm"];
      if (ap !== null && ap !== undefined) {
        const pct = Math.max(0, Math.min(1, ap / 0.5)) * 100;
        $("f-open").style.width = `${pct}%`;
        $("v-open").textContent = ap.toFixed(3);
      }
    }
  }

  async function run() {
    let ready: Ready;
    try {
      await rec.open();
      ready = await sock.open(ctx.speaker, rec.sampleRate);
    } catch (err) {
      // The server's refusal is shown verbatim; this screen forms no second
      // opinion about what a usable calibration is.
      ctx.setStatus("tuner unavailable", "bad");
      $("gloss").textContent = (err as Error).message;
      return;
    }
    if (dead) return;

    ctx.setStatus(`${ctx.speaker} · listening`, "ok");
    sock.onTick = onTick;
    sock.onStale = (t, lastT) =>
      ctx.setStatus(`clock went backwards (${t} <= ${lastT})`, "bad");
    sock.onClose = () => {
      if (dead) return;
      ctx.setStatus("socket closed", "bad");
      // The chart keeps its last frame rather than clearing: the reading was
      // true when it was taken, and a blank chart would read as silence.
      $("reconnect").hidden = false;
    };

    stopStreaming = rec.streamWindows((tMs, pcm) => sock.sendAudio(tMs, pcm), now());

    try {
      // The video is on screen, not display:none - a hidden video can be
      // throttled to no frames at all, which starves detectForVideo, and a
      // learner working on lip rounding should see their own mouth anyway.
      landmarker = await initLandmarker();
      stream = await startCamera(video);
      await video.play();
    } catch {
      // The acoustic half works without a camera; the meters stay stale.
      $("lipnote").textContent = "no camera - the acoustic half still works";
      return;
    }
    if (dead) { stopStream(stream); return; }

    const pump = () => {
      raf = requestAnimationFrame(pump);
      if (!landmarker || video.readyState < 2) return;
      const t = now();
      const res = landmarker.detectForVideo(video, t);
      const f = sampleFrame(res, ready.requiredIndices,
                            ["mouthPucker", "mouthFunnel", "jawOpen"]);
      if (f) {
        sock.sendFace({ t, w: video.videoWidth, h: video.videoHeight,
                        points: f.points, blendshapes: f.blendshapes });
      }
    };
    raf = requestAnimationFrame(pump);
  }

  // Reopens the socket without touching t0. The browser keeps its clock across
  // a dropped socket on purpose: the server accepts a continuing clock and
  // rejects a restarted one, which is exactly the right way round.
  $("reconnect").addEventListener("click", () => {
    $("reconnect").hidden = true;
    ctx.setStatus("reconnecting…", "");
    stopStreaming?.();
    sock.open(ctx.speaker, rec.sampleRate).then(() => {
      if (dead) return;
      ctx.setStatus(`${ctx.speaker} · listening`, "ok");
      stopStreaming = rec.streamWindows((tMs, pcm) => sock.sendAudio(tMs, pcm), now());
    }).catch((err: Error) => {
      ctx.setStatus("tuner unavailable", "bad");
      $("gloss").textContent = err.message;
      $("reconnect").hidden = false;
    });
  });

  $("recal").addEventListener("click", () => ctx.recalibrate());
  void run();

  return () => {
    dead = true;
    cancelAnimationFrame(raf);
    stopStreaming?.();
    sock.close();
    stopStream(stream);
    void rec.close();
  };
};
