"""Per-speaker analysis settings, so a voice is analysed the same way everywhere.

Right now that is one setting: the Praat formant ceiling. It has to be a
property of the speaker rather than a parameter of each run, because getting it
wrong is silent. Too high a ceiling and Praat fits a formant that is not there,
renumbering the rest, so a back vowel's F2 is reported as its F3 — a plausible
looking number in the wrong row. The first real session lost /u/ and /o/ that
way at the 5500 default and only showed it as "those takes disagree".

5500 Hz is Praat's higher-voice default and stays the fallback. 5000 suits a
low voice. Comparing sessions analysed at different ceilings is meaningless, so
storing it per speaker is also what keeps a re-extraction honest.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEAKERS_PATH = ROOT / "speakers.json"

DEFAULT_CEILING = 5500.0
# Praat's Burg algorithm fits max_number_of_formants poles below the ceiling.
# Outside this band the fit stops being about vowel formants at all.
CEILING_RANGE = (4000.0, 6500.0)

# The narrowest (F1, F2) spans a calibration may claim, in Hz. A box only has
# to be non-inverted to divide, but a near-degenerate one divides by almost
# nothing: three corners measured 1 Hz apart in F1 - what recording the same
# vowel three times, or a test tone, actually produces - sends an ordinary
# 400 Hz vowel to a normalised height of -122 instead of roughly 0..1, and it
# stays wrong for the life of the speaker.
#
# Set well below any real voice and well above a mistake. The published rows
# span 350 and 400 Hz in F1 and 1200 and 1550 Hz in F2, so these floors are
# about a quarter of the narrowest of them: a speaker cannot plausibly be that
# compressed, and a misrecorded corner cannot plausibly be that wide.
MIN_SPAN_HZ = (100.0, 300.0)


def load() -> dict[str, dict]:
    if not SPEAKERS_PATH.exists():
        return {}
    try:
        data = json.loads(SPEAKERS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save(data: dict[str, dict]) -> None:
    SPEAKERS_PATH.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n",
                             encoding="utf-8")


def ceiling_for(speaker: str | None) -> float:
    """The ceiling to analyse this speaker at, or the default if unset."""
    if not speaker:
        return DEFAULT_CEILING
    entry = load().get(str(speaker)) or {}
    try:
        hz = float(entry.get("maxFormant", DEFAULT_CEILING))
    except (TypeError, ValueError):
        return DEFAULT_CEILING
    lo, hi = CEILING_RANGE
    return hz if lo <= hz <= hi else DEFAULT_CEILING


def set_ceiling(speaker: str, hz: float) -> float:
    """Record a speaker's ceiling. Returns what was actually stored."""
    lo, hi = CEILING_RANGE
    if not (lo <= hz <= hi):
        raise ValueError(f"ceiling {hz} outside {lo}-{hi} Hz")
    data = load()
    data.setdefault(str(speaker), {})["maxFormant"] = float(hz)
    save(data)
    return float(hz)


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

    # A box that normalise() will reject is worse than no calibration: the
    # caller's "has this speaker calibrated?" check passes and the failure
    # surfaces later, at placement time. An /i/ whose F2 sits below /u/'s is
    # the signature of a ceiling fault reporting F2 as F3.
    from targets import corners_of
    corners = corners_of({v: tuple(entry[v]) for v in CORNER_VOWELS})
    # Phrased for a person, because this message now reaches a learner on the
    # calibration screen rather than only a researcher reading a traceback.
    if corners.f2_hi <= corners.f2_lo:
        raise ValueError(
            f"calibration does not form a usable vowel space: /i/'s F2 is "
            f"{corners.f2_hi:.0f} Hz but /u/'s is {corners.f2_lo:.0f} Hz, and "
            f"/i/ must be the more front of the two - were they recorded the "
            f"other way round?")
    f1_span = corners.f1_hi - corners.f1_lo
    f2_span = corners.f2_hi - corners.f2_lo
    min_f1, min_f2 = MIN_SPAN_HZ
    if f1_span < min_f1 or f2_span < min_f2:
        raise ValueError(
            f"calibration does not form a usable vowel space: F1 spans "
            f"{f1_span:.0f} Hz and F2 spans {f2_span:.0f} Hz, against minimums "
            f"of {min_f1:.0f} and {min_f2:.0f} - are the three corners really "
            f"different vowels?")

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


def session_speaker(session_dir: Path) -> str | None:
    """The speaker a recording session belongs to, from its tokens.csv."""
    tokens = session_dir / "tokens.csv"
    if not tokens.exists():
        return None
    import csv
    with tokens.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            return row.get("speaker") or None
    return None
