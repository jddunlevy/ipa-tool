"""Plausibility checks for extracted tokens — which rows can be trusted.

Separate from lips.py on purpose: that module measures, this one judges, and
the thresholds here are research policy that will move as more speakers are
recorded. Imported by server/app.py and usable from the notebook, so there is
one definition of "suspect token" rather than one per consumer.

Two independent passes, because they catch different failures:

  absolute  — a value no human vowel produces (F1 of 1041 Hz, F2 below F1).
              Catches Praat's formant-renumbering trap on its own.
  cohort    — a value far from the other takes of the same vowel. Catches a
              mis-tracked token whose numbers are individually plausible.

The cohort pass compares against the MEDIAN, not a standard deviation. With
three takes a single outlier inflates the sd so much that it hides itself: the
largest |z| attainable at n=3 is (n-1)/sqrt(n) = 1.15, so the usual ">3 sd"
rule can never fire. The median of three ignores its extremes instead.
"""

from __future__ import annotations

import math
from collections import defaultdict

# --- absolute bounds ---------------------------------------------------------
# This study covers /i y u e ø o ɛ œ ɔ/ — close through open-mid, no open
# vowels — so F1 should never approach the ~800 Hz an /a/ would reach. The
# ceilings carry headroom for a low male voice and still catch renumbering,
# where the reported F1 is really F2 and lands near 1000 Hz.
F1_RANGE = (180.0, 900.0)
F2_RANGE = (600.0, 3000.0)
F3_RANGE = (1500.0, 4500.0)
FORMANT_RANGES = {"F1": F1_RANGE, "F2": F2_RANGE, "F3": F3_RANGE}

MIN_PEAK = 0.01          # below this the clip is silence, not a quiet vowel
MIN_FACE_FRAMES = 5      # fewer and the per-token median is meaningless

# Within-token spread of mouthPucker. A held vowel sits near 0.03-0.07; the one
# token in the first real session that drifted mid-take measured 0.371, so the
# gap this sits in is an order of magnitude wide.
MAX_PUCKER_STD = 0.15

# Relative distance from the vowel's median formant. Measured gap in the first
# real session: honest takes reach 27%, the two broken ones 83% and 248%.
MAX_MEDIAN_DEV = 0.40

# Which flags condemn which channel. Module scope because the live tuner asks
# the same question per tick and must not carry its own copy of the answer.
AUDIO_BAD = frozenset({"silent", "no-formants", "formant-order",
                       "F1-range", "F2-range", "F3-range",
                       "F1-outlier", "F2-outlier", "F3-outlier"})
FACE_BAD = frozenset({"no-face", "unsteady"})


def _num(row, key: str) -> float | None:
    """CSV cells arrive as str, float, None or NaN. Normalise to float|None."""
    v = row.get(key)
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(f) or math.isinf(f)) else f


def absolute_flags(row) -> list[str]:
    """Checks needing only this token."""
    flags: list[str] = []

    peak = _num(row, "audio_peak")
    if peak is not None and peak < MIN_PEAK:
        flags.append("silent")

    frames = _num(row, "n_frames_face")
    if frames is not None and frames < MIN_FACE_FRAMES:
        flags.append("no-face")

    pstd = _num(row, "pucker_std")
    if pstd is not None and pstd > MAX_PUCKER_STD:
        flags.append("unsteady")

    fs = {name: _num(row, name) for name in FORMANT_RANGES}
    if fs["F1"] is None or fs["F2"] is None:
        flags.append("no-formants")
    else:
        for name, (lo, hi) in FORMANT_RANGES.items():
            v = fs[name]
            if v is not None and not (lo <= v <= hi):
                flags.append(f"{name}-range")
        # Ordering is what renumbering breaks, and it is free to check.
        ordered = [v for v in (fs["F1"], fs["F2"], fs["F3"]) if v is not None]
        if any(a >= b for a, b in zip(ordered, ordered[1:])):
            flags.append("formant-order")

    return flags


def cohort_flags(rows) -> list[list[str]]:
    """Per-row flags from comparing each token with the same speaker's other
    takes of the same vowel. Returns a list parallel to `rows`.

    Only formants are checked. The blendshapes legitimately sit near zero for
    unrounded vowels, where a relative deviation explodes on noise alone.
    """
    out: list[list[str]] = [[] for _ in rows]

    groups: dict[tuple, list[int]] = defaultdict(list)
    for i, r in enumerate(rows):
        groups[(r.get("speaker"), r.get("ipa"))].append(i)

    for idxs in groups.values():
        if len(idxs) < 3:
            # With two takes the median is their mean and neither can be
            # singled out; say nothing rather than guess.
            continue
        for name in FORMANT_RANGES:
            vals = {i: _num(rows[i], name) for i in idxs}
            present = sorted(v for v in vals.values() if v is not None)
            if len(present) < 3:
                continue
            mid = len(present) // 2
            median = (present[mid] if len(present) % 2
                      else (present[mid - 1] + present[mid]) / 2)
            if median <= 0:
                continue
            for i, v in vals.items():
                if v is not None and abs(v - median) / median > MAX_MEDIAN_DEV:
                    out[i].append(f"{name}-outlier")

    return out


def assess(rows) -> list[dict]:
    """Flag every row. Returns one dict per row, parallel to `rows`.

    `audioOk` and `faceOk` are separate because the two channels fail
    independently: a token whose formants were mis-tracked usually still has
    perfectly good lip geometry, and dropping it from both charts would throw
    away half of a usable observation.
    """
    cohort = cohort_flags(rows)
    results = []
    for row, extra in zip(rows, cohort):
        flags = absolute_flags(row) + extra
        results.append({
            "flags": flags,
            "audioOk": not (set(flags) & AUDIO_BAD),
            "faceOk": not (set(flags) & FACE_BAD),
        })
    return results
