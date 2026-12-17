// The single coordinate contract shared by preprocessing outputs and the game.
//
// CRS: equirectangular projection on the body's sphere, radius R and standard
// parallel lat_ts, both read from the mission's meta.json (`radius_m`,
// `lat_ts_deg`). When absent they default to the Mars 2000 sphere
// (R = 3,396,190 m, standard parallel 0) — the CRS of the USGS Mars 2020 TRN
// mosaics, which is what Jezero's meta.json was written for.
//   x_crs = radians(lon) * R * cos(lat_ts),  y_crs = radians(lat) * R
// World space (Three.js): origin at the region's NW corner from meta.json,
//   worldX = x_crs - origin_x   (east, meters)
//   worldZ = origin_y - y_crs   (south, meters)
//   worldY = elevation - z_min  (up, meters)

export const R_MARS = 3396190;
const LAT_TS_DEFAULT_DEG = 0;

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
  /** Sphere radius of the CRS, metres (default: Mars 2000, R_MARS). */
  radius_m?: number;
  /** Standard parallel of the equirectangular CRS, degrees (default 0). */
  lat_ts_deg?: number;
  /**
   * 'shared': each tile's outer texel centres sit on its chunk's edges, so neighbours
   * hold the same samples along a shared edge (tools/lroc_build.py TEX_EDGE); absent:
   * texel centres half a texel inside, as a plain cut of one big image.
   */
  tex_edge?: 'shared';
  /** Merged far-terrain textures (tools/far_tiles.py); drawn past the body's farTileDistM. */
  far_tiles?: { dir: string; group: number; px_per_chunk: number; groups: [number, number] };
  /** Coarse heightmap + texture of the surroundings, for the backdrop mesh (terrain/backdrop.ts). */
  backdrop?: BackdropMeta;
}

/** Sample (i, j) of the backdrop heightmap sits at world (world_x0 + (i + 0.5) res_m, world_z0 + (j + 0.5) res_m). */
export interface BackdropMeta {
  height: string;
  texture: string;
  world_x0: number;
  world_z0: number;
  width_m: number;
  height_m: number;
  res_m: number;
  samples: [number, number];
  /** Elevation range the 16-bit heights span (same datum as the terrain's z_min/z_max). */
  z_min: number;
  z_max: number;
}

const DEG = Math.PI / 180;

export function lonLatToWorld(meta: TerrainMeta, lon: number, lat: number): { x: number; z: number } {
  const r = meta.radius_m ?? R_MARS;
  const latTs = meta.lat_ts_deg ?? LAT_TS_DEFAULT_DEG;
  const kx = Math.cos(latTs * DEG); // exactly 1 at the default parallel, so Mars is bit-identical
  return {
    x: lon * DEG * r * kx - meta.origin_x,
    z: meta.origin_y - lat * DEG * r,
  };
}

export function inBounds(meta: TerrainMeta, x: number, z: number, margin = 0): boolean {
  return x >= margin && z >= margin && x <= meta.width_m - margin && z <= meta.height_m - margin;
}

export async function loadMeta(url: string): Promise<TerrainMeta> {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`meta.json: ${res.status}`);
  return res.json();
}
