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
import sys
from pathlib import Path

# The console codepage here is cp1252 and every one of these scripts prints IPA,
# so the documented bare `python research\scripts\...` command would die on /ɛ/
# without this. Fixing it in the script rather than documenting an env var means
# it also works for anyone who runs it without reading the docs.
sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lips import formants
from targets import (CORNER_VOWELS, Corners, NINE, REFERENCE, corners_of,
                     nearest, normalise, pick_reference)
from test_formants import SR, synth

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


def measure(f1: float, f2: float, ceiling: float) -> tuple[float, float]:
    """Synthesise a vowel at (f1, f2) and measure it back through Praat."""
    got = formants(synth((f1, f2) + FILLERS), SR, ceiling)
    return got["F1"], got["F2"]


# Absolute (height, frontness) half-planes, as (expect_open, expect_front).
# Three anchors, not four: the nine study vowels contain no open-front member
# at all - /a/, the only open vowel, is a calibration corner rather than a
# target. /ɛ/ and /œ/ are open-*mid* and so land near the midline (0.467 and
# 0.543) rather than clear of it. /ø/ and /œ/ also sit on the frontness
# midline, at 0.499 - that is the project's premise showing up in the data
# rather than a flaw: a front rounded vowel's F2 lands midway between its
# front unrounded and back rounded partners.
# These three are clear of every boundary by at least 0.25 and between them
# fix the direction of both axes.
QUADRANTS = {
    "i": (False, True),
    "u": (False, False),
    "ɔ": (True, False),
}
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


if __name__ == "__main__":
    sys.exit(main())
