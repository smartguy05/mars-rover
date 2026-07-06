import * as THREE from 'three';
import type { Heightfield } from '../terrain/heightfield';
import type { RoverController } from '../rover/controller';

// Damped third-person follow camera. Mouse drag orbits, wheel zooms; after a
// couple of idle seconds it swings back behind the rover. Clamped above the
// heightfield so it never clips into terrain.

const MIN_DIST = 4;
const MAX_DIST = 25;
const RELACE_DELAY_S = 2;
const TARGET_LIFT = 2;

export class FollowCamera {
  readonly camera: THREE.PerspectiveCamera;
  private yawOffset = 0; // relative to rover heading; 0 = directly behind
  private pitch = 0.32; // radians above horizontal
  private dist = 9;
  private idleTimer = 0;
  private dragging = false;
  private readonly rover: RoverController;
  private readonly field: Heightfield;
  private readonly smoothed = new THREE.Vector3();
  private smoothedYaw = 0;
  private initialized = false;

  constructor(rover: RoverController, field: Heightfield, dom: HTMLElement) {
    this.camera = new THREE.PerspectiveCamera(55, innerWidth / innerHeight, 0.5, 12000);
    this.rover = rover;
    this.field = field;

    dom.addEventListener('mousedown', (e) => {
      if (e.button === 0) this.dragging = true;
    });
    addEventListener('mouseup', () => (this.dragging = false));
    addEventListener('mousemove', (e) => {
      if (!this.dragging) return;
      this.yawOffset -= e.movementX * 0.005;
      this.pitch = THREE.MathUtils.clamp(this.pitch + e.movementY * 0.004, 0.05, 1.35);
      this.idleTimer = 0;
    });
    dom.addEventListener(
      'wheel',
      (e) => {
        this.dist = THREE.MathUtils.clamp(this.dist * (1 + Math.sign(e.deltaY) * 0.12), MIN_DIST, MAX_DIST);
        e.preventDefault();
      },
      { passive: false },
    );
  }

  update(dt: number): void {
    this.idleTimer += dt;
    if (this.dragging) this.idleTimer = 0;
    if (this.idleTimer > RELACE_DELAY_S) {
      // ease the orbit offset back behind the rover
      this.yawOffset -= this.yawOffset * Math.min(1, dt * 2);
    }

    const targetYaw = this.rover.heading + this.yawOffset;
    // shortest-path angular damp
    let dYaw = targetYaw - this.smoothedYaw;
    dYaw = Math.atan2(Math.sin(dYaw), Math.cos(dYaw));
    this.smoothedYaw += dYaw * (this.initialized ? Math.min(1, dt * 5) : 1);

    const target = this.rover.position.clone();
    target.y += TARGET_LIFT;

    const back = new THREE.Vector3(
      Math.sin(this.smoothedYaw),
      Math.tan(this.pitch),
      Math.cos(this.smoothedYaw),
    )
      .normalize()
      .multiplyScalar(this.dist);
    const desired = target.clone().add(back);

    // keep above terrain along the target->camera ray
    for (let t = 0.3; t <= 1; t += 0.175) {
      const px = target.x + (desired.x - target.x) * t;
      const pz = target.z + (desired.z - target.z) * t;
      const minY = this.field.heightAt(px, pz) + 1.2;
      const rayY = target.y + (desired.y - target.y) * t;
      if (rayY < minY) desired.y += (minY - rayY) / t;
    }

    if (!this.initialized) {
      this.smoothed.copy(desired);
      this.initialized = true;
    } else {
      this.smoothed.lerp(desired, Math.min(1, dt * 6));
    }
    this.camera.position.copy(this.smoothed);
    this.camera.lookAt(target);
  }

  /** Hard-snap to the desired pose on the next update — used after long teleports so the camera doesn't swoosh across the map. */
  snap(): void {
    this.initialized = false;
  }

  resize(): void {
    this.camera.aspect = innerWidth / innerHeight;
    this.camera.updateProjectionMatrix();
  }
}
