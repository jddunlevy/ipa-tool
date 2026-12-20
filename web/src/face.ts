// Webcam + MediaPipe Face Landmarker. Same .task bundle Python uses - it is
// served from /api/model so there is exactly one copy on disk.

import { FaceLandmarker, FilesetResolver } from "@mediapipe/tasks-vision";
import type { FaceLandmarkerResult } from "@mediapipe/tasks-vision";

// Lip contours for drawing. Mirrors LIPS_OUTER / LIPS_INNER in lips.py.
export const LIPS_OUTER = [61, 146, 91, 181, 84, 17, 314, 405, 321, 375, 291,
  409, 270, 269, 267, 0, 37, 39, 40, 185];
export const LIPS_INNER = [78, 95, 88, 178, 87, 14, 317, 402, 318, 324, 308,
  415, 310, 311, 312, 13, 82, 81, 80, 191];

export interface FrameSample {
  points: Record<number, [number, number]>;
  blendshapes: Record<string, number>;
}

let landmarker: FaceLandmarker | null = null;

export async function initLandmarker(): Promise<FaceLandmarker> {
  if (landmarker) return landmarker;
  // wasm is vendored into public/ by scripts/copy-wasm.mjs so this works offline
  const fileset = await FilesetResolver.forVisionTasks("/wasm");
  landmarker = await FaceLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: "/api/model", delegate: "GPU" },
    runningMode: "VIDEO",
    numFaces: 1,
    outputFaceBlendshapes: true,
    outputFacialTransformationMatrixes: false,
  });
  return landmarker;
}

export async function startCamera(video: HTMLVideoElement): Promise<MediaStream> {
  const stream = await navigator.mediaDevices.getUserMedia({
    video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: "user" },
    audio: false,
  });
  video.srcObject = stream;
  await video.play();
  return stream;
}

export function stopStream(stream: MediaStream | null) {
  stream?.getTracks().forEach((t) => t.stop());
}

/** Pull the indices Python needs, plus the blendshape scores, from one result. */
export function sampleFrame(
  result: FaceLandmarkerResult, indices: number[], wanted: string[],
): FrameSample | null {
  const lm = result.faceLandmarks?.[0];
  if (!lm) return null;

  const points: Record<number, [number, number]> = {};
  for (const i of indices) {
    const p = lm[i];
    if (!p) return null;
    // Round to 5dp: ~1/100000 of frame width, far finer than landmark noise,
    // and it keeps a 1.6 s token's JSON small enough to post comfortably.
    points[i] = [Math.round(p.x * 1e5) / 1e5, Math.round(p.y * 1e5) / 1e5];
  }

  const blendshapes: Record<string, number> = {};
  const cats = result.faceBlendshapes?.[0]?.categories ?? [];
  for (const c of cats) {
    if (wanted.includes(c.categoryName)) {
      blendshapes[c.categoryName] = Math.round(c.score * 1e4) / 1e4;
    }
  }
  return { points, blendshapes };
}

export function blendshapeMap(result: FaceLandmarkerResult): Record<string, number> {
  const out: Record<string, number> = {};
  for (const c of result.faceBlendshapes?.[0]?.categories ?? []) {
    out[c.categoryName] = c.score;
  }
  return out;
}

/** Scale-invariant lip geometry. Must match lip_metrics() in lips.py.
 *
 * Takes real pixel dimensions, exactly as the Python side does: landmark coords
 * are normalised per-axis, so scaling x and y by the same number would squash
 * the width/height ratio by the frame's aspect. The server is given the same
 * w/h with each token so both paths compute an identical number.
 */
export function lipMetrics(lm: { x: number; y: number }[], w: number, h: number) {
  const d = (a: number, b: number) => {
    const p = lm[a]!, q = lm[b]!;
    return Math.hypot((p.x - q.x) * w, (p.y - q.y) * h);
  };
  const eye = d(33, 263) || 1;
  const width = d(61, 291);
  const outerH = d(0, 17);
  const innerH = d(13, 14);
  return {
    lip_width_norm: width / eye,
    lip_height_norm: outerH / eye,
    lip_aperture_norm: innerH / eye,
    lip_wh_ratio: outerH > 1e-6 ? width / outerH : NaN,
  };
}

export function drawLips(
  ctx: CanvasRenderingContext2D, lm: { x: number; y: number }[],
  w: number, h: number,
) {
  ctx.clearRect(0, 0, w, h);
  for (const [idxs, colour] of [[LIPS_OUTER, "#1baf7a"], [LIPS_INNER, "#eb6834"]] as const) {
    ctx.fillStyle = colour;
    for (const i of idxs) {
      const p = lm[i];
      if (!p) continue;
      ctx.beginPath();
      // x is mirrored to match the flipped video element
      ctx.arc((1 - p.x) * w, p.y * h, Math.max(1.6, w / 420), 0, Math.PI * 2);
      ctx.fill();
    }
  }
}
