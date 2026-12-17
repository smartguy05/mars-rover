import * as THREE from 'three';
import { decode } from 'fast-png';
import type { BackdropMeta, TerrainMeta } from '../world/coords';
import type { Heightfield } from './heightfield';

// The land around the play area, out to the edge of the coarse backdrop data
// (meta.json `backdrop`: a 40 m heightmap and a 20 m texture reaching 15 km
// past the play area on Apollo 17). Without fog the play area's edge would be
// a cliff against a black sky; with this the massifs and the rest of the
// valley close off the horizon. It is scenery only: physics, the camera clamp
// and the autopilot all use the play area's Heightfield, which this never
// touches.
//
// One mesh, one draw call: a tensor-product grid whose lines are 64 m apart
// next to the play area and spread out geometrically (x1.03 per line) toward
// the backdrop's edge, so near ground is fine and the far mountains cost few
// triangles, with no T-junctions anywhere. Quads inside the play area are
// left out (the terrain chunks are there). Vertices on the play area's
// boundary take the play heightfield's heights, so the backdrop meets the
// terrain edge exactly, and the difference between the two height sources is
// faded out over BLEND_M so there is no step either.

const NEAR_STEP_M = 64;
const GROWTH = 1.03;
const BLEND_M = 600;
/** Depth of the skirt hung below the backdrop's edge along the play area (see buildGeometry). */
const SKIRT_M = 30;

/** Grid lines from `a` to `b` (a < 0 ≤ … ≤ span < b): uniform inside [0, span], growing outside. */
function gridLines(a: number, span: number, b: number): number[] {
  const inner: number[] = [];
  const n = Math.round(span / NEAR_STEP_M);
  for (let i = 0; i <= n; i++) inner.push((i * span) / n);
  const out = (dir: -1 | 1, limit: number): number[] => {
    const lines: number[] = [];
    let x = dir < 0 ? 0 : span;
    let step = NEAR_STEP_M;
    for (;;) {
      x += dir * step;
      step *= GROWTH;
      if (dir < 0 ? x <= limit + step * 0.3 : x >= limit - step * 0.3) {
        lines.push(limit);
        break;
      }
      lines.push(x);
    }
    return lines;
  };
  return [...out(-1, a).reverse(), ...inner, ...out(1, b)];
}

export class Backdrop {
  readonly mesh: THREE.Mesh;

  private constructor(mesh: THREE.Mesh) {
    this.mesh = mesh;
  }

  /** Null when the mission has no backdrop data. `liftGamma` matches the terrain's mosaic lift. */
  static async load(
    meta: TerrainMeta,
    field: Heightfield,
    url: (file: string) => string,
    liftGamma: number,
  ): Promise<Backdrop | null> {
    const bd = meta.backdrop;
    if (!bd) return null;
    const [buf, tex] = await Promise.all([
      fetch(url(bd.height)).then((r) => {
        if (!r.ok) throw new Error(`${bd.height}: ${r.status}`);
        return r.arrayBuffer();
      }),
      new THREE.TextureLoader().loadAsync(url(bd.texture)),
    ]);
    const png = decode(new Uint8Array(buf));
    if (png.depth !== 16 || png.channels !== 1) throw new Error('backdrop heightmap must be 16-bit greyscale');
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 8;
    const geo = buildGeometry(meta, field, bd, png.data as Uint16Array, png.width, png.height);
    const mat = new THREE.MeshStandardMaterial({ map: tex, roughness: 1, metalness: 0 });
    // the same lift the terrain applies to its mosaic (detailLayer.ts), so the
    // two meet at the same brightness
    mat.onBeforeCompile = (shader) => {
      shader.fragmentShader = shader.fragmentShader.replace(
        '#include <map_fragment>',
        `#include <map_fragment>\ndiffuseColor.rgb = pow( diffuseColor.rgb, vec3( ${liftGamma.toFixed(4)} ) );`,
      );
    };
    mat.customProgramCacheKey = () => `backdrop-${liftGamma}`;
    const mesh = new THREE.Mesh(geo, mat);
    mesh.receiveShadow = true;
    mesh.castShadow = false;
    mesh.name = 'backdrop';
    return new Backdrop(mesh);
  }
}

function buildGeometry(
  meta: TerrainMeta,
  field: Heightfield,
  bd: BackdropMeta,
  data: Uint16Array,
  w: number,
  h: number,
): THREE.BufferGeometry {
  const yScale = (bd.z_max - bd.z_min) / 65535;
  const yOff = bd.z_min - meta.z_min;
  const raw = (x: number, z: number): number => {
    const fx = Math.min(Math.max((x - bd.world_x0) / bd.res_m - 0.5, 0), w - 1.001);
    const fz = Math.min(Math.max((z - bd.world_z0) / bd.res_m - 0.5, 0), h - 1.001);
    const x0 = Math.floor(fx);
    const z0 = Math.floor(fz);
    const tx = fx - x0;
    const tz = fz - z0;
    const i = z0 * w + x0;
    const top = data[i] + (data[i + 1] - data[i]) * tx;
    const bot = data[i + w] + (data[i + w + 1] - data[i + w]) * tx;
    return (top + (bot - top) * tz) * yScale + yOff;
  };
  const W = meta.width_m;
  const H = meta.height_m;
  // nearest point of the play area, and how far away it is
  const clampX = (x: number) => Math.min(Math.max(x, 0), W);
  const clampZ = (z: number) => Math.min(Math.max(z, 0), H);
  const heightAt = (x: number, z: number): number => {
    const ex = clampX(x);
    const ez = clampZ(z);
    const d = Math.hypot(x - ex, z - ez);
    const b = raw(x, z);
    if (d >= BLEND_M) return b;
    // the play heightfield's edge, carried outward and faded into the backdrop
    const offset = field.heightAt(ex, ez) - raw(ex, ez);
    const t = 1 - d / BLEND_M;
    return b + offset * t * t * (3 - 2 * t);
  };

  const xs = gridLines(bd.world_x0 + bd.res_m / 2, W, bd.world_x0 + bd.width_m - bd.res_m / 2);
  const zs = gridLines(bd.world_z0 + bd.res_m / 2, H, bd.world_z0 + bd.height_m - bd.res_m / 2);
  const nx = xs.length;
  const nz = zs.length;
  const positions = new Float32Array(nx * nz * 3);
  const normals = new Float32Array(nx * nz * 3);
  const uvs = new Float32Array(nx * nz * 2);
  const e = bd.res_m / 2;
  let p = 0;
  let q = 0;
  for (let j = 0; j < nz; j++) {
    for (let i = 0; i < nx; i++) {
      const x = xs[i];
      const z = zs[j];
      const inside = x >= 0 && x <= W && z >= 0 && z <= H;
      positions[p] = x;
      positions[p + 1] = inside ? field.heightAt(x, z) : heightAt(x, z);
      positions[p + 2] = z;
      const dx = (heightAt(x + e, z) - heightAt(x - e, z)) / (2 * e);
      const dz = (heightAt(x, z + e) - heightAt(x, z - e)) / (2 * e);
      const inv = 1 / Math.hypot(dx, 1, dz);
      normals[p] = -dx * inv;
      normals[p + 1] = inv;
      normals[p + 2] = -dz * inv;
      p += 3;
      uvs[q++] = (x - bd.world_x0) / bd.width_m;
      uvs[q++] = 1 - (z - bd.world_z0) / bd.height_m;
    }
  }
  const indices: number[] = [];
  for (let j = 0; j < nz - 1; j++) {
    for (let i = 0; i < nx - 1; i++) {
      // the play area's own chunks cover these
      const cx = (xs[i] + xs[i + 1]) / 2;
      const cz = (zs[j] + zs[j + 1]) / 2;
      if (cx > 0 && cx < W && cz > 0 && cz < H) continue;
      const a = j * nx + i;
      const b = a + 1;
      const c = a + nx;
      const d = c + 1;
      indices.push(a, c, b, b, c, d);
    }
  }
  // Skirt: the boundary vertices are 64 m apart, while the terrain's edge follows
  // the heightfield every few metres, so wherever the ground dips between two of
  // them a slit opens between terrain and backdrop and the black sky shows
  // through from inside the play area. A strip hanging SKIRT_M below the
  // boundary, facing inward, closes it (it is behind the terrain everywhere else).
  const ring: number[] = []; // boundary vertex indices, in order around the play area
  const iAt = (v: number, lines: number[]) => lines.indexOf(v);
  const i0 = iAt(0, xs), i1 = iAt(W, xs), j0 = iAt(0, zs), j1 = iAt(H, zs);
  if (i0 >= 0 && i1 >= 0 && j0 >= 0 && j1 >= 0) {
    for (let i = i0; i < i1; i++) ring.push(j0 * nx + i);
    for (let j = j0; j < j1; j++) ring.push(j * nx + i1);
    for (let i = i1; i > i0; i--) ring.push(j1 * nx + i);
    for (let j = j1; j > j0; j--) ring.push(j * nx + i0);
  }
  const base = nx * nz;
  const n = ring.length;
  const pos2 = new Float32Array((base + n) * 3);
  pos2.set(positions);
  const nor2 = new Float32Array((base + n) * 3);
  nor2.set(normals);
  const uv2 = new Float32Array((base + n) * 2);
  uv2.set(uvs);
  ring.forEach((v, k) => {
    pos2.set([positions[v * 3], positions[v * 3 + 1] - SKIRT_M, positions[v * 3 + 2]], (base + k) * 3);
    nor2.set(normals.subarray(v * 3, v * 3 + 3), (base + k) * 3);
    uv2.set(uvs.subarray(v * 2, v * 2 + 2), (base + k) * 2);
  });
  // the ring runs east along the north edge, then south, west and north, so the
  // play area is on its right seen from above; (a, a', b) and (b, a', b') then
  // wind counter-clockwise seen from inside, i.e. face inward
  for (let k = 0; k < n; k++) {
    const a = ring[k];
    const b = ring[(k + 1) % n];
    const a2 = base + k;
    const b2 = base + ((k + 1) % n);
    indices.push(a, a2, b, b, a2, b2);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos2, 3));
  geo.setAttribute('normal', new THREE.BufferAttribute(nor2, 3));
  geo.setAttribute('uv', new THREE.BufferAttribute(uv2, 2));
  geo.setIndex(indices);
  return geo;
}
