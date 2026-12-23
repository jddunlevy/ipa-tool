// The /ws/tune client. Protocol only - it owns framing and nothing else.
//
// A socket module that also decides what to put on screen is two modules, so
// stale frames, errors and closes are surfaced to the caller rather than
// handled here.

export interface Tick {
  type: "tick";
  t: number;
  voiced: boolean;
  f0: number | null;
  F1: number | null;
  F2: number | null;
  F3: number | null;
  flags: string[];
  position: { height: number; frontness: number } | null;
  raw: { height: number; frontness: number } | null;
  spread: { radius: number; n: number;
            iqrHeight: number | null; iqrFrontness: number | null };
  nearest: { vowel: string; dist: number } | null;
  lip: {
    metrics: Record<string, number | null> | null;
    rounding: number | null;
    ageMs: number | null;
    n: number;
  };
}

export interface Ready {
  row: string;
  targets: Record<string, { height: number; frontness: number }>;
  requiredIndices: number[];
  windowS: number;
  hopS: number;
  maxFormant: number;
}

export interface FaceFrame {
  t: number;
  w: number;
  h: number;
  points: Record<number, [number, number]>;
  blendshapes: Record<string, number>;
}

export class TuneSocket {
  private sock: WebSocket | null = null;

  onTick: (t: Tick) => void = () => {};
  /** A stale frame means the client's clock went backwards - a bug, not a
   *  learner mistake, so the caller shows it differently from an error. */
  onStale: (t: number, lastT: number) => void = () => {};
  onError: (code: string, message: string) => void = () => {};
  onClose: (code: number) => void = () => {};

  /** Resolves on the server's `ready`, rejects if it refuses the speaker. */
  open(speaker: string, sampleRate: number): Promise<Ready> {
    return new Promise((resolve, reject) => {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${location.host}/ws/tune?speaker=${encodeURIComponent(speaker)}`;
      const sock = new WebSocket(url);
      sock.binaryType = "arraybuffer";
      this.sock = sock;
      let ready = false;

      sock.onopen = () => sock.send(JSON.stringify({ type: "hello", sampleRate }));

      sock.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string);
        if (msg.type === "ready") { ready = true; resolve(msg as Ready); return; }
        if (msg.type === "tick") { this.onTick(msg as Tick); return; }
        if (msg.type === "stale") { this.onStale(msg.t, msg.lastT); return; }
        if (msg.type === "error") {
          // Before `ready` an error is fatal - most often not-calibrated,
          // which the server follows with a 1008 close.
          if (!ready) reject(new Error(msg.message ?? msg.code));
          else this.onError(msg.code, msg.message ?? msg.code);
        }
      };

      sock.onerror = () => { if (!ready) reject(new Error("socket failed")); };
      sock.onclose = (ev) => {
        this.sock = null;
        if (!ready) reject(new Error(`socket closed (${ev.code})`));
        else this.onClose(ev.code);
      };
    });
  }

  sendFace(f: FaceFrame): void {
    if (this.sock?.readyState === WebSocket.OPEN) {
      this.sock.send(JSON.stringify({ type: "face", ...f }));
    }
  }

  /** <uint32 t_ms> then float32 PCM, little-endian, matching AUDIO_HEADER. */
  sendAudio(tMs: number, pcm: Float32Array): void {
    if (this.sock?.readyState !== WebSocket.OPEN) return;
    const buf = new ArrayBuffer(4 + pcm.byteLength);
    new DataView(buf).setUint32(0, tMs, true);
    new Float32Array(buf, 4).set(pcm);
    this.sock.send(buf);
  }

  close(): void {
    const s = this.sock;
    this.sock = null;
    s?.close();
  }
}
