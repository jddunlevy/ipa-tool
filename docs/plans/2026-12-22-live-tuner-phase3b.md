# Live Tuner Phase 3b Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `/learn` screen that streams microphone and mouth to `/ws/tune` and shows, at 8 Hz, which of the nine vowels the speaker is producing and where they sit in their own vowel space.

**Architecture:** Three new browser units — a socket client, the chart geometry, and the screen — plus three small edits: `Recorder` gains a streaming mode, `tune.py` stops discarding the raw window position, and the learner shell routes calibrated speakers to the tuner instead of a placeholder. The server already names the vowel; nothing in this phase decides what a number means.

**Tech Stack:** Vite + vanilla TypeScript, `@mediapipe/tasks-vision` for landmarks, native `WebSocket` and `AudioWorklet`. FastAPI + parselmouth unchanged apart from three lines.

**Spec:** `docs/plans/2026-12-22-live-tuner-phase3b-design.md`

## Global Constraints

- **Never commit.** The user commits; the implementer does not. Every task ends by reporting what changed and stopping. Do not run `git commit`, `git add -A`, or `git push` under any circumstance, **including when a sub-skill's template says to.** Steps below that would normally end in a commit end in a report instead.
- **No analysis in TypeScript.** Praat owns formants, `lips.py` owns geometry, `quality.py` owns plausibility, `targets.py` owns placement. The browser renders numbers the server computed. The only values TypeScript derives are pixel coordinates.
- **Do not import `lipMetrics()` from `face.ts`.** It mirrors `lips.py` for the console's live display. The tuner reads `tick.lip.metrics` instead. The phase 3a plan already named this as a pattern not to extend.
- **One clock, never restarted.** A single `performance.now()` baseline stamps face and audio frames for the life of the page. `RunningMode.VIDEO` requires strictly increasing timestamps for a `FaceLandmarker`'s life, and `push_audio` rejects a non-monotonic `t_ms`.
- **House style:** monospace, warm paper (`--bg #f5f1e8`), square corners (there is a catch-all `border-radius: 0`), 1px hairlines at low alpha, one rust accent (`#a8402f`) for active state only, lowercase letterspaced section heads, `[ bracket ]` buttons, ASCII furniture. Identifiers keep their case: `F1`, `jawOpen`. No `prefers-color-scheme` block.
- **A trailing space inside a unicode escape is eaten as the escape's terminator.** Use literal glyphs in CSS `content`, not escapes.
- **Python is `research/.venv`** (3.12). Run scripts as `research\.venv\Scripts\python.exe research\scripts\<name>.py`.
- **Values are never clamped.** A learner past their own calibrated corner is real information; clamping hides a mis-set ceiling behind a plausible dot.

## Planning refinement from the spec

The spec placed the geometry at `web/src/learn/vowelspace.ts`. This plan puts it at **`web/src/vowelspace.ts`** instead, and refactors `ipachart.ts` to import from it.

Reason: `ipachart.ts` already contains `TRAPEZOID`, `frontX()` and `BACK_X`. Leaving them there and writing a second copy under `learn/` would be two implementations of one geometry — the exact failure mode the spec's own "no second implementation" rule exists to prevent. Moving them up to a shared module gives the console's chart and the learner's tuner one definition. This does not cross the learner/console boundary: the rule is that `src/learn/` imports nothing from `src/tabs/`, and `src/vowelspace.ts` is not in `src/tabs/`.

## File Structure

| file | status | responsibility |
|---|---|---|
| `web/src/vowelspace.ts` | create | Trapezoid constants and `place()` / `unplace()`. Pure math, no DOM. |
| `web/scripts/check-vowelspace.mjs` | create | Asserts absolute orientation. Prints `[PASS]`. |
| `web/src/ipachart.ts` | modify | Import the geometry instead of defining it. |
| `web/package.json` | modify | Add the `check` script. |
| `research/scripts/tune.py` | modify | Put the raw window position in the tick. |
| `research/scripts/test_tune_server.py` | modify | Assert the new field. |
| `web/src/audio.ts` | modify | `Recorder.streamWindows()`. |
| `web/src/learn/socket.ts` | create | The `/ws/tune` client. Protocol only, no DOM. |
| `web/src/learn/tuner.ts` | create | The screen. Owns camera and microphone. |
| `web/src/learn/main.ts` | modify | Route calibrated speakers to the tuner. |
| `web/src/style.css` | modify | Tuner classes. |
| `.gitignore` | modify | Ignore `web/.check/`. |

---

### Task 1: The vowel space geometry

The only genuinely tricky code in this phase, and the one place a bug is invisible. Done first because everything draws through it.

**Files:**
- Create: `web/src/vowelspace.ts`
- Create: `web/scripts/check-vowelspace.mjs`
- Modify: `web/src/ipachart.ts:19-26` (remove the local constants, import them)
- Modify: `web/package.json` (add `check` script)
- Modify: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `TRAPEZOID: string`, `Y_CLOSE: 50`, `Y_OPEN: 650`, `BACK_X: 900`
  - `frontX(y: number): number`
  - `place(height: number, frontness: number): { x: number; y: number }`
  - `unplace(x: number, y: number): { height: number; frontness: number }`

- [ ] **Step 1: Add the check script entry and the ignore rule**

In `web/package.json`, add to `scripts`:

```json
    "check": "tsc src/vowelspace.ts --outDir .check --module es2022 --target es2022 --moduleResolution bundler && node scripts/check-vowelspace.mjs",
```

Append to `.gitignore`:

```
# tsc output for the geometry check, regenerated by `npm run check`
web/.check/
```

- [ ] **Step 2: Write the failing check**

Create `web/scripts/check-vowelspace.mjs`. Note what this does *not* do: it does not treat `place → unplace` round-tripping as proof of orientation. An inversion that cancels in both directions survives a round-trip untouched — that is `test_placement.py`'s lesson, and it is why every assertion below names an absolute position.

```js
// Absolute-orientation check for the vowel space geometry.
//
// Round-tripping place() through unplace() cannot catch an inverted axis: the
// inversion cancels. So every assertion here names a position on the drawn
// chart - top, bottom, front edge, back edge - and the round-trip is only a
// secondary arithmetic check.
//
// Target coordinates are targets_for("male") from targets.py. They are
// speaker-independent: the row is normalised by its own corners.

import { place, unplace, frontX, Y_CLOSE, Y_OPEN, BACK_X } from "../.check/vowelspace.js";

const T = {
  i: [0.0, 1.0],      y: [0.0, 0.7917],    u: [0.1429, 0.0],
  e: [0.1429, 0.9167], "ø": [0.2857, 0.5], o: [0.2857, 0.0417],
  "ɛ": [0.4286, 0.7083], "œ": [0.5714, 0.5], "ɔ": [0.7143, 0.1667],
};

let ok = true;
const near = (a, b, tol = 1e-9) => Math.abs(a - b) < tol;
const check = (name, good) => {
  ok = ok && Boolean(good);
  console.log(`  ${name.padEnd(46)} ${good ? "OK" : "<-- WRONG"}`);
};

const p = Object.fromEntries(
  Object.entries(T).map(([v, [h, f]]) => [v, place(h, f)]));

// Absolute corners. /i/ is the close front corner of the trapezoid itself.
check("/i/ sits on the top edge", near(p.i.y, Y_CLOSE));
check("/i/ sits on the front edge", near(p.i.x, frontX(Y_CLOSE)));
check("/u/ sits on the back edge", near(p.u.x, BACK_X));
check("height 1 reaches the bottom edge", near(place(1, 0).y, Y_OPEN));

// Orientation, stated as directions a reader could check on a screenshot.
check("front is left of back", p.i.x < p.u.x);
check("close is above open", p.i.y < p["ɔ"].y);
check("/ɔ/ is lower-right of /i/", p["ɔ"].x > p.i.x && p["ɔ"].y > p.i.y);
check("/e/ is below /i/", p.e.y > p.i.y);
check("/y/ is between /i/ and /u/", p.y.x > p.i.x && p.y.x < p.u.x);

// The trapezoid is not a rectangle: the front edge slants inward as the jaw
// opens, so an open front vowel must sit right of a close front vowel. A
// bilinear map over the bounding box gets this wrong and puts /u/ outside.
check("front edge slants inward with height",
      frontX(Y_OPEN) > frontX(Y_CLOSE));
check("fully-front at open is right of fully-front at close",
      place(1, 1).x > place(0, 1).x);
check("every target is inside the trapezoid",
      Object.values(p).every((q) => q.x >= frontX(q.y) - 1e-9 && q.x <= BACK_X + 1e-9));

// Not clamped: past your own corner must leave the shape.
check("height past 1 falls below the bottom edge", place(1.5, 0.5).y > Y_OPEN);
check("frontness past 1 passes the front edge",
      place(0.5, 1.5).x < frontX(place(0.5, 1.5).y));

// Secondary only - see the header.
let worst = 0;
for (const [h, f] of Object.values(T)) {
  const q = place(h, f);
  const back = unplace(q.x, q.y);
  worst = Math.max(worst, Math.abs(back.height - h), Math.abs(back.frontness - f));
}
check(`round-trip error ${worst.toExponential(1)} under 1e-9`, worst < 1e-9);

console.log(ok ? "\n[PASS] vowel space geometry validated"
               : "\n[FAIL] vowel space geometry wrong");
process.exit(ok ? 0 : 1);
```

- [ ] **Step 3: Run it to confirm it fails**

```powershell
cd web; npm run check
```

Expected: FAIL — `tsc` errors with `File 'src/vowelspace.ts' not found.`

- [ ] **Step 4: Write the geometry**

Create `web/src/vowelspace.ts`. The constants are moved verbatim from `ipachart.ts`, comments included, because they are not arbitrary — the two interior horizontals start exactly where the front-edge formula lands.

```ts
// The IPA vowel quadrilateral's coordinate system.
//
// Shared by the console's chart and the learner's tuner so there is one
// geometry rather than two that can drift. The path is the one from Wikimedia
// Commons' Blank_vowel_trapezoid.svg, kept verbatim so every vowel sits at its
// true cardinal position:
//
//   M100,50 H900 V650 H500 z   M500,50 700,650   M233.333,250 H900   M366.667,450 H900
//
// Back edge vertical at x=900; front edge slanting inward as the jaw opens;
// four height levels evenly spaced in y. The two interior horizontals begin at
// x=233.333 and x=366.667, which is exactly where the front-edge formula lands
// at y=250 and y=450 - so the cell positions and the drawn chart cannot drift
// apart.

export const TRAPEZOID =
  "M100,50H900V650H500zM500,50 700,650M233.333,250H900M366.667,450H900";

export const Y_CLOSE = 50;
export const Y_OPEN = 650;
export const BACK_X = 900;

/** The front edge slants inward as the jaw opens. */
export const frontX = (y: number) => 100 + (400 / 600) * (y - Y_CLOSE);

export interface Point { x: number; y: number }

/** Normalised (height, frontness) -> chart coordinates.
 *
 * height    0 = as close as this speaker gets, 1 = as open as their /a/
 * frontness 0 = as back as their /u/,          1 = as front as their /i/
 *
 * x interpolates per row between the back edge and the front edge *at that
 * height*. The shape is a trapezoid, so a bilinear map over the bounding box
 * would place a back vowel outside it.
 *
 * SVG y grows downward, which is already what a height axis wants: close at
 * the top, open at the bottom. Inverting it turns the chart upside down.
 *
 * Deliberately not clamped, matching normalise() in targets.py - a speaker who
 * went past their own calibrated corner has produced real information, and
 * clamping would hide a mis-set Praat ceiling behind a plausible dot.
 */
export function place(height: number, frontness: number): Point {
  const y = Y_CLOSE + height * (Y_OPEN - Y_CLOSE);
  return { x: BACK_X + frontness * (frontX(y) - BACK_X), y };
}

/** The inverse of place(). Not a proof of its orientation - see
 *  scripts/check-vowelspace.mjs. */
export function unplace(x: number, y: number): { height: number; frontness: number } {
  const height = (y - Y_CLOSE) / (Y_OPEN - Y_CLOSE);
  return { height, frontness: (x - BACK_X) / (frontX(y) - BACK_X) };
}
```

- [ ] **Step 5: Run the check**

```powershell
cd web; npm run check
```

Expected: every line `OK`, then `[PASS] vowel space geometry validated`.

- [ ] **Step 6: Point `ipachart.ts` at the shared geometry**

In `web/src/ipachart.ts`, delete the local `TRAPEZOID`, `frontX` and `BACK_X` definitions (the block at lines 19–26, keeping `LEVEL`), and add the import at the top of the file:

```ts
import { TRAPEZOID, BACK_X, frontX } from "./vowelspace";
```

Replace the now-removed header comment paragraph about the path with a one-line pointer, since the explanation moved:

```ts
// The IPA vowel quadrilateral, shaded by classifier confidence. The trapezoid's
// geometry lives in vowelspace.ts, shared with the learner's tuner.
```

- [ ] **Step 7: Confirm the console chart is unchanged**

```powershell
cd web; npm run build
```

Expected: exit 0.

```powershell
research\.venv\Scripts\python.exe research\server\app.py
```

Then in another shell:

```powershell
chrome --headless=new --virtual-time-budget=8000 --window-size=1500,1180 --screenshot=sep.png http://127.0.0.1:8420/#separation
```

Open `sep.png`. Expected: the vowel chart renders exactly as before — `/i/` top-left, `/u/` top-right, trapezoid narrowing downward. A refactor that moved constants must change nothing visually.

- [ ] **Step 8: Report and stop**

Report: files changed, the `npm run check` output, and confirmation the separation chart is visually unchanged. **Do not commit.**

---

### Task 2: The raw window position on the wire

**Files:**
- Modify: `research/scripts/tune.py:301-318` (the tick dict in `push_audio`)
- Modify: `research/scripts/test_tune_server.py:165-180` (the assertion list in `check_socket`)

**Interfaces:**
- Consumes: nothing.
- Produces: tick field `raw: {height: number, frontness: number} | null`, used by Task 5's trail.

- [ ] **Step 1: Add the failing assertion**

In `research/scripts/test_tune_server.py`, inside `check_socket`, add two entries to the existing `for name, good in [...]` list (the one that currently ends with `("rounding present", ...)`):

```python
            ("raw window position present",
             last["raw"] is not None
             and set(last["raw"]) == {"height", "frontness"}),
            # The aura is a median over the trail, so on a held vowel the raw
            # window sits near it without being identical. Checking both exist
            # and agree to 0.2 catches a field wired to the wrong source.
            ("raw agrees with the aura on a held vowel",
             abs(last["raw"]["frontness"] - last["position"]["frontness"]) < 0.2),
```

And after the existing silence assertion (`"silence reports unvoiced and flagged"`), add:

```python
        # A rejected window must not offer a position to plot. Estimate.height
        # is None whenever the estimate was discarded, so the browser cannot
        # draw a measurement the analysis refused to assert.
        good = quiet["raw"] is None
        ok &= good
        print(f"  {'silence asserts no raw position':48s} "
              f"{'OK' if good else quiet}")
```

- [ ] **Step 2: Run it to confirm it fails**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
```

Expected: FAIL — `KeyError: 'raw'`.

- [ ] **Step 3: Add the field**

In `research/scripts/tune.py`, in the dict returned by `push_audio`, insert after the `"position"` entry:

```python
            # The aura centre is what the label is named from; this is the
            # single window behind it, so the browser can draw the scatter
            # without normalising F1/F2 itself - which would be a second
            # implementation of normalise() in TypeScript.
            "raw": (None if est.height is None else
                    {"height": round(est.height, 4),
                     "frontness": round(est.frontness, 4)}),
```

- [ ] **Step 4: Run the test**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
```

Expected: `[PASS] tuner server validated`, with the three new lines reading `OK`.

- [ ] **Step 5: Run the other headless checks**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_tune.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
```

Expected: both `[PASS]`.

- [ ] **Step 6: Report and stop**

Report the test output. **Do not commit.**

---

### Task 3: `Recorder` gains a streaming mode

**Files:**
- Modify: `web/src/audio.ts` (inside `class Recorder`)

**Interfaces:**
- Consumes: nothing.
- Produces: `Recorder.streamWindows(onWindow: (tMs: number, pcm: Float32Array) => void, startMs: number): () => void`

- [ ] **Step 1: Add the streaming fields**

In `web/src/audio.ts`, add to `class Recorder`'s private fields, beside `collecting`:

```ts
  private ring: Float32Array[] = [];
  private ringLen = 0;
  private streamTo: ((tMs: number, pcm: Float32Array) => void) | null = null;
  private emittedUpTo = 0;   // samples already covered by an emitted window
  private streamStartMs = 0;
```

- [ ] **Step 2: Feed the ring from the worklet**

In `open()`, replace the existing `onmessage` handler:

```ts
    this.node.port.onmessage = (e) => {
      if (this.collecting) this.blocks.push(e.data as Float32Array);
    };
```

with one that also feeds the stream. The two paths are independent on purpose: the console records takes, the learner streams, and neither should disturb the other.

```ts
    this.node.port.onmessage = (e) => {
      const block = e.data as Float32Array;
      if (this.collecting) this.blocks.push(block);
      if (this.streamTo) this.pushStream(block);
    };
```

- [ ] **Step 3: Write the windowing**

Add these methods to `Recorder`:

```ts
  /** Streams fixed windows for the live tuner.
   *
   * WINDOW_S of audio every HOP_S, so successive windows overlap - the server
   * medians them into the aura, and a gap would make the trail stutter.
   *
   * `startMs` is the page clock reading that corresponds to the first sample,
   * passed in rather than read here so the caller's face frames and audio
   * frames share one baseline. The timestamp handed to onWindow is the
   * window's START, and it is derived from a sample count rather than from
   * the wall clock: a clock read per window would drift against the audio and
   * eventually go non-monotonic, which the server rejects.
   */
  streamWindows(onWindow: (tMs: number, pcm: Float32Array) => void,
                startMs: number): () => void {
    const sr = this.sampleRate;
    this.windowSamples = Math.round(0.400 * sr);
    this.hopSamples = Math.round(0.125 * sr);
    this.ring = [];
    this.ringLen = 0;
    this.emittedUpTo = 0;
    this.streamStartMs = startMs;
    this.streamTo = onWindow;
    return () => { this.streamTo = null; this.ring = []; this.ringLen = 0; };
  }

  private pushStream(block: Float32Array): void {
    this.ring.push(block);
    this.ringLen += block.length;

    // Emit every hop that is now fully covered. A slow frame can deliver more
    // than one hop's worth at once, so this is a loop, not an if.
    while (this.ringLen - this.emittedUpTo >= this.windowSamples) {
      const win = new Float32Array(this.windowSamples);
      let need = this.windowSamples, at = 0, skip = this.emittedUpTo;
      for (const b of this.ring) {
        if (skip >= b.length) { skip -= b.length; continue; }
        const take = Math.min(need, b.length - skip);
        win.set(b.subarray(skip, skip + take), at);
        at += take; need -= take; skip = 0;
        if (need === 0) break;
      }
      const tMs = this.streamStartMs
                + Math.round((this.emittedUpTo / this.sampleRate) * 1000);
      this.streamTo?.(tMs, win);
      this.emittedUpTo += this.hopSamples;

      // Drop blocks wholly behind the next window so the ring stays bounded.
      while (this.ring.length && this.ring[0]!.length <= this.emittedUpTo) {
        const gone = this.ring.shift()!;
        this.ringLen -= gone.length;
        this.emittedUpTo -= gone.length;
      }
    }
  }
```

Add the two sizing fields beside the others:

```ts
  private windowSamples = 0;
  private hopSamples = 0;
```

- [ ] **Step 4: Release the stream on close**

In `close()`, add beside `this.collecting = false;`:

```ts
    this.streamTo = null;
    this.ring = [];
    this.ringLen = 0;
```

- [ ] **Step 5: Typecheck**

```powershell
cd web; npm run build
```

Expected: exit 0.

- [ ] **Step 6: Confirm the console's recorder still works**

Start the server, open `http://127.0.0.1:8420/console` (or `/` if Task 1 of the home-page plan has not run), go to the **check** tab, record 3 s of a held vowel. Expected: formants come back as before. The streaming path must not have disturbed take recording.

- [ ] **Step 7: Report and stop**

Report the build result and the recorder confirmation. **Do not commit.**

---

### Task 4: The socket client

**Files:**
- Create: `web/src/learn/socket.ts`

**Interfaces:**
- Consumes: `Recorder.streamWindows()` from Task 3; the `raw` field from Task 2.
- Produces:
  - `interface Tick` — the fields listed below
  - `interface Ready { row: string; targets: Record<string, {height: number; frontness: number}>; requiredIndices: number[]; windowS: number; hopS: number }`
  - `class TuneSocket` with `open(speaker, sampleRate): Promise<Ready>`, `sendFace(f)`, `sendAudio(tMs, pcm)`, `close()`, and the callbacks `onTick`, `onStale`, `onError`, `onClose`

- [ ] **Step 1: Write the module**

Create `web/src/learn/socket.ts`:

```ts
// The /ws/tune client. Protocol only - it owns framing and nothing else.
//
// A socket module that also decides what to put on screen is two modules, so
// stale frames, errors and closes are surfaced to the caller rather than
// handled here.

export interface Tick {
  type: "tick";
  t: number;
  voiced: boolean;
  f0: number | null;
  F1: number | null;
  F2: number | null;
  F3: number | null;
  flags: string[];
  position: { height: number; frontness: number } | null;
  raw: { height: number; frontness: number } | null;
  spread: { radius: number; n: number;
            iqrHeight: number | null; iqrFrontness: number | null };
  nearest: { vowel: string; dist: number } | null;
  lip: {
    metrics: Record<string, number | null> | null;
    rounding: number | null;
    ageMs: number | null;
    n: number;
  };
}

export interface Ready {
  row: string;
  targets: Record<string, { height: number; frontness: number }>;
  requiredIndices: number[];
  windowS: number;
  hopS: number;
  maxFormant: number;
}

export interface FaceFrame {
  t: number;
  w: number;
  h: number;
  points: Record<number, [number, number]>;
  blendshapes: Record<string, number>;
}

export class TuneSocket {
  private sock: WebSocket | null = null;

  onTick: (t: Tick) => void = () => {};
  /** A stale frame means the client's clock went backwards - a bug, not a
   *  learner mistake, so the caller shows it differently from an error. */
  onStale: (t: number, lastT: number) => void = () => {};
  onError: (code: string, message: string) => void = () => {};
  onClose: (code: number) => void = () => {};

  /** Resolves on the server's `ready`, rejects if it refuses the speaker. */
  open(speaker: string, sampleRate: number): Promise<Ready> {
    return new Promise((resolve, reject) => {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${location.host}/ws/tune?speaker=${encodeURIComponent(speaker)}`;
      const sock = new WebSocket(url);
      sock.binaryType = "arraybuffer";
      this.sock = sock;
      let ready = false;

      sock.onopen = () => sock.send(JSON.stringify({ type: "hello", sampleRate }));

      sock.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string);
        if (msg.type === "ready") { ready = true; resolve(msg as Ready); return; }
        if (msg.type === "tick") { this.onTick(msg as Tick); return; }
        if (msg.type === "stale") { this.onStale(msg.t, msg.lastT); return; }
        if (msg.type === "error") {
          // Before `ready` an error is fatal - most often not-calibrated,
          // which the server follows with a 1008 close.
          if (!ready) reject(new Error(msg.message ?? msg.code));
          else this.onError(msg.code, msg.message ?? msg.code);
        }
      };

      sock.onerror = () => { if (!ready) reject(new Error("socket failed")); };
      sock.onclose = (ev) => {
        this.sock = null;
        if (!ready) reject(new Error(`socket closed (${ev.code})`));
        else this.onClose(ev.code);
      };
    });
  }

  sendFace(f: FaceFrame): void {
    if (this.sock?.readyState === WebSocket.OPEN) {
      this.sock.send(JSON.stringify({ type: "face", ...f }));
    }
  }

  /** <uint32 t_ms> then float32 PCM, little-endian, matching AUDIO_HEADER. */
  sendAudio(tMs: number, pcm: Float32Array): void {
    if (this.sock?.readyState !== WebSocket.OPEN) return;
    const buf = new ArrayBuffer(4 + pcm.byteLength);
    new DataView(buf).setUint32(0, tMs, true);
    new Float32Array(buf, 4).set(pcm);
    this.sock.send(buf);
  }

  close(): void {
    const s = this.sock;
    this.sock = null;
    s?.close();
  }
}
```

- [ ] **Step 2: Typecheck**

```powershell
cd web; npm run build
```

Expected: exit 0.

- [ ] **Step 3: Exercise it against the real server without a microphone**

The socket client can be driven from a recorded WAV, so the wire format is proven before any hardware is involved. Create `web/scripts/replay-take.mjs`:

```js
// Replays a recorded take through /ws/tune at the real hop rate, so the wire
// format is proven without a microphone. The expected vowel is whatever the
// filename says - tokens are named <ipa>_<word>_<take>.wav.

import { readFileSync } from "node:fs";

const [, , wavPath, speaker] = process.argv;
if (!wavPath || !speaker) {
  console.error("usage: node scripts/replay-take.mjs <file.wav> <speaker>");
  process.exit(2);
}

// Minimal 16-bit PCM WAV reader - these files are written by encodeWav().
const buf = readFileSync(wavPath);
const sr = buf.readUInt32LE(24);
const pcm = new Float32Array((buf.length - 44) / 2);
for (let i = 0; i < pcm.length; i++) pcm[i] = buf.readInt16LE(44 + i * 2) / 32768;

const win = Math.round(0.4 * sr), hop = Math.round(0.125 * sr);
const sock = new WebSocket(
  `ws://127.0.0.1:8420/ws/tune?speaker=${encodeURIComponent(speaker)}`);
sock.binaryType = "arraybuffer";

sock.onopen = () => sock.send(JSON.stringify({ type: "hello", sampleRate: sr }));
sock.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.type === "ready") {
    for (let at = 0, k = 0; at + win <= pcm.length; at += hop, k++) {
      const t = Math.round((at / sr) * 1000);
      const b = new ArrayBuffer(4 + win * 4);
      new DataView(b).setUint32(0, t, true);
      new Float32Array(b, 4).set(pcm.subarray(at, at + win));
      sock.send(b);
    }
  } else if (m.type === "tick") {
    console.log(`t=${String(m.t).padStart(5)}  voiced=${m.voiced}`,
                `F1=${m.F1}  F2=${m.F2}`,
                `raw=${m.raw ? m.raw.frontness.toFixed(3) : "-"}`,
                `-> ${m.nearest ? m.nearest.vowel : "-"}`);
  } else {
    console.log(m);
  }
};
```

Run it against a known token:

```powershell
research\.venv\Scripts\python.exe research\server\app.py
```

then:

```powershell
cd web; node scripts/replay-take.mjs ../research/recordings/20261219-104934_jaxon2/i_si_01.wav jaxon
```

Expected: a line per hop, `voiced=true`, a populated `raw`, and `-> i` on the later ticks once the trail fills. If it names something other than `/i/`, stop — that is a real finding about the calibration, not a bug in this task, and it should be reported rather than worked around.

- [ ] **Step 4: Report and stop**

Report the replay output verbatim, including which vowel it named. **Do not commit.**

---

### Task 5: The tuner screen

**Files:**
- Create: `web/src/learn/tuner.ts`
- Modify: `web/src/learn/main.ts` (replace `renderReady`'s body with a route to the tuner)
- Modify: `web/src/style.css`

**Interfaces:**
- Consumes: `place()` from Task 1, `Recorder.streamWindows()` from Task 3, `TuneSocket`/`Tick`/`Ready` from Task 4, and `Screen`/`LearnContext` from `web/src/learn/main.ts`.
- Produces: `renderTuner: Screen`

- [ ] **Step 1: Add the styles**

Append to `web/src/style.css`, above the existing `.rail-sep` block:

```css
/* --- tuner --------------------------------------------------------------- */
.tuner-grid { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 18px; }
@media (max-width: 900px) { .tuner-grid { grid-template-columns: minmax(0, 1fr); } }

.tuner-said { text-align: center; padding: 10px 0 2px; }
.tuner-letter {
  display: block; font-size: 64px; line-height: 1.1; color: var(--ink);
}
.tuner-letter.idle { color: var(--faint); }
.tuner-gloss {
  display: block; font-size: 11px; color: var(--faint);
  text-transform: lowercase; letter-spacing: 0.06em;
}

/* The aura median. Rust is the one accent and this is the thing to look at. */
.tuner-dot { fill: var(--accent); }
.tuner-dot.idle { fill: var(--faint); }
/* Raw windows behind it - opacity is set per node as the trail ages. */
.tuner-speck { fill: var(--accent); }
.tuner-target { fill: none; stroke: var(--rule); stroke-width: 1; }
.tuner-target-label { font-size: 22px; fill: var(--muted); text-anchor: middle; }

.meter { margin-bottom: 9px; }
.meter-head {
  display: flex; justify-content: space-between;
  font-size: 11px; color: var(--faint);
  text-transform: lowercase; letter-spacing: 0.04em;
}
.meter-track { height: 6px; background: var(--surface-2); border: 1px solid var(--rule); }
.meter-fill { height: 100%; background: var(--accent); }
/* A stale camera greys the meters rather than zeroing them: a zeroed meter
   reads as a closed mouth, which is a claim the tool does not have. */
.meter.stale .meter-fill { background: var(--faint); }
.meter.stale .meter-head { color: var(--faint); opacity: 0.6; }
```

- [ ] **Step 2: Write the screen**

Create `web/src/learn/tuner.ts`:

```ts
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
import { place, TRAPEZOID } from "../vowelspace";
import { TuneSocket, type Tick, type Ready } from "./socket";
import type { Screen } from "./main";

const GLOSS: Record<string, string> = {
  i: "close front", y: "close front rounded", u: "close back rounded",
  e: "close-mid front", "ø": "close-mid front rounded", o: "close-mid back rounded",
  "ɛ": "open-mid front", "œ": "open-mid front rounded", "ɔ": "open-mid back rounded",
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
      <video id="vid" playsinline muted style="display:none"></video>
    </div>`;

  const $ = <T extends HTMLElement = HTMLElement>(id: string) =>
    host.querySelector<T>(`#${id}`)!;

  // --- the chart, drawn once ------------------------------------------------
  const svg = svgEl("svg", {
    class: "chart", viewBox: "-40 -30 1000 740",
    role: "img", "aria-label": "your position in your own vowel space",
  });
  svg.appendChild(svgEl("path", { d: TRAPEZOID, fill: "none",
                                  stroke: "var(--rule)", "stroke-width": 1 }));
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

  function drawTargets(ready: Ready) {
    for (const [v, p] of Object.entries(ready.targets)) {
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

    drawTargets(ready);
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
      const f = sampleFrame(res, ready.requiredIndices, ["mouthPucker", "mouthFunnel", "jawOpen"]);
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
```

- [ ] **Step 3: Route to it**

In `web/src/learn/main.ts`:

Add the import beside the others:

```ts
import { renderTuner } from "./tuner";
```

Add `recalibrate` to `LearnContext`, since the tuner needs the shell's forced-screen flag and must not own it:

```ts
export interface LearnContext {
  speaker: string;
  state: CalibrationState;
  setStatus(text: string, kind?: "" | "ok" | "bad"): void;
  /** Re-read the server's calibration state and re-route. */
  refresh(): Promise<void>;
  /** Send this speaker back to the calibration screen. */
  recalibrate(): void;
}
```

Update `makeContext`:

```ts
function makeContext(speaker: string, state: CalibrationState): LearnContext {
  return {
    speaker, state, setStatus, refresh: route,
    recalibrate: () => { forceCalibrate = true; void route(); },
  };
}
```

Delete the whole `renderReady` placeholder constant and point the route at the tuner. Replace:

```ts
  teardown = renderReady(main, ctx);
```

with:

```ts
  teardown = renderTuner(main, ctx);
```

- [ ] **Step 4: Build**

```powershell
cd web; npm run build
```

Expected: exit 0. If `tsc` reports `renderReady` is declared but never read, the placeholder was not fully deleted.

- [ ] **Step 5: Drive it for real**

```powershell
research\.venv\Scripts\python.exe research\server\app.py
```

Open `http://127.0.0.1:8420/learn`, allow camera and microphone, and hold `/i/`, then `/a/`, then `/u/`.

Expected: the letter changes, the dot moves to the matching region, specks trail behind it, the lip meters move, and `F1`/`F2` update. Going quiet dims the dot without moving it.

- [ ] **Step 6: Check the reconnect path**

With the tuner open and working, stop the server (Ctrl+C in its shell) and watch the page.

Expected: the status goes bad, `[ reconnect ]` appears, and the chart keeps its last dot rather than clearing.

Restart the server, click `[ reconnect ]`, and speak again.

Expected: status returns to `listening` and ticks resume. Critically, **no `stale` status appears** — the page clock kept running across the drop, which is what the server expects. A `clock went backwards` message here means `t0` was reset somewhere it should not have been.

- [ ] **Step 7: Check the teardown releases the hardware**

Click **recalibrate**. Expected: the browser's camera/microphone indicator goes out. A screen that keeps the camera after it is gone is the bug this convention exists to prevent.

- [ ] **Step 8: Report and stop**

Report which vowels named correctly and which did not — especially `/œ/`, which is expected to fail. **Do not commit.**

---

### Task 6: Verification pass

**Files:**
- Modify: `CLAUDE.md` (the `/learn` paragraph and the verifying-changes block)

- [ ] **Step 1: Screenshot the tuner**

With the server running:

```powershell
chrome --headless=new --window-size=1500,1180 --screenshot=tuner.png http://127.0.0.1:8420/learn
```

Headless Chrome has no camera or microphone, so this renders the screen's resting state. Open `tuner.png` and confirm: the trapezoid is the right way up (close at the top, front at the left), the nine target rings sit where the chart's cells would be, the letter reads `—`, the meters are greyed, and the house style holds — paper ground, square corners, one rust accent.

- [ ] **Step 2: Run every documented check**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_formants.py
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_tune.py
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
cd web; npm run check; npm run build
```

Expected: five `[PASS]` lines, `[PASS] vowel space geometry validated`, and a build exiting 0.

- [ ] **Step 3: Confirm the learner boundary still holds**

```powershell
grep -rn "tabs/" web/src/learn/
```

Expected: only the comment in `main.ts`, no import.

- [ ] **Step 4: Document it**

In `CLAUDE.md`, replace the last sentence of the `/learn` paragraph with:

```
`/learn` carries the calibration screen and the tuner. The tuner streams
landmarks and 400 ms PCM windows over `/ws/tune` and renders what comes back;
the vowel it names comes from acoustics alone, and the lip meters are a second
channel shown beside it rather than part of the verdict.
```

Add to the verifying-changes block, beside the existing checks:

```
cd web; npm run check                                          # vowel space geometry
```

Add to **Known traps**:

```
- **`lip_wh_ratio` falls as the lips round.** A meter wired straight to it
  shows rounding as emptiness. The tuner inverts it; anything else reading it
  must too.
```

- [ ] **Step 5: Report and stop**

Report all check output and attach the screenshot path. **Do not commit** — hand the full diff to the user.

---

## Done when

- A calibrated speaker opens `/learn`, speaks, and the letter and dot track the vowel.
- The dot sits inside the trapezoid for all nine targets, and out-of-range input leaves the shape rather than being clamped.
- Cutting the camera greys the lip meters and leaves the acoustic half working.
- Leaving the screen releases camera and microphone.
- `npm run build` exits 0, `npm run check` prints `[PASS]`, all five Python checks print `[PASS]`.
- `grep -rn "tabs/" web/src/learn/` finds no import.
- The screenshot matches the house style and the chart is the right way up.

## Expected failures, which are findings and not bugs

- **`/œ/` will be mislabelled.** It placed 0 for 6 on 2026-12-22 even against the speaker's own box. Report it; do not tune anything to hide it.
- **`/ɔ/` will read as `/o/`.** 6 of 6 under both boxes, unexplained.
- **`/e/` may read as `/ø/`.** The speaker's `/i/` corner is 2291 Hz against `/e/` tokens at 1836, so calibrating on isolated extreme vowels builds a box wider than running speech. The tuner showing this directly is the cheapest way to study it.
