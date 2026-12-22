# ipa-coach

Pronunciation feedback for English speakers learning French, combining **webcam
lip tracking** with **audio formant analysis**.

The hard part of French vowels for an English speaker is the front rounded set
`/y ø œ/` — English has no vowel that is simultaneously front and rounded, so
learners substitute either `/u o ɔ/` (rounded, but tongue too far back) or
`/i e ɛ/` (right tongue, lips not rounded). Those two errors are *visually*
distinguishable at the lips and *acoustically* distinguishable in F2, which is
why this tool looks at both.

**Milestone 1 is research, not an app.** The question it has to answer: do
hand-built lip features and formants separate the vowels well enough to build
feedback on? The web UI here is a *research console* for answering that — not
the learner-facing product, which stays unbuilt until the answer is in.

## The research console (start here)

Everything below can be driven from a local web UI instead of the command line.

**Double-click `start-console.cmd`.** First run builds the frontend (needs Node);
after that it just opens <http://127.0.0.1:8420>.

| tab | what it replaces |
|---|---|
| **Check** | `check_setup.py` — live lip landmarks, blendshape meters, 3 s mic test |
| **Record** | `record_minimal_pairs.py` — prompts, counts in, saves labelled takes |
| **Features** | `extract_features.py` — run extraction per session, browse the table |
| **Separation** | the notebook's plots — vowel space, lip space, F-ratio ranking |

Separately, <http://127.0.0.1:8420/learn> is the learner instrument — its own
shell, sharing the capture code but none of the console's tabs. It currently
holds the calibration screen: say `/i/`, `/a/`, `/u/` once each and it stores
the corners of your vowel space, which every target is then placed inside. The
tuner itself is not built yet.

The browser handles the camera, the microphone and live landmarking; **Python
still does every analysis**, so Praat remains the only formant implementation
and `lips.py` the only lip-geometry implementation. Web-recorded takes land in
`research/recordings/` with the same `tokens.csv` layout as the CLI, so the
scripts and the notebook keep working on them unchanged.

The console binds to `127.0.0.1` only — it grants camera/mic access and writes
files, so it is deliberately not reachable from the network.

## Layout

```
start-console.cmd        double-click to launch the console (Windows)
requirements.txt
research/
  server/
    app.py               FastAPI backend for the web console
  .venv/                 Python 3.12 (git-ignored)
  scripts/
    fetch_models.py      downloads the MediaPipe Face Landmarker bundle
    lips.py              shared: landmark indices, lip geometry, formants
    tune.py              live channel: per-tick estimate, aura trail, session
    check_setup.py       smoke test - webcam + mic
    test_formants.py     validates formant extraction on synthetic vowels
    record_minimal_pairs.py   prompts, records, labels tokens
    extract_features.py  session -> one feature row per token
  notebooks/
    01_vowel_separation.ipynb   do the vowels separate?
  recordings/            raw audio+video, GIT-IGNORED
  features/             extracted CSVs, committed
  models/                .task bundles (git-ignored, re-downloadable)
web/                     Vite + TypeScript + @mediapipe/tasks-vision
  src/
    main.ts              app shell, tab routing
    api.ts               calls into the Python server
    face.ts              camera + Face Landmarker
    audio.ts             mic -> 16-bit PCM WAV
    charts.ts            vowel-space scatter, F-ratio bars
    tabs/                one file per tab
```

## Setup

Needs **Python 3.11 or 3.12** — MediaPipe does not publish wheels for 3.13+.
Check with `py -0p` (Windows) or `python3.12 --version`.

```powershell
# from the repo root
py -3.12 -m venv research\.venv
research\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python research\scripts\fetch_models.py
```

<details>
<summary>macOS / Linux</summary>

```bash
python3.12 -m venv research/.venv
source research/.venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python research/scripts/fetch_models.py
```
</details>

### Confirm it works

```powershell
python research\scripts\check_setup.py
```

Opens the webcam with lip landmarks and live `mouthPucker` / `mouthFunnel`
readouts (press `q` to close), then records 3 s of mic audio and prints F1/F2/F3.
**Hold a steady vowel** during the audio half — silence is reported as a failure.

Both halves should say `PASS`. Useful flags:

| flag | effect |
|---|---|
| `--video-only` / `--audio-only` | run one half |
| `--frames 60 --no-show` | bounded, windowless run (CI / quick check) |
| `--camera 1` | pick a different webcam |

A pure-software check of the formant maths, no hardware needed:

```powershell
python research\scripts\test_formants.py    # formant extraction
python research\scripts\test_targets.py     # vowel targets + normalisation
python research\scripts\test_placement.py   # a measured vowel lands on the right target
python research\scripts\test_tune.py        # the live channel's gate, guard and trail
python research\scripts\test_tune_server.py # /api/calibration and /ws/tune, no browser
```

### Jupyter

Register the venv as a kernel once, so notebooks don't silently run against a
different Python:

```powershell
python -m ipykernel install --user --name ipa-coach --display-name "Python 3.12 (ipa-coach)"
jupyter lab
```

Then pick **Python 3.12 (ipa-coach)** as the kernel. `01_vowel_separation.ipynb`
already requests it by name.

## Collecting data

> Easiest path: the **Record** tab in the console. The CLI below does the same
> thing and is handy for scripted runs.

```powershell
# 3 takes of each of the 9 vowels
python research\scripts\record_minimal_pairs.py --speaker yourname --takes 3

# or one set at a time
python research\scripts\record_minimal_pairs.py --speaker yourname --sets high
```

Shows a prompt word, counts in, then records `--seconds` (default 1.6) of synced
video and audio. `SPACE` starts a take, `r` redoes the last one, `s` skips, `q`
quits early. Each take lands in
`research/recordings/<timestamp>_<speaker>/` as a matched `.mp4` + `.wav`, plus
a `tokens.csv` index carrying the labels.

The minimal sets, each holding tongue height roughly constant:

| set | vowels | carrier words |
|---|---|---|
| high | `/i y u/` | si, su, sou |
| mid-closed | `/e ø o/` | ses, ceux, sot |
| mid-open | `/ɛ œ ɔ/` | sait, sœur, sort |

Then extract features and look at them:

```powershell
python research\scripts\extract_features.py        # newest session
python research\scripts\extract_features.py --all  # every session
jupyter lab research\notebooks\01_vowel_separation.ipynb
```

Extraction writes `research/features/<session>.csv`, one row per token, holding
the labels plus median lip geometry, blendshapes, and F1/F2/F3 over the steady
middle 60% of the token.

If your voice is low, pass `--max-formant 5000` (the default 5500 Hz ceiling is
Praat's higher-voice setting); a ceiling that is too high invents a formant and
shifts every F-number up by one.

## Running the console from source

```powershell
# terminal 1 - API
research\.venv\Scripts\Activate.ps1
python research\server\app.py --no-open

# terminal 2 - frontend with hot reload (proxies /api to :8420)
cd web
npm install
npm run dev        # http://localhost:5173
```

`npm run build` writes `web/dist/`, which the Python server then serves itself on
:8420 — that is what `start-console.cmd` uses, and it needs no Node at runtime.

## Notes

- **Recordings are never committed.** They are faces and voices, and they are
  large. `research/recordings/` is git-ignored; the extracted CSVs are what
  travel with the repo.
- `research/models/` is also ignored — `fetch_models.py` re-downloads it.
- `web/node_modules/`, `web/dist/` and the vendored `web/public/wasm/` are
  ignored too; `npm install && npm run build` regenerates all three.
- The console vendors MediaPipe's wasm locally rather than loading a CDN, so it
  works with no internet connection.
- `torch` / `transformers` are deliberately absent. Milestone 1 is about whether
  simple features suffice; add a model only once they demonstrably do not.
