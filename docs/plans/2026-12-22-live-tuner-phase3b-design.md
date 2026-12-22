# Live Tuner — Phase 3b Design Spec

> A design spec, not an implementation plan. The plan is written from this
> document afterwards.

**Goal:** Speak into the machine and watch it name the vowel. A `/learn` screen
that streams microphone and mouth to `/ws/tune` and renders, at 8 Hz, which of
the nine vowels the speaker is producing and where they sit in their own vowel
space.

**Status of the premise:** On 2026-12-22, placing the 54 recorded tokens
against jaxon's measured box instead of the published male row moved the
rounded vowels from 10/36 to 18/36 (`/y/` 3→6, `/ø/` 3→5, `/o/` 1→3) and broke
the unrounded ones (`/e/` 5→0, all five landing on `/ø/`). `/œ/` stayed 0/6
under both boxes. **Acoustics alone will mislabel `/œ/` in this instrument, and
the design must not hide that.**

## Source data

### Verified before designing

- `/ws/tune` is implemented and tested. `test_tune_server.py` drives the whole
  socket in-process, with no browser and no port, and passes.
- Each tick already carries `voiced`, `f0`, `F1`, `F2`, `F3`, `flags`,
  `position` (the aura centre), `spread`, `nearest` (`{vowel, dist}`) and
  `lip`. **The server already names the vowel.** Nothing in this phase decides
  what a number means.
- `tune.Estimate` already holds per-window `height`/`frontness`; `push_audio`
  computes them and then drops them from the tick.
- `lip_metrics()` returns `lip_width_norm`, `lip_height_norm`,
  `lip_aperture_norm`, `lip_wh_ratio`, `interocular_px`.
  `BLENDSHAPES_OF_INTEREST` is `("mouthPucker", "mouthFunnel", "jawOpen")`.
- `WINDOW_S` 0.400, `HOP_S` 0.125, `TRAIL_S` 1.0, `SPREAD_GAIN` 1.0.
- `Recorder` in `web/src/audio.ts` opens the mic once, runs an AudioWorklet and
  accumulates blocks for a WAV. It has no streaming mode.
- `ipachart.ts` places discrete cells from a `probs` record. It has no
  continuous coordinate mapping.
- `renderReady` in `web/src/learn/main.ts` is a placeholder that says the tuner
  is not built. It is what this phase replaces.

### Decided during design

- The mouth does **not** vote. The letter is named from acoustics; lip metrics
  render beside it as their own channel, labelled as such.
- The chart shows a continuous dot, not shaded cells.
- The solid dot is the aura median; recent raw windows trail behind it faintly.
- Pure mirror. No target practice, no saved takes, no verdict text.

## Architecture

Three new units and three small edits. Each has one job and a stated
dependency.

```
web/src/audio.ts          EDIT   Recorder gains a streaming mode
web/src/learn/socket.ts   NEW    the /ws/tune client, no DOM
web/src/learn/vowelspace.ts NEW  (height, frontness) <-> (x, y)
web/src/learn/tuner.ts    NEW    the screen
web/src/learn/main.ts     EDIT   route calibrated speakers to the tuner
research/scripts/tune.py  EDIT   put the raw window position in the tick
```

**No analysis moves into TypeScript.** The lip meters read `tick.lip.metrics`,
which `lips.py` produced. `face.ts`'s `lipMetrics()` is not imported here — the
phase 3a plan already named it as a pattern not to extend. The only numbers
this phase derives in the browser are pixel coordinates.

### `Recorder` gains a streaming mode

Extended rather than duplicated: `audio.ts` is shared on purpose, and a second
`getUserMedia` implementation would drift from the first the same way a second
formant implementation would. The existing take-recording path is untouched.

```ts
stream(onWindow: (t_ms: number, pcm: Float32Array) => void): () => void
```

Accumulates worklet blocks into a `WINDOW_S` ring and fires every `HOP_S` with
the window's **start** timestamp on the page clock. Returns a stop function.
Collecting for a WAV and streaming are independent; the console never calls
this.

### `socket.ts`

Owns the wire protocol and nothing else. Opens `/ws/tune?speaker=`, sends
`hello`, resolves on `ready`, then accepts `sendFace()` and `sendAudio()` and
emits typed ticks. Surfaces `stale`, `error` and close codes to its caller
rather than handling them — a socket module that decides what to show on screen
is two modules.

Binary framing is `<uint32 t_ms>` then float32 PCM, little-endian, matching
`AUDIO_HEADER`.

### `vowelspace.ts`

The continuous geometry, and the only genuinely tricky code in this phase.

```ts
place(height: number, frontness: number): { x: number; y: number }
unplace(x: number, y: number): { height: number; frontness: number }
```

Two failure modes, neither of which announces itself:

- **The trapezoid is not a rectangle.** Its back edge is shorter than its front
  edge, so `x` interpolates per row between the front and back edges *at that
  height*. Bilinear interpolation over the bounding box puts `/u/` outside the
  shape, and it looks plausible until `/ɔ/` floats in white space.
- **Orientation cannot be proven by round-tripping.** This is
  `test_placement.py`'s lesson: an inversion that cancels in both directions is
  invisible to a `place → unplace` test. SVG y grows downward, which is already
  what a height axis wants — height 0 (close) at the top, 1 (open) at the
  bottom; frontness 1 (front) at the left, 0 (back) at the right. CLAUDE.md
  records this axis being inverted once already.

Values are deliberately not clamped, matching `normalise()`: a learner who goes
past their own calibrated corner has produced real information, and clamping
would hide a mis-set ceiling behind a plausible dot.

### `tuner.ts`

The screen. Opens camera and microphone, draws the chart once, moves the dot on
each tick, and returns a teardown that releases both devices — the learner
shell's convention, and the reason a screen owns its hardware rather than the
shell doing so.

## Data flow

```
camera ~15 Hz  -> sampleFrame()      -> socket.sendFace({t, w, h, points, blendshapes})
mic     8 Hz   -> Recorder.stream()  -> socket.sendAudio(t, pcm)
                                             |
                                        server: tune.py
                                             |
                                        tick -> dot, letter, meters
```

Face frames carry only `REQUIRED_INDICES`, not all 478 landmarks — the existing
contract, so the browser and Python score the same geometry.

### One clock, never restarted

A single `performance.now()` baseline, taken when the screen mounts, stamps
both face and audio frames for the life of the page. Not per-connection, not
per-utterance. Two documented traps converge here:

- `RunningMode.VIDEO` requires strictly increasing timestamps for the life of a
  `FaceLandmarker`.
- `push_audio` returns `None` on a non-monotonic `t_ms`, and the server replies
  `stale` rather than dropping it.

A reconnect deliberately keeps the browser's clock running. The server's
docstring says this is the correct direction: a continuing clock is accepted, a
restarted one is rejected.

## The one server change

`push_audio` already computes the current window's normalised position and
discards it. Add it to the tick:

```python
"raw": (None if est.height is None else
        {"height": round(est.height, 4), "frontness": round(est.frontness, 4)}),
```

`Estimate.height` is `None` whenever the window was rejected, so a discarded
measurement is structurally unplottable — the browser cannot draw a point the
analysis refused to assert. This is why the trail reads `raw` rather than
normalising `F1`/`F2` itself, which would be a second implementation of
`normalise()` in TypeScript.

## Rendering

The chart is built **once**: trapezoid, nine target marks from the `ready`
message, direct labels. Each tick moves a dot and rewrites three text nodes. No
SVG rebuild at 8 Hz.

| element | source | behaviour |
|---|---|---|
| letter | `tick.nearest.vowel` | large; `—` when absent |
| solid dot | `tick.position` | the aura median, so dot and letter can never disagree |
| faint specks | last 8 `tick.raw` | fading; absent ones simply not drawn |
| rounding meter | `tick.lip.metrics.lip_wh_ratio` | **inverted** — the ratio falls as the lips round, so a fuller meter must mean more rounding |
| aperture meter | `tick.lip.metrics.lip_aperture_norm` | greyed when `lip.ageMs` is stale |

Both meters grey out when `lip.ageMs` is stale. The rounding meter's inversion
is called out because `lip_metrics()`'s docstring says rounded vowels show a
*small* width/height ratio — rendering it directly would show rounding as
emptiness.
| F1 / F2 | `tick.F1`, `tick.F2` | raw Hz, small |

The lip meters are visibly a **second channel**, not part of the verdict. Given
the `/œ/` result, a learner reading one number would read the wrong one.

### Error and empty states

| state | shown |
|---|---|
| not voiced | dot dims and holds its last position, letter `—`. A normal state, not an error. |
| `stale` tick | status line only. Indicates a clock bug, not a learner mistake. |
| camera stops | meters grey out via `lip.ageMs`; the acoustic half keeps working. |
| socket closes | status goes bad, a `[ reconnect ]` button appears; the chart holds its last frame. |
| `not-calibrated` (1008) | route back to the calibration screen with the server's message verbatim. |

A stale camera greying the meters rather than zeroing them matters: zeroed
meters read as a closed mouth, which is a measurement claim the tool does not
have.

## Testing

- **`test_tune_server.py`** gains an assertion for the new `raw` field — it
  already drives the socket in-process with no browser and no port. No new
  server-side test file.
- **`vowelspace.ts` quadrant check.** Assert the nine targets land in the right
  quadrants: `/i/` upper-left, `/u/` upper-right, `/a/` bottom, `/ɔ/`
  lower-right. Round-tripping is *not* accepted as proof of orientation.
- **Screenshot.** Headless Chrome against the tuner with a synthetic tick
  injected. CLAUDE.md is explicit that this is what caught the vowel chart
  rendering upside down.
- **Socket client without hardware.** Replay a recorded WAV from
  `research/recordings/` through `sendAudio()` at the real hop rate. Same code
  path, no microphone, and the expected vowel is known from `tokens.csv`.

## Done when

- A calibrated speaker opens `/learn`, sees the tuner, speaks, and the letter
  and dot track the vowel.
- The dot sits inside the trapezoid for all nine targets and for out-of-range
  input it sits outside it rather than being clamped.
- Cutting the camera greys the lip meters and leaves the acoustic half working.
- Leaving the screen releases camera and microphone — verified by the browser's
  recording indicator going out.
- `npm run build` exits 0; all five headless Python checks print `[PASS]`.
- `grep -rn "tabs/" web/src/learn/` finds no import.
- A screenshot matches the house style.

## Explicitly out of scope

Cut during design, recorded so they are not quietly reintroduced:

- Aiming at a chosen target vowel, and any "close enough" threshold.
- Saving takes from the tuner.
- Per-vowel rounding targets and the rounding needle. `tune.py` deliberately
  leaves `rounding` a raw blendshape rather than putting an unsourced number on
  the wire; that stands.
- Written verdicts. Today's `/œ/` result says the feedback logic is not
  justified yet.
- Retuning `SPREAD_GAIN` against the drawn aura. Carried forward — the measured
  radius is 0.046–0.048 median over 54 real tokens, and the gain is 1.0 by
  default rather than by judgement.

## Open questions, carried forward

- **`/œ/` is unplaceable acoustically.** This instrument will mislabel it. The
  lip model that would fix it must be learned from takes labelled by intent,
  which is not the same as takes verified correct.
- **`/ɔ/` reads as `/o/` 6 times out of 6** under both boxes. Unexplained, and
  not a calibration artifact.
- **Calibrating on isolated extreme vowels builds a box wider than running
  speech.** jaxon's `/i/` corner is 2291 Hz against `/e/` tokens at 1836, which
  is why `/e/` normalised onto `/ø/`. The tuner will show this directly, which
  is the cheapest way to study it.
- **jaxon's stored box is at ceiling 5500 while both recording sessions used
  5000.** The ceiling moves `/u/` by 225 Hz and `/œ/` by 389 Hz, so a box and
  its data must come from the same one.
