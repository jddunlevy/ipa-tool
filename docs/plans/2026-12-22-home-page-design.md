# Home Page Design Spec

> A design spec, not an implementation plan. The plan is written from this
> document afterwards.

**Goal:** One front door. A small page at `/` that names the two halves of the
tool and sends you into either, so neither the research console nor the learner
instrument has to pretend to be the entry point.

**Why now:** `/learn` was unreachable from `/` until a rail link was added on
2026-12-22, and the rail is the wrong place for it — the console was acting as
the front door for a thing that is not a console feature. With the tuner
landing in Phase 3b, `/learn` grows a second screen and the asymmetry gets
worse.

## The constraint that shapes this

CLAUDE.md: the console/learner split "is the point and must hold" — a learner
never sees an F-ratio or a flagged token. A single flat dashboard listing all
six destinations was considered and rejected for exactly this reason.

The home page lists **doors, not contents.** Naming the research console is not
showing research output, so a learner who lands on the home page sees a door
they have no reason to open rather than a number they would misread.

## Source data

### Verified before designing

- `web/index.html` → `src/main.ts` is the console: four tabs, hash-routed
  (`#check`, `#record`, `#features`, `#separation`), served at `/` by the
  `StaticFiles` mount at the bottom of `server/app.py`.
- `web/learn.html` → `src/learn/main.ts` is the learner shell, served at
  `/learn` by an explicit route **above** the mount.
- `vite.config.ts` already declares two entries under
  `build.rollupOptions.input`.
- `api.config()` returns `modelReady` and `sets`; `api.speakers()` returns every
  known speaker with its ceiling; `api.calibration(speaker)` returns
  `calibrated`, `row` and `maxFormant`.
- `speaker.ts` in the learner shell already persists the current speaker name.
- A route declared **after** the `StaticFiles` mount never matches. Routes are
  tried in declaration order and the mount is a catch-all.

### Decided during design

- New landing page at `/`; the console moves to `/console`.
- The home page shows live state, not just links.

## Architecture

Three entries instead of two. The console's entry file is renamed; its contents
and its `./tabs/` imports are untouched.

```
web/index.html     -> src/home.ts         NEW    the front door
web/console.html   -> src/console.ts      MOVED  was index.html -> src/main.ts
web/learn.html     -> src/learn/main.ts   unchanged
```

`src/main.ts` becomes `src/console.ts` rather than `src/console/main.ts`: the
file stays in `src/`, so every `./tabs/...` import keeps working untouched, and
CLAUDE.md's `src/tabs/` boundary — which the phase 3a done-check greps for —
does not move. The rename is a one-line change to the script tag.

`src/home.ts` is a single file. It has no tabs, no camera and no microphone,
which is most of why it can stay small.

### Serving

Add `@app.get("/console")` mirroring the existing `/learn` route, **above the
mount**. The mount then serves the new `index.html` at `/` with no extra route,
as it does today.

Both named routes exist for the same reason the `/learn` one does: Vite emits
`dist/console.html`, so the mount alone would answer only `/console.html` and a
bookmark to the tidier path would 404.

## What the page shows

```
┌──────────────────────────────────────┐
│  ┌───────┐                           │
│  │ i y u │  ipa-coach                │
│  │ e ø o │  front rounded vowels     │
│  │ ɛ œ ɔ │                           │
│  └───────┘                           │
│                                      │
│  ── learn                            │
│  ┌────────────────────────────────┐  │
│  │ → calibrate   jaxon · ready    │  │
│  │ → tuner       live mirror      │  │
│  └────────────────────────────────┘  │
│                                      │
│  ── research console                 │
│  ┌────────────────────────────────┐  │
│  │ → check · record · features    │  │
│  │ → separation                   │  │
│  └────────────────────────────────┘  │
│                                      │
│  ■ server ready · 9 vowels           │
└──────────────────────────────────────┘
```

Two sections, each a card of destination rows. Every row carries live state,
because a door that tells you what is behind it is worth more than a link:

| row | links to | state shown |
|---|---|---|
| calibrate | `/learn` | `<speaker> · ready` / `not calibrated` / `no speaker yet` |
| tuner | `/learn` | `live mirror`, or `needs calibration` and visibly inert |
| check, record, features, separation | `/console#<tab>` | — |
| footer | — | `server ready · N vowels`, or `model missing` |

The four console tabs are direct deep links, so the home page does not become a
place you pass through twice to reach the tab you wanted.

### State the page fetches

`api.config()` for `modelReady` and the vowel count; `speakerName()` from the
learner shell's existing storage; `api.calibration(speaker)` when there is one.
Three calls, all already built, none of them analysis.

If the server is unreachable the page still renders its links and says so in
the footer — a front door that fails closed because the backend is down is
worse than one that lets you try.

## Navigation back

- **Console → home:** the rail's `learn` link added on 2026-12-22 is replaced
  by a `home` link in the same position, same hairline-and-arrow treatment. The
  console is no longer the place you reach `/learn` from.
- **Learner → home:** one `home` link in the learner header. A learner may
  leave; the home page lists a door, not a finding.
- **Old hash bookmarks:** `/#separation` now lands on the home page with a
  stale hash. `home.ts` recognises the four known tab hashes and redirects to
  `/console#<tab>`, so existing bookmarks and the commands in CLAUDE.md keep
  working.

## House style

Unchanged, and this page is mostly furniture so it is almost all style:
monospace throughout, warm paper ground, square corners, `──` prefixes on the
two section heads, `→` on each row, rust for hover and active state only. The
brand block reuses the console rail's existing ASCII vowel box.

No new CSS concepts. The rows are the existing `nav-btn` shape; the cards are
the existing `card`.

## Testing

- Headless Chrome screenshot of `/`, checked against the house style.
- `/`, `/console`, `/console#separation` and `/learn` all return 200, and
  `/#separation` redirects to `/console#separation`.
- `npm run build` emits three HTML entries and exits 0.
- The console's four tabs still work from their new URL.
- `grep -rn "tabs/" web/src/learn/` still finds no import, and `src/home.ts`
  imports nothing from `src/tabs/` either.

## Done when

- `/` serves the home page; `/console` serves the console with all four tabs
  working; `/learn` is unchanged.
- The learn rows show real calibration state for the stored speaker.
- An old `/#separation` bookmark lands on the separation tab.
- Both deep links and the back-links work in all three directions.
- `npm run build` exits 0; all five headless Python checks print `[PASS]`.
- A screenshot matches the house style.

## Explicitly out of scope

- Any research output on the home page — token counts, F-ratios, session
  tables. Doors, not contents.
- A speaker switcher. The learner shell owns the speaker; a second place to
  change it is a second source of truth.
- Collapsing the console's four tabs into the home page.

## Depends on

The `tuner` row links to a screen that Phase 3b builds. Until then it reads
`not built yet` and is inert — the same honesty the current `renderReady`
placeholder shows, rather than a link to nothing.
