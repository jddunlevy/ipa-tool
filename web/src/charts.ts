// Hand-rolled SVG charts. Two forms only, each matched to its job:
//   - vowel space: identity (which vowel is which) -> scatter, categorical colour
//   - F-ratio:     magnitude (how much separation) -> horizontal bars
// Colour comes from the three validated categorical slots, one per minimal set.
// Shape and a direct label carry identity too, so nothing depends on colour
// alone.
//
// Square ends on every mark, matching the rest of the UI. The usual advice is
// a small radius on a bar's data-end; here the house style overrules it.

export const SET_COLOUR: Record<string, string> = {
  high: "var(--series-1)",
  "mid-closed": "var(--series-2)",
  "mid-open": "var(--series-3)",
};

// Position within a set: unrounded front / rounded front / back.
const SHAPE: Record<string, "circle" | "square" | "triangle"> = {
  i: "circle", y: "square", u: "triangle",
  e: "circle", "ø": "square", o: "triangle",
  "ɛ": "circle", "œ": "square", "ɔ": "triangle",
};

const NS = "http://www.w3.org/2000/svg";
const el = <K extends keyof SVGElementTagNameMap>(
  name: K, attrs: Record<string, string | number> = {},
): SVGElementTagNameMap[K] => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
};

let tip: HTMLDivElement | null = null;
function tooltip(): HTMLDivElement {
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "tooltip";
    document.body.appendChild(tip);
  }
  return tip;
}
function showTip(html: string, ev: MouseEvent) {
  const t = tooltip();
  t.innerHTML = html;
  t.style.opacity = "1";
  const pad = 14;
  const r = t.getBoundingClientRect();
  t.style.left = `${Math.min(ev.clientX + pad, window.innerWidth - r.width - 8)}px`;
  t.style.top = `${Math.max(8, ev.clientY - r.height - pad / 2)}px`;
}
function hideTip() { if (tip) tip.style.opacity = "0"; }

function marker(shape: string, x: number, y: number, r: number, fill: string) {
  if (shape === "square") {
    return el("rect", { x: x - r, y: y - r, width: r * 2, height: r * 2,
                        fill, class: "mark" });
  }
  if (shape === "triangle") {
    const h = r * 1.16;
    return el("polygon", {
      points: `${x},${y - h} ${x + r * 1.08},${y + h * 0.72} ${x - r * 1.08},${y + h * 0.72}`,
      fill, class: "mark",
    });
  }
  return el("circle", { cx: x, cy: y, r, fill, class: "mark" });
}

export interface Token {
  ipa: string; set: string; word: string; speaker: string;
  x: number; y: number;
}

/**
 * Scatter, with each axis flipped independently by the caller. For the vowel
 * chart that means flipping x only: SVG's y already grows downward, which is
 * exactly what F1 needs (close vowels at the top), while F2 has to descend
 * left-to-right to put front vowels on the left. Group means get the direct
 * label; individual tokens stay as small marks behind them.
 */
export function vowelChart(
  host: HTMLElement, tokens: Token[],
  opts: { xLabel: string; yLabel: string; invertX?: boolean; invertY?: boolean;
          xUnit?: string; yUnit?: string },
) {
  host.textContent = "";
  if (!tokens.length) {
    host.innerHTML = '<p class="empty">No tokens yet.</p>';
    return;
  }
  const W = 680, H = 460;
  const M = { t: 14, r: 18, b: 52, l: 66 };
  const iw = W - M.l - M.r, ih = H - M.t - M.b;

  const pad = (lo: number, hi: number) => {
    const d = (hi - lo) || Math.abs(hi) || 1;
    return [lo - d * 0.12, hi + d * 0.12] as const;
  };
  const [x0, x1] = pad(Math.min(...tokens.map((t) => t.x)), Math.max(...tokens.map((t) => t.x)));
  const [y0, y1] = pad(Math.min(...tokens.map((t) => t.y)), Math.max(...tokens.map((t) => t.y)));

  const sx = (v: number) => {
    const f = (v - x0) / (x1 - x0);
    return M.l + (opts.invertX ? 1 - f : f) * iw;
  };
  const sy = (v: number) => {
    const f = (v - y0) / (y1 - y0);
    return M.t + (opts.invertY ? 1 - f : f) * ih;
  };

  const svg = el("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`,
                          role: "img", "aria-label": opts.xLabel + " by " + opts.yLabel });

  const ticks = (lo: number, hi: number, n = 5) =>
    Array.from({ length: n }, (_, i) => lo + ((hi - lo) * i) / (n - 1));
  // Decimals from the span, not the magnitude: a 0-1 blendshape axis rounded to
  // integers collapses to "0 0 0 1 1".
  const fmtTick = (span: number) => {
    const dp = span >= 100 ? 0 : span >= 10 ? 1 : span >= 1 ? 2 : 3;
    return (v: number) => v.toFixed(dp);
  };
  const fx = fmtTick(Math.abs(x1 - x0));
  const fy = fmtTick(Math.abs(y1 - y0));

  for (const v of ticks(x0, x1)) {
    svg.appendChild(el("line", { class: "grid", x1: sx(v), x2: sx(v), y1: M.t, y2: M.t + ih }));
    const tx = el("text", { x: sx(v), y: M.t + ih + 17, "text-anchor": "middle", "font-size": 11 });
    tx.textContent = fx(v);
    svg.appendChild(tx);
  }
  for (const v of ticks(y0, y1)) {
    svg.appendChild(el("line", { class: "grid", y1: sy(v), y2: sy(v), x1: M.l, x2: M.l + iw }));
    const ty = el("text", { x: M.l - 9, y: sy(v) + 3.5, "text-anchor": "end", "font-size": 11 });
    ty.textContent = fy(v);
    svg.appendChild(ty);
  }
  svg.appendChild(el("line", { class: "axis-line", x1: M.l, x2: M.l + iw,
                               y1: M.t + ih, y2: M.t + ih }));
  svg.appendChild(el("line", { class: "axis-line", x1: M.l, x2: M.l, y1: M.t, y2: M.t + ih }));

  const xl = el("text", { x: M.l + iw / 2, y: H - 12, "text-anchor": "middle", "font-size": 11.5 });
  xl.textContent = opts.xLabel;
  svg.appendChild(xl);
  const yl = el("text", { x: 15, y: M.t + ih / 2, "text-anchor": "middle", "font-size": 11.5,
                          transform: `rotate(-90 15 ${M.t + ih / 2})` });
  yl.textContent = opts.yLabel;
  svg.appendChild(yl);

  // individual tokens
  for (const t of tokens) {
    const m = marker(SHAPE[t.ipa] ?? "circle", sx(t.x), sy(t.y), 5,
                     SET_COLOUR[t.set] ?? "var(--series-1)");
    m.setAttribute("opacity", "0.72");
    m.addEventListener("mousemove", (ev) => showTip(
      `<div class="t-title">/${t.ipa}/ &nbsp;${t.word}</div><dl>` +
      `<dt>${opts.xLabel.split(" ")[0]}</dt><dd>${t.x.toFixed(t.x > 50 ? 0 : 2)}${opts.xUnit ?? ""}</dd>` +
      `<dt>${opts.yLabel.split(" ")[0]}</dt><dd>${t.y.toFixed(t.y > 50 ? 0 : 2)}${opts.yUnit ?? ""}</dd>` +
      `<dt>speaker</dt><dd>${t.speaker}</dd></dl>`, ev as MouseEvent));
    m.addEventListener("mouseleave", hideTip);
    svg.appendChild(m);
  }

  // group means, direct-labelled
  const groups = new Map<string, Token[]>();
  for (const t of tokens) {
    const key = `${t.set}|${t.ipa}`;
    let bucket = groups.get(key);
    if (!bucket) { bucket = []; groups.set(key, bucket); }
    bucket.push(t);
  }
  for (const [key, g] of groups) {
    const [setName, ipa] = key.split("|") as [string, string];
    const mx = g.reduce((s, t) => s + t.x, 0) / g.length;
    const my = g.reduce((s, t) => s + t.y, 0) / g.length;
    const colour = SET_COLOUR[setName] ?? "var(--series-1)";
    const gx = sx(mx), gy = sy(my);
    svg.appendChild(el("rect", {
      x: gx - 15, y: gy - 10, width: 30, height: 20,
      fill: "var(--surface)", stroke: colour, "stroke-width": 1, opacity: 0.96,
    }));
    const lab = el("text", { x: gx, y: gy + 4, "text-anchor": "middle",
                             class: "vlabel", fill: colour });
    lab.textContent = `/${ipa}/`;
    svg.appendChild(lab);
  }

  host.appendChild(svg);
  host.appendChild(legend(Object.keys(SET_COLOUR).filter(
    (s) => tokens.some((t) => t.set === s))));
}

function legend(sets: string[]): HTMLElement {
  const box = document.createElement("div");
  box.className = "legend";

  box.innerHTML = sets.map((s) =>
    `<span><i style="background:${SET_COLOUR[s]}"></i>${s}</span>`).join("")
    + '<span style="color:var(--faint)">○ unrounded &nbsp; □ front rounded &nbsp; △ back</span>';
  return box;
}

/**
 * Grouped horizontal bars: magnitude per feature, one bar per minimal set.
 * A reference line at 1 marks "no separation at all", which is the number that
 * actually decides whether a feature is worth showing a learner.
 */
export function fRatioChart(
  host: HTMLElement, data: { feature: string; values: Record<string, number> }[],
  sets: string[],
) {
  host.textContent = "";
  if (!data.length) { host.innerHTML = '<p class="empty">Nothing to rank yet.</p>'; return; }

  const rowH = 15, gap = 2, groupPad = 13;
  const M = { t: 10, r: 54, b: 40, l: 126 };
  const bandH = sets.length * rowH + (sets.length - 1) * gap + groupPad;
  const W = 680, H = M.t + data.length * bandH + M.b;

  const max = Math.max(1.5, ...data.flatMap((d) => sets.map((s) => d.values[s] ?? 0)));
  const iw = W - M.l - M.r;
  const sx = (v: number) => (Math.max(0, v) / max) * iw;

  const svg = el("svg", { class: "chart", viewBox: `0 0 ${W} ${H}`,
                          role: "img", "aria-label": "F-ratio by feature and vowel set" });

  for (let i = 0; i <= 4; i++) {
    const v = (max * i) / 4;
    svg.appendChild(el("line", { class: "grid", x1: M.l + sx(v), x2: M.l + sx(v),
                                 y1: M.t, y2: H - M.b }));
    const t = el("text", { x: M.l + sx(v), y: H - M.b + 16, "text-anchor": "middle",
                           "font-size": 11 });
    t.textContent = v.toFixed(v < 10 ? 1 : 0);
    svg.appendChild(t);
  }

  data.forEach((d, gi) => {
    const top = M.t + gi * bandH;
    const name = el("text", { x: M.l - 9, y: top + bandH / 2 - 1, "text-anchor": "end",
                              "font-size": 11.5, fill: "var(--ink)" });
    name.textContent = d.feature;
    svg.appendChild(name);

    sets.forEach((s, si) => {
      const v = d.values[s] ?? 0;
      const y = top + si * (rowH + gap);
      const w = Math.max(sx(v), v > 0 ? 2 : 0);
      // `gap` keeps a 2px surface channel between adjacent bars.
      const bar = el("rect", {
        x: M.l, y, width: w, height: rowH,
        fill: SET_COLOUR[s] ?? "var(--series-1)",
      });
      bar.addEventListener("mousemove", (ev) => showTip(
        `<div class="t-title">${d.feature}</div><dl><dt>${s}</dt>` +
        `<dd>${v.toFixed(1)}</dd></dl>`, ev as MouseEvent));
      bar.addEventListener("mouseleave", hideTip);
      svg.appendChild(bar);
    });
  });

  // "no separation" reference
  const one = M.l + sx(1);
  svg.appendChild(el("line", { x1: one, x2: one, y1: M.t, y2: H - M.b,
                               stroke: "var(--rule-strong)", "stroke-width": 1,
                               "stroke-dasharray": "3 3" }));
  const cap = el("text", { x: M.l + iw / 2, y: H - 8, "text-anchor": "middle",
                           "font-size": 11.5 });
  cap.textContent = "F-ratio — between-vowel / within-vowel variance (1 = no separation)";
  svg.appendChild(cap);

  host.appendChild(svg);
  host.appendChild(legend(sets));
}

/** One-way ANOVA F: between-group variance over within-group variance. */
export function fRatio(groups: number[][]): number {
  const gs = groups.filter((g) => g.length > 1);
  if (gs.length < 2) return NaN;
  const all = gs.flat();
  const grand = all.reduce((a, b) => a + b, 0) / all.length;
  const k = gs.length, n = all.length;
  const mean = (g: number[]) => g.reduce((a, b) => a + b, 0) / g.length;
  const between = gs.reduce((s, g) => s + g.length * (mean(g) - grand) ** 2, 0) / (k - 1);
  const within = gs.reduce(
    (s, g) => s + g.reduce((t, v) => t + (v - mean(g)) ** 2, 0), 0) / (n - k);
  return within > 0 ? between / within : NaN;
}
