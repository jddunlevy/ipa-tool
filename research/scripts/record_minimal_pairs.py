"""Record labelled video+audio tokens for the French vowel minimal sets.

Shows a prompt word, counts in, records video and audio concurrently, writes
<recordings>/<session>/<vowel>_<word>_<take>.{mp4,wav} plus a tokens.csv index.

    python research/scripts/record_minimal_pairs.py --speaker jaxon
    python research/scripts/record_minimal_pairs.py --speaker jaxon --sets high
    python research/scripts/record_minimal_pairs.py --speaker ref --takes 3

SPACE = start the take, r = redo the last one, s = skip, q = quit.

Audio and video run on separate clocks (PortAudio vs. the webcam), so each take
records the wall-clock start of both streams into tokens.csv. That is enough to
align them offline; it is not frame-accurate sync, which milestone 1 does not
need because we analyse a steady-state nucleus, not a transition.
"""

from __future__ import annotations

import argparse
import csv
import queue
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np
import sounddevice as sd
import soundfile as sf
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

from lips import LIPS_INNER, LIPS_OUTER, MODEL_PATH, measure_fps

RECORDINGS = Path(__file__).resolve().parent.parent / "recordings"
SAMPLE_RATE = 16_000
TAKE_SECONDS = 1.6          # long enough for a steady nucleus, short to label
COUNTDOWN = 1.0

# The three minimal sets. Carrier words put the vowel in a stressed open
# syllable after /s/, so the onset colours the formants as little as possible.
# Hints target the contrast English speakers lack: front rounded /y oe/.
SETS: dict[str, list[tuple[str, str, str]]] = {
    "high": [
        ("i", "si", "like 'see'"),
        ("y", "su", "say 'si', then round the lips - tongue stays forward"),
        ("u", "sou", "like 'Sue', tongue pulled back"),
    ],
    "mid-closed": [
        ("e", "ses", "like 'say' without the glide"),
        ("ø", "ceux", "say 'ses', then round - tongue stays forward"),
        ("o", "sot", "like 'so' without the glide"),
    ],
    "mid-open": [
        ("ɛ", "sait", "like 'set'"),
        ("œ", "soeur", "say 'sait', then round"),
        ("ɔ", "sort", "like British 'sort'"),
    ],
}

# Filenames stay ASCII so they survive any filesystem; ipa column keeps the truth.
ASCII = {"i": "i", "y": "y", "u": "u", "e": "e", "ø": "oe-closed",
         "o": "o", "ɛ": "eps", "œ": "oe-open", "ɔ": "open-o"}


class AudioRecorder:
    """Captures mic audio on PortAudio's thread into a queue of blocks."""

    def __init__(self, sr: int = SAMPLE_RATE):
        self.sr = sr
        self._q: queue.Queue[np.ndarray] = queue.Queue()
        self._stream: sd.InputStream | None = None
        self.started_at: float | None = None

    def _cb(self, indata, frames, time_info, status):
        if status:
            print(f"  [audio] {status}", file=sys.stderr)
        self._q.put(indata.copy())

    def start(self) -> None:
        while not self._q.empty():
            self._q.get()
        self._stream = sd.InputStream(samplerate=self.sr, channels=1,
                                      dtype="float32", callback=self._cb)
        self._stream.start()
        self.started_at = time.time()

    def stop(self) -> np.ndarray:
        if self._stream is None:
            return np.zeros(0, "float32")
        self._stream.stop()
        self._stream.close()
        self._stream = None
        blocks = []
        while not self._q.empty():
            blocks.append(self._q.get())
        return np.concatenate(blocks)[:, 0] if blocks else np.zeros(0, "float32")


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


def _overlay(frame, lines) -> None:
    """Centred text band along the bottom. lines = [(text, scale, bgr), ...]."""
    h, w = frame.shape[:2]
    band = frame.copy()
    cv2.rectangle(band, (0, h - 150), (w, h), (0, 0, 0), -1)
    cv2.addWeighted(band, 0.55, frame, 0.45, 0, frame)
    y = h - 150 + 40
    for text, scale, colour in lines:
        (tw, _), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        cv2.putText(frame, text, ((w - tw) // 2, y), cv2.FONT_HERSHEY_SIMPLEX,
                    scale, colour, 2, cv2.LINE_AA)
        y += int(30 * scale + 18)


def _draw_lips(frame, landmarks, w: int, h: int) -> None:
    for idxs, colour in ((LIPS_OUTER, (0, 255, 0)), (LIPS_INNER, (0, 180, 255))):
        for k in idxs:
            cv2.circle(frame, (int(landmarks[k].x * w), int(landmarks[k].y * h)),
                       2, colour, -1)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--speaker", required=True, help="label for this speaker")
    ap.add_argument("--sets", nargs="*", default=list(SETS), choices=list(SETS))
    ap.add_argument("--takes", type=int, default=2, help="repetitions per vowel")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=TAKE_SECONDS)
    args = ap.parse_args()

    session = f"{datetime.now():%Y%m%d-%H%M%S}_{args.speaker}"
    out_dir = RECORDINGS / session
    out_dir.mkdir(parents=True, exist_ok=True)

    # Takes of the same vowel sit consecutively, so the speaker can feel the
    # contrast within a set rather than re-finding it each repetition.
    plan = [(s, *item) for s in args.sets for item in SETS[s]
            for _ in range(args.takes)]
    counters: dict[str, int] = {ipa: 0 for _, ipa, _, _ in plan}

    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        sys.exit(f"camera {args.camera} would not open")
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    fps = measure_fps(cap)
    # Read the real frame size back: a camera may refuse the requested mode, and
    # a VideoWriter whose size disagrees with the frames writes an empty file.
    ok, probe = cap.read()
    if not ok:
        sys.exit("camera opened but returned no frames")
    h, w = probe.shape[:2]
    print(f"camera {w}x{h} @ {fps:.1f}fps   mic {sd.query_devices(kind='input')['name']}")
    print(f"writing to {out_dir}\n")

    rows: list[dict] = []
    mic = AudioRecorder()
    lm = _landmarker()
    t_origin = time.perf_counter()
    i = 0

    try:
        while i < len(plan):
            set_name, ipa, word, hint = plan[i]
            state, t_state = "ready", time.time()
            writer = None
            frames_written = 0
            audio_start = video_start = None

            while True:
                ok, frame = cap.read()
                if not ok:
                    print("camera read failed")
                    return 1
                frame = cv2.flip(frame, 1)          # mirror: easier to self-monitor
                clean = frame.copy()                # saved without the overlay

                res = lm.detect_for_video(
                    mp.Image(image_format=mp.ImageFormat.SRGB,
                             data=cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)),
                    int((time.perf_counter() - t_origin) * 1000))
                if res.face_landmarks:
                    _draw_lips(frame, res.face_landmarks[0], w, h)

                elapsed = time.time() - t_state

                if state == "ready":
                    _overlay(frame, [
                        (word, 1.6, (255, 255, 255)),
                        (f"/{ipa}/   {set_name}   take {counters[ipa] + 1}/{args.takes}"
                         f"   [{i + 1}/{len(plan)}]", 0.7, (180, 220, 255)),
                        (hint, 0.55, (150, 200, 150)),
                        ("SPACE record    s skip    q quit", 0.5, (160, 160, 160)),
                    ])
                elif state == "count":
                    left = COUNTDOWN - elapsed
                    _overlay(frame, [(word, 1.6, (255, 255, 255)),
                                     (f"{max(left, 0):.1f}", 1.2, (0, 220, 255))])
                    if left <= 0:
                        stem = out_dir / f"{ASCII[ipa]}_{word}_{counters[ipa] + 1:02d}"
                        writer = cv2.VideoWriter(
                            str(stem.with_suffix(".mp4")),
                            cv2.VideoWriter_fourcc(*"mp4v"), fps, (w, h))
                        mic.start()
                        audio_start, video_start = mic.started_at, time.time()
                        state, t_state = "rec", time.time()
                elif state == "rec":
                    writer.write(clean)
                    frames_written += 1
                    _overlay(frame, [(word, 1.6, (255, 255, 255)),
                                     (f"REC {elapsed:.1f} / {args.seconds:.1f}s",
                                      0.9, (60, 60, 255))])
                    cv2.circle(frame, (w - 45, 45), 15, (60, 60, 255), -1)
                    if elapsed >= args.seconds:
                        audio = mic.stop()
                        writer.release()
                        writer = None
                        counters[ipa] += 1
                        stem = out_dir / f"{ASCII[ipa]}_{word}_{counters[ipa]:02d}"
                        sf.write(str(stem.with_suffix(".wav")), audio, SAMPLE_RATE)
                        peak = float(np.abs(audio).max()) if audio.size else 0.0
                        rows.append({
                            "session": session, "speaker": args.speaker,
                            "set": set_name, "ipa": ipa, "word": word,
                            "take": counters[ipa],
                            "video": stem.with_suffix(".mp4").name,
                            "audio": stem.with_suffix(".wav").name,
                            "fps": round(fps, 3), "width": w, "height": h,
                            "sample_rate": SAMPLE_RATE,
                            "video_start_unix": round(video_start, 4),
                            "audio_start_unix": round(audio_start, 4),
                            "duration_s": round(elapsed, 3),
                            "frames": frames_written,
                            "audio_peak": round(peak, 4),
                        })
                        flag = "   <-- SILENT?" if peak < 0.01 else ""
                        print(f"  [{len(rows):3d}] /{ipa}/ {word} take {counters[ipa]}"
                              f"   {frames_written} frames   peak {peak:.3f}{flag}")
                        state, t_state = "done", time.time()
                elif state == "done":
                    _overlay(frame, [("saved", 1.1, (120, 230, 0)),
                                     ("SPACE next    r redo    q quit",
                                      0.55, (160, 160, 160))])

                cv2.imshow("ipa-coach recorder", frame)
                key = cv2.waitKey(1) & 0xFF

                if key == ord("q"):
                    if writer is not None:
                        writer.release()
                    return _finish(out_dir, rows)
                if state == "ready" and key == ord(" "):
                    state, t_state = "count", time.time()
                elif state == "ready" and key == ord("s"):
                    print(f"  [---] skipped /{ipa}/ {word}")
                    i += 1
                    break
                elif state == "done" and key == ord(" "):
                    i += 1
                    break
                elif state == "done" and key == ord("r"):
                    last = rows.pop()
                    for f in (out_dir / last["video"], out_dir / last["audio"]):
                        f.unlink(missing_ok=True)
                    counters[ipa] -= 1
                    print(f"  [---] redoing /{ipa}/ {word}")
                    state, t_state = "ready", time.time()
    finally:
        cap.release()
        cv2.destroyAllWindows()
        lm.close()

    return _finish(out_dir, rows)


def _finish(out_dir: Path, rows: list[dict]) -> int:
    if not rows:
        print("no takes recorded")
        return 1
    index = out_dir / "tokens.csv"
    with index.open("w", newline="", encoding="utf-8") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)
    print(f"\n{len(rows)} tokens -> {index}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
