"""Does the live channel's analysis admit vowels and reject everything else?

No hardware, no server. Synthetic audio only: the gate and the guard are the
two things standing between a jittery 400 ms estimate and a confident dot in
the wrong place, so they are checked against signals whose answers are known.

Deliberately NOT here: a test claiming to catch a wrong Praat ceiling. Male
/u/ and /o/ synthesised with five formants measure correctly at both 5000 and
5500 Hz, because a 5-pole signal gives the Burg fit exactly the poles it
expects. The trap is real on a real voice but cannot be staged this way, so
the range guard is checked against values that are actually out of range
instead of against audio pretending to produce them.
"""
import sys
from pathlib import Path

import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))
from lips import (CORNER_L, CORNER_R, EYE_L, EYE_R, INNER_BOT, INNER_TOP,
                  OUTER_BOT, OUTER_TOP, REQUIRED_INDICES)
from targets import CORNER_VOWELS, REFERENCE, corners_of
from test_formants import SR, synth
from tune import (HOP_S, MAX_RADIUS, MIN_RADIUS, VOICED_FRACTION_MIN, Estimate,
                  TuneSession, aura, estimate, plausibility)

CEILING = 5000.0
FILLERS = (2600.0, 3500.0, 4500.0)
WINDOW_S = 0.400


def male_corners():
    """A calibration box from the male reference row, as published.

    Published rather than measured: this file is testing the gate, not the
    normalisation, and test_placement.py already covers measured corners.
    """
    return corners_of({v: REFERENCE["male"][v] for v in CORNER_VOWELS})


def vowel(name: str, dur: float = WINDOW_S, f0: float = 120.0) -> np.ndarray:
    f1, f2 = REFERENCE["male"][name]
    return synth((f1, f2) + FILLERS, f0=f0, dur=dur)


def whisper(name: str, dur: float = WINDOW_S) -> np.ndarray:
    """The same vocal tract with a noise source: formants real, pitch absent."""
    f1, f2 = REFERENCE["male"][name]
    return synth((f1, f2) + FILLERS, dur=dur, voiced=False)


def check_gate() -> bool:
    """Held vowels in, everything else out.

    The whispered /i/ is the case that matters. Noise, hiss and silence are
    all rejected by the range guard whatever the voicing threshold says, so
    without a signal whose formants are genuinely in range this check would
    pass with the gate switched off entirely - verified by setting
    VOICED_FRACTION_MIN to 0.0, which left every other row unchanged.
    """
    rng = np.random.default_rng(0)
    n = int(WINDOW_S * SR)
    cases = [
        ("vowel /i/", vowel("i"), True),
        ("vowel /u/", vowel("u"), True),
        ("vowel /i/ f0 220", vowel("i", f0=220.0), True),
        ("whispered /i/", whisper("i"), False),
        ("white noise", rng.normal(0, 0.3, n), False),
        ("quiet hiss", rng.normal(0, 0.005, n), False),
        ("silence", np.zeros(n), False),
    ]
    corners = male_corners()
    ok = True
    print(f"{'signal':20s} {'voiced':>7s} {'F1':>7s} {'F2':>7s} "
          f"{'placed':>7s}  flags")
    for name, audio, want_voiced in cases:
        e = estimate(audio, SR, 0, corners, CEILING, "male")
        placed = e.height is not None and e.frontness is not None
        good = e.voiced == want_voiced and placed == want_voiced
        ok &= good
        f1 = "-" if e.f1 is None else f"{e.f1:.0f}"
        f2 = "-" if e.f2 is None else f"{e.f2:.0f}"
        print(f"{name:20s} {str(e.voiced):>7s} {f1:>7s} {f2:>7s} "
              f"{str(placed):>7s}  {','.join(e.flags) or '-'}"
              f"{'' if good else '   <-- WRONG'}")
    return ok


def check_placement() -> bool:
    """A gated estimate lands in the right half of the chart.

    Coarse on purpose - test_placement.py owns per-vowel accuracy. This only
    proves the gate hands normalise() the formants it measured, in the order
    it measured them.
    """
    corners = male_corners()
    cases = [("i", "close", "front"), ("u", "close", "back"), ("ɔ", "open", "back")]
    ok = True
    print(f"\n{'vowel':7s} {'height':>8s} {'frontness':>10s}  expected")
    for v, height_word, front_word in cases:
        e = estimate(vowel(v), SR, 0, corners, CEILING, "male")
        if e.height is None or e.frontness is None:
            print(f"{v:7s} {'-':>8s} {'-':>10s}  REJECTED")
            ok = False
            continue
        good = ((e.height > 0.5) == (height_word == "open")
                and (e.frontness > 0.5) == (front_word == "front"))
        ok &= good
        print(f"{v:7s} {e.height:8.3f} {e.frontness:10.3f}  "
              f"{height_word}/{front_word} {'OK' if good else '<-- WRONG'}")
    return ok


def check_guard() -> bool:
    """The range guard objects to exactly what quality.py objects to.

    Fed directly rather than synthesised: F1 at 1026 Hz is what white noise
    actually measured in this venv and is the signature of formant
    renumbering, but no 5-formant synthesis will produce it on demand.
    """
    cases = [
        ("plausible", (400.0, 1700.0, 2600.0, 0.30), ()),
        ("F1 renumbered", (1026.0, 1914.0, 2600.0, 0.30), ("F1-range",)),
        ("F2 below F1", (1700.0, 400.0, 2600.0, 0.30), ("F1-range", "F2-range",
                                                        "formant-order")),
        ("no formants", (float("nan"), float("nan"), float("nan"), 0.30),
         ("no-formants",)),
        ("silent", (float("nan"), float("nan"), float("nan"), 0.0),
         ("no-formants", "silent")),
    ]
    ok = True
    print(f"\n{'case':16s} {'flags':40s} result")
    for name, (f1, f2, f3, peak), want in cases:
        got = plausibility(f1, f2, f3, peak)
        good = got == tuple(sorted(want))
        ok &= good
        print(f"{name:16s} {','.join(got) or '-':40s} "
              f"{'OK' if good else f'WANTED {tuple(sorted(want))}'}")
    return ok


def check_short_window() -> bool:
    """Too little audio is refused rather than fitted."""
    corners = male_corners()
    e = estimate(vowel("i", dur=0.05), SR, 0, corners, CEILING, "male")
    ok = not e.voiced and e.flags == ("short-window",) and e.height is None
    print(f"\n50 ms window -> voiced {e.voiced}, flags {e.flags} "
          f"{'OK' if ok else '<-- WRONG'}")
    return ok


def _fake(t_ms: int, h: float | None, fr: float | None) -> Estimate:
    """An Estimate with only the fields aura() reads, so the trail can be
    tested without paying for a Praat fit per point."""
    voiced = h is not None
    return Estimate(t_ms, voiced, 120.0, 400.0, 1700.0, 2600.0, h, fr, ())


def check_trail() -> bool:
    """The aura centres on the median, widens with spread, and fades to
    nothing when the trail empties."""
    # Timestamps run 125..1000, not 0..875: the trail window is half-open, so
    # an estimate exactly TRAIL_S old falls out of it. Evaluating at 1000 with
    # a point at 0 would quietly drop that point and leave seven.
    ticks = list(range(125, 1001, 125))
    steady = [_fake(t, 0.30 + 0.002 * i, 0.70 + 0.002 * i)
              for i, t in enumerate(ticks)]
    scattered = [_fake(t, 0.10 + 0.10 * i, 0.10 + 0.10 * i)
                 for i, t in enumerate(ticks)]
    # Seven honest points and one wild one: the median must barely notice.
    outlier = ([_fake(t, 0.30, 0.70) for t in ticks[:-1]]
               + [_fake(ticks[-1], 5.0, 5.0)])

    cases = [
        ("empty", [], 1000, None, MAX_RADIUS),
        ("all stale", steady, 5000, None, MAX_RADIUS),
        ("two points", steady[:2], 1000, 0.301, MAX_RADIUS),
        ("steady, 8 points", steady, 1000, 0.307, MIN_RADIUS),
        ("scattered", scattered, 1000, 0.450, MAX_RADIUS),
        ("one outlier", outlier, 1000, 0.300, None),
    ]
    ok = True
    print(f"\n{'case':18s} {'n':>3s} {'height':>8s} {'radius':>8s}  result")
    for name, ests, now, want_h, want_r in cases:
        a = aura(ests, now)
        good = True
        if want_h is None:
            good &= a.height is None
        else:
            good &= a.height is not None and abs(a.height - want_h) < 0.01
        if want_r is not None:
            good &= abs(a.radius - want_r) < 1e-9
        ok &= good
        centre = "-" if a.height is None else f"{a.height:.3f}"
        print(f"{name:18s} {a.n:3d} {centre:>8s} "
              f"{a.radius:8.3f}  {'OK' if good else '<-- WRONG'}")

    # An unvoiced estimate in the trail must not be counted, nor drag the
    # centre toward zero: the newest tick here is unplaced, so only the seven
    # placed ones behind it may contribute.
    mixed = aura(steady[:-1] + [_fake(ticks[-1], None, None)], 1000)
    good = mixed.n == len(steady) - 1 and mixed.height is not None
    ok &= good
    print(f"{'rejects unplaced':18s} {mixed.n:3d} "
          f"{'-' if mixed.height is None else f'{mixed.height:8.3f}'} "
          f"{mixed.radius:8.3f}  "
          f"{'OK' if good else '<-- WRONG, an unplaced estimate was counted'}")
    return ok


def face_points(width_frac: float = 0.08) -> dict[int, tuple[float, float]]:
    """A synthetic landmark frame. Only the eight measured indices have to sit
    anywhere sensible, but every REQUIRED_INDICES entry must be present or the
    frame is dropped - which is itself worth testing."""
    pts = {i: (0.50, 0.50) for i in REQUIRED_INDICES}
    pts[EYE_L], pts[EYE_R] = (0.40, 0.35), (0.60, 0.35)
    pts[CORNER_L] = (0.50 - width_frac / 2, 0.60)
    pts[CORNER_R] = (0.50 + width_frac / 2, 0.60)
    pts[OUTER_TOP], pts[OUTER_BOT] = (0.50, 0.565), (0.50, 0.635)
    pts[INNER_TOP], pts[INNER_BOT] = (0.50, 0.585), (0.50, 0.615)
    return pts


def _json_safe(payload) -> bool:
    """json.dumps rejects NaN only with allow_nan=False - which is the point.

    Phase 1 was bitten by NaN reaching a JSON encoder through pandas; the
    socket would fail the same way per tick, so every payload is checked.
    """
    import json
    try:
        json.dumps(payload, allow_nan=False)
    except (ValueError, TypeError):
        return False
    return True


def check_session() -> bool:
    """The clock advances per stream, and the trail builds a steady aura."""
    measured = {v: REFERENCE["male"][v] for v in CORNER_VOWELS}
    s = TuneSession("probe", measured, CEILING, SR)
    ok = s.row == "male"
    print(f"\nsession row {s.row!r} (expected 'male') "
          f"{'OK' if ok else '<-- WRONG'}")

    audio = vowel("i")
    ticks = []
    for k in range(8):
        t = k * 125
        s.push_face(t, 640, 480, face_points(), {"mouthPucker": 0.40,
                                                 "mouthFunnel": 0.30,
                                                 "jawOpen": 0.10})
        ticks.append(s.push_audio(audio, t))

    last = ticks[-1]
    checks = [
        ("every tick returned", all(t is not None for t in ticks)),
        ("voiced", last["voiced"] is True),
        ("named /i/", last["nearest"] is not None and last["nearest"]["vowel"] == "i"),
        ("8 in the trail", last["spread"]["n"] == 8),
        ("radius clamped to floor", abs(last["spread"]["radius"] - MIN_RADIUS) < 1e-9),
        ("lip metrics present", last["lip"]["metrics"] is not None),
        ("rounding is the pucker median",
         last["lip"]["rounding"] is not None
         and abs(last["lip"]["rounding"] - 0.40) < 1e-6),
        ("no NaN on the wire", _json_safe(last)),
    ]

    # The clock: a repeated or rewound timestamp is refused on both streams,
    # and the two streams do not block each other when they interleave.
    checks += [
        ("repeated audio t refused", s.push_audio(audio, 875) is None),
        ("rewound audio t refused", s.push_audio(audio, 100) is None),
        ("repeated face t refused",
         s.push_face(875, 640, 480, face_points(), {}) is False),
        ("interleaved face ahead of audio accepted",
         s.push_face(1000, 640, 480, face_points(), {}) is True
         and s.push_audio(audio, 950) is not None),
        ("frame missing an index dropped",
         s.push_face(1100, 640, 480, {0: (0.5, 0.5)}, {}) is False),
    ]

    for name, good in checks:
        ok &= bool(good)
        print(f"  {name:42s} {'OK' if good else '<-- WRONG'}")
    return ok


def report_cost() -> bool:
    """Per-tick cost against the 125 ms hop. Printed, never asserted.

    A timing assertion would fail on a loaded machine and teach everyone to
    ignore the suite, but the number still has to be visible: the socket does
    a pitch track and a formant fit per tick, and Phase 3 renders in the same
    budget.
    """
    import time

    measured = {v: REFERENCE["male"][v] for v in CORNER_VOWELS}
    s = TuneSession("probe", measured, CEILING, SR)
    audio = vowel("i")
    costs = []
    for k in range(50):
        t0 = time.perf_counter()
        s.push_audio(audio, k * 125)
        costs.append((time.perf_counter() - t0) * 1000)
    print(f"\nper-tick cost: mean {sum(costs) / len(costs):.1f} ms, "
          f"max {max(costs):.1f} ms, against a {HOP_S * 1000:.0f} ms hop")
    return True


def main() -> int:
    print(f"voiced fraction threshold: {VOICED_FRACTION_MIN}\n")
    ok = check_gate()
    ok &= check_placement()
    ok &= check_guard()
    ok &= check_short_window()
    ok &= check_trail()
    ok &= check_session()
    ok &= report_cost()
    print("\n[PASS] tuner analysis validated" if ok
          else "\n[FAIL] the gate or the guard let the wrong thing through")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
