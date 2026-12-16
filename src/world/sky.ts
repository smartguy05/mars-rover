import * as THREE from 'three';
import { FOG_DENSITY, MARS_SKY_GLSL, SUN_DIR, installAtmosphere } from './atmosphere';
import type { Quality } from '../settings';
import { createSunLight, type Lighting } from './sunLight';

export type { Lighting };

// Martian daytime sky + lighting. The dome, the fog and the ambient light all
// come from the same analytic sky (atmosphere.ts); the sun is one warm
// directional light with cascaded shadow maps on Medium/High, or a single
// small shadow map that follows the rover on Low.

export const FOG_COLOR = 0xc89878;

const SUN_COLOR = 0xffe3c8;
const SUN_INTENSITY = 3.2;
const AMBIENT_INTENSITY = 0.85;

function skyMaterial(forAmbient: boolean): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    toneMapped: false,
    defines: forAmbient ? { SKY_AMBIENT: 1 } : {},
    uniforms: { skyAlpha: { value: 1 } },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = normalize( position );
        vec4 pos = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
        gl_Position = pos.xyww; // pin to far plane
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vDir;
      uniform float skyAlpha;
      ${MARS_SKY_GLSL}
      void main() {
        vec3 d = normalize( vDir );
        vec3 col = marsSky( d );
        #ifdef SKY_AMBIENT
          // light bounced back up off the ground, so undersides aren't lit by "sky"
          col = mix( vec3( 0.20, 0.125, 0.080 ), col, smoothstep( -0.08, 0.04, d.y ) );
        #else
          // the sun's disc (~0.35 deg across from Mars), HDR so bloom picks it up
          float mu = dot( d, MARS_SUN );
          col += vec3( 1.0, 0.94, 0.86 ) * smoothstep( 0.999950, 0.999985, mu ) * 40.0;
        #endif
        gl_FragColor = vec4( col, skyAlpha );
      }
    `,
  });
}

export function createSky(
  scene: THREE.Scene,
  renderer: THREE.WebGLRenderer,
  camera: THREE.PerspectiveCamera,
  q: Quality,
): Lighting {
  installAtmosphere();
  scene.fog = new THREE.FogExp2(FOG_COLOR, FOG_DENSITY);

  const skyGeo = new THREE.SphereGeometry(9000, 48, 24);
  const skyMat = skyMaterial(false);
  const sky = new THREE.Mesh(skyGeo, skyMat);
  sky.frustumCulled = false;
  sky.renderOrder = -1;
  scene.add(sky);

  // image-based ambient: prefilter the same sky into an environment map, so
  // shadowed ground is filled with sky-coloured light (brighter facing the
  // sun-side haze) and the rover's metal reflects the horizon.
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.add(new THREE.Mesh(skyGeo, skyMaterial(true)));
  scene.environment = pmrem.fromScene(envScene, 0, 1, 10000).texture;
  scene.environmentIntensity = AMBIENT_INTENSITY;
  pmrem.dispose();

  return createSunLight(scene, camera, q, {
    sunDir: SUN_DIR,
    color: SUN_COLOR,
    intensity: SUN_INTENSITY,
    skyAlpha: skyMat.uniforms.skyAlpha,
  });
}
