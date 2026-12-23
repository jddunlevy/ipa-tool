// The IPA vowel quadrilateral, shaded by classifier confidence.
//
// The trapezoid's geometry lives in vowelspace.ts, shared with the learner's
// tuner so there is one definition rather than two that can drift.
//
// Why this and not a 3x3 grid: the geometry teaches the contrast. /y/ sits
// directly above /ø/ and beside /i/, so a learner reading the chart sees that
// the repair for /u/ -> /y/ is tongue position, not lip shape.

import { TRAPEZOID, BACK_X, frontX } from "./vowelspace";

const LEVEL = { close: 50, "close-mid": 250, "open-mid": 450, open: 650 };

// Column within a level: front unrounded, front rounded, back rounded. All ten
// French oral vowels, so every drawn level has a cell under its row head.
//
// /a/ is placed by phonological category - open, front, unrounded - not by its
// measured frontness, which normalises to 0.375 and would sit it mid-box. This
// chart is a schematic of the system; the tuner's chart is the measured one.
type Col = "fu" | "fr" | "br";
const PLACE: Record<string, [keyof typeof LEVEL, Col]> = {
  i: ["close", "fu"], y: ["close", "fr"], u: ["close", "br"],
  e: ["close-mid", "fu"], "ø": ["close-mid", "fr"], o: ["close-mid", "br"],
  "ɛ": ["open-mid", "fu"], "œ": ["open-mid", "fr"], "ɔ": ["open-mid", "br"],
  a: ["open", "fu"],
};

const CELL = 52;
const OFFSET = 36;   // unrounded sits left of its point, rounded right of it

const NS = "http://www.w3.org/2000/svg";
const el = <K extends keyof SVGElementTagNameMap>(
  name: K, attrs: Record<string, string | number> = {},
): SVGElementTagNameMap[K] => {
  const node = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  return node;
};

/** Paper -> rust. One accent, as the house style requires; the 0.7 exponent
 *  keeps small posteriors visible instead of vanishing into the ground. */
export function heat(t: number): string {
  const u = Math.pow(Math.max(0, Math.min(1, t)), 0.7);
  const a = [255, 253, 248], b = [168, 64, 47];
  return `rgb(${a.map((v, i) => Math.round(v + (b[i]! - v) * u)).join(",")})`;
}

export interface IpaChartData {
  probs: Record<string, number>;
  /** Shown in the readout; omit for an aggregate view with no single truth. */
  truth?: string;
  caption?: string;
}

export function ipaChart(host: HTMLElement, data: IpaChartData) {
  host.textContent = "";
  const { probs } = data;
  const ranked = Object.entries(probs).sort((a, b) => b[1] - a[1]);
  const top = ranked[0];
  const second = ranked[1];

  const svg = el("svg", {
    class: "chart", viewBox: "-70 -92 1090 812",
    role: "img", "aria-label": "IPA vowel chart shaded by classifier confidence",
  });

  svg.appendChild(el("path", {
    d: TRAPEZOID, fill: "none",
    stroke: "var(--rule-strong)", "stroke-width": 2,
  }));

  // Column heads above the box, clear of the top row of cells.
  for (const [text, x] of [["front", 100], ["central", 500], ["back", 900]] as const) {
    const t = el("text", { x, y: -46, "text-anchor": "middle", class: "ipa-ax" });
    t.textContent = text;
    svg.appendChild(t);
  }
  // Row heads track the slanting front edge rather than a fixed gutter.
  for (const [name, y] of Object.entries(LEVEL)) {
    const t = el("text", {
      x: frontX(y) - OFFSET - CELL / 2 - 16, y: y + 6,
      "text-anchor": "end", class: "ipa-ax",
    });
    t.textContent = name;
    svg.appendChild(t);
  }

  for (const [ipa, [row, col]] of Object.entries(PLACE)) {
    const y = LEVEL[row];
    const base = col === "br" ? BACK_X : frontX(y);
    const cx = base + (col === "fu" ? -OFFSET : OFFSET);
    // Absent from probs is not the same as scored zero. The classifier is
    // trained on the nine, so /a/ has no posterior at all - drawing it as
    // 0.00 would claim the model weighed it and rejected it. A dashed cell
    // with no number says "position in the system, not a class" instead.
    const scored = ipa in probs;
    const p = probs[ipa] ?? 0;
    const isTop = top?.[0] === ipa;
    const isTruth = data.truth === ipa;

    const cell = el("rect", {
      x: cx - CELL / 2, y: y - CELL / 2, width: CELL, height: CELL,
      fill: scored ? heat(p) : "none",
      stroke: isTop ? "var(--accent)" : p > 0.02 ? "var(--rule-strong)" : "var(--rule)",
      "stroke-width": isTop ? 2.5 : 1,
      ...(scored ? {} : { "stroke-dasharray": "3 3" }),
    });
    cell.addEventListener("mousemove", (ev) => showTip(
      `<div class="t-title">/${ipa}/</div><dl>` +
      (scored
        ? `<dt>confidence</dt><dd>${(p * 100).toFixed(1)}%</dd>` +
          `<dt>rank</dt><dd>${ranked.findIndex(([k]) => k === ipa) + 1} of ${ranked.length}</dd>`
        : "<dt>confidence</dt><dd>not a class</dd>" +
          "<dt>why</dt><dd>calibration corner</dd>") +
      (isTruth ? "<dt>this is</dt><dd>the recorded vowel</dd>" : "") +
      "</dl>", ev));
    cell.addEventListener("mouseleave", hideTip);
    svg.appendChild(cell);

    // The recorded vowel gets a tick below it, so a confident wrong answer is
    // visible as a gap between the ticked cell and the outlined one.
    if (isTruth) {
      const mark = el("text", {
        x: cx, y: y + CELL / 2 + 36, "text-anchor": "middle", class: "ipa-truth",
      });
      mark.textContent = "▲";
      svg.appendChild(mark);
    }

    const glyph = el("text", {
      x: cx, y, class: "ipa-glyph",
      fill: !scored ? "var(--faint)" : p > 0.5 ? "var(--surface)" : "var(--ink)",
    });
    glyph.textContent = ipa;
    svg.appendChild(glyph);

    if (scored) {
      const num = el("text", {
        x: cx, y: y + CELL / 2 + 19, "text-anchor": "middle", class: "ipa-num",
        fill: p >= 0.05 ? "var(--ink)" : "var(--faint)",
      });
      num.textContent = p.toFixed(2).replace(/^0/, "");
      svg.appendChild(num);
    }
  }

  // Readout parked in the open region, which /a/ shares but does not contest:
  // /a/ is front, so its cell spans x 438-490 and y 624-676 while this box is
  // y 463-579. Checked rather than eyeballed, because the two were drawn by
  // different rules and a collision here would be silent.
  const bx = 470, by = 505;
  svg.appendChild(el("rect", {
    x: bx - 14, y: by - 42, width: 440, height: 116, fill: "var(--surface)",
  }));
  svg.appendChild(el("line", {
    x1: bx, x2: bx + 410, y1: by - 22, y2: by - 22,
    stroke: "var(--rule)", "stroke-width": 1.5,
  }));
  const lines: [string, string][] = [
    ["predicted", top ? `/${top[0]}/  ${top[1].toFixed(2)}` : "–"],
    ["margin", top && second
      ? `+${(top[1] - second[1]).toFixed(2)} over /${second[0]}/` : "–"],
  ];
  if (data.truth) {
    lines.push(["recorded", `/${data.truth}/ — `
      + (data.truth === top?.[0] ? "matched" : "MISSED")]);
  }
  lines.forEach(([k, v], i) => {
    const a = el("text", { x: bx, y: by + i * 30, class: "ipa-rk" });
    a.textContent = k;
    svg.appendChild(a);
    const b = el("text", {
      x: bx + 150, y: by + i * 30, class: "ipa-rv",
      fill: v.includes("MISSED") ? "var(--accent)" : "var(--ink)",
    });
    b.textContent = v;
    svg.appendChild(b);
  });

  host.appendChild(svg);

  const ramp = document.createElement("div");
  ramp.className = "legend";
  ramp.innerHTML = "confidence "
    + [0, 0.25, 0.5, 0.75, 1].map((t) =>
      `<i style="background:${heat(t)};border:1px solid var(--rule)"></i>`).join("")
    + ' <span style="color:var(--faint)">0 → 1 &nbsp;·&nbsp; ▲ marks the recorded vowel</span>'
    + (data.caption ? ` <span style="color:var(--faint)">·&nbsp;${data.caption}</span>` : "");
  host.appendChild(ramp);
}

// Local tooltip, mirroring charts.ts rather than exporting its private one.
let tip: HTMLDivElement | null = null;
function showTip(html: string, ev: MouseEvent) {
  if (!tip) {
    tip = document.createElement("div");
    tip.className = "tooltip";
    document.body.appendChild(tip);
  }
  tip.innerHTML = html;
  tip.style.opacity = "1";
  const r = tip.getBoundingClientRect();
  tip.style.left = `${Math.min(ev.clientX + 14, window.innerWidth - r.width - 8)}px`;
  tip.style.top = `${Math.max(8, ev.clientY - r.height - 7)}px`;
}
function hideTip() { if (tip) tip.style.opacity = "0"; }
