// Graphics quality presets. Chosen once at boot (URL ?q=mobile|low|medium|high
// wins, then the saved choice, then Mobile on a touch device and High
// elsewhere); switching presets saves and reloads, because shadow cascades and
// render targets are baked into compiled shaders.

import { isTouchPrimary } from './platform';

export type QualityName = 'mobile' | 'low' | 'medium' | 'high';

/**
 * Limits on terrain texture memory, for the mobile preset only (the other
 * presets leave `terrain` unset and load tiles exactly as before).
 */
export interface TerrainLimits {
  /** chunk tiles wider than this are downsampled on load */
  maxChunkTilePx: number;
  /** the same for `tex_edge: "shared"` tiles (the Moon's); 0 = never resize those */
  maxSharedEdgeTilePx: number;
  /** merged far-group tiles wider than this are downsampled on load */
  maxFarTilePx: number;
  anisotropy: number;
  /** [LOD0, LOD1] switch distances, replacing the body's */
  lodDistM: [number, number];
  /** a far group's distance from the rover (replaces the body's) */
  farTileDistM: number;
  /** chunk tiles load for groups nearer than farTileDistM + this */
  texLoadMarginM: number;
  /** and are released again past farTileDistM + this */
  texDropMarginM: number;
  texConcurrency: number;
}

export interface Quality {
  name: QualityName;
  pixelRatioCap: number;
  msaa: number; // samples on the HDR scene target
  cascades: number; // 0 = one small shadow map that follows the rover
  shadowMapSize: number;
  shadowFar: number; // metres of shadow coverage from the camera
  bloom: boolean;
  ao: boolean;
  tracks: boolean;
  terrain?: TerrainLimits | null;
}

const PRESETS: Record<QualityName, Quality> = {
  // Phones and tablets: a fraction of the GPU memory and fill rate. The
  // distances keep farTileDistM (1280) beyond LOD2's switch (1024) plus the
  // far-group hysteresis, so a far group's merged mesh (LOD2 vertices) never
  // replaces chunks that would still be at LOD1. Jezero has no far groups, so
  // it keeps every tile (216 x 512^2 = ~290 MB); the Moon's are bounded by
  // the load and drop margins, and their 512 tiles drop to 384 (~300 MB with
  // the far tiles; at 512 it was ~450 MB). See chunkedTerrain.
  mobile: {
    name: 'mobile', pixelRatioCap: 1.5, msaa: 2, cascades: 0, shadowMapSize: 1024, shadowFar: 60,
    bloom: false, ao: false, tracks: true,
    terrain: {
      maxChunkTilePx: 512, maxSharedEdgeTilePx: 384, maxFarTilePx: 512, anisotropy: 4, lodDistM: [512, 1024],
      farTileDistM: 1280, texLoadMarginM: 256, texDropMarginM: 512, texConcurrency: 4,
    },
  },
  low: {
    name: 'low', pixelRatioCap: 1, msaa: 0, cascades: 0, shadowMapSize: 2048, shadowFar: 60,
    bloom: false, ao: false, tracks: true,
  },
  medium: {
    name: 'medium', pixelRatioCap: 1.5, msaa: 4, cascades: 2, shadowMapSize: 2048, shadowFar: 220,
    bloom: true, ao: false, tracks: true,
  },
  high: {
    name: 'high', pixelRatioCap: 2, msaa: 4, cascades: 3, shadowMapSize: 2048, shadowFar: 450,
    bloom: true, ao: true, tracks: true,
  },
};

const KEY = 'mars.quality';
const isName = (s: string | null): s is QualityName =>
  s === 'mobile' || s === 'low' || s === 'medium' || s === 'high';

export function loadQuality(): Quality {
  const fromUrl = new URLSearchParams(location.search).get('q');
  if (isName(fromUrl)) return PRESETS[fromUrl];
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {
    /* storage blocked — fall through to the default */
  }
  return PRESETS[isName(saved) ? saved : isTouchPrimary() ? 'mobile' : 'high'];
}

/** Persist a preset and reload into it (dropping any ?q= override). */
export function switchQuality(name: QualityName): void {
  try {
    localStorage.setItem(KEY, name);
  } catch {
    /* ignore */
  }
  const url = new URL(location.href);
  url.searchParams.delete('q');
  url.searchParams.delete('reset');
  location.href = url.toString();
}

/** The presets to offer. Mobile is for touch devices (or when it is already running). */
export function qualityChoices(current?: QualityName): { name: QualityName; label: string }[] {
  const all: { name: QualityName; label: string }[] = [
    { name: 'mobile', label: 'Mobile' },
    { name: 'low', label: 'Low' },
    { name: 'medium', label: 'Medium' },
    { name: 'high', label: 'High' },
  ];
  const cur = current ?? loadQuality().name;
  return all.filter((c) => c.name !== 'mobile' || isTouchPrimary() || cur === 'mobile');
}

export function nextQuality(name: QualityName): QualityName {
  if (name === 'mobile') return 'low';
  if (name === 'low') return 'medium';
  if (name === 'medium') return 'high';
  return isTouchPrimary() ? 'mobile' : 'low';
}

/** One step down, for recovering from a lost GL context; mobile is the floor. */
export function lowerQuality(name: QualityName): QualityName {
  return name === 'high' ? 'medium' : name === 'medium' ? 'low' : name === 'low' ? 'mobile' : 'mobile';
}
