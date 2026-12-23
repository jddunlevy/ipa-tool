"""Check the published French vowel targets say what the project assumes.

The numbers are someone else's (Calliope 1989, via Gendrot & Adda-Decker 2005);
what this file guards is that they encode the contrast the project is built on.
If a future edit mis-transcribes a cell, an invariant breaks rather than the
targets quietly drifting.
"""
import sys
from pathlib import Path

# The console codepage here is cp1252 and every one of these scripts prints IPA,
# so the documented bare `python research\scripts\...` command would die on /ɛ/
# without this. Fixing it in the script rather than documenting an env var means
# it also works for anyone who runs it without reading the docs.
sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from targets import (Corners, CORNER_VOWELS, CORRECTIONS, NINE, REFERENCE, SETS, VOWELS,
                     corners_of, nearest, normalise, normalise_table, pick_reference,
                     reference_table, targets_for)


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
            good = a < b < c
            ok &= good
            print(f"{'/'.join((close, mid, open_)):12s} {row:8s} "
                  f"{f'{close} {a:.0f} < {mid} {b:.0f} < {open_} {c:.0f}':34s} "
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
    """Normalising a table by its own corners must pin those corners exactly.

    This is the only assertion in this file that compares against literal
    constants rather than other normalised values, which makes it this file's
    guard against a uniform axis inversion - check_cross_row and
    check_nearest_identity would both survive one. check_axes in
    test_placement.py is its counterpart there.
    """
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


def check_reference_pick() -> bool:
    """A row's own corners must select that row."""
    ok = True
    for row in ("male", "female"):
        got = pick_reference(corners_of(REFERENCE[row]))
        good = got == row
        ok &= good
        print(f"corners of {row:8s} -> {got:8s}  {'OK' if good else 'WRONG'}")
    return ok


def check_reference_boundary() -> bool:
    """The midpoint between the two rows must not be pulled toward either one.

    pick_reference used to divide by the reference value, so the row with
    larger numbers scored a smaller error for the same absolute deviation -
    a speaker exactly midway classified female every time. Symmetric division
    fixes that; this asserts it stays fixed.
    """
    male_ref = corners_of(REFERENCE["male"])
    female_ref = corners_of(REFERENCE["female"])
    mid = [(a + b) / 2 for a, b in zip(male_ref.box, female_ref.box)]
    male_err = sum(abs(a - b) / ((a + b) / 2)
                   for a, b in zip(mid, male_ref.box)) / len(mid)
    female_err = sum(abs(a - b) / ((a + b) / 2)
                     for a, b in zip(mid, female_ref.box)) / len(mid)
    good = abs(male_err - female_err) < 0.01
    print(f"\n{'row':8s} {'err at midpoint':>16s}")
    print(f"{'male':8s} {male_err:16.4f}")
    print(f"{'female':8s} {female_err:16.4f}")
    print(f"boundary symmetric (|diff| < 0.01)  {'OK' if good else 'WRONG'}")
    return good


def check_nearest_identity() -> bool:
    """Each reference vowel, fed back in, must identify as itself.

    This is the end-to-end shape of the real lookup with the measurement step
    removed, so a failure here is a transposed axis rather than bad audio.

    Reads reference_table rather than REFERENCE: nearest() is placement, and
    placement goes through the corrected table, so a corrected vowel's
    *published* value is no longer the point that identifies as itself - its
    corrected value is. Checking against REFERENCE here would be the exact
    "read REFERENCE directly for placement" mistake reference_table exists
    to prevent.
    """
    ok = True
    print(f"\n{'row':8s} {'vowel':7s} {'identified':12s} {'dist':>7s}  result")
    for row in ("male", "female"):
        tbl = reference_table(row)
        corners = corners_of(tbl)
        for v in NINE:
            f1, f2 = tbl[v]
            got, dist = nearest(f1, f2, corners, row)
            good = got == v and dist < 1e-9
            ok &= good
            print(f"{row:8s} {v:7s} {got:12s} {dist:7.4f}  "
                  f"{'OK' if good else 'WRONG'}")
    return ok


def check_targets_cover_nine() -> bool:
    """targets_for returns all ten French oral vowels, /a/ included.

    /a/ is both a calibration corner and a placement target. Dropping it would
    leave nearest() with no name for the open region, so an over-open vowel
    would be reported as something it is not.
    """
    ok = True
    for row in ("male", "female"):
        keys = set(targets_for(row))
        good = keys == set(VOWELS)
        ok &= good
        print(f"{row:8s} targets = {len(keys)} vowels  "
              f"{'OK' if good else f'WRONG: {sorted(keys)}'}")
    return ok


def check_error_paths() -> bool:
    """The three error paths that matter must actually raise, not just pass.

    Missing corner vowels, a degenerate normalisation span, and a calibration
    whose /i/ F2 sits below /u/'s (the Fix 3 guard, the signature of a wrong
    Praat ceiling reporting F2 as F3).
    """
    import tempfile

    import speakers

    ok = True

    try:
        corners_of({"i": (300.0, 2050.0)})
        print("missing corners            WRONG: accepted")
        ok = False
    except ValueError:
        print("missing corners             OK")

    try:
        flat = Corners(f1_lo=300.0, f1_hi=300.0, f2_lo=850.0, f2_hi=2050.0,
                       i=(300.0, 2050.0), a=(300.0, 1450.0), u=(300.0, 850.0))
        normalise(400.0, 1450.0, flat, "male")
        print("degenerate span             WRONG: accepted")
        ok = False
    except ValueError:
        print("degenerate span              OK")

    original_path = speakers.SPEAKERS_PATH
    tmpdir = tempfile.TemporaryDirectory()
    speakers.SPEAKERS_PATH = Path(tmpdir.name) / "speakers.json"
    try:
        try:
            speakers.set_calibration(
                "ceiling-fault-probe",
                {"i": (300.0, 800.0), "a": (650.0, 1300.0), "u": (350.0, 2050.0)})
            print("bad calibration box         WRONG: accepted")
            ok = False
        except ValueError:
            print("bad calibration box          OK")
    finally:
        speakers.SPEAKERS_PATH = original_path
        tmpdir.cleanup()

    return ok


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


def main() -> int:
    ok = check_coverage()
    ok &= check_invariants()
    ok &= check_height()
    ok &= check_corners_anchor()
    ok &= check_cross_row()
    ok &= check_ordering_survives()
    ok &= check_reference_pick()
    ok &= check_reference_boundary()
    ok &= check_nearest_identity()
    ok &= check_targets_cover_nine()
    ok &= check_error_paths()
    ok &= check_calibration_roundtrip()
    ok &= check_inside_own_triangle()
    ok &= check_published_values_intact()
    ok &= check_affine_matches_rectangle_on_own_row()
    print("\n[PASS] vowel targets validated" if ok else "\n[FAIL] targets violate the premise")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
