#!/usr/bin/env node
// Regression snapshots: fixed poses per mission → stats, visible text and a
// screenshot per pose, plus the CLAUDE.md smoke test, written to one JSON file
// for before/after diffing.
//
//   node tools/regress.cjs <server-url> <mission> <out-dir> [--q low|medium|high] [--only name,name]
//   node tools/regress.cjs --compare <dir-before> <dir-after>
//
// Run it against `npm run build && npx vite preview` (read the port from its
// output), once on the baseline build and once on the change, then --compare:
// it lists every pose whose drawCalls/triangles or visible text differ and the
// share of pixels that changed in each screenshot (> 8 grey levels on any
// channel; the HUD's sensor grain stays under that). Moon poses wait for
// stats().texturesIdle, which takes minutes in the headless browser; some Moon
// poses vary in triangle count from run to run, so repeat a pose before
// calling a difference. Needs Playwright on the Node path (require('playwright')).
//
// A pose is { name, p: [x, z] (teleport; absent = spawn), t: [x, z] (aim the
// camera at this point; absent = cam as given), cam: { yawDeg, pitchDeg, dist } }.
// Or relative to a stop: { at: rmc, off: [dx, dz], look: rmc } (look = aim at that stop).
// The first poses of each mission are the ones the earlier ad-hoc regression
// runs used, so old results stay comparable.

const fs = require('fs');
const path = require('path');

const POSES = {
  jezero: [
    { name: 'spawn', cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    { name: 'p1500_1200', p: [1500, 1200], cam: { yawDeg: 40, pitchDeg: 15, dist: 20 } },
    { name: 'p3000_2000', p: [3000, 2000], cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
  ],
  apollo17: [
    { name: 'spawn', cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    { name: 'p8480_4120', p: [8480, 4120], cam: { yawDeg: 60, pitchDeg: 15, dist: 20 } },
    { name: 'p6000_3000', p: [6000, 3000], cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    { name: 'east_edge', p: [12230, 3000], t: [16000, 3000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'west_edge', p: [60, 4000], t: [-3000, 4000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'chunk_edge_far', p: [8000, 3072], t: [4000, 3072], cam: { pitchDeg: 25, dist: 14 } },
    { name: 'lm', at: 'eva1_lm', off: [22, -23], look: 'eva1_lm', cam: { pitchDeg: 12, dist: 12 } },
    { name: 'alsep', at: 'eva1_alsep', off: [14, -15], look: 'eva1_alsep', cam: { pitchDeg: 25, dist: 10 } },
  ],
  apollo15: [
    { name: 'spawn', cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    { name: 'p1700_1536', p: [1700, 1536], cam: { yawDeg: 60, pitchDeg: 15, dist: 20 } },
    { name: 'p3300_3000', p: [3300, 3000], cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    { name: 'rocks_plain', p: [3300, 3600], t: [3300, 7600], cam: { pitchDeg: 6, dist: 14 } },
    { name: 'east_edge', p: [6125, 2000], t: [9000, 2000], cam: { pitchDeg: 4, dist: 8 } },
    { name: 'east_plain', p: [4600, 2600], t: [9000, 2600], cam: { pitchDeg: 3, dist: 8 } },
    { name: 'chunk_edge', p: [1640, 1536], t: [0, 1536], cam: { pitchDeg: 8, dist: 12 } },
    { name: 'chunk_edge_far', p: [1700, 1536], t: [0, 1536], cam: { pitchDeg: 25, dist: 14 } },
    { name: 'lm', at: 'eva1_lm', off: [22, -23], look: 'eva1_lm', cam: { pitchDeg: 12, dist: 12 } },
    { name: 'alsep', at: 'eva1_alsep', off: [14, -15], look: 'eva1_alsep', cam: { pitchDeg: 25, dist: 10 } },
  ],
  apollo16: [
    { name: 'spawn', cam: { yawDeg: 0, pitchDeg: 12, dist: 12 } },
    // North Ray from its south rim (floor at x 2570, z 1508; rim ~570 m from it)
    { name: 'north_ray', p: [2600, 2085], t: [2570, 1508], cam: { pitchDeg: 10, dist: 12 } },
    { name: 'stone_mtn', p: [3300, 8600], t: [3300, 11776], cam: { pitchDeg: 6, dist: 14 } },
    { name: 'p1500_4000', p: [1500, 4000], cam: { yawDeg: 60, pitchDeg: 15, dist: 20 } },
    { name: 'west_edge', p: [60, 6000], t: [-3000, 6000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'east_edge', p: [5060, 6000], t: [8000, 6000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'north_edge', p: [2560, 60], t: [2560, -3000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'south_edge', p: [2560, 11716], t: [2560, 15000], cam: { pitchDeg: 8, dist: 14 } },
    { name: 'strip_seam', p: [900, 9500], t: [-2000, 9500], cam: { pitchDeg: 20, dist: 14 } },
    { name: 'chunk_edge_far', p: [3000, 6144], t: [0, 6144], cam: { pitchDeg: 25, dist: 14 } },
    { name: 'lm', at: 'eva1_lm', off: [22, -23], look: 'eva1_lm', cam: { pitchDeg: 12, dist: 12 } },
    { name: 'alsep', at: 'eva1_alsep', off: [14, -15], look: 'eva1_alsep', cam: { pitchDeg: 25, dist: 10 } },
  ],
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function run(base, mission, out, q, only) {
  const { chromium } = require('playwright');
  const poses = (POSES[mission] || POSES.apollo17.slice(0, 1)).filter((p) => !only || only.includes(p.name));
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 720 } })).newPage();
  const logs = [];
  const reqs = new Set();
  page.on('console', (m) => { if (m.type() === 'error') logs.push(`console: ${m.text()}`); });
  page.on('pageerror', (e) => logs.push(`pageerror: ${e.message}`));
  page.on('request', (r) => {
    const u = new URL(r.url());
    if (!u.protocol.startsWith('http')) return;
    reqs.add(u.host + u.pathname.split('/').slice(0, 4).join('/'));
  });
  const M = (f, a) => page.evaluate(f, a);
  const ready = () => page.waitForFunction(() => window.__mars && window.__mars.ready, null, { timeout: 20 * 60e3, polling: 1000 });
  const res = { mission, quality: q, poses: [] };

  // Jezero: a save under the pre-missions key must still load
  if (mission === 'jezero') {
    await page.goto(`${base}/no-such-page`);
    await M(() => localStorage.setItem('mars-save-v1', JSON.stringify({ visited: ['3_100'], points: 77, sol: 9, x: 2000, z: 1500, heading: 0.5, odometerM: 123 })));
    await page.goto(`${base}/?mission=${mission}&test&q=${q}`);
    await ready();
    res.loadedSave = { game: await M(() => window.__mars.game()), rover: await M(() => window.__mars.rover()) };
  }
  const t0 = Date.now();
  await page.goto(`${base}/?mission=${mission}&test&q=${q}&reset`);
  await ready();
  res.readyS = (Date.now() - t0) / 1000;

  const stops = await M(() => window.__mars.waypoints());
  const stop = (rmc) => { const w = stops.find((s) => s.rmc === rmc); if (!w) throw new Error(`no stop ${rmc}`); return [w.x, w.z]; };
  for (const pose0 of poses) {
    const pose = { ...pose0 };
    if (pose.at) { const [x, z] = stop(pose.at); pose.p = [x + (pose.off?.[0] ?? 0), z + (pose.off?.[1] ?? 0)]; }
    if (pose.look) pose.t = stop(pose.look);
    if (pose.p) {
      await M(([x, z]) => window.__mars.teleport(x, z), pose.p);
      await sleep(1500);
    }
    const cam = { yawDeg: 0, ...pose.cam };
    if (pose.t) {
      // yaw is measured from directly behind the rover, + toward its right
      const r = await M(() => window.__mars.rover());
      const facing = (-r.heading * 180) / Math.PI;
      const bearing = (Math.atan2(pose.t[0] - r.x, -(pose.t[1] - r.z)) * 180) / Math.PI;
      cam.yawDeg = +((((facing - bearing) % 360) + 540) % 360 - 180).toFixed(3);
    }
    await M((c) => window.__mars.setCamera(c), cam);
    await sleep(2000);
    await page.waitForFunction(() => window.__mars.stats().texturesIdle, null, { timeout: 30 * 60e3, polling: 2000 });
    await sleep(4000);
    const st = await M(() => window.__mars.stats());
    await page.screenshot({ path: path.join(out, `${pose.name}.png`) });
    const text = await M(() => document.body.innerText);
    const r = await M(() => window.__mars.rover());
    res.poses.push({ name: pose.name, pose, cam, drawCalls: st.drawCalls, triangles: st.triangles, text, rover: r });
    console.log(mission, pose.name, st.drawCalls, st.triangles);
  }

  // smoke test (CLAUDE.md): drive, stay on the ground
  await M(() => window.__mars.setCamera(null));
  const a0 = await M(() => window.__mars.rover());
  await M(() => window.__mars.setInput({ throttle: 1 }));
  let maxDy = 0;
  for (let k = 0; k < 16; k++) {
    await sleep(500);
    maxDy = Math.max(maxDy, await M(() => { const r = window.__mars.rover(); return Math.abs(r.y - window.__mars.heightAt(r.x, r.z)); }));
  }
  await M(() => window.__mars.setInput({ throttle: 0 }));
  res.smoke = await M((a) => { const r = window.__mars.rover(); return { movedM: Math.hypot(r.x - a.x, r.z - a.z), y: r.y, h: window.__mars.heightAt(r.x, r.z) }; }, a0);
  res.smoke.maxAbsDy = maxDy;
  res.waypoints = await M(() => window.__mars.waypoints().length);
  res.storageKeys = await M(() => Object.keys(localStorage).sort());
  res.logs = logs;
  res.requests = [...reqs].map((s) => s.replace(/^[^/]*/, '')).sort();
  fs.writeFileSync(path.join(out, 'res.json'), JSON.stringify(res, null, 1));
  console.log('smoke', JSON.stringify(res.smoke), 'errors', logs.length);
  await browser.close();
}

function pixelDiff(a, b) {
  const { decode } = require('fast-png');
  const A = decode(fs.readFileSync(a));
  const B = decode(fs.readFileSync(b));
  if (A.width !== B.width || A.height !== B.height) return { error: 'size differs' };
  const ca = A.channels;
  const cb = B.channels;
  let changed = 0;
  let maxD = 0;
  let sum = 0;
  const n = A.width * A.height;
  for (let i = 0; i < n; i++) {
    let d = 0;
    for (let c = 0; c < 3; c++) d = Math.max(d, Math.abs(A.data[i * ca + c] - B.data[i * cb + c]));
    if (d > 8) changed++;
    maxD = Math.max(maxD, d);
    sum += d;
  }
  return { changedPct: +((100 * changed) / n).toFixed(3), meanAbs: +(sum / n).toFixed(3), max: maxD };
}

function compare(da, db) {
  const A = JSON.parse(fs.readFileSync(path.join(da, 'res.json'), 'utf8'));
  const B = JSON.parse(fs.readFileSync(path.join(db, 'res.json'), 'utf8'));
  const out = { mission: B.mission, poses: [], same: true };
  for (const pb of B.poses) {
    const pa = A.poses.find((p) => p.name === pb.name);
    if (!pa) { out.poses.push({ name: pb.name, note: 'not in before' }); continue; }
    const row = {
      name: pb.name,
      drawCalls: [pa.drawCalls, pb.drawCalls],
      triangles: [pa.triangles, pb.triangles],
      textSame: pa.text === pb.text,
    };
    if (!row.textSame) row.text = [pa.text, pb.text];
    const ia = path.join(da, `${pb.name}.png`);
    const ib = path.join(db, `${pb.name}.png`);
    if (fs.existsSync(ia) && fs.existsSync(ib)) row.pixels = pixelDiff(ia, ib);
    if (pa.drawCalls !== pb.drawCalls || pa.triangles !== pb.triangles || !row.textSame) out.same = false;
    out.poses.push(row);
  }
  for (const k of ['smoke', 'loadedSave', 'waypoints', 'storageKeys', 'logs', 'requests']) {
    const a = JSON.stringify(A[k]);
    const b = JSON.stringify(B[k]);
    if (a !== b) out[k] = k === 'smoke' ? [A[k], B[k]] : { before: A[k], after: B[k] };
  }
  console.log(JSON.stringify(out, null, 1));
}

const args = process.argv.slice(2);
if (args[0] === '--compare') {
  compare(args[1], args[2]);
} else {
  const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
  const [base, mission, out] = args;
  if (!out) {
    console.error('usage: node tools/regress.cjs <server-url> <mission> <out-dir> [--q low] [--only a,b] | --compare <dir-a> <dir-b>');
    process.exit(2);
  }
  const only = opt('--only', null);
  run(base.replace(/\/$/, ''), mission, out, opt('--q', 'low'), only && only.split(',')).catch((e) => { console.error(e); process.exit(1); });
}
