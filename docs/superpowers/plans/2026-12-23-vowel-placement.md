# Vowel Placement Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `/ɛ/` reachable and stop a fronted `/a/` being misnamed, by pinning all three calibration corners in `normalise()` and correcting the one bad reference datum — then label the tuner's chart axes.

**Architecture:** `targets.py` keeps sole ownership of placement. `normalise()` changes from two independent ranges to the unique affine map taking the speaker's `i–a–u` onto the reference row's `i–a–u`; for the reference row mapping to itself this is the same map as today, so targets do not move. The corrected `/ɛ/` value lives in a `CORRECTIONS` dict beside an untouched `REFERENCE`. On the frontend, `vowelspace.ts` gains the axis labels that `ipachart.ts` currently defines privately, so both charts draw one set.

**Tech Stack:** Python 3.12 in `research/.venv`, parselmouth/Praat, FastAPI; vanilla TypeScript + Vite.

**Spec:** `docs/superpowers/specs/2026-12-23-vowel-placement-design.md`

## Global Constraints

- Python **3.12** in `research/.venv`. MediaPipe ships no wheels for 3.13+; do not upgrade the interpreter.
- `torch` and `transformers` stay uninstalled.
- `targets.py` imports only from the standard library. The affine solve is closed-form barycentric — **do not add numpy to this module.**
- Praat/parselmouth stays the only formant implementation; `lips.py` the only lip-geometry implementation. Never reimplement an analysis in TypeScript.
- **Commits are Jaxon's.** Never run `git commit` or `git push`. End each task at a clean, tested working tree and say so.
- Design system: monospace, warm paper ground, square corners (`border-radius: 0` is a catch-all — add none), 1px hairline rules, one rust accent, lowercase letterspaced section heads. **Identifiers keep their case** (`F1`, `jawOpen`); category names like `close` and `front` are not identifiers and stay lowercase.
- Do not add a `prefers-color-scheme` block. The app is light on purpose.
- A trailing space inside a unicode escape is eaten as the escape's terminator — use literal glyphs in CSS `content`, not escapes.
- Routes must be declared **above** the `app.mount("/", StaticFiles(...))` catch-all in `server/app.py`.
- `research/recordings/` is git-ignored and stays that way.

---

### Task 1: Correct the female `/ɛ/` datum without touching the published table

**Files:**
- Modify: `research/scripts/targets.py`
- Test: `research/scripts/test_targets.py`

**Interfaces:**
- Consumes: nothing from earlier tasks.
- Produces: `CORRECTIONS: dict[tuple[str, str], tuple[float, float]]`, `reference_table(row: str) -> dict[str, tuple[float, float]]`. Task 2 calls `reference_table(row)` wherever it needs a row's vowel values.

- [ ] **Step 1: Write the failing test**

Add to `research/scripts/test_targets.py`, and register it in `main()` alongside the other checks:

```python
def check_inside_own_triangle() -> bool:
    """Every corrected vowel must sit inside its own row's /i a u/ triangle.

    A published value that falls outside the triangle of the speaker it was
    measured from cannot be reached by any speaker whose space is normalised
    into that row - which is exactly what made /ɛ/ unreachable on the live
    tuner. /e/ is the one vowel that legitimately bows outward past the
    straight i->a chord, so it carries an explicit bound rather than a skip:
    a skipped vowel would hide a regression.
    """
    BULGE_MAX = {"e": 0.10}          # measured: +0.072 female, +0.006 male
    ok = True
    print(f"\n{'row':8s} {'vowel':7s} {'frontness':>10s} {'edge':>8s} "
          f"{'excess':>8s}  result")
    for row in ("male", "female"):
        tbl = reference_table(row)
        corners = corners_of(tbl)
        (i1, i2), (a1, a2) = tbl["i"], tbl["a"]
        for v in VOWELS:
            f1, f2 = tbl[v]
            _, fr = normalise_table(tbl)[v]
            edge_f2 = i2 + (f1 - i1) / (a1 - i1) * (a2 - i2)
            edge_fr = (edge_f2 - corners.f2_lo) / (corners.f2_hi - corners.f2_lo)
            excess = fr - edge_fr
            good = excess <= BULGE_MAX.get(v, 0.0) + 1e-9
            ok &= good
            print(f"{row:8s} {v:7s} {fr:10.3f} {edge_fr:8.3f} {excess:+8.3f}  "
                  f"{'OK' if good else 'OUTSIDE THE TRIANGLE'}")
    return ok


def check_published_values_intact() -> bool:
    """REFERENCE must still say what the source says.

    The whole point of keeping CORRECTIONS separate is that the published
    number stays readable beside the override. If someone folds the
    correction into the table, this fails and says why.
    """
    ok = True
    print()
    for (row, vowel), corrected in CORRECTIONS.items():
        published = REFERENCE[row][vowel]
        differs = published != corrected
        ok &= differs
        print(f"REFERENCE[{row!r}][{vowel!r}] = {published} "
              f"(correction {corrected})  "
              f"{'OK' if differs else 'WRONG: correction folded into the table'}")
    return ok
```

- [ ] **Step 2: Run it and watch it fail**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: `NameError: name 'reference_table' is not defined` (or `CORRECTIONS`), since neither exists yet.

- [ ] **Step 3: Add `CORRECTIONS` and `reference_table()`**

In `research/scripts/targets.py`, directly below the `REFERENCE` dict:

```python
# Corrections applied on top of REFERENCE, which stays byte-for-byte as
# published. Kept separate so both numbers are readable side by side: a
# reference table quietly rewritten by whoever typed it in is worse than one
# with a documented flaw, and test_targets.check_published_values_intact
# fails if a correction is ever folded into the table.
#
# female /ɛ/: Calliope's F1 of 650 Hz places it 0.153 OUTSIDE its own
# speaker's i->a triangle - no speaker normalised into this row can reach it.
# The male row's /ɛ/ sits inside its own triangle. The row's male:female F1
# ratio is 1.44 here against 1.10-1.15 for every other vowel; 520 restores
# that ratio and brings /ɛ/ inside the triangle it was measured in. This
# settles the question CLAUDE.md left open about which of the two rows is
# the wrong one.
CORRECTIONS: dict[tuple[str, str], tuple[float, float]] = {
    ("female", "ɛ"): (520.0, 2000.0),
}


def reference_table(row: str) -> dict[str, tuple[float, float]]:
    """A published row with its corrections applied.

    Every consumer of reference values goes through here. REFERENCE itself is
    the citation and must not be read directly for placement.
    """
    if row not in REFERENCE:
        raise ValueError(f"unknown reference row {row!r}")
    table = dict(REFERENCE[row])
    for (r, vowel), value in CORRECTIONS.items():
        if r == row:
            table[vowel] = value
    return table
```

- [ ] **Step 4: Route `targets_for` and `pick_reference` through it**

In `targets.py`, replace the body of `targets_for`:

```python
    full = normalise_table(reference_table(row))
    return {v: full[v] for v in VOWELS}
```

and in `pick_reference`, replace `for row, table in REFERENCE.items():` with:

```python
    for row in REFERENCE:
        ref = corners_of(reference_table(row))
```

(dropping the now-unused `table` binding from the loop header).

- [ ] **Step 5: Run the tests**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
```

Expected: `test_targets.py` PASSES including the two new checks. `test_placement.py` may now report the two `("male", "ɛ")` / `("female", "ɛ")` cross-row entries as `OK` instead of `EXEMPT` — that is the improvement landing and is not a failure. Leave `CROSS_ROW_EXEMPT` alone until Task 2.

- [ ] **Step 6: Confirm the test bites**

Temporarily change the correction to `(650.0, 2000.0)` (the published value), re-run `test_targets.py`, and confirm `check_inside_own_triangle` FAILS on `female /ɛ/`. Restore `520.0`. Do not leave the probe in place.

- [ ] **Step 7: Stop for commit**

Working tree clean and both Python suites green. Report to Jaxon; do not commit.

---

### Task 2: Pin all three corners — the affine map

**Files:**
- Modify: `research/scripts/targets.py`
- Modify: `research/scripts/tune.py:113`, `research/scripts/tune.py:137`, `research/scripts/tune.py:289`
- Modify: `research/server/app.py` (call sites around lines 346 and 386)
- Modify: `research/scripts/speakers.py:106-107`
- Test: `research/scripts/test_targets.py`, `research/scripts/test_placement.py`, `research/scripts/test_tune.py`

**Interfaces:**
- Consumes: `reference_table(row)` from Task 1.
- Produces: `Corners` now carries `i`, `a`, `u` as `tuple[float, float]` alongside the four scalars, with a `.box` property returning `(f1_lo, f1_hi, f2_lo, f2_hi)`. `normalise(f1: float, f2: float, corners: Corners, row: str) -> tuple[float, float]` — **the `row` parameter is new and required**. `nearest(f1, f2, corners, row)` keeps its signature. `tune.estimate(samples, sr, t_ms, corners, max_formant, row)` gains a trailing `row: str`.

- [ ] **Step 1: Write the failing test**

Add to `research/scripts/test_placement.py` and register in `main()`:

```python
def check_corners_land_on_targets() -> bool:
    """A speaker's own /i a u/ must land exactly on the /i/, /a/ and /u/ targets.

    This is the invariant range normalisation violated. It scaled F1 and F2 as
    two independent ranges, which pins /i/ and /u/ - both close vowels - and
    pins /a/'s height, but leaves /a/'s FRONTNESS free. A real speaker's /a/
    sat at frontness 0.172 against the female target's 0.452: a 0.280 drift
    where neighbouring targets are 0.25 apart, so the open end of the chart
    was displaced by more than a whole vowel.

    The speaker here is deliberately not a published row - its triangle is a
    different SHAPE, which is the case the two published rows cannot exercise
    (their /a/ frontness agrees to 0.077).
    """
    speaker = {"i": (266.5, 2549.8), "a": (904.7, 1318.1), "u": (264.9, 1062.2)}
    corners = corners_of(speaker)
    ok = True
    print(f"\n{'vowel':7s} {'mapped h/fr':>15s} {'target h/fr':>15s}  result")
    for row in ("male", "female"):
        targets = targets_for(row)
        for v in CORNER_VOWELS:
            got = normalise(*speaker[v], corners, row)
            want = targets[v]
            good = all(abs(g - w) < 1e-9 for g, w in zip(got, want))
            ok &= good
            print(f"{v:7s} {f'{got[0]:.3f}/{got[1]:.3f}':>15s} "
                  f"{f'{want[0]:.3f}/{want[1]:.3f}':>15s}  "
                  f"{'OK' if good else 'DRIFTED'}")
    return ok
```

Add to `research/scripts/test_targets.py` and register in `main()`:

```python
def check_affine_matches_rectangle_on_own_row() -> bool:
    """On its own row the new map must reproduce the old one exactly.

    The affine map is a strict generalisation: an affine map is determined by
    three points, and the old two-range scaling sends a row's own /i a u/ to
    those same three places. If this ever disagrees, targets have silently
    moved and every stored calibration means something different.
    """
    ok = True
    print(f"\n{'row':8s} {'vowel':7s} {'affine h/fr':>15s} {'rect h/fr':>15s}  result")
    for row in ("male", "female"):
        tbl = reference_table(row)
        corners = corners_of(tbl)
        rect = normalise_table(tbl)
        for v in VOWELS:
            got = normalise(*tbl[v], corners, row)
            want = rect[v]
            good = all(abs(g - w) < 1e-9 for g, w in zip(got, want))
            ok &= good
            print(f"{row:8s} {v:7s} {f'{got[0]:.3f}/{got[1]:.3f}':>15s} "
                  f"{f'{want[0]:.3f}/{want[1]:.3f}':>15s}  "
                  f"{'OK' if good else 'DIVERGED'}")
    return ok
```

- [ ] **Step 2: Run both and watch them fail**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_targets.py
```

Expected: both FAIL with `TypeError: normalise() takes 3 positional arguments but 4 were given`.

- [ ] **Step 3: Widen `Corners` and `corners_of`**

In `targets.py`, replace the `Corners` class and `corners_of`:

```python
class Corners(NamedTuple):
    """The box a speaker's vowel space sits in, and the three points it came from.

    The box is what pick_reference scores and what speakers.py validates. The
    three points are what normalise() maps through: pinning only the box
    leaves /a/'s frontness unconstrained, because /i/ and /u/ are both close
    vowels and nothing else fixes the open end of the F2 axis.
    """

    f1_lo: float
    f1_hi: float
    f2_lo: float
    f2_hi: float
    i: tuple[float, float]
    a: tuple[float, float]
    u: tuple[float, float]

    @property
    def box(self) -> tuple[float, float, float, float]:
        """The four scalars alone, for scoring and validation."""
        return (self.f1_lo, self.f1_hi, self.f2_lo, self.f2_hi)


def corners_of(table: dict[str, tuple[float, float]]) -> Corners:
    """Extract the normalisation box, and the three points, from a {vowel: (F1, F2)}.

    f1_lo takes the *lower* of /i/ and /u/ rather than averaging them: both are
    close vowels, and the closest one defines where the close end of this
    speaker's range actually is.
    """
    missing = [v for v in CORNER_VOWELS if v not in table]
    if missing:
        raise ValueError(f"missing corner vowels: {missing}")
    i, a, u = (table[v] for v in CORNER_VOWELS)
    return Corners(f1_lo=min(i[0], u[0]), f1_hi=a[0], f2_lo=u[1], f2_hi=i[1],
                   i=i, a=a, u=u)
```

- [ ] **Step 4: Replace `normalise` with the affine map**

In `targets.py`, replace `normalise` and add the two helpers above it:

```python
# Below this, the three calibration points are treated as collinear and the
# map is not invertible. Hz, squared - a real triangle's determinant runs in
# the hundreds of thousands.
_DEGENERATE_DET = 1e-6


def _barycentric(p: tuple[float, float],
                 tri: tuple[tuple[float, float], ...]) -> tuple[float, float, float]:
    """Weights expressing p as a combination of the triangle's three vertices.

    Closed form rather than a linear solve so targets.py keeps importing only
    the standard library - it is the one module both the CLI scripts and the
    server depend on.
    """
    (x1, y1), (x2, y2), (x3, y3) = tri
    det = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
    if abs(det) < _DEGENERATE_DET:
        raise ValueError(f"degenerate vowel space: {tri}")
    w1 = ((y2 - y3) * (p[0] - x3) + (x3 - x2) * (p[1] - y3)) / det
    w2 = ((y3 - y1) * (p[0] - x3) + (x1 - x3) * (p[1] - y3)) / det
    return w1, w2, 1.0 - w1 - w2


def _corner_targets(row: str) -> tuple[tuple[float, float], ...]:
    """Where /i/, /a/ and /u/ sit in the row's own normalised space."""
    full = normalise_table(reference_table(row))
    return tuple(full[v] for v in CORNER_VOWELS)


def normalise(f1: float, f2: float, corners: Corners, row: str
              ) -> tuple[float, float]:
    """One measured point -> (height, frontness), each roughly 0..1.

    height    0 = as close as this speaker gets, 1 = as open as /a/
    frontness 0 = as back as /u/,                1 = as front as /i/

    The unique affine map taking this speaker's /i a u/ onto the row's /i a u/.
    An affine map is determined by three points, so on a row's own table this
    is identical to scaling F1 and F2 as two independent ranges - but for a
    speaker whose triangle is a different SHAPE it also pins /a/'s frontness,
    which two independent ranges leave free.

    Deliberately not clamped. A value outside 0..1 means the speaker went past
    their own calibrated corner, which is real information - clamping would
    hide a mis-set Praat ceiling or a bad calibration behind a plausible number.
    """
    if corners.f1_hi - corners.f1_lo <= 0 or corners.f2_hi - corners.f2_lo <= 0:
        raise ValueError(f"degenerate vowel space: {corners.box}")
    weights = _barycentric((f1, f2), (corners.i, corners.a, corners.u))
    dst = _corner_targets(row)
    return (sum(w * p[0] for w, p in zip(weights, dst)),
            sum(w * p[1] for w, p in zip(weights, dst)))
```

**`normalise_table` must be rewritten in the same step or the process hangs.** It currently ends `{v: normalise(f1, f2, corners) ...}`, and the new `normalise` calls `_corner_targets` → `normalise_table` → `normalise`: unbounded recursion. Inline the two-range scaling so the cycle is broken. It is the scaling that *defines* the canonical space each row's targets live in, and the affine map's destination — not a convenience wrapper:

```python
def normalise_table(table: dict[str, tuple[float, float]]
                    ) -> dict[str, tuple[float, float]]:
    """Normalise a whole table by its own corners, by two independent ranges.

    This defines the canonical space: a row's targets are its own table put
    through here, and normalise() is the affine map from a speaker's triangle
    onto the /i a u/ this produces. Not interchangeable with normalise() -
    that one maps BETWEEN spaces, this one establishes one.
    """
    corners = corners_of(table)
    f1_span = corners.f1_hi - corners.f1_lo
    f2_span = corners.f2_hi - corners.f2_lo
    if f1_span <= 0 or f2_span <= 0:
        raise ValueError(f"degenerate vowel space: {corners.box}")
    return {v: ((f1 - corners.f1_lo) / f1_span, (f2 - corners.f2_lo) / f2_span)
            for v, (f1, f2) in table.items()}
```

- [ ] **Step 5: Fix `pick_reference` and `nearest`**

In `pick_reference`, the `zip` must walk the four scalars, not all seven fields:

```python
        err = sum(abs(a - b) / ((a + b) / 2)
                  for a, b in zip(corners.box, ref.box)) / len(ref.box)
```

In `nearest`, pass the row through:

```python
    return nearest_at(*normalise(f1, f2, corners, row), row)
```

- [ ] **Step 6: Update the four call sites**

`research/scripts/tune.py` — `estimate` gains `row`:

```python
def estimate(samples: np.ndarray, sr: int, t_ms: int, corners: Corners,
             max_formant: float, row: str) -> Estimate:
```

and inside it:

```python
        height, frontness = normalise(f1, f2, corners, row)
```

and at `tune.py:289`, in `push_audio`:

```python
        est = estimate(samples, self.sample_rate, t_ms, self.corners,
                       self.max_formant, self.row)
```

`research/scripts/speakers.py:106-107` — unchanged in behaviour; `corners_of` already returns the richer object and the function reads `.f2_hi` / `.f2_lo`, which still exist. **No edit needed; verify by running the test suite.**

`research/server/app.py` — both sites call `corners_of(...)` and `pick_reference(...)` only, and read `box.f1_lo` etc. for the `corners` JSON. **No edit needed**; the `.f1_lo` reads still resolve. Verify the `/api/calibration` response is byte-identical by running the server test.

- [ ] **Step 7: Update the degenerate-span test**

In `research/scripts/test_targets.py`, the degenerate probe constructs a `Corners` positionally. Replace it:

```python
    try:
        flat = Corners(f1_lo=300.0, f1_hi=300.0, f2_lo=850.0, f2_hi=2050.0,
                       i=(300.0, 2050.0), a=(300.0, 1450.0), u=(300.0, 850.0))
        normalise(400.0, 1450.0, flat, "male")
        print("degenerate span             WRONG: accepted")
        ok = False
    except ValueError:
        print("degenerate span              OK")
```

And in `check_reference_boundary`, the midpoint construction must build from boxes:

```python
    male_ref = corners_of(REFERENCE["male"])
    female_ref = corners_of(REFERENCE["female"])
    mid = [(a + b) / 2 for a, b in zip(male_ref.box, female_ref.box)]
    male_err = sum(abs(a - b) / ((a + b) / 2)
                   for a, b in zip(mid, male_ref.box)) / len(mid)
    female_err = sum(abs(a - b) / ((a + b) / 2)
                     for a, b in zip(mid, female_ref.box)) / len(mid)
```

(the `midpoint = Corners(...)` line goes away entirely — it was only ever used for its four scalars).

- [ ] **Step 8: Update `test_placement.py` and `test_tune.py` call sites**

In `test_placement.py`, `check_axes` and `check_cross_row` both call `normalise(...)` — add the row:

```python
        h, fr = normalise(*measured[v], corners, row)
```

```python
            h, fr = normalise(*measured[spoken][v], corners[spoken], other)
```

Note `check_cross_row` passes **`other`**, not `spoken`: it is deliberately scoring a box against the *other* row's targets, which is the arrangement the live channel runs in.

Then remove the two `/ɛ/` entries from `CROSS_ROW_EXEMPT`, leaving only `("male", "u")`:

```python
CROSS_ROW_EXEMPT = {
    ("male", "u"): "the rows disagree on /u/'s height by 0.153: male f1_lo "
                   "comes from /i/ (300) where male /u/ is 350, while the "
                   "female row has both at 350, so the female /o/ target "
                   "(height 0.250) is nearer than its /u/ (0.000)",
}
```

In `test_tune.py`, the three `estimate(...)` calls at lines 78, 102 and 146 gain the row. The fixture builds corners from `REFERENCE["male"]`, so pass `"male"`:

```python
        e = estimate(audio, SR, 0, corners, CEILING, "male")
```

- [ ] **Step 9: Run everything**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_tune.py
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
research\.venv\Scripts\python.exe research\scripts\test_formants.py
```

Expected: all five PASS. If `("male", "u")` now identifies correctly, remove that exemption too and re-run — but **report it rather than deciding silently**, since it means the cross-row behaviour changed more than predicted.

- [ ] **Step 10: Confirm the new test bites**

In `normalise`, temporarily swap the destination to the speaker's own box — replace `dst = _corner_targets(row)` with `dst = ((0.0, 1.0), (1.0, 0.0), (0.0, 0.0))`. Re-run `test_placement.py` and confirm `check_corners_land_on_targets` FAILS. Revert.

Then the axis-inversion probe, replacing the one in the old plan: in `normalise`, temporarily negate the height component of the return — `return (1.0 - height, frontness)`. Re-run `test_targets.py` and `test_placement.py` and confirm **both exit 1**. Revert and confirm both pass again. Do not leave either probe in place.

- [ ] **Step 11: Verify against the reported speaker**

```powershell
research\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0,'research/scripts'); from targets import corners_of, normalise, targets_for; c=corners_of({'i':(266.5,2549.8),'a':(904.7,1318.1),'u':(264.9,1062.2)}); print(normalise(904.7,1318.1,c,'female'), targets_for('female')['a'])"
```

Expected: the two printed pairs agree to within floating-point noise — `(1.0, 0.452)`. Today's code prints `(1.0, 0.172)` against the same target.

- [ ] **Step 12: Stop for commit**

All five Python suites green, tree clean. Report to Jaxon; do not commit.

---

### Task 3: Axis labels, shared by both charts

**Files:**
- Modify: `web/src/vowelspace.ts`
- Modify: `web/src/ipachart.ts:11` (remove `LEVEL`), `web/src/ipachart.ts:73-85` (remove the two label loops)
- Modify: `web/src/learn/tuner.ts:89-92` (viewBox), and after the trapezoid path

**Interfaces:**
- Consumes: nothing from Tasks 1–2.
- Produces: `LEVEL: Record<string, number>` and `axisLabels(gutter: number): SVGElement[]` from `web/src/vowelspace.ts`. `ipachart.ts` imports both; `tuner.ts` imports `axisLabels`.

- [ ] **Step 1: Move `LEVEL` and add `axisLabels` to `vowelspace.ts`**

Append to `web/src/vowelspace.ts`:

```ts
/** The four height levels, at the y the drawn horizontals sit on. */
export const LEVEL: Record<string, number> = {
  close: 50, "close-mid": 250, "open-mid": 450, open: 650,
};

const NS = "http://www.w3.org/2000/svg";

/** Row and column heads for the quadrilateral.
 *
 * Lives here rather than in either chart because both draw the same box and
 * two copies would drift - the same reason the geometry is here. The caller
 * appends them, so each chart keeps control of paint order.
 *
 * `gutter` is how far left of the front edge a row head sits. It differs per
 * chart: ipachart has a cell in the way, the tuner does not.
 *
 * Lowercase on purpose. These are category names, matching the app's voice
 * ("lips", "signal"); identifiers like F1 and jawOpen keep their case.
 */
export function axisLabels(gutter: number): SVGElement[] {
  const out: SVGElement[] = [];
  const text = (x: number, y: number, anchor: string, s: string) => {
    const t = document.createElementNS(NS, "text");
    t.setAttribute("x", String(x));
    t.setAttribute("y", String(y));
    t.setAttribute("text-anchor", anchor);
    t.setAttribute("class", "ipa-ax");
    t.textContent = s;
    out.push(t);
  };
  // Column heads above the box, clear of the top row.
  for (const [s, x] of [["front", 100], ["central", 500], ["back", 900]] as const) {
    text(x, -46, "middle", s);
  }
  // Row heads track the slanting front edge rather than a fixed gutter.
  for (const [name, y] of Object.entries(LEVEL)) {
    text(frontX(y) - gutter, y + 6, "end", name);
  }
  return out;
}
```

- [ ] **Step 2: Make `ipachart.ts` use it**

Change the import at `web/src/ipachart.ts:10`:

```ts
import { TRAPEZOID, BACK_X, frontX, axisLabels, LEVEL } from "./vowelspace";
```

Delete the local `const LEVEL = {...}` at line 11. Replace both label loops (the `// Column heads above the box` block and the `// Row heads track the slanting front edge` block) with:

```ts
  for (const node of axisLabels(OFFSET + CELL / 2 + 16)) svg.appendChild(node);
```

`OFFSET + CELL / 2 + 16` is `78`, exactly the gutter the removed loop used, so this chart must render unchanged.

- [ ] **Step 3: Draw them on the tuner**

In `web/src/learn/tuner.ts`, change the import at line 15:

```ts
import { place, TRAPEZOID, axisLabels } from "../vowelspace";
```

Widen the viewBox at line 90 to match `ipachart.ts`, so both charts render at one scale:

```ts
    class: "chart", viewBox: "-70 -92 1090 812",
```

and immediately after the `svg.appendChild(svgEl("path", {...}))` trapezoid call, before the speck loop:

```ts
  // Appended before the specks so a moving dot is never painted under a label.
  for (const node of axisLabels(16)) svg.appendChild(node);
```

- [ ] **Step 4: Build and typecheck**

```powershell
cd web; npm run build
cd web; npm run check
```

Expected: both succeed. A `TS2305` on `axisLabels` means Step 1 did not export it.

- [ ] **Step 5: Look at both charts**

Start the server, then screenshot each:

```powershell
research\.venv\Scripts\python.exe research\server\app.py --no-open
chrome --headless=new --window-size=1500,1180 --screenshot=tuner.png http://127.0.0.1:8420/learn?speaker=jaxon
chrome --headless=new --window-size=1500,1180 --screenshot=sep.png http://127.0.0.1:8420/#separation
```

Open both images and confirm: four row heads (`close`, `close-mid`, `open-mid`, `open`) down the left, stepping right as they descend with the slanting edge; three column heads (`front`, `central`, `back`) across the top; nothing clipped at any viewBox edge; the separation chart unchanged from before. **Do look at the screenshots** — this is what caught the vowel chart rendering upside down.

- [ ] **Step 6: Stop for commit**

`npm run build` and `npm run check` green, both charts verified by eye. Report to Jaxon; do not commit.

---

### Task 4: Update the documentation the change invalidates

**Files:**
- Modify: `CLAUDE.md` (the `/ɛ/` trap note, and the Known traps list)
- Modify: `research/scripts/targets.py` (module docstring)

**Interfaces:**
- Consumes: Tasks 1–3 complete.
- Produces: nothing code-facing.

- [ ] **Step 1: Amend the `/ɛ/` trap note in `CLAUDE.md`**

The existing bullet says "Which row is wrong is not established" and "do not 'fix' the table". Both are now out of date in part. Replace that bullet's final paragraph with:

```markdown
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
```

- [ ] **Step 2: Add a trap note for the normalisation**

Append to the Known traps list in `CLAUDE.md`:

```markdown
- **`normalise()` pins three corners, not two ranges.** Scaling F1 and F2 as
  independent ranges pins `/i/` and `/u/` - both close vowels - and `/a/`'s
  height, but leaves `/a/`'s **frontness** free. A real speaker's `/a/` sat at
  frontness 0.172 against the target's 0.452, a 0.280 drift where neighbouring
  targets are 0.25 apart: the open end of the chart was displaced by more than
  a whole vowel, and a fronted `/a/` got named something else. It is now the
  affine map onto the row's own `/i a u/`, which is the same map on a row's own
  table and differs only for a speaker whose triangle is a different *shape*.
  The two published rows cannot exercise that - their `/a/` frontness agrees to
  0.077 - which is why `check_cross_row` passed for a year. `normalise_table()`
  is still the two-range scaling and is **not** interchangeable: it establishes
  the canonical space, `normalise()` maps into it.
```

- [ ] **Step 3: Fix the `targets.py` module docstring**

The docstring claims "What `corners_of` plus `normalise` implement is Gerstman (1968) range normalisation, restricted to the three corner vowels". Replace that paragraph:

```
What `corners_of` plus `normalise` implement is Gerstman (1968) range
normalisation generalised from two independent ranges to the affine map that
pins all three corner vowels. On a row's own table the two are the same map;
they differ only for a speaker whose triangle is a different shape, where two
ranges leave /a/'s frontness unpinned. Its known limitation is unchanged: a
linear map from one speaker's Hz to another's, where the literature generally
finds Lobanov z-scoring or Nearey log-mean preserves vowel identity better. It
is still the right choice here - a 0..1 range maps directly onto the trapezoid
the UI has to draw, and `check_cross_row` gives empirical support.
```

- [ ] **Step 4: Full verification sweep**

```powershell
research\.venv\Scripts\python.exe research\scripts\test_formants.py
research\.venv\Scripts\python.exe research\scripts\test_targets.py
research\.venv\Scripts\python.exe research\scripts\test_placement.py
research\.venv\Scripts\python.exe research\scripts\test_tune.py
research\.venv\Scripts\python.exe research\scripts\test_tune_server.py
cd web; npm run build
cd web; npm run check
```

Expected: all seven green. Paste the final line of each into the report.

- [ ] **Step 5: Stop for commit**

Report to Jaxon with the seven results and the before/after for `/ɛ/` and `/a/`. Do not commit.

---

## Not in this plan

- **Four-corner calibration.** Dropped in the spec: the fourth corner is open-back `/ɑ/`, merged into `/a/` in modern standard French, and Calliope's table carries no value for it.
- **The `/ws/tune` server death.** Separate fault, still open.
- **The reporting speaker's Praat ceiling.** An `/a/` F1 of 905 Hz at a 5500 Hz ceiling is worth a second look, independently of this work.
