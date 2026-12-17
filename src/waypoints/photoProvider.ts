import type { PhotoProviderId } from '../mission/config';
import type { Waypoint } from './waypoints';

// Where a mission's stop photos come from. The photo browser (photoOverlay.ts)
// and the live panorama fallback (panorama.ts) only talk to this interface.
//   mars-raw-api: NASA's Perseverance raw-images API, queried live (photosApi.ts).
//                 Its image binaries have no CORS headers: DOM <img> only.
//   static:       a self-hosted data/photos.json per mission (staticPhotos.ts);
//                 a missing or empty file just means "no photos yet".

export interface RawPhoto {
  imageid: string;
  sol: number;
  site: number;
  drive: string;
  instrument: string;
  dateTakenUtc: string;
  small: string; // ~320px
  medium: string; // ~800px
  large: string; // ~1200px
  fullRes: string;
  pointing?: PhotoPointing;
  // Optional, for self-hosted mission photographs (staticPhotos.ts); the photo
  // browser shows them when present.
  /** Short caption. */
  caption?: string;
  /** Who took it, when known. */
  photographer?: string;
  /** 'colour' or 'bw' film. */
  film?: 'colour' | 'bw';
  /** Mission clock reading (Apollo: ground elapsed time, h:mm:ss); getApprox: inferred from neighbouring frames. */
  get?: string;
  getApprox?: boolean;
  /** Film magazine (Apollo). */
  magazine?: string;
  /** Tab key (static provider). */
  tab?: string;
  /** Page about this photo on its source's site (an outbound link, never loaded). */
  link?: string;
}

// Site frame: X north, Y east, Z down. mastAz is clockwise/east-positive from north.
export interface PhotoPointing {
  mastAz: number;
  mastEl: number;
  cameraVector: [number, number, number] | null;
  modelType: string; // 'CAHV' | 'CAHVOR' | 'CAHVORE' | ''
  A: [number, number, number] | null;
  H: [number, number, number] | null;
  V: [number, number, number] | null;
  subframe: { x: number; y: number; w: number; h: number } | null; // full-sensor px
  dimension: { w: number; h: number } | null; // delivered image px
  scaleFactor: number;
}

export interface PhotoResult {
  photos: RawPhoto[];
  joined: boolean; // true if filtered to this exact waypoint position
  /** Optional: why this stop has no photos (overrides the provider's `emptyNote`). */
  emptyNote?: string;
}

/** A tab in the photo browser; `match` tests whether a photo belongs in it. */
export interface PhotoTab {
  label: string;
  match: (photo: RawPhoto) => boolean;
}

export interface PhotoProvider {
  /** Names the source in the photo browser's header, e.g. "Perseverance raw images". */
  readonly sourceLabel: string;
  readonly tabs: PhotoTab[];
  /** Photos taken at a stop. Rejects when the source can't be reached. */
  photosFor(wp: Waypoint): Promise<PhotoResult>;
  /** Shown when a stop has no photos (default: the Mars raw-images wording). */
  readonly emptyNote?: string;
  /** Shown when photosFor rejects (default: the Mars raw-images wording). */
  readonly unreachableNote?: string;
  /** Shown while photosFor is pending (default: "contacting Mars…"). */
  readonly loadingNote?: string;
  /** The start screen's line for the E key (default: "view Perseverance's photos at a waypoint"). */
  readonly controlsHint?: string;
  /**
   * Whether a stop has photos, if the provider knows without a network round
   * trip (null: not known yet). Absent: assume it may have some (the Mars API).
   * Used to tell the player up front that a stop has nothing to show yet.
   */
  hasPhotos?(wp: Waypoint): boolean | null;
  /**
   * False when the photos carry no camera pointing, so the live panorama
   * (panorama.ts) can never be built from them and only a baked one opens.
   * Absent: they may (the Mars API).
   */
  readonly positioned?: boolean;
}

/** `staticUrl` is the mission's data/photos.json, used by the 'static' provider. */
export async function createPhotoProvider(id: PhotoProviderId, staticUrl: string): Promise<PhotoProvider> {
  switch (id) {
    case 'mars-raw-api':
      return (await import('./photosApi')).marsRawApiProvider;
    case 'static':
      return (await import('./staticPhotos')).createStaticPhotoProvider(staticUrl);
    default:
      throw new Error(`photo provider "${id}" is not available yet`);
  }
}
