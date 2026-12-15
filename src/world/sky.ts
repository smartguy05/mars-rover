import * as THREE from 'three';
import { CSM } from 'three/examples/jsm/csm/CSM.js';
import { FOG_DENSITY, MARS_SKY_GLSL, SUN_DIR, installAtmosphere } from './atmosphere';
import type { Quality } from '../settings';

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

export interface Lighting {
  sunDir: THREE.Vector3;
  /** Alpha the sky dome writes (1 normally; the pano fill baker sets 0 to get a sky mask). */
  skyAlpha: { value: number };
  /** Register a lit material with the shadow cascades (no-op on Low). */
  setupMaterial: (m: THREE.Material) => void;
  /** Call once per frame before rendering with the camera about to be used. */
  update: (camera: THREE.PerspectiveCamera, focus: THREE.Vector3) => void;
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

  if (q.cascades > 0) {
    const csm = new CSM({
      camera,
      parent: scene,
      cascades: q.cascades,
      maxFar: q.shadowFar,
      // tight first cascade: the rover's thin struts need ~2 cm shadow texels
      mode: 'custom',
      customSplitsCallback: (n: number, _near: number, _far: number, breaks: number[]) => {
        const splits = n >= 3 ? [0.05, 0.24, 1] : [0.12, 1];
        for (let i = 0; i < n; i++) breaks.push(splits[Math.min(i, splits.length - 1)]);
      },
      shadowMapSize: q.shadowMapSize,
      shadowBias: -0.00025,
      lightDirection: SUN_DIR.clone().negate(),
      lightIntensity: SUN_INTENSITY,
      lightNear: 1,
      lightFar: 3000,
      lightMargin: 400,
    });
    csm.fade = true;
    csm.lights.forEach((l, i) => {
      l.color.set(SUN_COLOR);
      // farther cascades have coarser texels and need more slope offset
      l.shadow.normalBias = 0.04 * Math.pow(2.5, i);
    });
    const seen = new WeakSet<THREE.Material>();
    let lastCam: THREE.Camera | null = null;
    let lastFov = 0;
    let lastAspect = 0;
    return {
      sunDir: SUN_DIR,
      skyAlpha: skyMat.uniforms.skyAlpha,
      setupMaterial: (m) => {
        if (seen.has(m)) return;
        seen.add(m);
        // CSM installs its own onBeforeCompile; keep any hook already there
        const prev = m.onBeforeCompile;
        csm.setupMaterial(m);
        const csmHook = m.onBeforeCompile;
        m.onBeforeCompile = (shader, r) => {
          prev.call(m, shader, r);
          csmHook.call(m, shader, r);
        };
        m.needsUpdate = true;
      },
      update: (cam) => {
        if (cam !== lastCam || cam.fov !== lastFov || cam.aspect !== lastAspect) {
          lastCam = cam;
          lastFov = cam.fov;
          lastAspect = cam.aspect;
          csm.camera = cam;
          csm.updateFrustums();
        }
        csm.update();
      },
    };
  }

  const sun = new THREE.DirectionalLight(SUN_COLOR, SUN_INTENSITY);
  sun.castShadow = true;
  sun.shadow.mapSize.set(q.shadowMapSize, q.shadowMapSize);
  sun.shadow.camera.near = 100;
  sun.shadow.camera.far = 2500;
  const s = q.shadowFar; // tight box around the rover; retargeted each frame
  sun.shadow.camera.left = -s;
  sun.shadow.camera.right = s;
  sun.shadow.camera.top = s;
  sun.shadow.camera.bottom = -s;
  sun.shadow.bias = -0.0002;
  sun.shadow.normalBias = 0.08;
  scene.add(sun);
  scene.add(sun.target);
  return {
    sunDir: SUN_DIR,
      skyAlpha: skyMat.uniforms.skyAlpha,
    setupMaterial: () => {},
    update: (_cam, focus) => {
      sun.position.copy(focus).addScaledVector(SUN_DIR, 1200);
      sun.target.position.copy(focus);
    },
  };
}
