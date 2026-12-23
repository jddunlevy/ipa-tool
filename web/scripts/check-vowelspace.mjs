// Absolute-orientation check for the vowel space geometry.
//
// Round-tripping place() through unplace() cannot catch an inverted axis: the
// inversion cancels. So every assertion here names a position on the drawn
// chart - top, bottom, front edge, back edge - and the round-trip is only a
// secondary arithmetic check.
//
// Target coordinates are targets_for("male") from targets.py. They are
// speaker-independent: the row is normalised by its own corners.

import { place, unplace, frontX, Y_CLOSE, Y_OPEN, BACK_X } from "../.check/vowelspace.js";

const T = {
  i: [0.0, 1.0],      y: [0.0, 0.7917],    u: [0.1429, 0.0],
  e: [0.1429, 0.9167], "ø": [0.2857, 0.5], o: [0.2857, 0.0417],
  "ɛ": [0.4286, 0.7083], "œ": [0.5714, 0.5], "ɔ": [0.7143, 0.1667],
};

let ok = true;
const near = (a, b, tol = 1e-9) => Math.abs(a - b) < tol;
const check = (name, good) => {
  ok = ok && Boolean(good);
  console.log(`  ${name.padEnd(46)} ${good ? "OK" : "<-- WRONG"}`);
};

const p = Object.fromEntries(
  Object.entries(T).map(([v, [h, f]]) => [v, place(h, f)]));

// Absolute corners. /i/ is the close front corner of the trapezoid itself.
check("/i/ sits on the top edge", near(p.i.y, Y_CLOSE));
check("/i/ sits on the front edge", near(p.i.x, frontX(Y_CLOSE)));
check("/u/ sits on the back edge", near(p.u.x, BACK_X));
check("height 1 reaches the bottom edge", near(place(1, 0).y, Y_OPEN));

// Orientation, stated as directions a reader could check on a screenshot.
check("front is left of back", p.i.x < p.u.x);
check("close is above open", p.i.y < p["ɔ"].y);
check("/ɔ/ is lower-right of /i/", p["ɔ"].x > p.i.x && p["ɔ"].y > p.i.y);
check("/e/ is below /i/", p.e.y > p.i.y);
check("/y/ is between /i/ and /u/", p.y.x > p.i.x && p.y.x < p.u.x);

// The trapezoid is not a rectangle: the front edge slants inward as the jaw
// opens, so an open front vowel must sit right of a close front vowel. A
// bilinear map over the bounding box gets this wrong and puts /u/ outside.
check("front edge slants inward with height",
      frontX(Y_OPEN) > frontX(Y_CLOSE));
check("fully-front at open is right of fully-front at close",
      place(1, 1).x > place(0, 1).x);
check("every target is inside the trapezoid",
      Object.values(p).every((q) => q.x >= frontX(q.y) - 1e-9 && q.x <= BACK_X + 1e-9));

// Not clamped: past your own corner must leave the shape.
check("height past 1 falls below the bottom edge", place(1.5, 0.5).y > Y_OPEN);
check("frontness past 1 passes the front edge",
      place(0.5, 1.5).x < frontX(place(0.5, 1.5).y));

// Secondary only - see the header.
let worst = 0;
for (const [h, f] of Object.values(T)) {
  const q = place(h, f);
  const back = unplace(q.x, q.y);
  worst = Math.max(worst, Math.abs(back.height - h), Math.abs(back.frontness - f));
}
check(`round-trip error ${worst.toExponential(1)} under 1e-9`, worst < 1e-9);

console.log(ok ? "\n[PASS] vowel space geometry validated"
               : "\n[FAIL] vowel space geometry wrong");
process.exit(ok ? 0 : 1);
