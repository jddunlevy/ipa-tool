# Learner Tuner Phase 3a — Shell and Calibration Screen Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `/learn` route with its own shell that refuses to open uncalibrated, and a calibration screen that records a learner's `/i/`, `/a/`, `/u/`, measures them through Praat, and stores the resulting vowel box — so a real speaker finally has a real corner box.

**Architecture:** A second Vite entry (`learn.html` → `src/learn/`) so the learner shell shares `api.ts`, `audio.ts` and `style.css` with the research console but imports nothing from `src/tabs/`. The screen records three clips with the existing `Recorder`, measures each through `POST /api/formants`, and stores all three through `POST /api/calibration` — the Phase 2 endpoints, unchanged. No analysis is implemented in TypeScript.

**Tech Stack:** Vite + vanilla TypeScript (no framework), `@mediapipe/tasks-vision` already vendored but **not used in this phase** — acoustic calibration needs no camera. FastAPI serves the built page.

## Global Constraints

- **Never commit.** The user commits; the implementer does not. Every task ends by reporting what changed and stopping. Do not run `git commit`, `git add -A`, or `git push` under any circumstance, including when a sub-skill's template says to.
- **No analysis in TypeScript.** Praat owns formants, `lips.py` owns geometry, `quality.py` owns plausibility, `targets.py`/`speakers.py` own what a usable vowel space is. The screen *displays* and *asks*; it never decides whether a number is good. (`face.ts` already carries a `lipMetrics()` that mirrors `lips.py` for live display — do not extend that pattern, and do not import it here.)
- **The learner shell imports nothing from `web/src/tabs/`.** A learner never sees an F-ratio or a flagged token. Task 5 greps for this.
- **House style, exactly** — monospace including prose, warm paper (`--bg #f5f1e8`), square corners everywhere, 1px hairline rules, one accent (rust `#a8402f`) for active state and emphasis only, section heads lowercase and letterspaced, bracket buttons `[ label ]`, ASCII furniture. Identifiers keep their case: `F1`, `jawOpen`. No `prefers-color-scheme` block. Reuse `style.css`; add to it rather than inventing a second stylesheet.
- **A trailing space inside a unicode escape is eaten as the escape's terminator** — `content: "\2500\2500 "` renders with no gap. Use literal glyphs in `content`.
- `npm run build` runs `tsc --noEmit` first, so a type error fails the build. `noUncheckedIndexedAccess` and `noUnusedLocals` are on.
- Each screen returns a teardown that releases the microphone, matching the console's convention.

---

## Source data

Spec: `docs/superpowers/specs/2026-12-20-learner-tuner-design.md` (Calibration, Architecture → Placement, Failure modes). Phase 2's plan and its recorded deviations: `docs/plans/2026-12-20-learner-tuner-phase2.md`.

### Verified before planning

**The endpoints this phase drives already work and were exercised live.** `GET /api/calibration?speaker=jaxon2` returns `{"speaker":"jaxon2","calibrated":false,"vowels":["i","a","u"],"maxFormant":5000.0}`; `POST /api/calibration` stores three measured corners and returns the picked row. Omitting `speaker` on the GET is a 422. All four `set_calibration` refusals surface as 400s.

**The existing corpus cannot calibrate anyone, which is why this phase exists.** Both recorded sessions hold exactly the nine studied vowels, three takes each, and **no `/a/`** — the words are `si su sou ses ceux sot sait sœur sort`, none of which contain it. `set_calibration` demands all three corners or none, so there is no retrofit. Until this screen exists, every real-voice measurement has to borrow the published male box.

**What borrowing that box costs, measured over all 54 clips:** naming accuracy 18/27 and 14/27, with errors clustered in the back rounded region (`/o/ /ɔ/ /œ/` collapsing together) while front vowels do fine, and per-token distances of 0.1–0.4 against a calibrated synthetic worst case of 0.039. That gap is the thing this phase removes.

**Real aura radius, same run:** median 0.046–0.048, min 0.030, max 0.250 — both of Phase 2's clamps are reached by real data. Phase 3b needs this; 3a does not, but it is recorded here so the number is not re-derived.

**`/œ/` is named correctly 0 times out of 6** across both sessions through the formant path, independently reproducing the leave-one-out classifier's finding. Whether a correct box fixes it is exactly what this phase makes answerable.

**Chrome is at `C:\Program Files\Google\Chrome\Application\chrome.exe`**, so the documented headless screenshot check runs.

### What this phase is not

Phase 3b holds the instrument itself: the aura, the ghost, the rounding needle, the verdict lines, keep-on-demand recording, and the live socket client. `/ws/tune` is not opened in this phase. The calibration screen is audio-only — the camera and the lip-rounding model belong with the needle that draws them.

`ipachart.ts` plots discrete vowel cells shaded by probability; it has **no continuous (height, frontness) → (x, y) mapping**, which the aura will need. Phase 3a renders targets as a table and leaves that geometry to 3b.

## File Structure

```
web/
  learn.html                 CREATE  second Vite entry, learner shell markup
  vite.config.ts             MODIFY  rollupOptions.input: two entries
  src/api.ts                 MODIFY  + calibration() and setCalibration()
  src/learn/main.ts          CREATE  shell: boot, gate, screen switching
  src/learn/speaker.ts       CREATE  remembered speaker name, nothing else
  src/learn/calibrate.ts     CREATE  the three-corner recording screen
  src/style.css              MODIFY  + the few learner-shell classes
research/server/app.py       MODIFY  + GET /learn (above the StaticFiles mount)
CLAUDE.md                    MODIFY  the /learn route and its check
README.md                    MODIFY  the same
```

`src/learn/` is a sibling of `src/tabs/`, not a child: the boundary the spec draws is the point, and a directory makes it greppable.

---

### Task 1: The route, the second entry, and the API wrappers

The skeleton: a page that builds, serves at `/learn`, and can ask the server whether a speaker has calibrated. No screens yet — this task ends with a page that says what it found.

**Files:**
- Create: `web/learn.html`
- Modify: `web/vite.config.ts`
- Modify: `web/src/api.ts`
- Create: `web/src/learn/main.ts` (minimal, replaced in Task 2)
- Modify: `research/server/app.py`

**Interfaces:**
- Consumes: `GET /api/calibration?speaker=`, `POST /api/calibration` (Phase 2)
- Produces, relied on by Tasks 2–4:
  - `api.calibration(speaker: string): Promise<CalibrationState>`
  - `api.setCalibration(speaker: string, measured: Record<string, [number, number]>): Promise<StoredCalibration>`
  - types `CalibrationState`, `StoredCalibration`

- [ ] **Step 1: Add the two API wrappers and their types to `web/src/api.ts`**

Append the types beside the existing interfaces:

```ts
/** What GET /api/calibration answers. `calibrated` false means the instrument
 *  must route to the calibration screen rather than open. */
export interface CalibrationState {
  speaker: string;
  calibrated: boolean;
  maxFormant: number;
  /** Present only when calibrated is false: which corners are wanted. */
  vowels?: string[];
  row?: "male" | "female";
  measured?: Record<string, [number, number]>;
  corners?: { f1Lo: number; f1Hi: number; f2Lo: number; f2Hi: number };
  targets?: Record<string, { height: number; frontness: number }>;
}
export interface StoredCalibration {
  speaker: string;
  stored: Record<string, [number, number]>;
  row: "male" | "female";
  maxFormant: number;
}
```

And the two calls beside the existing ones:

```ts
  calibration: (speaker: string) =>
    fetch(`/api/calibration?speaker=${encodeURIComponent(speaker)}`)
      .then(json<CalibrationState>),

  // The three corners are posted together because a partial calibration is
  // worse than none: it still yields a box, just a wrong one. The server
  // enforces that; this only has to not work around it.
  setCalibration(speaker: string, measured: Record<string, [number, number]>) {
    const fd = new FormData();
    fd.append("speaker", speaker);
    fd.append("measured", JSON.stringify(measured));
    return fetch("/api/calibration", { method: "POST", body: fd })
      .then(json<StoredCalibration>);
  },
```

Note that the existing `json<T>()` helper throws `${status} ${body}` on a non-2xx, so a 400 from `set_calibration` arrives as an Error whose message carries the server's reason. Task 3 shows that message verbatim rather than paraphrasing it.

- [ ] **Step 2: Create `web/learn.html`**

Its own shell, not the console's rail. House style: `──` prefix on `h1`, lowercase letterspaced heads, ASCII furniture.

```html
<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>ipa-coach · learn</title>
  </head>
  <body>
    <div id="learn">
      <header class="learn-head">
        <span class="brand-text">ipa-coach<small>front rounded vowels</small></span>
        <div id="status" class="status"><span class="dot"></span><span>connecting…</span></div>
      </header>
      <main id="main"></main>
    </div>
    <script type="module" src="/src/learn/main.ts"></script>
  </body>
</html>
```

- [ ] **Step 3: Teach Vite about the second entry**

```ts
import { defineConfig } from "vite";
import { resolve } from "node:path";

// The Python server owns /api and /model; in dev, Vite proxies to it so the
// frontend can hot-reload without a separate origin and its CORS problems.
export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8420",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // Two entries, not one: the learner shell is a separate page so it cannot
    // accidentally pull the console's tabs into its bundle.
    rollupOptions: {
      input: {
        main: resolve(__dirname, "index.html"),
        learn: resolve(__dirname, "learn.html"),
      },
    },
  },
});
```

`resolve` and `__dirname` need Node types, which `tsconfig.json` deliberately excludes (`"types": []`) — but `vite.config.ts` is outside `include: ["src"]`, so `tsc --noEmit` never sees it and Vite compiles it itself. If the build complains anyway, use a relative string path (`"index.html"`, `"learn.html"`) rather than adding `@types/node` for two lines.

- [ ] **Step 4: Serve `/learn` from FastAPI**

Add to `research/server/app.py`, **above** the `app.mount("/", StaticFiles(...))` line — a route below the catch-all mount never matches, which is now a documented trap. Put it next to `health`:

```python
@app.get("/learn")
def learn_page():
    """The learner instrument's shell.

    A plain route rather than relying on the static mount: the built file is
    dist/learn.html, so the mount alone would only answer /learn.html and a
    learner's bookmark would 404 on the tidier path.
    """
    page = DIST / "learn.html"
    if not page.exists():
        raise HTTPException(503, "frontend not built - run: cd web && npm run build")
    return FileResponse(page, media_type="text/html")
```

- [ ] **Step 5: Create a minimal `web/src/learn/main.ts` that proves the wiring**

Replaced in Task 2; this exists so Task 1 is independently verifiable.

```ts
// Learner shell. Separate from the research console on purpose: a learner
// never sees an F-ratio or a flagged token, so this imports api, audio and
// style but nothing from src/tabs/.

import "../style.css";
import { api } from "../api";

const main = document.querySelector<HTMLElement>("#main")!;
const statusEl = document.querySelector<HTMLElement>("#status")!;

function setStatus(text: string, kind: "" | "ok" | "bad" = "") {
  statusEl.className = `status ${kind}`;
  statusEl.innerHTML = `<span class="dot"></span><span>${text}</span>`;
}

async function boot() {
  try {
    const state = await api.calibration("probe");
    setStatus(state.calibrated ? "calibrated" : "not calibrated", "ok");
    main.innerHTML = `<div class="page"><div class="card">
      <h1>learn</h1>
      <p>Shell reachable. Server says <code>calibrated=${state.calibrated}</code>
         for speaker <code>probe</code>.</p></div></div>`;
  } catch (err) {
    setStatus("server unreachable", "bad");
    main.innerHTML = `<div class="page"><div class="card"><h1>cannot reach the server</h1>
      <pre>python research/server/app.py</pre>
      <p style="color:var(--faint)">${(err as Error).message}</p></div></div>`;
  }
}

void boot();
```

- [ ] **Step 6: Build and serve it**

```
cd web; npm run build
```
Expected: exit 0, and `web/dist/learn.html` now exists alongside `dist/index.html`.

Then start the server and check both paths:

```
research\.venv\Scripts\python.exe research\server\app.py --port 8420 --no-open
curl -s -o NUL -w "%{http_code}\n" http://127.0.0.1:8420/learn
curl -s -o NUL -w "%{http_code}\n" http://127.0.0.1:8420/learn.html
curl -s -o NUL -w "%{http_code}\n" http://127.0.0.1:8420/
```
Expected: `200` for all three. If `/learn` is 404, the route went in below the mount.

- [ ] **Step 7: Confirm the console still loads, then hand off**

Visit `http://127.0.0.1:8420/` and confirm the four console tabs still render — the second Vite entry changes the build output layout, and `index.html`'s script tag must still resolve. Report, stop. **Do not commit.**

---

### Task 2: The shell and the calibration gate

The shell decides what a learner sees: who they are, and whether they may open the instrument at all.

**Files:**
- Modify: `web/src/learn/main.ts` (replace Task 1's placeholder)
- Modify: `web/src/style.css`

**Interfaces:**
- Consumes: `api.calibration`, `api.speakers` (existing), `CalibrationState`
- Produces, relied on by Tasks 3–4:
  - `type Screen = (host: HTMLElement, ctx: LearnContext) => () => void`
  - `interface LearnContext { speaker: string; state: CalibrationState; setStatus(text: string, kind?: "" | "ok" | "bad"): void; refresh(): Promise<void> }`

- [ ] **Step 1: Add the learner-shell classes to `style.css`**

Append at the end, under a comment heading matching the file's existing style. These are the only new classes the phase needs:

```css
/* ------------------------------------------------------------------ *
 * Learner shell. Shares every token with the console; the difference is
 * that this one is a single column with no rail, because a learner has
 * one thing to do at a time.
 * ------------------------------------------------------------------ */

#learn { display: flex; flex-direction: column; height: 100vh; }

.learn-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 20px;
  border-bottom: 1px solid var(--rule);
  background: var(--surface);
}

#learn > main { overflow-y: auto; }

/* The three corners, side by side. Each is its own small panel so a
   half-finished calibration reads as "one of three done". */
.corners { display: flex; flex-wrap: wrap; gap: 14px; }

.corner {
  flex: 1 1 200px;
  border: 1px solid var(--rule);
  background: var(--surface);
  padding: 14px;
}

.corner[data-done="true"] { border-color: var(--accent); }

.corner .glyph { font-size: 28px; line-height: 1.2; }

.corner .word { color: var(--muted); }

/* Literal glyphs, not escapes: a trailing space inside a unicode escape is
   eaten as the escape's terminator and the gap disappears. */
.corner[data-done="true"] .glyph::after { content: " ■"; color: var(--accent); }
```

- [ ] **Step 2: Create `web/src/learn/speaker.ts`**

Its own module so the shell and the calibration screen can both reach it without importing each other. `calibrate.ts` needs to *write* the remembered name and `main.ts` needs to *read* it, and routing that through `main.ts` would make the two modules import each other's values — a real runtime cycle, not just a type one.

```ts
// The remembered speaker name, and nothing else.
//
// A learner is one person on their own machine, so retyping a name before
// every session is friction with no purpose. Browser-local by design: this is
// a convenience, not research data - speakers.json is where a speaker actually
// exists, and this only remembers which of them is sitting here.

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
```

- [ ] **Step 3: Replace `web/src/learn/main.ts`**

```ts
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
  if (!state.calibrated) {
    // The instrument refuses to open rather than placing targets in a box it
    // does not have - the spec's failure mode, enforced here as well as on
    // the socket, so a learner gets a screen instead of a closed connection.
    setStatus(`${speaker} · not calibrated`, "bad");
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
      .addEventListener("click", () => { void ctx.refresh(); });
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
```

Note the `recalibrate` button currently re-routes, which for a calibrated speaker lands back on `renderReady`. Task 4 gives it a real force-recalibrate path; leaving it inert here would be a lie, so if Task 4 slips, remove the button rather than shipping it dead.

- [ ] **Step 3: Create a stub `web/src/learn/calibrate.ts` so this task builds**

Replaced wholesale in Task 3.

```ts
import type { Screen } from "./main";

export const renderCalibrate: Screen = (host) => {
  host.innerHTML = `<div class="page"><div class="card">
    <h1>calibrate</h1><p>Task 3 fills this in.</p></div></div>`;
  return () => {};
};
```

- [ ] **Step 4: Build and check both routes**

```
cd web; npm run build
```
Expected: exit 0. `calibrate.ts` imports only the `Screen` *type* from `main.ts`, which `isolatedModules` erases, so there is no runtime cycle in either direction — which is why `rememberSpeaker` lives in `speaker.ts` rather than in the shell. If you find yourself adding a value import from `main.ts` to a screen, move that value to its own module instead.

- [ ] **Step 5: Verify the gate with a real speaker**

With the server running, open `http://127.0.0.1:8420/learn`. With no remembered speaker you should land on the calibration stub with status `who is speaking?`. Then set one by hand in the browser console and reload:

```js
localStorage.setItem("ipa-coach.speaker", "jaxon2"); location.reload();
```
Expected: status reads `jaxon2 · not calibrated`, in `bad` styling, and the calibration stub shows — because `jaxon2` genuinely has no `/a/`. That is the gate working against real data, not a mock.

- [ ] **Step 6: Hand off**

Report, stop. **Do not commit.**

---

### Task 3: The calibration screen

Three clips, three measurements, one stored box.

**Files:**
- Modify: `web/src/learn/calibrate.ts` (replace the stub)

**Interfaces:**
- Consumes: `Recorder` from `../audio`, `api.formants`, `api.setCalibration`, `api.speakers`, `api.setSpeaker`, `rememberSpeaker` from `./main`
- Produces: the stored calibration; `ctx.refresh()` then routes to `renderReady`

- [ ] **Step 1: Write the screen**

```ts
// Calibration: the learner says /i/, /a/, /u/ once each, and those three
// points fix the extremes of their personal vowel space.
//
// /a/ is not one of the nine vowels this tool coaches. It is here because the
// normalisation has no open anchor without it: F1's range needs a bottom, and
// /a/ is the only open vowel. A calibration missing it is refused server-side.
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
```

- [ ] **Step 2: Build**

```
cd web; npm run build
```
Expected: exit 0. Likely `tsc` complaints and their fixes:
- `measured[ipa]` indexing under `noUncheckedIndexedAccess` — the code only reads `ipa in measured`, so this should be clean; if it is not, use a local `const pair = measured[ipa]` and test it for `undefined`.
- `SpeakerSettings` unused if you drop the type annotation — keep the annotation, `noUnusedLocals` covers imports too.

- [ ] **Step 3: Drive it against the real server**

Start the server, open `http://127.0.0.1:8420/learn`, clear the remembered speaker (`localStorage.removeItem("ipa-coach.speaker")`), reload, and calibrate a **throwaway** name — `calib-probe`, not `jaxon2`:

Record all three corners, confirm each shows plausible numbers, save. Expected: the screen routes to `ready`, status shows the picked row, and the targets table lists nine vowels with `/i/`'s frontness near 1 and `/u/`'s near 0.

- [ ] **Step 4: Verify the refusal path is the server's, not a mock**

Record the three corners deliberately wrongly — say `/u/` when prompted for `/i/` — so `/i/`'s F2 lands below `/u/`'s, and save. Expected: the save fails and `#storenote` shows the server's own message about the calibration not forming a usable vowel space. This proves the screen is relaying `set_calibration`'s judgement rather than carrying its own.

- [ ] **Step 5: Remove the probe speaker**

The throwaway name is now in the committed `research/speakers.json`. Remove its entry by hand (keep `jaxon-test` and `jaxon2` exactly as they are) and confirm:

```
git diff --exit-code research/speakers.json
```
Expected: exits 0, no output. **This matters** — `speakers.json` is committed research data, and Phase 2's whole test strategy was built around not polluting it.

- [ ] **Step 6: Hand off**

Report what the real calibration produced, including the row picked and whether the numbers looked sane. **Do not commit.**

---

### Task 4: Recalibration, and the one honest thing the ready screen can say

A calibrated learner needs a way back, and the ready screen should not imply a tuner exists.

**Files:**
- Modify: `web/src/learn/main.ts`

- [ ] **Step 1: Give the shell a forced screen**

Replace the module-level `let teardown` block with a forced-screen flag and thread it through `route`:

```ts
let teardown: () => void = () => {};
// Set when the learner asks to recalibrate: without it, route() would see a
// calibrated speaker and send them straight back to the ready screen.
let forceCalibrate = false;
```

In `route()`, change the calibrated branch:

```ts
  if (!state.calibrated || forceCalibrate) {
    setStatus(state.calibrated ? `${speaker} · recalibrating`
                               : `${speaker} · not calibrated`,
              state.calibrated ? "" : "bad");
    forceCalibrate = false;
    teardown = renderCalibrate(main, ctx);
    return;
  }
```

And in `renderReady`, make the button set the flag:

```ts
  host.querySelector<HTMLButtonElement>("#recal")!
      .addEventListener("click", () => { forceCalibrate = true; void ctx.refresh(); });
```

- [ ] **Step 2: Say plainly that the instrument is not built yet**

The ready screen's copy already says the tuner "lands in the next phase". Confirm that wording survived Task 2 and that nothing on the screen looks like a disabled tuner control — an empty chart or a greyed "start" button would read as broken rather than unbuilt.

- [ ] **Step 3: Build and exercise the round trip**

```
cd web; npm run build
```

Then with a calibrated throwaway speaker: ready → `[ recalibrate ]` → the calibration screen → save → ready. Expected: no page reload needed, and the microphone is released on each transition (the teardown runs; confirm the browser's recording indicator goes out).

- [ ] **Step 4: Remove the probe speaker again and hand off**

```
git diff --exit-code research/speakers.json
```
Expected: exits 0. Report, stop. **Do not commit.**

---

### Task 5: Verify the boundary, the look, and the documented checks

**Files:**
- Modify: `CLAUDE.md`
- Modify: `README.md`

- [ ] **Step 1: Prove the learner shell imports nothing from the console's tabs**

```
grep -rn "tabs/" web/src/learn/
```
Expected: **no output**. This is the spec's architectural boundary, and it is one grep.

Also confirm the reverse has not been introduced:

```
grep -rn "learn/" web/src/tabs/ web/src/main.ts
```
Expected: no output.

- [ ] **Step 2: Look at it**

A picture is what caught the vowel chart rendering upside down, so look rather than assume. With the server running:

```
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --window-size=1500,1180 --screenshot=learn-calibrate.png http://127.0.0.1:8420/learn
```

Open the PNG and check it against the house style, specifically: monospace everywhere including the prose, warm paper ground and not grey, square corners with no radius anywhere, hairline rules rather than shadows, rust used only for the active corner marker and the primary button, `h1` carrying its `──` prefix, and the `/i/ /a/ /u/` glyphs legible. Fix what is wrong and shoot it again. Delete the PNG when done — it is a working file, not an artefact.

- [ ] **Step 3: Check it survives a narrow window**

```
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --window-size=700,1100 --screenshot=learn-narrow.png http://127.0.0.1:8420/learn
```
Expected: the three corner panels wrap rather than overflowing, and nothing scrolls sideways. `.corner` is `flex: 1 1 200px` for exactly this. Delete the PNG.

- [ ] **Step 4: Document the route and its check**

In `CLAUDE.md`, under "The web console", after the `/ws/tune` paragraph:

```markdown
`/learn` is the learner instrument, a second Vite entry (`learn.html` →
`src/learn/`) with its own shell. It shares `api.ts`, `audio.ts` and
`style.css` with the console and imports nothing from `src/tabs/` — a learner
never sees an F-ratio or a flagged token. It refuses to open until the speaker
has a stored `/i a u/` calibration, which is what the calibration screen
collects.
```

And in "Verifying changes", after the `npm run build` line:

```
chrome --headless=new --window-size=1500,1180 --screenshot=out.png http://127.0.0.1:8420/learn
```

Mirror the `/learn` description in `README.md` wherever it describes the console's routes.

- [ ] **Step 5: Run every documented check**

```
research\.venv\Scripts\python.exe research\scripts\test_formants.py
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_tune.py
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
cd web; npm run build
```
Expected: five `[PASS]` lines and a clean build. The Python side is untouched by this phase apart from one route, so a failure here means that route broke an import.

- [ ] **Step 6: Hand off**

Report the checks, the screenshot verdict, and the final `git status`. **Do not commit.**

---

## Done when

- `http://127.0.0.1:8420/learn` serves the learner shell, and `/` still serves the console with all four tabs working.
- A speaker with no calibration lands on the calibration screen with a `bad` status; a calibrated one lands on `ready` with their row and ceiling shown.
- Recording `/i/`, `/a/`, `/u/` and saving stores a calibration, and the targets table shows nine vowels with `/i/` front and `/u/` back.
- A deliberately bad calibration is refused with the **server's** message.
- `grep -rn "tabs/" web/src/learn/` is empty.
- `npm run build` exits 0; all five headless Python checks print `[PASS]`.
- `git diff --exit-code research/speakers.json` exits 0 — no probe speaker left behind.
- The screenshot matches the house style.

## Carried forward to Phase 3b

- **The instrument itself:** socket client, aura, ghost, rounding needle, verdict lines, keep-on-demand recording.
- **`ipachart.ts` has no continuous coordinate mapping.** It places discrete vowel cells; the aura needs `(height, frontness) → (x, y)` inside the trapezoid, plus the inverse for drawing targets. That geometry is 3b's first task, and `test_placement.py`'s lesson applies — an inversion that cancels in both directions is invisible, so check absolute orientation against a screenshot.
- **The real aura radius is 0.046–0.048 median, 0.030–0.250 observed.** Measured over 54 real tokens. `SPREAD_GAIN` is 1.0 by default rather than by judgement; retune it against the drawn aura.
- **`rounding` is still a raw blendshape** with no per-vowel target, and the lip model that would give it one is learned from takes labelled by intent. The spec is candid that this reports consistency, not correctness.
- **The first real calibrated run is now possible.** Once a real learner has a box, re-run the 54 clips against *their* corners instead of the published male row and see whether `/œ/` — 0 for 6 so far — survives a correct box. That is the most informative experiment available, and it needs no new code.
