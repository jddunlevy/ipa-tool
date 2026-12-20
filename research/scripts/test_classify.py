"""Prove the classifier on data with a known answer before trusting it on real
tokens — the same discipline that caught the silent sum() bug in the F-ratio.

Three checks:
  separable    synthetic vowels drawn far apart must be classified ~perfectly
  noise        features carrying no information must land near chance (1/9),
               NOT near 1.0 — a model that is confident on noise is broken
  per-channel  a token whose formants are flagged must still be scored on
               its lip features alone
"""
import random
import sys
from pathlib import Path

# The console codepage here is cp1252 and every one of these scripts prints IPA,
# so the documented bare `python research\scripts\...` command would die on /ɛ/
# without this. Fixing it in the script rather than documenting an env var means
# it also works for anyone who runs it without reading the docs.
sys.stdout.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify import FEATURES, leave_one_out  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
VOWELS = ['i', 'y', 'u', 'e', 'ø', 'o', 'ɛ', 'œ', 'ɔ']
rng = random.Random(7)


def make(separation, takes=6):
    """One row per take. `separation` scales how far apart the class means sit."""
    rows = []
    for c, ipa in enumerate(VOWELS):
        for t in range(takes):
            row = {'ipa': ipa, 'take': t + 1, 'speaker': 's', 'word': 'w',
                   'audio_peak': 0.2, 'n_frames_face': 66, 'pucker_std': 0.04}
            for f, name in enumerate(FEATURES):
                centre = separation * ((c + f) % len(VOWELS))
                row[name] = centre + rng.gauss(0, 1)
            # Keep formants inside quality.py's plausible band so the fixture
            # is not rejected before the classifier ever sees it.
            row['F1'] = 300 + (row['F1'] % 300)
            row['F2'] = 900 + (row['F2'] % 1500)
            row['F3'] = 2200 + (row['F3'] % 900)
            rows.append(row)
    return rows


ok = True
print(f"{'case':38s} {'accuracy':>9s} {'expected':>18s}")

res = leave_one_out(make(separation=6.0))
good = res['accuracy'] >= 0.90
ok &= good
print(f"{'well-separated synthetic vowels':38s} {res['accuracy']:9.2f} "
      f"{'>= 0.90':>18s}   {'ok' if good else 'FAIL'}")

res = leave_one_out(make(separation=0.0))
chance = 1 / len(VOWELS)
good = res['accuracy'] <= chance * 2.5
ok &= good
print(f"{'pure noise (must not be confident)':38s} {res['accuracy']:9.2f} "
      f"{f'<= {chance * 2.5:.2f}':>18s}   {'ok' if good else 'FAIL'}")

# Posteriors must be a distribution, always. Tolerance allows for the 4-dp
# rounding applied on the way out: nine classes can drift ~4.5e-4 from 1.
bad_sum = [t for t in res['tokens'] if abs(sum(t['probs'].values()) - 1) > 1e-3]
ok &= not bad_sum
print(f"{'posteriors sum to 1':38s} {len(res['tokens']) - len(bad_sum):9d} "
      f"{'all tokens':>18s}   {'ok' if not bad_sum else 'FAIL'}")

# A silent clip loses its formants but keeps its lips.
rows = make(separation=6.0)
rows[0]['audio_peak'] = 0.0001
res = leave_one_out(rows)
tok = next((t for t in res['tokens']
            if t['ipa'] == rows[0]['ipa'] and t['take'] == rows[0]['take']), None)
good = tok is not None and not any(c.startswith('F') for c in tok['channels'])
ok &= good
print(f"{'flagged audio -> scored on lips only':38s} "
      f"{len(tok['channels']) if tok else 0:9d} {'lip features':>18s}   "
      f"{'ok' if good else 'FAIL'}")

# Real data, when any exists.
csvs = sorted((ROOT / 'features').glob('*.csv'))
if csvs:
    import csv as _csv
    rows = []
    for c in csvs:
        with c.open(encoding='utf-8') as fh:
            rows.extend(_csv.DictReader(fh))
    res = leave_one_out(rows)
    print(f"\nreal data: {res['n']} tokens, leave-one-out accuracy "
          f"{res['accuracy']:.1%}  (chance {1 / len(res['vowels']):.1%})")
    print('\n  confusion (row = truth, column = predicted)')
    vs = res['vowels']
    print('        ' + ' '.join(f'{v:>3s}' for v in vs))
    for a in vs:
        print(f'    {a:3s} ' + ' '.join(
            f'{res["confusion"][a][b] or ".":>3}' for b in vs))
else:
    print('\nno feature CSVs yet — synthetic cases only')

print('\n[PASS] classifier validated' if ok else '\n[FAIL]')
sys.exit(0 if ok else 1)
