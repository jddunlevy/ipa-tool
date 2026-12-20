"""Smoke test: webcam + Face Landmarker live, then 3 s of mic -> F1/F2.

Run this first after installing. If both halves pass, every other script in
research/ has what it needs.

    python research/scripts/check_setup.py              # both checks
    python research/scripts/check_setup.py --video-only
    python research/scripts/check_setup.py --audio-only

Press q or Esc to leave the video window.
"""

from __future__ import annotations

import argparse
import sys
import time

import cv2
import mediapipe as mp
import numpy as np
import sounddevice as sd
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python import vision

from lips import (BLENDSHAPES_OF_INTEREST, LIPS_INNER, LIPS_OUTER, MODEL_PATH,
                  blendshape_dict, formants, lip_metrics)

SAMPLE_RATE = 16_000   # plenty for formants below ~5.5 kHz, and cheap to store
AUDIO_SECONDS = 3.0


def _make_landmarker() -> vision.FaceLandmarker:
    if not MODEL_PATH.exists():
        sys.exit(f"missing {MODEL_PATH}\n  -> python research/scripts/fetch_models.py")
    opts = vision.FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL_PATH)),
        running_mode=vision.RunningMode.VIDEO,   # VIDEO: lets us pass frame timestamps
        num_faces=1,
        output_face_blendshapes=True,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def check_video(camera: int = 0, max_frames: int | None = None,
                show: bool = True) -> bool:
    """max_frames/show let this run unattended (smoke tests, no display)."""
    cap = cv2.VideoCapture(camera, cv2.CAP_DSHOW)   # DSHOW: fastest open on Windows
    if not cap.isOpened():
        print(f"[FAIL] camera {camera} would not open")
        return False

    print("[ .. ] webcam open" + ("" if max_frames else " - press q or Esc to finish"))
    frames = frames_with_face = 0
    with _make_landmarker() as lm:
        t_start = time.perf_counter()
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frames += 1
            frame = cv2.flip(frame, 1)            # mirror: easier to self-monitor
            h, w = frame.shape[:2]

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = lm.detect_for_video(
                mp_img, int((time.perf_counter() - t_start) * 1000))

            if result.face_landmarks:
                frames_with_face += 1
                pts = result.face_landmarks[0]
                for idxs, colour in ((LIPS_OUTER, (0, 255, 0)),
                                     (LIPS_INNER, (0, 180, 255))):
                    for i in idxs:
                        cv2.circle(frame, (int(pts[i].x * w), int(pts[i].y * h)),
                                   2, colour, -1)

                m = lip_metrics(pts, w, h)
                rows = [f"w/h ratio   {m['lip_wh_ratio']:5.2f}",
                        f"width_norm  {m['lip_width_norm']:5.2f}",
                        f"aperture    {m['lip_aperture_norm']:5.2f}"]
                if result.face_blendshapes:
                    bs = blendshape_dict(result.face_blendshapes[0])
                    rows += [f"{n:<11s} {bs.get(n, float('nan')):5.2f}"
                             for n in BLENDSHAPES_OF_INTEREST]
                _draw_panel(frame, rows)
            else:
                _draw_panel(frame, ["no face detected"])

            if show:
                cv2.imshow("ipa-coach check  [q/Esc to quit]", frame)
                if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                    break
            if max_frames and frames >= max_frames:
                break

    cap.release()
    cv2.destroyAllWindows()
    hit = frames_with_face / frames if frames else 0.0
    print(f"[{'PASS' if frames_with_face else 'FAIL'}] video: {frames} frames, "
          f"face in {frames_with_face} ({hit:.0%})")
    return frames_with_face > 0


def _draw_panel(frame, rows: list[str]) -> None:
    """Translucent readout, top-left. Bars make live blendshapes legible."""
    pad, lh = 10, 22
    box_h = pad * 2 + lh * len(rows)
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (300, box_h), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.45, frame, 0.55, 0, frame)
    for i, text in enumerate(rows):
        cv2.putText(frame, text, (pad, pad + lh * (i + 1) - 6),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)


def check_audio(seconds: float = AUDIO_SECONDS) -> bool:
    try:
        dev = sd.query_devices(kind="input")
    except Exception as exc:
        print(f"[FAIL] no input device: {exc}")
        return False
    print(f"[ .. ] mic: {dev['name']}")
    print(f"[ .. ] hold a steady vowel for {seconds:.0f}s, starting now...")

    audio = sd.rec(int(seconds * SAMPLE_RATE), samplerate=SAMPLE_RATE,
                   channels=1, dtype="float32")
    sd.wait()
    audio = audio[:, 0]

    peak = float(np.abs(audio).max())
    rms = float(np.sqrt(np.mean(audio ** 2)))
    print(f"[ .. ] peak {peak:.3f}  rms {rms:.4f}")
    if peak < 0.01:
        print("[FAIL] audio is essentially silent - check the input device/gain")
        return False

    f = formants(audio, SAMPLE_RATE)
    print(f"[ .. ] F1 {f['F1']:7.1f} Hz   F2 {f['F2']:7.1f} Hz   F3 {f['F3']:7.1f} Hz")
    if np.isnan(f["F1"]) or np.isnan(f["F2"]):
        print("[FAIL] parselmouth found no formants - was the vowel voiced?")
        return False
    print("[PASS] audio: formants extracted")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--video-only", action="store_true")
    ap.add_argument("--audio-only", action="store_true")
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--seconds", type=float, default=AUDIO_SECONDS)
    ap.add_argument("--frames", type=int, default=None,
                    help="stop the video check after N frames (unattended run)")
    ap.add_argument("--no-show", action="store_true",
                    help="skip the preview window (headless smoke test)")
    args = ap.parse_args()

    results = {}
    if not args.audio_only:
        results["video"] = check_video(args.camera, args.frames, not args.no_show)
    if not args.video_only:
        results["audio"] = check_audio(args.seconds)

    print("\n" + "  ".join(f"{k}={'PASS' if v else 'FAIL'}" for k, v in results.items()))
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
