# Learner-facing pronunciation instrument (`/learn`)

Design, 2026-12-20. Status: approved for planning.

## What it is for

One thing: **telling a learner which of their two possible mistakes they just made.**

An English speaker missing `/œ/` makes one of two errors — lips rounded but tongue
too far back, or tongue right but lips unrounded. The two sound similar and feel
identical from the inside, and neither signal alone separates them. That is the
premise of the whole project; this app is that premise made usable. Every element
on screen serves those two lines of feedback, and anything that does not is out.

Not a lesson, not a course, not a score. An instrument you practise in front of.

## The loop

1. **Set up** — live camera with a dashed target lip shape behind your own lips, so
   rounding can be fixed before you commit. Lips are worth showing live because you
   can see them and consciously move them.
2. **Say it** — aura moves live on the vowel chart while you hold the vowel.
3. **Read where it landed** — aura against a plain black dot at the target.
4. **Read which half failed** — "lips rounded, good / tongue too far back."
5. **Compare against your last attempt** — a grey ghost aura of the previous try.

Step 5 carries more weight than its cost suggests. A learner's real question is never
"how good was that," it is **"was that better?"** One attempt against a target says
little; two attempts against each other say whether the thing you just tried helped.

## Visual design

Settled against rendered mockups; the screens are in
`.superpowers/brainstorm/*/content/`.

- **Target = a plain black dot.** It is a known point.
- **Production = an aura**, a soft rust radial gradient. It is a cloud because it
  genuinely is one — the measurement has real frame-to-frame spread.
- **Aura centre** = the **median** of the estimates in the trail window (~1 s), so one
  bad formant estimate moves it very little. **Aura radius** is proportional to the
  **spread of those same estimates** (interquartile range, mapped to chart units and
  clamped), i.e. how steadily the vowel is being held.
- **Aura fades out when nothing voiced is being measured**, rather than flinging
  itself somewhere nonsensical on silence or a consonant.
- **Rounding is a separate 1-D needle** below the camera, with the target as a black
  dot on its track. The chart's plane is already spent on tongue position, and
  overloading the aura's size with a second meaning fights the meaning it already has.
- **In tune** = the aura closes over the dot and covers it. No green, no tick, no
  chime — a second accent colour would break the one-accent rule in `CLAUDE.md`.
- Ghost of the previous attempt is drawn in ink at low alpha, never in the accent.

UI refinement is explicitly deferred. The layout is adequate, not final.

### Known layout problem, unresolved

The camera panel and the chart compete for attention and a learner cannot watch both
while speaking. Likely answer: camera dominates during setup and shrinks once voicing
starts, handing the screen to the chart. Deferred with the rest of the UI work.

## Why the aura moving in real time is sound

Live acoustic feedback was initially argued against here, on the grounds that a learner
cannot consciously steer a formant and that 0.4 s windows are jittery enough that a
live display animates noise and dresses it as information.

The aura design answers that objection rather than dodging it. **Spread means
steadiness**, so an uncertain measurement renders as a vague cloud instead of a
confident dot in the wrong place. Noise appears *as* vagueness. Combined with the
voicing gate, the display degrades honestly: when there is little to say, it says
little. That is what makes continuous acoustic feedback defensible, and it is the
reason this specific aura semantics was chosen over encoding rounding in its size.

## Architecture

### Placement

A separate `/learn` route with its own shell, inside the existing Vite project.
Shares `face.ts`, `audio.ts`, `api.ts`, `style.css` and the trapezoid geometry from
`ipachart.ts`. Imports nothing from `web/src/tabs/` — a learner never sees an F-ratio
or a flagged token. This keeps the research/product line `CLAUDE.md` draws without a
second copy of the capture stack, which is exactly the drift the project warns about.

### The live channel

A WebSocket, `/ws/tune`, carrying both signals on one connection:

| direction | payload | rate |
|---|---|---|
| browser → server | lip landmark frames (the indices `lips.py` needs) | ~15 Hz |
| browser → server | audio window, 400 ms of PCM on a 125 ms hop | ~8 Hz |
| server → browser | `{F1,F2,F3, lip_metrics, rounding, position, spread, voiced}` | per tick |

Windows overlap heavily (400 ms on a 125 ms hop), so motion reads as smooth rather
than stepped, and each estimate is computed over enough signal to be meaningful.

**Praat and `lips.py` remain the only implementations.** The socket exists precisely
so no analysis has to be reimplemented in TypeScript. The browser forwards what it
already captured and renders what comes back; it computes nothing.

parselmouth on 6400 samples is low single-digit milliseconds, so 8 Hz over loopback
is not the bottleneck — rendering is.

### Two window lengths, one function

The socket analyses 400 ms windows for responsiveness. A *kept* take re-runs the
identical `formants()` over the full held vowel for an authoritative number. Same
function, two window sizes — not two code paths, and not two sources of truth.

## Calibration

**Required before the instrument can place anything.** The trapezoid is articulatory;
formants are acoustic; the translation between them is per-speaker. A deep voice and a
high voice producing the same vowel yield substantially different numbers.

The learner says **`/i/`, `/a/`, `/u/`** once — roughly ten seconds — fixing the
extremes of their personal vowel space. Targets are then placed inside *that* box.

`/a/` is not among the nine vowels under study, but it is the low corner and the
normalisation does not work without it. `test_formants.py` already covers it.

Calibration is per speaker, not per session, and is stored alongside the existing
per-speaker Praat ceiling in `speakers.json`.

## Reference targets

Hybrid, per decision:

- **Acoustic target: published French formant values**, normalised into the learner's
  calibrated space. External ground truth, so the acoustic half is not circular.
- **Lip target: learned from recorded takes**, because `mouthPucker` is a
  MediaPipe-specific blendshape with no published equivalent.

### Both sides are normalised by their own corners

The reference table is normalised by the reference's own `/i a u/` and the learner by
theirs; comparison happens in that shared normalised space. Normalising the reference
by its own corners must return each vowel to its published position — that is a test,
not an assumption.

### The numbers must be sourced, the relationships must hold

Specific formant values are to be taken from a cited published source during
implementation (Gendrot & Adda-Decker; Calliope) and **not** from memory. What is
certain in advance, and what `test_targets.py` must enforce whatever the numbers turn
out to be, are the ordering invariants that encode the premise:

- F2 of each front rounded vowel sits **between** its front unrounded and back rounded
  partners — `F2(/i/) > F2(/y/) > F2(/u/)`, and likewise for `/e ø o/`, `/ɛ œ ɔ/`.
- F1 increases from close to open within each column.
- The three minimal sets hold tongue height roughly constant, so F1 is similar across
  each row.

If a sourced table violates these, the table is wrong or mis-transcribed.

## Known weak spot

The lip half's notion of "correct" is learned from takes labelled by **intent** — what
the speaker was aiming for — not by achievement. It therefore inherits the circularity
the acoustic half avoids: it can report consistency, not correctness.

This is accepted, with reasoning: **"how rounded are these lips" is nearly a yes/no
question** and survives imperfect labels. "Which of these nine vowels is this" does not,
which is visible in the current leave-one-out numbers, where `/œ/` is never correct.
Easy question on imperfect data is fine; hard question on imperfect data is the problem
milestone 1 is already stuck on.

**Mitigation, outside this spec:** a single near-native speaker recorded through the
existing Record tab would firm up the lip model more than any amount of work in this
app. Recommended independently of this build.

## Failure modes

| failure | behaviour |
|---|---|
| not voiced (silence, consonant, breath) | aura fades out; no position asserted |
| Praat finds no formants | treated as unvoiced |
| F1/F2 outside the plausible ranges `quality.py` defines | estimate discarded, aura blooms rather than lying |
| wrong per-speaker ceiling → F2 reported as F3 | guarded by the range check above; otherwise the aura lands in the wrong half of the chart with no warning |
| face lost | lip needle greys out and the camera panel says so; the acoustic aura continues |
| not yet calibrated | instrument refuses to open and routes to calibration |
| socket drops | aura freezes, visibly dimmed, and reconnects |

Two traps from `CLAUDE.md` that bite this design specifically:

1. **The landmarker needs strictly increasing timestamps for the life of the
   instance.** A tuner session is long-lived, so the clock threads through the whole
   session and must never reset between utterances.
2. **The Praat ceiling is per-voice.** Wrong ceiling renumbers formants silently.

## Recording

**Keep-on-demand only.** Nothing persists unless the learner presses keep.

A kept take lands in `research/recordings/<session>/` with the existing `tokens.csv`
columns plus `source=learn`, so `extract_features.py` and the notebook pick it up
unchanged — exactly how web takes already work. A kept take with a locked target is,
by construction, a labelled research token.

Recordings remain git-ignored. Faces and voices, as ever.

## Testing

Per `CLAUDE.md`: analysis is proven on data before it is trusted.

- **`test_targets.py`** — no hardware. Normalising the reference by its own corners
  returns each vowel to its published position; the ordering invariants above hold;
  a synthetic learner calibration maps targets into sane chart coordinates.
- **End-to-end on synthetic vowels** — `test_formants.py` already synthesises vowels
  with known formants. Feeding a synthetic `/i/` through calibration, normalisation and
  placement must land the aura in the `/i/` cell. This is the check that catches an
  inverted or transposed axis, which is a mistake this project has made before.
- **Headless screenshot of `/learn`** — the documented `chrome --headless=new
  --screenshot` route, because looking at a picture is what caught the vowel chart
  rendering upside down.
- **`npm run build`** typechecks.

No TypeScript/Python cross-check is needed here, because no analysis is implemented
twice — which is the point of the socket.

## Build order

This is more than one implementation plan's worth. Three phases, each independently
verifiable, each leaving the repo working:

**Phase 1 — targets and calibration (no UI).** `targets.py`, the sourced reference
table, normalisation, `test_targets.py`, the synthetic end-to-end check, and
calibration storage in `speakers.json`. Entirely headless and testable. If the
ordering invariants or the synthetic placement check fail here, nothing downstream is
worth building, which is why this goes first.

**Phase 2 — the live channel.** `/ws/tune`, the voicing gate, the range guards, the
monotonic clock. Exercisable without a browser by driving the socket with synthetic
audio and landmark JSON, the same way the existing API path was validated.

**Phase 3 — the `/learn` route.** Shell, calibration screen, aura rendering, ghost,
rounding needle, verdict lines, keep-on-demand. The headless screenshot check lands
here.

Each phase gets its own plan. This spec covers all three.

## Out of scope

Lessons, progressions, unlocks, streaks, scores, accounts, multi-user anything.
Consonants. The four open vowels. Any model heavier than the current one — `torch`
stays uninstalled until milestone 1's question is actually answered.

## Decision log

Recorded because several of these reversed during design.

| decision | outcome |
|---|---|
| What is "correct"? | Hybrid: published formants + lip model learned from takes |
| Feedback timing | Live for both channels — reversed twice, settled by the user |
| Unit of practice | Free practice, open mic; no prompting |
| Declaring intent | Optional locked target; nearest vowel named when none locked |
| The needle | Bullseye on the trapezoid, not 1-D needles |
| Glyph roles | Aura = production, black dot = target (user's inversion) |
| Aura spread means | Steadiness, not rounding |
| Placement | Separate `/learn` route, shared code |
| Recording | Keep-on-demand only |

## Carried forward to Phase 1's successor

- **No test places a learner's vowel box against a different reference row's
  targets** — which is precisely what `pick_reference` + `targets_for` +
  `nearest` do together on Phase 2's first real connection. Every Phase 1
  assertion draws its corners from the same row whose targets it compares
  against. Deferred knowingly: a *synthetic* learner box is an affine transform
  of the reference box and so cancels by construction, meaning such a test
  checks wiring rather than science. The science — whether speaker differences
  in Hz really are linear, which is Gerstman normalisation's load-bearing
  assumption — needs a second real voice, which is already this project's
  known blocker. **Phase 2's first task.**
- **`test_placement.py` covers the male row only.** The female row has no
  end-to-end coverage because `FILLERS` is fixed at `(2600, 3500, 4500)` and
  female `/i/`'s F2 of 2400 collides with the first filler. The fix is per-row
  fillers, not silence.
