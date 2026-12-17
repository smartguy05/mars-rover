import * as THREE from 'three';
import { SUN_AZIMUTH_DEG, SUN_DIR, SUN_ELEVATION_DEG } from '../world/atmosphere';
import { createSky, FOG_COLOR } from '../world/sky';
import type { BodyModule, SurfaceProfile } from './types';

// Mars: the dusty-atmosphere look the game was built with. The sky, fog and
// lighting are world/atmosphere.ts + world/sky.ts unchanged; this module only
// wraps them behind the body interface and holds the Mars surface constants
// that used to live in the terrain, rock, dust and render modules.

const surface: SurfaceProfile = {
  sunDir: SUN_DIR,
  terrain: {
    // flat Mars tone until the real imagery tile arrives
    placeholderColor: 0xa97c5a,
    // the orbital mosaic bakes in its own (hard, near-black) shading; lift it so
    // shaded ground still carries colour and the engine's sun does the modelling
    liftGamma: 0.82,
    stoneTintCoarse: [
      [0.66, 0.61, 0.6],
      [1.42, 1.32, 1.22],
    ],
    stoneTintFine: [
      [0.7, 0.65, 0.63],
      [1.34, 1.26, 1.18],
    ],
    ripples: true,
  },
  rocks: {
    // bare-rock colours seen around Jezero: dark float basalt, brown weathered
    // blocks, pale dusty slabs
    palette: [
      { color: 0x6e5648, weight: 0.34 },
      { color: 0x8a6850, weight: 0.36 },
      { color: 0x4f4541, weight: 0.18 },
      { color: 0xa98a72, weight: 0.12 },
    ],
    dustColor: 0x966548,
    rockDensity: 0.045, // mean effective density ~0.015 after patch biasing
    pebbleDensity: 1.2, // mean effective density ~0.5 after patch biasing
    rockFadeM: [150, 192],
    pebbleFadeM: [26, 40],
  },
  dust: { mode: 'puff', color: 0xc9a273 },
  // the fog hides LOD switches, so no geomorphing or merged far tiles
  view: {
    lodDistM: [512, 1536],
    geomorph: false,
    farTileDistM: null,
    farM: 12000,
    minimapFilter: 'sepia(1) saturate(1.6) brightness(.75)',
  },
  exposure: 1,
  // a colour grade toward how Mastcam-Z actually renders Jezero (less
  // saturated, ochre rather than orange)
  gradeGlsl: /* glsl */ `
vec3 surfaceGrade( vec3 c ) {
  c = ACESFilmicToneMapping( c );
  // pull saturation back and lean the hue from orange toward ochre
  float l = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) );
  c = mix( vec3( l ), c, 0.93 );
  c *= vec3( 0.985, 1.0, 1.035 );
  // gentle contrast around mid-grey
  return clamp( ( c - 0.5 ) * 1.02 + 0.5, 0.0, 1.0 );
}
`,
};

export const mars: BodyModule = {
  id: 'mars',
  surface: () => surface,
  createEnvironment: (scene, renderer, camera, quality, mission) => {
    // the analytic sky bakes its sun into GLSL at load; it was fitted to the
    // Jezero mosaic, so a Mars mission photographed under another sun needs
    // atmosphere.ts generalised first
    if (mission.sun.azimuthDeg !== SUN_AZIMUTH_DEG || mission.sun.elevationDeg !== SUN_ELEVATION_DEG) {
      console.warn(
        `mission sun ${mission.sun.azimuthDeg}/${mission.sun.elevationDeg} differs from the Mars sky's ` +
          `${SUN_AZIMUTH_DEG}/${SUN_ELEVATION_DEG}; using the sky's`,
      );
    }
    scene.background = new THREE.Color(FOG_COLOR);
    const lighting = createSky(scene, renderer, camera, quality);
    return { lighting, surface };
  },
};
