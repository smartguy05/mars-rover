import * as THREE from 'three';
import type { Mission } from '../mission/config';
import { createSunLight } from '../world/sunLight';
import type { BodyModule, SurfaceProfile } from './types';

// The Moon: no atmosphere, so no fog, no sky glow and no installAtmosphere().
// The sky is black with star points, the sun's disc and the Earth hanging
// where it really is for the site; one white, unfiltered sun from the
// mission's fitted direction casts hard shadows; and the only other light is
// a weak grey bounce off the sunlit regolith, as an environment map that is
// black above the horizon. Distant mountains are a backdrop mesh
// (terrain/backdrop.ts), and without fog to hide them the terrain geomorphs
// between LODs and the rock pools fade over a long band (SurfaceProfile.view
// and .rocks).

const SUN_COLOR = 0xffffff;
const SUN_INTENSITY = 4.6; // unfiltered sunlight: brighter than Mars's 3.2
/** Linear radiance of the sunlit ground the environment map stands for (albedo ~0.12 under the sun). */
const BOUNCE_RADIANCE = 0.2;
const ENV_INTENSITY = 0.6;
/**
 * Extra linear radiance on rock faces turned from the sun (RockProfile.shadeFill),
 * times sqrt(sin(sun elevation)): the sunlit ground that lights them is brighter
 * under a higher sun; the square root (rather than the physical sin) is tuned by
 * eye so shaded faces sit at about 0.4 of the ground's grey on both Apollo
 * missions (Apollo 17's 26° sun: 1.0; Apollo 15's 52°: 1.33).
 */
const ROCK_SHADE_FILL = 1.5;

const EARTH_RADIUS_DEG = 0.95; // 12,742 km seen from 384,400 km: 1.9° across
const SUN_RADIUS_DEG = 0.267;
const STAR_COUNT = 2600;
const SKY_R = 9000; // sky objects are drawn at the far plane; this only has to be inside it

/** Unit vector from compass azimuth / elevation (world: +X east, +Y up, +Z south). */
function azElToDir(azDeg: number, elDeg: number): THREE.Vector3 {
  const az = THREE.MathUtils.degToRad(azDeg);
  const el = THREE.MathUtils.degToRad(elDeg);
  return new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
}

/**
 * Direction to the Earth from a site at (lon, lat). The Moon keeps one face to
 * the Earth, so the Earth stays (within libration's ±7°) over the sub-Earth
 * point at lon 0, lat 0; in the site's local east/north/up frame that direction
 * is fixed: Taurus-Littrow (30.8°E, 20.2°N) sees it at azimuth ~240°, ~54° up.
 */
export function earthDirection(lonDeg: number, latDeg: number): THREE.Vector3 {
  const lon = THREE.MathUtils.degToRad(lonDeg);
  const lat = THREE.MathUtils.degToRad(latDeg);
  // Moon-fixed unit vector to the sub-Earth point is (1, 0, 0)
  const east = -Math.sin(lon);
  const north = -Math.sin(lat) * Math.cos(lon);
  const up = Math.cos(lat) * Math.cos(lon);
  return new THREE.Vector3(east, up, -north).normalize();
}

const surfaces = new Map<string, SurfaceProfile>();

function surfaceFor(mission: Mission): SurfaceProfile {
  let s = surfaces.get(mission.id);
  if (s) return s;
  const sunDir = azElToDir(mission.sun.azimuthDeg, mission.sun.elevationDeg);
  s = {
    sunDir,
    terrain: {
      placeholderColor: 0x8a8a88,
      // the orthophoto mosaic is contrast-stretched: the dark-mantle valley
      // floor sits near grey 50 of 255 and the massifs near 150, a far wider
      // spread than the real albedos (~0.08 against ~0.15), and it carries
      // hard black shadows; lift it harder than Mars's mosaic so the floor
      // reads as the mid-grey it is in the crews' photographs
      liftGamma: 0.72,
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
      // the valley floor is a regolith plain gardened by small impacts: blocks
      // are sparser than on Jezero's rocky floor, pebbles (clods, small
      // fragments) somewhat denser
      rockDensity: 0.03,
      pebbleDensity: 1.5,
      // no fog: rocks thin out over a long band instead of at a visible ring
      rockFadeM: [60, 192],
      pebbleFadeM: [12, 40],
      // faces turned from the sun: the sunlit regolith's bounce, raised to
      // what Apollo film shows (dark grey with detail; the grade below clips
      // the physical ~5 % of the ground's light to black)
      shadeFill: { radiance: ROCK_SHADE_FILL * Math.sqrt(Math.max(0.05, sunDir.y)), sunDir },
    },
    // grains thrown in parabolas under lunar gravity; the points are unlit, so
    // this is the grey sunlit regolith reads as after the grade
    dust: { mode: 'ballistic', color: 0x8f8e8a, gravity: 1.62 },
    view: {
      // no fog: switch LODs further out, geomorph so the switch moves nothing,
      // and draw groups of far chunks as one mesh
      lodDistM: [768, 2048],
      geomorph: true,
      farTileDistM: 2304,
      // the backdrop reaches 15 km past the play area on every side
      farM: 45000,
      minimapFilter: 'grayscale(1) brightness(.8)',
    },
    // neutral: no colour cast; a slightly steeper curve than Mars's for the
    // hard, high-contrast light on grey regolith, with the toe kept open so
    // shadows hold a little detail as they do on Apollo film
    // camera exposure: per mission (mission.json `exposure`), for the sun's height
    exposure: mission.exposure ?? 1,
    gradeGlsl: /* glsl */ `
vec3 surfaceGrade( vec3 c ) {
  c = ACESFilmicToneMapping( c * 1.45 );
  // open the toe a little: the dark-mantle floor and crater shadows keep detail
  c = pow( c, vec3( 0.92 ) );
  float l = dot( c, vec3( 0.2126, 0.7152, 0.0722 ) );
  c = mix( vec3( l ), c, 0.85 );
  return clamp( ( c - 0.45 ) * 1.06 + 0.45, 0.0, 1.0 );
}
`,
  };
  surfaces.set(mission.id, s);
  return s;
}

/** Keeps a sky object centred on whichever camera renders it (main, pano, bake cube faces). */
function followCamera(o: THREE.Object3D): void {
  o.frustumCulled = false;
  o.onBeforeRender = (_r, _s, cam) => {
    o.position.setFromMatrixPosition(cam.matrixWorld);
    o.updateMatrixWorld();
  };
}

/** Black dome with the sun's disc; it also writes the sky mask alpha the pano baker reads. */
function skyDome(sunDir: THREE.Vector3, skyAlpha: { value: number }): THREE.Mesh {
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    fog: false,
    toneMapped: false,
    uniforms: { skyAlpha, sunDir: { value: sunDir }, sunCos: { value: Math.cos(THREE.MathUtils.degToRad(SUN_RADIUS_DEG)) } },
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
      uniform vec3 sunDir;
      uniform float sunCos;
      void main() {
        float mu = dot( normalize( vDir ), sunDir );
        // the disc, HDR so bloom picks it up, with a narrow lens glare: there
        // is no aureole without air to scatter it
        float disc = smoothstep( sunCos - 0.000004, sunCos + 0.000004, mu );
        float glare = pow( max( mu, 0.0 ), 4000.0 ) * 0.25 + pow( max( mu, 0.0 ), 120000.0 ) * 4.0;
        vec3 col = vec3( 1.0, 0.99, 0.97 ) * ( disc * 60.0 + glare );
        gl_FragColor = vec4( col * skyAlpha, skyAlpha );
      }
    `,
  });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(SKY_R, 64, 32), mat);
  sky.renderOrder = -2;
  followCamera(sky);
  return sky;
}

/** Star points at fixed directions (seeded), drawn at the far plane; out of the pano bakes. */
function stars(skyAlpha: { value: number }): THREE.Points {
  let seed = 1972;
  const rnd = () => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return seed / 4294967296;
  };
  const pos = new Float32Array(STAR_COUNT * 3);
  const bright = new Float32Array(STAR_COUNT);
  const tint = new Float32Array(STAR_COUNT * 3);
  for (let i = 0; i < STAR_COUNT; i++) {
    const z = rnd() * 2 - 1;
    const t = rnd() * Math.PI * 2;
    const r = Math.sqrt(1 - z * z);
    pos[i * 3] = r * Math.cos(t) * SKY_R * 0.9;
    pos[i * 3 + 1] = z * SKY_R * 0.9;
    pos[i * 3 + 2] = r * Math.sin(t) * SKY_R * 0.9;
    // many faint stars, few bright ones (counts grow ~3x per magnitude)
    const mag = 6 * Math.pow(rnd(), 0.35);
    bright[i] = 1.6 * Math.pow(10, -0.4 * mag) + 0.02;
    // a hint of colour: blue-white to orange
    const k = rnd();
    tint[i * 3] = 0.85 + 0.25 * k;
    tint[i * 3 + 1] = 0.9 + 0.05 * k;
    tint[i * 3 + 2] = 1.1 - 0.3 * k;
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('bright', new THREE.BufferAttribute(bright, 1));
  geo.setAttribute('tint', new THREE.BufferAttribute(tint, 3));
  const mat = new THREE.ShaderMaterial({
    depthWrite: false,
    transparent: true,
    blending: THREE.AdditiveBlending,
    fog: false,
    toneMapped: false,
    uniforms: { skyAlpha, pxScale: { value: 1 } },
    vertexShader: /* glsl */ `
      attribute float bright;
      attribute vec3 tint;
      uniform float pxScale;
      varying vec3 vCol;
      void main() {
        vec4 pos = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
        gl_Position = pos.xyww;
        // brighter stars are drawn a little larger rather than over-bright
        float b = bright;
        float size = clamp( 1.4 + 2.0 * sqrt( b ), 1.4, 3.2 );
        gl_PointSize = size * pxScale;
        vCol = tint * b * 2.2 / ( size * size / 2.0 );
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float skyAlpha;
      varying vec3 vCol;
      void main() {
        vec2 q = gl_PointCoord * 2.0 - 1.0;
        float f = 1.0 - smoothstep( 0.35, 1.0, length( q ) );
        // additive (src alpha, one): alpha = skyAlpha, so bakes (0) get no stars
        gl_FragColor = vec4( vCol * f, skyAlpha );
      }
    `,
  });
  const pts = new THREE.Points(geo, mat);
  pts.renderOrder = -1;
  pts.userData.noAO = true;
  followCamera(pts);
  const follow = pts.onBeforeRender;
  pts.onBeforeRender = (r, s, cam, g, m, grp) => {
    follow(r, s, cam, g, m, grp);
    mat.uniforms.pxScale.value = r.getPixelRatio();
  };
  return pts;
}

/**
 * The Earth: a disc 1.9° across at the true direction for the site, shaded as
 * a sphere lit by the scene's sun, so its phase always agrees with the shadows
 * on the ground. Oceans, a hint of land and procedural cloud bands; no detail
 * that would pretend to be a real date's weather.
 */
function earth(dir: THREE.Vector3, sunDir: THREE.Vector3, skyAlpha: { value: number }): THREE.Mesh {
  const d = dir.clone().normalize();
  // a basis on the sky: right and up as seen from the ground
  const right = new THREE.Vector3().crossVectors(d, new THREE.Vector3(0, 1, 0)).normalize();
  const up = new THREE.Vector3().crossVectors(right, d).normalize();
  const half = SKY_R * 0.8 * Math.tan(THREE.MathUtils.degToRad(EARTH_RADIUS_DEG));
  const geo = new THREE.PlaneGeometry(2 * half, 2 * half);
  const basis = new THREE.Matrix4().makeBasis(right, up, d.clone().negate());
  geo.applyMatrix4(basis);
  geo.translate(d.x * SKY_R * 0.8, d.y * SKY_R * 0.8, d.z * SKY_R * 0.8);
  const mat = new THREE.ShaderMaterial({
    depthWrite: false,
    transparent: true,
    fog: false,
    toneMapped: false,
    uniforms: {
      skyAlpha,
      sunDir: { value: sunDir },
      eRight: { value: right },
      eUp: { value: up },
      eToCam: { value: d.clone().negate() },
      sunI: { value: SUN_INTENSITY },
    },
    vertexShader: /* glsl */ `
      varying vec2 vQ;
      void main() {
        vQ = uv * 2.0 - 1.0;
        vec4 pos = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
        gl_Position = pos.xyww;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float skyAlpha;
      uniform vec3 sunDir;
      uniform vec3 eRight;
      uniform vec3 eUp;
      uniform vec3 eToCam;
      uniform float sunI;
      varying vec2 vQ;
      float h3( vec3 p ) { return fract( sin( dot( p, vec3( 127.1, 311.7, 74.7 ) ) ) * 43758.5453 ); }
      float n3( vec3 p ) {
        vec3 i = floor( p ); vec3 f = fract( p ); f = f * f * ( 3.0 - 2.0 * f );
        return mix( mix( mix( h3( i ), h3( i + vec3( 1, 0, 0 ) ), f.x ), mix( h3( i + vec3( 0, 1, 0 ) ), h3( i + vec3( 1, 1, 0 ) ), f.x ), f.y ),
                    mix( mix( h3( i + vec3( 0, 0, 1 ) ), h3( i + vec3( 1, 0, 1 ) ), f.x ), mix( h3( i + vec3( 0, 1, 1 ) ), h3( i + vec3( 1, 1, 1 ) ), f.x ), f.y ), f.z );
      }
      float fbm( vec3 p ) { float s = 0.0, a = 0.5; for ( int i = 0; i < 5; i++ ) { s += a * n3( p ); p *= 2.03; a *= 0.5; } return s; }
      void main() {
        float r2 = dot( vQ, vQ );
        if ( r2 > 1.0 ) discard;
        // sphere normal in world space; the disc's centre faces the camera
        vec3 n = normalize( vQ.x * eRight + vQ.y * eUp + sqrt( 1.0 - r2 ) * eToCam );
        float lit = max( dot( n, sunDir ), 0.0 );
        // a body frame for the surface pattern (axis roughly the sky's "up")
        vec3 p = vec3( dot( n, eRight ), dot( n, eUp ), dot( n, eToCam ) );
        float lat = p.y;
        float land = smoothstep( 0.52, 0.6, fbm( p * 2.2 + 3.1 ) ) * ( 1.0 - smoothstep( 0.75, 0.9, abs( lat ) ) );
        vec3 col = mix( vec3( 0.02, 0.06, 0.17 ), vec3( 0.20, 0.17, 0.10 ), land );
        float cloud = smoothstep( 0.45, 0.75, fbm( vec3( p.x * 3.0, p.y * 7.0, p.z * 3.0 ) + 11.0 ) );
        cloud = max( cloud, smoothstep( 0.78, 0.95, abs( lat ) ) ); // polar caps
        col = mix( col, vec3( 0.85, 0.87, 0.9 ), cloud );
        // thin blue limb where the atmosphere is seen edge-on
        float limb = pow( 1.0 - sqrt( 1.0 - r2 ), 3.0 );
        col = mix( col, vec3( 0.35, 0.55, 1.0 ), limb * 0.6 );
        vec3 c = col * sunI * lit;
        // soft terminator: the atmosphere scatters a little past the shadow line
        c += vec3( 0.25, 0.4, 0.9 ) * 0.02 * sunI * smoothstep( -0.08, 0.0, dot( n, sunDir ) ) * ( 1.0 - lit );
        float edge = 1.0 - smoothstep( 0.96, 1.0, r2 );
        gl_FragColor = vec4( c * skyAlpha, edge * skyAlpha );
      }
    `,
  });
  const m = new THREE.Mesh(geo, mat);
  m.renderOrder = -1;
  m.userData.noAO = true;
  followCamera(m);
  return m;
}

/**
 * Ambient light as an environment map: black everywhere above the horizon (no
 * sky to scatter light), grey below it for the sunlit regolith all around, a
 * little brighter toward the horizon, where the ground is seen at a grazing
 * angle across the valley and up the massifs' slopes.
 */
function groundBounceEnvironment(renderer: THREE.WebGLRenderer): THREE.Texture {
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: { bounce: { value: BOUNCE_RADIANCE } },
    vertexShader: /* glsl */ `
      varying vec3 vDir;
      void main() {
        vDir = normalize( position );
        gl_Position = projectionMatrix * modelViewMatrix * vec4( position, 1.0 );
      }
    `,
    fragmentShader: /* glsl */ `
      varying vec3 vDir;
      uniform float bounce;
      void main() {
        float y = normalize( vDir ).y;
        // ground below, the far rim of mountains a few degrees above the horizon
        float ground = 1.0 - smoothstep( -0.02, 0.12, y );
        float horizon = 1.0 + 0.6 * exp( -abs( y ) * 12.0 );
        gl_FragColor = vec4( vec3( bounce * ground * horizon ), 1.0 );
      }
    `,
  });
  const pmrem = new THREE.PMREMGenerator(renderer);
  const envScene = new THREE.Scene();
  envScene.add(new THREE.Mesh(new THREE.SphereGeometry(100, 32, 16), mat));
  const tex = pmrem.fromScene(envScene, 0, 1, 1000).texture;
  pmrem.dispose();
  return tex;
}

export const moon: BodyModule = {
  id: 'moon',
  surface: surfaceFor,
  createEnvironment: (scene, renderer, camera, quality, mission) => {
    const surface = surfaceFor(mission);
    scene.background = new THREE.Color(0x000000);
    scene.fog = null;

    const skyAlpha = { value: 1 };
    scene.add(skyDome(surface.sunDir, skyAlpha));
    scene.add(stars(skyAlpha));
    scene.add(earth(earthDirection(mission.spawn.lon, mission.spawn.lat), surface.sunDir, skyAlpha));

    scene.environment = groundBounceEnvironment(renderer);
    scene.environmentIntensity = ENV_INTENSITY;

    const lighting = createSunLight(scene, camera, quality, {
      sunDir: surface.sunDir,
      color: SUN_COLOR,
      intensity: SUN_INTENSITY,
      skyAlpha,
    });
    return { lighting, surface };
  },
};
