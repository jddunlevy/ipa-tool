// Copy the tasks-vision wasm next to the app so the console runs offline.
// Loading it from a CDN would make a local research tool need the internet.
import { cp, mkdir } from "node:fs/promises";

const from = "node_modules/@mediapipe/tasks-vision/wasm";
const to = "public/wasm";
await mkdir("public", { recursive: true });
await cp(from, to, { recursive: true });
console.log(`copied ${from} -> ${to}`);
