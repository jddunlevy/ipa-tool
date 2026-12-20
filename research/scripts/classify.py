"""Which of the nine vowels does a token look like? Posteriors, not a label.

A diagonal-covariance Gaussian per vowel, hand-rolled in ~60 lines. Deliberately
the simplest thing that produces calibrated-ish probabilities, because milestone
1's question is whether the hand-built features separate the vowels at all —
a model with enough capacity to paper over weak features would answer a
different question. No torch, no sklearn.

Two properties that matter more than the model choice:

  leave-one-out   A token is never scored by a model that has seen it. With six
                  takes per vowel, scoring in-sample would report near-perfect
                  accuracy no matter how bad the features were.
  per-channel     A token flagged by quality.py keeps the channel that is still
                  good. Its formants drop out of both the fit and the score,
                  and its lip features carry it alone.

Six samples per class is thin for nine features, so class variances are shrunk
toward the pooled within-class variance. Without that, one vowel that happened
to be recorded consistently gets a near-zero variance and swallows everything.
"""

from __future__ import annotations

import math

from quality import assess

AUDIO_FEATURES = ("F1", "F2", "F3")
LIP_FEATURES = ("lip_width_norm", "lip_wh_ratio", "lip_aperture_norm",
                "mouthPucker", "mouthFunnel", "jawOpen")
FEATURES = AUDIO_FEATURES + LIP_FEATURES

# Weight on the pooled variance when shrinking a class variance. 2 pseudo-counts
# against ~6 real ones: enough to stop a lucky-consistent vowel dominating,
# small enough that a genuinely tight class stays tight.
SHRINKAGE = 2.0
VAR_FLOOR = 1e-3        # in z-units, after standardising


def _num(row, key):
    v = row.get(key)
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(f) or math.isinf(f)) else f


def vector(row, verdict) -> dict[str, float]:
    """The usable features of one token. A channel the quality pass rejected is
    simply absent, rather than being imputed — a guessed F2 is a wrong F2."""
    out = {}
    for name in FEATURES:
        if name in AUDIO_FEATURES and not verdict.get("audioOk", True):
            continue
        if name in LIP_FEATURES and not verdict.get("faceOk", True):
            continue
        v = _num(row, name)
        if v is not None:
            out[name] = v
    return out


def _mean(xs):
    return sum(xs) / len(xs)


def _var(xs, mu):
    return sum((x - mu) ** 2 for x in xs) / max(1, len(xs) - 1)


def fit(samples: list[tuple[str, dict[str, float]]]) -> dict:
    """samples = [(ipa, {feature: value}), ...]."""
    # Standardise on the training fold only, so leave-one-out stays honest.
    scale = {}
    for name in FEATURES:
        xs = [v[name] for _, v in samples if name in v]
        if len(xs) < 2:
            continue
        mu = _mean(xs)
        sd = math.sqrt(_var(xs, mu)) or 1.0
        scale[name] = (mu, sd)

    def z(v):
        return {k: (x - scale[k][0]) / scale[k][1] for k, x in v.items() if k in scale}

    by_class: dict[str, list[dict]] = {}
    for ipa, v in samples:
        by_class.setdefault(ipa, []).append(z(v))

    # Pooled within-class variance per feature, for the shrinkage target.
    pooled = {}
    for name in scale:
        devs = []
        for vs in by_class.values():
            xs = [v[name] for v in vs if name in v]
            if len(xs) > 1:
                mu = _mean(xs)
                devs.extend((x - mu) ** 2 for x in xs)
        pooled[name] = (sum(devs) / len(devs)) if devs else 1.0

    classes = {}
    for ipa, vs in by_class.items():
        stats = {}
        for name in scale:
            xs = [v[name] for v in vs if name in v]
            if not xs:
                continue
            mu = _mean(xs)
            var = _var(xs, mu) if len(xs) > 1 else pooled[name]
            n = len(xs)
            var = (n * var + SHRINKAGE * pooled[name]) / (n + SHRINKAGE)
            stats[name] = (mu, max(var, VAR_FLOOR))
        classes[ipa] = stats

    return {"scale": scale, "classes": classes}


def predict_proba(model: dict, v: dict[str, float]) -> dict[str, float]:
    """Posterior over vowels for one feature vector. Uniform class prior."""
    scale, classes = model["scale"], model["classes"]
    zv = {k: (x - scale[k][0]) / scale[k][1] for k, x in v.items() if k in scale}

    logp = {}
    for ipa, stats in classes.items():
        total = 0.0
        used = 0
        for name, x in zv.items():
            if name not in stats:
                continue
            mu, var = stats[name]
            total += -0.5 * ((x - mu) ** 2 / var + math.log(2 * math.pi * var))
            used += 1
        # Per-feature average, so a token missing its formants is not simply
        # less likely under every class than one that has them.
        logp[ipa] = total / used if used else float("-inf")

    top = max(logp.values())
    if top == float("-inf"):
        n = len(classes)
        return {ipa: 1.0 / n for ipa in classes}
    exp = {ipa: math.exp(lp - top) for ipa, lp in logp.items()}
    z = sum(exp.values())
    return {ipa: e / z for ipa, e in exp.items()}


def leave_one_out(rows) -> dict:
    """Score every token with a model fitted without it."""
    verdicts = assess(rows)
    samples = [(str(r.get("ipa")), vector(r, verdict))
               for r, verdict in zip(rows, verdicts)]
    usable = [i for i, (ipa, v) in enumerate(samples) if ipa and v]

    vowels = sorted({samples[i][0] for i in usable})
    out, correct = [], 0
    confusion = {a: {b: 0 for b in vowels} for a in vowels}

    for i in usable:
        train = [samples[j] for j in usable if j != i]
        # Every class must survive the hold-out, or the token's own vowel
        # could vanish from the model and it would be unscoreable.
        if len({ipa for ipa, _ in train}) < len(vowels):
            continue
        probs = predict_proba(fit(train), samples[i][1])
        truth = samples[i][0]
        pred = max(probs, key=lambda k: probs[k])
        correct += pred == truth
        confusion[truth][pred] += 1
        r = rows[i]
        out.append({
            "ipa": truth, "take": r.get("take"), "word": r.get("word"),
            "speaker": r.get("speaker"), "set": r.get("set"),
            "predicted": pred, "correct": pred == truth,
            "probs": {k: round(v, 4) for k, v in probs.items()},
            "channels": sorted(samples[i][1]),
        })

    return {"vowels": vowels, "tokens": out,
            "accuracy": (correct / len(out)) if out else 0.0,
            "confusion": confusion, "n": len(out)}
