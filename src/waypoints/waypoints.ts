import type { TerrainMeta } from '../world/coords';
import { inBounds, lonLatToWorld } from '../world/coords';

// A mission's stops, converted to world space and filtered to the playable
// region. Jezero: Perseverance's real end-of-drive waypoints (MMGIS
// localizations; `rmc` is "site_drive", `sol` the sol). Other missions use the
// same GeoJSON shape with `rmc` as a generic stop id, `sol` as an ordering
// number (Apollo: the EVA) and a display `label`/`timeLabel` (src/mission/wording.ts).

export interface Waypoint {
  rmc: string;
  /** Mars only: the rover's site and drive counters at the stop */
  site?: number;
  drive?: number;
  /** ordering number: the sol on Mars, the EVA on Apollo */
  sol: number;
  /** display name, e.g. "Shorty" (absent on Mars) */
  label?: string;
  /** when/what the stop was, e.g. "EVA 2 · Station 4" (absent on Mars) */
  timeLabel?: string;
  x: number;
  z: number;
  distTotalM: number;
  note: string;
}

export async function loadWaypoints(meta: TerrainMeta, url: string): Promise<Waypoint[]> {
  const res = await fetch(url);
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
      distTotalM: p.dist_total_m ?? 0,
      note: (p.Note ?? '').trim(),
      ...(p.label ? { label: String(p.label) } : {}),
      ...(p.timeLabel ? { timeLabel: String(p.timeLabel) } : {}),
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
