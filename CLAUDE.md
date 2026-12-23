# CLAUDE.md

## Goal

A French pronunciation feedback tool that combines **webcam lip tracking** with
**audio analysis**. Target users are **English speakers with some French**.

The contrast that matters is the front rounded set `/y ø œ/`: English has no
front rounded vowel, so learners substitute `/u o ɔ/` (rounded, tongue too far
back) or `/i e ɛ/` (right tongue, lips unrounded). The first error is visible at
the lips, the second is audible in F2. Using both signals is the whole premise —
either one alone confuses the two failure modes.

**The first milestone is research, not an app.** Its single question: do
hand-built lip features and formants separate the nine vowels well enough to
build feedback on? Everything in `research/` exists to answer that. `web/` holds
a *research console* for driving those tools from a browser — it is not the
learner-facing product, which stays unbuilt until the question is answered.

## Structure

```
research/            Python 3.11/3.12 in research/.venv
  scripts/           small, single-purpose CLI scripts
  server/app.py      FastAPI backend for the web console (localhost only)
  notebooks/         analysis; scripts do the work, notebooks do the looking
  recordings/        raw audio+video, GIT-IGNORED
  features/          extracted CSVs, committed
  models/            .task bundles, git-ignored (fetch_models.py re-downloads)
web/                 Vite + TypeScript + @mediapipe/tasks-vision research console
start-console.cmd    double-click launcher (builds web on first run, serves :8420)
```

`research/scripts/lips.py` is the shared module — landmark indices, lip geometry,
formant extraction. Anything used by more than one script belongs there, so the
check script, the recorder, the extractor and the notebook all compute features
identically.

## The web console

A local UI so the tools can be driven without typing commands. The split is the
point and must hold:

- **The browser captures.** Camera, microphone, live landmarking with
  `@mediapipe/tasks-vision` — the same `.task` bundle Python uses, served from
  `/api/model` so there is one copy on disk.
- **Python analyses.** Praat/parselmouth stays the only formant implementation;
  `lips.py` stays the only lip-geometry implementation. The browser ships the
  landmark coordinates it computed, and the server scores them through
  `lip_metrics()`. Never reimplement an analysis in TypeScript — two
  implementations will disagree and quietly corrupt the research.
- **Web takes are ordinary takes.** They land in `research/recordings/<session>/`
  with the same `tokens.csv` columns, plus `landmarks` and `source=web`.
  `extract_features.py` prefers the landmark JSON when present and falls back to
  decoding video otherwise, so both capture paths produce comparable rows and
  the notebook needs no changes.

The learner instrument adds one more channel, `/ws/tune`: the browser sends
landmark frames as JSON and 400 ms PCM windows as binary (`<uint32 t_ms>` then
float32), and the server answers each audio frame with a placement. The same
split holds — the browser captures and renders, `tune.py` decides what the
numbers mean, and `lips.py`/`quality.py`/`targets.py` remain the only
implementations of geometry, plausibility and placement. `test_tune_server.py`
drives the whole socket in-process with no browser and no port.

`/learn` is the learner instrument, a second Vite entry (`learn.html` →
`src/learn/`) with its own shell. It shares `api.ts`, `audio.ts` and
`style.css` with the console and imports nothing from `src/tabs/` — a learner
never sees an F-ratio or a flagged token. It refuses to open until the speaker
has a stored `/i a u/` calibration, which is what the calibration screen
collects. What counts as a usable calibration is `set_calibration`'s business
alone; the screen shows the server's refusal verbatim rather than forming a
second opinion.

`/learn` carries the calibration screen and the tuner. The tuner streams
landmarks and 400 ms PCM windows over `/ws/tune` and renders what comes back;
the vowel it names comes from acoustics alone, and the lip meters are a second
channel shown beside it rather than part of the verdict. `?speaker=<name>`
overrides the remembered speaker, which is also what makes the learner screens
screenshottable - headless Chrome has no localStorage.

Frontend conventions: vanilla TypeScript, no framework, one file per tab, each
tab returns a teardown that releases camera and microphone.

## Design system

The house style, taken from `staranimation` and `ascii-editor`. Match it; do not
reach for a generic dashboard look.

- **Monospace for everything**, prose included — the system stack
  (`ui-monospace, SFMono-Regular, Menlo, Consolas`), never a webfont, so the
  console stays offline-capable.
- **Warm paper ground**, never a cold grey. `--bg #f5f1e8`, `--surface #fffdf8`,
  ink `#1a1a1a`, muted `#666`, faint `#8e887c`.
- **Square corners everywhere.** There is a catch-all `border-radius: 0` in
  `style.css`; do not add a radius anywhere, charts included.
- **1px hairline rules at low alpha** (`--rule`) instead of borders-plus-shadow.
  No box-shadows on inline chrome.
- **One accent**, rust `#a8402f`, used for active state and emphasis only —
  never decoratively.
- **Section heads lowercase and letterspaced**, small, not bold and large. `h1`
  carries a `──` prefix. **Identifiers are never lowercased**: `F1` and
  `jawOpen` are names, so table headers keep their case.
- **Bracket buttons** — `[ label ]`, drawn with `::before`/`::after`.
- **ASCII furniture** where a rule or a bullet is wanted: `──`, `·`, `→`, `■`.
- **Light only, on purpose.** Both reference apps are paper. Everything is
  painted explicitly so the browser's dark mode cannot bleed through; do not add
  a `prefers-color-scheme` block.

Chart colours are the three categorical slots in `style.css`, validated
all-pairs against the paper surface (worst CVD ΔE 14.2, normal-vision 20.6) with
slot 2 being the house rust. Shape and direct labels carry identity as well, so
nothing depends on colour alone. Re-run the validator if these ever change.

A CSS caveat that bit once: **a trailing space inside a unicode escape is eaten
as the escape's terminator**, so `content: "\2500\2500 "` renders with no gap.
Use literal glyphs in `content`, not escapes.

## Rules

1. **Explain choices briefly.** A comment saying *why* a constant or an approach
   was picked, not what the line does. One or two lines, at the point of the
   decision. Known-wrong defaults and non-obvious constraints are worth
   recording — e.g. why the Praat ceiling is 5500, why timestamps have to stay
   monotonic. Do not write essays.
2. **Keep scripts small.** One job per script, a `main()`, argparse for options,
   and a clear PASS/FAIL or file-written result. If a script is growing a second
   responsibility, split it or move the shared part into `lips.py`.
3. **Never commit recordings.** They are faces and voices — personal data — and
   they are large. `research/recordings/` is git-ignored and stays that way.
   Extracted features (CSVs) are what travel with the repo. If an analysis needs
   raw media to be reproducible, say so; do not quietly commit it.

## Environment

- Python **3.12** in `research/.venv`. MediaPipe ships no wheels for 3.13+, so
  do not "upgrade" the venv to a newer interpreter.
- `torch` and `transformers` are deliberately **not** installed. Milestone 1 is
  testing whether simple features suffice. Adding a model before that question
  is answered defeats the point of asking it.
- Jupyter: use the `ipa-coach` kernel. `python -m jupyter ...` can dispatch to a
  globally installed `jupyter-*` binary on PATH, so notebooks will happily run
  against the wrong interpreter unless the kernel is named explicitly.

## Known traps

These cost real debugging time; do not rediscover them.

- **`cap.get(cv2.CAP_PROP_FPS)` returns `-1.0`** on this machine's DSHOW webcam.
  `-1` is truthy, so the common `cap.get(...) or 30.0` idiom passes `-1` to
  `VideoWriter`, which then writes a **0-byte file with no error**. Use
  `lips.measure_fps(cap)`, which validates the reported value and otherwise
  times real frames.
- **Always read the real frame size back** from a captured frame rather than
  trusting `CAP_PROP_FRAME_WIDTH/HEIGHT`. A camera may refuse the requested
  mode, and a `VideoWriter` whose size disagrees with the frames also writes an
  empty file.
- **`RunningMode.VIDEO` requires strictly increasing timestamps** for the life of
  a `FaceLandmarker`. Tokens sharing one instance must continue the clock, not
  restart at zero — see the `ts_base_ms` threading in `extract_features.py`.
- **`df.where(pd.notna(df), None)` does not produce JSON-safe nulls.** On a float
  column pandas coerces that `None` straight back to `NaN`, and `json.dumps`
  then rejects it. Sanitise per value — see `api_features` in `server/app.py`.
- **SVG y grows downward, which is already what an F1 axis wants.** Inverting it
  turns the vowel chart upside down. The acoustic chart flips x only.
- **Praat's formant ceiling shifts formant numbering.** Too high a ceiling (or a
  signal with fewer formants than the LPC order expects) inserts a spurious
  formant, so the real F2 is reported as F3. 5500 Hz suits a higher voice,
  5000 Hz a low one. `test_formants.py` guards this.
  **Synthetic audio cannot stage it.** A five-formant synthesis gives the Burg
  fit exactly the poles it expects, so male `/u/` and `/o/` measure correctly
  at both 5000 and 5500 Hz — the trap only bites a real voice. Test the range
  guard against out-of-range values directly; a test that claims to catch a
  wrong ceiling on synthesised vowels passes vacuously.
- **The ceiling moves the rounded vowels and leaves the rest alone.** Measured
  on 54 real tokens at both 5000 and 5500 Hz: the unrounded front vowels barely
  budge (`/i/` -1 Hz on F2, `/e/` -4, `/ɛ/` -10) while the rounded ones shift
  hard - `/u/` +225, `/œ/` +389, `/ø/` +110. F3 rises with the ceiling rather
  than collapsing onto the old F2, so this is five Burg poles spread over a
  wider band rather than a cleanly spurious formant; the size is what matters.
  **A calibration and the tokens it normalises must come from the same
  ceiling.** A 5500 box over 5000 data displaces `/œ/` further than the gap
  between neighbouring vowels, which is an artifact that looks exactly like a
  learner error.
- **Calliope's reference `/ɛ/` is internally inconsistent.** Its male:female F1
  ratio is 1.44 (450 vs 650) where most vowels sit near 1.1–1.15 — `/e/` is
  elevated at 1.29 and `/u/` is exactly 1.00, so "every other vowel" overstates
  it — and the two published rows therefore disagree by 0.32 after
  normalisation on that vowel alone. The same check against the paper's
  measured table agrees to 0.10, so the method is sound and the source is not.
  **Which row is wrong is now established: the female one.** Normalising each
  row by its own corners and testing every vowel against that row's own
  `i`→`a` chord puts female `/ɛ/` 0.153 outside the triangle of the speaker it
  was measured from; male `/ɛ/` sits inside. A value outside its own
  speaker's triangle is unreachable by anyone normalised into that row, which
  is what made `/ɛ/` impossible on the live tuner. `targets.CORRECTIONS`
  overrides it to F1 520, restoring the row's own 1.10-1.15 male:female
  ratio. **`REFERENCE` still carries 650 exactly as published** and
  `test_targets.check_published_values_intact` fails if anyone folds the
  correction into the table - do not do that, and do not drop the correction
  to make the old cross-row exemption necessary again.
- **A route declared after `app.mount("/", StaticFiles(...))` never matches.**
  The mount at the bottom of `server/app.py` is a catch-all and routes are
  tried in declaration order, so an endpoint added below it 404s with no
  warning. Add endpoints above the mount.
- **`lip_wh_ratio` falls as the lips round.** A meter wired straight to it
  shows rounding as emptiness. The tuner inverts it; anything else reading it
  must too.
- **A whisper can pass the voicing gate if its F2 is low.** Praat's pitch
  track finds periodicity in noise whose energy sits low: synthetic whispered
  `/i/` scores 0.00 and `/u/` 0.46, but whispered `/ɔ/` reaches 0.86 and is
  accepted. The range guard cannot help — a whisper's formants are the real
  ones — so a whispered open-back vowel gets placed. Lowering
  `VOICED_FRACTION_MIN` would not fix it and would cost the honest rejections.
- **`normalise()` pins three corners, not two ranges.** Scaling F1 and F2 as
  independent ranges pins `/i/` and `/u/` - both close vowels - and `/a/`'s
  height, but leaves `/a/`'s **frontness** free. A real speaker's `/a/` sat at
  frontness 0.172 against the target's 0.452, a 0.280 drift where neighbouring
  targets are 0.25 apart: the open end of the chart was displaced by more than
  a whole vowel. A fronted `/a/` was then misnamed: on that speaker's box
  against the female row, F1 750 / F2 1700 came back `/ɔ/`. It is the *less*
  open productions that break — at F1 904, `/a/`'s own calibration value,
  height alone still wins it whatever F2 does, so a probe fixed at the corner
  hides the fault entirely. It is now the
  affine map onto the row's own `/i a u/`, which is the same map on a row's own
  table and differs only for a speaker whose triangle is a different *shape*.
  The two published rows cannot exercise that - their `/a/` frontness agrees to
  0.077 - which is why `check_cross_row` passed throughout. `normalise_table()`
  is still the two-range scaling and is **not** interchangeable: it establishes
  the canonical space, `normalise()` maps into it.

## Verifying changes

```powershell
python research\scripts\test_formants.py                       # no hardware
python research\scripts\test_targets.py                        # no hardware
python research\scripts\test_placement.py                      # no hardware
python research\scripts\test_tune.py                           # no hardware
python research\scripts\test_tune_server.py                    # no hardware
python research\scripts\check_setup.py --frames 60 --no-show   # camera only
python research\scripts\check_setup.py                         # full, interactive
cd web; npm run build                                          # also typechecks
cd web; npm run check                                          # vowel space geometry
chrome --headless=new --window-size=1500,1180 --screenshot=out.png http://127.0.0.1:8420/learn
```

The console's API can be exercised without a browser by POSTing a WAV plus
synthetic landmark JSON to `/api/formants` and `/api/tokens`; that is how the web
path was shown to produce the same numbers as the CLI path. When no browser
automation is available, headless Chrome renders a tab and surfaces JS errors:

```powershell
chrome --headless=new --virtual-time-budget=8000 --dump-dom http://127.0.0.1:8420/#separation
chrome --headless=new --window-size=1500,1180 --screenshot=out.png http://127.0.0.1:8420/#separation
```

Analysis code should be proven on data before it is trusted: the notebook was
validated against a synthetic feature CSV before any real session existed, which
is how a silent `sum()` bug in the F-ratio got caught. The same bug class was
caught again in the TypeScript F-ratio by checking that it ranks features in the
same order as the Python one. Prefer that to eyeballing a plot — and do look at
a screenshot, which is what caught the vowel chart rendering upside down.
