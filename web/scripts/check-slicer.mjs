// Does the window slicer produce a clock the server will accept?
//
// The bug this exists to prevent, which shipped once: the timestamp was
// derived from an offset into the live ring, and that offset is decremented
// as spent blocks are dropped. The first window went out fine and every one
// after it carried a t_ms that did not advance, so push_audio rejected them
// as stale and the tuner froze after the first vowel. Monotonicity is checked
// here against the real 128-sample block size a worklet actually delivers.

import { WindowSlicer } from "../.check/slicer.js";

const SR = 16000;
const WIN = Math.round(0.400 * SR);   // 6400
const HOP = Math.round(0.125 * SR);   // 2000
const BLOCK = 128;                    // what an AudioWorklet hands over

let ok = true;
const check = (name, good) => {
  ok = ok && Boolean(good);
  console.log(`  ${name.padEnd(50)} ${good ? "OK" : "<-- WRONG"}`);
};

function run(blockSize, totalSeconds, startMs = 1000) {
  const s = new WindowSlicer(WIN, HOP, SR, startMs);
  const out = [];
  const total = Math.round(totalSeconds * SR);
  // A ramp, so every sample is identifiable and a misaligned window shows up.
  let n = 0;
  while (n < total) {
    const len = Math.min(blockSize, total - n);
    const b = new Float32Array(len);
    for (let i = 0; i < len; i++) b[i] = n + i;
    s.push(b, (tMs, pcm) => out.push({ tMs, pcm }));
    n += len;
  }
  return out;
}

const got = run(BLOCK, 5.0);

check("emits something at all", got.length > 0);

// 5 s at a 125 ms hop with a 400 ms window: floor((5000-400)/125)+1 = 37.
check(`emits 37 windows in 5 s (got ${got.length})`, got.length === 37);

check("every window is the full length",
      got.every((w) => w.pcm.length === WIN));

// The headline property. Strictly increasing, never equal.
let monotonic = true;
for (let i = 1; i < got.length; i++) {
  if (got[i].tMs <= got[i - 1].tMs) { monotonic = false; break; }
}
check("timestamps strictly increase", monotonic);

check("first timestamp is the baseline", got[0].tMs === 1000);
check("timestamps are hop-spaced (125 ms)",
      got.every((w, i) => w.tMs === 1000 + i * 125));

// Window k must start at sample k*HOP of the original stream. The ramp makes
// this checkable: pcm[0] is the absolute sample index.
check("window content is hop-aligned",
      got.every((w, i) => w.pcm[0] === i * HOP));

check("windows overlap by window-hop",
      got.length > 1 && got[1].pcm[0] - got[0].pcm[0] === HOP);

// A slow frame delivering several hops at once must not collapse or reorder.
const chunky = run(HOP * 3, 5.0);
let chunkyMonotonic = true;
for (let i = 1; i < chunky.length; i++) {
  if (chunky[i].tMs <= chunky[i - 1].tMs) { chunkyMonotonic = false; break; }
}
check("large blocks stay monotonic", chunkyMonotonic);
check("large blocks stay hop-aligned",
      chunky.every((w, i) => w.pcm[0] === i * HOP));

// 48 kHz is what a browser hands back when it refuses the requested rate.
const s48 = new WindowSlicer(Math.round(0.4 * 48000), Math.round(0.125 * 48000),
                             48000, 0);
const out48 = [];
for (let n = 0; n < 48000 * 2; n += 128) {
  s48.push(new Float32Array(128), (tMs, pcm) => out48.push({ tMs, pcm }));
}
check("48 kHz is also hop-spaced at 125 ms",
      out48.every((w, i) => w.tMs === i * 125));

console.log(ok ? "\n[PASS] window slicer validated"
               : "\n[FAIL] window slicer wrong");
process.exit(ok ? 0 : 1);
