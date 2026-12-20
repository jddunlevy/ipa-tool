"""Local web UI for the research tools. Browser captures, Python analyses.

    python research/server/app.py          # http://127.0.0.1:8420
    python research/server/app.py --port 9000 --no-open

The browser does webcam capture and live landmarking with the same MediaPipe
bundle Python uses; Python keeps the analysis, so Praat stays the single source
of truth for formants and `lips.py` the single source of truth for geometry.
Tokens land in research/recordings/ exactly as the CLI recorder writes them, so
extract_features.py and the notebook keep working unchanged.

Binds to localhost only - it hands out camera/mic access and writes files.
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
import time
import webbrowser
from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent          # research/
sys.path.insert(0, str(ROOT / "scripts"))

from lips import (BLENDSHAPES_OF_INTEREST, MODEL_PATH,  # noqa: E402
                  REQUIRED_INDICES, SparseLandmarks, formants, lip_metrics)
from quality import assess  # noqa: E402
from record_minimal_pairs import ASCII, SETS  # noqa: E402
from speakers import (CEILING_RANGE, DEFAULT_CEILING,  # noqa: E402
                      ceiling_for, load as load_speakers, set_ceiling,
                      session_speaker)

RECORDINGS = ROOT / "recordings"
FEATURES = ROOT / "features"
DIST = ROOT.parent / "web" / "dist"

MIDDLE = (0.2, 0.8)     # steady-state window, matching extract_features.py

app = FastAPI(title="ipa-coach research console")


# --- reference data ---------------------------------------------------------

@app.get("/api/config")
def config():
    """Everything the client needs to stay in step with the Python definitions."""
    return {
        "sets": {name: [{"ipa": ipa, "word": word, "hint": hint}
                        for ipa, word, hint in items]
                 for name, items in SETS.items()},
        "ascii": ASCII,
        "requiredIndices": REQUIRED_INDICES,
        "blendshapes": list(BLENDSHAPES_OF_INTEREST),
        "modelReady": MODEL_PATH.exists(),
        "sampleRate": 16_000,
        "takeSeconds": 1.6,
    }


@app.get("/api/model")
def model():
    if not MODEL_PATH.exists():
        raise HTTPException(503, "model missing - run research/scripts/fetch_models.py")
    return FileResponse(MODEL_PATH, media_type="application/octet-stream")


# --- audio analysis ----------------------------------------------------------

def _read_wav(upload: UploadFile) -> tuple[np.ndarray, int]:
    audio, sr = sf.read(io.BytesIO(upload.file.read()), dtype="float64",
                        always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    return audio, sr


@app.post("/api/formants")
async def api_formants(audio: UploadFile = File(...),
                       max_formant: float | None = Form(None),
                       speaker: str | None = Form(None)):
    """One clip -> F1/F2/F3. Backs the Check tab's microphone test."""
    if max_formant is None:
        max_formant = ceiling_for(speaker)
    samples, sr = _read_wav(audio)
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    out = {"sampleRate": sr, "peak": round(peak, 4),
           "durationS": round(samples.size / sr, 3) if sr else 0.0,
           "rms": round(float(np.sqrt(np.mean(samples ** 2))), 5) if samples.size else 0.0}
    if peak < 0.01:
        return {**out, "ok": False,
                "message": "essentially silent - check the input device or gain"}
    lo, hi = int(samples.size * MIDDLE[0]), int(samples.size * MIDDLE[1])
    f = formants(samples[lo:hi], sr, max_formant)
    ok = not (np.isnan(f["F1"]) or np.isnan(f["F2"]))
    return {**out, "ok": ok,
            **{k: (None if np.isnan(v) else round(v, 1)) for k, v in f.items()},
            "message": None if ok else "no formants found - was the vowel voiced?"}


# --- token capture -----------------------------------------------------------

def _aggregate_landmarks(frames: list[dict], width: int, height: int) -> dict[str, float]:
    """Per-frame browser landmarks -> the same medians extract_features computes."""
    rows: list[dict[str, float]] = []
    for fr in frames:
        pts = fr.get("points") or {}
        try:
            pts = {int(k): (float(v[0]), float(v[1])) for k, v in pts.items()}
        except (TypeError, ValueError, IndexError):
            continue
        if not all(i in pts for i in REQUIRED_INDICES):
            continue
        # Real pixel dims, matching the CLI path: coords are normalised
        # per-axis, so a shared scale factor would skew width/height by the
        # frame's aspect ratio.
        row = lip_metrics(SparseLandmarks(pts), width, height)
        bs = fr.get("blendshapes") or {}
        row.update({n: float(bs.get(n, np.nan)) for n in BLENDSHAPES_OF_INTEREST})
        rows.append(row)

    if not rows:
        return {"n_frames_face": 0}

    import pandas as pd
    df = pd.DataFrame(rows)
    lo, hi = int(len(df) * MIDDLE[0]), max(int(len(df) * MIDDLE[1]), 1)
    mid = df.iloc[lo:hi] if hi > lo else df
    out = {c: float(mid[c].median()) for c in df.columns}
    out["n_frames_face"] = len(df)
    out["pucker_std"] = float(mid["mouthPucker"].std()) if "mouthPucker" in mid else np.nan
    return out


@app.post("/api/tokens")
async def api_token(
    speaker: str = Form(...),
    session: str = Form(...),
    set_name: str = Form(..., alias="set"),
    ipa: str = Form(...),
    word: str = Form(...),
    take: int = Form(...),
    fps: float = Form(30.0),
    width: int = Form(0),
    height: int = Form(0),
    landmarks: str = Form("[]"),
    audio: UploadFile = File(...),
    video: UploadFile | None = File(None),
):
    """Persist one labelled take and return its features immediately."""
    import json

    out_dir = RECORDINGS / session
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"{ASCII.get(ipa, ipa)}_{word}_{take:02d}"

    samples, sr = _read_wav(audio)
    sf.write(str(stem.with_suffix(".wav")), samples, sr)

    video_name = ""
    if video is not None:
        data = await video.read()
        if data:
            # webm is what MediaRecorder gives; kept for human review only, since
            # lip features come from the landmarks the browser already computed.
            (stem.parent / f"{stem.name}.webm").write_bytes(data)
            video_name = f"{stem.name}.webm"

    frames = json.loads(landmarks or "[]")
    (stem.parent / f"{stem.name}.landmarks.json").write_text(
        json.dumps(frames), encoding="utf-8")

    vid_feats = _aggregate_landmarks(frames, width, height)
    peak = float(np.abs(samples).max()) if samples.size else 0.0
    row = {
        "session": session, "speaker": speaker, "set": set_name, "ipa": ipa,
        "word": word, "take": take, "video": video_name,
        "audio": stem.with_suffix(".wav").name,
        "landmarks": f"{stem.name}.landmarks.json",
        "fps": round(fps, 3), "width": width, "height": height,
        "sample_rate": sr,
        "video_start_unix": round(time.time(), 4),
        "audio_start_unix": round(time.time(), 4),
        "duration_s": round(samples.size / sr, 3) if sr else 0.0,
        "frames": len(frames), "audio_peak": round(peak, 4), "source": "web",
    }

    index = out_dir / "tokens.csv"
    exists = index.exists()
    with index.open("a", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(row))
        if not exists:
            wr.writeheader()
        wr.writerow(row)

    feats = dict(vid_feats)
    if peak >= 0.01 and samples.size:
        lo, hi = int(samples.size * MIDDLE[0]), int(samples.size * MIDDLE[1])
        feats.update(formants(samples[lo:hi], sr))
    return {"saved": stem.name, "peak": round(peak, 4),
            "features": {k: (None if isinstance(v, float) and np.isnan(v) else v)
                         for k, v in feats.items()}}


@app.delete("/api/tokens")
def api_delete_token(session: str, name: str):
    """Undo a take: drop its row and its media."""
    out_dir = RECORDINGS / session
    index = out_dir / "tokens.csv"
    if not index.exists():
        raise HTTPException(404, "no such session")
    rows = list(csv.DictReader(index.open(encoding="utf-8")))
    keep = [r for r in rows if Path(r["audio"]).stem != name]
    if len(keep) == len(rows):
        raise HTTPException(404, "no such take")
    with index.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(keep)
    for suffix in (".wav", ".webm", ".landmarks.json"):
        (out_dir / f"{name}{suffix}").unlink(missing_ok=True)
    return {"deleted": name, "remaining": len(keep)}


# --- sessions & features ------------------------------------------------------

@app.get("/api/sessions")
def api_sessions():
    out = []
    for d in sorted(RECORDINGS.glob("*")):
        index = d / "tokens.csv"
        if not index.exists():
            continue
        rows = list(csv.DictReader(index.open(encoding="utf-8")))
        out.append({
            "name": d.name,
            "speakers": sorted({r.get("speaker", "") for r in rows}),
            "tokens": len(rows),
            "vowels": sorted({r.get("ipa", "") for r in rows}),
            "source": sorted({r.get("source", "cli") for r in rows}),
            "extracted": (FEATURES / f"{d.name}.csv").exists(),
        })
    return {"sessions": out[::-1]}


@app.post("/api/extract")
def api_extract(session: str = Form(...), max_formant: float | None = Form(None)):
    """Re-run the authoritative extractor over a session.

    With no ceiling given, the session's speaker decides. That is the safe
    default: the wrong ceiling renumbers formants without raising anything.
    """
    import extract_features as ef

    d = RECORDINGS / session
    if not (d / "tokens.csv").exists():
        raise HTTPException(404, "no such session")
    speaker = session_speaker(d)
    ceiling = max_formant or ceiling_for(speaker)
    df = ef.extract_session(d, ceiling)
    FEATURES.mkdir(parents=True, exist_ok=True)
    out = FEATURES / f"{session}.csv"
    df.to_csv(out, index=False)
    return {"session": session, "tokens": len(df), "csv": out.name,
            "speaker": speaker, "maxFormant": ceiling}


@app.get("/api/classify")
def api_classify():
    """Leave-one-out posteriors over the nine vowels, for the IPA heat map.

    Leave-one-out rather than in-sample: with six takes per vowel a model
    scoring its own training data reports near-perfect confidence regardless
    of whether the features separate anything.
    """
    import csv as _csv
    from classify import leave_one_out

    rows = []
    for path in sorted(FEATURES.glob("*.csv")):
        with path.open(encoding="utf-8") as fh:
            rows.extend(_csv.DictReader(fh))
    if not rows:
        return {"vowels": [], "tokens": [], "accuracy": 0.0,
                "confusion": {}, "n": 0}
    return JSONResponse(leave_one_out(rows))


# --- speaker settings ---------------------------------------------------------

@app.get("/api/speakers")
def api_speakers():
    """Known speakers and their ceilings, plus every speaker seen in a session
    so the UI can offer one that has no setting saved yet."""
    stored = load_speakers()
    seen = set(stored)
    for d in RECORDINGS.iterdir() if RECORDINGS.exists() else []:
        if d.is_dir():
            name = session_speaker(d)
            if name:
                seen.add(name)
    return {"default": DEFAULT_CEILING,
            "range": list(CEILING_RANGE),
            "speakers": {n: {"maxFormant": ceiling_for(n),
                             "saved": n in stored} for n in sorted(seen)}}


@app.post("/api/speakers")
def api_set_speaker(speaker: str = Form(...), max_formant: float = Form(...)):
    try:
        hz = set_ceiling(speaker, max_formant)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err
    return {"speaker": speaker, "maxFormant": hz}


@app.get("/api/features")
def api_features():
    """Every extracted feature row, as records, for the Separation tab."""
    import pandas as pd

    csvs = sorted(FEATURES.glob("*.csv"))
    if not csvs:
        return {"rows": [], "files": []}
    df = pd.concat([pd.read_csv(c) for c in csvs], ignore_index=True)

    # NaN has to become null per-value: on a float column `where(..., None)`
    # coerces None straight back to NaN, which json.dumps then rejects.
    def clean(v):
        if v is None:
            return None
        if isinstance(v, (float, np.floating)):
            f = float(v)
            return None if (np.isnan(f) or np.isinf(f)) else f
        if isinstance(v, (int, np.integer)):
            return int(v)
        if isinstance(v, (bool, np.bool_)):
            return bool(v)
        return None if pd.isna(v) else str(v)

    rows = [{k: clean(v) for k, v in rec.items()} for rec in df.to_dict("records")]

    # Judged here rather than in the browser so there is one definition of
    # "suspect token", and judged at read time rather than baked into the CSV
    # so the thresholds can move without re-extracting every session.
    for row, verdict in zip(rows, assess(rows)):
        row.update(verdict)

    return JSONResponse({"files": [c.name for c in csvs], "rows": rows})


# --- static frontend ----------------------------------------------------------

@app.get("/api/health")
def health():
    return {"ok": True, "modelReady": MODEL_PATH.exists(),
            "frontendBuilt": (DIST / "index.html").exists()}


if DIST.exists():
    app.mount("/", StaticFiles(directory=str(DIST), html=True), name="web")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8420)
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args()

    if not MODEL_PATH.exists():
        print(f"!! model missing: {MODEL_PATH}")
        print("   run: python research/scripts/fetch_models.py")
    if not (DIST / "index.html").exists():
        print(f"!! frontend not built: {DIST}")
        print("   run: cd web && npm install && npm run build")
        return 1

    url = f"http://127.0.0.1:{args.port}"
    print(f"research console -> {url}")
    if not args.no_open:
        webbrowser.open(url)

    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
