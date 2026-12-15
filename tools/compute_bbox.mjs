#!/usr/bin/env node
// Compute the playable-region bounding box from Perseverance's real waypoints.
// Output: work/bbox.json with CRS-meter bounds (equirectangular, Mars 2000 sphere)
// snapped to whole 256 m chunks so the terrain chunk grid tiles it exactly.
// Mirrors src/world/coords.ts: x = radians(lon) * R * cos(lat_ts), y = radians(lat) * R,
// where the game reads R and lat_ts from meta.json (`radius_m`, `lat_ts_deg`) and
// defaults to the values below when they are absent, as they are for Jezero.

import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';

const R_MARS = 3396190; // Mars 2000 sphere radius (m), matches the USGS DTM CRS
const LAT_TS_DEG = 0; // standard parallel of the USGS DTM CRS (latTs0)
const WAYPOINTS = 'public/missions/jezero/data/waypoints.json';
const CHUNK_M = 256;
const PAD_M = 300;
const SOL_MIN = 13;
const SOL_MAX = 708; // landing through delta-front arrival

const toMetersX = (lonDeg) => (lonDeg * Math.PI / 180) * R_MARS * Math.cos((LAT_TS_DEG * Math.PI) / 180);
const toMetersY = (latDeg) => (latDeg * Math.PI / 180) * R_MARS;

const geojson = JSON.parse(readFileSync(WAYPOINTS, 'utf8'));
const early = geojson.features.filter(
  (f) => f.properties.sol >= SOL_MIN && f.properties.sol <= SOL_MAX,
);
if (early.length === 0) throw new Error('no waypoints in sol range');

const xs = early.map((f) => toMetersX(f.properties.lon));
const ys = early.map((f) => toMetersY(f.properties.lat));

let ulx = Math.min(...xs) - PAD_M;
let uly = Math.max(...ys) + PAD_M;
const widthM = Math.ceil((Math.max(...xs) + PAD_M - ulx) / CHUNK_M) * CHUNK_M;
const heightM = Math.ceil((uly - (Math.min(...ys) - PAD_M)) / CHUNK_M) * CHUNK_M;
ulx = Math.floor(ulx);
uly = Math.ceil(uly);

const bbox = {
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

mkdirSync('work', { recursive: true });
writeFileSync('work/bbox.json', JSON.stringify(bbox, null, 2));
console.log(JSON.stringify(bbox, null, 2));
