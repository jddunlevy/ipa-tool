"""Drive the console's tuner endpoints without a browser.

starlette's TestClient runs the app in-process, so this needs no server, no
port and - verified in this venv - no httpx. It is the same trick the existing
API path was validated with, which is what makes "exercisable without a
browser" true rather than aspirational.

speakers.SPEAKERS_PATH is redirected to a temp file BEFORE app is imported.
research/speakers.json holds two real speakers and is committed; a test that
writes to it would corrupt research data to check a web route.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent          # research/
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "server"))

import speakers  # noqa: E402

REAL_SPEAKERS = speakers.SPEAKERS_PATH
_TMP = Path(tempfile.mkdtemp(prefix="ipa-tune-test-"))
speakers.SPEAKERS_PATH = _TMP / "speakers.json"

import app as console  # noqa: E402  - after the redirect, so nothing touches the real file
from starlette.testclient import TestClient  # noqa: E402

from lips import formants  # noqa: E402
from targets import CORNER_VOWELS, REFERENCE  # noqa: E402
from test_formants import SR, synth  # noqa: E402

SPEAKER = "test-tuner"
CEILING = 5000.0
FILLERS = (2600.0, 3500.0, 4500.0)


def measured_corners() -> dict[str, list[float]]:
    """Measure the male row's corners the way a real calibration would."""
    out = {}
    for v in CORNER_VOWELS:
        f1, f2 = REFERENCE["male"][v]
        got = formants(synth((f1, f2) + FILLERS), SR, CEILING)
        out[v] = [got["F1"], got["F2"]]
    return out


def check_rest(client: TestClient) -> bool:
    ok = True

    r = client.get("/api/calibration", params={"speaker": SPEAKER})
    good = r.status_code == 200 and r.json()["calibrated"] is False
    ok &= good
    print(f"  {'uncalibrated speaker reports false':48s} {'OK' if good else r.text}")

    # Every way a calibration can be refused, since set_calibration's three
    # error paths are the only thing standing between a partial calibration
    # and quietly wrong targets for the life of the speaker.
    bad_cases = [
        ("not JSON", "{nope"),
        ("missing a corner", json.dumps({"i": [300, 2050], "a": [650, 1300]})),
        ("non-positive formant",
         json.dumps({"i": [300, 2050], "a": [650, 1300], "u": [0, 850]})),
        ("degenerate box, /i/ F2 below /u/'s",
         json.dumps({"i": [300, 800], "a": [650, 1300], "u": [350, 850]})),
        # What a test tone, or the same vowel said three times, actually
        # measures as. The box is non-inverted and so divides, but a 1 Hz F1
        # span sends an ordinary vowel to a normalised height of -122.
        ("near-degenerate box, three corners 1 Hz apart",
         json.dumps({"i": [525.5, 1887.3], "a": [522.5, 1881.5],
                     "u": [522.4, 1881.1]})),
    ]
    for name, payload in bad_cases:
        r = client.post("/api/calibration",
                        data={"speaker": SPEAKER, "measured": payload})
        good = r.status_code == 400
        ok &= good
        print(f"  {'refuses: ' + name:48s} "
              f"{'OK' if good else f'got {r.status_code} {r.text}'}")

    r = client.post("/api/calibration",
                    data={"speaker": SPEAKER,
                          "measured": json.dumps(measured_corners())})
    good = r.status_code == 200 and r.json()["row"] == "male"
    ok &= good
    print(f"  {'stores a measured calibration':48s} "
          f"{'OK' if good else r.text}")

    r = client.get("/api/calibration", params={"speaker": SPEAKER})
    body = r.json()
    good = (r.status_code == 200 and body["calibrated"] is True
            and body["row"] == "male" and len(body["targets"]) == 10
            and body["targets"]["i"]["frontness"] > body["targets"]["u"]["frontness"])
    ok &= good
    print(f"  {'reports calibrated, 10 oriented targets':48s} "
          f"{'OK' if good else r.text}")
    return ok


def pcm(samples, t_ms: int) -> bytes:
    """One binary audio frame: uint32 milliseconds, then float32 PCM."""
    import struct

    import numpy as np
    return struct.pack("<I", t_ms) + np.asarray(samples, dtype="<f4").tobytes()


def face_frame(t_ms: int) -> dict:
    """A landmark frame carrying every required index."""
    from lips import (CORNER_L, CORNER_R, EYE_L, EYE_R, INNER_BOT, INNER_TOP,
                      OUTER_BOT, OUTER_TOP, REQUIRED_INDICES)
    pts = {i: (0.50, 0.50) for i in REQUIRED_INDICES}
    pts[EYE_L], pts[EYE_R] = (0.40, 0.35), (0.60, 0.35)
    pts[CORNER_L], pts[CORNER_R] = (0.46, 0.60), (0.54, 0.60)
    pts[OUTER_TOP], pts[OUTER_BOT] = (0.50, 0.565), (0.50, 0.635)
    pts[INNER_TOP], pts[INNER_BOT] = (0.50, 0.585), (0.50, 0.615)
    return {"type": "face", "t": t_ms, "w": 640, "h": 480,
            "points": {str(k): [x, y] for k, (x, y) in pts.items()},
            "blendshapes": {"mouthPucker": 0.40, "mouthFunnel": 0.30,
                            "jawOpen": 0.10}}


def check_socket(client: TestClient) -> bool:
    import numpy as np
    ok = True

    # The close is asserted as well as the error: a server that said
    # "not-calibrated" and then left the socket open would still be letting an
    # uncalibrated learner stream into an instrument that cannot place them.
    #
    # If this ever HANGS rather than failing, the gate itself has been removed:
    # with no gate the server sends nothing until the client speaks, and this
    # receive waits forever. A hang here means look at ws_tune, not at this.
    with client.websocket_connect("/ws/tune?speaker=nobody-here") as sock:
        first = sock.receive_json()
        closed = sock.receive()
        good = (first["type"] == "error" and first["code"] == "not-calibrated"
                and closed["type"] == "websocket.close" and closed["code"] == 1008)
        ok &= good
        print(f"  {'refuses an uncalibrated speaker, then closes':48s} "
              f"{'OK' if good else (first, closed)}")

    f1, f2 = REFERENCE["male"]["i"]
    held = synth((f1, f2) + FILLERS, dur=0.4)
    silence = np.zeros(int(0.4 * SR))

    with client.websocket_connect(f"/ws/tune?speaker={SPEAKER}") as sock:
        sock.send_json({"type": "hello", "sampleRate": SR})
        ready = sock.receive_json()
        good = (ready["type"] == "ready" and ready["row"] == "male"
                and len(ready["targets"]) == 10 and ready["windowS"] == 0.4)
        ok &= good
        print(f"  {'ready carries the row and ten targets':48s} "
              f"{'OK' if good else ready}")

        ticks = []
        for k in range(8):
            t = k * 125
            sock.send_json(face_frame(t))
            sock.send_bytes(pcm(held, t))
            ticks.append(sock.receive_json())

        last = ticks[-1]
        for name, good in [
            ("every audio frame answered with a tick",
             all(t["type"] == "tick" for t in ticks)),
            ("voiced", last["voiced"] is True),
            ("named /i/", last["nearest"]["vowel"] == "i"),
            ("placed front and close",
             last["position"]["frontness"] > 0.8
             and last["position"]["height"] < 0.2),
            ("trail filled to 8", last["spread"]["n"] == 8),
            ("lip metrics folded in", last["lip"]["metrics"] is not None),
            ("rounding present", last["lip"]["rounding"] is not None),
            ("raw window position present",
             last["raw"] is not None
             and set(last["raw"]) == {"height", "frontness"}),
            # The aura is a median over the trail, so on a held vowel the raw
            # window sits near it without being identical. Checking both exist
            # and agree to 0.2 catches a field wired to the wrong source.
            ("raw agrees with the aura on a held vowel",
             abs(last["raw"]["frontness"] - last["position"]["frontness"]) < 0.2),
        ]:
            ok &= bool(good)
            print(f"  {name:48s} {'OK' if good else '<-- WRONG'}")

        # Silence must fade the aura rather than move it: the trail still
        # holds the vowel for a second, so the centre persists and only the
        # fresh estimate goes unvoiced.
        sock.send_bytes(pcm(silence, 1000))
        quiet = sock.receive_json()
        good = quiet["voiced"] is False and "silent" in quiet["flags"]
        ok &= good
        print(f"  {'silence reports unvoiced and flagged':48s} "
              f"{'OK' if good else quiet}")

        # A rejected window must not offer a position to plot. Estimate.height
        # is None whenever the estimate was discarded, so the browser cannot
        # draw a measurement the analysis refused to assert.
        good = quiet["raw"] is None
        ok &= good
        print(f"  {'silence asserts no raw position':48s} "
              f"{'OK' if good else quiet}")

        # Eight hops of silence clears the trail entirely.
        for k in range(1, 9):
            sock.send_bytes(pcm(silence, 1000 + k * 125))
            faded = sock.receive_json()
        good = faded["position"] is None and faded["spread"]["n"] == 0
        ok &= good
        print(f"  {'trail empties, no position asserted':48s} "
              f"{'OK' if good else faded}")

        sock.send_bytes(pcm(held, 100))
        stale = sock.receive_json()
        good = stale["type"] == "stale"
        ok &= good
        print(f"  {'a rewound clock is reported, not dropped':48s} "
              f"{'OK' if good else stale}")

        sock.send_json({"type": "ping"})
        good = sock.receive_json()["type"] == "pong"
        ok &= good
        print(f"  {'ping/pong':48s} {'OK' if good else '<-- WRONG'}")

    with client.websocket_connect(f"/ws/tune?speaker={SPEAKER}") as sock:
        sock.send_json({"type": "hello", "sampleRate": 3})
        err = sock.receive_json()
        good = err["type"] == "error" and err["code"] == "bad-sample-rate"
        ok &= good
        print(f"  {'refuses an impossible sample rate':48s} "
              f"{'OK' if good else err}")

        sock.send_bytes(pcm(held, 0))
        err = sock.receive_json()
        good = err["type"] == "error" and err["code"] == "no-hello"
        ok &= good
        print(f"  {'refuses audio before hello':48s} "
              f"{'OK' if good else err}")

    return ok


def check_real_file_untouched() -> bool:
    """The committed speakers.json must not have been written to."""
    data = json.loads(REAL_SPEAKERS.read_text(encoding="utf-8"))
    good = SPEAKER not in data
    print(f"  {'committed speakers.json untouched':48s} "
          f"{'OK' if good else '<-- WROTE TO THE REAL FILE'}")
    return good


def main() -> int:
    print(f"speakers.json redirected to {speakers.SPEAKERS_PATH}\n")
    print("calibration REST")
    with TestClient(console.app) as client:
        ok = check_rest(client)
        print("\nsocket")
        # After check_rest, which is what calibrates SPEAKER.
        ok &= check_socket(client)
    print("\nguards")
    ok &= check_real_file_untouched()
    print("\n[PASS] tuner server validated" if ok
          else "\n[FAIL] a tuner endpoint misbehaved")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
