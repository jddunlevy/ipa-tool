"""Download the MediaPipe Face Landmarker bundle into research/models/.

Kept separate from the scripts that use it so the ~3 MB download happens once,
explicitly, and never on a hot path. Models are git-ignored.
"""

import sys
import urllib.request
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent.parent / "models"

# float16 variant: half the size, no measurable accuracy loss for landmarks.
# This is the only bundle that ships the 52 blendshape outputs we need.
MODELS = {
    "face_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
        "face_landmarker/float16/1/face_landmarker.task"
    ),
}


def main() -> int:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for name, url in MODELS.items():
        dest = MODELS_DIR / name
        if dest.exists():
            print(f"[skip] {name} already present ({dest.stat().st_size / 1e6:.1f} MB)")
            continue
        print(f"[get ] {name} <- {url}")
        urllib.request.urlretrieve(url, dest)
        print(f"[ok  ] {dest} ({dest.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
