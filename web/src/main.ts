// App shell: four tabs, one at a time. Each tab returns its own teardown so the
// camera and microphone are always released when you navigate away.

import "./style.css";
import { api, type Config } from "./api";
import { renderCheck } from "./tabs/check";
import { renderRecord } from "./tabs/record";
import { renderFeatures } from "./tabs/features";
import { renderSeparation } from "./tabs/separation";

type Teardown = () => void;

const TABS = [
  { id: "check", label: "check", sub: "camera + mic" },
  { id: "record", label: "record", sub: "minimal sets" },
  { id: "features", label: "features", sub: "extract + table" },
  { id: "separation", label: "separation", sub: "do they split" },
] as const;
type TabId = (typeof TABS)[number]["id"];

const main = document.querySelector<HTMLElement>("#main")!;
const nav = document.querySelector<HTMLElement>("#nav")!;
const statusEl = document.querySelector<HTMLElement>("#status")!;

let cfg: Config | null = null;
let teardown: Teardown = () => {};
let current: TabId | null = null;

function setStatus(text: string, kind: "" | "ok" | "bad" = "") {
  statusEl.className = `status ${kind}`;
  statusEl.innerHTML = `<span class="dot"></span><span>${text}</span>`;
}

function show(id: TabId) {
  if (!cfg) return;
  teardown();
  teardown = () => {};
  current = id;
  for (const btn of nav.querySelectorAll("button")) {
    btn.setAttribute("aria-current", String(btn.dataset["tab"] === id));
  }
  if (location.hash.slice(1) !== id) location.hash = id;

  if (id === "check") teardown = renderCheck(main, cfg);
  else if (id === "record") teardown = renderRecord(main, cfg, () => { /* sessions refresh on visit */ });
  else if (id === "features") teardown = renderFeatures(main, () => {});
  else teardown = renderSeparation(main);
  main.scrollTop = 0;
}

nav.innerHTML = TABS.map((t, i) => `
  <button class="nav-btn" data-tab="${t.id}">
    <span class="idx">${i + 1}</span>
    <span>${t.label}<span class="sub">${t.sub}</span></span>
  </button>`).join("");
nav.querySelectorAll<HTMLButtonElement>("button").forEach((b) =>
  b.addEventListener("click", () => show(b.dataset["tab"] as TabId)));

window.addEventListener("hashchange", () => {
  const id = location.hash.slice(1) as TabId;
  if (id !== current && TABS.some((t) => t.id === id)) show(id);
});

async function boot() {
  try {
    cfg = await api.config();
    const vowels = Object.values(cfg.sets).flat().length;
    if (!cfg.modelReady) {
      setStatus("model missing", "bad");
      main.innerHTML = `<div class="page"><div class="card"><h1>model not downloaded</h1>
        <p>Run this once, then reload:</p>
        <pre style="background:var(--surface-2);padding:9px;border:1px solid var(--rule)">python research/scripts/fetch_models.py</pre>
        </div></div>`;
      return;
    }
    setStatus(`ready · ${vowels} vowels`, "ok");
    const initial = location.hash.slice(1) as TabId;
    show(TABS.some((t) => t.id === initial) ? initial : "check");
  } catch (err) {
    setStatus("server unreachable", "bad");
    main.innerHTML = `<div class="page"><div class="card"><h1>cannot reach the server</h1>
      <p>Start it with:</p>
      <pre style="background:var(--surface-2);padding:9px;border:1px solid var(--rule)">python research/server/app.py</pre>
      <p style="color:var(--faint)">${(err as Error).message}</p>
      </div></div>`;
  }
}

void boot();
