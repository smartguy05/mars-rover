import * as THREE from 'three';
import { mergeVertices, toCreasedNormals } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { detailMapUniform } from './detailLayer';
import type { RockProfile } from '../bodies/types';

// Shared look for the scattered rocks and pebbles (rocks.ts, pebbles.ts).
//
// Shape: an icosphere pushed around by smooth 3-D noise, then "chiselled" by a
// handful of random planes — everything outside a plane is projected back onto
// it, which leaves the flat fracture faces and hard ridges real basalt float
// has. The displacement is a function of position only, so the same seed at a
// lower subdivision is the same rock with fewer triangles (used for LODs).
//
// Surface: the instance colour is the bare rock colour. The shader adds
// world-space triplanar grain from the terrain's detail noise texture, settles
// dust on up-facing surfaces and banks it against the foot of the rock (the
// meshes are sunk 0.12 radii into the ground, so local y ~ 0.12 is the ground
// line), and darkens the seat so rocks read as resting in the soil instead of
// floating on it.

function mulberry32(seed: number): () => number {
  let a = seed | 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function hash3(ix: number, iy: number, iz: number, seed: number): number {
  let h = (Math.imul(ix, 374761393) ^ Math.imul(iy, 668265263) ^ Math.imul(iz, 1274126177) ^ Math.imul(seed, 2147483647)) | 0;
  h = Math.imul(h ^ (h >>> 13), 1103515245);
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
}

const smooth = (t: number): number => t * t * (3 - 2 * t);

function noise3(x: number, y: number, z: number, seed: number): number {
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const z0 = Math.floor(z);
  const fx = smooth(x - x0);
  const fy = smooth(y - y0);
  const fz = smooth(z - z0);
  const l = (a: number, b: number, t: number) => a + (b - a) * t;
  const c = (dx: number, dy: number, dz: number) => hash3(x0 + dx, y0 + dy, z0 + dz, seed);
  return l(
    l(l(c(0, 0, 0), c(1, 0, 0), fx), l(c(0, 1, 0), c(1, 1, 0), fx), fy),
    l(l(c(0, 0, 1), c(1, 0, 1), fx), l(c(0, 1, 1), c(1, 1, 1), fx), fy),
    fz,
  );
}

export interface RockShape {
  /** icosphere subdivision: 0 = 20 tris, 1 = 80, 2 = 320, 3 = 1280 */
  detail: number;
  seed: number;
  /** number of chisel planes (more = more angular) */
  cuts?: number;
  /** smooth (merged) normals; false leaves it to the material's flatShading */
  smooth?: boolean;
}

export function buildRockGeometry({ detail, seed, cuts = 7, smooth: smoothNormals = true }: RockShape): THREE.BufferGeometry {
  let geo: THREE.BufferGeometry = new THREE.IcosahedronGeometry(1, detail);
  geo.deleteAttribute('normal');
  geo.deleteAttribute('uv');
  if (smoothNormals) geo = mergeVertices(geo, 1e-4);

  const rng = mulberry32(seed * 7919 + 13);
  const planes: { nx: number; ny: number; nz: number; c: number }[] = [];
  for (let i = 0; i < cuts; i++) {
    // uniform direction on the sphere, biased a little away from straight down
    const u = rng() * 2 - 1;
    const a = rng() * Math.PI * 2;
    const r = Math.sqrt(1 - u * u);
    planes.push({ nx: r * Math.cos(a), ny: u * 0.8 + 0.2, nz: r * Math.sin(a), c: 0.36 + 0.36 * rng() });
    const p = planes[i];
    const inv = 1 / Math.hypot(p.nx, p.ny, p.nz);
    p.nx *= inv;
    p.ny *= inv;
    p.nz *= inv;
  }
  // proportions: slabs, blocks and the odd tall one
  const sx = 0.85 + 0.5 * rng();
  const sy = 0.62 + 0.4 * rng();
  const sz = 0.8 + 0.4 * rng();

  const arr = geo.attributes.position.array as Float32Array;
  for (let i = 0; i < arr.length; i += 3) {
    let x = arr[i];
    let y = arr[i + 1];
    let z = arr[i + 2];
    const lump =
      (noise3(x * 1.4 + 11, y * 1.4 + 3, z * 1.4 + 7, seed) - 0.5) * 0.5 +
      (noise3(x * 3.3 + 5, y * 3.3 + 17, z * 3.3 + 2, seed + 1) - 0.5) * 0.2;
    const k = 1 + lump;
    x *= k;
    y *= k;
    z *= k;
    for (const p of planes) {
      const d = x * p.nx + y * p.ny + z * p.nz - p.c;
      if (d > 0) {
        x -= d * p.nx;
        y -= d * p.ny;
        z -= d * p.nz;
      }
    }
    // fine pitting on top of the fracture faces (skipped on the coarsest meshes)
    if (detail >= 2) {
      const pit =
        1 +
        (noise3(x * 7.1, y * 7.1, z * 7.1, seed + 2) - 0.5) * 0.09 +
        (detail >= 3 ? (noise3(x * 15.3, y * 15.3, z * 15.3, seed + 3) - 0.5) * 0.05 : 0);
      x *= pit;
      y *= pit;
      z *= pit;
    }
    if (y < -0.2) y = -0.2 + (y + 0.2) * 0.5; // flatter underside: half-buried
    arr[i] = x * sx;
    arr[i + 1] = y * sy;
    arr[i + 2] = z * sz;
  }
  geo.attributes.position.needsUpdate = true;
  // hard edges where chisel faces meet, smooth shading across everything gentler
  if (smoothNormals) geo = toCreasedNormals(geo, (38 * Math.PI) / 180);
  geo.computeBoundingSphere();
  return geo;
}

/** Bare-rock colours with pick weights (the body's RockProfile.palette, as THREE colours). */
export type RockPalette = [THREE.Color, number][];

export function rockPalette(palette: RockProfile['palette']): RockPalette {
  return palette.map(({ color, weight }) => [new THREE.Color(color), weight]);
}

/** Picks a rock colour from the palette (roll in [0,1)) and jitters its brightness. */
export function rockColor(out: THREE.Color, palette: RockPalette, roll: number, jitter: number): THREE.Color {
  let acc = 0;
  for (const [c, w] of palette) {
    acc += w;
    if (roll < acc) return out.copy(c).multiplyScalar(0.88 + 0.24 * jitter);
  }
  return out.copy(palette[0][0]);
}

export interface RockMaterialOptions {
  /** colour of the settled dust (the body's RockProfile.dustColor) */
  dustColor: number;
  flatShading?: boolean;
  /** triplanar grain + bump from the detail texture (skip for sub-10 cm pebbles) */
  grain?: boolean;
  /** how much dust settles on it, 0..1 */
  dust?: number;
  /** ground bounce on faces turned from the sun (the body's RockProfile.shadeFill) */
  shadeFill?: RockProfile['shadeFill'];
}

export function createRockMaterial({ dustColor, flatShading = false, grain = true, dust = 1, shadeFill }: RockMaterialOptions): THREE.MeshStandardMaterial {
  const dustColorValue = new THREE.Color(dustColor);
  const material = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.86, metalness: 0, flatShading });
  // dust colour and the fill's values are uniforms
  material.customProgramCacheKey = () => `rock-v4-${flatShading ? 'f' : 's'}-${grain ? 'g' : 'n'}-${dust}${shadeFill ? '-fill' : ''}`;
  material.onBeforeCompile = (shader) => {
    shader.uniforms.detailMap = detailMapUniform;
    shader.uniforms.dustColor = { value: dustColorValue };
    if (shadeFill) {
      // Airless body: the only ambient is the environment map's ground bounce,
      // and on dark rock (albedo ~0.1) that leaves a face turned from the sun
      // at a few thousandths of scene radiance, below the grade's black point
      // (the Moon's curve clips scene-linear < ~0.025 to 0): pure black wedges
      // on a bright plain. Real shaded rock faces are lit by the sunlit ground
      // in front of them and print on Apollo film as dark grey with detail,
      // so faces turned from the sun get the ground's light again, by their
      // view of the ground plane; faces toward the sun keep their contrast.
      shader.uniforms.rockFill = { value: shadeFill.radiance };
      shader.uniforms.rockSunDir = { value: shadeFill.sunDir };
      shader.fragmentShader = shader.fragmentShader
        .replace('#include <common>', '#include <common>\nuniform float rockFill;\nuniform vec3 rockSunDir;')
        .replace(
          '#include <lights_fragment_end>',
          `#include <lights_fragment_end>
{
  vec3 fN = normalize( vRockNormal );
  float fView = 0.6 - 0.4 * fN.y; // down-facing 1, vertical 0.6, up-facing 0.2: how much sunlit ground it sees
  float fAway = 1.0 - smoothstep( -0.15, 0.3, dot( fN, rockSunDir ) );
  reflectedLight.indirectDiffuse += material.diffuseColor * rockFill * fView * fAway;
}`,
        );
    }
    shader.vertexShader = shader.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec3 vRockPos;\nvarying vec3 vRockNormal;\nvarying float vRockLocalY;')
      .replace(
        '#include <begin_vertex>',
        `#include <begin_vertex>
vRockLocalY = position.y;
#ifdef USE_INSTANCING
  mat4 rockM = modelMatrix * instanceMatrix;
#else
  mat4 rockM = modelMatrix;
#endif
vRockPos = ( rockM * vec4( position, 1.0 ) ).xyz;
vRockNormal = normalize( mat3( rockM ) * normal );`,
      );
    shader.fragmentShader = shader.fragmentShader
      .replace(
        '#include <common>',
        `#include <common>
uniform sampler2D detailMap;
uniform vec3 dustColor;
varying vec3 vRockPos;
varying vec3 vRockNormal;
varying float vRockLocalY;
float rockDust;
vec3 rockBump;
vec4 rockTri( vec3 p, vec3 w ) {
  return texture2D( detailMap, p.zy ) * w.x + texture2D( detailMap, p.xz ) * w.y + texture2D( detailMap, p.xy ) * w.z;
}`,
      )
      .replace(
        '#include <color_fragment>',
        `#include <color_fragment>
{
  vec3 rN = normalize( vRockNormal );
  vec3 rW = pow( abs( rN ), vec3( 4.0 ) );
  rW /= rW.x + rW.y + rW.z;
  ${
    grain
      ? `vec4 rA = rockTri( vRockPos / 1.3, rW );
  vec4 rB = rockTri( vRockPos / 0.19 + 0.31, rW );`
      : `vec4 rA = rockTri( vRockPos / 0.4, rW );
  vec4 rB = rA;`
  }
  // mineral mottling and fine grain
  diffuseColor.rgb *= ( 1.0 + 1.3 * ( rA.b - 0.5 ) ) * ( 1.0 + 0.9 * ( rB.b - 0.5 ) );
  // darker pits and cracks where the fine noise bottoms out
  diffuseColor.rgb *= 0.72 + 0.28 * smoothstep( 0.30, 0.46, rB.a );
  // dust: settles on up-facing faces, banks against the foot of the rock
  float rFoot = 1.0 - smoothstep( 0.10, 0.24, vRockLocalY + ( rA.a - 0.5 ) * 0.12 );
  rockDust = clamp( smoothstep( 0.72, 1.0, rN.y + ( rB.a - 0.5 ) * 0.5 + ( rA.a - 0.5 ) * 0.3 ) * 0.6 + rFoot * 0.85, 0.0, 1.0 ) * ${dust.toFixed(2)};
  diffuseColor.rgb = mix( diffuseColor.rgb, dustColor * ( 0.9 + 0.2 * rB.b ), rockDust );
  // seat: ambient light cannot get under the rock
  diffuseColor.rgb *= mix( 0.55, 1.0, smoothstep( 0.06, 0.34, vRockLocalY ) );
  vec2 gA = rA.rg * 2.0 - 1.0;
  vec2 gB = rB.rg * 2.0 - 1.0;
  vec2 g = gA * 0.5 + gB * 0.9;
  // the texture's two slope channels, laid along each projection's own axes
  rockBump = ( vec3( 0.0, g.y, g.x ) * rW.x + vec3( g.x, 0.0, g.y ) * rW.y + vec3( g.x, g.y, 0.0 ) * rW.z ) * ( 1.0 - 0.6 * rockDust );
}`,
      )
      .replace(
        '#include <roughnessmap_fragment>',
        `#include <roughnessmap_fragment>
roughnessFactor = mix( roughnessFactor, 0.97, rockDust );`,
      );
    if (grain && !flatShading) {
      shader.fragmentShader = shader.fragmentShader.replace(
        '#include <normal_fragment_maps>',
        `#include <normal_fragment_maps>
normal = normalize( normal + ( viewMatrix * vec4( rockBump, 0.0 ) ).xyz * 1.1 );`,
      );
    }
  };
  return material;
}
