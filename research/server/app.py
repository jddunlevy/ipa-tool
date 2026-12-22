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
import json
import sys
import time
import webbrowser
from pathlib import Path

import struct

import numpy as np
import soundfile as sf
from fastapi import (FastAPI, File, Form, HTTPException, Query, UploadFile,
                     WebSocket, WebSocketDisconnect)
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent.parent          # research/
sys.path.insert(0, str(ROOT / "scripts"))

from lips import (BLENDSHAPES_OF_INTEREST, MODEL_PATH,  # noqa: E402
                  REQUIRED_INDICES, SparseLandmarks, formants, lip_metrics)
from quality import assess  # noqa: E402
from record_minimal_pairs import ASCII, SETS  # noqa: E402
from speakers import (CEILING_RANGE, DEFAULT_CEILING,  # noqa: E402
                      calibration_for, ceiling_for, load as load_speakers,
                      session_speaker, set_calibration, set_ceiling)
from targets import (CORNER_VOWELS, corners_of,  # noqa: E402
                     pick_reference, targets_for)
from tune import HOP_S, WINDOW_S, TuneSession  # noqa: E402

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


@app.get("/api/calibration")
def api_calibration(speaker: str):
    """Has this speaker calibrated, and where do their targets sit?

    Answers in one call because the instrument cannot open without it: the
    stored corners, the published row they pick, and the nine targets already
    normalised - everything the chart needs to draw before a single tick
    arrives.
    """
    measured = calibration_for(speaker)
    if not measured:
        return {"speaker": speaker, "calibrated": False,
                "vowels": list(CORNER_VOWELS),
                "maxFormant": ceiling_for(speaker)}
    box = corners_of(measured)
    row = pick_reference(box)
    return {
        "speaker": speaker,
        "calibrated": True,
        "row": row,
        "maxFormant": ceiling_for(speaker),
        "measured": {v: [f1, f2] for v, (f1, f2) in measured.items()},
        "corners": {"f1Lo": box.f1_lo, "f1Hi": box.f1_hi,
                    "f2Lo": box.f2_lo, "f2Hi": box.f2_hi},
        "targets": {v: {"height": round(h, 4), "frontness": round(fr, 4)}
                    for v, (h, fr) in targets_for(row).items()},
    }


@app.post("/api/calibration")
def api_set_calibration(speaker: str = Form(...), measured: str = Form(...)):
    """Store the three corner measurements the calibration screen collected.

    The browser measures each corner through /api/formants - the same Praat
    path as everything else - and posts the three (F1, F2) pairs here. No
    second measurement endpoint, so there is no second definition of what a
    calibration vowel's formants are.
    """
    try:
        pairs = {str(k): (float(v[0]), float(v[1]))
                 for k, v in json.loads(measured).items()}
    except (json.JSONDecodeError, AttributeError, TypeError, ValueError,
            KeyError, IndexError) as err:
        raise HTTPException(
            400, f"measured must be JSON of {{vowel: [F1, F2]}}: {err}") from err

    # set_calibration owns every rule about what a usable vowel space is -
    # all three corners, positive formants, a box normalise() will accept -
    # so its ValueErrors become the 400s rather than being re-checked here.
    try:
        stored = set_calibration(speaker, pairs)
    except ValueError as err:
        raise HTTPException(400, str(err)) from err

    box = corners_of({v: (pair[0], pair[1]) for v, pair in stored.items()})
    return {"speaker": speaker, "stored": stored,
            "row": pick_reference(box),
            "maxFormant": ceiling_for(speaker)}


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


# --- the live tuner channel ---------------------------------------------------

# Audio arrives as binary because JSON cannot afford it: a 400 ms window at
# 48 kHz is 19200 floats, roughly 230 KB of JSON per tick against 77 KB of
# float32, eight times a second, for no gain. The 4-byte header is the
# client's monotonic timestamp in milliseconds - uint32 gives a 49-day
# session, and 4 bytes keeps the float32 array that follows 4-byte aligned so
# the browser can build it with `new Float32Array(buf, 4)`.
AUDIO_HEADER = "<I"
SAMPLE_RATE_RANGE = (8_000, 96_000)


@app.websocket("/ws/tune")
async def ws_tune(sock: WebSocket, speaker: str = Query(...)):
    """The live channel: lip frames and audio windows in, placements out.

    Protocol, all timestamps milliseconds on one monotonic clock per
    connection that must never restart:

      client -> server, text    {"type": "hello", "sampleRate": 48000}
      server -> client, text    {"type": "ready", "row": ..., "targets": {...},
                                 "windowS": 0.4, "hopS": 0.125,
                                 "requiredIndices": [...]}
      client -> server, text    {"type": "face", "t": ms, "w": px, "h": px,
                                 "points": {"61": [x, y], ...},
                                 "blendshapes": {"mouthPucker": 0.4, ...}}
      client -> server, binary  <uint32 t_ms><float32 PCM ...>
      server -> client, text    {"type": "tick", ...}   per audio frame

    Ticks are sent on audio frames only. Face frames arrive at ~15 Hz against
    audio's ~8 Hz, and the chart cannot update faster than the acoustic
    estimate anyway, so the lip trail is folded into the next tick instead of
    doubling the message rate.

    A reconnect gets a fresh session and therefore a fresh clock baseline,
    which is correct: the browser keeps its FaceLandmarker and its clock
    across a dropped socket, so a continuing timestamp is accepted while a
    client that restarted its clock is rejected - exactly the right way round.

    Declared above the StaticFiles mount at the bottom of this file: routes
    match in declaration order, so a route added below the catch-all mount
    never sees a request.
    """
    await sock.accept()

    measured = calibration_for(speaker)
    if not measured:
        # The instrument refuses to open rather than placing targets in a box
        # it does not have. 1008 is "policy violation", the closest standard
        # code to "you skipped a required step".
        await sock.send_json({"type": "error", "code": "not-calibrated",
                              "message": f"{speaker} has not calibrated"})
        await sock.close(code=1008)
        return

    session: TuneSession | None = None
    try:
        while True:
            msg = await sock.receive()
            if msg["type"] == "websocket.disconnect":
                break

            if (payload := msg.get("bytes")) is not None:
                if session is None:
                    await sock.send_json({"type": "error", "code": "no-hello",
                                          "message": "send hello before audio"})
                    continue
                head = struct.calcsize(AUDIO_HEADER)
                if len(payload) <= head:
                    await sock.send_json({"type": "error", "code": "short-frame"})
                    continue
                (t_ms,) = struct.unpack_from(AUDIO_HEADER, payload)
                samples = np.frombuffer(payload, dtype="<f4", offset=head)
                tick = session.push_audio(samples, int(t_ms))
                if tick is None:
                    # Surfaced rather than dropped: a client whose clock
                    # restarts between utterances is the bug this guards, and
                    # a silent drop would look like a dead socket.
                    await sock.send_json({"type": "stale", "t": int(t_ms),
                                          "lastT": session.last_audio_ms})
                else:
                    await sock.send_json(tick)
                continue

            text = msg.get("text")
            if text is None:
                continue
            try:
                frame = json.loads(text)
            except json.JSONDecodeError:
                await sock.send_json({"type": "error", "code": "bad-json"})
                continue

            kind = frame.get("type")
            if kind == "hello":
                sr = int(frame.get("sampleRate") or 0)
                lo, hi = SAMPLE_RATE_RANGE
                if not (lo <= sr <= hi):
                    await sock.send_json({
                        "type": "error", "code": "bad-sample-rate",
                        "message": f"sampleRate must be {lo}-{hi}, got {sr}"})
                    continue
                # The browser's AudioContext rate is whatever the device gives,
                # usually 48 kHz; Praat takes any rate and the plausibility
                # ranges are rate-independent, so accept it rather than making
                # the client resample.
                session = TuneSession(speaker, measured, ceiling_for(speaker), sr)
                await sock.send_json({
                    "type": "ready", "speaker": speaker, "row": session.row,
                    "sampleRate": sr, "maxFormant": session.max_formant,
                    "windowS": WINDOW_S, "hopS": HOP_S,
                    "requiredIndices": REQUIRED_INDICES,
                    "targets": {v: {"height": round(h, 4),
                                    "frontness": round(fr, 4)}
                                for v, (h, fr) in session.targets.items()},
                })
            elif kind == "face":
                if session is None:
                    await sock.send_json({"type": "error", "code": "no-hello"})
                    continue
                try:
                    pts = {int(k): (float(v[0]), float(v[1]))
                           for k, v in (frame.get("points") or {}).items()}
                except (TypeError, ValueError, IndexError):
                    await sock.send_json({"type": "error", "code": "bad-points"})
                    continue
                session.push_face(int(frame.get("t", 0)),
                                  int(frame.get("w") or 0),
                                  int(frame.get("h") or 0), pts,
                                  frame.get("blendshapes") or {})
            elif kind == "ping":
                await sock.send_json({"type": "pong"})
            else:
                await sock.send_json({"type": "error", "code": "unknown-type",
                                      "message": str(kind)})
    except WebSocketDisconnect:
        pass


# --- static frontend ----------------------------------------------------------

@app.get("/learn")
def learn_page():
    """The learner instrument's shell.

    A plain route rather than relying on the static mount: the built file is
    dist/learn.html, so the mount alone would only answer /learn.html and a
    learner's bookmark would 404 on the tidier path.
    """
    page = DIST / "learn.html"
    if not page.exists():
        raise HTTPException(503, "frontend not built - run: cd web && npm run build")
    return FileResponse(page, media_type="text/html")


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
