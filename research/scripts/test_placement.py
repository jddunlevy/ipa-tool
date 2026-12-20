"""Does a *measured* vowel land on the right target? Synthetic, no hardware.

test_targets.py proves the arithmetic is self-consistent. This proves the whole
chain - synthesise a vowel with known formants, measure it through the same
Praat path the real app uses, normalise it against a synthesised calibration,
and ask which of the nine it is. That catches a wrong Praat ceiling (which
renumbers formants, see CEILING below), crossed indices anywhere along the
measurement-to-lookup path, or anything else that breaks the pairing between a
probe and its target inconsistently.

What it does *not* catch: nearest() compares a normalised probe against targets
built through that same normalise(), so a uniform inversion of either axis -
or swapping them - is an isometry of that comparison and cancels exactly. The
nine-vowel loop below would still pass with an upside-down chart. Absolute
orientation is checked separately, against fixed expectations rather than
other normalised values, by check_axes below.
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
# ceiling, and a signal with fewer invents one, shifting F2 into F3.
FILLERS = (2600.0, 3500.0, 4500.0)

# 5000 Hz, not the 5500 default. These are synthesised from the male reference
# row, and the paper this table comes from used 5000 for male voices.
CEILING = 5000.0


def measure(f1: float, f2: float) -> tuple[float, float]:
    """Synthesise a vowel at (f1, f2) and measure it back through Praat."""
    got = formants(synth((f1, f2) + FILLERS), SR, CEILING)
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
# How far an anchor must sit from the 0.5 boundary. Measured margins are
# i (0.500, 0.500), u (0.347, 0.500) and ɔ (0.251, 0.321), so 0.15 leaves the
# tightest of them about 0.10 of headroom. Set at the measured minimum instead,
# this fires on a parselmouth version bump rather than on a real axis fault.
MARGIN = 0.15


def check_axes(corners: Corners, measured: dict[str, tuple[float, float]]) -> bool:
    """Assert absolute orientation, which nearest() structurally cannot.

    nearest() compares a normalised probe against normalised targets, so a
    uniform inversion of either axis is an isometry of that comparison and
    cancels exactly - inverting height, or swapping the axes, leaves every
    identification in this file unchanged. Orientation therefore has to be
    checked against fixed expectations, which is what this does. The margin
    is asserted too, so an anchor drifting toward the boundary is caught
    before it starts passing by luck.
    """
    ok = True
    print(f"\n{'vowel':7s} {'height':>8s} {'frontness':>10s}  {'expected':16s} result")
    for v, (want_open, want_front) in QUADRANTS.items():
        h, fr = normalise(*measured[v], corners)
        placed = (h > 0.5) == want_open and (fr > 0.5) == want_front
        clear = abs(h - 0.5) >= MARGIN and abs(fr - 0.5) >= MARGIN
        ok &= placed and clear
        expect = f"{'open' if want_open else 'close'}/{'front' if want_front else 'back'}"
        note = "OK" if placed and clear else (
            "WRONG ORIENTATION" if not placed else "TOO NEAR BOUNDARY")
        print(f"{v:7s} {h:8.3f} {fr:10.3f}  {expect:16s} {note}")
    return ok


def main() -> int:
    row = "male"
    table = REFERENCE[row]

    # Calibrate from *measured* corners, not the published ones - this is what
    # the real app does, and it means any bias in the measurement cancels
    # instead of showing up as a placement error.
    measured_corners = {v: measure(*table[v]) for v in CORNER_VOWELS}
    corners = corners_of(measured_corners)

    picked = pick_reference(corners)
    print(f"calibration -> reference row {picked!r} (expected {row!r})")
    ok = picked == row

    print(f"\n{'vowel':7s} {'target F1/F2':>14s} {'measured':>14s} "
          f"{'identified':>11s} {'dist':>7s}  result")
    measured = {}
    for v in NINE:
        t1, t2 = table[v]
        m1, m2 = measure(t1, t2)
        measured[v] = (m1, m2)
        got, dist = nearest(m1, m2, corners, row)
        good = got == v
        ok &= good
        print(f"{v:7s} {f'{t1:.0f}/{t2:.0f}':>14s} {f'{m1:.0f}/{m2:.0f}':>14s} "
              f"{got:>11s} {dist:7.3f}  {'OK' if good else 'MISPLACED'}")

    ok &= check_axes(corners, measured)

    print("\n[PASS] placement validated" if ok
          else "\n[FAIL] a measured vowel landed on the wrong target")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
