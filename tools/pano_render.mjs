#!/usr/bin/env node
// Stage 2 of the panorama bake: render the game world as an equirectangular
// "fill" image from each planned waypoint's mast-camera position.
//
// Usage: node tools/pano_render.mjs <dev-server-url> [--only rmc,rmc] [--width 4096] [--shard i/n] [--mission jezero]
//        [--plan work/pano/plan.json] [--out work/pano/render]
// Needs a running dev server (npm run dev) and Playwright with Chromium.
// Reads work/pano/plan.json, writes work/pano/render/<rmc>.jpg and <rmc>_mask.png.
// --shard i/n renders every n-th waypoint starting at i, so several copies can run side by side.
// A plan entry with its own `eye` ([east, up, south] metres above the ground point) is
// rendered from there instead of from the Navcam models in `frames` (the Apollo
// panoramas: tools/apollo_pano_stitch.py plan); its x/z default to the stop's
// position, moved by `offset` ([east, north] metres), and `rover` / `props` say
// whether the vehicle and the mission's props are drawn (default: rover yes, props yes).
import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const require = createRequire(import.meta.url);
const { chromium } = require('playwright');

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const work = path.join(root, 'work', 'pano');
const args = process.argv.slice(2);
const base = args[0];
if (!base || base.startsWith('--')) {
  console.error('usage: pano_render.mjs <dev-server-url> [--only a,b] [--width N] [--shard i/n] [--mission id]');
  process.exit(1);
}
const opt = (name, dflt) => (args.includes(name) ? args[args.indexOf(name) + 1] : dflt);
const only = opt('--only', null)?.split(',');
const width = Number(opt('--width', 4096));
const [shardI, shardN] = opt('--shard', '0/1').split('/').map(Number);
const mission = opt('--mission', 'jezero');
const outDir = path.resolve(opt('--out', path.join(work, 'render')));

const plan = JSON.parse(fs.readFileSync(path.resolve(opt('--plan', path.join(work, 'plan.json'))), 'utf8'));
fs.mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({
  args: ['--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
});
const page = await browser.newPage({ viewport: { width: 640, height: 360 } });
page.on('pageerror', (e) => console.error('page error:', e.message));
// Low preset: its single shadow map is centred on the rover, so shadows are
// correct in every direction of the 360 view (cascades only cover the chase camera)
await page.goto(`${base}/?mission=${encodeURIComponent(mission)}&test&q=low`);
await page.waitForFunction(() => window.__mars?.ready, null, { timeout: 600000 });
const stops = Object.fromEntries((await page.evaluate(() => window.__mars.waypoints())).map((w) => [w.rmc, w]));

let done = 0;
for (const [i, wp] of plan.entries()) {
  if (i % shardN !== shardI) continue;
  if (only && !only.includes(wp.rmc)) continue;
  const out = path.join(outDir, `${wp.out ?? wp.rmc}.jpg`);
  if (fs.existsSync(out) && !only) continue;
  let o;
  if (wp.eye) {
    const st = stops[wp.rmc];
    const [oe, on] = wp.offset ?? [0, 0];
    o = {
      x: (wp.x ?? st.x) + oe,
      z: (wp.z ?? st.z) - on,
      eye: wp.eye,
      heading: (-(wp.yaw ?? 0) * Math.PI) / 180,
      width,
      rover: wp.rover ?? true,
      props: wp.props ?? true,
      waitMs: 1200000,
      ...(wp.nearM ? { nearM: wp.nearM } : {}),
    };
  } else {
    // mean mast-camera position relative to the rover origin; site frame is (north, east, down)
    const n = wp.frames.length;
    const c = [0, 1, 2].map((i) => wp.frames.reduce((s, f) => s + f.model.C[i] - f.xyz[i], 0) / n);
    o = { x: wp.x, z: wp.z, eye: [c[1], -c[2], -c[0]], heading: (-(wp.yaw ?? 0) * Math.PI) / 180, width, rover: true };
  }
  const t0 = Date.now();
  const res = await page.evaluate((o) => window.__mars.bakeView(o), o);
  fs.writeFileSync(out, Buffer.from(res.color.split(',')[1], 'base64'));
  fs.writeFileSync(out.replace(/\.jpg$/, '_mask.png'), Buffer.from(res.mask.split(',')[1], 'base64'));
  console.log(`${++done} rendered ${wp.out ?? wp.rmc} (sol ${wp.sol}) at x ${o.x.toFixed(1)} z ${o.z.toFixed(1)} in ${((Date.now() - t0) / 1000).toFixed(0)} s`);
}
await browser.close();
