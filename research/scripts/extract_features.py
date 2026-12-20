"""Turn a recording session into one feature row per token.

    python research/scripts/extract_features.py                  # newest session
    python research/scripts/extract_features.py --session 20261218-164500_jaxon
    python research/scripts/extract_features.py --all

Writes research/features/<session>.csv. Importable too: the notebook calls
`extract_session()` directly so it can re-run extraction without shelling out.

Per token we take the median over the middle 60% of frames / samples. The edges
carry the /s/ onset and the release, where the lips are still travelling; the
middle is the steady nucleus that actually encodes the vowel.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
import pandas as pd
import soundfile as sf
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

from lips import (BLENDSHAPES_OF_INTEREST, MODEL_PATH, REQUIRED_INDICES,
                  SparseLandmarks, blendshape_dict, formants, lip_metrics)
from speakers import DEFAULT_CEILING, ceiling_for, session_speaker

ROOT = Path(__file__).resolve().parent.parent
RECORDINGS = ROOT / "recordings"
FEATURES = ROOT / "features"

MIDDLE = (0.2, 0.8)   # fraction of the token treated as steady state


def _landmarker() -> vision.FaceLandmarker:
    if not MODEL_PATH.exists():
        sys.exit(f"missing {MODEL_PATH}\n  -> python research/scripts/fetch_models.py")
    return vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            output_face_blendshapes=True,
        ))


def video_features(path: Path, lm: vision.FaceLandmarker, fps: float = 30.0,
                   ts_base_ms: int = 0) -> tuple[dict[str, float], int]:
    """Median lip geometry + blendshapes over the steady middle of one clip.

    Returns (features, next_ts_base_ms). RunningMode.VIDEO demands timestamps
    that strictly increase for the life of the landmarker, so tokens sharing one
    instance have to continue the clock rather than restart it at zero.
    """
    if not path.exists() or path.stat().st_size == 0:
        print(f"    !! {path.name} is missing or empty")
        return {"n_frames_face": 0}, ts_base_ms

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        print(f"    !! {path.name} could not be opened")
        return {"n_frames_face": 0}, ts_base_ms

    step = 1000.0 / fps if fps and fps > 1 else 1000.0 / 30.0
    per_frame: list[dict[str, float]] = []
    idx = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        res = lm.detect_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB,
                     data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)),
            ts_base_ms + int(idx * step))
        idx += 1
        if not res.face_landmarks:
            continue
        row = lip_metrics(res.face_landmarks[0], w, h)
        if res.face_blendshapes:
            bs = blendshape_dict(res.face_blendshapes[0])
            row.update({n: bs.get(n, np.nan) for n in BLENDSHAPES_OF_INTEREST})
        per_frame.append(row)
    cap.release()
    next_base = ts_base_ms + int(idx * step) + 1000   # 1 s gap between tokens

    if not per_frame:
        print(f"    !! no face found in any of {idx} frames of {path.name}")
        return {"n_frames_face": 0}, next_base

    df = pd.DataFrame(per_frame)
    lo, hi = int(len(df) * MIDDLE[0]), max(int(len(df) * MIDDLE[1]), 1)
    mid = df.iloc[lo:hi] if hi > lo else df
    out = {c: float(mid[c].median()) for c in df.columns}
    out["n_frames_face"] = len(df)
    # Spread of the rounding gesture across the nucleus: a token where the
    # speaker never settled shows up as a large value here.
    out["pucker_std"] = float(mid["mouthPucker"].std()) if "mouthPucker" in mid else np.nan
    return out, next_base


def landmark_features(path: Path, width: int = 0, height: int = 0) -> dict[str, float]:
    """Same medians as video_features, from landmarks the browser already computed.

    Web-recorded takes ship landmarks as JSON instead of a decodable mp4, so the
    geometry still runs through lip_metrics() and the two capture paths produce
    directly comparable columns.
    """
    import json

    frames = json.loads(path.read_text(encoding="utf-8"))
    rows: list[dict[str, float]] = []
    for fr in frames:
        pts = fr.get("points") or {}
        try:
            pts = {int(k): (float(v[0]), float(v[1])) for k, v in pts.items()}
        except (TypeError, ValueError, IndexError):
            continue
        if not all(i in pts for i in REQUIRED_INDICES):
            continue
        row = lip_metrics(SparseLandmarks(pts), width, height)
        bs = fr.get("blendshapes") or {}
        row.update({n: float(bs.get(n, np.nan)) for n in BLENDSHAPES_OF_INTEREST})
        rows.append(row)

    if not rows:
        print(f"    !! no usable frames in {path.name}")
        return {"n_frames_face": 0}

    df = pd.DataFrame(rows)
    lo, hi = int(len(df) * MIDDLE[0]), max(int(len(df) * MIDDLE[1]), 1)
    mid = df.iloc[lo:hi] if hi > lo else df
    out = {c: float(mid[c].median()) for c in df.columns}
    out["n_frames_face"] = len(df)
    out["pucker_std"] = float(mid["mouthPucker"].std()) if "mouthPucker" in mid else np.nan
    return out


def audio_features(path: Path, max_formant: float = 5500.0) -> dict[str, float]:
    audio, sr = sf.read(str(path), dtype="float64", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    out: dict[str, float] = {"audio_peak": float(np.abs(audio).max()) if audio.size else 0.0}
    if audio.size < sr * 0.1:
        out.update({"F1": np.nan, "F2": np.nan, "F3": np.nan})
        return out
    lo, hi = int(audio.size * MIDDLE[0]), int(audio.size * MIDDLE[1])
    out.update(formants(audio[lo:hi], sr, max_formant))
    return out


def extract_session(session_dir: Path, max_formant: float = 5500.0) -> pd.DataFrame:
    tokens_csv = session_dir / "tokens.csv"
    if not tokens_csv.exists():
        raise FileNotFoundError(f"no tokens.csv in {session_dir}")
    tokens = pd.read_csv(tokens_csv)

    rows = []
    ts_base = 0
    with _landmarker() as lm:
        for n, tok in enumerate(tokens.to_dict("records"), 1):
            row = dict(tok)
            lm_json = tok.get("landmarks")
            if lm_json and (session_dir / str(lm_json)).exists():
                row.update(landmark_features(session_dir / str(lm_json),
                                            int(tok.get("width") or 0),
                                            int(tok.get("height") or 0)))
            else:
                vid, ts_base = video_features(session_dir / tok["video"], lm,
                                              float(tok.get("fps") or 30.0), ts_base)
                row.update(vid)
            row.update(audio_features(session_dir / tok["audio"], max_formant))
            rows.append(row)
            print(f"  [{n:3d}/{len(tokens)}] /{tok['ipa']}/ {tok['word']}  "
                  f"F1={row.get('F1', float('nan')):.0f} F2={row.get('F2', float('nan')):.0f} "
                  f"pucker={row.get('mouthPucker', float('nan')):.2f} "
                  f"w/h={row.get('lip_wh_ratio', float('nan')):.2f}")
    return pd.DataFrame(rows)


def sessions() -> list[Path]:
    return sorted(p for p in RECORDINGS.glob("*") if (p / "tokens.csv").exists())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--session", help="session folder name (default: newest)")
    ap.add_argument("--all", action="store_true", help="every session found")
    # Default comes from speakers.json, not a constant: a ceiling that suits
    # one voice renumbers another's formants, and the mistake is silent.
    ap.add_argument("--max-formant", type=float, default=None,
                    help="Praat ceiling; default is the speaker's setting "
                         f"from speakers.json, else {DEFAULT_CEILING:.0f}")
    args = ap.parse_args()

    found = sessions()
    if not found:
        sys.exit(f"no sessions with a tokens.csv under {RECORDINGS}\n"
                 f"  -> python research/scripts/record_minimal_pairs.py --speaker you")

    if args.all:
        targets = found
    elif args.session:
        targets = [RECORDINGS / args.session]
    else:
        targets = [found[-1]]

    FEATURES.mkdir(parents=True, exist_ok=True)
    for d in targets:
        speaker = session_speaker(d)
        ceiling = args.max_formant or ceiling_for(speaker)
        print(f"{d.name}:  speaker {speaker or '?'}  ceiling {ceiling:.0f} Hz")
        df = extract_session(d, ceiling)
        out = FEATURES / f"{d.name}.csv"
        df.to_csv(out, index=False)
        print(f"  -> {out}  ({len(df)} tokens, {len(df.columns)} columns)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
