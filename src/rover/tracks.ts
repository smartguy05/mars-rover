import * as THREE from 'three';
import type { Heightfield } from '../terrain/heightfield';
import { PERSEVERANCE_TRACKS, type TrackParams } from './vehicles';

// Wheel tracks: two ribbons of ground-hugging quads laid down behind the
// rover's left and right wheel lines, multiply-blended so they darken the
// real imagery underneath (compressed regolith reads darker than the dusty
// surface). A ring buffer keeps the most recent ~400 m per side. Gauge,
// width and the tread imprint are the vehicle's (vehicles.ts TrackParams).

const STEP_M = 0.22; // new quad every this much travel
const MAX_QUADS = 1800;
const LIFT = 0.035; // above the heightfield, clear of LOD triangulation error
const TEX_REPEAT_M = 0.9;

function treadTexture(tread: TrackParams['tread']): THREE.Texture {
  const w = 64;
  const h = 128;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, w, h);
  // pressed-in band, soft at the edges
  const band = ctx.createLinearGradient(0, 0, w, 0);
  band.addColorStop(0, 'rgba(120,105,95,0)');
  band.addColorStop(0.22, 'rgba(120,105,95,0.55)');
  band.addColorStop(0.78, 'rgba(120,105,95,0.55)');
  band.addColorStop(1, 'rgba(120,105,95,0)');
  ctx.fillStyle = band;
  ctx.fillRect(0, 0, w, h);
  if (tread === 'chevron') {
    // the LRV's titanium chevrons: a V across the tread every few centimetres
    ctx.strokeStyle = 'rgba(70,58,50,0.6)';
    ctx.lineWidth = 3;
    for (let y = 0; y < h; y += 12) {
      ctx.beginPath();
      ctx.moveTo(8, y + 9);
      ctx.lineTo(w / 2, y + 2);
      ctx.lineTo(w - 8, y + 9);
      ctx.stroke();
    }
  }
  // grouser imprints: Perseverance's gently curved cleats
  ctx.strokeStyle = 'rgba(70,58,50,0.55)';
  ctx.lineWidth = 2.2;
  for (let y = 0; y < h && tread === 'grouser'; y += 16) {
    ctx.beginPath();
    for (let x = 10; x <= w - 10; x += 2) {
      const yy = y + 8 + Math.sin(((x - 10) / (w - 20)) * Math.PI * 2) * 3;
      if (x === 10) ctx.moveTo(x, yy);
      else ctx.lineTo(x, yy);
    }
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

class Ribbon {
  cursor = 0;
  hasLast = false;
  readonly lastL = new THREE.Vector3();
  readonly lastR = new THREE.Vector3();
  readonly lastC = new THREE.Vector2();
  lastV = 0;
}

export class WheelTracks {
  readonly mesh: THREE.Mesh;
  private readonly field: Heightfield;
  private readonly sides = [new Ribbon(), new Ribbon()];
  private readonly posAttr: THREE.BufferAttribute;
  private readonly uvAttr: THREE.BufferAttribute;
  private readonly positions: Float32Array;
  private readonly uvs: Float32Array;
  private readonly halfGauge: number;
  private readonly treadHalfWidth: number;

  constructor(field: Heightfield, params: TrackParams = PERSEVERANCE_TRACKS) {
    this.field = field;
    this.halfGauge = params.halfGauge;
    this.treadHalfWidth = params.treadHalfWidth;
    // both ribbons share one geometry: side 0 owns the first half
    this.positions = new Float32Array(2 * MAX_QUADS * 18);
    this.uvs = new Float32Array(2 * MAX_QUADS * 12);
    const geo = new THREE.BufferGeometry();
    this.posAttr = new THREE.BufferAttribute(this.positions, 3).setUsage(THREE.DynamicDrawUsage);
    this.uvAttr = new THREE.BufferAttribute(this.uvs, 2).setUsage(THREE.DynamicDrawUsage);
    geo.setAttribute('position', this.posAttr);
    geo.setAttribute('uv', this.uvAttr);
    const mat = new THREE.MeshBasicMaterial({
      map: treadTexture(params.tread),
      blending: THREE.MultiplyBlending,
      transparent: true,
      depthWrite: false,
      side: THREE.DoubleSide,
      fog: false,
      toneMapped: false,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    });
    this.mesh = new THREE.Mesh(geo, mat);
    this.mesh.frustumCulled = false;
    this.mesh.renderOrder = 1;
    this.mesh.userData.noAO = true;
  }

  /** Break the ribbons (after a teleport) so no quad spans the jump. */
  lift(): void {
    for (const s of this.sides) s.hasLast = false;
  }

  update(x: number, z: number, heading: number): void {
    const rightX = Math.cos(heading);
    const rightZ = -Math.sin(heading);
    let dirty = false;
    for (let i = 0; i < 2; i++) {
      const s = this.sides[i];
      const sign = i === 0 ? -1 : 1;
      const cx = x + rightX * this.halfGauge * sign;
      const cz = z + rightZ * this.halfGauge * sign;
      if (s.hasLast) {
        const d = Math.hypot(cx - s.lastC.x, cz - s.lastC.y);
        if (d < STEP_M) continue;
        if (d > 3) s.hasLast = false; // moved without driving
      }
      const lx = cx - rightX * this.treadHalfWidth;
      const lz = cz - rightZ * this.treadHalfWidth;
      const rx = cx + rightX * this.treadHalfWidth;
      const rz = cz + rightZ * this.treadHalfWidth;
      const L = new THREE.Vector3(lx, this.field.heightAt(lx, lz) + LIFT, lz);
      const R = new THREE.Vector3(rx, this.field.heightAt(rx, rz) + LIFT, rz);
      if (s.hasLast) {
        const v0 = s.lastV;
        const v1 = v0 + Math.hypot(cx - s.lastC.x, cz - s.lastC.y) / TEX_REPEAT_M;
        this.writeQuad(i, s, s.lastL, s.lastR, L, R, v0, v1);
        s.lastV = v1 % 64;
        dirty = true;
      }
      s.lastL.copy(L);
      s.lastR.copy(R);
      s.lastC.set(cx, cz);
      s.hasLast = true;
    }
    if (dirty) {
      this.posAttr.needsUpdate = true;
      this.uvAttr.needsUpdate = true;
    }
  }

  private writeQuad(
    side: number, s: Ribbon,
    aL: THREE.Vector3, aR: THREE.Vector3, bL: THREE.Vector3, bR: THREE.Vector3,
    v0: number, v1: number,
  ): void {
    const q = side * MAX_QUADS + s.cursor;
    s.cursor = (s.cursor + 1) % MAX_QUADS;
    const p = this.positions;
    const u = this.uvs;
    const verts: [THREE.Vector3, number, number][] = [
      [aL, 0, v0], [aR, 1, v0], [bL, 0, v1],
      [aR, 1, v0], [bR, 1, v1], [bL, 0, v1],
    ];
    for (let k = 0; k < 6; k++) {
      const [pos, uu, vv] = verts[k];
      p[q * 18 + k * 3] = pos.x;
      p[q * 18 + k * 3 + 1] = pos.y;
      p[q * 18 + k * 3 + 2] = pos.z;
      u[q * 12 + k * 2] = uu;
      u[q * 12 + k * 2 + 1] = vv;
    }
  }
}
