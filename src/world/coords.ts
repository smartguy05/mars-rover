// The single coordinate contract shared by preprocessing outputs and the game.
//
// CRS: equirectangular projection on the Mars 2000 sphere (R = 3,396,190 m,
// standard parallel 0) — the CRS of the USGS Mars 2020 TRN mosaics.
//   x_crs = radians(lon) * R,  y_crs = radians(lat) * R
// World space (Three.js): origin at the region's NW corner from meta.json,
//   worldX = x_crs - origin_x   (east, meters)
//   worldZ = origin_y - y_crs   (south, meters)
//   worldY = elevation - z_min  (up, meters)

export const R_MARS = 3396190;

export interface TerrainMeta {
  crs: string;
  origin_x: number;
  origin_y: number;
  width_m: number;
  height_m: number;
  chunk_m: number;
  chunks_x: number;
  chunks_y: number;
  z_min: number;
  z_max: number;
  height_res_m: number;
  tex_tile_px: number;
  tex_m_per_px: number;
  source: string;
  sol_range: [number, number];
}

const DEG = Math.PI / 180;

export function lonLatToWorld(meta: TerrainMeta, lon: number, lat: number): { x: number; z: number } {
  return {
    x: lon * DEG * R_MARS - meta.origin_x,
    z: meta.origin_y - lat * DEG * R_MARS,
  };
}

export function inBounds(meta: TerrainMeta, x: number, z: number, margin = 0): boolean {
  return x >= margin && z >= margin && x <= meta.width_m - margin && z <= meta.height_m - margin;
}

export async function loadMeta(): Promise<TerrainMeta> {
  const res = await fetch('/assets/terrain/meta.json');
  if (!res.ok) throw new Error(`meta.json: ${res.status}`);
  return res.json();
}
