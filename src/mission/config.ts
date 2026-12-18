// A mission is one playable site: its terrain, stops, photos and save slot all
// live under /missions/<id>/, described by /missions/<id>/mission.json. Nothing
// else in the game reads a fixed asset path — everything goes through
// `mission.asset()` (mission files) or the shared folders (/vehicles/, /assets/).
//
// This module must stay free of Three.js: the landing page imports its types.

import type { MissionText } from './wording';

export type BodyId = 'mars' | 'moon';
export type PhotoProviderId = 'mars-raw-api' | 'static';

export interface MissionConfig {
  id: string;
  title: string;
  body: BodyId;
  /**
   * Where a fresh game starts (degrees on the body's sphere) and, optionally,
   * the compass direction the rover faces there (default: north).
   */
  spawn: { lon: number; lat: number; headingDeg?: number };
  /**
   * Sun direction the orbital imagery was photographed under (compass azimuth,
   * elevation above the horizon, degrees). The engine's sun must agree with it.
   */
  sun: { azimuthDeg: number; elevationDeg: number };
  /**
   * Camera exposure, a factor on scene light before the tone curve (default 1).
   * Moon only (SurfaceProfile.exposure): a site under a high sun renders hotter
   * than one under a low sun, since the orthophoto stretch maps both to the
   * same grey range and the engine's sun lights it again.
   */
  exposure?: number;
  /** Vehicle id, a key of src/rover/vehicles.ts (`perseverance`, `lrv`). */
  vehicle: string;
  /** Per-mission variations of the vehicle (src/rover/vehicles.ts `VehicleOptions`), e.g. LRV equipment left off. */
  vehicleOptions?: { omit?: string[]; fit?: string[]; crew?: { commander: string; lmp: string; patch: string } };
  /** Mission clock: its unit label (SOL, EVA, …) and its value when a fresh game starts. */
  time: { unit: string; start: number };
  photos: PhotoProviderId;
  /** localStorage key for this mission's progress. */
  saveKey: string;
  /** Loading screen (title, first status line) and the browser tab's title. */
  loading: { title: string; status: string; tab: string };
  /** Start screen: heading, blurb (HTML) and data credits (HTML). */
  start: { title: string; blurb: string; credits: string };
  /** Static scenery left at the site (src/world/props.ts), a file in the mission folder; absent = none. */
  props?: string;
  /** Hardware fact cards (src/ui/factCard.ts): an absolute URL, e.g. /props/facts.json; absent = none. */
  facts?: string;
  /** Overrides for the in-game wording (src/mission/wording.ts); absent = the Mars wording. */
  text?: Partial<MissionText>;
}

export interface Mission extends MissionConfig {
  /** URL of a file inside this mission's folder, e.g. asset('terrain/meta.json'). */
  asset: (path: string) => string;
}

/** One card on the landing page (/missions/index.json). */
export interface MissionIndexEntry {
  id: string;
  title: string;
  blurb: string;
  thumbnail: string;
  /** Approximate download size, e.g. "220 MB". */
  size: string;
  body: BodyId;
}

export const DEFAULT_MISSION = 'jezero';

/** Mission ids are folder names; refuse anything that could escape /missions/. */
export function isMissionId(id: string): boolean {
  return /^[a-z0-9][a-z0-9_-]*$/.test(id);
}

export function missionAsset(id: string, path: string): string {
  return `/missions/${id}/${path.replace(/^\/+/, '')}`;
}

export async function loadMission(id: string): Promise<Mission> {
  if (!isMissionId(id)) throw new Error(`invalid mission id "${id}"`);
  const res = await fetch(missionAsset(id, 'mission.json'));
  // a dev/preview server answers a missing file with index.html, not a 404
  if (!res.ok || !(res.headers.get('content-type') ?? '').includes('json')) {
    throw new Error(`unknown mission "${id}"`);
  }
  const cfg = (await res.json()) as MissionConfig;
  if (cfg.id !== id) throw new Error(`mission.json id "${cfg.id}" does not match folder "${id}"`);
  return { ...cfg, asset: (path) => missionAsset(id, path) };
}
