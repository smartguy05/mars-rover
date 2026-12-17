// Autopilot leg simulator: drives the game's own planner (src/rover/autopilot.ts)
// and kinematic controller (src/rover/controller.ts) over a mission's real
// heightfield in Node, at the game's fixed 1/60 s step, with no browser and no
// renderer. A 12 km drive simulates in a second or two. Run it through the
// launcher, which bundles this file with esbuild:
//
//   node tools/sim_legs.mjs <mission> [legs] [--max N] [--min-m M] [--json FILE]
//
// legs: chains of stop ids, "a,b,c;d,e" (each chain starts at its first stop and
// drives on from wherever the previous leg ended). Without legs: one chain
// through the mission's in-bounds stops in file order, skipping stops less than
// --min-m (default 150 m) from the last one kept, at most --max legs (default 14).
//
// The vehicle comes from mission.json `vehicle` (src/rover/vehicles.ts); its
// model is a stub with the groups the controller moves (four suspension mounts
// → steer → wheel for a vehicle with suspension travel, six wheels otherwise),
// so the suspension and the wheel gaps run as in the game. Stops with a prop
// standing on them get the same arrival distance as in main.ts (the prop's
// reach + half wheelbase + 1.5 m).
//
// Per leg: result (arrived|cancelled|no-route|stuck|timeout), straight-line,
// first planned route and driven distance, simulated seconds, replans, stalls (back-ups),
// final distance to the stop, the largest |rover y − heightAt| and the largest
// wheel gap (rim above ground, m; suspension vehicles only).
import * as fs from 'fs';
import * as path from 'path';
import * as THREE from 'three';
import { decode } from 'fast-png';
import { Heightfield } from '../src/terrain/heightfield';
import { RoverController } from '../src/rover/controller';
import { Autopilot } from '../src/rover/autopilot';
import { vehicleSpec, type DriveParams } from '../src/rover/vehicles';
import { inBounds, lonLatToWorld, type TerrainMeta } from '../src/world/coords';
import { KEEP_OUT_M } from '../src/world/props';
import type { RoverModel } from '../src/rover/model';

const ROOT = process.env.SIM_ROOT ?? process.cwd();
const VISIT_RADIUS_M = 10; // main.ts
const DT = 1 / 60;
const LEG_LIMIT_S = 1800;

function args() {
  const a = process.argv.slice(2);
  const opt: { mission?: string; legs?: string; max: number; minM: number; json?: string } = { max: 14, minM: 150 };
  for (let i = 0; i < a.length; i++) {
    if (a[i] === '--max') opt.max = +a[++i];
    else if (a[i] === '--min-m') opt.minM = +a[++i];
    else if (a[i] === '--json') opt.json = a[++i];
    else if (!opt.mission) opt.mission = a[i];
    else opt.legs = a[i];
  }
  if (!opt.mission) {
    console.error('usage: node tools/sim_legs.mjs <mission> [a,b,c;d,e] [--max N] [--min-m M] [--json FILE]');
    process.exit(2);
  }
  return opt;
}

function stubModel(drive: DriveParams): RoverModel {
  const root = new THREE.Group();
  const wheels: THREE.Object3D[] = [];
  const front: THREE.Object3D[] = [];
  const rear: THREE.Object3D[] = [];
  if (drive.suspensionTravelM > 0) {
    const mounts: THREE.Object3D[] = [];
    // FL FR RL RR, as RoverModel.suspension expects; forward is −Z
    for (const [sx, sz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) {
      const mount = new THREE.Group();
      mount.position.set(sx * drive.footX, drive.wheelRadius, sz * drive.footZ);
      const steer = new THREE.Group();
      const wheel = new THREE.Group();
      steer.add(wheel);
      mount.add(steer);
      root.add(mount);
      mounts.push(mount);
      wheels.push(wheel);
      (sz < 0 ? front : rear).push(steer);
    }
    const fourWheel = drive.steer.kind === 'four-wheel';
    return { root, wheels, frontWheels: front, rearWheels: fourWheel ? rear : undefined, wheelSpinSign: -1, suspension: mounts };
  }
  for (let i = 0; i < 6; i++) {
    const w = new THREE.Group();
    root.add(w);
    wheels.push(w);
    if (i < 2) front.push(w);
  }
  return { root, wheels, frontWheels: front, wheelSpinSign: -1 };
}

const opt = args();
const dir = path.join(ROOT, 'public/missions', opt.mission!);
const read = (p: string) => fs.readFileSync(path.join(dir, p));
const mission = JSON.parse(read('mission.json').toString());
const meta: TerrainMeta = JSON.parse(read('terrain/meta.json').toString());
const spec = vehicleSpec(mission.vehicle ?? 'perseverance');
const drive = spec.drive;

const stops: { rmc: string; x: number; z: number }[] = [];
for (const f of JSON.parse(read('data/waypoints.json').toString()).features) {
  const { x, z } = lonLatToWorld(meta, f.properties.lon, f.properties.lat);
  if (inBounds(meta, x, z)) stops.push({ rmc: String(f.properties.RMC), x, z });
}
const byRmc = new Map(stops.map((s) => [s.rmc, s]));

// main.ts: arriveM for stops with a prop standing on their point
const keep = new Map<string, number>();
if (mission.props) {
  const file = JSON.parse(read(mission.props).toString());
  for (const p of file.props ?? []) {
    const k = KEEP_OUT_M[p.type as keyof typeof KEEP_OUT_M] ?? 0;
    if (p.stop && !p.offset && k > 0 && byRmc.has(p.stop)) keep.set(p.stop, Math.max(keep.get(p.stop) ?? 0, k));
  }
}

let chains: string[][];
if (opt.legs) {
  chains = opt.legs.split(';').map((c) => c.split(',').map((s) => s.trim()).filter(Boolean));
  for (const c of chains) for (const r of c) if (!byRmc.has(r)) throw new Error(`unknown or out-of-bounds stop ${r}`);
} else {
  const chain = [stops[0].rmc];
  let last = stops[0];
  for (const s of stops.slice(1)) {
    if (chain.length > opt.max) break;
    if (Math.hypot(s.x - last.x, s.z - last.z) < opt.minM) continue;
    chain.push(s.rmc);
    last = s;
  }
  chains = [chain];
}

const png = decode(read('terrain/height_full.png'));
const field = new Heightfield(meta, png.data as Uint16Array, png.width, png.height);
const autopilot = new Autopilot(field, meta, VISIT_RADIUS_M);

console.log(`${opt.mission}: vehicle ${spec.id}, ${stops.length} stops in bounds, ${chains.reduce((n, c) => n + c.length - 1, 0)} legs`);
const out: Record<string, unknown>[] = [];
const t0 = Date.now();
for (const chain of chains) {
  let from = byRmc.get(chain[0])!;
  let pos = { x: from.x, z: from.z };
  for (const rmc of chain.slice(1)) {
    const w = byRmc.get(rmc)!;
    const rover = new RoverController(stubModel(drive), field, meta, pos.x, pos.z, drive);
    rover.heading = Math.atan2(-(w.x - pos.x), -(w.z - pos.z));
    rover.update(0);
    const inp = { throttle: 0, steer: 0 };
    const k = keep.get(rmc);
    const arriveM = k ? k + drive.footZ + 1.5 : undefined;
    const wall = Date.now();
    autopilot.start({ rmc, label: rmc, x: w.x, z: w.z, arriveM }, rover.position.x, rover.position.z);
    let t = 0;
    let replans = 0;
    let stalls = 0;
    let prev = autopilot.state;
    let prevThrottle = 0;
    let maxYErr = 0;
    let maxGap = 0;
    let routeM = 0; // the first plan's length (replans replace it)
    while (autopilot.active && t < LEG_LIMIT_S) {
      autopilot.tick(4);
      autopilot.drive(rover.position.x, rover.position.z, rover.heading, rover.speed, DT, inp);
      rover.input.throttle = inp.throttle;
      rover.input.steer = inp.steer;
      rover.update(DT);
      t += DT;
      if (autopilot.state === 'planning' && prev === 'driving') replans++;
      if (inp.throttle < 0 && prevThrottle >= 0) stalls++; // the autopilot only reverses to back out of a stall
      prevThrottle = inp.throttle;
      if (!routeM && autopilot.state === 'driving') routeM = autopilot.routeM;
      prev = autopilot.state;
      maxYErr = Math.max(maxYErr, Math.abs(rover.position.y - field.heightAt(rover.position.x, rover.position.z)));
      if (drive.suspensionTravelM > 0 && autopilot.state === 'driving') for (const g of rover.wheelGaps()) maxGap = Math.max(maxGap, g);
    }
    const res = {
      leg: `${from.rmc} -> ${rmc}`,
      result: autopilot.active ? 'timeout' : autopilot.lastResult,
      straightM: Math.round(Math.hypot(w.x - pos.x, w.z - pos.z)),
      routeM: Math.round(routeM),
      drivenM: Math.round(rover.odometerM),
      simS: Math.round(t),
      replans,
      stalls,
      endDistM: +Math.hypot(rover.position.x - w.x, rover.position.z - w.z).toFixed(1),
      arriveM: arriveM !== undefined ? +arriveM.toFixed(2) : null,
      maxYErrM: +maxYErr.toFixed(3),
      maxGapM: drive.suspensionTravelM > 0 ? +maxGap.toFixed(3) : null,
      wallMs: Date.now() - wall,
    };
    if (autopilot.active) autopilot.cancel();
    out.push(res);
    console.log(JSON.stringify(res));
    pos = { x: rover.position.x, z: rover.position.z };
    from = w;
  }
}
const arrived = out.filter((r) => r.result === 'arrived').length;
console.log(`${arrived}/${out.length} arrived, ${((Date.now() - t0) / 1000).toFixed(1)} s`);
if (opt.json) fs.writeFileSync(opt.json, JSON.stringify({ mission: opt.mission, vehicle: spec.id, legs: out }, null, 1));
