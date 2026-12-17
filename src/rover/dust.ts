import * as THREE from 'three';
import type { DustProfile } from '../bodies/types';
import { PERSEVERANCE_DUST, type DustParams } from './vehicles';

// Wheel dust, in one of two modes chosen by the body's DustProfile:
// - 'puff' (Mars): a small recycled pool of soft sprites kicked up behind the
//   rover that drift up and fade, held up by the thin atmosphere.
// - 'ballistic' (Moon): grains thrown off the wheels in clean parabolas under
//   the body's gravity. Nothing slows or holds them, so each one flies its arc
//   and vanishes the moment it lands: no drift, no lingering haze. Grains
//   leave the vehicle's own wheels (vehicles.ts DustParams); wheels listed
//   as `roosterTail` also throw a steep fan off the back of the tread that
//   grows with speed.

const COUNT = 90;
const BALLISTIC_COUNT = 2400;

export class DustEmitter {
  readonly points: THREE.Points;
  private readonly positions: Float32Array;
  private readonly velocities: Float32Array;
  private readonly life: Float32Array;
  private readonly geo: THREE.BufferGeometry;
  private readonly profile: DustProfile;
  private readonly groundAt: ((x: number, z: number) => number) | null;
  private readonly count: number;
  private cursor = 0;
  private emitDebt = 0;
  private liveCount = 0;
  private roosterDebt = 0;
  private readonly wheels: [number, number][];
  private readonly rooster: number[];

  /** `groundAt` (world height at x, z) is where ballistic grains land; puffs ignore it. */
  constructor(
    profile: DustProfile,
    groundAt: ((x: number, z: number) => number) | null = null,
    wheels: DustParams = PERSEVERANCE_DUST,
  ) {
    this.profile = profile;
    this.wheels = wheels.wheels;
    this.rooster = wheels.roosterTail;
    this.groundAt = groundAt;
    const ballistic = profile.mode === 'ballistic';
    this.count = ballistic ? BALLISTIC_COUNT : COUNT;
    this.positions = new Float32Array(this.count * 3).fill(-9999);
    this.velocities = new Float32Array(this.count * 3);
    this.life = new Float32Array(this.count);
    this.geo = new THREE.BufferGeometry();
    this.geo.setAttribute('position', new THREE.BufferAttribute(this.positions, 3));
    const mat = ballistic
      ? new THREE.PointsMaterial({
          map: makeGrainTexture(),
          color: profile.color,
          size: 0.055,
          transparent: true,
          opacity: 0.9,
          depthWrite: false,
          sizeAttenuation: true,
        })
      : new THREE.PointsMaterial({
          map: makePuffTexture(),
          color: profile.color,
          size: 1.1,
          transparent: true,
          opacity: 0.28,
          depthWrite: false,
          sizeAttenuation: true,
        });
    this.points = new THREE.Points(this.geo, mat);
    this.points.frustumCulled = false;
  }

  /** Grains (or puffs) currently in the air. */
  get live(): number {
    return this.liveCount;
  }

  /** Highest live particle above the ground beneath it, metres (0 if none). */
  maxHeight(): number {
    let m = 0;
    for (let i = 0; i < this.count; i++) {
      if (this.life[i] <= 0) continue;
      const x = this.positions[i * 3];
      const z = this.positions[i * 3 + 2];
      const g = this.groundAt ? this.groundAt(x, z) : 0;
      m = Math.max(m, this.positions[i * 3 + 1] - g);
    }
    return m;
  }

  update(dt: number, roverPos: THREE.Vector3, heading: number, speed: number): void {
    if (this.profile.mode === 'ballistic') {
      this.updateBallistic(dt, roverPos, heading, speed);
      return;
    }
    // emit behind the rover proportional to speed
    if (Math.abs(speed) > 0.8 && Math.random() < Math.abs(speed) * 0.16) {
      const i = this.cursor;
      this.cursor = (this.cursor + 1) % COUNT;
      const back = new THREE.Vector3(Math.sin(heading), 0, Math.cos(heading));
      const side = (Math.random() - 0.5) * 2.2;
      this.positions[i * 3] = roverPos.x + back.x * 1.4 + back.z * side;
      this.positions[i * 3 + 1] = roverPos.y + 0.15;
      this.positions[i * 3 + 2] = roverPos.z + back.z * 1.4 - back.x * side;
      this.velocities[i * 3] = back.x * 0.6 + (Math.random() - 0.5) * 0.4;
      this.velocities[i * 3 + 1] = 0.45 + Math.random() * 0.4;
      this.velocities[i * 3 + 2] = back.z * 0.6 + (Math.random() - 0.5) * 0.4;
      this.life[i] = 1;
    }
    let live = 0;
    for (let i = 0; i < COUNT; i++) {
      if (this.life[i] <= 0) continue;
      this.life[i] -= dt * 0.7;
      this.positions[i * 3] += this.velocities[i * 3] * dt;
      this.positions[i * 3 + 1] += this.velocities[i * 3 + 1] * dt;
      this.positions[i * 3 + 2] += this.velocities[i * 3 + 2] * dt;
      if (this.life[i] <= 0) this.positions[i * 3 + 1] = -9999;
      else live++;
    }
    this.liveCount = live;
    (this.geo.attributes.position as THREE.BufferAttribute).needsUpdate = true;
  }

  private updateBallistic(dt: number, roverPos: THREE.Vector3, heading: number, speed: number): void {
    const g = this.profile.gravity ?? 1.62;
    const s = Math.abs(speed);
    // grains per second, rising with speed; nothing below a crawl
    if (s > 0.5) this.emitDebt += dt * 30 * s;
    // unit vectors: forward (direction of travel) and right, world XZ
    const dir = speed >= 0 ? 1 : -1;
    const fx = -Math.sin(heading) * dir;
    const fz = -Math.cos(heading) * dir;
    const rx = -fz;
    const rz = fx;
    // rooster tails: a denser, steeper fan off the rear of the listed wheels,
    // growing faster than linearly with speed
    if (this.rooster.length && s > 1) this.roosterDebt += dt * 28 * s * s;
    while (this.roosterDebt >= 1) {
      this.roosterDebt -= 1;
      const i = this.cursor;
      this.cursor = (this.cursor + 1) % this.count;
      const [side, behind] = this.wheels[this.rooster[Math.floor(Math.random() * this.rooster.length)]];
      // off the tread as it lifts from the ground behind the contact patch:
      // ground-frame velocity of a rim point there is forward and up, both a
      // fraction of the rover's speed; the rover outruns them
      const px = roverPos.x + rx * side * dir - fx * (behind + 0.35);
      const pz = roverPos.z + rz * side * dir - fz * (behind + 0.35);
      this.positions[i * 3] = px;
      this.positions[i * 3 + 1] = (this.groundAt ? this.groundAt(px, pz) : roverPos.y) + 0.12;
      this.positions[i * 3 + 2] = pz;
      const a = 0.35 + 0.5 * Math.random(); // launch angle above the horizontal, backwards from the rim
      const v = s * (0.35 + 0.35 * Math.random());
      const fwd = s * 0.55 - Math.cos(a) * v * 0.6; // still moving forward, slower than the rover
      const up = Math.sin(a) * v;
      const lat = (Math.random() - 0.5) * 0.35 * s;
      this.velocities[i * 3] = fx * fwd + rx * lat;
      this.velocities[i * 3 + 1] = up;
      this.velocities[i * 3 + 2] = fz * fwd + rz * lat;
      this.life[i] = 1;
    }
    while (this.emitDebt >= 1) {
      this.emitDebt -= 1;
      const i = this.cursor;
      this.cursor = (this.cursor + 1) % this.count;
      const [side, behind] = this.wheels[Math.floor(Math.random() * this.wheels.length)];
      // thrown off the back-top of the tread: from the contact patch, up and
      // forward at a fraction of the rover's speed, so the rover outruns them
      // and they land behind it
      const px = roverPos.x + rx * side * dir - fx * (behind + 0.3);
      const pz = roverPos.z + rz * side * dir - fz * (behind + 0.3);
      this.positions[i * 3] = px;
      this.positions[i * 3 + 1] = (this.groundAt ? this.groundAt(px, pz) : roverPos.y) + 0.05;
      this.positions[i * 3 + 2] = pz;
      const fwd = s * (0.15 + 0.45 * Math.random());
      const up = s * (0.15 + 0.3 * Math.random());
      const lat = (Math.random() - 0.5) * 0.5 * s + Math.sign(side) * 0.15 * s * Math.random();
      this.velocities[i * 3] = fx * fwd + rx * lat;
      this.velocities[i * 3 + 1] = up;
      this.velocities[i * 3 + 2] = fz * fwd + rz * lat;
      this.life[i] = 1;
    }
    let live = 0;
    for (let i = 0; i < this.count; i++) {
      if (this.life[i] <= 0) continue;
      this.velocities[i * 3 + 1] -= g * dt;
      this.positions[i * 3] += this.velocities[i * 3] * dt;
      this.positions[i * 3 + 1] += this.velocities[i * 3 + 1] * dt;
      this.positions[i * 3 + 2] += this.velocities[i * 3 + 2] * dt;
      const x = this.positions[i * 3];
      const z = this.positions[i * 3 + 2];
      const ground = this.groundAt ? this.groundAt(x, z) : roverPos.y;
      // landed (on its way down): gone, no settling cloud
      if (this.velocities[i * 3 + 1] < 0 && this.positions[i * 3 + 1] <= ground) {
        this.life[i] = 0;
        this.positions[i * 3 + 1] = -9999;
      } else live++;
    }
    this.liveCount = live;
    (this.geo.attributes.position as THREE.BufferAttribute).needsUpdate = true;
  }
}

function makePuffTexture(): THREE.Texture {
  const size = 64;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,.9)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return new THREE.CanvasTexture(canvas);
}

/** A small hard-edged clump: ballistic grains read as specks, not smoke. */
function makeGrainTexture(): THREE.Texture {
  const size = 32;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const g = ctx.createRadialGradient(16, 16, 0, 16, 16, 16);
  g.addColorStop(0, 'rgba(255,255,255,1)');
  g.addColorStop(0.55, 'rgba(255,255,255,.85)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, size, size);
  return new THREE.CanvasTexture(canvas);
}
