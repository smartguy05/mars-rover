import * as THREE from 'three';
import type { TerrainMeta } from '../world/coords';
import { inBounds } from '../world/coords';
import type { Heightfield } from '../terrain/heightfield';
import type { RoverModel } from './model';
import { PERSEVERANCE_DRIVE, type DriveParams } from './vehicles';

// Kinematic rover: no physics engine. Position advances along heading with
// slope-scaled speed; body pose is fitted to the terrain by sampling the
// heightfield at the four wheel-footprint corners and damping pitch/roll.
// Speed, wheel size, footprint and steering geometry are the vehicle's
// (vehicles.ts); the handling below is shared by every vehicle.

const ACCEL = 4;
const BRAKE = 8;
const DRAG = 1.6;
export const STEER_RATE = 1.5; // rad/s at standstill
export const SLOPE_FADE = 0.45; // slope (tan) where uphill traction hits zero ≈ 24°
const POSE_DAMP = 6; // 1/s

// speed mode (hidden): tuning
const SPEED_MULT = 5;
const FAST_ACCEL = 0.15 * ACCEL; // exponential rate; ~3 s to top speed
const FAST_SLOPE_FADE = SLOPE_FADE * 3;
const FAST_STEER_FALLOFF = 0.12;
const AIR_DRAG = 0.05; // 1/s
const AIR_STEER = 0.3;
const GROUND_VY_SMOOTH = 20; // 1/s
const LAUNCH_GAP_M = 0.12;
const LAUNCH_GAP_FAST_UP_M = 0.03;
const LAUNCH_VY_UP = 1;
const VY_MAX = 40;
const LAND_COOLDOWN_S = 0.2;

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

  /** Hidden speed mode: 5x top speed, air off ramps. Set by main.ts. */
  speedMode = false;
  /** Set by main.ts while the autopilot drives: normal speed and no air launches. */
  autopilotActive = false;
  /** Surface gravity, m/s²; main.ts sets it from the body (Mars default). */
  gravity = 3.71;
  /** Vertical speed of the body while airborne (m/s, + up). */
  vy = 0;
  /** Largest |vy| of landings since main last reset it to 0 (dust burst, camera bump). */
  landedImpact = 0;
  private _airborne = false;
  private prevGroundY = NaN;
  private ghostActive = false;
  private ghostY = 0;
  private ghostVy = 0;
  private landCooldown = 0;

  private pitch = 0;
  private roll = 0;
  private readonly model: RoverModel;
  private readonly field: Heightfield;
  private readonly meta: TerrainMeta;
  readonly drive: DriveParams;
  private readonly mountRest: number[];

  constructor(
    model: RoverModel, field: Heightfield, meta: TerrainMeta, spawnX: number, spawnZ: number,
    drive: DriveParams = PERSEVERANCE_DRIVE,
  ) {
    this.model = model;
    this.field = field;
    this.meta = meta;
    this.drive = drive;
    this.mountRest = (model.suspension ?? []).map((m) => m.position.y);
    this.position.set(spawnX, field.heightAt(spawnX, spawnZ), spawnZ);
  }

  get wheelAngles(): number[] {
    return this.model.wheels.map((w) => w.rotation.x);
  }

  /** Steering angles of the steered wheels, radians (positive = toward a left turn). */
  get steerAngles(): { front: number[]; rear: number[] } {
    return {
      front: this.model.frontWheels.map((w) => w.rotation.y),
      rear: (this.model.rearWheels ?? []).map((w) => w.rotation.y),
    };
  }

  /**
   * For each wheel, the gap between its rim and the ground, metres (negative =
   * sunk): the lowest of the rim points around the bottom of the wheel,
   * measured against the heightfield under each. Test hook only.
   */
  wheelGaps(): number[] {
    const r = this.drive.wheelRadius;
    this.model.root.updateMatrixWorld(true);
    const hub = new THREE.Vector3();
    const q = new THREE.Quaternion();
    const axle = new THREE.Vector3();
    const down = new THREE.Vector3();
    const side = new THREE.Vector3();
    const p = new THREE.Vector3();
    return this.model.wheels.map((w) => {
      w.matrixWorld.decompose(hub, q, p);
      axle.set(1, 0, 0).applyQuaternion(q);
      // straight down within the wheel's plane, and the rim direction across it
      down.set(0, -1, 0).addScaledVector(axle, axle.y).normalize();
      side.crossVectors(axle, down).normalize();
      let gap = Infinity;
      for (let k = -8; k <= 8; k++) {
        const a = (k / 8) * 0.7;
        p.copy(hub).addScaledVector(down, r * Math.cos(a)).addScaledVector(side, r * Math.sin(a));
        gap = Math.min(gap, p.y - this.field.heightAt(p.x, p.z));
      }
      return gap;
    });
  }

  get airborne(): boolean {
    return this._airborne;
  }

  private get fast(): boolean {
    return this.speedMode && !this.autopilotActive;
  }

  get forward(): THREE.Vector3 {
    return new THREE.Vector3(-Math.sin(this.heading), 0, -Math.cos(this.heading));
  }

  update(dt: number): void {
    const { throttle, steer } = this.input;
    const fast = this.fast;
    const air = this._airborne;

    // steering authority tapers with speed so it never feels twitchy
    let steerAuthority = STEER_RATE / (1 + Math.abs(this.speed) * (fast ? FAST_STEER_FALLOFF : 0.45));
    if (air) steerAuthority *= AIR_STEER;
    if (Math.abs(this.speed) > 0.05) {
      this.heading += steer * steerAuthority * Math.sign(this.speed) * dt;
    }

    // slope along heading: positive = climbing
    const fwd = this.forward;
    const g = this.field.gradientAt(this.position.x, this.position.z);
    const slope = g.dx * fwd.x + g.dz * fwd.z;

    const maxSpeed = this.drive.maxSpeed;
    if (air) {
      this.speed -= this.speed * AIR_DRAG * dt; // wheels off the ground: no drive, no brake
    } else {
      let target = throttle * maxSpeed * (fast ? SPEED_MULT : 1);
      if (target * this.speed >= 0 && Math.sign(target) !== 0) {
        const climbing = slope * Math.sign(target);
        const traction = THREE.MathUtils.clamp(1 - climbing / (fast ? FAST_SLOPE_FADE : SLOPE_FADE), 0, 1.25);
        target *= traction;
      }
      const rate = Math.abs(target) < Math.abs(this.speed) ? BRAKE : (fast ? FAST_ACCEL : ACCEL);
      const k = 1 - Math.exp(-(rate / maxSpeed) * 2 * dt * maxSpeed);
      this.speed += (target - this.speed) * k;
      if (throttle === 0) this.speed -= this.speed * DRAG * dt;
    }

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
    this.animateWheels(dt, steer, steerAuthority);
  }

  private fitPose(dt: number): void {
    const { x, z } = this.position;
    const { footX: FOOT_X, footZ: FOOT_Z, rideLift } = this.drive;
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

    const groundY = (fl + fr + bl + br) / 4 + rideLift;
    if (this._airborne || this.fast) this.verticalStep(groundY, dt);
    else {
      this.position.y = groundY;
      this.prevGroundY = NaN;
      this.ghostActive = false;
    }

    if (this._airborne) {
      // frozen in flight, slowly levelling
      const f = Math.exp(-0.3 * dt);
      this.pitch *= f;
      this.roll *= f;
    } else {
      const targetPitch = Math.atan2((fl + fr - bl - br) / 2, 2 * FOOT_Z);
      const targetRoll = Math.atan2((fr + br - fl - bl) / 2, 2 * FOOT_X);
      const k = 1 - Math.exp(-POSE_DAMP * dt);
      this.pitch += (targetPitch - this.pitch) * k;
      this.roll += (targetRoll - this.roll) * k;
    }

    this.model.root.position.copy(this.position);
    this.model.root.position.y -= rideLift; // model origin sits at wheel contact
    this.model.root.quaternion.setFromEuler(new THREE.Euler(this.pitch, this.heading, this.roll, 'YXZ'));
    if (this.model.suspension && this.drive.suspensionTravelM > 0) this.fitSuspension(FOOT_X, FOOT_Z);
  }

  /**
   * Speed-mode vertical motion. Grounded: follow the ground, tracking its
   * vertical velocity; a ballistic "ghost" body at that velocity detects when
   * the ground falls away faster than gravity allows (crest, ramp lip) and, once
   * it is clear of the ground by a margin, takes off with that velocity.
   * Airborne: ballistic until the ground comes up to meet it.
   */
  private verticalStep(groundY: number, dt: number): void {
    const g = this.gravity;
    const pos = this.position;
    if (this.landCooldown > 0) this.landCooldown -= dt;
    if (this._airborne) {
      this.vy -= g * dt;
      pos.y += this.vy * dt;
      if (pos.y <= groundY) {
        pos.y = groundY;
        this._airborne = false;
        this.landedImpact = Math.max(this.landedImpact, Math.abs(this.vy));
        this.speed *= 1 - Math.min(0.3, Math.abs(this.vy) * 0.01);
        this.vy = 0;
        this.prevGroundY = groundY;
        this.ghostActive = false;
        this.landCooldown = LAND_COOLDOWN_S;
      }
      return;
    }
    if (!Number.isFinite(this.prevGroundY) || dt <= 0 || dt > 0.25) {
      // first frame, teleport or a long hitch: just stand on the ground
      pos.y = groundY;
      this.vy = 0;
      this.prevGroundY = groundY;
      this.ghostActive = false;
      return;
    }
    if (!this.ghostActive) {
      const gvy = (groundY - this.prevGroundY) / dt;
      this.vy += (gvy - this.vy) * (1 - Math.exp(-GROUND_VY_SMOOTH * dt));
      this.vy = THREE.MathUtils.clamp(this.vy, -VY_MAX, VY_MAX);
      const yb = pos.y + this.vy * dt - 0.5 * g * dt * dt;
      if (this.landCooldown <= 0 && yb > groundY + 1e-3) {
        this.ghostActive = true;
        this.ghostY = yb;
        this.ghostVy = this.vy - g * dt;
      }
    } else {
      this.ghostY += this.ghostVy * dt - 0.5 * g * dt * dt;
      this.ghostVy -= g * dt;
      const gap = this.ghostY - groundY;
      if (gap <= 0) {
        this.ghostActive = false; // the ground caught up: keep following it
      } else if (gap > LAUNCH_GAP_M || (gap > LAUNCH_GAP_FAST_UP_M && this.ghostVy > LAUNCH_VY_UP)) {
        this._airborne = true;
        this.ghostActive = false;
        this.vy = this.ghostVy;
        pos.y = this.ghostY;
        this.prevGroundY = groundY;
        return;
      }
    }
    pos.y = groundY;
    this.prevGroundY = groundY;
  }

  /**
   * Each wheel mount moves along the body's up axis until its wheel touches the
   * ground under it: the four corners of a twisted surface don't lie on one
   * plane, and the damped pose lags the ground at speed.
   */
  private fitSuspension(footX: number, footZ: number): void {
    const root = this.model.root;
    const up = new THREE.Vector3(0, 1, 0).applyQuaternion(root.quaternion);
    const travel = this.drive.suspensionTravelM;
    const p = new THREE.Vector3();
    const corners: [number, number][] = [[-footX, -footZ], [footX, -footZ], [-footX, footZ], [footX, footZ]];
    this.model.suspension!.forEach((mount, i) => {
      const [lx, lz] = corners[i];
      // the wheel's contact point at rest, in world space
      p.set(lx, 0, lz).applyQuaternion(root.quaternion).add(root.position);
      const ground = this.field.heightAt(p.x, p.z);
      const along = (ground - p.y) / Math.max(0.5, up.y);
      mount.position.y = this.mountRest[i] + THREE.MathUtils.clamp(along, -travel, travel);
    });
  }

  private animateWheels(dt: number, steer: number, steerAuthority: number): void {
    const spin = (this.speed / this.drive.wheelRadius) * dt * this.model.wheelSpinSign;
    for (const w of this.model.wheels) w.rotation.x += spin;
    const mode = this.drive.steer;
    if (mode.kind === 'fixed') {
      for (const fw of this.model.frontWheels) {
        fw.rotation.y = THREE.MathUtils.damp(fw.rotation.y, steer * mode.maxAngle, mode.damp, dt);
      }
      return;
    }
    // four-wheel steering: the angle at each end that gives the yaw rate being
    // driven, ω = steer·authority, at this speed: tan δ = ω·(L/2)/|v|
    const v = Math.abs(this.speed);
    const halfBase = this.drive.footZ;
    const kin = THREE.MathUtils.clamp(Math.atan((steer * steerAuthority * halfBase) / Math.max(v, 1e-3)), -mode.maxAngle, mode.maxAngle);
    const crawl = THREE.MathUtils.clamp(1 - v / 0.4, 0, 1); // at a crawl, follow the input
    const delta = kin * (1 - crawl) + steer * mode.maxAngle * crawl;
    for (const fw of this.model.frontWheels) fw.rotation.y = THREE.MathUtils.damp(fw.rotation.y, delta, mode.damp, dt);
    for (const rw of this.model.rearWheels ?? []) rw.rotation.y = THREE.MathUtils.damp(rw.rotation.y, -delta, mode.damp, dt);
  }

  teleport(x: number, z: number): void {
    this.position.set(x, this.field.heightAt(x, z), z);
    this.speed = 0;
    this.vy = 0;
    this._airborne = false;
    this.prevGroundY = NaN;
    this.ghostActive = false;
    this.landCooldown = 0;
    this.fitPose(1);
  }
}
