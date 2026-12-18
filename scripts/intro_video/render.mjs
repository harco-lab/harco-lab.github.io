// Render the intro video: draw intro.html (photos fly in) or, with --flip,
// intro_flip.html (cards turn over in place) frame by frame in headless
// Chrome and encode the frames with ffmpeg.
//
// Usage:
//   node scripts/intro_video/render.mjs                  # writes harco_intro.mp4 here
//   node scripts/intro_video/render.mjs --flip           # writes harco_intro_flip.mp4 here
//   node scripts/intro_video/render.mjs [--flip] out.mp4
//   node scripts/intro_video/render.mjs [--flip] --stills 0.5,5.2,7.9 [outDir]
//
// Requires Node 22 or later, Google Chrome (set CHROME to its path if it is
// not in /Applications), ffmpeg, and a network connection for the Inter font.
// Re-run after rebuilding the homepage mosaic with scripts/build_hero_mosaic.py.
import { spawn } from "node:child_process";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, "..", "..");
const MOSAIC = join(ROOT, "images", "main_img", "hero_mosaic.jpg");
const LOGO = join(ROOT, "images", "common", "harco_logo_transparent.png");
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const FPS = 60;
const PORT = 9341;

const args = process.argv.slice(2);
const flip = args[0] === "--flip";
if (flip) args.shift();
const name = flip ? "intro_flip" : "intro";
const stills = args[0] === "--stills" ? args[1].split(",").map(Number) : null;
const out = resolve(stills ? args[2] || join(HERE, "stills") : args[0] || join(HERE, `harco_${name}.mp4`));

const profile = mkdtempSync(join(tmpdir(), "harco-intro-"));
const chrome = spawn(CHROME, [
  "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  "--hide-scrollbars", "--no-first-run", "--no-default-browser-check", "--disable-extensions",
  "--allow-file-access-from-files", "--force-device-scale-factor=1", "--mute-audio", "about:blank",
], { stdio: "ignore" });
const removeProfile = () => rmSync(profile, { recursive: true, force: true, maxRetries: 10, retryDelay: 100 });
// On an error, stop Chrome and clean up as well as an exit handler can
process.on("exit", () => {
  chrome.kill();
  try { removeProfile(); } catch {}
});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let version;
for (let i = 0; i < 50 && !version; i++) {
  try { version = await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); } catch { await sleep(200); }
}
if (!version) throw new Error(`Chrome did not start: ${CHROME}`);

const ws = new WebSocket(version.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener("open", r, { once: true }));
let nextId = 1;
const pending = new Map();
ws.addEventListener("message", (event) => {
  const msg = JSON.parse(event.data);
  if (msg.id && pending.has(msg.id)) {
    const { resolve, reject } = pending.get(msg.id);
    pending.delete(msg.id);
    msg.error ? reject(new Error(JSON.stringify(msg.error))) : resolve(msg.result);
  }
});
const send = (method, params = {}, sessionId) =>
  new Promise((resolve, reject) => {
    const id = nextId++;
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params, sessionId }));
  });
const evaluate = async (expression, sessionId) => {
  const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, sessionId);
  if (exceptionDetails) throw new Error(JSON.stringify(exceptionDetails));
  return result.value;
};

const { targetId } = await send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
await send("Page.enable", {}, sessionId);
await send("Emulation.setDeviceMetricsOverride", { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false }, sessionId);
const page = pathToFileURL(join(HERE, `${name}.html`));
page.search = new URLSearchParams({ mosaic: pathToFileURL(MOSAIC).href, logo: pathToFileURL(LOGO).href }).toString();
await send("Page.navigate", { url: page.href }, sessionId);
for (let i = 0; i < 100; i++) {
  if (await evaluate("typeof window.ready !== 'undefined'", sessionId)) break;
  await sleep(100);
}
await evaluate("window.ready.then(() => true)", sessionId);
const fontsLoaded = await evaluate(
  `['500 24px', '600 12px', '700 24px'].every((f) => document.fonts.check(f + ' "Inter"'))`, sessionId);
if (!fontsLoaded) throw new Error("The Inter font did not load: check the network connection");

async function frame(t) {
  await evaluate(`render(${t}); new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)))`, sessionId);
  const shot = await send("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width: 1920, height: 1080, scale: 1 } }, sessionId);
  return Buffer.from(shot.data, "base64");
}

if (stills) {
  mkdirSync(out, { recursive: true });
  for (const t of stills) writeFileSync(join(out, `t${t.toFixed(2)}.png`), await frame(t));
  console.log(`Wrote ${stills.length} stills to ${out}`);
} else {
  const duration = await evaluate("window.DURATION", sessionId);
  const ffmpeg = spawn("ffmpeg", [
    "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", String(FPS), "-c:v", "png", "-i", "-",
    "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", out,
  ], { stdio: ["pipe", "inherit", "inherit"] });
  const total = Math.round(duration * FPS);
  for (let i = 0; i < total; i++) {
    const png = await frame(i / FPS);
    if (!ffmpeg.stdin.write(png)) await new Promise((r) => ffmpeg.stdin.once("drain", r));
    if (i % FPS === 0) process.stdout.write(`${i / FPS}s `);
  }
  ffmpeg.stdin.end();
  const code = await new Promise((r) => ffmpeg.on("close", r));
  if (code !== 0) throw new Error(`ffmpeg exited with ${code}`);
  console.log(`\nWrote ${out}`);
}
ws.close();
chrome.kill();
await new Promise((r) => (chrome.exitCode !== null ? r() : chrome.once("exit", r)));
removeProfile();
process.exit(0);
