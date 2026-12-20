"""Shared lip-geometry and formant helpers.

One module so check_setup.py, record_minimal_pairs.py and the notebook all
compute features the same way. Keep it small: indices, two geometry functions,
one formant function.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "face_landmarker.task"

# --- landmark indices (MediaPipe face mesh, 478 points) ----------------------
# Lip contours, for drawing. Outer = vermilion border, inner = aperture edge.
LIPS_OUTER = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291,
              409, 270, 269, 267, 0, 37, 39, 40, 185]
LIPS_INNER = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308,
              415, 310, 311, 312, 13, 82, 81, 80, 191]

# The handful we actually measure.
CORNER_L, CORNER_R = 61, 291      # mouth corners -> width
OUTER_TOP, OUTER_BOT = 0, 17      # vermilion midpoints -> outer height
INNER_TOP, INNER_BOT = 13, 14     # aperture midpoints -> inner height
EYE_L, EYE_R = 33, 263            # outer eye corners -> scale reference

# Blendshapes the French rounding contrast should live in. /y ø œ/ are the
# front rounded vowels English lacks, so pucker/funnel are the whole question;
# jawOpen is carried along as the height proxy.
BLENDSHAPES_OF_INTEREST = ("mouthPucker", "mouthFunnel", "jawOpen")


# The only landmarks any feature here needs. The browser sends just these back
# rather than all 478, and Python scores them with the same geometry below, so
# the web path and the Python path cannot drift apart.
REQUIRED_INDICES = sorted(set(LIPS_OUTER + LIPS_INNER +
                              [CORNER_L, CORNER_R, OUTER_TOP, OUTER_BOT,
                               INNER_TOP, INNER_BOT, EYE_L, EYE_R]))


class SparseLandmarks:
    """Adapts a {index: (x, y)} mapping to the .x/.y access lip_metrics expects."""

    __slots__ = ("_pts",)

    def __init__(self, points: dict[int, tuple[float, float]]):
        self._pts = points

    def __getitem__(self, idx: int):
        x, y = self._pts[idx]
        return type("P", (), {"x": x, "y": y})()


def measure_fps(cap, probe_frames: int = 20, fallback: float = 30.0) -> float:
    """Trustworthy capture FPS.

    `cap.get(CAP_PROP_FPS)` returns -1.0 on some Windows/DSHOW webcams, and -1
    is truthy, so the usual `cap.get(...) or 30.0` idiom silently passes -1 to
    VideoWriter, which then writes a 0-byte file. Validate the reported value
    and otherwise time real frames, which is the honest number anyway.
    """
    import time as _time

    import cv2

    reported = cap.get(cv2.CAP_PROP_FPS)
    if reported is not None and 1.0 < float(reported) < 240.0:
        return float(reported)

    for _ in range(5):          # discard warm-up frames; the first few are slow
        cap.read()
    t0 = _time.perf_counter()
    grabbed = 0
    for _ in range(probe_frames):
        if not cap.read()[0]:
            break
        grabbed += 1
    dt = _time.perf_counter() - t0
    if grabbed >= 5 and dt > 0:
        return round(grabbed / dt, 2)
    return fallback


def _xy(landmarks, idx: int, w: int, h: int) -> tuple[float, float]:
    lm = landmarks[idx]
    return lm.x * w, lm.y * h


def _dist(landmarks, a: int, b: int, w: int, h: int) -> float:
    ax, ay = _xy(landmarks, a, w, h)
    bx, by = _xy(landmarks, b, w, h)
    return math.hypot(ax - bx, ay - by)


def lip_metrics(landmarks, w: int, h: int) -> dict[str, float]:
    """Scale-invariant lip geometry from one frame's landmarks.

    Pixel distances are divided by inter-ocular distance so the numbers survive
    the subject leaning toward or away from the camera. Rounded vowels should
    show low width_norm with high-ish height -> small width/height ratio.
    """
    eye = _dist(landmarks, EYE_L, EYE_R, w, h) or 1.0
    width = _dist(landmarks, CORNER_L, CORNER_R, w, h)
    outer_h = _dist(landmarks, OUTER_TOP, OUTER_BOT, w, h)
    inner_h = _dist(landmarks, INNER_TOP, INNER_BOT, w, h)
    return {
        "lip_width_norm": width / eye,
        "lip_height_norm": outer_h / eye,
        "lip_aperture_norm": inner_h / eye,
        "lip_wh_ratio": width / outer_h if outer_h > 1e-6 else float("nan"),
        "interocular_px": eye,
    }


def blendshape_dict(blendshapes) -> dict[str, float]:
    """All 52 category scores as name -> score."""
    return {c.category_name: float(c.score) for c in blendshapes}


# --- audio -------------------------------------------------------------------

def formants(audio: np.ndarray, sr: int, max_formant: float = 5500.0
             ) -> dict[str, float]:
    """Median F1/F2/F3 over the voiced centre of a mono clip, via Praat (Burg).

    Median over the middle 60% rather than a single midpoint: steadier for
    hand-timed recordings where onset/offset carry coarticulation. 5500 Hz
    ceiling is Praat's female-voice default; drop to 5000 for a low male voice.
    """
    import parselmouth

    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
    fmt = snd.to_formant_burg(max_number_of_formants=5, maximum_formant=max_formant)

    t0, t1 = snd.xmin, snd.xmax
    span = t1 - t0
    times = np.linspace(t0 + 0.2 * span, t0 + 0.8 * span, 40)

    out: dict[str, float] = {}
    for n in (1, 2, 3):
        vals = [fmt.get_value_at_time(n, t) for t in times]
        vals = [v for v in vals if v is not None and not math.isnan(v)]
        out[f"F{n}"] = float(np.median(vals)) if vals else float("nan")
    return out


def voicing(audio: np.ndarray, sr: int, floor: float = 75.0,
            ceiling: float = 600.0) -> dict[str, float]:
    """Is this window periodic? Praat pitch, over the whole window.

    Energy cannot answer this: white noise at peak 1.17 measures louder than
    any vowel in the corpus. A pitch track can - on 400 ms windows a
    synthesised vowel returns a voiced fraction of 1.00 while white noise,
    quiet hiss and digital silence all return 0.00, with nothing in between.

    Praat's default 75-600 Hz band, unchanged: this only has to say whether a
    vowel is being held, and narrowing it would buy about a millisecond at the
    cost of dropping a high voice into silence.
    """
    import parselmouth

    snd = parselmouth.Sound(audio.astype(np.float64), sampling_frequency=sr)
    track = snd.to_pitch(pitch_floor=floor, pitch_ceiling=ceiling)
    frames = track.selected_array["frequency"]
    voiced = [float(v) for v in frames if v > 0]
    return {
        "voicedFraction": len(voiced) / len(frames) if len(frames) else 0.0,
        "f0": float(np.median(voiced)) if voiced else float("nan"),
    }
