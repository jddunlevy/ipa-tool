// Tab 3 - Features. Lists sessions, runs the authoritative Python extractor,
// and shows the resulting table. No extraction logic lives here.

import { api, type FeatureRow, type SessionInfo } from "../api";

const COLS: { key: string; label: string; dp: number }[] = [
  { key: "ipa", label: "vowel", dp: -1 },
  { key: "word", label: "word", dp: -1 },
  { key: "speaker", label: "speaker", dp: -1 },
  { key: "take", label: "take", dp: 0 },
  { key: "F1", label: "F1", dp: 0 },
  { key: "F2", label: "F2", dp: 0 },
  { key: "F3", label: "F3", dp: 0 },
  { key: "lip_wh_ratio", label: "w/h", dp: 2 },
  { key: "lip_width_norm", label: "width", dp: 2 },
  { key: "lip_aperture_norm", label: "aperture", dp: 2 },
  { key: "mouthPucker", label: "pucker", dp: 2 },
  { key: "mouthFunnel", label: "funnel", dp: 2 },
  { key: "jawOpen", label: "jawOpen", dp: 2 },
  { key: "n_frames_face", label: "frames", dp: 0 },
  { key: "audio_peak", label: "peak", dp: 3 },
];

export function renderFeatures(host: HTMLElement, onChanged: () => void): () => void {
  host.innerHTML = `
    <div class="page">
      <header>
        <h1>features</h1>
        <p>Extraction runs in Python — the same <code>extract_features.py</code> the CLI and the
           notebook use — so every number here is the one the analysis will see.</p>
      </header>
      <h2>sessions</h2>
      <div id="sessions"></div>
      <h2>extracted tokens <span class="muted" id="count"></span></h2>
      <div class="toolbar">
        <label class="field">filter
          <input type="text" id="filter" placeholder="vowel, word or speaker" style="width:210px" />
        </label>
      </div>
      <div class="table-wrap"><table>
        <thead><tr>${COLS.map((c) => `<th>${c.label}</th>`).join("")}</tr></thead>
        <tbody id="rows"></tbody>
      </table></div>
      <div class="empty" id="empty" hidden>nothing extracted yet — record a session, then extract</div>
    </div>`;

  const $ = <T extends HTMLElement>(id: string) => host.querySelector<T>(`#${id}`)!;
  let rows: FeatureRow[] = [];

  async function loadSessions() {
    const { sessions } = await api.sessions();
    $("sessions").innerHTML = sessions.length
      ? `<div class="table-wrap"><table><thead><tr>
           <th>session</th><th>speaker</th><th>tokens</th><th>vowels</th><th>source</th><th>features</th><th></th>
         </tr></thead><tbody>${sessions.map(sessionRow).join("")}</tbody></table></div>`
      : '<div class="empty">no sessions recorded yet</div>';

    host.querySelectorAll<HTMLButtonElement>("[data-extract]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const name = btn.dataset["extract"]!;
        btn.disabled = true; btn.textContent = "extracting";
        try {
          const res = await api.extract(name);
          btn.textContent = `${res.tokens} tokens`;
          await refresh();
          onChanged();
        } catch (err) {
          btn.textContent = "failed";
          alert(`Extraction failed: ${(err as Error).message}`);
        } finally {
          btn.disabled = false;
        }
      });
    });
  }

  const sessionRow = (s: SessionInfo) => `
    <tr>
      <td style="font-size:11px">${s.name}</td>
      <td>${s.speakers.join(", ")}</td>
      <td class="num">${s.tokens}</td>
      <td style="font-family:var(--mono)">${s.vowels.map((v) => `/${v}/`).join(" ")}</td>
      <td><span class="chip" style="color:var(--muted);border-color:var(--rule-strong)">${s.source.join("+")}</span></td>
      <td>${s.extracted
            ? '<span class="chip" style="color:var(--good);border-color:var(--good)">yes</span>'
            : '<span class="chip" style="color:var(--faint);border-color:var(--rule-strong)">no</span>'}</td>
      <td><button class="btn" data-extract="${s.name}">${s.extracted ? "re-extract" : "extract"}</button></td>
    </tr>`;

  function renderRows() {
    const q = ($("filter") as HTMLInputElement).value.trim().toLowerCase();
    const shown = q
      ? rows.filter((r) => ["ipa", "word", "speaker", "set"].some(
          (k) => String(r[k] ?? "").toLowerCase().includes(q)))
      : rows;
    $("count").textContent = shown.length ? `· ${shown.length}` : "";
    $("empty").hidden = rows.length > 0;
    $("rows").innerHTML = shown.map((r) => `<tr>${COLS.map((c) => {
      const v = r[c.key];
      if (v === null || v === undefined || v === "") return '<td class="num">–</td>';
      if (c.dp < 0) return `<td>${c.key === "ipa" ? `/${v}/` : v}</td>`;
      const n = Number(v);
      return `<td class="num">${Number.isFinite(n) ? n.toFixed(c.dp) : "–"}</td>`;
    }).join("")}</tr>`).join("");
  }

  async function refresh() {
    const { rows: r } = await api.features();
    rows = r;
    renderRows();
  }

  $("filter").addEventListener("input", renderRows);
  void loadSessions();
  void refresh();

  return () => {};
}
