"""Synthesize vowels with known formants and check lips.formants() recovers F1/F2.

Full 5-formant cascade: Praat's Burg LPC with a 5500 Hz ceiling fits ~5 poles,
so the signal must actually contain 5 formants or it invents one.
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scipy.signal import lfilter
from lips import formants

SR = 16000

def synth(fs, f0=120.0, dur=1.0, sr=SR, voiced=True, seed=0):
    n = int(dur * sr)
    if voiced:
        src = np.zeros(n)
        src[::int(sr / f0)] = 1.0
        src = lfilter([1.0], [1.0, -0.97], src)       # glottal tilt
    else:
        # A whisper: the same vocal tract, a noise source instead of a pulse
        # train, and no glottal tilt because there is no glottal pulse. The
        # formants still land where the filters put them, which is what makes
        # this the one signal only the voicing gate can reject.
        src = np.random.default_rng(seed).normal(0, 1.0, n)
    out = src
    for f, bw in zip(fs, (70, 90, 110, 140, 180)):    # realistic bandwidths
        r = np.exp(-np.pi * bw / sr)
        th = 2 * np.pi * f / sr
        out = lfilter([1 - 2*r*np.cos(th) + r*r], [1, -2*r*np.cos(th), r*r], out)
    return out / (np.abs(out).max() + 1e-9) * 0.9

# French cardinal vowels (Calliope/Gendrot-Adda values, male-ish), + F4/F5 fillers
CASES = {
    "i": (280, 2250, 2900, 3600, 4500),
    "y": (300, 1900, 2200, 3500, 4500),
    "u": (320,  800, 2400, 3400, 4500),
    "e": (400, 2100, 2650, 3500, 4500),
    "o": (430,  850, 2500, 3400, 4500),
    "a": (750, 1200, 2600, 3500, 4500),
}


def main() -> int:
    print(f"{'vowel':6s} {'target F1/F2':>14s} {'measured F1/F2':>16s}   err%")
    worst = 0.0
    for v, fs in CASES.items():
        got = formants(synth(fs), SR)
        g1, g2 = got["F1"], got["F2"]
        e1 = abs(g1 - fs[0]) / fs[0] * 100
        e2 = abs(g2 - fs[1]) / fs[1] * 100
        worst = max(worst, e1, e2)
        print(f"{v:6s} {str(fs[0]) + '/' + str(fs[1]):>14s} {f'{g1:.0f}/{g2:.0f}':>16s}"
              f"   {e1:.1f}/{e2:.1f}")
    print(f"\nworst F1/F2 error: {worst:.1f}%")
    ok = worst <= 10
    print("[PASS] formant extraction validated" if ok else "[FAIL]")
    return 0 if ok else 1


# Wrapped in main() so test_placement.py can import synth() without this
# module running its own checks and calling sys.exit on import.
if __name__ == "__main__":
    sys.exit(main())
