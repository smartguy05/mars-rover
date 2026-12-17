import * as THREE from 'three';
import { CSM } from 'three/examples/jsm/csm/CSM.js';
import type { Quality } from '../settings';

// The sun as the scene's one shadow-casting light, shared by every body: three's
// cascaded shadow maps on Medium/High, or a single small shadow map that
// follows the rover on Low. Each body passes its own direction, colour and
// intensity; the shadow set-up itself is the same everywhere.

export interface Lighting {
  sunDir: THREE.Vector3;
  /** Alpha the sky dome writes (1 normally; the pano fill baker sets 0 to get a sky mask). */
  skyAlpha: { value: number };
  /** Register a lit material with the shadow cascades (no-op on Low). */
  setupMaterial: (m: THREE.Material) => void;
  /** Call once per frame before rendering with the camera about to be used. */
  update: (camera: THREE.PerspectiveCamera, focus: THREE.Vector3) => void;
}

export interface SunOptions {
  /** Unit vector from the ground toward the sun (world: +X east, +Y up, +Z south). */
  sunDir: THREE.Vector3;
  color: THREE.ColorRepresentation;
  intensity: number;
  /** The sky dome's alpha uniform, handed through to the Lighting object. */
  skyAlpha: { value: number };
}

export function createSunLight(
  scene: THREE.Scene,
  camera: THREE.PerspectiveCamera,
  q: Quality,
  opts: SunOptions,
): Lighting {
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
      lightDirection: opts.sunDir.clone().negate(),
      lightIntensity: opts.intensity,
      lightNear: 1,
      lightFar: 3000,
      lightMargin: 400,
    });
    csm.fade = true;
    csm.lights.forEach((l, i) => {
      l.color.set(opts.color);
      // farther cascades have coarser texels and need more slope offset
      l.shadow.normalBias = 0.04 * Math.pow(2.5, i);
    });
    const seen = new WeakSet<THREE.Material>();
    let lastCam: THREE.Camera | null = null;
    let lastFov = 0;
    let lastAspect = 0;
    return {
      sunDir: opts.sunDir,
      skyAlpha: opts.skyAlpha,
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

  const sun = new THREE.DirectionalLight(opts.color, opts.intensity);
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
    sunDir: opts.sunDir,
      skyAlpha: opts.skyAlpha,
    setupMaterial: () => {},
    update: (_cam, focus) => {
      sun.position.copy(focus).addScaledVector(opts.sunDir, 1200);
      sun.target.position.copy(focus);
    },
  };
}
