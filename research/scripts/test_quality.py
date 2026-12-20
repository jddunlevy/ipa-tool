"""Check quality.assess() flags what it should and stays quiet otherwise.

No hardware and no recordings needed: the cases below are hand-built rows.
If a real feature CSV is present it is scored too, as a regression guard —
the thresholds were chosen against the first real session, so a change that
starts flagging honest takes shows up here.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from quality import assess  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def row(ipa, take, F1, F2, F3, peak=0.2, frames=66, pstd=0.04, speaker="s"):
    return {"speaker": speaker, "ipa": ipa, "take": take, "F1": F1, "F2": F2,
            "F3": F3, "audio_peak": peak, "n_frames_face": frames,
            "pucker_std": pstd}


# Three honest takes per vowel, plus one deliberate fault each.
CASES = [
    # (label, rows, index under test, flags expected on it)
    ("clean /i/",
     [row("i", 1, 250, 2423, 2569), row("i", 2, 251, 2270, 2953),
      row("i", 3, 285, 2188, 2864)], 0, set()),

    ("renumbered /u/ — F1 of 1041 is really F2",
     [row("u", 1, 1041, 2056, 3435, pstd=0.37), row("u", 2, 299, 1038, 2196),
      row("u", 3, 281, 1107, 2202)], 0,
     {"F1-range", "unsteady", "F1-outlier", "F2-outlier", "F3-outlier"}),

    ("in-range but off-cohort /oe/ — F2 2370 among 1294/944",
     [row("œ", 1, 437, 1294, 2606), row("œ", 2, 442, 944, 2622),
      row("œ", 3, 442, 2370, 3209)], 2, {"F2-outlier"}),

    ("silent clip",
     [row("e", 1, 359, 1880, 2500, peak=0.0001)], 0, {"silent"}),

    ("face lost",
     [row("e", 1, 359, 1880, 2500, frames=2)], 0, {"no-face"}),

    ("formants out of order",
     [row("e", 1, 1900, 1880, 2500)], 0, {"F1-range", "formant-order"}),

    ("no formants extracted",
     [row("e", 1, None, None, None)], 0, {"no-formants"}),

    ("two takes only — cohort pass must stay silent",
     [row("o", 1, 393, 1016, 2470), row("o", 2, 367, 857, 2541)], 0, set()),
]

print(f"{'case':52s} {'expected':>8s} {'got':>8s}")
ok = True
for label, rows, idx, expected in CASES:
    got = set(assess(rows)[idx]["flags"])
    good = got == expected
    ok &= good
    print(f"{label:52s} {len(expected):8d} {len(got):8d}   "
          f"{'ok' if good else 'MISMATCH ' + str(sorted(got ^ expected))}")

# Regression guard against real data, when any exists.
csvs = sorted((ROOT / "features").glob("*.csv"))
if csvs:
    import csv as _csv
    rows = []
    for c in csvs:
        with c.open(encoding="utf-8") as fh:
            rows.extend(_csv.DictReader(fh))
    res = assess(rows)
    flagged = [(r, a) for r, a in zip(rows, res) if a["flags"]]
    print(f"\n{len(rows)} real tokens, {len(flagged)} flagged:")
    for r, a in flagged:
        print(f"  /{r['ipa']}/ take{r['take']:>2}  {','.join(a['flags'])}")
    # Thresholds were set so that honest takes pass. A big jump means drift.
    share = len(flagged) / len(rows)
    if share > 0.25:
        print(f"[FAIL] {share:.0%} of real tokens flagged — thresholds too tight")
        ok = False
else:
    print("\nno feature CSVs yet — synthetic cases only")

print("\n[PASS] token quality checks validated" if ok else "\n[FAIL]")
sys.exit(0 if ok else 1)
