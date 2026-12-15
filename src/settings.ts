// Graphics quality presets. Chosen once at boot (URL ?q=low|medium|high wins,
// then the saved choice, then High); switching presets saves and reloads,
// because shadow cascades and render targets are baked into compiled shaders.

export type QualityName = 'low' | 'medium' | 'high';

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
}

const PRESETS: Record<QualityName, Quality> = {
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
const isName = (s: string | null): s is QualityName => s === 'low' || s === 'medium' || s === 'high';

export function loadQuality(): Quality {
  const fromUrl = new URLSearchParams(location.search).get('q');
  if (isName(fromUrl)) return PRESETS[fromUrl];
  let saved: string | null = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {
    /* storage blocked — fall through to the default */
  }
  return PRESETS[isName(saved) ? saved : 'high'];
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

export function nextQuality(name: QualityName): QualityName {
  return name === 'low' ? 'medium' : name === 'medium' ? 'high' : 'low';
}
