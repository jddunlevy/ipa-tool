# Learner Tuner Phase 1 — Targets & Calibration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the headless half of the learner instrument — a published French vowel reference table, per-speaker normalisation from calibration corner vowels, and the tests that prove a measured vowel lands at the right place in that space.

**Architecture:** One new module, `research/scripts/targets.py`, holding the Calliope (1989) reference formant table and the maths that maps a measured F1/F2 into a speaker-normalised vowel space. Calibration (a speaker's own `/i a u/` corner measurements) is stored beside the existing Praat ceiling in `speakers.json`. No camera, no socket, no UI — everything here is testable from the command line.

**Tech Stack:** Python 3.12 (`research/.venv`), numpy, parselmouth (via `lips.formants`), scipy (test synthesis only).

## Global Constraints

- Python **3.12** in `research/.venv`. MediaPipe ships no wheels for 3.13+; do not change the interpreter.
- `torch` and `transformers` stay **uninstalled**. Milestone 1 tests whether simple features suffice.
- **Tests are plain scripts, not pytest.** Match `test_formants.py` / `test_quality.py` / `test_classify.py`: a `main()`, printed table of results, `[PASS]`/`[FAIL]` line, `sys.exit(0 if ok else 1)`. There is no pytest in this project.
- **Keep scripts small.** One job per script, a `main()`, argparse where there are options.
- **Comments explain *why*,** at the point of the decision. One or two lines. Known-wrong defaults and non-obvious constraints are worth recording.
- **Never commit recordings.** Nothing in this phase touches `research/recordings/`.
- Identifiers keep their case in output: `F1`, `F2`, `jawOpen` are names.
- Run everything with `PYTHONIOENCODING=utf-8` — the console codepage is cp1252 and IPA glyphs raise `UnicodeEncodeError` without it.

---

## Source data

All numbers below come from Gendrot, C. & Adda-Decker, M. (2005), *Impact of duration on F1/F2 formant values of oral vowels*, Interspeech 2005, DOI 10.21437/Interspeech.2005-753.

Two tables in that paper matter and they are **not** interchangeable:

- **Table 3** — "Formant reference values used for French as inspired from read isolated sentences", itself citing **Calliope (1989), *La parole et son traitement automatique*, Masson**. These are idealised citation-form values. **This is the target table.**
- **Table 5** — measured corpus means from broadcast news. These are *reduced and centralised* relative to citation forms; the paper's whole finding is that short vowels undershoot their targets. Using these as pronunciation targets would teach a learner to under-articulate. **Used in this plan only as a cross-check, never as a target.**

Column order in both tables is `i y e ɛ a œ ø ɔ o u`. The published PDF renders `/ɛ/` and `/ɔ/` as font artefacts (`/1007`, `/1104`); their identity is fixed by column position and confirmed against the Table 4 filtering ranges.

### Verified before planning

Running the invariants against Table 3, **all six hold on both the male and female rows**:

| set | male | female |
|---|---|---|
| `/i y u/` | 2050 > 1800 > 850 | 2400 > 2050 > 850 |
| `/e ø o/` | 1950 > 1450 > 900 | 2300 > 1650 > 950 |
| `/ɛ œ ɔ/` | 1700 > 1450 > 1050 | 2000 > 1650 > 1200 |

Corner-box normalisation was also checked. **F2 normalises cleanly** — worst male/female disagreement 0.077. **F1 does not**: `/ɛ/` disagrees by 0.321 (male 0.429 vs female 0.750). The same check on Table 5 normalises cleanly in both axes (F1 0.103, F2 0.060), so the method is sound and the fault is in the source: Calliope's `/ɛ/` has a male:female F1 ratio of 1.44 where every other vowel sits at 1.1–1.15.

**How this plan handles it:** the published rows are stored **verbatim** — a reference table that has been quietly "corrected" is worse than one with a documented flaw. At runtime a speaker is matched to exactly one row, so the two never mix and the inconsistency cannot corrupt a learner's targets. Task 2's test asserts cross-row agreement with `/ɛ/` as an explicit, commented exception.

---

## File Structure

| file | responsibility |
|---|---|
| `research/scripts/targets.py` | **Create.** Reference table, corner extraction, normalisation, reference-row selection, nearest-vowel lookup. No I/O, no Praat, no file reads — pure data and arithmetic so it is trivially testable. |
| `research/scripts/test_targets.py` | **Create.** Premise invariants, normalisation properties, cross-row agreement, nearest-vowel identity. No hardware. |
| `research/scripts/test_placement.py` | **Create.** Synthetic end-to-end: synthesised vowel → `lips.formants` → normalise → nearest. The check that catches a transposed or inverted axis. |
| `research/scripts/speakers.py` | **Modify.** Add calibration read/write alongside the existing ceiling. |
| `research/scripts/test_formants.py` | **Modify.** Wrap the script body in `main()` so `synth()` can be imported without the module calling `sys.exit` on import. |

`targets.py` deliberately does **not** convert to SVG chart coordinates. That is drawing, it belongs in TypeScript with the rest of the rendering, and keeping it out means every function here is pure numbers and testable without a browser.

---

### Task 1: Reference table and the premise invariants

**Files:**
- Create: `research/scripts/targets.py`
- Test: `research/scripts/test_targets.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `REFERENCE: dict[str, dict[str, tuple[float, float]]]` keyed `"male"`/`"female"` then vowel → `(F1, F2)` in Hz; `NINE: tuple[str, ...]` the nine study vowels; `CORNER_VOWELS: tuple[str, str, str]` = `("i", "a", "u")`; `SETS: dict[str, tuple[str, str, str]]` the three minimal sets as `(front_unrounded, front_rounded, back_rounded)`.

- [ ] **Step 1: Write the failing test**

Create `research/scripts/test_targets.py`:

```python
"""Check the published French vowel targets say what the project assumes.

The numbers are someone else's (Calliope 1989, via Gendrot & Adda-Decker 2005);
what this file guards is that they encode the contrast the project is built on.
If a future edit mis-transcribes a cell, an invariant breaks rather than the
targets quietly drifting.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import CORNER_VOWELS, NINE, REFERENCE, SETS


def check_invariants() -> bool:
    """F2 of a front rounded vowel sits between its unrounded and back partners.

    This is the premise: /y ø œ/ are front (high F2, like /i e ɛ/) *and* rounded
    (which lowers F2 toward /u o ɔ/). If that ordering fails, the vowels are not
    arranged the way the whole tool assumes.
    """
    ok = True
    print(f"{'set':12s} {'row':8s} {'F2 ordering':34s} result")
    for name, (fu, fr, br) in SETS.items():
        for row in ("male", "female"):
            t = REFERENCE[row]
            a, b, c = t[fu][1], t[fr][1], t[br][1]
            good = a > b > c
            ok &= good
            print(f"{name:12s} {row:8s} "
                  f"{f'{fu} {a:.0f} > {fr} {b:.0f} > {br} {c:.0f}':34s} "
                  f"{'OK' if good else 'VIOLATED'}")
    return ok


def check_height() -> bool:
    """F1 rises from close to open down each column of the chart."""
    columns = [("i", "e", "ɛ"), ("y", "ø", "œ"), ("u", "o", "ɔ")]
    ok = True
    print(f"\n{'column':12s} {'row':8s} {'F1 ordering':34s} result")
    for close, mid, open_ in columns:
        for row in ("male", "female"):
            t = REFERENCE[row]
            a, b, c = t[close][0], t[mid][0], t[open_][0]
            good = a <= b < c
            ok &= good
            print(f"{'/'.join((close, mid, open_)):12s} {row:8s} "
                  f"{f'{close} {a:.0f} <= {mid} {b:.0f} < {open_} {c:.0f}':34s} "
                  f"{'OK' if good else 'VIOLATED'}")
    return ok


def check_coverage() -> bool:
    """Every study vowel plus /a/ has a value in both rows."""
    need = set(NINE) | set(CORNER_VOWELS)
    ok = True
    for row in ("male", "female"):
        missing = need - set(REFERENCE[row])
        ok &= not missing
        print(f"\n{row}: {len(REFERENCE[row])} vowels"
              + (f" — MISSING {sorted(missing)}" if missing else " — complete"))
    return ok


def main() -> int:
    ok = check_coverage()
    ok &= check_invariants()
    ok &= check_height()
    print("\n[PASS] vowel targets validated" if ok else "\n[FAIL] targets violate the premise")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Run test to verify it fails**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: FAIL with `ModuleNotFoundError: No module named 'targets'`

- [ ] **Step 3: Write minimal implementation**

Create `research/scripts/targets.py`:

```python
"""Published French vowel targets, and the maths that puts a voice on the chart.

Where "correct" comes from. The acoustic half of the learner instrument needs an
outside authority, because a model trained on a learner's own attempts can only
report that they are consistent, not that they are right.

Source: Gendrot, C. & Adda-Decker, M. (2005), "Impact of duration on F1/F2
formant values of oral vowels", Interspeech 2005, Table 3 — itself citing
Calliope (1989), "La parole et son traitement automatique", Masson.

Table 3 and not that paper's Table 5. Table 3 is citation-form reference values;
Table 5 is measured broadcast-news means, which the paper itself shows are
centralised by target undershoot. Teaching a learner to hit Table 5 would be
teaching them to under-articulate.

Both the male and female rows are stored exactly as published, including a known
inconsistency in /ɛ/ (see test_targets.py). A reference table quietly "corrected"
by whoever typed it in is worse than one with a documented flaw; a speaker is
matched to one row at runtime, so the rows never mix.
"""

from __future__ import annotations

from typing import NamedTuple

# The nine vowels under study. /a/ is deliberately not among them - it is a
# calibration corner only, needed to anchor the open end of the F1 range.
NINE = ("i", "y", "u", "e", "ø", "o", "ɛ", "œ", "ɔ")

# The three extremes of the vowel space. A speaker says these to calibrate.
CORNER_VOWELS = ("i", "a", "u")

# Each minimal set as (front unrounded, front rounded, back rounded) - the order
# the premise's F2 ordering runs in.
SETS = {
    "high": ("i", "y", "u"),
    "mid-closed": ("e", "ø", "o"),
    "mid-open": ("ɛ", "œ", "ɔ"),
}

# (F1, F2) in Hz. Transcribed from Table 3, whose column order is
# i y e ɛ a œ ø ɔ o u.
REFERENCE: dict[str, dict[str, tuple[float, float]]] = {
    "male": {
        "i": (300.0, 2050.0),
        "y": (300.0, 1800.0),
        "e": (350.0, 1950.0),
        "ɛ": (450.0, 1700.0),
        "a": (650.0, 1300.0),
        "œ": (500.0, 1450.0),
        "ø": (400.0, 1450.0),
        "ɔ": (550.0, 1050.0),
        "o": (400.0, 900.0),
        "u": (350.0, 850.0),
    },
    "female": {
        "i": (350.0, 2400.0),
        "y": (350.0, 2050.0),
        "e": (450.0, 2300.0),
        "ɛ": (650.0, 2000.0),
        "a": (750.0, 1550.0),
        "œ": (550.0, 1650.0),
        "ø": (450.0, 1650.0),
        "ɔ": (600.0, 1200.0),
        "o": (450.0, 950.0),
        "u": (350.0, 850.0),
    },
}
```

- [ ] **Step 4: Run test to verify it passes**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: PASS — `[PASS] vowel targets validated`, with all six F2 orderings and all six F1 orderings printing `OK`.

- [ ] **Step 5: Commit**

```bash
git add research/scripts/targets.py research/scripts/test_targets.py
git commit -m "Add published French vowel reference targets

Calliope 1989 citation-form values via Gendrot & Adda-Decker 2005 Table 3,
not that paper's Table 5 - Table 5 is measured broadcast-news means, which
the paper itself shows are centralised by target undershoot, so they would
teach a learner to under-articulate.

test_targets.py guards the premise rather than the numbers: F2 of each front
rounded vowel must sit between its unrounded and back partners. All six
orderings hold on both published rows."
```

---

### Task 2: Corner normalisation

**Files:**
- Modify: `research/scripts/targets.py`
- Test: `research/scripts/test_targets.py`

**Interfaces:**
- Consumes: `REFERENCE`, `CORNER_VOWELS` from Task 1.
- Produces:
  - `class Corners(NamedTuple)` with fields `f1_lo: float, f1_hi: float, f2_lo: float, f2_hi: float`
  - `corners_of(table: dict[str, tuple[float, float]]) -> Corners`
  - `normalise(f1: float, f2: float, corners: Corners) -> tuple[float, float]` returning `(height, frontness)` where height 0 = close, 1 = open; frontness 0 = back, 1 = front
  - `normalise_table(table: dict[str, tuple[float, float]]) -> dict[str, tuple[float, float]]`

- [ ] **Step 1: Write the failing test**

Append to `research/scripts/test_targets.py`, above `main()`:

```python
# /ɛ/ is excluded from the cross-row F1 check. Calliope gives it a male:female
# F1 ratio of 1.44 (450 vs 650) where every other vowel sits at 1.1-1.15, so
# after normalisation the two rows disagree by 0.32 on that vowel alone. The
# same check against the paper's measured Table 5 agrees to 0.10, so the method
# is sound and the source is not. Stored as published; excluded here knowingly.
F1_CROSS_ROW_EXCEPTIONS = {"ɛ"}

# 0.15 is one rounding quantum of the source, not a number picked to make this
# pass. Calliope reports to the nearest 50 Hz, and 50 Hz across male /u/'s F1
# span (300-650) is 0.143 - so /u/ cannot agree to better than that no matter
# how good the normalisation is. /ɛ/ still misses by 0.321, over twice this, so
# the check keeps its teeth: a mis-transcription of more than one quantum fails.
F1_TOLERANCE = 0.15
F2_TOLERANCE = 0.10


def check_corners_anchor() -> bool:
    """Normalising a table by its own corners must pin those corners exactly."""
    ok = True
    for row in ("male", "female"):
        n = normalise_table(REFERENCE[row])
        checks = [
            ("/a/ height", n["a"][0], 1.0),
            ("/i/ frontness", n["i"][1], 1.0),
            ("/u/ frontness", n["u"][1], 0.0),
        ]
        for label, got, want in checks:
            good = abs(got - want) < 1e-9
            ok &= good
            print(f"{row:8s} {label:16s} {got:.4f} (want {want})  "
                  f"{'OK' if good else 'WRONG'}")
    return ok


def check_cross_row() -> bool:
    """Both published rows should describe the same vowel space once normalised.

    If they do not, either a cell is mis-transcribed or the normalisation is
    wrong - this is what caught the /ɛ/ anomaly in the source.
    """
    nm = normalise_table(REFERENCE["male"])
    nf = normalise_table(REFERENCE["female"])
    ok = True
    print(f"\n{'vowel':7s} {'dHeight':>9s} {'dFront':>8s}  result")
    for v in sorted(set(NINE) | set(CORNER_VOWELS)):
        d1 = abs(nm[v][0] - nf[v][0])
        d2 = abs(nm[v][1] - nf[v][1])
        skip = v in F1_CROSS_ROW_EXCEPTIONS
        good = (skip or d1 <= F1_TOLERANCE) and d2 <= F2_TOLERANCE
        ok &= good
        note = " (F1 exempt)" if skip else ""
        print(f"  {v:5s} {d1:9.3f} {d2:8.3f}  {'OK' if good else 'TOO FAR'}{note}")
    return ok


def check_ordering_survives() -> bool:
    """The premise must still hold after normalisation, not just in raw Hz."""
    ok = True
    print(f"\n{'set':12s} {'row':8s} frontness ordering")
    for name, (fu, fr, br) in SETS.items():
        for row in ("male", "female"):
            n = normalise_table(REFERENCE[row])
            a, b, c = n[fu][1], n[fr][1], n[br][1]
            good = a > b > c
            ok &= good
            print(f"{name:12s} {row:8s} {a:.3f} > {b:.3f} > {c:.3f}  "
                  f"{'OK' if good else 'VIOLATED'}")
    return ok
```

Change the import line at the top of the file to:

```python
from targets import CORNER_VOWELS, NINE, REFERENCE, SETS, normalise_table
```

And extend `main()`:

```python
def main() -> int:
    ok = check_coverage()
    ok &= check_invariants()
    ok &= check_height()
    ok &= check_corners_anchor()
    ok &= check_cross_row()
    ok &= check_ordering_survives()
    print("\n[PASS] vowel targets validated" if ok else "\n[FAIL] targets violate the premise")
    return 0 if ok else 1
```

- [ ] **Step 2: Run test to verify it fails**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: FAIL with `ImportError: cannot import name 'corners_of' from 'targets'`

- [ ] **Step 3: Write minimal implementation**

Append to `research/scripts/targets.py`:

```python
class Corners(NamedTuple):
    """The box a speaker's vowel space sits in, from their /i a u/.

    Normalising into this box is what makes a deep voice and a high voice
    comparable: the same vowel can differ by hundreds of Hz between speakers
    while sitting at the same relative position in each of their spaces.
    """

    f1_lo: float
    f1_hi: float
    f2_lo: float
    f2_hi: float


def corners_of(table: dict[str, tuple[float, float]]) -> Corners:
    """Extract the normalisation box from a {vowel: (F1, F2)} mapping.

    f1_lo takes the *lower* of /i/ and /u/ rather than averaging them: both are
    close vowels, and the closest one defines where the close end of this
    speaker's range actually is.
    """
    missing = [v for v in CORNER_VOWELS if v not in table]
    if missing:
        raise ValueError(f"missing corner vowels: {missing}")
    i, a, u = (table[v] for v in CORNER_VOWELS)
    return Corners(f1_lo=min(i[0], u[0]), f1_hi=a[0], f2_lo=u[1], f2_hi=i[1])


def normalise(f1: float, f2: float, corners: Corners) -> tuple[float, float]:
    """One measured point -> (height, frontness), each roughly 0..1.

    height    0 = as close as this speaker gets, 1 = as open as /a/
    frontness 0 = as back as /u/,                1 = as front as /i/

    Deliberately not clamped. A value outside 0..1 means the speaker went past
    their own calibrated corner, which is real information - clamping would hide
    a mis-set Praat ceiling or a bad calibration behind a plausible number.
    """
    f1_span = corners.f1_hi - corners.f1_lo
    f2_span = corners.f2_hi - corners.f2_lo
    if f1_span <= 0 or f2_span <= 0:
        raise ValueError(f"degenerate vowel space: {corners}")
    return ((f1 - corners.f1_lo) / f1_span,
            (f2 - corners.f2_lo) / f2_span)


def normalise_table(table: dict[str, tuple[float, float]]
                    ) -> dict[str, tuple[float, float]]:
    """Normalise a whole table by its own corners."""
    corners = corners_of(table)
    return {v: normalise(f1, f2, corners) for v, (f1, f2) in table.items()}
```

- [ ] **Step 4: Run test to verify it passes**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: PASS. `/a/ height` = 1.0000, `/i/ frontness` = 1.0000, `/u/ frontness` = 0.0000 on both rows; cross-row table shows `/ɛ/` marked `(F1 exempt)` and every other row within tolerance; all six normalised frontness orderings `OK`.

- [ ] **Step 5: Commit**

```bash
git add research/scripts/targets.py research/scripts/test_targets.py
git commit -m "Add corner-vowel normalisation for the vowel space

A measured F1/F2 means nothing until it is placed in the speaker's own
range - the same vowel differs by hundreds of Hz between a deep and a high
voice. Normalising by each speaker's /i a u/ box makes them comparable.

Not clamped to 0..1 on purpose: a value past a calibrated corner is real
information about a bad ceiling or a bad calibration, and clamping would
hide it behind a plausible number.

The cross-row test is what found the /ɛ/ anomaly in Calliope - a 1.44
male:female F1 ratio against 1.1-1.15 everywhere else. Exempted explicitly
with the reasoning recorded, rather than the table being silently edited."
```

---

### Task 3: Reference selection and nearest vowel

**Files:**
- Modify: `research/scripts/targets.py`
- Test: `research/scripts/test_targets.py`

**Interfaces:**
- Consumes: `REFERENCE`, `Corners`, `corners_of`, `normalise`, `normalise_table` from Tasks 1–2.
- Produces:
  - `pick_reference(corners: Corners) -> str` returning `"male"` or `"female"`
  - `targets_for(row: str) -> dict[str, tuple[float, float]]` — normalised targets for the nine, keyed by vowel
  - `nearest(f1: float, f2: float, corners: Corners, row: str) -> tuple[str, float]` — `(vowel, distance)` in normalised space

- [ ] **Step 1: Write the failing test**

Append to `research/scripts/test_targets.py`, above `main()`:

```python
def check_reference_pick() -> bool:
    """A row's own corners must select that row."""
    ok = True
    for row in ("male", "female"):
        got = pick_reference(corners_of(REFERENCE[row]))
        good = got == row
        ok &= good
        print(f"corners of {row:8s} -> {got:8s}  {'OK' if good else 'WRONG'}")
    return ok


def check_nearest_identity() -> bool:
    """Each reference vowel, fed back in, must identify as itself.

    This is the end-to-end shape of the real lookup with the measurement step
    removed, so a failure here is a transposed axis rather than bad audio.
    """
    ok = True
    print(f"\n{'row':8s} {'vowel':7s} {'identified':12s} {'dist':>7s}  result")
    for row in ("male", "female"):
        corners = corners_of(REFERENCE[row])
        for v in NINE:
            f1, f2 = REFERENCE[row][v]
            got, dist = nearest(f1, f2, corners, row)
            good = got == v and dist < 1e-9
            ok &= good
            print(f"{row:8s} {v:7s} {got:12s} {dist:7.4f}  "
                  f"{'OK' if good else 'WRONG'}")
    return ok


def check_targets_cover_nine() -> bool:
    """targets_for returns exactly the nine study vowels - /a/ is not a target."""
    ok = True
    for row in ("male", "female"):
        keys = set(targets_for(row))
        good = keys == set(NINE)
        ok &= good
        print(f"{row:8s} targets = {len(keys)} vowels  "
              f"{'OK' if good else f'WRONG: {sorted(keys)}'}")
    return ok
```

Extend the import line to:

```python
from targets import (CORNER_VOWELS, NINE, REFERENCE, SETS, corners_of,
                     nearest, normalise_table, pick_reference, targets_for)
```

Extend `main()`:

```python
    ok &= check_reference_pick()
    ok &= check_nearest_identity()
    ok &= check_targets_cover_nine()
```

(insert these three lines after `ok &= check_ordering_survives()`)

- [ ] **Step 2: Run test to verify it fails**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: FAIL with `ImportError: cannot import name 'nearest' from 'targets'`

- [ ] **Step 3: Write minimal implementation**

Append to `research/scripts/targets.py`:

```python
def pick_reference(corners: Corners) -> str:
    """Which published row best matches this speaker's measured corners.

    Chosen by corner geometry rather than asked as a question, because the row
    is an acoustic fact about a vocal tract and a learner has no way to know
    which published column fits their voice. Mean relative error across the four
    corner quantities - relative, so the wide F2 span does not dominate the
    narrow F1 one.
    """
    best, best_err = "male", float("inf")
    for row, table in REFERENCE.items():
        ref = corners_of(table)
        err = sum(abs(a - b) / b for a, b in zip(corners, ref)) / len(ref)
        if err < best_err:
            best, best_err = row, err
    return best


def targets_for(row: str) -> dict[str, tuple[float, float]]:
    """Normalised target positions for the nine study vowels.

    /a/ is normalised alongside them but dropped from the result: it anchors the
    open end of the F1 range and is not something this tool coaches.
    """
    if row not in REFERENCE:
        raise ValueError(f"unknown reference row {row!r}")
    full = normalise_table(REFERENCE[row])
    return {v: full[v] for v in NINE}


def nearest(f1: float, f2: float, corners: Corners, row: str
            ) -> tuple[str, float]:
    """Which of the nine this measurement is closest to, and how far off.

    Euclidean in normalised space, both axes weighted equally - after
    normalisation height and frontness are each 0..1 fractions of the speaker's
    own range, so they are already commensurate.
    """
    h, fr = normalise(f1, f2, corners)
    scored = [
        (v, ((h - th) ** 2 + (fr - tfr) ** 2) ** 0.5)
        for v, (th, tfr) in targets_for(row).items()
    ]
    return min(scored, key=lambda pair: pair[1])
```

- [ ] **Step 4: Run test to verify it passes**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: PASS. Both rows select themselves; all 18 reference vowels identify as themselves at distance 0.0000; both rows report 9 targets.

- [ ] **Step 5: Commit**

```bash
git add research/scripts/targets.py research/scripts/test_targets.py
git commit -m "Add reference-row selection and nearest-vowel lookup

The published table has a male and a female row and they are not
interchangeable. Which one fits is an acoustic fact about a vocal tract, so
it is inferred from the speaker's calibrated corners rather than asked as a
question a learner cannot answer.

nearest() is Euclidean with both axes equally weighted, which is only valid
because normalisation already made height and frontness fractions of the
same speaker's own range."
```

---

### Task 4: Calibration storage

**Files:**
- Modify: `research/scripts/speakers.py`
- Test: `research/scripts/test_targets.py`

**Interfaces:**
- Consumes: `CORNER_VOWELS` from Task 1; the existing `load`/`save` in `speakers.py`.
- Produces:
  - `set_calibration(speaker: str, measured: dict[str, tuple[float, float]]) -> dict[str, list[float]]`
  - `calibration_for(speaker: str | None) -> dict[str, tuple[float, float]] | None`

Stored shape inside `speakers.json`, alongside the existing `maxFormant`:

```json
{ "jaxon2": { "maxFormant": 5000.0,
              "calibration": { "i": [273.9, 2283.9], "a": [700.1, 1310.4], "u": [330.2, 860.7] } } }
```

- [ ] **Step 1: Write the failing test**

Append to `research/scripts/test_targets.py`, above `main()`:

```python
def check_calibration_roundtrip() -> bool:
    """Calibration survives a save/load, and an incomplete one is refused.

    Points speakers.SPEAKERS_PATH at a temporary file for the duration rather
    than writing to the committed research/speakers.json under a throwaway name.
    Cleanup-on-exit would leave real speaker settings damaged if this test
    crashed partway, and speakers.json is a file the project commits.
    """
    import tempfile

    import speakers

    name = "calibration-probe"
    measured = {"i": (280.0, 2300.0), "a": (700.0, 1300.0), "u": (330.0, 860.0)}
    ok = True
    original_path = speakers.SPEAKERS_PATH
    tmpdir = tempfile.TemporaryDirectory()
    speakers.SPEAKERS_PATH = Path(tmpdir.name) / "speakers.json"
    try:
        speakers.set_calibration(name, measured)
        got = speakers.calibration_for(name)
        good = got is not None and all(
            abs(got[v][0] - measured[v][0]) < 1e-6
            and abs(got[v][1] - measured[v][1]) < 1e-6
            for v in CORNER_VOWELS)
        ok &= good
        print(f"calibration round-trip  {'OK' if good else f'WRONG: {got}'}")

        # The ceiling must survive writing a calibration beside it.
        speakers.set_ceiling(name, 5000.0)
        speakers.set_calibration(name, measured)
        kept = speakers.ceiling_for(name) == 5000.0
        ok &= kept
        print(f"ceiling preserved       {'OK' if kept else 'CLOBBERED'}")

        # A partial calibration is worse than none - it would silently skew the
        # whole space - so it must be refused rather than stored.
        try:
            speakers.set_calibration(name, {"i": (280.0, 2300.0)})
            print("partial rejected        WRONG: accepted")
            ok = False
        except ValueError:
            print("partial rejected        OK")

        missing = speakers.calibration_for("someone-who-never-calibrated") is None
        ok &= missing
        print(f"unknown speaker -> None {'OK' if missing else 'WRONG'}")
    finally:
        speakers.SPEAKERS_PATH = original_path
        tmpdir.cleanup()
    return ok
```

Extend `main()` with:

```python
    ok &= check_calibration_roundtrip()
```

- [ ] **Step 2: Run test to verify it fails**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: FAIL with `AttributeError: module 'speakers' has no attribute 'set_calibration'`

- [ ] **Step 3: Write minimal implementation**

Append to `research/scripts/speakers.py`:

```python
def set_calibration(speaker: str, measured: dict[str, tuple[float, float]]
                    ) -> dict[str, list[float]]:
    """Record a speaker's measured corner vowels. Returns what was stored.

    All three corners or none. A partial calibration is worse than no
    calibration: it would still produce a normalisation box, just a wrong one,
    and every target placed in it would be quietly off.
    """
    from targets import CORNER_VOWELS

    missing = [v for v in CORNER_VOWELS if v not in measured]
    if missing:
        raise ValueError(f"calibration needs all of {CORNER_VOWELS}, missing {missing}")

    entry = {}
    for v in CORNER_VOWELS:
        f1, f2 = measured[v]
        if not (f1 > 0 and f2 > 0):
            raise ValueError(f"calibration for /{v}/ has non-positive formants: {(f1, f2)}")
        entry[v] = [float(f1), float(f2)]

    data = load()
    # setdefault, not assignment: the Praat ceiling lives in the same entry and
    # must survive a recalibration.
    data.setdefault(str(speaker), {})["calibration"] = entry
    save(data)
    return entry


def calibration_for(speaker: str | None) -> dict[str, tuple[float, float]] | None:
    """A speaker's stored corner vowels, or None if they have not calibrated."""
    from targets import CORNER_VOWELS

    if not speaker:
        return None
    entry = (load().get(str(speaker)) or {}).get("calibration")
    if not isinstance(entry, dict):
        return None
    try:
        out = {v: (float(entry[v][0]), float(entry[v][1])) for v in CORNER_VOWELS}
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return out
```

- [ ] **Step 4: Run test to verify it passes**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: PASS, with `calibration round-trip OK`, `ceiling preserved OK`, `partial rejected OK`, `unknown speaker -> None OK`.

- [ ] **Step 5: Verify the committed speakers.json was never touched**

```powershell
git diff --exit-code research/speakers.json; echo "exit=$LASTEXITCODE"
```

Expected: `exit=0` and no diff output. The test redirects `SPEAKERS_PATH` to a
temporary file, so a clean result here confirms the redirection worked rather
than merely that cleanup ran.

- [ ] **Step 6: Commit**

```bash
git add research/scripts/speakers.py research/scripts/test_targets.py
git commit -m "Store per-speaker calibration beside the Praat ceiling

The corner vowels belong to the voice, like the ceiling does, so they live
in the same speakers.json entry and are written with setdefault so neither
clobbers the other.

All three corners or none. A partial calibration still yields a
normalisation box, just a wrong one, and every target placed in it would be
quietly off - which is the same failure mode as a wrong ceiling."
```

---

### Task 5: Synthetic end-to-end placement

**Files:**
- Modify: `research/scripts/test_formants.py`
- Create: `research/scripts/test_placement.py`

**Interfaces:**
- Consumes: `synth` and `SR` from `test_formants`; `formants` from `lips`; `corners_of`, `nearest`, `pick_reference`, `REFERENCE`, `NINE` from `targets`.
- Produces: nothing — this is the capstone check.

This is the task that earns the phase. Tasks 1–3 prove the arithmetic is self-consistent; only this one proves a **measured** vowel lands in the right place, which is where a transposed or inverted axis shows up. `CLAUDE.md` records that this project has shipped an upside-down vowel chart before.

- [ ] **Step 1: Make `synth` importable**

`test_formants.py` currently runs its whole body at import and calls `sys.exit`, so importing `synth` from it would terminate the importing process. Wrap the script body in `main()`.

In `research/scripts/test_formants.py`, replace everything from the comment line
`# French cardinal vowels (Calliope/Gendrot-Adda values, male-ish), + F4/F5 fillers`
to the end of the file with:

```python
# French cardinal vowels (Calliope/Gendrot-Adda values, male-ish), + F4/F5 fillers
CASES = {
    "i": (280, 2250, 2900, 3600, 4500),
    "y": (300, 1900, 2200, 3500, 4500),
    "u": (320,  800, 2400, 3400, 4500),
    "e": (400, 2100, 2650, 3500, 4500),
    "o": (430,  850, 2500, 3400, 4500),
    "a": (750, 1200, 2600, 3500, 4500),
}


def main() -> int:
    print(f"{'vowel':6s} {'target F1/F2':>14s} {'measured F1/F2':>16s}   err%")
    worst = 0.0
    for v, fs in CASES.items():
        got = formants(synth(fs), SR)
        g1, g2 = got["F1"], got["F2"]
        e1 = abs(g1 - fs[0]) / fs[0] * 100
        e2 = abs(g2 - fs[1]) / fs[1] * 100
        worst = max(worst, e1, e2)
        print(f"{v:6s} {str(fs[0]) + '/' + str(fs[1]):>14s} {f'{g1:.0f}/{g2:.0f}':>16s}"
              f"   {e1:.1f}/{e2:.1f}")
    print(f"\nworst F1/F2 error: {worst:.1f}%")
    ok = worst <= 10
    print("[PASS] formant extraction validated" if ok else "[FAIL]")
    return 0 if ok else 1


# Wrapped in main() so test_placement.py can import synth() without this
# module running its own checks and calling sys.exit on import.
if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Confirm the refactor changed nothing**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_formants.py
```

Expected: unchanged PASS — `worst F1/F2 error: 3.7%`, `[PASS] formant extraction validated`.

And confirm importing is now side-effect free:

```powershell
research\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'research/scripts'); import test_formants; print('imported clean')"
```

Expected: `imported clean` and nothing else.

- [ ] **Step 3: Write the failing test**

Create `research/scripts/test_placement.py`:

```python
"""Does a *measured* vowel land on the right target? Synthetic, no hardware.

test_targets.py proves the arithmetic is self-consistent. This proves the whole
chain - synthesise a vowel with known formants, measure it through the same
Praat path the real app uses, normalise it against a synthesised calibration,
and ask which of the nine it is.

This is the check that catches a transposed or inverted axis. The project has
shipped an upside-down vowel chart before, and no amount of internally
consistent arithmetic would have caught it.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lips import formants
from targets import NINE, REFERENCE, corners_of, nearest, pick_reference
from test_formants import SR, synth

# Higher formants are fillers: Praat's Burg fit expects ~5 poles below the
# ceiling, and a signal with fewer invents one, shifting F2 into F3.
FILLERS = (2600.0, 3500.0, 4500.0)

# 5000 Hz, not the 5500 default. These are synthesised from the male reference
# row, and the paper this table comes from used 5000 for male voices.
CEILING = 5000.0


def measure(f1: float, f2: float) -> tuple[float, float]:
    """Synthesise a vowel at (f1, f2) and measure it back through Praat."""
    got = formants(synth((f1, f2) + FILLERS), SR, CEILING)
    return got["F1"], got["F2"]


def main() -> int:
    row = "male"
    table = REFERENCE[row]

    # Calibrate from *measured* corners, not the published ones - this is what
    # the real app does, and it means any bias in the measurement cancels
    # instead of showing up as a placement error.
    measured_corners = {v: measure(*table[v]) for v in ("i", "a", "u")}
    corners = corners_of(measured_corners)

    picked = pick_reference(corners)
    print(f"calibration -> reference row {picked!r} (expected {row!r})")
    ok = picked == row

    print(f"\n{'vowel':7s} {'target F1/F2':>14s} {'measured':>14s} "
          f"{'identified':>11s} {'dist':>7s}  result")
    for v in NINE:
        t1, t2 = table[v]
        m1, m2 = measure(t1, t2)
        got, dist = nearest(m1, m2, corners, row)
        good = got == v
        ok &= good
        print(f"{v:7s} {f'{t1:.0f}/{t2:.0f}':>14s} {f'{m1:.0f}/{m2:.0f}':>14s} "
              f"{got:>11s} {dist:7.3f}  {'OK' if good else 'MISPLACED'}")

    print("\n[PASS] placement validated" if ok
          else "\n[FAIL] a measured vowel landed on the wrong target")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run it**

```powershell
$env:PYTHONIOENCODING="utf-8"; research\.venv\Scripts\python.exe research\scripts\test_placement.py
```

Expected: PASS — reference row resolves to `'male'`, and all nine vowels identify as themselves.

**If a vowel is misplaced, do not loosen the test.** In order of likelihood:

1. **`/ø/` and `/œ/` confused** — expected and acceptable *only* if it happens in one direction at a small distance. They share an F2 of 1450 in the male row and differ only in F1, so they are genuinely 100 Hz apart on one axis. If this is the sole failure, record it in the output rather than changing the assertion, and raise it before proceeding to Phase 2 — it bears directly on the `/œ/` problem in the existing data.
2. **Back vowels landing front, or `/u/` and `/o/` swapped** — a formant-numbering failure, not a placement failure. Check `CEILING`; at 5500 Hz Praat inserts a spurious formant and reports F2 as F3.
3. **Everything mirrored top-to-bottom or left-to-right** — an inverted axis in `normalise`. This is the bug the test exists to catch.

- [ ] **Step 5: Commit**

```bash
git add research/scripts/test_formants.py research/scripts/test_placement.py
git commit -m "Add synthetic end-to-end placement check

Synthesise a vowel with known formants, measure it through the same Praat
path the app uses, normalise against a synthesised calibration, and ask
which of the nine it is. Calibration corners are measured rather than taken
from the table, so measurement bias cancels instead of reading as placement
error.

This is the check that catches a transposed or inverted axis - internally
consistent arithmetic cannot, and this project has shipped an upside-down
vowel chart before.

test_formants.py wrapped in main() so synth() imports without it running
its own checks and exiting."
```

---

### Task 6: Wire the phase into the documented verification set

**Files:**
- Modify: `CLAUDE.md:` the "Verifying changes" block
- Modify: `README.md:` the hardware-free check section

**Interfaces:**
- Consumes: the test scripts from Tasks 1–5.
- Produces: nothing.

- [ ] **Step 1: Add the new tests to CLAUDE.md**

In `CLAUDE.md`, under `## Verifying changes`, replace the first line of the code block so the list reads:

```powershell
python research\scripts\test_formants.py                       # no hardware
python research\scripts\test_targets.py                        # no hardware
python research\scripts\test_placement.py                      # no hardware
python research\scripts\check_setup.py --frames 60 --no-show   # camera only
python research\scripts\check_setup.py                         # full, interactive
cd web; npm run build                                          # also typechecks
```

- [ ] **Step 2: Record the Calliope /ɛ/ trap**

In `CLAUDE.md`, under `## Known traps`, append:

```markdown
- **Calliope's reference `/ɛ/` is internally inconsistent.** Its male:female F1
  ratio is 1.44 (450 vs 650) where every other vowel sits at 1.1–1.15, so the
  two published rows disagree by 0.32 after normalisation on that vowel alone.
  The same check against the paper's measured table agrees to 0.10, so the
  method is sound and the source is not. Both rows are stored as published and
  `test_targets.py` exempts `/ɛ/` from the cross-row F1 check explicitly — do
  not "fix" the table, and do not widen the tolerance to make the exemption
  unnecessary.
```

- [ ] **Step 3: Add the tests to README.md**

In `README.md`, in the section that currently reads "A pure-software check of the formant maths, no hardware needed:", replace the code block with:

```powershell
python research\scripts\test_formants.py    # formant extraction
python research\scripts\test_targets.py     # vowel targets + normalisation
python research\scripts\test_placement.py   # a measured vowel lands on the right target
```

- [ ] **Step 4: Run the whole hardware-free set**

```powershell
$env:PYTHONIOENCODING="utf-8"
research\.venv\Scripts\python.exe research\scripts\test_formants.py
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_quality.py
research\.venv\Scripts\python.exe research\scripts\test_classify.py
```

Expected: five `[PASS]` lines, no `[FAIL]`.

- [ ] **Step 5: Commit**

```bash
git add CLAUDE.md README.md
git commit -m "Document the Phase 1 tests and the Calliope /e-open/ trap

Both new checks are hardware-free, so they join the set that runs before
touching a camera. The /ɛ/ inconsistency is written down as a trap because
the obvious 'fix' - editing the table or widening the tolerance - destroys
the thing the test is there to detect."
```

---

## Done when

- `test_targets.py` and `test_placement.py` both print `[PASS]`.
- `test_formants.py`, `test_quality.py` and `test_classify.py` still print `[PASS]`.
- `research/speakers.json` contains no test speaker and its real entries are unchanged.
- `targets.py` has no imports from `lips`, `quality` or `classify` — it stays pure data and arithmetic.
- `CLAUDE.md` and `README.md` list the new checks.

## Explicitly not in this phase

The WebSocket, the voicing gate, the range guards, the monotonic clock, the `/learn` route, the aura, the ghost, the rounding needle, the verdict lines, keep-on-demand recording, and the lip-rounding model. Phases 2 and 3 per the spec.

## Carried forward to Phase 2

- **`/ø/` vs `/œ/` share an F2 in the male reference row** (both 1450) and separate on F1 alone. If Task 5 shows them confusing, that is a real property of the target space and not a bug in this phase — but it constrains how much the instrument can claim about that pair, and it is suggestive about the `/œ/` failures in the existing 54 tokens.
- **The lip half still has no external ground truth.** Recording one near-native speaker through the existing Record tab would do more for it than anything in Phase 2 or 3.

---

## Deviations during execution

Recorded because re-running this plan as written would reproduce two defects it
originally contained.

**Task 2 — `F1_TOLERANCE` was 0.12, which the source cannot support.** `/u/`
disagrees across rows by 0.143 because Calliope reports to the nearest 50 Hz and
one quantum across male `/u/`'s F1 span is exactly that. Amended to 0.15 in the
task text above. `mean(i,u)` was evaluated as an alternative tie-break and
rejected: it stops pinning `/i/` at the close extreme and pushes the worst
non-exempt disagreement from 0.143 to 0.173.

**Task 5 — the planned test could not catch the bug it claimed to.** The task
text above still shows the originally-planned `test_placement.py`, whose
docstring asserted it was "the check that catches a transposed or inverted
axis". It was not: `nearest()` normalises the probe and builds its comparison
targets through the same `normalise()`, so a uniform axis inversion is an
isometry of the Euclidean comparison and cancels exactly. Patching
`targets.normalise` to invert height, or to swap the axes, left every
identification unchanged and the file still exited 0.

The shipped file therefore carries a `check_axes` function the plan does not
describe, asserting absolute `(height, frontness)` half-planes against fixed
expectations for three anchor vowels, with a margin assertion so an anchor
drifting toward the 0.5 boundary fails rather than passing by luck. Three
anchors rather than four because the nine studied vowels contain no open-front
member — `/a/` is the only open vowel and it is a calibration corner, not a
target. **Read `research/scripts/test_placement.py` rather than this task's code
block.**

**Post-review fixes** are in commit `73360c7`: the documented bare command
crashed on the cp1252 console, the `Known traps` entry gave a wrong cause for a
right decision, `set_calibration` could persist a box `normalise()` rejects,
and `pick_reference`'s error metric favoured whichever row had larger numbers.
