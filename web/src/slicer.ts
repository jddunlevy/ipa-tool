// Turns a stream of arbitrary-length audio blocks into fixed overlapping
// windows with monotonic timestamps.
//
// Its own module, free of Web Audio, for one reason: this is the code that
// stamps the clock the server validates, and a non-monotonic t_ms is rejected
// by push_audio and silently kills the stream. A class that needs an
// AudioContext to exist cannot be tested in node, and this one got the clock
// wrong exactly once before it was pulled out here - see
// scripts/check-slicer.mjs.

export class WindowSlicer {
  private ring: Float32Array[] = [];
  private ringLen = 0;
  /** Offset of the next window within the live ring. Goes DOWN when spent
   *  blocks are dropped, so it is never a clock. */
  private offset = 0;
  /** Only ever increases. This is what the timestamp is derived from. */
  private emitted = 0;

  constructor(
    readonly windowSamples: number,
    readonly hopSamples: number,
    readonly sampleRate: number,
    readonly startMs: number,
  ) {}

  /** Timestamp of window n: hop-spaced from the baseline, strictly increasing. */
  timeOf(n: number): number {
    return this.startMs + Math.round((n * this.hopSamples / this.sampleRate) * 1000);
  }

  push(block: Float32Array, emit: (tMs: number, pcm: Float32Array) => void): void {
    this.ring.push(block);
    this.ringLen += block.length;

    // Emit every hop now fully covered. A slow frame can deliver more than one
    // hop's worth at once, so this is a loop, not an if.
    while (this.ringLen - this.offset >= this.windowSamples) {
      const win = new Float32Array(this.windowSamples);
      let need = this.windowSamples, at = 0, skip = this.offset;
      for (const b of this.ring) {
        if (skip >= b.length) { skip -= b.length; continue; }
        const take = Math.min(need, b.length - skip);
        win.set(b.subarray(skip, skip + take), at);
        at += take; need -= take; skip = 0;
        if (need === 0) break;
      }
      emit(this.timeOf(this.emitted), win);
      this.emitted += 1;
      this.offset += this.hopSamples;

      // Drop blocks wholly behind the next window so the ring stays bounded.
      while (this.ring.length && this.ring[0]!.length <= this.offset) {
        const gone = this.ring.shift()!;
        this.ringLen -= gone.length;
        this.offset -= gone.length;
      }
    }
  }

  reset(): void {
    this.ring = [];
    this.ringLen = 0;
    this.offset = 0;
    this.emitted = 0;
  }
}
