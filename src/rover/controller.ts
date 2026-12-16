import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import { inBounds } from '../world/coords';
import type { Heightfield } from '../terrain/heightfield';
import type { RoverModel } from './model';

// Kinematic rover: no physics engine. Position advances along heading with
// slope-scaled speed; body pose is fitted to the terrain by sampling the
// heightfield at the four wheel-footprint corners and damping pitch/roll.

const MAX_SPEED = 5; // m/s — arcade speed (real Perseverance tops out at 0.042 m/s)
const ACCEL = 4;
const BRAKE = 8;
const DRAG = 1.6;
export const STEER_RATE = 1.5; // rad/s at standstill
const WHEEL_RADIUS = 0.26;
const FOOT_X = 1.15; // wheel footprint half-extents
const FOOT_Z = 1.15;
export const SLOPE_FADE = 0.45; // slope (tan) where uphill traction hits zero ≈ 24°
const POSE_DAMP = 6; // 1/s

export interface RoverInput {
  throttle: number; // -1..1
  steer: number; // -1..1 (positive = left)
}

export class RoverController {
  readonly position = new THREE.Vector3();
  heading = 0; // radians, 0 = -Z (north), positive turns left (CCW from above)
  speed = 0;
  odometerM = 0;
  readonly input: RoverInput = { throttle: 0, steer: 0 };

  private pitch = 0;
  private roll = 0;
  private readonly model: RoverModel;
  private readonly field: Heightfield;
  private readonly meta: TerrainMeta;

  constructor(model: RoverModel, field: Heightfield, meta: TerrainMeta, spawnX: number, spawnZ: number) {
    this.model = model;
    this.field = field;
    this.meta = meta;
    this.position.set(spawnX, field.heightAt(spawnX, spawnZ), spawnZ);
  }

  get wheelAngles(): number[] {
    return this.model.wheels.map((w) => w.rotation.x);
  }

  get forward(): THREE.Vector3 {
    return new THREE.Vector3(-Math.sin(this.heading), 0, -Math.cos(this.heading));
  }

  update(dt: number): void {
    const { throttle, steer } = this.input;

    // steering authority tapers with speed so it never feels twitchy
    const steerAuthority = STEER_RATE / (1 + Math.abs(this.speed) * 0.45);
    if (Math.abs(this.speed) > 0.05) {
      this.heading += steer * steerAuthority * Math.sign(this.speed) * dt;
    }

    // slope along heading: positive = climbing
    const fwd = this.forward;
    const g = this.field.gradientAt(this.position.x, this.position.z);
    const slope = g.dx * fwd.x + g.dz * fwd.z;

    let target = throttle * MAX_SPEED;
    if (target * this.speed >= 0 && Math.sign(target) !== 0) {
      const climbing = slope * Math.sign(target);
      const traction = THREE.MathUtils.clamp(1 - climbing / SLOPE_FADE, 0, 1.25);
      target *= traction;
    }
    const rate = Math.abs(target) < Math.abs(this.speed) ? BRAKE : ACCEL;
    const k = 1 - Math.exp(-(rate / MAX_SPEED) * 2 * dt * MAX_SPEED);
    this.speed += (target - this.speed) * k;
    if (throttle === 0) this.speed -= this.speed * DRAG * dt;

    const step = this.speed * dt;
    const nx = this.position.x + fwd.x * step;
    const nz = this.position.z + fwd.z * step;
    if (inBounds(this.meta, nx, nz, 8)) {
      this.position.x = nx;
      this.position.z = nz;
      this.odometerM += Math.abs(step);
    } else {
      this.speed = 0; // soft wall at the region edge
    }

    this.fitPose(dt);
    this.animateWheels(dt, steer);
  }

  private fitPose(dt: number): void {
    const { x, z } = this.position;
    const sin = Math.sin(this.heading);
    const cos = Math.cos(this.heading);
    // wheel footprint corners in world space (local +x right, -z forward),
    // rotated about Y by heading
    const corner = (lx: number, lz: number) =>
      this.field.heightAt(x + lx * cos + lz * sin, z - lx * sin + lz * cos);
    const fl = corner(-FOOT_X, -FOOT_Z);
    const fr = corner(FOOT_X, -FOOT_Z);
    const bl = corner(-FOOT_X, FOOT_Z);
    const br = corner(FOOT_X, FOOT_Z);

    this.position.y = (fl + fr + bl + br) / 4 + WHEEL_RADIUS * 0.4;

    const targetPitch = Math.atan2((fl + fr - bl - br) / 2, 2 * FOOT_Z);
    const targetRoll = Math.atan2((fr + br - fl - bl) / 2, 2 * FOOT_X);
    const k = 1 - Math.exp(-POSE_DAMP * dt);
    this.pitch += (targetPitch - this.pitch) * k;
    this.roll += (targetRoll - this.roll) * k;

    this.model.root.position.copy(this.position);
    this.model.root.position.y -= WHEEL_RADIUS * 0.4; // model origin sits at wheel contact
    this.model.root.quaternion.setFromEuler(new THREE.Euler(this.pitch, this.heading, this.roll, 'YXZ'));
  }

  private animateWheels(dt: number, steer: number): void {
    const spin = (this.speed / WHEEL_RADIUS) * dt * this.model.wheelSpinSign;
    for (const w of this.model.wheels) w.rotation.x += spin;
    for (const fw of this.model.frontWheels) {
      fw.rotation.y = THREE.MathUtils.damp(fw.rotation.y, steer * 0.45, 8, dt);
    }
  }

  teleport(x: number, z: number): void {
    this.position.set(x, this.field.heightAt(x, z), z);
    this.speed = 0;
    this.fitPose(1);
  }
}
