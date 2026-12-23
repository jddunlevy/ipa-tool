// Replays a recorded take through /ws/tune at the real hop rate, so the wire
// format is proven without a microphone. The expected vowel is whatever the
// filename says - tokens are named <ipa>_<word>_<take>.wav.

import { readFileSync } from "node:fs";

const [, , wavPath, speaker] = process.argv;
if (!wavPath || !speaker) {
  console.error("usage: node scripts/replay-take.mjs <file.wav> <speaker>");
  process.exit(2);
}

// Minimal 16-bit PCM WAV reader - these files are written by encodeWav().
const buf = readFileSync(wavPath);
const sr = buf.readUInt32LE(24);
const pcm = new Float32Array((buf.length - 44) / 2);
for (let i = 0; i < pcm.length; i++) pcm[i] = buf.readInt16LE(44 + i * 2) / 32768;

const win = Math.round(0.4 * sr), hop = Math.round(0.125 * sr);
const sock = new WebSocket(
  `ws://127.0.0.1:8420/ws/tune?speaker=${encodeURIComponent(speaker)}`);
sock.binaryType = "arraybuffer";

sock.onopen = () => sock.send(JSON.stringify({ type: "hello", sampleRate: sr }));
sock.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.type === "ready") {
    for (let at = 0, k = 0; at + win <= pcm.length; at += hop, k++) {
      const t = Math.round((at / sr) * 1000);
      const b = new ArrayBuffer(4 + win * 4);
      new DataView(b).setUint32(0, t, true);
      new Float32Array(b, 4).set(pcm.subarray(at, at + win));
      sock.send(b);
    }
  } else if (m.type === "tick") {
    console.log(`t=${String(m.t).padStart(5)}  voiced=${m.voiced}`,
                `F1=${m.F1}  F2=${m.F2}`,
                `raw=${m.raw ? m.raw.frontness.toFixed(3) : "-"}`,
                `-> ${m.nearest ? m.nearest.vowel : "-"}`);
  } else {
    console.log(m);
  }
};
