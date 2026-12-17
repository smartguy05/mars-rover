import * as THREE from 'three';
import { FullScreenQuad } from 'three/examples/jsm/postprocessing/Pass.js';
import type { BakeEye } from '../rover/vehicles';

// Offline helper for tools/pano_render.mjs: renders the game world as a full
// 360x180 equirectangular image from a waypoint's mast-camera position. The
// panorama bake uses it as the "what should be there" fill between and around
// the real photos. Not used during play.
//
// Equirect layout: u = compass azimuth / 360 (north at the left edge, east at
// 1/4), v = (90 - elevation) / 180 (zenith on the top row).

export interface BakeViewOpts {
  x: number;
  z: number;
  /** Eye offset from the ground point at (x, z), metres: [east, up, south]. */
  eye: [number, number, number];
  /** Rover heading in game convention (0 = north, positive = counter-clockwise). */
  heading: number;
  width: number; // output is width x width/2
  rover: boolean;
  /** Show the mission's props (default true); the Apollo fills hide them, the photos show the real hardware. */
  props?: boolean;
  /** Near plane, metres (default 0.5, which clips a mast eye's own head away). */
  nearM?: number;
  /** How long to wait for the terrain tiles at the new spot, ms (default 120000; a headless Moon spawn needs minutes). */
  waitMs?: number;
  /** Keep the sky's own objects (sun disc, stars, the Earth) in the colour image; the mask then marks no sky. */
  sky?: boolean;
}

export interface BakeViewDeps {
  renderer: THREE.WebGLRenderer;
  scene: THREE.Scene;
  /** Move the rover/camera/terrain streaming to (x, z) facing `heading`. */
  place: (x: number, z: number, heading: number) => void;
  ready: () => boolean;
  groundAt: (x: number, z: number) => number;
  /** Per-frame lighting update for the current rover position. */
  light: () => void;
  hide: THREE.Object3D[];
  /** The mission's props (null when it has none). */
  props: THREE.Object3D | null;
  roverRoot: THREE.Object3D;
  /** Where the eye goes when `rover` is set: the vehicle's mast camera or a standing astronaut's. */
  bakeEye: BakeEye;
  skyAlpha: { value: number };
  /** The body's colour grade (SurfaceProfile.gradeGlsl), so fills match the in-game look. */
  gradeGlsl: string;
  /** Camera exposure before the grade (SurfaceProfile.exposure). */
  exposure: number;
  /** Far plane, metres (SurfaceProfile.view.farM). */
  farM: number;
}

const equirectFrag = (gradeGlsl: string) => /* glsl */ `
  precision highp float;
  uniform samplerCube tCube;
  uniform float mode; // 0 = graded colour, 1 = geometry mask (white = terrain/rover, black = sky)
  #include <tonemapping_pars_fragment>
  #include <colorspace_pars_fragment>
  ${gradeGlsl}
  varying vec2 vUv;
  void main() {
    float az = vUv.x * 6.28318530718;
    float el = ( vUv.y - 0.5 ) * 3.14159265359; // vUv.y = 1 on the top row = zenith
    vec3 d = vec3( sin( az ) * cos( el ), sin( el ), - cos( az ) * cos( el ) );
    vec4 s = textureCube( tCube, d ); // render-target cube maps need no X flip
    if ( mode > 0.5 ) {
      gl_FragColor = vec4( vec3( s.a ), 1.0 );
    } else {
      gl_FragColor = sRGBTransferOETF( vec4( surfaceGrade( s.rgb ), 1.0 ) );
    }
  }
`;

const EQUIRECT_VERT = /* glsl */ `
  precision highp float;
  attribute vec3 position;
  attribute vec2 uv;
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4( position.xy, 0.0, 1.0 );
  }
`;

// With a mast eye the eye sits inside the rover's mast head; a near plane this
// far out clips the head away while keeping the deck and wheels a metre and
// more below.
const NEAR_M = 0.5;

/** World-space centre of the highest part of the rover model: the mast head. */
function mastTop(root: THREE.Object3D): THREE.Vector3 {
  root.updateWorldMatrix(true, true);
  const v = new THREE.Vector3();
  let maxY = -Infinity;
  const each = (fn: (p: THREE.Vector3) => void) =>
    root.traverse((n) => {
      const pos = (n as THREE.Mesh).geometry?.getAttribute('position');
      if (!pos) return;
      for (let i = 0; i < pos.count; i += 3) fn(v.fromBufferAttribute(pos, i).applyMatrix4(n.matrixWorld));
    });
  each((p) => (maxY = Math.max(maxY, p.y)));
  const sum = new THREE.Vector3();
  let n = 0;
  each((p) => {
    if (p.y > maxY - 0.12) {
      sum.add(p);
      n++;
    }
  });
  return sum.divideScalar(Math.max(1, n)).setY(maxY);
}

export function createPanoBaker(deps: BakeViewDeps) {
  const { renderer, scene } = deps;
  let cubeRT: THREE.WebGLCubeRenderTarget | null = null;
  let cubeCam: THREE.CubeCamera | null = null;
  const material = new THREE.RawShaderMaterial({
    uniforms: { tCube: { value: null }, mode: { value: 0 }, toneMappingExposure: { value: deps.exposure } },
    vertexShader: EQUIRECT_VERT,
    fragmentShader: equirectFrag(deps.gradeGlsl),
    depthTest: false,
    depthWrite: false,
  });
  const quad = new FullScreenQuad(material);

  const readback = (w: number, h: number, mode: number): string => {
    const rt = new THREE.WebGLRenderTarget(w, h, { depthBuffer: false });
    material.uniforms.mode.value = mode;
    renderer.setRenderTarget(rt);
    quad.render(renderer);
    const px = new Uint8Array(w * h * 4);
    renderer.readRenderTargetPixels(rt, 0, 0, w, h, px);
    renderer.setRenderTarget(null);
    rt.dispose();
    // GL rows are bottom-up; canvas rows are top-down
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d')!;
    const img = ctx.createImageData(w, h);
    for (let y = 0; y < h; y++) {
      img.data.set(px.subarray((h - 1 - y) * w * 4, (h - y) * w * 4), y * w * 4);
    }
    ctx.putImageData(img, 0, 0);
    // the colour image goes out as near-lossless JPEG: PNG-encoding 8+ megapixels
    // dominates the bake time otherwise
    return mode > 0.5 ? canvas.toDataURL('image/png') : canvas.toDataURL('image/jpeg', 0.97);
  };

  return async (o: BakeViewOpts): Promise<{ color: string; mask: string }> => {
    deps.place(o.x, o.z, o.heading);
    const t0 = performance.now();
    while (!deps.ready() && performance.now() - t0 < (o.waitMs ?? 120000)) {
      await new Promise((r) => setTimeout(r, 100));
    }
    // let the game loop run a frame so poses/instancing settle at the new spot
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

    const face = Math.min(2048, Math.ceil(o.width / 4)); // one cube texel per equirect pixel at the horizon
    if (!cubeRT || cubeRT.width !== face) {
      cubeRT?.dispose();
      cubeRT = new THREE.WebGLCubeRenderTarget(face, { type: THREE.HalfFloatType });
      cubeCam = new THREE.CubeCamera(NEAR_M, deps.farM, cubeRT);
    }
    for (const c of cubeCam!.children as THREE.PerspectiveCamera[]) {
      if (c.near !== (o.nearM ?? NEAR_M)) {
        c.near = o.nearM ?? NEAR_M;
        c.updateProjectionMatrix();
      }
    }
    cubeCam!.position.set(o.x + o.eye[0], deps.groundAt(o.x, o.z) + o.eye[1], o.z + o.eye[2]);
    if (o.rover && deps.bakeEye.kind === 'astronaut') {
      // a crew member's chest camera, standing off the vehicle's left side
      // (the vehicle is in view, as in the Apollo station panoramas)
      const root = deps.roverRoot;
      const sx = root.position.x - Math.cos(o.heading) * deps.bakeEye.side;
      const sz = root.position.z + Math.sin(o.heading) * deps.bakeEye.side;
      cubeCam!.position.set(sx, deps.groundAt(sx, sz) + deps.bakeEye.height, sz);
    } else if (o.rover) {
      // Sit where the model's own mast cameras are (top of the mast, a little
      // forward of the head's centre) so the deck below lines up the way the
      // real Navcam sees it, rather than trusting the telemetry offset against
      // a model with slightly different proportions.
      const top = mastTop(deps.roverRoot);
      cubeCam!.position.set(top.x - Math.sin(o.heading) * 0.3, top.y - 0.1, top.z - Math.cos(o.heading) * 0.3);
    }

    const wasVisible = deps.hide.map((h) => h.visible);
    deps.hide.forEach((h) => (h.visible = false));
    const propsWere = deps.props?.visible ?? false;
    if (deps.props) deps.props.visible = o.props ?? true;
    const roverWas = deps.roverRoot.visible;
    deps.roverRoot.visible = o.rover;
    deps.skyAlpha.value = o.sky ? 1 : 0;
    // three's transmission pass (the GLB's glass) corrupts cube-face renders:
    // any face with the rover in view comes back black. Glass goes opaque here.
    const glass: [THREE.MeshPhysicalMaterial, number][] = [];
    deps.roverRoot.traverse((n) => {
      const m = (n as THREE.Mesh).material as THREE.MeshPhysicalMaterial | undefined;
      if (m && m.transmission > 0) {
        glass.push([m, m.transmission]);
        m.transmission = 0;
      }
    });
    try {
      deps.light();
      cubeCam!.update(renderer, scene);
      material.uniforms.tCube.value = cubeRT.texture;
      const h = o.width / 2;
      return { color: readback(o.width, h, 0), mask: readback(o.width / 4, h / 4, 1) };
    } finally {
      deps.skyAlpha.value = 1;
      for (const [m, t] of glass) m.transmission = t;
      deps.roverRoot.visible = roverWas;
      deps.hide.forEach((h, i) => (h.visible = wasVisible[i]));
      if (deps.props) deps.props.visible = propsWere;
      renderer.setRenderTarget(null);
    }
  };
}
