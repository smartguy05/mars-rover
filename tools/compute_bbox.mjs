#!/usr/bin/env node
// Compute a mission's playable-region bounding box, snapped to whole 256 m chunks
// so the terrain chunk grid tiles it exactly. Settings come from the mission
// definition (tools/missions/<id>.sh, exported by tools/preprocess.sh):
//
//   BBOX_MODE=waypoints  around the mission's real waypoints (WAYPOINTS, SOL_MIN..SOL_MAX, PAD_M)
//   BBOX_MODE=box        a fixed CHUNKS_X x CHUNKS_Y box whose NW corner is BOX_WEST_M east and
//                        BOX_NORTH_M north of (BOX_ANCHOR_LON, BOX_ANCHOR_LAT)
//
// Output: $WORK/bbox.json with CRS-metre bounds. Mirrors src/world/coords.ts:
// x = radians(lon) * R * cos(lat_ts), y = radians(lat) * R, with R = RADIUS_M and
// lat_ts = LAT_TS_DEG (the game reads them from meta.json `radius_m`/`lat_ts_deg`,
// defaulting to the Mars 2000 sphere, R = 3396190 m, lat_ts 0, when absent).
//
//   node tools/compute_bbox.mjs            (env from preprocess.sh)

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';

const env = (k, d) => {
  const v = process.env[k] ?? d;
  if (v === undefined) throw new Error(`${k} is not set (run through tools/preprocess.sh <mission>)`);
  return v;
};
const R = Number(env('RADIUS_M', '3396190'));
const LAT_TS_DEG = Number(env('LAT_TS_DEG', '0'));
const CHUNK_M = Number(env('CHUNK_M', '256'));
const WORK = env('WORK', 'work');
const MODE = env('BBOX_MODE', 'waypoints');

const toMetersX = (lonDeg) => (lonDeg * Math.PI / 180) * R * Math.cos((LAT_TS_DEG * Math.PI) / 180);
const toMetersY = (latDeg) => (latDeg * Math.PI / 180) * R;

let bbox;
if (MODE === 'waypoints') {
  const PAD_M = Number(env('PAD_M'));
  const SOL_MIN = Number(env('SOL_MIN'));
  const SOL_MAX = Number(env('SOL_MAX'));
  const geojson = JSON.parse(readFileSync(env('WAYPOINTS'), 'utf8'));
  const early = geojson.features.filter((f) => f.properties.sol >= SOL_MIN && f.properties.sol <= SOL_MAX);
  if (early.length === 0) throw new Error('no waypoints in sol range');
  const xs = early.map((f) => toMetersX(f.properties.lon));
  const ys = early.map((f) => toMetersY(f.properties.lat));
  let ulx = Math.min(...xs) - PAD_M;
  let uly = Math.max(...ys) + PAD_M;
  const widthM = Math.ceil((Math.max(...xs) + PAD_M - ulx) / CHUNK_M) * CHUNK_M;
  const heightM = Math.ceil((uly - (Math.min(...ys) - PAD_M)) / CHUNK_M) * CHUNK_M;
  ulx = Math.floor(ulx);
  uly = Math.ceil(uly);
  bbox = {
    ulx,
    uly,
    lrx: ulx + widthM,
    lry: uly - heightM,
    width_m: widthM,
    height_m: heightM,
    chunk_m: CHUNK_M,
    chunks_x: widthM / CHUNK_M,
    chunks_y: heightM / CHUNK_M,
    sol_min: SOL_MIN,
    sol_max: SOL_MAX,
    waypoints_in_range: early.length,
  };
} else if (MODE === 'box') {
  const cx = Number(env('CHUNKS_X'));
  const cy = Number(env('CHUNKS_Y'));
  const ulx = Math.floor(toMetersX(Number(env('BOX_ANCHOR_LON'))) + Number(env('BOX_WEST_M')));
  const uly = Math.ceil(toMetersY(Number(env('BOX_ANCHOR_LAT'))) + Number(env('BOX_NORTH_M')));
  bbox = {
    ulx,
    uly,
    lrx: ulx + cx * CHUNK_M,
    lry: uly - cy * CHUNK_M,
    width_m: cx * CHUNK_M,
    height_m: cy * CHUNK_M,
    chunk_m: CHUNK_M,
    chunks_x: cx,
    chunks_y: cy,
  };
} else {
  throw new Error(`unknown BBOX_MODE ${MODE}`);
}

mkdirSync(WORK, { recursive: true });
writeFileSync(`${WORK}/bbox.json`, JSON.stringify(bbox, null, 2));
console.log(JSON.stringify(bbox, null, 2));
