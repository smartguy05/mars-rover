import * as THREE from 'three';
import type { Mission } from '../mission/config';
import { createSunLight } from '../world/sunLight';
import type { BodyModule, SurfaceProfile } from './types';

// The Moon, minimal first pass: no atmosphere, so no fog and no sky glow — a
// black sky, one white sun from the mission's fitted direction, and a weak grey
// fill standing in for light bounced off the regolith. Stars, the Earth, dust
// arcs and the no-fog LOD work are the next phase (docs/missions-plan.md).

const SUN_COLOR = 0xffffff;
const SUN_INTENSITY = 4.2; // unfiltered sunlight: brighter than Mars's 3.2
const FILL_SKY = 0x000000; // nothing scatters light down from an airless sky…
const FILL_GROUND = 0x6b6b6b; // …but sunlit regolith bounces some back up
const FILL_INTENSITY = 0.55;

/** Unit vector toward the sun from compass azimuth / elevation (world: +X east, +Y up, +Z south). */
function sunDirection(mission: Mission): THREE.Vector3 {
  const az = THREE.MathUtils.degToRad(mission.sun.azimuthDeg);
  const el = THREE.MathUtils.degToRad(mission.sun.elevationDeg);
  return new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
}

const surfaces = new Map<string, SurfaceProfile>();

function surfaceFor(mission: Mission): SurfaceProfile {
  let s = surfaces.get(mission.id);
  if (s) return s;
  s = {
    sunDir: sunDirection(mission),
    terrain: {
      placeholderColor: 0x8a8a88,
      // the NAC orthophotos are photographed under a low sun with hard, black
      // shadows; lift them a little less than Mars's dust-softened mosaic
      liftGamma: 0.88,
      stoneTintCoarse: [
        [0.72, 0.72, 0.72],
        [1.3, 1.3, 1.28],
      ],
      stoneTintFine: [
        [0.76, 0.76, 0.76],
        [1.24, 1.24, 1.22],
      ],
      ripples: false, // no wind
    },
    rocks: {
      // grey basalt and breccia blocks, a few lighter anorthositic ones
      palette: [
        { color: 0x5c5c5a, weight: 0.4 },
        { color: 0x6f6e6b, weight: 0.32 },
        { color: 0x474645, weight: 0.18 },
        { color: 0x9a9894, weight: 0.1 },
      ],
      dustColor: 0x7d7c79,
      rockDensity: 0.045,
      pebbleDensity: 1.2,
    },
    dust: { mode: 'puff', color: 0x8c8b88 },
    view: { lodDistM: [512, 1536], minimapFilter: 'grayscale(1) brightness(.8)' },
    // neutral: tone map and a touch of contrast, no colour cast
    gradeGlsl: /* glsl */ `
vec3 surfaceGrade( vec3 c ) {
  c = ACESFilmicToneMapping( c );
  float l = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) );
  c = mix( vec3( l ), c, 0.9 );
  return clamp( ( c - 0.5 ) * 1.04 + 0.5, 0.0, 1.0 );
}
`,
  };
  surfaces.set(mission.id, s);
  return s;
}

export const moon: BodyModule = {
  id: 'moon',
  surface: surfaceFor,
  createEnvironment: (scene, _renderer, camera, quality, mission) => {
    const surface = surfaceFor(mission);
    scene.background = new THREE.Color(0x000000);
    scene.fog = null;
    scene.environment = null;

    // the sky dome only exists so the pano fill baker can mask the sky (skyAlpha)
    const skyAlpha = { value: 1 };
    const skyMat = new THREE.ShaderMaterial({
      side: THREE.BackSide,
      depthWrite: false,
      fog: false,
      toneMapped: false,
      uniforms: { skyAlpha },
      vertexShader: /* glsl */ `
        void main() {
          vec4 pos = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
          gl_Position = pos.xyww; // pin to far plane
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float skyAlpha;
        void main() { gl_FragColor = vec4( 0.0, 0.0, 0.0, skyAlpha ); }
      `,
    });
    const sky = new THREE.Mesh(new THREE.SphereGeometry(9000, 32, 16), skyMat);
    sky.frustumCulled = false;
    sky.renderOrder = -1;
    scene.add(sky);

    scene.add(new THREE.HemisphereLight(FILL_SKY, FILL_GROUND, FILL_INTENSITY));

    const lighting = createSunLight(scene, camera, quality, {
      sunDir: surface.sunDir,
      color: SUN_COLOR,
      intensity: SUN_INTENSITY,
      skyAlpha,
    });
    return { lighting, surface };
  },
};
