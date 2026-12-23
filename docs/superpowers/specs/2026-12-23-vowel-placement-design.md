# Vowel placement: pin all three calibration corners, correct the `/ɛ/` datum

**Date:** 2026-12-23
**Status:** approved, not yet implemented
**Branch:** `phase3b-live-tuner`

## The problem

A learner on the live tuner reported that `/ɛ/` was unreachable and that a fronted
`/a/` was named as something else. Both are real, both were measured, and they
share one cause plus one bad reference datum.

### `/ɛ/` is not hard to reach, it is outside the speaker's vowel space

To land on the `/ɛ/` target, the reporting speaker must produce **F1 745 Hz with
F2 2166 Hz**. The front edge of their own calibrated space — the straight chord
from their `/i/` to their `/a/` — allows at most **F2 1627 Hz** at that openness.
The target sits 539 Hz beyond the edge of the space they calibrated.

### The female row's `/ɛ/` is the wrong datum

`CLAUDE.md` records that Calliope's `/ɛ/` is internally inconsistent — male:female
F1 ratio 1.44 where the rest of the row sits at 1.10–1.15 — and states that
**which row is wrong is not established**. It is established now. Normalising each
published row by its own corners and asking whether each vowel falls inside that
row's own `i–a–u` triangle:

```
                frontness   front edge allows
female  /ɛ/       0.742          0.589      outside its OWN speaker's triangle
male    /ɛ/       0.708          0.732      inside
```

An F1 of 650 Hz places female `/ɛ/` outside the triangle of the very speaker it
was measured from. The male row's `/ɛ/` does not have this problem. This is
independent of any learner's voice.

### Range normalisation leaves the open end of F2 unpinned

`corners_of` builds the box from `/i/`, `/a/` and `/u/`, but `normalise` scales F1
and F2 as two independent ranges. That pins `/i/` and `/u/` — both *close* vowels —
and pins `/a/`'s height, but nothing pins where `/a/` sits on the **frontness**
axis. The result for the reporting speaker:

```
          own /a/ frontness    reference /a/ frontness    drift
            0.172                   0.452                 0.280
```

Neighbouring targets are separated by about 0.25, so the bottom of the chart is
displaced by more than one whole vowel. That is the fronted-`/a/` report.

### Why the test suite could not see it

`test_placement.py`'s `check_cross_row` compares the two published rows against
each other. Their `/a/` frontness is 0.452 (female) and 0.375 (male) — the two
reference speakers have near-identically shaped triangles, agreeing to 0.077.
Nothing in the suite had a speaker whose triangle was a different *shape*, so the
load-bearing assumption of range normalisation was never exercised. It took a real
voice on the live tuner to expose it.

### Both faults must be fixed; neither alone suffices

Overshoot past the speaker's own `i→a` chord, in frontness units. `≤ 0` means
reachable:

```
variant                            /ɛ/        /a/     reachable?
today (rectangle, published ɛ)   +0.362     +0.280        no
datum fix only                   +0.093     +0.280        no
triangle map only                +0.154      0.000        no
triangle map + datum fix         -0.025      0.000       YES
```

For scale, a real `/e/` bows about +0.07 past the straight chord, so +0.093 is
still outside the usable region.

## The design

### 1. `normalise()` becomes a three-point affine map

Replace the two independent ranges with the unique affine map taking the
speaker's `i–a–u` onto the reference row's `i–a–u` in normalised space. An affine
map is determined by three points, so this is a strict generalisation: **for the
reference row mapping to itself it is the same map as the current rectangle**,
up to floating-point rounding.
Targets therefore do not move, and the chart furniture is untouched. Only the
learner's measured point moves.

```
            rectangle (today)        triangle (new)      target
  /i/      (0.003, 1.000)           (0.000, 1.000)      (0.000, 1.000)
  /a/      (1.000, 0.172)  drift    (1.000, 0.452)      (1.000, 0.452)
  /u/      (0.000, 0.000)           (0.000, 0.000)      (0.000, 0.000)
```

This remains Gerstman (1968) range normalisation in spirit — a per-speaker linear
map from their Hz to a shared space — but pins three corners instead of leaving
one axis-end free. The `targets.py` module docstring must be updated to say so
rather than continuing to claim a pure two-range implementation.

**Rejected alternative:** mapping both sides onto a fixed canonical triangle with
`/a/` at the chart's open-front vertex. Measured, it pushes `/e/` to frontness
1.073 — outside the trapezoid — because real vowel spaces bow outward past the
straight `i–a` chord. Mapping learner-onto-reference keeps every target where the
published data puts it.

### 2. The `/ɛ/` correction lives beside the published table

`REFERENCE` stays byte-for-byte as published. A separate `CORRECTIONS` mapping
overrides female `/ɛ/` F1 650 → 520, applied in `targets_for()`:

```python
# Calliope's female /ɛ/ F1 650 places it 0.153 outside its own speaker's
# i→a triangle; the male row's /ɛ/ sits inside. The row's male:female F1
# ratio is 1.44 here against 1.10–1.15 for every other vowel. 520 restores
# the row's own ratio and brings /ɛ/ inside the triangle it was measured in.
CORRECTIONS = {("female", "ɛ"): (520.0, 2000.0)}
```

Both numbers stay on screen. `CLAUDE.md`'s rule — "a reference table quietly
'corrected' by whoever typed it in is worse than one with a documented flaw" —
targets *quiet* correction; the published value remains readable beside the
override, and a test asserts it is still there. `CLAUDE.md`'s "do not fix the
table" note must be amended to record that the row question is now settled and
how.

### 3. Axis labels on the tuner's chart

`ipachart.ts` already draws `front / central / back` column heads and
`close / close-mid / open-mid / open` row heads that track the slanting front edge.
The tuner must show the same labels, so they move into `vowelspace.ts` — which
exists precisely so the two charts cannot drift — along with the `LEVEL` constant
they are positioned from. `ipachart.ts` then imports what it currently defines.

Lowercase, matching the app's existing voice (`lips`, `signal`, `rounding`) and the
house style; these are category names, not identifiers like `F1` or `jawOpen`.
The tuner's viewBox widens from `-40 -30 1000 740` to make room, following
`ipachart.ts`'s `-70 -92 1090 812`.

## Blast radius

Every caller already builds `Corners` from a full `{vowel: (F1, F2)}` table, so
`corners_of()` keeps its call shape — it gains the three points alongside the four
scalars. `pick_reference` and the degenerate-box guard read the scalars unchanged.
`normalise()` gains the reference row it maps into.

| file | change |
|---|---|
| `research/scripts/targets.py` | `CORRECTIONS`, affine `normalise`, `Corners` carries the three points, docstring |
| `research/scripts/tune.py` | `estimate()` gains `row`; call sites pass it |
| `research/server/app.py` | none — it imports `corners_of`, `pick_reference`, `targets_for` only, and reads `.f1_lo`-style scalars that survive |
| `research/scripts/speakers.py` | none — reads `.f2_hi` / `.f2_lo`, which survive |
| `web/src/vowelspace.ts` | `LEVEL`, axis-label drawing |
| `web/src/ipachart.ts` | import labels instead of defining them |
| `web/src/learn/tuner.ts` | draw labels, widen viewBox |
| `CLAUDE.md` | amend the `/ɛ/` trap note; record the new normalisation |

## Testing

- **`test_targets.py`** — every vowel, after corrections, lies inside its own row's
  `i–a–u` triangle. `/e/` is the one vowel that legitimately bows outward past the
  straight chord, so it is asserted against an explicit numeric bound (measured at
  +0.072 female, +0.006 male) rather than skipped — a skipped vowel would hide a
  regression. The published female `/ɛ/`
  value 650 is asserted still present in `REFERENCE`, so the correction can never
  silently become the table. Existing `/ɛ/` cross-row exemption is replaced by the
  correction and must be removed, not widened.
- **`test_placement.py`** — new invariant: a speaker's own three calibration
  corners map exactly onto the `/i/`, `/a/` and `/u/` targets. This is what the
  rectangle violated and what the fix guarantees; it fails on today's code. The
  existing axis-inversion probes must keep working.
- **`test_tune.py`, `test_tune_server.py`** — behaviour-unchanged regression.
- **`web`** — `npm run build` (typechecks) and `npm run check` (vowel space
  geometry). A screenshot of `/learn`, since that is what caught the chart
  rendering upside down before.
- **Verification that the tests bite:** revert the `CORRECTIONS` entry alone and
  confirm `test_targets.py` fails; revert the affine map alone and confirm
  `test_placement.py` fails.

## Out of scope

- **Four-corner calibration.** Considered and dropped: the quadrilateral's fourth
  corner is open-back `/ɑ/`, which modern standard French has merged into `/a/`,
  and Calliope's ten-column table carries no value for it. A learner-side fourth
  corner cannot be compared against a reference that has none.
- **The `/ws/tune` server death** reported in the same session — separate fault,
  still open, instrumentation in place.
- **Re-tuning the Praat ceiling** for the reporting speaker, whose `/a/` F1 of
  905 Hz and 5500 Hz ceiling are worth a second look independently.
