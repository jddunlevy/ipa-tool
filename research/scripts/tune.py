"""Per-tick analysis for the live tuner channel.

One window in, one estimate out. No I/O and no FastAPI import: the socket in
server/app.py owns the wire and this module owns the meaning, so the whole
analysis can be driven from a test script with synthetic audio and no server.

Nothing here re-implements an analysis. Formants come from lips.formants(),
voicing from lips.voicing(), plausibility from quality.absolute_flags() and
placement from targets.normalise() - the same four definitions the CLI
recorder and the research console already use.
"""

from __future__ import annotations

import math
from collections import deque
from typing import NamedTuple, Sequence

import numpy as np

from lips import (BLENDSHAPES_OF_INTEREST, REQUIRED_INDICES, SparseLandmarks,
                  formants, lip_metrics, voicing)
from quality import AUDIO_BAD, absolute_flags
from targets import (Corners, corners_of, nearest_at, normalise, pick_reference,
                     targets_for)

# 400 ms is long enough that a formant estimate means something and short
# enough to follow a held vowel; a 125 ms hop gives 3.2x overlap, so motion
# reads as smooth rather than stepped. Both are the spec's numbers.
WINDOW_S = 0.400
HOP_S = 0.125

# A majority of the window must be periodic. Measured on 400 ms windows: real
# held vowels return 1.00 in every window of every token tried, while white
# noise (peak 1.17), quiet hiss and digital silence all return 0.00. With the
# whole range empty between them, 0.5 is a midpoint rather than a threshold
# anyone tuned.
#
# Known limitation, measured: a whisper shaped by a LOW-F2 vocal tract can
# fool the pitch track. Synthetic whispered /i/ scores 0.00 and /u/ 0.46, but
# whispered /ɔ/ reaches 0.86 and is accepted as voiced - Praat finds
# periodicity in noise whose energy is concentrated low. The range guard does
# not help there either, since a whisper's formants are the real ones. A
# whispered open-back vowel therefore gets placed; lowering this threshold
# would not fix it and would cost the honest rejections.
VOICED_FRACTION_MIN = 0.5

# Shorter than this and the window is not worth a Praat fit: at 0.1 s a 75 Hz
# floor has under eight periods to work with.
MIN_WINDOW_S = 0.100

# The aura is taken over the last second of estimates - eight of them at the
# 125 ms hop. Long enough that a median means something, short enough that the
# display still follows a vowel being corrected.
TRAIL_S = 1.0

# An interquartile range over fewer than four points is noise about noise.
MIN_FOR_SPREAD = 4

# Radius bounds, in normalised chart units. Measured: a steady real vowel's
# per-axis IQR over 400 ms windows is 0.005-0.085 in height and 0.007-0.058 in
# frontness, so a floor of 0.03 stops the aura claiming a precision the
# measurement never has. The nine targets sit about 0.21 apart, so a radius
# past 0.25 spans its neighbours and asserts nothing worth drawing.
MIN_RADIUS = 0.03
MAX_RADIUS = 0.25

# Radius IS the spread, in the same units, until Phase 3 can judge it against
# a drawn aura. Kept at 1.0 so the number on the wire still means something.
SPREAD_GAIN = 1.0


class Estimate(NamedTuple):
    """One window's verdict.

    height/frontness are None whenever the estimate was rejected, so a
    consumer cannot accidentally plot a discarded measurement - the aura's
    whole claim is that it never asserts a position it does not have.
    """

    t_ms: int
    voiced: bool
    f0: float | None
    f1: float | None
    f2: float | None
    f3: float | None
    height: float | None
    frontness: float | None
    flags: tuple[str, ...]


def _num(x: float | None) -> float | None:
    """Praat returns NaN for "no formant here"; JSON cannot carry NaN."""
    if x is None:
        return None
    f = float(x)
    return None if (math.isnan(f) or math.isinf(f)) else f


def plausibility(f1: float | None, f2: float | None, f3: float | None,
                 peak: float) -> tuple[str, ...]:
    """Which of quality.py's absolute objections this estimate raises.

    Routed through absolute_flags rather than re-checking the ranges here, so
    "implausible" keeps one definition shared with the token pipeline. The
    face checks in that function sit out: their keys are absent, and it skips
    a missing key rather than flagging it.
    """
    flags = absolute_flags({"F1": f1, "F2": f2, "F3": f3, "audio_peak": peak})
    return tuple(sorted(set(flags) & AUDIO_BAD))


def estimate(samples: np.ndarray, sr: int, t_ms: int, corners: Corners,
             max_formant: float, row: str) -> Estimate:
    """Analyse one window into a placed, or deliberately unplaced, estimate.

    Two independent gates, because they fail on different things: the pitch
    track rejects breath and silence, which are in range but not periodic, and
    the range guard rejects a periodic signal whose formants are impossible -
    the signature of a ceiling fault reporting F2 as F3. Either one alone
    leaves a hole.
    """
    if samples.size < int(MIN_WINDOW_S * sr):
        return Estimate(t_ms, False, None, None, None, None, None, None,
                        ("short-window",))

    peak = float(np.abs(samples).max()) if samples.size else 0.0
    v = voicing(samples, sr)
    f = formants(samples, sr, max_formant)
    f1, f2, f3 = _num(f["F1"]), _num(f["F2"]), _num(f["F3"])

    flags = plausibility(f["F1"], f["F2"], f["F3"], peak)
    voiced = v["voicedFraction"] >= VOICED_FRACTION_MIN and not flags

    height = frontness = None
    if voiced and f1 is not None and f2 is not None:
        height, frontness = normalise(f1, f2, corners, row)

    return Estimate(t_ms, voiced, _num(v["f0"]), f1, f2, f3,
                    height, frontness, flags)


class Aura(NamedTuple):
    """What the chart draws: a centre, a radius, and how much it rests on."""

    height: float | None
    frontness: float | None
    radius: float
    n: int
    iqr_height: float | None
    iqr_frontness: float | None


def aura(estimates: Sequence[Estimate], now_ms: int,
         trail_s: float = TRAIL_S) -> Aura:
    """Reduce the trail window to a centre and a radius.

    Median, not mean: one bad formant estimate in a window of eight barely
    moves a median, and the case for showing this live at all is that it
    degrades honestly rather than animating noise. Radius is the interquartile
    range of those same estimates, so an unsteady vowel renders as a vague
    cloud instead of a confident dot in the wrong place - spread means
    steadiness, which is the semantics the spec chose over putting rounding in
    the size.

    An empty trail returns no centre and the maximum radius, which is what
    makes the aura fade on silence instead of flinging itself somewhere
    nonsensical.
    """
    cutoff = now_ms - int(trail_s * 1000)
    pts = [(e.height, e.frontness) for e in estimates
           if e.t_ms > cutoff and e.height is not None and e.frontness is not None]
    if not pts:
        return Aura(None, None, MAX_RADIUS, 0, None, None)

    hs = np.array([h for h, _ in pts])
    frs = np.array([fr for _, fr in pts])
    centre = (float(np.median(hs)), float(np.median(frs)))

    if len(pts) < MIN_FOR_SPREAD:
        # Too few to say anything about steadiness. Maximally vague is the
        # honest answer; a tight aura on two samples is a lie.
        return Aura(*centre, MAX_RADIUS, len(pts), None, None)

    iqr_h = float(np.percentile(hs, 75) - np.percentile(hs, 25))
    iqr_fr = float(np.percentile(frs, 75) - np.percentile(frs, 25))
    radius = min(max(SPREAD_GAIN * (iqr_h + iqr_fr) / 2, MIN_RADIUS), MAX_RADIUS)
    return Aura(*centre, radius, len(pts), iqr_h, iqr_fr)


def _round(x: float | None, places: int = 1) -> float | None:
    """Round for the wire, keeping None as None rather than as 0.0."""
    return None if x is None else round(float(x), places)


class TuneSession:
    """One learner's connection: their calibration, their clocks, their trails.

    The clock is enforced here rather than trusted, because the browser's
    FaceLandmarker needs strictly increasing timestamps for the life of the
    instance and a tuner session is long-lived. A client that restarts its
    clock between utterances - the obvious bug, and one this project already
    hit once in extract_features.py - then shows up as rejected ticks instead
    of as a silently mis-ordered trail.

    The two streams keep separate clocks on purpose. Face frames arrive at
    ~15 Hz and audio windows at ~8 Hz, so they interleave; one shared
    last-seen timestamp would reject the audio tick at 125 ms because a face
    frame at 130 ms got there first.
    """

    # Bounded so a long session cannot grow without limit: at 8 Hz and 15 Hz
    # respectively these hold about four seconds, well past the one-second
    # trail anything actually reads.
    TRAIL_MAX = 32
    FACE_MAX = 64

    def __init__(self, speaker: str, measured: dict[str, tuple[float, float]],
                 max_formant: float, sample_rate: int):
        self.speaker = speaker
        self.max_formant = max_formant
        self.sample_rate = sample_rate
        self.corners = corners_of(measured)
        self.row = pick_reference(self.corners)
        self.targets = targets_for(self.row)
        self.last_audio_ms = -1
        self.last_face_ms = -1
        self._trail: deque[Estimate] = deque(maxlen=self.TRAIL_MAX)
        self._faces: deque[tuple[int, dict[str, float]]] = deque(maxlen=self.FACE_MAX)

    # --- lips ---------------------------------------------------------------

    def push_face(self, t_ms: int, width: int, height: int,
                  points: dict[int, tuple[float, float]],
                  blendshapes: dict[str, float]) -> bool:
        """Fold one landmark frame into the lip trail. False if out of order.

        Geometry is computed here and the raw points thrown away: lip_metrics
        is the only lip-geometry implementation, the metrics are what any
        consumer wants, and 478 points per frame at 15 Hz is not worth
        holding. Frames missing any required index are dropped rather than
        part-measured, matching _aggregate_landmarks in the token path.
        """
        if t_ms <= self.last_face_ms:
            return False
        self.last_face_ms = t_ms
        if not all(i in points for i in REQUIRED_INDICES):
            return False
        # Real pixel dims, as in the token path: coords are normalised
        # per-axis, so a shared scale factor would skew width against height
        # by the frame's aspect ratio.
        row = lip_metrics(SparseLandmarks(points), width, height)
        row.update({n: float(blendshapes.get(n, float("nan")))
                    for n in BLENDSHAPES_OF_INTEREST})
        self._faces.append((t_ms, row))
        return True

    def lip_state(self, now_ms: int) -> dict:
        """Median lip geometry over the trail window, and how stale it is.

        `rounding` is the median mouthPucker, named for what it will drive -
        the needle - but left as the raw blendshape. Mapping it to 0..1
        against a per-vowel target needs the lip model learned from takes,
        which is Phase 3's, and inventing a scale here would put an unsourced
        number on the wire.
        """
        cutoff = now_ms - int(TRAIL_S * 1000)
        fresh = [row for t, row in self._faces if t > cutoff]
        if not fresh:
            age = None if self.last_face_ms < 0 else now_ms - self.last_face_ms
            return {"metrics": None, "rounding": None, "ageMs": age, "n": 0}
        keys = sorted({k for row in fresh for k in row})
        metrics: dict[str, float | None] = {}
        for k in keys:
            vals = [row[k] for row in fresh
                    if k in row and not math.isnan(row[k])]
            metrics[k] = float(np.median(vals)) if vals else None
        return {"metrics": metrics, "rounding": metrics.get("mouthPucker"),
                "ageMs": now_ms - self.last_face_ms, "n": len(fresh)}

    # --- audio --------------------------------------------------------------

    def push_audio(self, samples: np.ndarray, t_ms: int) -> dict | None:
        """Analyse one window and return the tick to send. None if out of order."""
        if t_ms <= self.last_audio_ms:
            return None
        self.last_audio_ms = t_ms

        est = estimate(samples, self.sample_rate, t_ms, self.corners,
                       self.max_formant, self.row)
        self._trail.append(est)
        a = aura(self._trail, t_ms)

        # Named from the aura centre, not from this window alone: the label a
        # learner reads should be as steady as the dot they are looking at.
        named = None
        if a.height is not None and a.frontness is not None:
            vowel, dist = nearest_at(a.height, a.frontness, self.row)
            named = {"vowel": vowel, "dist": round(dist, 4)}

        return {
            "type": "tick",
            "t": t_ms,
            "voiced": est.voiced,
            "f0": _round(est.f0),
            "F1": _round(est.f1),
            "F2": _round(est.f2),
            "F3": _round(est.f3),
            "flags": list(est.flags),
            "position": (None if a.height is None else
                         {"height": round(a.height, 4),
                          "frontness": round(a.frontness, 4)}),
            # The aura centre is what the label is named from; this is the
            # single window behind it, so the browser can draw the scatter
            # without normalising F1/F2 itself - which would be a second
            # implementation of normalise() in TypeScript.
            "raw": (None if est.height is None else
                    {"height": round(est.height, 4),
                     "frontness": round(est.frontness, 4)}),
            "spread": {"radius": round(a.radius, 4), "n": a.n,
                       "iqrHeight": _round(a.iqr_height, 4),
                       "iqrFrontness": _round(a.iqr_frontness, 4)},
            "nearest": named,
            "lip": self.lip_state(t_ms),
        }
