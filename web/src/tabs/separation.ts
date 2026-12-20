// Tab 4 - Separation. The notebook's question, live: do the vowels pull apart?

import { api, type ClassifyResult, type FeatureRow } from "../api";
import { fRatio, fRatioChart, vowelChart, type Token } from "../charts";
import { ipaChart } from "../ipachart";

const LIP_FEATURES = ["lip_wh_ratio", "lip_width_norm", "lip_aperture_norm",
                      "mouthPucker", "mouthFunnel", "jawOpen"];
const AUDIO_FEATURES = ["F1", "F2", "F3"];

const num = (r: FeatureRow, k: string): number => {
  const v = r[k];
  if (v === null || v === undefined || v === "") return NaN;
  const n = Number(v);
  return Number.isFinite(n) ? n : NaN;
};

export function renderSeparation(host: HTMLElement): () => void {
  host.innerHTML = `
    <div class="page">
      <header>
        <h1>separation</h1>
        <p>Milestone 1's question. <code>/y ø œ/</code> are the vowels English lacks: in the acoustic
           chart <code>/y/</code> should sit <em>between</em> <code>/i/</code> and <code>/u/</code>, while in the lip
           chart it sits with the rounded vowels. Where the two disagree is where fusing them pays off.</p>
      </header>

      <div class="toolbar">
        <label class="field">speaker
          <select id="speaker"><option value="">all</option></select>
        </label>
        <label class="field">set
          <select id="set"><option value="">all</option></select>
        </label>
        <span id="meta" style="font-size:11px;color:var(--faint);margin-left:auto"></span>
      </div>

      <div id="body"></div>
    </div>`;

  const $ = <T extends HTMLElement>(id: string) => host.querySelector<T>(`#${id}`)!;
  let all: FeatureRow[] = [];
  let scored: ClassifyResult | null = null;
  let picked: number | null = null;   // null = pick the interesting one

  function draw() {
    const sp = ($("speaker") as HTMLSelectElement).value;
    const st = ($("set") as HTMLSelectElement).value;

    const rows = all.filter((r) =>
      (!sp || r["speaker"] === sp) && (!st || r["set"] === st));

    // The two channels fail independently, so they are excluded independently:
    // a token whose formants were mis-tracked usually still has good lip
    // geometry, and dropping it from both charts wastes half an observation.
    const audio = rows.filter((r) => r.audioOk !== false);
    const lips = rows.filter((r) => r.faceOk !== false);
    const flagged = rows.filter((r) => (r.flags ?? []).length);

    $("meta").textContent = `${rows.length} of ${all.length} tokens`
      + (flagged.length ? ` · ${flagged.length} flagged` : " · all clean");

    if (!rows.length) {
      $("body").innerHTML = `<div class="empty">
        ${all.length ? "no tokens match this filter" :
          "nothing extracted yet — record a session, then run extract on the features tab"}
      </div>`;
      return;
    }

    $("body").innerHTML = `
      ${flaggedPanel(flagged)}
      <div class="row">
        <div class="grow card"><h2 style="margin-top:0">acoustic vowel space</h2>
          ${excluded(rows.length - audio.length, "formant")}<div id="c1"></div></div>
        <div class="grow card"><h2 style="margin-top:0">lip space</h2>
          ${excluded(rows.length - lips.length, "lip")}<div id="c2"></div></div>
      </div>
      <h2>what the classifier hears</h2>
      <div class="card" id="ipacard"></div>
      <h2>which features carry the contrast</h2>
      <div class="card"><div id="c3"></div></div>
      <h2>per-vowel means</h2>
      <div class="table-wrap"><table id="summary"></table></div>`;

    const toToken = (r: FeatureRow, xk: string, yk: string): Token | null => {
      const x = num(r, xk), y = num(r, yk);
      if (Number.isNaN(x) || Number.isNaN(y)) return null;
      return { ipa: String(r["ipa"] ?? ""), set: String(r["set"] ?? ""),
               word: String(r["word"] ?? ""), speaker: String(r["speaker"] ?? ""), x, y };
    };
    const tokens = (src: FeatureRow[], xk: string, yk: string) =>
      src.map((r) => toToken(r, xk, yk)).filter((t): t is Token => t !== null);

    // IPA quadrilateral orientation: F2 descends left to right so front sits on
    // the left, and F1 ascends downward so close vowels sit at the top. Only the
    // x axis is flipped - SVG's y already grows downward, which is what F1 needs.
    vowelChart($("c1"), tokens(audio, "F2", "F1"), {
      xLabel: "F2 (Hz) — higher is more front", yLabel: "F1 (Hz) — lower is more close",
      invertX: true, xUnit: " Hz", yUnit: " Hz",
    });
    // Spread upward reads naturally against rounding on the x axis.
    vowelChart($("c2"), tokens(lips, "mouthPucker", "lip_wh_ratio"), {
      xLabel: "mouthPucker — higher is more rounded",
      yLabel: "lip width / height — higher is more spread",
      invertY: true,
    });

    // F-ratio per minimal set: between-vowel over within-vowel variance.
    const sets = [...new Set(rows.map((r) => String(r["set"] ?? "")))].filter(Boolean);
    const ranked = [...AUDIO_FEATURES, ...LIP_FEATURES].map((feature) => {
      // Rank each feature on the rows its own channel can be trusted in,
      // otherwise one mis-tracked formant drags the whole acoustic ranking
      // down and the chart reports that F2 does not separate the vowels.
      const src = AUDIO_FEATURES.includes(feature) ? audio : lips;
      const values: Record<string, number> = {};
      for (const s of sets) {
        const inSet = src.filter((r) => r["set"] === s);
        const byVowel = new Map<string, number[]>();
        for (const r of inSet) {
          const v = num(r, feature);
          if (Number.isNaN(v)) continue;
          const key = String(r["ipa"]);
          const bucket = byVowel.get(key) ?? [];
          bucket.push(v);
          byVowel.set(key, bucket);
        }
        const f = fRatio([...byVowel.values()]);
        if (Number.isFinite(f)) values[s] = f;
      }
      const vals = Object.values(values);
      return { feature, values, mean: vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : 0 };
    }).filter((d) => Object.keys(d.values).length)
      .sort((a, b) => b.mean - a.mean);

    fRatioChart($("c3"), ranked, sets);
    renderSummary($<HTMLTableElement>("summary"), rows);
    renderIpa(sp, st);
  }

  /** The IPA heat map, plus the token picker that drives it. Scores come from
   *  /api/classify (leave-one-out) — never recomputed here. */
  function renderIpa(sp: string, st: string) {
    const card = host.querySelector<HTMLElement>("#ipacard");
    if (!card) return;
    if (!scored) { card.innerHTML = '<p class="empty">scoring…</p>'; return; }

    const pool = scored.tokens.filter((t) =>
      (!sp || t.speaker === sp) && (!st || t.set === st));
    if (!pool.length) {
      card.innerHTML = '<p class="empty">no scored tokens match this filter</p>';
      return;
    }
    // Open on a token the classifier got wrong, falling back to its least
    // confident one. Defaulting to the first token lands on /i/, which scores
    // 1.00 and makes the heat map look like it has only two colours.
    if (picked === null || picked >= pool.length) {
      const miss = pool.findIndex((t) => !t.correct);
      picked = miss >= 0 ? miss : pool.reduce((lo, t, i, a) =>
        Math.max(...Object.values(t.probs))
          < Math.max(...Object.values(a[lo]!.probs)) ? i : lo, 0);
    }

    const hits = pool.filter((t) => t.correct).length;
    card.innerHTML = `
      <div class="toolbar" style="margin-top:0">
        <label class="field">token
          <select id="tok">${pool.map((t, i) =>
            `<option value="${i}"${i === picked ? " selected" : ""}>/${t.ipa}/ ${t.word}
               take ${t.take} · ${t.speaker}${t.correct ? "" : "  ✗"}</option>`).join("")}
          </select>
        </label>
        <button class="btn" id="nextmiss">next miss</button>
        <span style="font-size:11px;color:var(--faint);margin-left:auto">
          ${hits}/${pool.length} correct · leave-one-out
        </span>
      </div>
      <div id="ipa"></div>`;

    const t = pool[picked]!;
    ipaChart(card.querySelector<HTMLElement>("#ipa")!, {
      probs: t.probs, truth: t.ipa,
      caption: t.channels.some((c) => c.startsWith("F"))
        ? "" : "formants flagged — scored on lip features alone",
    });

    card.querySelector("#tok")!.addEventListener("change", (ev) => {
      picked = Number((ev.target as HTMLSelectElement).value);
      renderIpa(sp, st);
    });
    // Captured, not read from the closure: TypeScript drops the narrowing on
    // `picked` inside a callback, and it is settled by the time we get here.
    const current = picked;
    card.querySelector("#nextmiss")!.addEventListener("click", () => {
      const next = pool.findIndex((x, i) => i > current && !x.correct);
      picked = next >= 0 ? next : pool.findIndex((x) => !x.correct);
      if (picked < 0) picked = 0;
      renderIpa(sp, st);
    });
  }

  // What each flag means, in a sentence. A bare "F2-outlier" tells a reader
  // nothing about whether to re-record or re-extract, which is the only
  // decision they have to make.
  const FLAG_HELP: Record<string, string> = {
    "silent": "clip is essentially silent — check the input device or gain",
    "no-face": "face not tracked in enough frames — lip numbers are meaningless",
    "unsteady": "lips moved during the take — the vowel was not held",
    "no-formants": "Praat found no F1/F2 — was the vowel voiced?",
    "F1-range": "F1 outside 180–900 Hz — no vowel in this study does that",
    "F2-range": "F2 outside 600–3000 Hz",
    "F3-range": "F3 outside 1500–4500 Hz",
    "formant-order": "formants out of order — Praat renumbered them, try a 5000 Hz ceiling",
    "F1-outlier": "F1 more than 40% from this vowel's median across takes",
    "F2-outlier": "F2 more than 40% from this vowel's median across takes",
    "F3-outlier": "F3 more than 40% from this vowel's median across takes",
  };

  const excluded = (n: number, channel: string) => n
    ? `<div class="note warn" style="margin-bottom:10px">${n} token(s) held out —
        ${channel} data not trustworthy</div>`
    : "";

  function flaggedPanel(flagged: FeatureRow[]): string {
    if (!flagged.length) return "";
    const seen = [...new Set(flagged.flatMap((r) => r.flags ?? []))];
    return `<div class="card" style="margin-bottom:14px">
      <h2 style="margin-top:0">flagged tokens <span class="muted">→ ${flagged.length}</span></h2>
      <div class="table-wrap"><table>
        <thead><tr><th>vowel</th><th>take</th><th>speaker</th><th>flags</th></tr></thead>
        <tbody>${flagged.map((r) => `<tr>
          <td style="font-weight:700">/${r["ipa"]}/</td>
          <td class="num">${r["take"]}</td>
          <td>${r["speaker"]}</td>
          <td>${(r.flags ?? []).join(" · ")}</td></tr>`).join("")}</tbody>
      </table></div>
      <div class="note" style="margin-top:10px">${
        // Spans joined by <br>, not divs: .note::before injects the "→ " as
        // inline content, and a block first child pushes it onto a line of
        // its own with nothing after it.
        seen.map((f) => `<span><b>${f}</b> — ${FLAG_HELP[f] ?? "unrecognised flag"}</span>`)
            .join("<br>")}</div>
      <div class="note" style="margin-top:8px;color:var(--faint)">
        A flagged token is held out of the chart its bad channel feeds, and kept
        in the other. Nothing is deleted — the rows are still in the CSV.
      </div></div>`;
  }

  function renderSummary(table: HTMLTableElement, rows: FeatureRow[]) {
    const keys = [...AUDIO_FEATURES, ...LIP_FEATURES];
    const groups = new Map<string, FeatureRow[]>();
    for (const r of rows) {
      const key = `${r["set"]}|${r["ipa"]}`;
      const b = groups.get(key) ?? [];
      b.push(r);
      groups.set(key, b);
    }
    // Same per-channel rule as the charts, so a mean here can never disagree
    // with the scatter above it.
    const mean = (g: FeatureRow[], k: string) => {
      const trusted = g.filter((r) =>
        AUDIO_FEATURES.includes(k) ? r.audioOk !== false : r.faceOk !== false);
      const v = trusted.map((r) => num(r, k)).filter((n) => !Number.isNaN(n));
      return v.length ? v.reduce((a, b) => a + b, 0) / v.length : NaN;
    };
    table.innerHTML = `
      <thead><tr><th>set</th><th>vowel</th><th>n</th>
        ${keys.map((k) => `<th>${k.replace("lip_", "").replace("_norm", "")}</th>`).join("")}
      </tr></thead>
      <tbody>${[...groups.entries()].map(([key, g]) => {
        const [set, ipa] = key.split("|");
        return `<tr><td>${set}</td><td style="font-weight:700">/${ipa}/</td>
          <td class="num">${g.length}</td>
          ${keys.map((k) => {
            const m = mean(g, k);
            return `<td class="num">${Number.isNaN(m) ? "–" : m.toFixed(m > 50 ? 0 : 2)}</td>`;
          }).join("")}</tr>`;
      }).join("")}</tbody>`;
  }

  async function load() {
    const { rows } = await api.features();
    all = rows;
    const fill = (id: string, key: string) => {
      const sel = $<HTMLSelectElement>(id);
      const vals = [...new Set(all.map((r) => String(r[key] ?? "")))].filter(Boolean).sort();
      sel.innerHTML = '<option value="">all</option>'
        + vals.map((v) => `<option value="${v}">${v}</option>`).join("");
    };
    fill("speaker", "speaker");
    fill("set", "set");
    draw();

    // Scoring is the slow half, so the charts render first and the heat map
    // fills in behind them rather than holding up the page.
    try {
      scored = await api.classify();
    } catch {
      scored = { vowels: [], tokens: [], accuracy: 0, confusion: {}, n: 0 };
    }
    draw();
  }

  $("speaker").addEventListener("change", draw);
  $("set").addEventListener("change", draw);
  void load();

  return () => {};
}
