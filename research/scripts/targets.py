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
matched to one row at runtime, so the rows never mix. The female /ɛ/ row is now
known to be the wrong one - `CORRECTIONS` carries the fix and `reference_table`
is what applies it, leaving `REFERENCE` itself untouched; see the comment above
`CORRECTIONS` for the measurement that settled which row was wrong.

What `normalise_table` implements is Gerstman (1968) range normalisation,
restricted to the three corner vowels - a published technique, not an
invention: a row's F1 and F2 each scaled as two independent ranges, which is
what defines the canonical space every target in this module is expressed in.
`normalise` is not that technique but a three-point affine map onto the space
it establishes - a generalisation of two independent ranges rather than the
same scaling, needed because a speaker's measured triangle has a shape of its
own that a row's own corners do not need to account for. Its known
limitation: the affine map assumes the mapping from one speaker's Hz to
another's is linear, where the literature generally finds Lobanov z-scoring or
Nearey log-mean preserves vowel identity better. It is still the right choice
here: a 0..1 range maps directly onto the trapezoid the UI has to draw, and
`check_cross_row` gives empirical support - every vowel but /ɛ/ agrees to
within 0.143 in height and 0.077 in frontness across two very different
published voices.
"""

from __future__ import annotations

from typing import NamedTuple

# The nine vowels under study. /a/ is not among them: the premise is the three
# front-rounded contrasts, and /a/ has no rounded counterpart to confuse.
NINE = ("i", "y", "u", "e", "ø", "o", "ɛ", "œ", "ɔ")

# Every French oral vowel the reference table carries, which is the nine plus
# /a/. Charts and placement use this rather than NINE: /a/ is where a learner
# lands when they open too far, so leaving it out does not stop them going
# there - it only means the instrument has to name that position something
# else, and every other name for it is wrong. (Modern standard French has
# merged /ɑ/ into /a/, so ten is the complete oral set, not an abridgement.)
VOWELS = NINE + ("a",)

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


def pick_reference(corners: Corners) -> str:
    """Which published row best matches this speaker's measured corners.

    Chosen by corner geometry rather than asked as a question, because the row
    is an acoustic fact about a vocal tract and a learner has no way to know
    which published column fits their voice. Mean relative error across the four
    corner quantities - relative, so the wide F2 span does not dominate the
    narrow F1 one, and symmetric (divided by the mean of the two values, not
    just the reference), so neither row is favoured just for having larger
    numbers. f2_lo is 850 in both published rows, so it contributes no
    discrimination at all and dilutes the mean.
    """
    best, best_err = "male", float("inf")
    for row in REFERENCE:
        ref = corners_of(reference_table(row))
        err = sum(abs(a - b) / ((a + b) / 2)
                  for a, b in zip(corners.box, ref.box)) / len(ref.box)
        if err < best_err:
            best, best_err = row, err
    return best


def targets_for(row: str) -> dict[str, tuple[float, float]]:
    """Normalised target positions for all ten French oral vowels.

    Includes /a/. It is a calibration corner, so its height is 1.0 by
    construction - but it is also a real place a learner's tongue goes, and
    nearest() reads this table, so omitting it would force an over-open /ɛ/ to
    be reported as /ɛ/ or /ɔ/ rather than as the open vowel it is.
    """
    if row not in REFERENCE:
        raise ValueError(f"unknown reference row {row!r}")
    full = normalise_table(reference_table(row))
    return {v: full[v] for v in VOWELS}


def nearest_at(height: float, frontness: float, row: str) -> tuple[str, float]:
    """Which vowel a point *already in normalised space* is closest to.

    Split out because the live channel names its vowel from the aura centre -
    a median of several estimates - rather than from one window's formants,
    and the alternative was a second copy of this distance.
    """
    scored = [
        (v, ((height - th) ** 2 + (frontness - tfr) ** 2) ** 0.5)
        for v, (th, tfr) in targets_for(row).items()
    ]
    return min(scored, key=lambda pair: pair[1])


def nearest(f1: float, f2: float, corners: Corners, row: str
            ) -> tuple[str, float]:
    """Which vowel this measurement is closest to, and how far off.

    Euclidean in normalised space, both axes weighted equally - after
    normalisation height and frontness are each 0..1 fractions of the speaker's
    own range, so they are already commensurate.
    """
    return nearest_at(*normalise(f1, f2, corners, row), row)
