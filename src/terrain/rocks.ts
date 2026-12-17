import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import { inBounds } from '../world/coords';
import type { Heightfield } from './heightfield';
import { buildRockGeometry, createRockMaterial, rockColor, rockPalette, type RockPalette } from './rockMaterial';
import type { RockProfile } from '../bodies/types';

// Instanced rock scattering: purely visual set-dressing. The heightfield
// remains the ONLY physics in the game (see heightfield.ts) — rocks are
// deliberately pass-through, not colliders. Most rocks are well under the
// 0.26 m wheel radius anyway, so the rover would barely notice them even if
// they did collide; treating them as decoration keeps the kinematic
// suspension model in controller.ts untouched.
//
// World space is divided into a grid of 64 m cells. Each cell's rock count
// and layout are fully determined by mulberry32(hash(cellX, cellY)) so the
// same cell always produces the same rocks, in the same order, regardless of
// when/where the pool is rebuilt from — there is no persistent rock state to
// save or restore. A cheap low-frequency value-noise "patch" field biases
// rock density so rocks cluster instead of spreading uniformly (~30% of
// cells come out near-empty).
//
// Six shared shapes (4 rubble + 2 boulders, see rockMaterial.ts), each at two
// levels of detail and each LOD in its own capped InstancedMesh: rocks within
// NEAR_M of the rebuild anchor get the dense mesh, the rest the coarse one
// (same shape, a quarter of the triangles). update(x,z) is a no-op until the
// focus has moved 24 m from the last rebuild anchor, at which point every cell
// touching a 192 m radius around the new anchor is regenerated. Rocks within
// that radius fade their scale to zero as they approach the 192 m edge
// (smoothstep 150→192 on Mars; the band is the body's RockProfile.rockFadeM,
// and the Moon's starts much nearer so there is no visible ring), so combined with the 24 m rebuild hysteresis no rock
// can ever visibly pop in/out.

const CELL_M = 64;
const POOL_CAPACITY = 1200; // per far-LOD variant
const NEAR_CAPACITY = 500; // per near-LOD variant
const NEAR_M = 56; // from the rebuild anchor, i.e. always >= 32 m from the rover
const SMALL_VARIANTS = 4;
const BOULDER_VARIANTS = 2;
const VARIANT_COUNT = SMALL_VARIANTS + BOULDER_VARIANTS;
const BOULDER_PROB = 0.02;
const SINK = 0.12; // fraction of the radius below ground (rockMaterial's dust line assumes this)
const REBUILD_HYSTERESIS_M = 24;
const PATCH_WAVELENGTH_M = 300;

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

const SHAPES = [
  { seed: 11, cuts: 7 },
  { seed: 47, cuts: 9 },
  { seed: 89, cuts: 6 },
  { seed: 157, cuts: 10 },
  { seed: 131, cuts: 9 }, // boulders
  { seed: 211, cuts: 12 },
];
// [far, near] geometry per shape
const geometries = SHAPES.map(({ seed, cuts }, v) => {
  const boulder = v >= SMALL_VARIANTS;
  return [
    buildRockGeometry({ detail: boulder ? 2 : 1, seed, cuts }),
    buildRockGeometry({ detail: boulder ? 3 : 2, seed, cuts }),
  ];
});

export class RockField {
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
  private readonly tiltQuat = new THREE.Quaternion();
  private readonly normalVec = new THREE.Vector3();
  private readonly blendedNormal = new THREE.Vector3();
  /** rocks / m^2 at patch = 1 */
  private readonly maxDensity: number;
  private readonly palette: RockPalette;
  /** pool radius around the rebuild anchor = where the scale fade reaches zero */
  private readonly radiusM: number;
  private readonly fadeStartM: number;

  constructor(field: Heightfield, meta: TerrainMeta, profile: RockProfile) {
    this.field = field;
    this.meta = meta;
    this.maxDensity = profile.rockDensity;
    this.palette = rockPalette(profile.palette);
    [this.fadeStartM, this.radiusM] = profile.rockFadeM;
    const material = createRockMaterial({ dustColor: profile.dustColor, shadeFill: profile.shadeFill });
    // meshes[v * 2 + lod]
    this.meshes = geometries.flatMap((lods) =>
      lods.map((geo, lod) => {
        const mesh = new THREE.InstancedMesh(geo, material, lod ? NEAR_CAPACITY : POOL_CAPACITY);
        mesh.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        // The pool always surrounds the camera/rover, not a fixed point in
        // space — the static per-mesh bounding sphere three would cull against
        // has nothing to do with where the live instances actually are.
        mesh.frustumCulled = false;
        mesh.count = 0;
        this.group.add(mesh);
        return mesh;
      }),
    );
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
    const counts = new Array<number>(VARIANT_COUNT * 2).fill(0);
    const cellReach = this.radiusM + CELL_M; // generous margin so no partially-overlapping cell is missed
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
        if (distToAnchor > this.radiusM + CELL_M * Math.SQRT1_2) continue;

        this.populateCell(cx, cz, cellX0, cellZ0, anchorX, anchorZ, counts);
      }
    }

    for (let v = 0; v < this.meshes.length; v++) {
      const mesh = this.meshes[v];
      mesh.count = counts[v];
      mesh.instanceMatrix.needsUpdate = true;
      // instanceColor only exists once setColorAt has been called at least
      // once; guard rather than assume, since a variant could legitimately
      // get zero rocks in a given rebuild (and thus never allocate it).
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
    const patchNoise = valueNoise2D(cellCx / PATCH_WAVELENGTH_M, cellCz / PATCH_WAVELENGTH_M);
    const patch = THREE.MathUtils.clamp(patchNoise * 1.6 - 0.45, 0, 1);
    const count = Math.round(CELL_M * CELL_M * this.maxDensity * patch);
    if (count <= 0) return;

    const rng = mulberry32(hash2(cx, cz));
    for (let i = 0; i < count; i++) {
      // Fixed draw order so a cell's layout is 100% reproducible.
      const rx = rng();
      const rz = rng();
      const boulderRoll = rng();
      const sizeRoll = rng();
      const yawRoll = rng();
      const variantRoll = rng();
      const tintRoll = rng();
      const paletteRoll = rng();
      const stretchX = 0.8 + 0.45 * rng();
      const stretchY = 0.7 + 0.5 * rng();

      const x = cellX0 + rx * CELL_M;
      const z = cellZ0 + rz * CELL_M;
      if (!inBounds(this.meta, x, z)) continue;

      const isBoulder = boulderRoll < BOULDER_PROB;
      const s = isBoulder ? 0.8 + sizeRoll : 0.1 + 0.5 * sizeRoll * sizeRoll;
      const squat = isBoulder ? 0.6 : 1; // boulders are broad, not monoliths

      const distToAnchor = Math.hypot(x - anchorX, z - anchorZ);
      const fade = 1 - THREE.MathUtils.smoothstep(distToAnchor, this.fadeStartM, this.radiusM);
      if (fade <= 0) continue;

      const shape = isBoulder
        ? SMALL_VARIANTS + Math.min(BOULDER_VARIANTS - 1, Math.floor(variantRoll * BOULDER_VARIANTS))
        : Math.min(SMALL_VARIANTS - 1, Math.floor(variantRoll * SMALL_VARIANTS));
      let variant = shape * 2 + (distToAnchor < NEAR_M ? 1 : 0);
      if (variant & 1 && counts[variant] >= NEAR_CAPACITY) variant--; // near pool full: use the coarse mesh
      if (counts[variant] >= this.meshes[variant].instanceMatrix.count) continue; // pool full: skip, no crash

      const y = this.field.heightAt(x, z) - SINK * s;

      const grad = this.field.gradientAt(x, z);
      const inv = 1 / Math.hypot(grad.dx, 1, grad.dz);
      this.normalVec.set(-grad.dx * inv, inv, -grad.dz * inv);
      // blend 40% of the way from world-up toward the terrain normal
      this.blendedNormal.copy(this.up).lerp(this.normalVec, 0.4).normalize();
      this.tiltQuat.setFromUnitVectors(this.up, this.blendedNormal);
      this.yawQuat.setFromAxisAngle(this.up, yawRoll * Math.PI * 2);

      this.dummy.position.set(x, y, z);
      this.dummy.quaternion.copy(this.tiltQuat).multiply(this.yawQuat);
      this.dummy.scale.set(s * fade * stretchX, s * fade * stretchY * squat, s * fade);
      this.dummy.updateMatrix();

      const slot = counts[variant]++;
      const mesh = this.meshes[variant];
      mesh.setMatrixAt(slot, this.dummy.matrix);
      rockColor(this.tintColor, this.palette, paletteRoll, tintRoll);
      mesh.setColorAt(slot, this.tintColor);
    }
  }
}
