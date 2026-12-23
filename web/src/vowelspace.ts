// The IPA vowel quadrilateral's coordinate system.
//
// Shared by the console's chart and the learner's tuner so there is one
// geometry rather than two that can drift. The path is the one from Wikimedia
// Commons' Blank_vowel_trapezoid.svg, kept verbatim so every vowel sits at its
// true cardinal position:
//
//   M100,50 H900 V650 H500 z   M500,50 700,650   M233.333,250 H900   M366.667,450 H900
//
// Back edge vertical at x=900; front edge slanting inward as the jaw opens;
// four height levels evenly spaced in y. The two interior horizontals begin at
// x=233.333 and x=366.667, which is exactly where the front-edge formula lands
// at y=250 and y=450 - so the cell positions and the drawn chart cannot drift
// apart.

export const TRAPEZOID =
  "M100,50H900V650H500zM500,50 700,650M233.333,250H900M366.667,450H900";

export const Y_CLOSE = 50;
export const Y_OPEN = 650;
export const BACK_X = 900;

/** The front edge slants inward as the jaw opens. */
export const frontX = (y: number) => 100 + (400 / 600) * (y - Y_CLOSE);

export interface Point { x: number; y: number }

/** Normalised (height, frontness) -> chart coordinates.
 *
 * height    0 = as close as this speaker gets, 1 = as open as their /a/
 * frontness 0 = as back as their /u/,          1 = as front as their /i/
 *
 * x interpolates per row between the back edge and the front edge *at that
 * height*. The shape is a trapezoid, so a bilinear map over the bounding box
 * would place a back vowel outside it.
 *
 * SVG y grows downward, which is already what a height axis wants: close at
 * the top, open at the bottom. Inverting it turns the chart upside down.
 *
 * Deliberately not clamped, matching normalise() in targets.py - a speaker who
 * went past their own calibrated corner has produced real information, and
 * clamping would hide a mis-set Praat ceiling behind a plausible dot.
 */
export function place(height: number, frontness: number): Point {
  const y = Y_CLOSE + height * (Y_OPEN - Y_CLOSE);
  return { x: BACK_X + frontness * (frontX(y) - BACK_X), y };
}

/** The inverse of place(). Not a proof of its orientation - see
 *  scripts/check-vowelspace.mjs. */
export function unplace(x: number, y: number): { height: number; frontness: number } {
  const height = (y - Y_CLOSE) / (Y_OPEN - Y_CLOSE);
  return { height, frontness: (x - BACK_X) / (frontX(y) - BACK_X) };
}

/** The four height levels, at the y the drawn horizontals sit on.
 *
 * Deliberately unannotated: a `Record<string, number>` would erase the four
 * literal keys, and under noUncheckedIndexedAccess every `LEVEL[row]` would
 * then need a non-null assertion to say what the type already knows.
 */
export const LEVEL = {
  close: 50, "close-mid": 250, "open-mid": 450, open: 650,
};

const NS = "http://www.w3.org/2000/svg";

/** Row and column heads for the quadrilateral.
 *
 * Lives here rather than in either chart because both draw the same box and
 * two copies would drift - the same reason the geometry is here. The caller
 * appends them, so each chart keeps control of paint order.
 *
 * `gutter` is how far left of the front edge a row head sits. It differs per
 * chart: ipachart has a cell in the way, the tuner does not.
 *
 * Lowercase on purpose. These are category names, matching the app's voice
 * ("lips", "signal"); identifiers like F1 and jawOpen keep their case.
 */
export function axisLabels(gutter: number): SVGElement[] {
  const out: SVGElement[] = [];
  const text = (x: number, y: number, anchor: string, s: string) => {
    const t = document.createElementNS(NS, "text");
    t.setAttribute("x", String(x));
    t.setAttribute("y", String(y));
    t.setAttribute("text-anchor", anchor);
    t.setAttribute("class", "ipa-ax");
    t.textContent = s;
    out.push(t);
  };
  // Column heads above the box, clear of the top row.
  for (const [s, x] of [["front", 100], ["central", 500], ["back", 900]] as const) {
    text(x, -46, "middle", s);
  }
  // Row heads track the slanting front edge rather than a fixed gutter.
  // Cast because Object.entries has no overload for a literal-key-only type
  // and falls back to [string, any][], which would lose y's number-ness.
  for (const [name, y] of Object.entries(LEVEL) as [string, number][]) {
    text(frontX(y) - gutter, y + 6, "end", name);
  }
  return out;
}
