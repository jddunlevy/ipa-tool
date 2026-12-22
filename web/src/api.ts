// Thin wrapper over the Python server. Every number the UI shows comes from
// here, so Praat stays the single source of truth for formants.

export interface VowelSpec { ipa: string; word: string; hint: string }
export interface Config {
  sets: Record<string, VowelSpec[]>;
  ascii: Record<string, string>;
  requiredIndices: number[];
  blendshapes: string[];
  modelReady: boolean;
  sampleRate: number;
  takeSeconds: number;
}
export interface FormantResult {
  ok: boolean; message: string | null;
  peak: number; rms: number; durationS: number; sampleRate: number;
  F1?: number | null; F2?: number | null; F3?: number | null;
}
export interface ScoredToken {
  ipa: string; take: number; word: string; speaker: string; set: string;
  predicted: string; correct: boolean;
  probs: Record<string, number>;
  /** Which features actually scored this token — a flagged channel is absent. */
  channels: string[];
}
export interface ClassifyResult {
  vowels: string[];
  tokens: ScoredToken[];
  accuracy: number;
  confusion: Record<string, Record<string, number>>;
  n: number;
}
export interface SpeakerSettings {
  default: number;
  range: [number, number];
  speakers: Record<string, { maxFormant: number; saved: boolean }>;
}
/** What GET /api/calibration answers. `calibrated` false means the instrument
 *  must route to the calibration screen rather than open. */
export interface CalibrationState {
  speaker: string;
  calibrated: boolean;
  maxFormant: number;
  /** Present only when calibrated is false: which corners are wanted. */
  vowels?: string[];
  row?: "male" | "female";
  measured?: Record<string, [number, number]>;
  corners?: { f1Lo: number; f1Hi: number; f2Lo: number; f2Hi: number };
  targets?: Record<string, { height: number; frontness: number }>;
}
export interface StoredCalibration {
  speaker: string;
  stored: Record<string, [number, number]>;
  row: "male" | "female";
  maxFormant: number;
}
export interface SessionInfo {
  name: string; speakers: string[]; tokens: number;
  vowels: string[]; source: string[]; extracted: boolean;
}
// Plus the three fields quality.assess() adds server-side. They are not in the
// CSV: the server judges rows as it serves them, so thresholds can change
// without re-extracting. Never recompute these in TypeScript - one definition.
export type FeatureRow = Record<string, string | number | null | string[] | boolean> & {
  flags?: string[];
  audioOk?: boolean;
  faceOk?: boolean;
};

async function json<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = (await res.text()).slice(0, 400);
    // FastAPI wraps an HTTPException's message in {"detail": "..."}. Unwrap it
    // so a caller can show the server's sentence rather than its envelope -
    // the learner screens put these straight on screen. Unwrapping the
    // transport is not the same as paraphrasing the judgement inside it.
    let detail = "";
    try {
      const parsed: unknown = JSON.parse(body);
      if (parsed && typeof parsed === "object" && "detail" in parsed
          && typeof (parsed as { detail: unknown }).detail === "string") {
        detail = (parsed as { detail: string }).detail;
      }
    } catch { /* not JSON; show what came back */ }
    throw new Error(detail || `${res.status} ${body}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  config: () => fetch("/api/config").then(json<Config>),

  health: () => fetch("/api/health").then(json<{ ok: boolean; modelReady: boolean }>),

  // Omit maxFormant to let the speaker's saved ceiling decide, which is the
  // safe default - the wrong ceiling renumbers formants silently.
  formants(wav: Blob, speaker?: string, maxFormant?: number): Promise<FormantResult> {
    const fd = new FormData();
    fd.append("audio", wav, "clip.wav");
    if (speaker) fd.append("speaker", speaker);
    if (maxFormant !== undefined) fd.append("max_formant", String(maxFormant));
    return fetch("/api/formants", { method: "POST", body: fd }).then(json<FormantResult>);
  },

  speakers: () => fetch("/api/speakers").then(json<SpeakerSettings>),

  calibration: (speaker: string) =>
    fetch(`/api/calibration?speaker=${encodeURIComponent(speaker)}`)
      .then(json<CalibrationState>),

  // The three corners are posted together because a partial calibration is
  // worse than none: it still yields a box, just a wrong one. The server
  // enforces that; this only has to not work around it.
  setCalibration(speaker: string, measured: Record<string, [number, number]>) {
    const fd = new FormData();
    fd.append("speaker", speaker);
    fd.append("measured", JSON.stringify(measured));
    return fetch("/api/calibration", { method: "POST", body: fd })
      .then(json<StoredCalibration>);
  },

  setSpeaker(speaker: string, maxFormant: number) {
    const fd = new FormData();
    fd.append("speaker", speaker);
    fd.append("max_formant", String(maxFormant));
    return fetch("/api/speakers", { method: "POST", body: fd })
      .then(json<{ speaker: string; maxFormant: number }>);
  },

  saveToken(t: {
    speaker: string; session: string; set: string; ipa: string; word: string;
    take: number; fps: number; width: number; height: number;
    landmarks: unknown; wav: Blob; video?: Blob | null;
  }) {
    const fd = new FormData();
    fd.append("speaker", t.speaker);
    fd.append("session", t.session);
    fd.append("set", t.set);
    fd.append("ipa", t.ipa);
    fd.append("word", t.word);
    fd.append("take", String(t.take));
    fd.append("fps", String(t.fps));
    fd.append("width", String(t.width));
    fd.append("height", String(t.height));
    fd.append("landmarks", JSON.stringify(t.landmarks));
    fd.append("audio", t.wav, "token.wav");
    if (t.video) fd.append("video", t.video, "token.webm");
    return fetch("/api/tokens", { method: "POST", body: fd })
      .then(json<{ saved: string; peak: number; features: Record<string, number | null> }>);
  },

  deleteToken: (session: string, name: string) =>
    fetch(`/api/tokens?session=${encodeURIComponent(session)}&name=${encodeURIComponent(name)}`,
          { method: "DELETE" }).then(json<{ deleted: string; remaining: number }>),

  sessions: () => fetch("/api/sessions").then(json<{ sessions: SessionInfo[] }>),

  // Likewise: no ceiling means the session's speaker decides.
  extract(session: string, maxFormant?: number) {
    const fd = new FormData();
    fd.append("session", session);
    if (maxFormant !== undefined) fd.append("max_formant", String(maxFormant));
    return fetch("/api/extract", { method: "POST", body: fd })
      .then(json<{ session: string; tokens: number; csv: string;
                   speaker: string | null; maxFormant: number }>);
  },

  features: () => fetch("/api/features").then(json<{ files: string[]; rows: FeatureRow[] }>),

  classify: () => fetch("/api/classify").then(json<ClassifyResult>),
};
