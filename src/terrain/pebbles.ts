import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import { inBounds } from '../world/coords';
import type { Heightfield } from './heightfield';

// Instanced pebble scattering: dense close-range grit (3-9 cm) that gives the
// near field real geometric parallax the 25 cm/px ground texture can't
// provide on its own. Purely decorative, same as rocks.ts — the heightfield
// remains the ONLY physics in the game (see heightfield.ts); pebbles are
// deliberately pass-through, not colliders, and are far too small for the
// kinematic suspension model in controller.ts to notice even if they did
// collide.
//
// World space is divided into a grid of 16 m cells — finer than the 64 m
// rock grid because the reject radius here is much smaller (40 m vs 192 m),
// so small cells keep per-rebuild cell counts (and thus rejection work) cheap
// without wasting cycles scanning cell area far outside the reach. Each
// cell's pebble count and layout are fully determined by
// mulberry32(hash(cellX, cellY)) so the same cell always produces the same
// pebbles, in the same order, regardless of when/where the pool is rebuilt
// from — there is no persistent pebble state to save or restore. Density
// reuses the SAME 300 m value-noise "patch" field as rocks.ts (identical hash
// functions mean pebbles cluster wherever rocks cluster, for free) blended
// with a second, shorter 45 m wavelength octave so pebbles also show local
// drift patches at a scale finer than the rock clustering.
//
// Three shared geometries (all displaced icosahedra, no boulder variant —
// pebbles don't get that big) are each hosted in their own capped
// InstancedMesh. update(x,z) is a no-op until the focus has moved 6 m from
// the last rebuild anchor, at which point every cell touching a 40 m radius
// around the new anchor is regenerated. 40 m comfortably exceeds the 25 m
// max camera orbit distance, so the ground directly around the camera is
// always inside the populated radius. Pebbles within that radius fade their
// scale to zero as they approach the 40 m edge (smoothstep 26->40), so
// combined with the 6 m rebuild hysteresis no pebble can ever visibly pop
// in/out.

const CELL_M = 16;
const MAX_DENSITY = 1.2; // pebbles / m^2 at patch = 1 (mean effective density ~0.5 after patch biasing)
const POOL_CAPACITY = 2048; // per variant
const VARIANT_COUNT = 3;
const REBUILD_RADIUS_M = 40;
const REBUILD_HYSTERESIS_M = 6;
const FADE_START_M = 26;
const FADE_END_M = 40;
const PATCH_WAVELENGTH_M = 300;
const PATCH_WAVELENGTH_LOCAL_M = 45;
const PEBBLE_COLOR = 0x8f6a50; // slightly darker than rocks' 0x9a7256 so pebbles read against the ground

/** mulberry32: tiny, fast, deterministic PRNG. Returns a () => [0,1) generator. */
function mulberry32(seed: number): () => number {
  let a = seed | 0;
  return function () {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Deterministic pseudo-random [0,1) for a pair of integers (cell coords, lattice coords, ...). */
function hash2(ix: number, iy: number): number {
  const state = (Math.imul(ix, 374761393) + Math.imul(iy, 668265263)) | 0;
  return mulberry32(state)();
}

const smooth = (t: number): number => t * t * (3 - 2 * t);

/** Value noise with unit lattice spacing, used only for the low-frequency density "patch" field. */
function valueNoise2D(x: number, y: number): number {
  const x0 = Math.floor(x);
  const y0 = Math.floor(y);
  const xf = x - x0;
  const yf = y - y0;
  const h00 = hash2(x0, y0);
  const h10 = hash2(x0 + 1, y0);
  const h01 = hash2(x0, y0 + 1);
  const h11 = hash2(x0 + 1, y0 + 1);
  const sx = smooth(xf);
  const sy = smooth(yf);
  const top = h00 + (h10 - h00) * sx;
  const bot = h01 + (h11 - h01) * sx;
  return top + (bot - top) * sy;
}

/**
 * One of the 3 shared pebble geometries. IcosahedronGeometry is non-indexed,
 * so each face has its own 3 vertices — displacing per-vertex would crack
 * faces apart unless coincident corners (which share a position but not an
 * index) move identically. Keying the displacement hash off the QUANTIZED
 * vertex position (rather than vertex index) guarantees that: any two
 * vertices at the same spot always hash the same and move the same amount.
 */
function buildPebbleGeometry(seed: number): THREE.BufferGeometry {
  const geo = new THREE.IcosahedronGeometry(1, 0); // 20 tris — pebbles are too small on screen to justify more
  const pos = geo.attributes.position;
  const arr = pos.array as Float32Array;
  for (let i = 0; i < arr.length; i += 3) {
    const x = arr[i];
    const y = arr[i + 1];
    const z = arr[i + 2];
    const qx = Math.round(x * 1e3);
    const qy = Math.round(y * 1e3);
    const qz = Math.round(z * 1e3);
    const h = mulberry32(Math.imul(qx, 374761393) ^ Math.imul(qy, 668265263) ^ Math.imul(qz, 2147483647) ^ seed)();
    const amp = 1 + (h * 2 - 1) * 0.35; // ~0.35 radial displacement amplitude
    arr[i] = x * amp;
    arr[i + 1] = y * amp;
    arr[i + 2] = z * amp;
  }
  // flatten the underside for a half-buried look
  for (let i = 0; i < arr.length; i += 3) {
    if (arr[i + 1] < -0.15) arr[i + 1] *= 0.5;
  }
  pos.needsUpdate = true;
  // No computeVertexNormals(): flatShading derives normals from screen-space
  // derivatives per-face, so the (now stale) vertex normal attribute is unused.
  geo.computeBoundingSphere();
  return geo;
}

const geometries: THREE.BufferGeometry[] = [
  buildPebbleGeometry(17),
  buildPebbleGeometry(53),
  buildPebbleGeometry(97),
];

const material = new THREE.MeshStandardMaterial({
  color: PEBBLE_COLOR,
  roughness: 0.95,
  metalness: 0,
  flatShading: true,
});

export class PebbleField {
  readonly group = new THREE.Group();
  private readonly field: Heightfield;
  private readonly meta: TerrainMeta;
  private readonly meshes: THREE.InstancedMesh[];
  private anchorX = Infinity;
  private anchorZ = Infinity;
  private readonly dummy = new THREE.Object3D();
  private readonly tintColor = new THREE.Color();
  private readonly up = new THREE.Vector3(0, 1, 0);
  private readonly yawQuat = new THREE.Quaternion();
  private readonly tumbleQuat = new THREE.Quaternion();
  private readonly tumbleAxis = new THREE.Vector3();

  constructor(field: Heightfield, meta: TerrainMeta) {
    this.field = field;
    this.meta = meta;
    this.meshes = geometries.map((geo) => {
      const mesh = new THREE.InstancedMesh(geo, material, POOL_CAPACITY);
      mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
      // Thousands of sub-decimeter shadow casters would be invisible in the
      // shadow map at this scale, cost a real shadow-pass draw each, and are
      // a prime source of shadow acne — not worth it. They still receive
      // shadows cast by rocks/rover/terrain.
      mesh.castShadow = false;
      mesh.receiveShadow = true;
      // The pool always surrounds the camera/rover, not a fixed point in
      // space — the static per-mesh bounding sphere three would cull against
      // has nothing to do with where the live instances actually are.
      mesh.frustumCulled = false;
      mesh.count = 0;
      this.group.add(mesh);
      return mesh;
    });
  }

  /** Regenerates the instance pools if the focus has moved far enough; otherwise a no-op. */
  update(x: number, z: number): void {
    const dx = x - this.anchorX;
    const dz = z - this.anchorZ;
    if (dx * dx + dz * dz < REBUILD_HYSTERESIS_M * REBUILD_HYSTERESIS_M) return;
    this.anchorX = x;
    this.anchorZ = z;
    this.rebuild(x, z);
  }

  private rebuild(anchorX: number, anchorZ: number): void {
    const counts = new Array<number>(VARIANT_COUNT).fill(0);
    const cellReach = REBUILD_RADIUS_M + CELL_M; // generous margin so no partially-overlapping cell is missed
    const cx0 = Math.floor((anchorX - cellReach) / CELL_M);
    const cx1 = Math.floor((anchorX + cellReach) / CELL_M);
    const cz0 = Math.floor((anchorZ - cellReach) / CELL_M);
    const cz1 = Math.floor((anchorZ + cellReach) / CELL_M);

    for (let cz = cz0; cz <= cz1; cz++) {
      for (let cx = cx0; cx <= cx1; cx++) {
        const cellX0 = cx * CELL_M;
        const cellZ0 = cz * CELL_M;
        // playable-region + radius reject, cell-granularity
        if (cellX0 + CELL_M < 0 || cellZ0 + CELL_M < 0) continue;
        if (cellX0 > this.meta.width_m || cellZ0 > this.meta.height_m) continue;
        const cellCx = cellX0 + CELL_M / 2;
        const cellCz = cellZ0 + CELL_M / 2;
        const distToAnchor = Math.hypot(cellCx - anchorX, cellCz - anchorZ);
        if (distToAnchor > REBUILD_RADIUS_M + CELL_M * Math.SQRT1_2) continue;

        this.populateCell(cx, cz, cellX0, cellZ0, anchorX, anchorZ, counts);
      }
    }

    for (let v = 0; v < this.meshes.length; v++) {
      const mesh = this.meshes[v];
      mesh.count = counts[v];
      mesh.instanceMatrix.needsUpdate = true;
      // instanceColor only exists once setColorAt has been called at least
      // once; guard rather than assume, since a variant could legitimately
      // get zero pebbles in a given rebuild (and thus never allocate it).
      if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    }
  }

  private populateCell(
    cx: number,
    cz: number,
    cellX0: number,
    cellZ0: number,
    anchorX: number,
    anchorZ: number,
    counts: number[],
  ): void {
    const cellCx = cellX0 + CELL_M / 2;
    const cellCz = cellZ0 + CELL_M / 2;
    const n300 = valueNoise2D(cellCx / PATCH_WAVELENGTH_M, cellCz / PATCH_WAVELENGTH_M);
    const n45 = valueNoise2D(cellCx / PATCH_WAVELENGTH_LOCAL_M, cellCz / PATCH_WAVELENGTH_LOCAL_M);
    // Same 300 m octave as rocks.ts (pebbles cluster where rocks cluster, for
    // free from the identical hash functions) blended with a shorter 45 m
    // octave so pebbles also show local drift patches at a finer scale than
    // the rock clustering.
    const patch = THREE.MathUtils.clamp(n300 * 1.6 - 0.45, 0, 1) * (0.4 + 0.6 * n45);
    const count = Math.round(CELL_M * CELL_M * MAX_DENSITY * patch);
    if (count <= 0) return;

    const rng = mulberry32(hash2(cx, cz));
    for (let i = 0; i < count; i++) {
      // Fixed draw order so a cell's layout is 100% reproducible.
      const rx = rng();
      const rz = rng();
      const sizeRoll = rng();
      const yawRoll = rng();
      const tumbleAngleRoll = rng();
      const tumbleAxisXRoll = rng();
      const tumbleAxisYRoll = rng();
      const tumbleAxisZRoll = rng();
      const variantRoll = rng();
      const tintRoll = rng();

      const x = cellX0 + rx * CELL_M;
      const z = cellZ0 + rz * CELL_M;
      if (!inBounds(this.meta, x, z)) continue;

      // 3-9 cm: below ~3 cm a pebble is sub-pixel shimmer past ~15 m and
      // buys nothing for the geometric-parallax goal this field exists for.
      const s = 0.03 + 0.06 * sizeRoll * sizeRoll;

      const distToAnchor = Math.hypot(x - anchorX, z - anchorZ);
      const fade = 1 - THREE.MathUtils.smoothstep(distToAnchor, FADE_START_M, FADE_END_M);
      if (fade <= 0) continue;

      const variant = Math.min(VARIANT_COUNT - 1, Math.floor(variantRoll * VARIANT_COUNT));
      if (counts[variant] >= POOL_CAPACITY) continue; // pool full: stop filling this variant, no crash

      const y = this.field.heightAt(x, z) - 0.3 * s;

      // No gradientAt/terrain-normal tilt here: at 3-9 cm a random axis
      // tumble is visually indistinguishable from actually orienting to the
      // slope, and skipping the gradient sample halves this field's
      // per-instance rebuild cost.
      this.tumbleAxis.set(tumbleAxisXRoll * 2 - 1, tumbleAxisYRoll * 2 - 1, tumbleAxisZRoll * 2 - 1).normalize();
      this.tumbleQuat.setFromAxisAngle(this.tumbleAxis, tumbleAngleRoll * 0.5);
      this.yawQuat.setFromAxisAngle(this.up, yawRoll * Math.PI * 2);

      this.dummy.position.set(x, y, z);
      this.dummy.quaternion.copy(this.tumbleQuat).multiply(this.yawQuat);
      this.dummy.scale.setScalar(s * fade);
      this.dummy.updateMatrix();

      const slot = counts[variant]++;
      const mesh = this.meshes[variant];
      mesh.setMatrixAt(slot, this.dummy.matrix);
      const tint = 1 + (tintRoll * 2 - 1) * 0.15;
      this.tintColor.setScalar(tint);
      mesh.setColorAt(slot, this.tintColor);
    }
  }
}
