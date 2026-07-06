import type { TerrainMeta } from '../world/coords';
import { inBounds, lonLatToWorld } from '../world/coords';

// Perseverance's real end-of-drive waypoints (MMGIS localizations), converted
// to world space and filtered to the playable region.

export interface Waypoint {
  rmc: string;
  site: number;
  drive: number;
  sol: number;
  x: number;
  z: number;
  distTotalM: number;
  note: string;
}

export async function loadWaypoints(meta: TerrainMeta): Promise<Waypoint[]> {
  const res = await fetch('/data/waypoints.json');
  if (!res.ok) throw new Error(`waypoints.json: ${res.status}`);
  const geojson = await res.json();

  const out: Waypoint[] = [];
  for (const f of geojson.features) {
    const p = f.properties;
    const { x, z } = lonLatToWorld(meta, p.lon, p.lat);
    if (!inBounds(meta, x, z)) continue;
    out.push({
      rmc: p.RMC,
      site: p.site,
      drive: p.drive,
      sol: p.sol,
      x,
      z,
      distTotalM: p.dist_total_m,
      note: (p.Note ?? '').trim(),
    });
  }
  out.sort((a, b) => a.sol - b.sol);
  return out;
}

/** Nearest waypoint within `radius` meters of (x, z), or null. */
export function nearestWaypoint(
  waypoints: Waypoint[],
  x: number,
  z: number,
  radius: number,
): Waypoint | null {
  let best: Waypoint | null = null;
  let bestD = radius * radius;
  for (const w of waypoints) {
    const d = (w.x - x) ** 2 + (w.z - z) ** 2;
    if (d < bestD) {
      bestD = d;
      best = w;
    }
  }
  return best;
}
