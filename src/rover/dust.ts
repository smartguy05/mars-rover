import * as THREE from 'three';
import type { DustProfile } from '../bodies/types';

// Wheel-dust puffs: a small recycled pool of soft sprites kicked up behind
// the rover while it drives.

const COUNT = 90;

export class DustEmitter {
  readonly points: THREE.Points;
  private readonly positions: Float32Array;
  private readonly velocities: Float32Array;
  private readonly life: Float32Array;
  private readonly geo: THREE.BufferGeometry;
  private cursor = 0;

  constructor(profile: DustProfile) {
    this.positions = new Float32Array(COUNT * 3).fill(-9999);
    this.velocities = new Float32Array(COUNT * 3);
    this.life = new Float32Array(COUNT);
    this.geo = new THREE.BufferGeometry();
    this.geo.setAttribute('position', new THREE.BufferAttribute(this.positions, 3));
    const mat = new THREE.PointsMaterial({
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

  update(dt: number, roverPos: THREE.Vector3, heading: number, speed: number): void {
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
    for (let i = 0; i < COUNT; i++) {
      if (this.life[i] <= 0) continue;
      this.life[i] -= dt * 0.7;
      this.positions[i * 3] += this.velocities[i * 3] * dt;
      this.positions[i * 3 + 1] += this.velocities[i * 3 + 1] * dt;
      this.positions[i * 3 + 2] += this.velocities[i * 3 + 2] * dt;
      if (this.life[i] <= 0) this.positions[i * 3 + 1] = -9999;
    }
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
