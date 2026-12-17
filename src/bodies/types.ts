import type * as THREE from 'three';
import type { BodyId, Mission } from '../mission/config';
import type { Quality } from '../settings';
import type { Lighting } from '../world/sky';

// What a planetary body has to provide. A body is chosen by the mission's
// `body` field and loaded as its own chunk (see ./index.ts); everything the
// terrain, rock and rover code needs to know about how that world looks is
// in its SurfaceProfile, so those modules hold no per-body constants.

/** Close-range ground detail layered over the orbital mosaic (terrain/detailLayer.ts). */
export interface TerrainDetailProfile {
  /** Flat chunk colour shown until a chunk's imagery tile has loaded. */
  placeholderColor: number;
  /** Gamma applied to the mosaic, pow(rgb, liftGamma): < 1 lifts its baked near-black shading. */
  liftGamma: number;
  /** Linear RGB tint range [low, high] of the larger embedded stones (picked per stone). */
  stoneTintCoarse: [[number, number, number], [number, number, number]];
  /** The same for the fine grit layer. */
  stoneTintFine: [[number, number, number], [number, number, number]];
  /** Wind-blown sand ripples. */
  ripples: boolean;
}

/** Scattered rocks and pebbles (terrain/rockMaterial.ts, rocks.ts, pebbles.ts). */
export interface RockProfile {
  /** Bare-rock colours (sRGB hex) and how often each is picked; weights sum to 1. */
  palette: { color: number; weight: number }[];
  /** Colour of the dust that settles on up-facing faces and banks at the foot (sRGB hex). */
  dustColor: number;
  /** Rocks per m² where the patch noise is 1. */
  rockDensity: number;
  /** Pebbles per m² where the patch noise is 1. */
  pebbleDensity: number;
  /**
   * Distance band [start, end] in metres from the pool's rebuild anchor over
   * which rocks shrink to nothing (end = the pool's radius). Mars hides the
   * edge in fog; an airless body needs a long, gradual band instead.
   */
  rockFadeM: [number, number];
  /** The same for pebbles. */
  pebbleFadeM: [number, number];
  /**
   * Light the sunlit ground throws onto rock faces turned away from the sun,
   * added to the environment light (absent = none: Mars, whose sky ambient
   * already lights them). `radiance` is linear, scaled by the face's view of
   * the ground plane ((1 − n.y) / 2) and faded out on faces toward `sunDir`
   * (world, unit, toward the sun).
   */
  shadeFill?: { radiance: number; sunDir: THREE.Vector3 };
}

/** Dust kicked up by the wheels (rover/dust.ts). */
export interface DustProfile {
  /**
   * 'puff': soft sprites that drift up and fade (thin atmosphere).
   * 'ballistic': grains thrown off the wheels that fly in clean parabolas
   * under `gravity` and vanish when they land: no air to hold them up.
   */
  mode: 'puff' | 'ballistic';
  /** sRGB hex. */
  color: number;
  /** Surface gravity, m/s² (ballistic mode). */
  gravity?: number;
}

export interface ViewProfile {
  /** Terrain LOD switch distances, metres from the rover: < [0] → LOD0, < [1] → LOD1, else LOD2. */
  lodDistM: [number, number];
  /**
   * Blend each chunk's mesh toward the next coarser LOD as it nears its switch
   * distance (geomorphing), so a LOD change never moves a vertex. Needed where
   * no fog hides the switch.
   */
  geomorph: boolean;
  /**
   * Beyond this distance (metres from the rover to the nearest point of a
   * group), groups of chunks are drawn as one merged mesh with one downsampled
   * texture, if the mission's meta.json provides `far_tiles`; null = never.
   */
  farTileDistM: number | null;
  /** Camera far plane, metres. */
  farM: number;
  /** CSS filter that tints the minimap's greyscale elevation underlay. */
  minimapFilter: string;
}

export interface SurfaceProfile {
  /** Unit vector from the ground toward the sun (world: +X east, +Y up, +Z south). */
  sunDir: THREE.Vector3;
  terrain: TerrainDetailProfile;
  rocks: RockProfile;
  dust: DustProfile;
  view: ViewProfile;
  /**
   * GLSL defining `vec3 surfaceGrade( vec3 c )`: scene-linear HDR → display-
   * referred linear (before the sRGB curve). Needs three's
   * tonemapping_pars_fragment included first. Used by the final render pass
   * and the panorama fill baker, so baked fills carry exactly the in-game look.
   */
  gradeGlsl: string;
  /** Camera exposure before the grade (the final pass's and the pano baker's toneMappingExposure). */
  exposure: number;
}

export interface Environment {
  lighting: Lighting;
  surface: SurfaceProfile;
}

export interface BodyModule {
  id: BodyId;
  /**
   * Available before the scene exists: terrain and rocks are built from it.
   * Takes the mission because the sun direction can be per-site (the Moon's
   * comes from mission.sun; Mars's is fixed in its sky).
   */
  surface: (mission: Mission) => SurfaceProfile;
  /** Sky, fog, sun and ambient light for the scene. Call once, after the camera exists. */
  createEnvironment: (
    scene: THREE.Scene,
    renderer: THREE.WebGLRenderer,
    camera: THREE.PerspectiveCamera,
    quality: Quality,
    mission: Mission,
  ) => Environment;
}
