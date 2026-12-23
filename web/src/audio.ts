// Mic capture -> 16-bit PCM WAV.
//
// Deliberately NOT MediaRecorder: that yields webm/opus, which soundfile cannot
// read and which lossily mangles exactly the spectral detail formant analysis
// depends on. An AudioWorklet gives raw Float32 PCM instead.

import { WindowSlicer } from "./slicer";

export interface Capture { wav: Blob; peak: number; sampleRate: number; seconds: number }

const WORKLET = `
class Rec extends AudioWorkletProcessor {
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (ch) this.port.postMessage(new Float32Array(ch));
    return true;
  }
}
registerProcessor('rec', Rec);
`;

export class Recorder {
  private ctx: AudioContext | null = null;
  private stream: MediaStream | null = null;
  private node: AudioWorkletNode | null = null;
  private src: MediaStreamAudioSourceNode | null = null;
  private blocks: Float32Array[] = [];
  private analyser: AnalyserNode | null = null;
  private collecting = false;
  private slicer: WindowSlicer | null = null;
  private streamTo: ((tMs: number, pcm: Float32Array) => void) | null = null;

  /** Opens the mic and keeps it open so takes start instantly. */
  async open(preferredRate = 16000): Promise<void> {
    if (this.ctx) return;
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    });
    // Request 16 kHz directly rather than resampling later: plenty for formants
    // below ~5.5 kHz, matches the CLI recorder, and avoids writing a resampler.
    // Browsers may refuse and hand back the hardware rate, which is fine - the
    // real rate is stored with every token.
    try {
      this.ctx = new AudioContext({ sampleRate: preferredRate });
    } catch {
      this.ctx = new AudioContext();
    }
    await this.ctx.audioWorklet.addModule(
      URL.createObjectURL(new Blob([WORKLET], { type: "text/javascript" })));

    this.src = this.ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(this.ctx, "rec");
    this.node.port.onmessage = (e) => {
      const block = e.data as Float32Array;
      if (this.collecting) this.blocks.push(block);
      if (this.streamTo && this.slicer) this.slicer.push(block, this.streamTo);
    };
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 1024;
    this.src.connect(this.analyser);
    this.src.connect(this.node);
    // Worklets need a destination to be pulled, but routing mic -> speakers
    // would feed back; a zero gain keeps the graph alive and silent.
    const mute = this.ctx.createGain();
    mute.gain.value = 0;
    this.node.connect(mute).connect(this.ctx.destination);
  }

  get sampleRate(): number { return this.ctx?.sampleRate ?? 0; }
  get isOpen(): boolean { return this.ctx !== null; }

  /** Instantaneous input level, for a live meter. */
  level(): number {
    if (!this.analyser) return 0;
    const buf = new Float32Array(this.analyser.fftSize);
    this.analyser.getFloatTimeDomainData(buf);
    let peak = 0;
    for (const v of buf) peak = Math.max(peak, Math.abs(v));
    return peak;
  }

  start(): void { this.blocks = []; this.collecting = true; }

  /** Streams fixed windows for the live tuner.
   *
   * WINDOW_S of audio every HOP_S, so successive windows overlap - the server
   * medians them into the aura, and a gap would make the trail stutter.
   *
   * `startMs` is the page clock reading that corresponds to the first sample,
   * passed in rather than read here so the caller's face frames and audio
   * frames share one baseline. The timestamp handed to onWindow is the
   * window's START, and it is derived from a sample count rather than from
   * the wall clock: a clock read per window would drift against the audio and
   * eventually go non-monotonic, which the server rejects.
   */
  /** Streams fixed windows for the live tuner.
   *
   * WINDOW_S of audio every HOP_S, so successive windows overlap - the server
   * medians them into the aura, and a gap would make the trail stutter.
   *
   * `startMs` is the page clock reading that corresponds to the first sample,
   * passed in rather than read here so the caller's face frames and audio
   * frames share one baseline. The slicer owns the clock; see slicer.ts for
   * why that is a separate, testable module.
   */
  streamWindows(onWindow: (tMs: number, pcm: Float32Array) => void,
                startMs: number): () => void {
    const sr = this.sampleRate;
    this.slicer = new WindowSlicer(Math.round(0.400 * sr),
                                   Math.round(0.125 * sr), sr, startMs);
    this.streamTo = onWindow;
    return () => { this.streamTo = null; this.slicer = null; };
  }

  stop(): Capture {
    this.collecting = false;
    const sr = this.sampleRate;
    const total = this.blocks.reduce((n, b) => n + b.length, 0);
    const pcm = new Float32Array(total);
    let at = 0;
    for (const b of this.blocks) { pcm.set(b, at); at += b.length; }
    this.blocks = [];
    let peak = 0;
    for (const v of pcm) peak = Math.max(peak, Math.abs(v));
    return { wav: encodeWav(pcm, sr), peak, sampleRate: sr, seconds: total / sr };
  }

  async close(): Promise<void> {
    this.collecting = false;
    this.streamTo = null;
    this.slicer = null;
    this.node?.disconnect();
    this.src?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    await this.ctx?.close();
    this.ctx = null; this.stream = null; this.node = null; this.src = null;
    this.analyser = null;
  }
}

/** Mono 16-bit PCM WAV. */
export function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buf = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buf);
  const str = (off: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i));
  };
  str(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  str(8, "WAVEfmt ");
  view.setUint32(16, 16, true);          // PCM header size
  view.setUint16(20, 1, true);           // format = PCM
  view.setUint16(22, 1, true);           // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  str(36, "data");
  view.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]!));
    view.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buf], { type: "audio/wav" });
}
