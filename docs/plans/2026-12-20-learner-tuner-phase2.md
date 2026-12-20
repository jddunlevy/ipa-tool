# Learner Tuner Phase 2 — The Live Channel Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A WebSocket, `/ws/tune`, that turns a stream of 400 ms audio windows and lip-landmark frames into per-tick vowel placements — gated on voicing, guarded on plausibility, ordered by a monotonic clock — drivable end to end without a browser.

**Architecture:** `research/scripts/tune.py` owns the meaning: one window in, one estimate out; a trail window reducing estimates to an aura centre and spread; a session object holding the speaker's calibration and the clock. `research/server/app.py` owns the wire and no arithmetic. Nothing re-implements an analysis — formants come from `lips.formants()`, voicing from a new `lips.voicing()`, plausibility from `quality.absolute_flags()`, placement from `targets.normalise()` / `nearest()`.

**Tech Stack:** Python 3.12 in `research/.venv`, FastAPI + `uvicorn[standard]` (its `websockets` 17.4 is already installed), parselmouth/Praat, numpy. No new dependencies. Headless tests use `starlette.testclient.TestClient`, which drives WebSockets in-process without a running server and — verified in this venv — without `httpx` installed.

## Global Constraints

- **Never commit.** The user commits; the implementer does not. Every task ends by reporting what changed and stopping. Do not run `git commit`, `git add -A`, or `git push` under any circumstance, including when a sub-skill's template says to.
- Python **3.12** in `research/.venv`, invoked explicitly as `research\.venv\Scripts\python.exe`. MediaPipe ships no wheels for 3.13+, so the venv is not to be "upgraded".
- **No new dependencies.** `torch`/`transformers` stay uninstalled. `pytest` is **not** installed and is not to be installed: this project's tests are standalone scripts with a `main()` that prints `[PASS]`/`[FAIL]` and returns an exit code. Match that convention exactly — no pytest idioms, no `assert`-only tests.
- **One implementation per analysis.** Praat/parselmouth is the only formant *and pitch* implementation; `lips.py` is the only lip-geometry implementation; `quality.py` is the only definition of an implausible formant. A second copy in TypeScript or in `tune.py` is the drift `CLAUDE.md` forbids.
- **`research/speakers.json` must end byte-identical to its committed state.** Tests needing a speaker patch `speakers.SPEAKERS_PATH` to a temp file *before* importing `app`. Verify with `git diff --exit-code research/speakers.json`.
- Every script that prints IPA starts with `sys.stdout.reconfigure(encoding="utf-8")`. The console codepage here is cp1252 and `/ɛ/` kills an unconfigured script.
- Comments say **why**, one or two lines, at the point of the decision. No essays.
- Recordings are never committed. `research/recordings/` stays git-ignored.

---

## Source data

The spec is `docs/superpowers/specs/2026-12-20-learner-tuner-design.md`; Phase 1's plan, including its recorded deviations, is `docs/plans/2026-12-20-learner-tuner-phase1.md`. Phase 1 shipped `targets.py` (`REFERENCE`, `corners_of`, `normalise`, `normalise_table`, `pick_reference`, `targets_for`, `nearest`), `speakers.py` (`set_ceiling`, `ceiling_for`, `set_calibration`, `calibration_for`) and the tests `test_targets.py` / `test_placement.py`.

### Verified before planning

Every constant below was measured in this venv before being written down. A plan that invents thresholds reproduces the exact bug class `CLAUDE.md` warns about — a test that passes vacuously.

**The voicing gate separates cleanly at Praat's default pitch floor/ceiling (75/600 Hz), on 400 ms windows:**

| signal | peak | voiced fraction | f0 |
|---|---|---|---|
| synthesised vowel, f0 120 | 0.900 | **1.00** | 120.3 |
| synthesised vowel, f0 220 | 0.900 | **1.00** | 222.2 |
| white noise | 1.170 | **0.00** | — |
| quiet hiss | 0.020 | **0.00** | — |
| digital silence | 0.000 | **0.00** | — |

The gap is the entire range, so `VOICED_FRACTION_MIN = 0.5` is a midpoint, not a tuned threshold. Energy alone could not do this: the white noise is *louder* than either vowel, which is why the gate is a pitch track and not an RMS comparison.

**Cost per tick:** pitch 0.7–2.2 ms, formants 2.6–4.7 ms — about 7 ms worst case against a 125 ms hop. Two `parselmouth.Sound` constructions per tick is the price of not duplicating `formants()`, and it is affordable.

**Real frame-to-frame spread,** measured by sliding 400 ms windows on a 125 ms hop across six tokens from `20261219-104934_jaxon2`: every window voiced at 1.00, F1 IQR 2–34 Hz, F2 IQR 8–69 Hz. Against a male-ish F1 span of ~400 Hz and F2 span of ~1200 Hz that is **0.005–0.085 in normalised height and 0.007–0.058 in normalised frontness** — the empirical basis for the aura radius constants in Task 3.

**The synthetic path cannot demonstrate the ceiling trap.** Male `/u/` (350/850) and `/o/` (400/900) synthesised with five formants measure correctly at *both* 5000 and 5500 Hz — no renumbering, no flags. The trap is real on a real voice (it cost the first session's `/u/` and `/o/`), but a 5-pole synthetic signal gives the Burg fit exactly the poles it expects. **Do not write a test claiming the socket catches a wrong ceiling on synthetic audio.** The range guard is tested against values that are genuinely out of range instead.

**The spec's reason for the female row's missing coverage is wrong.** It states that female `/i/`'s F2 of 2400 collides with the first filler at 2600. It does not: synthesising the whole female row with the existing `FILLERS = (2600, 3500, 4500)` recovers every F2 to within 1% and identifies all nine vowels, at both 5000 and 5500 Hz. The real obstacle is the axis-margin assertion — female `/ɔ/` sits 0.142 from the height midline against a `MARGIN` of 0.15. Task 1 therefore does **not** add per-row fillers; see Deviations.

**Measured with `FILLERS = (2600, 3500, 4500)` and per-row ceilings (male 5000, female 5500):**

| row | measured corners (f1_lo, f1_hi, f2_lo, f2_hi) | `pick_reference` | same-row identification | tightest anchor margin |
|---|---|---|---|---|
| male | 308.2, 649.9, 853.0, 2043.6 | `male` | all nine, worst dist 0.039 | 0.251 |
| female | 356.6, 731.4, 843.2, 2405.6 | `female` | all nine, worst dist 0.031 | 0.142 |

**Cross-row — a box measured from one row scored against the *other* row's targets:**

| spoken | → targets | result |
|---|---|---|
| female | male | 8 of 9. `/ɛ/` → `/œ/` (dist 0.291) |
| male | female | 7 of 9. `/ɛ/` → `/œ/` (0.192) and `/u/` → `/o/` (0.116) |

`/ɛ/` failing in both directions is the documented Calliope inconsistency (male:female F1 ratio 1.44) surfacing end to end. `/u/` failing in one direction only is arithmetic, not a bug: the male row's `f1_lo` comes from `/i/` (300) while its `/u/` is 350, so male `/u/` normalises to height 0.153; the female row has `/i/` and `/u/` both at 350, so the female `/u/` target sits at exactly 0.000. The rows disagree on `/u/`'s height by 0.153 — the 50 Hz source quantum over the male F1 span, which `CLAUDE.md` already records as 0.143 — and the female `/o/` target at height 0.250 is then the nearer of the two.

## File Structure

```
research/scripts/
  lips.py              MODIFY  + voicing(): the one pitch implementation
  quality.py           MODIFY  hoist AUDIO_BAD / FACE_BAD to module scope
  targets.py           MODIFY  + nearest_at(): nearest from normalised coords
  tune.py              CREATE  per-tick estimate, trail window, session + clock
  test_tune.py         CREATE  headless checks of tune.py, no server
  test_tune_server.py  CREATE  TestClient: calibration REST + /ws/tune
  test_placement.py    MODIFY  both reference rows + the cross-row check
research/server/
  app.py               MODIFY  GET/POST /api/calibration, WS /ws/tune
CLAUDE.md              MODIFY  verification set, socket contract, one trap
README.md              MODIFY  verification set
```

`tune.py` imports no FastAPI and performs no file I/O, which is what lets `test_tune.py` drive the whole analysis with synthetic audio and no server. The socket in `app.py` holds no arithmetic — it unpacks frames, calls the session, and serialises the result.

---

### Task 1: Both reference rows, and the cross-row placement check

Closes the two items Phase 1 carried forward. Pure test work: no production code changes, so a failure here is a finding about the reference table rather than a regression.

**Files:**
- Modify: `research/scripts/test_placement.py` (replace `FILLERS`/`CEILING`/`MARGIN` constants, `check_axes`, `main`; add `check_cross_row`)

**Interfaces:**
- Consumes: `targets.REFERENCE`, `targets.NINE`, `targets.CORNER_VOWELS`, `targets.Corners`, `targets.corners_of`, `targets.normalise`, `targets.nearest`, `targets.pick_reference`; `lips.formants`; `test_formants.SR`, `test_formants.synth`
- Produces: nothing other tasks import. It is a leaf check.

- [ ] **Step 1: Replace the module docstring and constants**

Open `research/scripts/test_placement.py`. Replace the docstring with this — the existing one describes a single-row test:

```python
"""Does a *measured* vowel land on the right target? Synthetic, no hardware.

test_targets.py proves the arithmetic is self-consistent. This proves the whole
chain - synthesise a vowel with known formants, measure it through the same
Praat path the real app uses, normalise it against a synthesised calibration,
and ask which of the nine it is. That catches crossed indices anywhere along
the measurement-to-lookup path, or anything else that breaks the pairing
between a probe and its target inconsistently.

Both published rows are covered. check_cross_row then scores each row's box
against the *other* row's targets, which is the arrangement the live channel
actually runs in: pick_reference chooses the nearer published row, and a real
learner's corners only approximately match it.

What this does *not* catch: nearest() compares a normalised probe against
targets built through that same normalise(), so a uniform inversion of either
axis - or swapping them - is an isometry of that comparison and cancels
exactly. The nine-vowel loop would still pass with an upside-down chart.
Absolute orientation is checked separately, against fixed expectations rather
than against other normalised values, by check_axes below.
"""
```

Replace the `FILLERS`, `CEILING` and `MARGIN` constants with:

```python
# Higher formants are fillers: Praat's Burg fit expects ~5 poles below the
# ceiling, and a signal with fewer invents one, shifting F2 into F3. One set
# serves both rows - female /i/ (F2 2400) was expected to collide with the
# 2600 filler and does not, measuring back to within 1%.
FILLERS = (2600.0, 3500.0, 4500.0)

# Per row, because a ceiling is a property of a voice: 5000 Hz for the male
# row, which is what the source paper used for male voices, and 5500 (Praat's
# higher-voice default) for the female row. Both rows measure correctly at
# either value, so this also exercises the per-speaker ceiling the real app
# sets rather than depending on it.
CEILING = {"male": 5000.0, "female": 5500.0}
```

Keep `QUADRANTS` exactly as it is. Replace the `MARGIN` scalar with a per-row mapping:

```python
# How far an anchor must sit from the 0.5 boundary, per row. The margin a row
# can support is a property of its published table, not of the measurement:
# male /ɔ/ lands 0.251 from the height midline but female /ɔ/ only 0.142,
# because the female row's F1 span (350-750) is wider relative to its /ɔ/
# (600) than the male row's (300-650 against 550). Each value sits at roughly
# 60-70% of its row's measured minimum, so a real axis fault fails while a
# parselmouth version bump does not.
MARGIN = {"male": 0.15, "female": 0.10}

# (spoken row, vowel) pairs excused from the cross-row check, with the reason.
# Exempted rather than asserted-to-fail: if a better normalisation ever fixes
# one of these, the test must not fail on the improvement. Both exempt and
# non-exempt vowels print what they actually did, so either direction of change
# is visible in the output.
CROSS_ROW_EXEMPT = {
    ("male", "ɛ"): "Calliope's /ɛ/ is internally inconsistent - male:female F1 "
                   "ratio 1.44 against 1.1-1.15 elsewhere (see CLAUDE.md)",
    ("female", "ɛ"): "the same inconsistency, from the other side",
    ("male", "u"): "the rows disagree on /u/'s height by 0.153: male f1_lo "
                   "comes from /i/ (300) where male /u/ is 350, while the "
                   "female row has both at 350, so the female /o/ target "
                   "(height 0.250) is nearer than its /u/ (0.000)",
}
```

- [ ] **Step 2: Make `measure` and `check_axes` row-aware**

`measure` takes the ceiling explicitly, since it now serves two rows:

```python
def measure(f1: float, f2: float, ceiling: float) -> tuple[float, float]:
    """Synthesise a vowel at (f1, f2) and measure it back through Praat."""
    got = formants(synth((f1, f2) + FILLERS), SR, ceiling)
    return got["F1"], got["F2"]
```

`check_axes` gains the row so it can look up that row's margin. Keep the existing docstring, appending one sentence about the per-row margin:

```python
def check_axes(row: str, corners: Corners,
               measured: dict[str, tuple[float, float]]) -> bool:
    """Assert absolute orientation, which nearest() structurally cannot.

    nearest() compares a normalised probe against normalised targets, so a
    uniform inversion of either axis is an isometry of that comparison and
    cancels exactly - inverting height, or swapping the axes, leaves every
    identification in this file unchanged. Orientation therefore has to be
    checked against fixed expectations, which is what this does. The margin is
    asserted too, so an anchor drifting toward the boundary is caught before it
    starts passing by luck; it is per-row because the two published tables
    place /ɔ/ at different heights.
    """
    ok = True
    margin = MARGIN[row]
    print(f"\n{'vowel':7s} {'height':>8s} {'frontness':>10s}  {'expected':16s} result")
    for v, (want_open, want_front) in QUADRANTS.items():
        h, fr = normalise(*measured[v], corners)
        placed = (h > 0.5) == want_open and (fr > 0.5) == want_front
        clear = abs(h - 0.5) >= margin and abs(fr - 0.5) >= margin
        ok &= placed and clear
        expect = f"{'open' if want_open else 'close'}/{'front' if want_front else 'back'}"
        note = "OK" if placed and clear else (
            "WRONG ORIENTATION" if not placed else "TOO NEAR BOUNDARY")
        print(f"{v:7s} {h:8.3f} {fr:10.3f}  {expect:16s} {note}")
    return ok
```

- [ ] **Step 3: Add the cross-row check**

```python
def check_cross_row(measured: dict[str, dict[str, tuple[float, float]]],
                    corners: dict[str, Corners]) -> bool:
    """Score each row's measured box against the OTHER row's targets.

    This is the arrangement the live channel runs in and the one every
    same-row assertion cancels by construction: pick_reference picks the
    nearer published row, and a learner's corners match it only approximately.
    What it tests is whether Gerstman range normalisation's load-bearing
    assumption - that one speaker's Hz map linearly onto another's - survives
    two genuinely different published voices. It mostly does: 8 of 9 one way,
    7 of 9 the other, with the failures explained in CROSS_ROW_EXEMPT rather
    than hidden.
    """
    ok = True
    for spoken, other in (("male", "female"), ("female", "male")):
        print(f"\ncross-row: a {spoken} box against {other} targets")
        print(f"{'vowel':7s} {'probe h/fr':>15s} {'identified':>11s} "
              f"{'dist':>7s}  result")
        for v in NINE:
            h, fr = normalise(*measured[spoken][v], corners[spoken])
            got, dist = nearest(*measured[spoken][v], corners[spoken], other)
            exempt = (spoken, v) in CROSS_ROW_EXEMPT
            good = got == v
            ok &= good or exempt
            note = "OK" if good else ("EXEMPT" if exempt else "MISPLACED")
            print(f"{v:7s} {f'{h:.3f}/{fr:.3f}':>15s} {got:>11s} {dist:7.3f}  {note}")
    for (spoken, v), why in CROSS_ROW_EXEMPT.items():
        print(f"  exempt: {spoken} /{v}/ - {why}")
    return ok
```

- [ ] **Step 4: Rewrite `main` to loop over both rows**

Measure each row's full vowel set once and reuse it for every check — Phase 1's review cut redundant `measure()` calls for the same reason, and each call is a 1 s synth plus a Praat fit.

```python
def main() -> int:
    ok = True
    measured: dict[str, dict[str, tuple[float, float]]] = {}
    corners: dict[str, Corners] = {}

    for row, table in REFERENCE.items():
        ceiling = CEILING[row]
        # Every vowel this file needs, measured once: the nine studied plus /a/,
        # which is a calibration corner rather than a target.
        measured[row] = {v: measure(*table[v], ceiling)
                         for v in sorted(set(NINE) | set(CORNER_VOWELS))}
        # Calibrate from *measured* corners, not the published ones - this is
        # what the real app does, so any bias in the measurement cancels
        # instead of showing up as a placement error.
        corners[row] = corners_of({v: measured[row][v] for v in CORNER_VOWELS})

        picked = pick_reference(corners[row])
        print(f"\n=== {row} row, ceiling {ceiling:.0f} Hz ===")
        print(f"calibration -> reference row {picked!r} (expected {row!r})")
        ok &= picked == row

        print(f"\n{'vowel':7s} {'target F1/F2':>14s} {'measured':>14s} "
              f"{'identified':>11s} {'dist':>7s}  result")
        for v in NINE:
            t1, t2 = table[v]
            m1, m2 = measured[row][v]
            got, dist = nearest(m1, m2, corners[row], row)
            good = got == v
            ok &= good
            print(f"{v:7s} {f'{t1:.0f}/{t2:.0f}':>14s} {f'{m1:.0f}/{m2:.0f}':>14s} "
                  f"{got:>11s} {dist:7.3f}  {'OK' if good else 'MISPLACED'}")

        ok &= check_axes(row, corners[row], measured[row])

    ok &= check_cross_row(measured, corners)

    print("\n[PASS] placement validated" if ok
          else "\n[FAIL] a measured vowel landed on the wrong target")
    return 0 if ok else 1
```

- [ ] **Step 5: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_placement.py
```

Expected: `[PASS] placement validated`, with both rows picking their own reference, all nine identifying in each row, anchors clear of their per-row margin, and the cross-row block showing exactly three `EXEMPT` lines (male `/ɛ/`, male `/u/`, female `/ɛ/`) and no `MISPLACED`.

- [ ] **Step 6: Prove the check still has teeth**

A test that passes is not evidence it would fail. Temporarily invert height in `targets.normalise` — change the returned first element to `1.0 - (f1 - corners.f1_lo) / f1_span` — then run both `test_targets.py` and `test_placement.py`. Expected: **both exit 1** (Phase 1 verified that `check_axes` catches this; the female row must now catch it too). Revert the edit and confirm both pass again. Do not leave the probe in place.

- [ ] **Step 7: Confirm nothing else regressed and hand off**

```
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_formants.py
git diff --exit-code research/speakers.json
```

Report which checks ran and what they printed. **Do not commit** — say what changed and stop.

---

### Task 2: The voicing gate and the range guards

The two filters that make live acoustic feedback defensible: a window that is not periodic asserts no position, and a window whose formants are implausible is discarded rather than drawn.

**Files:**
- Modify: `research/scripts/lips.py` (add `voicing`)
- Modify: `research/scripts/quality.py` (hoist `AUDIO_BAD` / `FACE_BAD`)
- Create: `research/scripts/tune.py`
- Create: `research/scripts/test_tune.py`

**Interfaces:**
- Consumes: `lips.formants`, `quality.absolute_flags`, `targets.normalise`, `targets.Corners`
- Produces, relied on by Tasks 3, 4 and 6:
  - `lips.voicing(audio: np.ndarray, sr: int, floor: float = 75.0, ceiling: float = 600.0) -> dict[str, float]` with keys `voicedFraction`, `f0`
  - `quality.AUDIO_BAD: frozenset[str]`, `quality.FACE_BAD: frozenset[str]`
  - `tune.WINDOW_S`, `tune.HOP_S`, `tune.VOICED_FRACTION_MIN`
  - `tune.plausibility(f1, f2, f3, peak) -> tuple[str, ...]`
  - `tune.Estimate` — a NamedTuple `(t_ms: int, voiced: bool, f0: float | None, f1: float | None, f2: float | None, f3: float | None, height: float | None, frontness: float | None, flags: tuple[str, ...])`
  - `tune.estimate(samples: np.ndarray, sr: int, t_ms: int, corners: Corners, max_formant: float) -> Estimate`

- [ ] **Step 1: Hoist the flag sets in `quality.py`**

They are currently local to `assess()`. `tune.py` needs the audio set, and a second copy of it is a second definition of "untrustworthy". Add at module scope, just below `MAX_MEDIAN_DEV`:

```python
# Which flags condemn which channel. Module scope because the live tuner asks
# the same question per tick and must not carry its own copy of the answer.
AUDIO_BAD = frozenset({"silent", "no-formants", "formant-order",
                       "F1-range", "F2-range", "F3-range",
                       "F1-outlier", "F2-outlier", "F3-outlier"})
FACE_BAD = frozenset({"no-face", "unsteady"})
```

Then delete the two local definitions inside `assess()` and leave its body referencing the module constants:

```python
    for row, extra in zip(rows, cohort):
        flags = absolute_flags(row) + extra
        results.append({
            "flags": flags,
            "audioOk": not (set(flags) & AUDIO_BAD),
            "faceOk": not (set(flags) & FACE_BAD),
        })
```

- [ ] **Step 2: Run the existing quality check to prove the hoist changed nothing**

```
research\.venv\Scripts\python.exe research\scripts\test_quality.py
```

Expected: `[PASS] token quality checks validated`.

- [ ] **Step 3: Add `voicing` to `lips.py`**

Place it directly below `formants()`, under the same `# --- audio ---` heading, so every Praat call in the project lives in one module:

```python
def voicing(audio: np.ndarray, sr: int, floor: float = 75.0,
            ceiling: float = 600.0) -> dict[str, float]:
    """Is this window periodic? Praat pitch, over the whole window.

    Energy cannot answer this: white noise at peak 1.17 measures louder than
    any vowel in the corpus. A pitch track can - on 400 ms windows a
    synthesised vowel returns a voiced fraction of 1.00 while white noise,
    quiet hiss and digital silence all return 0.00, with nothing in between.

    Praat's default 75-600 Hz band, unchanged: this only has to say whether a
    vowel is being held, and narrowing it would buy about a millisecond at the
    cost of dropping a high voice into silence.
    """
    import parselmouth

    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
    track = snd.to_pitch(pitch_floor=floor, pitch_ceiling=ceiling)
    frames = track.selected_array["frequency"]
    voiced = [float(v) for v in frames if v > 0]
    return {
        "voicedFraction": len(voiced) / len(frames) if len(frames) else 0.0,
        "f0": float(np.median(voiced)) if voiced else float("nan"),
    }
```

- [ ] **Step 4: Create `research/scripts/tune.py` with the per-tick estimate**

```python
"""Per-tick analysis for the live tuner channel.

One window in, one estimate out. No I/O and no FastAPI import: the socket in
server/app.py owns the wire and this module owns the meaning, so the whole
analysis can be driven from a test script with synthetic audio and no server.

Nothing here re-implements an analysis. Formants come from lips.formants(),
voicing from lips.voicing(), plausibility from quality.absolute_flags() and
placement from targets.normalise() - the same four definitions the CLI
recorder and the research console already use.
"""

from __future__ import annotations

import math
from typing import NamedTuple

import numpy as np

from lips import formants, voicing
from quality import AUDIO_BAD, absolute_flags
from targets import Corners, normalise

# 400 ms is long enough that a formant estimate means something and short
# enough to follow a held vowel; a 125 ms hop gives 3.2x overlap, so motion
# reads as smooth rather than stepped. Both are the spec's numbers.
WINDOW_S = 0.400
HOP_S = 0.125

# A majority of the window must be periodic. Measured on 400 ms windows: real
# held vowels return 1.00 in every window of every token tried, while white
# noise (peak 1.17), quiet hiss and digital silence all return 0.00. With the
# whole range empty between them, 0.5 is a midpoint rather than a threshold
# anyone tuned.
VOICED_FRACTION_MIN = 0.5

# Shorter than this and the window is not worth a Praat fit: at 0.1 s a 75 Hz
# floor has under eight periods to work with.
MIN_WINDOW_S = 0.100


class Estimate(NamedTuple):
    """One window's verdict.

    height/frontness are None whenever the estimate was rejected, so a
    consumer cannot accidentally plot a discarded measurement - the aura's
    whole claim is that it never asserts a position it does not have.
    """

    t_ms: int
    voiced: bool
    f0: float | None
    f1: float | None
    f2: float | None
    f3: float | None
    height: float | None
    frontness: float | None
    flags: tuple[str, ...]


def _num(x: float | None) -> float | None:
    """Praat returns NaN for "no formant here"; JSON cannot carry NaN."""
    if x is None:
        return None
    f = float(x)
    return None if (math.isnan(f) or math.isinf(f)) else f


def plausibility(f1: float | None, f2: float | None, f3: float | None,
                 peak: float) -> tuple[str, ...]:
    """Which of quality.py's absolute objections this estimate raises.

    Routed through absolute_flags rather than re-checking the ranges here, so
    "implausible" keeps one definition shared with the token pipeline. The
    face checks in that function sit out: their keys are absent, and _num
    skips a missing key rather than flagging it.
    """
    flags = absolute_flags({"F1": f1, "F2": f2, "F3": f3, "audio_peak": peak})
    return tuple(sorted(set(flags) & AUDIO_BAD))


def estimate(samples: np.ndarray, sr: int, t_ms: int, corners: Corners,
             max_formant: float) -> Estimate:
    """Analyse one window into a placed, or deliberately unplaced, estimate.

    Two independent gates, because they fail on different things: the pitch
    track rejects breath and silence, which are in range but not periodic, and
    the range guard rejects a periodic signal whose formants are impossible -
    the signature of a ceiling fault reporting F2 as F3. Either one alone
    leaves a hole.
    """
    if samples.size < int(MIN_WINDOW_S * sr):
        return Estimate(t_ms, False, None, None, None, None, None, None,
                        ("short-window",))

    peak = float(np.abs(samples).max()) if samples.size else 0.0
    v = voicing(samples, sr)
    f = formants(samples, sr, max_formant)
    f1, f2, f3 = _num(f["F1"]), _num(f["F2"]), _num(f["F3"])

    flags = plausibility(f["F1"], f["F2"], f["F3"], peak)
    voiced = v["voicedFraction"] >= VOICED_FRACTION_MIN and not flags

    height = frontness = None
    if voiced and f1 is not None and f2 is not None:
        height, frontness = normalise(f1, f2, corners)

    return Estimate(t_ms, voiced, _num(v["f0"]), f1, f2, f3,
                    height, frontness, flags)
```

- [ ] **Step 5: Create `research/scripts/test_tune.py` covering the gate and the guard**

```python
"""Does the live channel's analysis admit vowels and reject everything else?

No hardware, no server. Synthetic audio only: the gate and the guard are the
two things standing between a jittery 400 ms estimate and a confident dot in
the wrong place, so they are checked against signals whose answers are known.

Deliberately NOT here: a test claiming to catch a wrong Praat ceiling. Male
/u/ and /o/ synthesised with five formants measure correctly at both 5000 and
5500 Hz, because a 5-pole signal gives the Burg fit exactly the poles it
expects. The trap is real on a real voice but cannot be staged this way, so
the range guard is checked against values that are actually out of range
instead of against audio pretending to produce them.
"""
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import CORNER_VOWELS, REFERENCE, corners_of
from test_formants import SR, synth
from tune import VOICED_FRACTION_MIN, estimate, plausibility

CEILING = 5000.0
FILLERS = (2600.0, 3500.0, 4500.0)
WINDOW_S = 0.400


def male_corners():
    """A calibration box from the male reference row, as published.

    Published rather than measured: this file is testing the gate, not the
    normalisation, and test_placement.py already covers measured corners.
    """
    return corners_of({v: REFERENCE["male"][v] for v in CORNER_VOWELS})


def vowel(name: str, dur: float = WINDOW_S, f0: float = 120.0) -> np.ndarray:
    f1, f2 = REFERENCE["male"][name]
    return synth((f1, f2) + FILLERS, f0=f0, dur=dur)


def check_gate() -> bool:
    """Held vowels in, everything else out."""
    rng = np.random.default_rng(0)
    n = int(WINDOW_S * SR)
    cases = [
        ("vowel /i/", vowel("i"), True),
        ("vowel /u/", vowel("u"), True),
        ("vowel /i/ f0 220", vowel("i", f0=220.0), True),
        ("white noise", rng.normal(0, 0.3, n), False),
        ("quiet hiss", rng.normal(0, 0.005, n), False),
        ("silence", np.zeros(n), False),
    ]
    corners = male_corners()
    ok = True
    print(f"{'signal':20s} {'voiced':>7s} {'F1':>7s} {'F2':>7s} "
          f"{'placed':>7s}  flags")
    for name, audio, want_voiced in cases:
        e = estimate(audio, SR, 0, corners, CEILING)
        placed = e.height is not None and e.frontness is not None
        good = e.voiced == want_voiced and placed == want_voiced
        ok &= good
        print(f"{name:20s} {str(e.voiced):>7s} "
              f"{'-' if e.f1 is None else f'{e.f1:7.0f}'} "
              f"{'-' if e.f2 is None else f'{e.f2:7.0f}'} "
              f"{str(placed):>7s}  {','.join(e.flags) or '-'}"
              f"{'' if good else '   <-- WRONG'}")
    return ok


def check_placement() -> bool:
    """A gated estimate lands in the right half of the chart.

    Coarse on purpose - test_placement.py owns per-vowel accuracy. This only
    proves the gate hands normalise() the formants it measured, in the order
    it measured them.
    """
    corners = male_corners()
    cases = [("i", "close", "front"), ("u", "close", "back"), ("ɔ", "open", "back")]
    ok = True
    print(f"\n{'vowel':7s} {'height':>8s} {'frontness':>10s}  expected")
    for v, height_word, front_word in cases:
        e = estimate(vowel(v), SR, 0, corners, CEILING)
        if e.height is None or e.frontness is None:
            print(f"{v:7s} {'-':>8s} {'-':>10s}  REJECTED")
            ok = False
            continue
        good = ((e.height > 0.5) == (height_word == "open")
                and (e.frontness > 0.5) == (front_word == "front"))
        ok &= good
        print(f"{v:7s} {e.height:8.3f} {e.frontness:10.3f}  "
              f"{height_word}/{front_word} {'OK' if good else '<-- WRONG'}")
    return ok


def check_guard() -> bool:
    """The range guard objects to exactly what quality.py objects to.

    Fed directly rather than synthesised: F1 at 1026 Hz is what white noise
    actually measured in this venv and is the signature of formant
    renumbering, but no 5-formant synthesis will produce it on demand.
    """
    cases = [
        ("plausible", (400.0, 1700.0, 2600.0, 0.30), ()),
        ("F1 renumbered", (1026.0, 1914.0, 2600.0, 0.30), ("F1-range",)),
        ("F2 below F1", (1700.0, 400.0, 2600.0, 0.30), ("F1-range", "F2-range",
                                                        "formant-order")),
        ("no formants", (float("nan"), float("nan"), float("nan"), 0.30),
         ("no-formants",)),
        ("silent", (float("nan"), float("nan"), float("nan"), 0.0),
         ("no-formants", "silent")),
    ]
    ok = True
    print(f"\n{'case':16s} {'flags':40s} result")
    for name, (f1, f2, f3, peak), want in cases:
        got = plausibility(f1, f2, f3, peak)
        good = got == tuple(sorted(want))
        ok &= good
        print(f"{name:16s} {','.join(got) or '-':40s} "
              f"{'OK' if good else f'WANTED {tuple(sorted(want))}'}")
    return ok


def check_short_window() -> bool:
    """Too little audio is refused rather than fitted."""
    corners = male_corners()
    e = estimate(vowel("i", dur=0.05), SR, 0, corners, CEILING)
    ok = not e.voiced and e.flags == ("short-window",) and e.height is None
    print(f"\n50 ms window -> voiced {e.voiced}, flags {e.flags} "
          f"{'OK' if ok else '<-- WRONG'}")
    return ok


def main() -> int:
    print(f"voiced fraction threshold: {VOICED_FRACTION_MIN}\n")
    ok = check_gate()
    ok &= check_placement()
    ok &= check_guard()
    ok &= check_short_window()
    print("\n[PASS] tuner analysis validated" if ok
          else "\n[FAIL] the gate or the guard let the wrong thing through")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 6: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_tune.py
```

Expected: `[PASS] tuner analysis validated`. If `check_guard`'s "F2 below F1" row disagrees, print what `quality.absolute_flags` actually returned and make the expectation match the real flag set rather than editing `quality.py` — this task does not change what counts as implausible, only who may ask.

- [ ] **Step 7: Prove the gate has teeth, then hand off**

Temporarily set `VOICED_FRACTION_MIN = 0.0` in `tune.py` and re-run. Expected: `[FAIL]`, with the noise and hiss rows marked `<-- WRONG` (silence stays rejected — it still trips `silent`/`no-formants`, which is the second gate doing its job). Revert.

Then run `test_quality.py`, `test_formants.py` and `test_placement.py` to confirm the `quality.py` and `lips.py` edits broke nothing. Report and stop. **Do not commit.**

---

### Task 3: The trail window — aura centre and spread

Reduces the last second of estimates to the two numbers the UI draws: a centre that one bad window cannot move, and a radius that says how steadily the vowel is being held.

**Files:**
- Modify: `research/scripts/tune.py` (append)
- Modify: `research/scripts/test_tune.py` (append a check)

**Interfaces:**
- Consumes: `tune.Estimate` from Task 2
- Produces, relied on by Tasks 4 and 6:
  - `tune.TRAIL_S`, `tune.MIN_FOR_SPREAD`, `tune.MIN_RADIUS`, `tune.MAX_RADIUS`, `tune.SPREAD_GAIN`
  - `tune.Aura` — a NamedTuple `(height: float | None, frontness: float | None, radius: float, n: int, iqr_height: float | None, iqr_frontness: float | None)`
  - `tune.aura(estimates: Sequence[Estimate], now_ms: int, trail_s: float = TRAIL_S) -> Aura`

- [ ] **Step 1: Append the constants to `tune.py`**

```python
# The aura is taken over the last second of estimates - eight of them at the
# 125 ms hop. Long enough that a median means something, short enough that the
# display still follows a vowel being corrected.
TRAIL_S = 1.0

# An interquartile range over fewer than four points is noise about noise.
MIN_FOR_SPREAD = 4

# Radius bounds, in normalised chart units. Measured: a steady real vowel's
# per-axis IQR over 400 ms windows is 0.005-0.085 in height and 0.007-0.058 in
# frontness, so a floor of 0.03 stops the aura claiming a precision the
# measurement never has. The nine targets sit about 0.21 apart, so a radius
# past 0.25 spans its neighbours and asserts nothing worth drawing.
MIN_RADIUS = 0.03
MAX_RADIUS = 0.25

# Radius IS the spread, in the same units, until Phase 3 can judge it against
# a drawn aura. Kept at 1.0 so the number on the wire still means something.
SPREAD_GAIN = 1.0
```

- [ ] **Step 2: Append `Aura` and `aura()` to `tune.py`**

```python
class Aura(NamedTuple):
    """What the chart draws: a centre, a radius, and how much it rests on."""

    height: float | None
    frontness: float | None
    radius: float
    n: int
    iqr_height: float | None
    iqr_frontness: float | None


def aura(estimates: Sequence[Estimate], now_ms: int,
         trail_s: float = TRAIL_S) -> Aura:
    """Reduce the trail window to a centre and a radius.

    Median, not mean: one bad formant estimate in a window of eight barely
    moves a median, and the case for showing this live at all is that it
    degrades honestly rather than animating noise. Radius is the interquartile
    range of those same estimates, so an unsteady vowel renders as a vague
    cloud instead of a confident dot in the wrong place - spread means
    steadiness, which is the semantics the spec chose over putting rounding in
    the size.

    An empty trail returns no centre and the maximum radius, which is what
    makes the aura fade on silence instead of flinging itself somewhere
    nonsensical.
    """
    cutoff = now_ms - int(trail_s * 1000)
    pts = [(e.height, e.frontness) for e in estimates
           if e.t_ms > cutoff and e.height is not None and e.frontness is not None]
    if not pts:
        return Aura(None, None, MAX_RADIUS, 0, None, None)

    hs = np.array([h for h, _ in pts])
    frs = np.array([fr for _, fr in pts])
    centre = (float(np.median(hs)), float(np.median(frs)))

    if len(pts) < MIN_FOR_SPREAD:
        # Too few to say anything about steadiness. Maximally vague is the
        # honest answer; a tight aura on two samples is a lie.
        return Aura(*centre, MAX_RADIUS, len(pts), None, None)

    iqr_h = float(np.percentile(hs, 75) - np.percentile(hs, 25))
    iqr_fr = float(np.percentile(frs, 75) - np.percentile(frs, 25))
    radius = min(max(SPREAD_GAIN * (iqr_h + iqr_fr) / 2, MIN_RADIUS), MAX_RADIUS)
    return Aura(*centre, radius, len(pts), iqr_h, iqr_fr)
```

Add `Sequence` to the `typing` import at the top of the file: `from typing import NamedTuple, Sequence`.

- [ ] **Step 3: Append the trail check to `test_tune.py`**

Add the import of the new names to the existing `from tune import ...` line, then:

```python
def _fake(t_ms: int, h: float | None, fr: float | None) -> Estimate:
    """An Estimate with only the fields aura() reads, so the trail can be
    tested without paying for a Praat fit per point."""
    voiced = h is not None
    return Estimate(t_ms, voiced, 120.0, 400.0, 1700.0, 2600.0, h, fr, ())


def check_trail() -> bool:
    """The aura centres on the median, widens with spread, and fades to
    nothing when the trail empties."""
    steady = [_fake(t, 0.30 + 0.002 * i, 0.70 + 0.002 * i)
              for i, t in enumerate(range(0, 1000, 125))]
    scattered = [_fake(t, 0.10 + 0.10 * i, 0.10 + 0.10 * i)
                 for i, t in enumerate(range(0, 1000, 125))]
    # Seven honest points and one wild one: the median must barely notice.
    outlier = [_fake(t, 0.30, 0.70) for t in range(0, 875, 125)] + [_fake(875, 5.0, 5.0)]

    cases = [
        ("empty", [], 1000, None, MAX_RADIUS),
        ("all stale", steady, 5000, None, MAX_RADIUS),
        ("two points", steady[:2], 1000, 0.301, MAX_RADIUS),
        ("steady, 8 points", steady, 1000, 0.307, MIN_RADIUS),
        ("scattered", scattered, 1000, 0.450, MAX_RADIUS),
        ("one outlier", outlier, 1000, 0.300, None),
    ]
    ok = True
    print(f"\n{'case':18s} {'n':>3s} {'height':>8s} {'radius':>8s}  result")
    for name, ests, now, want_h, want_r in cases:
        a = aura(ests, now)
        good = True
        if want_h is None:
            good &= a.height is None
        else:
            good &= a.height is not None and abs(a.height - want_h) < 0.01
        if want_r is not None:
            good &= abs(a.radius - want_r) < 1e-9
        ok &= good
        print(f"{name:18s} {a.n:3d} "
              f"{'-' if a.height is None else f'{a.height:8.3f}'} "
              f"{a.radius:8.3f}  {'OK' if good else '<-- WRONG'}")

    # An unvoiced estimate in the trail must not drag the centre toward zero.
    mixed = aura(steady + [_fake(1000, None, None)], 1100)
    good = mixed.n == len(steady)
    ok &= good
    print(f"{'rejects unplaced':18s} {mixed.n:3d} {'':8s} {'':8s}  "
          f"{'OK' if good else '<-- WRONG, an unplaced estimate was counted'}")
    return ok
```

Call it from `main()` after `check_short_window()`.

- [ ] **Step 4: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_tune.py
```

Expected: `[PASS] tuner analysis validated`, with the trail block showing `steady, 8 points` clamped to 0.030 and `scattered` clamped to 0.250.

If `two points` or `steady, 8 points` reports a centre off the stated value, print the actual medians and correct the *expectation* — the arithmetic in the step above is a median of an arithmetic series and the fixture, not the implementation, is the likelier thing to have drifted.

- [ ] **Step 5: Hand off**

Report the output. **Do not commit.**

---

### Task 4: Session state and the monotonic clock

One connection's worth of state: the speaker's calibration, both streams' clocks, the estimate trail and the lip trail.

**Files:**
- Modify: `research/scripts/targets.py` (add `nearest_at`, refactor `nearest` onto it)
- Modify: `research/scripts/tune.py` (append)
- Modify: `research/scripts/test_tune.py` (append a check)

**Interfaces:**
- Consumes: `tune.estimate`, `tune.aura`, `lips.lip_metrics`, `lips.SparseLandmarks`, `lips.REQUIRED_INDICES`, `lips.BLENDSHAPES_OF_INTEREST`, `targets.corners_of`, `targets.pick_reference`
- Produces, relied on by Task 6:
  - `targets.nearest_at(height: float, frontness: float, row: str) -> tuple[str, float]`
  - `tune.TuneSession(speaker: str, measured: dict[str, tuple[float, float]], max_formant: float, sample_rate: int)` with attributes `row`, `corners`, `targets`, and methods:
    - `push_audio(samples: np.ndarray, t_ms: int) -> dict | None` — the tick payload, or `None` if the timestamp did not advance
    - `push_face(t_ms: int, width: int, height: int, points: dict[int, tuple[float, float]], blendshapes: dict[str, float]) -> bool` — `False` if the timestamp did not advance
    - `last_audio_ms`, `last_face_ms`

- [ ] **Step 1: Split `nearest` in `targets.py`**

The socket names a vowel from the aura centre, which is already normalised, and a second distance implementation is exactly the drift this project keeps paying for. Add above `nearest`:

```python
def nearest_at(height: float, frontness: float, row: str) -> tuple[str, float]:
    """Which of the nine a point *already in normalised space* is closest to.

    Split out because the live channel names its vowel from the aura centre -
    a median of several estimates - rather than from one window's formants,
    and the alternative was a second copy of this distance.
    """
    scored = [
        (v, ((height - th) ** 2 + (frontness - tfr) ** 2) ** 0.5)
        for v, (th, tfr) in targets_for(row).items()
    ]
    return min(scored, key=lambda pair: pair[1])
```

Then reduce `nearest` to a two-line wrapper, keeping its existing docstring verbatim:

```python
def nearest(f1: float, f2: float, corners: Corners, row: str
            ) -> tuple[str, float]:
    """Which of the nine this measurement is closest to, and how far off.

    Euclidean in normalised space, both axes weighted equally - after
    normalisation height and frontness are each 0..1 fractions of the speaker's
    own range, so they are already commensurate.
    """
    return nearest_at(*normalise(f1, f2, corners), row)
```

- [ ] **Step 2: Prove the split changed no numbers**

```
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
```

Expected: both `[PASS]`, and `test_placement.py`'s per-vowel `dist` column unchanged from Task 1's run (worst 0.039 male, 0.031 female).

- [ ] **Step 3: Append `TuneSession` to `tune.py`**

```python
class TuneSession:
    """One learner's connection: their calibration, their clocks, their trails.

    The clock is enforced here rather than trusted, because the browser's
    FaceLandmarker needs strictly increasing timestamps for the life of the
    instance and a tuner session is long-lived. A client that restarts its
    clock between utterances - the obvious bug, and one this project already
    hit once in extract_features.py - then shows up as rejected ticks instead
    of as a silently mis-ordered trail.

    The two streams keep separate clocks on purpose. Face frames arrive at
    ~15 Hz and audio windows at ~8 Hz, so they interleave; one shared
    last-seen timestamp would reject the audio tick at 125 ms because a face
    frame at 130 ms got there first.
    """

    # Bounded so a long session cannot grow without limit: at 8 Hz and 15 Hz
    # respectively these hold about four seconds, well past the one-second
    # trail anything actually reads.
    TRAIL_MAX = 32
    FACE_MAX = 64

    def __init__(self, speaker: str, measured: dict[str, tuple[float, float]],
                 max_formant: float, sample_rate: int):
        self.speaker = speaker
        self.max_formant = max_formant
        self.sample_rate = sample_rate
        self.corners = corners_of(measured)
        self.row = pick_reference(self.corners)
        self.targets = targets_for(self.row)
        self.last_audio_ms = -1
        self.last_face_ms = -1
        self._trail: deque[Estimate] = deque(maxlen=self.TRAIL_MAX)
        self._faces: deque[tuple[int, dict[str, float]]] = deque(maxlen=self.FACE_MAX)

    # --- lips ---------------------------------------------------------------

    def push_face(self, t_ms: int, width: int, height: int,
                  points: dict[int, tuple[float, float]],
                  blendshapes: dict[str, float]) -> bool:
        """Fold one landmark frame into the lip trail. False if out of order.

        Geometry is computed here and the raw points thrown away: lip_metrics
        is the only lip-geometry implementation, the metrics are what any
        consumer wants, and 478 points per frame at 15 Hz is not worth
        holding. Frames missing any required index are dropped rather than
        part-measured, matching _aggregate_landmarks in the token path.
        """
        if t_ms <= self.last_face_ms:
            return False
        self.last_face_ms = t_ms
        if not all(i in points for i in REQUIRED_INDICES):
            return False
        # Real pixel dims, as in the token path: coords are normalised
        # per-axis, so a shared scale factor would skew width against height
        # by the frame's aspect ratio.
        row = lip_metrics(SparseLandmarks(points), width, height)
        row.update({n: float(blendshapes.get(n, float("nan")))
                    for n in BLENDSHAPES_OF_INTEREST})
        self._faces.append((t_ms, row))
        return True

    def lip_state(self, now_ms: int) -> dict:
        """Median lip geometry over the trail window, and how stale it is.

        `rounding` is the median mouthPucker, named for what it will drive -
        the needle - but left as the raw blendshape. Mapping it to 0..1
        against a per-vowel target needs the lip model learned from takes,
        which is Phase 3's, and inventing a scale here would put an unsourced
        number on the wire.
        """
        cutoff = now_ms - int(TRAIL_S * 1000)
        fresh = [row for t, row in self._faces if t > cutoff]
        if not fresh:
            age = None if self.last_face_ms < 0 else now_ms - self.last_face_ms
            return {"metrics": None, "rounding": None, "ageMs": age, "n": 0}
        keys = sorted({k for row in fresh for k in row})
        metrics = {}
        for k in keys:
            vals = [row[k] for row in fresh
                    if k in row and not math.isnan(row[k])]
            metrics[k] = float(np.median(vals)) if vals else None
        return {"metrics": metrics, "rounding": metrics.get("mouthPucker"),
                "ageMs": now_ms - self.last_face_ms, "n": len(fresh)}

    # --- audio --------------------------------------------------------------

    def push_audio(self, samples: np.ndarray, t_ms: int) -> dict | None:
        """Analyse one window and return the tick to send. None if out of order."""
        if t_ms <= self.last_audio_ms:
            return None
        self.last_audio_ms = t_ms

        est = estimate(samples, self.sample_rate, t_ms, self.corners,
                       self.max_formant)
        self._trail.append(est)
        a = aura(self._trail, t_ms)

        # Named from the aura centre, not from this window alone: the label a
        # learner reads should be as steady as the dot they are looking at.
        named = None
        if a.height is not None and a.frontness is not None:
            vowel, dist = nearest_at(a.height, a.frontness, self.row)
            named = {"vowel": vowel, "dist": round(dist, 4)}

        return {
            "type": "tick",
            "t": t_ms,
            "voiced": est.voiced,
            "f0": _round(est.f0),
            "F1": _round(est.f1),
            "F2": _round(est.f2),
            "F3": _round(est.f3),
            "flags": list(est.flags),
            "position": (None if a.height is None else
                         {"height": round(a.height, 4),
                          "frontness": round(a.frontness, 4)}),
            "spread": {"radius": round(a.radius, 4), "n": a.n,
                       "iqrHeight": _round(a.iqr_height, 4),
                       "iqrFrontness": _round(a.iqr_frontness, 4)},
            "nearest": named,
            "lip": self.lip_state(t_ms),
        }


def _round(x: float | None, places: int = 1) -> float | None:
    """Round for the wire, keeping None as None rather than as 0.0."""
    return None if x is None else round(float(x), places)
```

Extend the imports at the top of `tune.py`:

```python
from collections import deque

from lips import (BLENDSHAPES_OF_INTEREST, REQUIRED_INDICES, SparseLandmarks,
                  formants, lip_metrics, voicing)
from quality import AUDIO_BAD, absolute_flags
from targets import (Corners, corners_of, nearest_at, normalise,
                     pick_reference, targets_for)
```

- [ ] **Step 4: Append the session check to `test_tune.py`**

```python
def face_points(width_frac: float = 0.08) -> dict[int, tuple[float, float]]:
    """A synthetic landmark frame. Only the eight measured indices have to sit
    anywhere sensible, but every REQUIRED_INDICES entry must be present or the
    frame is dropped - which is itself worth testing."""
    pts = {i: (0.50, 0.50) for i in REQUIRED_INDICES}
    pts[EYE_L], pts[EYE_R] = (0.40, 0.35), (0.60, 0.35)
    pts[CORNER_L] = (0.50 - width_frac / 2, 0.60)
    pts[CORNER_R] = (0.50 + width_frac / 2, 0.60)
    pts[OUTER_TOP], pts[OUTER_BOT] = (0.50, 0.565), (0.50, 0.635)
    pts[INNER_TOP], pts[INNER_BOT] = (0.50, 0.585), (0.50, 0.615)
    return pts


def check_session() -> bool:
    """The clock advances per stream, and the trail builds a steady aura."""
    measured = {v: REFERENCE["male"][v] for v in CORNER_VOWELS}
    s = TuneSession("probe", measured, CEILING, SR)
    ok = s.row == "male"
    print(f"\nsession row {s.row!r} (expected 'male') "
          f"{'OK' if ok else '<-- WRONG'}")

    audio = vowel("i")
    ticks = []
    for k in range(8):
        t = k * 125
        s.push_face(t, 640, 480, face_points(), {"mouthPucker": 0.40,
                                                 "mouthFunnel": 0.30,
                                                 "jawOpen": 0.10})
        tick = s.push_audio(audio, t)
        ticks.append(tick)

    last = ticks[-1]
    checks = [
        ("every tick returned", all(t is not None for t in ticks)),
        ("voiced", last["voiced"] is True),
        ("named /i/", last["nearest"] is not None and last["nearest"]["vowel"] == "i"),
        ("8 in the trail", last["spread"]["n"] == 8),
        ("radius clamped to floor", abs(last["spread"]["radius"] - MIN_RADIUS) < 1e-9),
        ("lip metrics present", last["lip"]["metrics"] is not None),
        ("rounding is the pucker median",
         last["lip"]["rounding"] is not None
         and abs(last["lip"]["rounding"] - 0.40) < 1e-6),
        ("no NaN on the wire", _json_safe(last)),
    ]

    # The clock: a repeated or rewound timestamp is refused on both streams,
    # and the two streams do not block each other when they interleave.
    checks += [
        ("repeated audio t refused", s.push_audio(audio, 875) is None),
        ("rewound audio t refused", s.push_audio(audio, 100) is None),
        ("repeated face t refused", s.push_face(875, 640, 480, face_points(), {}) is False),
        ("interleaved face ahead of audio accepted",
         s.push_face(1000, 640, 480, face_points(), {}) is True
         and s.push_audio(audio, 950) is not None),
        ("frame missing an index dropped",
         s.push_face(1100, 640, 480, {0: (0.5, 0.5)}, {}) is False),
    ]

    for name, good in checks:
        ok &= bool(good)
        print(f"  {name:42s} {'OK' if good else '<-- WRONG'}")
    return ok


def _json_safe(payload) -> bool:
    """json.dumps rejects NaN only with allow_nan=False - which is the point.

    Phase 1 was bitten by NaN reaching a JSON encoder through pandas; the
    socket would fail the same way per tick, so every payload is checked.
    """
    import json
    try:
        json.dumps(payload, allow_nan=False)
    except (ValueError, TypeError):
        return False
    return True
```

Extend the imports at the top of `test_tune.py`:

```python
from lips import (CORNER_L, CORNER_R, EYE_L, EYE_R, INNER_BOT, INNER_TOP,
                  OUTER_BOT, OUTER_TOP, REQUIRED_INDICES)
from tune import (MAX_RADIUS, MIN_RADIUS, VOICED_FRACTION_MIN, Estimate,
                  TuneSession, aura, estimate, plausibility)
```

Call `check_session()` from `main()` after `check_trail()`.

- [ ] **Step 5: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_tune.py
```

Expected: `[PASS] tuner analysis validated` with every session row `OK`.

The likely failure is `no NaN on the wire`: `jawOpen` or a lip metric can be NaN when a blendshape is absent. If that fires, fix `lip_state` to drop NaN values (it already filters them per key — check that `lip_wh_ratio` is finite for the synthetic frame) rather than loosening the check. A NaN on the wire is a per-tick crash in the browser.

- [ ] **Step 6: Hand off**

Run `test_targets.py`, `test_placement.py`, `test_quality.py` and report. **Do not commit.**

---

### Task 5: Calibration over HTTP

The instrument refuses to open without a calibration, so the server needs to answer "has this speaker calibrated, and where do their targets sit?" in one call, and to store the three corners the calibration screen collects.

**Files:**
- Modify: `research/server/app.py` (imports, two endpoints)
- Create: `research/scripts/test_tune_server.py` (the REST half; Task 6 appends the socket half)

**Interfaces:**
- Consumes: `speakers.calibration_for`, `speakers.set_calibration`, `speakers.ceiling_for`, `targets.CORNER_VOWELS`, `targets.corners_of`, `targets.pick_reference`, `targets.targets_for`
- Produces, relied on by Task 6 and Phase 3: `GET /api/calibration?speaker=<name>` and `POST /api/calibration` (form fields `speaker`, `measured`)

- [ ] **Step 1: Extend `app.py`'s imports**

```python
from speakers import (CEILING_RANGE, DEFAULT_CEILING,  # noqa: E402
                      calibration_for, ceiling_for, load as load_speakers,
                      session_speaker, set_calibration, set_ceiling)
from targets import (CORNER_VOWELS, corners_of,  # noqa: E402
                     pick_reference, targets_for)
```

- [ ] **Step 2: Add the two endpoints**

Put them immediately after `api_set_speaker`, under the existing `# --- speaker settings ---` heading. They must sit **above** the `app.mount("/", StaticFiles(...))` line at the bottom of the file.

```python
@app.get("/api/calibration")
def api_calibration(speaker: str):
    """Has this speaker calibrated, and where do their targets sit?

    Answers in one call because the instrument cannot open without it: the
    stored corners, the published row they pick, and the nine targets already
    normalised - everything the chart needs to draw before a single tick
    arrives.
    """
    measured = calibration_for(speaker)
    if not measured:
        return {"speaker": speaker, "calibrated": False,
                "vowels": list(CORNER_VOWELS),
                "maxFormant": ceiling_for(speaker)}
    box = corners_of(measured)
    row = pick_reference(box)
    return {
        "speaker": speaker,
        "calibrated": True,
        "row": row,
        "maxFormant": ceiling_for(speaker),
        "measured": {v: [f1, f2] for v, (f1, f2) in measured.items()},
        "corners": {"f1Lo": box.f1_lo, "f1Hi": box.f1_hi,
                    "f2Lo": box.f2_lo, "f2Hi": box.f2_hi},
        "targets": {v: {"height": round(h, 4), "frontness": round(fr, 4)}
                    for v, (h, fr) in targets_for(row).items()},
    }


@app.post("/api/calibration")
def api_set_calibration(speaker: str = Form(...), measured: str = Form(...)):
    """Store the three corner measurements the calibration screen collected.

    The browser measures each corner through /api/formants - the same Praat
    path as everything else - and posts the three (F1, F2) pairs here. No
    second measurement endpoint, so there is no second definition of what a
    calibration vowel's formants are.
    """
    import json

    try:
        pairs = {str(k): (float(v[0]), float(v[1]))
                 for k, v in json.loads(measured).items()}
    except (json.JSONDecodeError, AttributeError, TypeError, ValueError,
            KeyError, IndexError) as err:
        raise HTTPException(
            400, f"measured must be JSON of {{vowel: [F1, F2]}}: {err}") from err

    # set_calibration owns every rule about what a usable vowel space is -
    # all three corners, positive formants, a box normalise() will accept -
    # so its ValueErrors become the 400s rather than being re-checked here.
    try:
        stored = set_calibration(speaker, pairs)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err

    box = corners_of({v: (pair[0], pair[1]) for v, pair in stored.items()})
    return {"speaker": speaker, "stored": stored,
            "row": pick_reference(box),
            "maxFormant": ceiling_for(speaker)}
```

- [ ] **Step 3: Create `research/scripts/test_tune_server.py`**

```python
"""Drive the console's tuner endpoints without a browser.

starlette's TestClient runs the app in-process, so this needs no server, no
port and - verified in this venv - no httpx. It is the same trick the existing
API path was validated with, which is what makes "exercisable without a
browser" true rather than aspirational.

speakers.SPEAKERS_PATH is redirected to a temp file BEFORE app is imported.
research/speakers.json holds two real speakers and is committed; a test that
writes to it would corrupt research data to check a web route.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent          # research/
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "server"))

import speakers  # noqa: E402

REAL_SPEAKERS = speakers.SPEAKERS_PATH
_TMP = Path(tempfile.mkdtemp(prefix="ipa-tune-test-"))
speakers.SPEAKERS_PATH = _TMP / "speakers.json"

import app as console  # noqa: E402  - after the redirect, so nothing touches the real file
from starlette.testclient import TestClient  # noqa: E402

from lips import formants  # noqa: E402
from targets import CORNER_VOWELS, REFERENCE  # noqa: E402
from test_formants import SR, synth  # noqa: E402

SPEAKER = "test-tuner"
CEILING = 5000.0
FILLERS = (2600.0, 3500.0, 4500.0)


def measured_corners() -> dict[str, list[float]]:
    """Measure the male row's corners the way a real calibration would."""
    out = {}
    for v in CORNER_VOWELS:
        f1, f2 = REFERENCE["male"][v]
        got = formants(synth((f1, f2) + FILLERS), SR, CEILING)
        out[v] = [got["F1"], got["F2"]]
    return out


def check_rest(client: TestClient) -> bool:
    ok = True

    r = client.get("/api/calibration", params={"speaker": SPEAKER})
    good = r.status_code == 200 and r.json()["calibrated"] is False
    ok &= good
    print(f"  {'uncalibrated speaker reports false':48s} {'OK' if good else r.text}")

    # Every way a calibration can be refused, since set_calibration's three
    # error paths are the only thing standing between a partial calibration
    # and quietly wrong targets for the life of the speaker.
    bad_cases = [
        ("not JSON", "{nope"),
        ("missing a corner", json.dumps({"i": [300, 2050], "a": [650, 1300]})),
        ("non-positive formant",
         json.dumps({"i": [300, 2050], "a": [650, 1300], "u": [0, 850]})),
        ("degenerate box, /i/ F2 below /u/'s",
         json.dumps({"i": [300, 800], "a": [650, 1300], "u": [350, 850]})),
    ]
    for name, payload in bad_cases:
        r = client.post("/api/calibration",
                        data={"speaker": SPEAKER, "measured": payload})
        good = r.status_code == 400
        ok &= good
        print(f"  {'refuses: ' + name:48s} "
              f"{'OK' if good else f'got {r.status_code} {r.text}'}")

    r = client.post("/api/calibration",
                    data={"speaker": SPEAKER,
                          "measured": json.dumps(measured_corners())})
    good = r.status_code == 200 and r.json()["row"] == "male"
    ok &= good
    print(f"  {'stores a measured calibration':48s} "
          f"{'OK' if good else r.text}")

    r = client.get("/api/calibration", params={"speaker": SPEAKER})
    body = r.json()
    good = (r.status_code == 200 and body["calibrated"] is True
            and body["row"] == "male" and len(body["targets"]) == 9
            and body["targets"]["i"]["frontness"] > body["targets"]["u"]["frontness"])
    ok &= good
    print(f"  {'reports calibrated, 9 oriented targets':48s} "
          f"{'OK' if good else r.text}")
    return ok


def check_real_file_untouched() -> bool:
    """The committed speakers.json must not have been written to."""
    data = json.loads(REAL_SPEAKERS.read_text(encoding="utf-8"))
    good = SPEAKER not in data
    print(f"  {'committed speakers.json untouched':48s} "
          f"{'OK' if good else '<-- WROTE TO THE REAL FILE'}")
    return good


def main() -> int:
    print(f"speakers.json redirected to {speakers.SPEAKERS_PATH}\n")
    print("calibration REST")
    with TestClient(console.app) as client:
        ok = check_rest(client)
    print("\nguards")
    ok &= check_real_file_untouched()
    print("\n[PASS] tuner server validated" if ok
          else "\n[FAIL] a tuner endpoint misbehaved")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
git diff --exit-code research/speakers.json
```

Expected: `[PASS] tuner server validated`, and `git diff` exits 0 with no output.

If the import of `app` fails on the MediaPipe model, note that `/api/config` and `/api/model` need `research/models/face_landmarker.task` but nothing in this test does; the model is git-ignored and `fetch_models.py` re-downloads it. Only fetch it if the import itself breaks.

- [ ] **Step 5: Confirm the redirect actually protects the real file**

Temporarily comment out the `speakers.SPEAKERS_PATH = _TMP / "speakers.json"` line and re-run. Expected: the run reports `<-- WROTE TO THE REAL FILE` and exits 1. Restore the line, then `git checkout research/speakers.json` to undo the damage the probe did, and confirm `git diff --exit-code research/speakers.json` is clean again.

- [ ] **Step 6: Hand off**

Report. **Do not commit.**

---

### Task 6: The `/ws/tune` endpoint

The wire. Text frames carry control and landmarks, binary frames carry PCM, and every tick comes back through `TuneSession`.

**Files:**
- Modify: `research/server/app.py` (imports, the websocket route)
- Modify: `research/scripts/test_tune_server.py` (append the socket half)
- Modify: `research/scripts/test_tune.py` (append the per-tick cost report, Step 5)

**Interfaces:**
- Consumes: `tune.TuneSession`, `tune.WINDOW_S`, `tune.HOP_S`, `lips.REQUIRED_INDICES`, `speakers.calibration_for`, `speakers.ceiling_for`
- Produces: the socket contract documented in Step 1, consumed by Phase 3's `/learn` route

- [ ] **Step 1: Add the route to `app.py`**

Extend the imports:

```python
import struct  # noqa: E402  - the binary audio frame's timestamp header
from fastapi import (FastAPI, File, Form, HTTPException, Query,  # noqa: E402
                     UploadFile, WebSocket, WebSocketDisconnect)
from tune import HOP_S, WINDOW_S, TuneSession  # noqa: E402
```

Add the route after the calibration endpoints and **above** the `StaticFiles` mount:

```python
# Audio arrives as binary because JSON cannot afford it: a 400 ms window at
# 48 kHz is 19200 floats, roughly 230 KB of JSON per tick against 77 KB of
# float32, eight times a second, for no gain. The 4-byte header is the
# client's monotonic timestamp in milliseconds - uint32 gives a 49-day
# session, and 4 bytes keeps the float32 array that follows 4-byte aligned so
# the browser can build it with `new Float32Array(buf, 4)`.
AUDIO_HEADER = "<I"
SAMPLE_RATE_RANGE = (8_000, 96_000)


@app.websocket("/ws/tune")
async def ws_tune(sock: WebSocket, speaker: str = Query(...)):
    """The live channel: lip frames and audio windows in, placements out.

    Protocol, all timestamps milliseconds on one monotonic clock per
    connection that must never restart:

      client -> server, text    {"type": "hello", "sampleRate": 48000}
      server -> client, text    {"type": "ready", "row": ..., "targets": {...},
                                 "windowS": 0.4, "hopS": 0.125,
                                 "requiredIndices": [...]}
      client -> server, text    {"type": "face", "t": ms, "w": px, "h": px,
                                 "points": {"61": [x, y], ...},
                                 "blendshapes": {"mouthPucker": 0.4, ...}}
      client -> server, binary  <uint32 t_ms><float32 PCM ...>
      server -> client, text    {"type": "tick", ...}   per audio frame

    Ticks are sent on audio frames only. Face frames arrive at ~15 Hz against
    audio's ~8 Hz, and the chart cannot update faster than the acoustic
    estimate anyway, so the lip trail is folded into the next tick instead of
    doubling the message rate.

    A reconnect gets a fresh session and therefore a fresh clock baseline,
    which is correct: the browser keeps its FaceLandmarker and its clock
    across a dropped socket, so a continuing timestamp is accepted while a
    client that restarted its clock is rejected - exactly the right way round.

    Declared above the StaticFiles mount at the bottom of this file: routes
    match in declaration order, so a route added below the catch-all mount
    never sees a request.
    """
    await sock.accept()

    measured = calibration_for(speaker)
    if not measured:
        # The instrument refuses to open rather than placing targets in a box
        # it does not have. 1008 is "policy violation", the closest standard
        # code to "you skipped a required step".
        await sock.send_json({"type": "error", "code": "not-calibrated",
                              "message": f"{speaker} has not calibrated"})
        await sock.close(code=1008)
        return

    session: TuneSession | None = None
    try:
        while True:
            msg = await sock.receive()
            if msg["type"] == "websocket.disconnect":
                break

            if (payload := msg.get("bytes")) is not None:
                if session is None:
                    await sock.send_json({"type": "error", "code": "no-hello",
                                          "message": "send hello before audio"})
                    continue
                head = struct.calcsize(AUDIO_HEADER)
                if len(payload) <= head:
                    await sock.send_json({"type": "error", "code": "short-frame"})
                    continue
                (t_ms,) = struct.unpack_from(AUDIO_HEADER, payload)
                samples = np.frombuffer(payload, dtype="<f4", offset=head)
                tick = session.push_audio(samples, int(t_ms))
                if tick is None:
                    # Surfaced rather than dropped: a client whose clock
                    # restarts between utterances is the bug this guards, and
                    # a silent drop would look like a dead socket.
                    await sock.send_json({"type": "stale", "t": int(t_ms),
                                          "lastT": session.last_audio_ms})
                else:
                    await sock.send_json(tick)
                continue

            text = msg.get("text")
            if text is None:
                continue
            try:
                frame = json.loads(text)
            except json.JSONDecodeError:
                await sock.send_json({"type": "error", "code": "bad-json"})
                continue

            kind = frame.get("type")
            if kind == "hello":
                sr = int(frame.get("sampleRate") or 0)
                lo, hi = SAMPLE_RATE_RANGE
                if not (lo <= sr <= hi):
                    await sock.send_json({
                        "type": "error", "code": "bad-sample-rate",
                        "message": f"sampleRate must be {lo}-{hi}, got {sr}"})
                    continue
                # The browser's AudioContext rate is whatever the device gives,
                # usually 48 kHz; Praat takes any rate and the plausibility
                # ranges are rate-independent, so accept it rather than making
                # the client resample.
                session = TuneSession(speaker, measured, ceiling_for(speaker), sr)
                await sock.send_json({
                    "type": "ready", "speaker": speaker, "row": session.row,
                    "sampleRate": sr, "maxFormant": session.max_formant,
                    "windowS": WINDOW_S, "hopS": HOP_S,
                    "requiredIndices": REQUIRED_INDICES,
                    "targets": {v: {"height": round(h, 4),
                                    "frontness": round(fr, 4)}
                                for v, (h, fr) in session.targets.items()},
                })
            elif kind == "face":
                if session is None:
                    await sock.send_json({"type": "error", "code": "no-hello"})
                    continue
                try:
                    pts = {int(k): (float(v[0]), float(v[1]))
                           for k, v in (frame.get("points") or {}).items()}
                except (TypeError, ValueError, IndexError):
                    await sock.send_json({"type": "error", "code": "bad-points"})
                    continue
                session.push_face(int(frame.get("t", 0)),
                                  int(frame.get("w") or 0),
                                  int(frame.get("h") or 0), pts,
                                  frame.get("blendshapes") or {})
            elif kind == "ping":
                await sock.send_json({"type": "pong"})
            else:
                await sock.send_json({"type": "error", "code": "unknown-type",
                                      "message": str(kind)})
    except WebSocketDisconnect:
        pass
```

`json` and `numpy` are needed at module scope in `app.py`. `numpy` is already imported as `np`; add `import json` to the top-level imports (several handlers currently import it locally — leave those alone, this task is not a refactor).

- [ ] **Step 2: Append the socket checks to `test_tune_server.py`**

```python
def pcm(samples, t_ms: int) -> bytes:
    """One binary audio frame: uint32 milliseconds, then float32 PCM."""
    import struct

    import numpy as np
    return struct.pack("<I", t_ms) + np.asarray(samples, dtype="<f4").tobytes()


def face_frame(t_ms: int) -> dict:
    """A landmark frame carrying every required index."""
    from lips import (CORNER_L, CORNER_R, EYE_L, EYE_R, INNER_BOT, INNER_TOP,
                      OUTER_BOT, OUTER_TOP, REQUIRED_INDICES)
    pts = {i: (0.50, 0.50) for i in REQUIRED_INDICES}
    pts[EYE_L], pts[EYE_R] = (0.40, 0.35), (0.60, 0.35)
    pts[CORNER_L], pts[CORNER_R] = (0.46, 0.60), (0.54, 0.60)
    pts[OUTER_TOP], pts[OUTER_BOT] = (0.50, 0.565), (0.50, 0.635)
    pts[INNER_TOP], pts[INNER_BOT] = (0.50, 0.585), (0.50, 0.615)
    return {"type": "face", "t": t_ms, "w": 640, "h": 480,
            "points": {str(k): [x, y] for k, (x, y) in pts.items()},
            "blendshapes": {"mouthPucker": 0.40, "mouthFunnel": 0.30,
                            "jawOpen": 0.10}}


def check_socket(client: TestClient) -> bool:
    import numpy as np
    ok = True

    with client.websocket_connect("/ws/tune?speaker=nobody-here") as sock:
        first = sock.receive_json()
        good = first["type"] == "error" and first["code"] == "not-calibrated"
        ok &= good
        print(f"  {'refuses an uncalibrated speaker':48s} "
              f"{'OK' if good else first}")

    f1, f2 = REFERENCE["male"]["i"]
    held = synth((f1, f2) + FILLERS, dur=0.4)
    silence = np.zeros(int(0.4 * SR))

    with client.websocket_connect(f"/ws/tune?speaker={SPEAKER}") as sock:
        sock.send_json({"type": "hello", "sampleRate": SR})
        ready = sock.receive_json()
        good = (ready["type"] == "ready" and ready["row"] == "male"
                and len(ready["targets"]) == 9 and ready["windowS"] == 0.4)
        ok &= good
        print(f"  {'ready carries the row and nine targets':48s} "
              f"{'OK' if good else ready}")

        ticks = []
        for k in range(8):
            t = k * 125
            sock.send_json(face_frame(t))
            sock.send_bytes(pcm(held, t))
            ticks.append(sock.receive_json())

        last = ticks[-1]
        for name, good in [
            ("every audio frame answered with a tick",
             all(t["type"] == "tick" for t in ticks)),
            ("voiced", last["voiced"] is True),
            ("named /i/", last["nearest"]["vowel"] == "i"),
            ("placed front and close",
             last["position"]["frontness"] > 0.8
             and last["position"]["height"] < 0.2),
            ("trail filled to 8", last["spread"]["n"] == 8),
            ("lip metrics folded in", last["lip"]["metrics"] is not None),
            ("rounding present", last["lip"]["rounding"] is not None),
        ]:
            ok &= bool(good)
            print(f"  {name:48s} {'OK' if good else '<-- WRONG'}")

        # Silence must fade the aura rather than move it: the trail still
        # holds the vowel for a second, so the centre persists and only the
        # fresh estimate goes unvoiced.
        sock.send_bytes(pcm(silence, 1000))
        quiet = sock.receive_json()
        good = quiet["voiced"] is False and "silent" in quiet["flags"]
        ok &= good
        print(f"  {'silence reports unvoiced and flagged':48s} "
              f"{'OK' if good else quiet}")

        # Eight hops of silence clears the trail entirely.
        for k in range(1, 9):
            sock.send_bytes(pcm(silence, 1000 + k * 125))
            faded = sock.receive_json()
        good = faded["position"] is None and faded["spread"]["n"] == 0
        ok &= good
        print(f"  {'trail empties, no position asserted':48s} "
              f"{'OK' if good else faded}")

        sock.send_bytes(pcm(held, 100))
        stale = sock.receive_json()
        good = stale["type"] == "stale"
        ok &= good
        print(f"  {'a rewound clock is reported, not dropped':48s} "
              f"{'OK' if good else stale}")

        sock.send_json({"type": "ping"})
        good = sock.receive_json()["type"] == "pong"
        ok &= good
        print(f"  {'ping/pong':48s} {'OK' if good else '<-- WRONG'}")

    with client.websocket_connect(f"/ws/tune?speaker={SPEAKER}") as sock:
        sock.send_json({"type": "hello", "sampleRate": 3})
        err = sock.receive_json()
        good = err["type"] == "error" and err["code"] == "bad-sample-rate"
        ok &= good
        print(f"  {'refuses an impossible sample rate':48s} "
              f"{'OK' if good else err}")

        sock.send_bytes(pcm(held, 0))
        err = sock.receive_json()
        good = err["type"] == "error" and err["code"] == "no-hello"
        ok &= good
        print(f"  {'refuses audio before hello':48s} "
              f"{'OK' if good else err}")

    return ok
```

Call it from `main()`, inside the same `with TestClient(...)` block and after `check_rest`, printing a `socket` heading first. `check_rest` must run first — it is what calibrates `SPEAKER`.

- [ ] **Step 3: Run it**

```
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
git diff --exit-code research/speakers.json
```

Expected: `[PASS] tuner server validated` with every socket row `OK`.

Two failures to expect and what they mean, rather than papering over:
- *The first tick's `nearest` is not `/i/`* — with one estimate in the trail the radius is `MAX_RADIUS`, but the centre is still that estimate's position, so the name should already be right. If it is not, the probe is landing in the wrong place and that is a real finding: stop and report rather than loosening the assertion.
- *`silence reports unvoiced and flagged` fails on the flag name* — print `quiet["flags"]` and match what `quality.absolute_flags` actually returns for an all-zero window (`silent` and `no-formants` were both observed in planning).

- [ ] **Step 4: Prove the socket is really gated**

With the server test passing, temporarily change `calibration_for` in the route to be ignored (return early with a hard-coded box). Expected: the `refuses an uncalibrated speaker` row fails. Revert. This is the one gate the whole instrument's correctness rests on — Phase 1 placed every target inside a calibrated box, and a socket that skips the check places them inside nothing.

- [ ] **Step 5: Measure the per-tick cost**

The spec claims parselmouth on 6400 samples is not the bottleneck. Confirm it at this phase's real window size rather than inheriting the claim. Add this to `test_tune.py` and call it from `main()` last — it **prints and never asserts**, because a timing threshold fails on a busy machine rather than on a regression:

```python
def report_cost() -> bool:
    """Per-tick cost against the 125 ms hop. Printed, never asserted.

    A timing assertion would fail on a loaded machine and teach everyone to
    ignore the suite, but the number still has to be visible: the socket does
    a pitch track and a formant fit per tick, and Phase 3 renders in the same
    budget.
    """
    import time

    measured = {v: REFERENCE["male"][v] for v in CORNER_VOWELS}
    s = TuneSession("probe", measured, CEILING, SR)
    audio = vowel("i")
    costs = []
    for k in range(50):
        t0 = time.perf_counter()
        s.push_audio(audio, k * 125)
        costs.append((time.perf_counter() - t0) * 1000)
    print(f"\nper-tick cost: mean {sum(costs) / len(costs):.1f} ms, "
          f"max {max(costs):.1f} ms, against a {HOP_S * 1000:.0f} ms hop")
    return True
```

Add `HOP_S` to the `from tune import ...` line. Expected: mean and max both well under 125 ms — planning measured ~7 ms for pitch plus formants. Record both numbers in the handoff; if the max is above ~30 ms, say so rather than shrugging.

- [ ] **Step 6: Hand off**

Run the full headless set and report every result. **Do not commit.**

---

### Task 7: Wire the phase into the documented verification set

A check nobody runs is not a check. `CLAUDE.md` and `README.md` list what to run; both gain the two new scripts, and `CLAUDE.md` gains the socket contract and the one trap this phase established.

**Files:**
- Modify: `CLAUDE.md`
- Modify: `README.md`

- [ ] **Step 1: Add the new checks to `CLAUDE.md`'s "Verifying changes" block**

Insert after the `test_placement.py` line, keeping the aligned comment column:

```
python research\scripts\test_tune.py                           # no hardware
python research\scripts\test_tune_server.py                     # no hardware
```

- [ ] **Step 2: Document the socket under "The web console"**

Append to that section, after the three existing bullets:

```markdown
The learner instrument adds one more channel, `/ws/tune`: the browser sends
landmark frames as JSON and 400 ms PCM windows as binary (`<uint32 t_ms>` then
float32), and the server answers each audio frame with a placement. The same
split holds — the browser captures and renders, `tune.py` decides what the
numbers mean, and `lips.py`/`quality.py`/`targets.py` remain the only
implementations of geometry, plausibility and placement. `test_tune_server.py`
drives the whole socket in-process with no browser and no port.
```

- [ ] **Step 3: Extend the Praat-ceiling trap with what planning established**

The existing trap entry says a wrong ceiling renumbers formants. Add to the end of that bullet:

```markdown
  **Synthetic audio cannot stage this.** A five-formant synthesis gives the
  Burg fit exactly the poles it expects, so male `/u/` and `/o/` measure
  correctly at both 5000 and 5500 Hz — the trap only bites a real voice. Test
  the range guard against out-of-range values directly; a test that claims to
  catch a wrong ceiling on synthesised vowels passes vacuously.
```

- [ ] **Step 4: Add a trap for the static mount**

Append to "Known traps":

```markdown
- **A route declared after `app.mount("/", StaticFiles(...))` never matches.**
  The mount at the bottom of `server/app.py` is a catch-all and routes are
  tried in declaration order, so a new endpoint added below it 404s with no
  warning. Add endpoints above the mount.
```

- [ ] **Step 5: Mirror the verification list in `README.md`**

Add the same two commands wherever `README.md` lists the headless checks, matching its existing formatting.

- [ ] **Step 6: Verify the documented commands actually run as written**

Copy each command out of `CLAUDE.md` and run it verbatim, including the two new ones. Phase 1's final review found a documented command that crashed on cp1252, so this is checked rather than assumed. Expected: five `[PASS]` lines across `test_formants`, `test_targets`, `test_placement`, `test_quality`, `test_classify`, plus `[PASS]` from `test_tune` and `test_tune_server`.

- [ ] **Step 7: Hand off**

Report the full output of every documented check and the final `git status`. **Do not commit** — list what changed and let the user commit.

---

## Done when

- `test_tune.py` and `test_tune_server.py` both print `[PASS]`.
- `test_placement.py` prints `[PASS]` covering **both** reference rows plus the cross-row block, with exactly three exemptions.
- `test_formants.py`, `test_targets.py`, `test_quality.py` and `test_classify.py` still print `[PASS]`.
- `git diff --exit-code research/speakers.json` exits 0.
- A socket client can connect, hello, stream audio and landmark frames, and receive ticks whose `position`, `spread`, `nearest` and `lip` fields are JSON-safe with no NaN.
- `tune.py` imports no FastAPI and performs no file I/O; `app.py`'s socket route contains no arithmetic.
- `CLAUDE.md` and `README.md` list the new checks, and every documented command runs as written.

## Explicitly not in this phase

The `/learn` route, the shell, the calibration *screen*, the aura rendering, the ghost of the previous attempt, the rounding needle, the verdict lines, keep-on-demand recording, and the lip-rounding model that turns `mouthPucker` into a 0..1 target. All Phase 3. The socket emits `rounding` as the measured median blendshape precisely so Phase 3 can decide what it means without this phase inventing a scale.

No TypeScript is written in this phase. The browser half of the socket is Phase 3's, which is why the contract is documented in the route's docstring and exercised from Python.

## Carried forward to Phase 3

- **`rounding` is a raw blendshape, not a judgement.** The needle needs a target per vowel, learned from takes, and the spec already records that the lip half can report consistency rather than correctness. Phase 3 either learns that target from `research/features/*.csv` or draws the needle against the learner's own calibrated range.
- **`SPREAD_GAIN` is 1.0 by default, not by measurement.** The radius is the measured spread in normalised units, which is honest but may not be legible once drawn. Retune against a rendered aura, not against a number.
- **The aura's "in tune" condition is undefined.** The spec says the aura closes over the dot; with a steady vowel's radius clamping to 0.03 and the nine targets 0.21 apart, that is a demanding criterion. Phase 3 decides whether covering the dot means `dist < radius` or something kinder.
- **Still no second real voice.** The cross-row check shows Gerstman normalisation surviving two *published* rows, which is evidence about the tables, not about a learner. `/ɛ/` fails it in both directions and `/u/` in one. A single near-native speaker recorded through the existing Record tab remains the highest-value thing outside this plan.

---

## Deviations during planning

Recorded because the spec, read literally, would have produced two defects.

**The female row's missing coverage was misdiagnosed.** The spec states that female `/i/`'s F2 of 2400 collides with the fixed `FILLERS` at 2600 and prescribes per-row fillers. Measured: the female row synthesises and measures correctly with the existing fillers at both 5000 and 5500 Hz — every F2 within 1%, all nine identifying. The actual blocker was the axis margin, female `/ɔ/` sitting 0.142 from the height midline against a `MARGIN` of 0.15. Task 1 therefore adds a per-row *margin* and a per-row *ceiling* and leaves the fillers alone, because per-row fillers would be a change with no failure behind it.

**A test for the ceiling trap would have passed vacuously.** The obvious Phase 2 test — synthesise `/u/`, measure it at the wrong ceiling, watch the guard catch the renumbering — does not work: a five-formant synthesis measures correctly at both 5000 and 5500 Hz because it gives the Burg fit exactly the poles it expects. The guard is therefore tested against out-of-range values directly, and `CLAUDE.md` gains a note so the next person does not rediscover it. This is the same bug class the project caught twice before, in the Python F-ratio and then the TypeScript one.

---

## Deviations during execution

**Task 2's own gate test was vacuous, exactly like the ceiling test this plan warned about.** The plan predicted that neutralising `VOICED_FRACTION_MIN` would fail `check_gate` on the noise and hiss rows. It did not: noise and hiss measure F1 near 1025 Hz and are rejected by the *range guard* whatever the voicing threshold says, so the gate could have been switched off entirely with the suite still green. Fixed by adding a **whispered `/i/`** — the same vocal tract with a noise source, so its formants are real and in range and only the pitch track can reject it. `test_formants.synth` gained a backward-compatible `voiced=False` noise source to build it. With that case present, the probe fails as intended.

**A whisper with a low F2 defeats the voicing gate.** Found while building that case: synthetic whispered `/i/` scores 0.00 and `/u/` 0.46, but whispered `/ɔ/` reaches **0.86 and is accepted as voiced** — Praat finds periodicity in noise whose energy sits low. The range guard cannot help, since a whisper's formants are the real ones, so a whispered open-back vowel gets placed. Recorded at `VOICED_FRACTION_MIN` and in `CLAUDE.md`; lowering the threshold would not fix it and would cost the honest rejections.

**The trail window is half-open, which the plan's fixture did not account for.** `aura()` filters on `e.t_ms > cutoff`, so an estimate exactly `TRAIL_S` old falls out. The planned fixture put eight points at 0..875 and evaluated at 1000, which silently dropped the first and left seven. The fixture now runs 125..1000; the implementation was right and is unchanged. Real ticks evaluate at the newest timestamp, where this never arises.

**Bypassing the calibration gate makes the socket test hang rather than fail.** With no gate the server sends nothing until the client speaks, so the client's first `receive_json` waits forever. The dependency is real — the check cannot pass without the gate — but the failure mode is a hang. The check was strengthened to assert the 1008 close as well as the error payload (a server that warned and then stayed open would otherwise have passed), and carries a comment saying that a hang there means `ws_tune` lost its gate.

**Measured per-tick cost: mean 6.7 ms, max 8.0 ms against the 125 ms hop.** Printed by `report_cost()` in `test_tune.py`, never asserted.
