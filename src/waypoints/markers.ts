import * as THREE from 'three';
import type { Heightfield } from '../terrain/heightfield';
import type { Waypoint } from './waypoints';

// 3D markers at real waypoint positions: a ground ring + floating camera-icon
// billboard. One InstancedMesh-free implementation is fine at ~250 markers;
// sprites are distance-culled by fog anyway.

const RING_COLOR = 0xffc98a;
const VISITED_COLOR = 0x7ec8a0;

export class WaypointMarkers {
  readonly group = new THREE.Group();
  private readonly pins = new Map<string, THREE.Sprite>();

  constructor(waypoints: Waypoint[], field: Heightfield) {
    const pinTex = makePinTexture();
    const ringGeo = new THREE.RingGeometry(1.6, 2.1, 32);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMat = new THREE.MeshBasicMaterial({
      color: RING_COLOR,
      transparent: true,
      opacity: 0.65,
      depthWrite: false,
    });

    for (const w of waypoints) {
      const y = field.heightAt(w.x, w.z);
      const ring = new THREE.Mesh(ringGeo, ringMat);
      ring.position.set(w.x, y + 0.15, w.z);
      this.group.add(ring);

      const pin = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: pinTex, transparent: true, depthWrite: false }),
      );
      pin.scale.setScalar(3.2);
      pin.position.set(w.x, y + 4.2, w.z);
      pin.userData.rmc = w.rmc;
      this.pins.set(w.rmc, pin);
      this.group.add(pin);
    }
  }

  markVisited(rmc: string): void {
    const pin = this.pins.get(rmc);
    if (pin) (pin.material as THREE.SpriteMaterial).color.set(VISITED_COLOR);
  }

  /** the waypoint whose (visible) pin the ray hits first, or null — used for click-to-autopilot */
  pick(raycaster: THREE.Raycaster): string | null {
    const visible = [...this.pins.values()].filter((p) => p.visible);
    const hit = raycaster.intersectObjects(visible, false)[0];
    return hit ? (hit.object.userData.rmc as string) : null;
  }

  /** gentle bob so pins read as interactive; hide pins the rover is on top of */
  update(t: number, roverX: number, roverZ: number): void {
    let i = 0;
    for (const pin of this.pins.values()) {
      pin.position.y += Math.sin(t * 1.8 + i++) * 0.0035;
      const d2 = (pin.position.x - roverX) ** 2 + (pin.position.z - roverZ) ** 2;
      pin.visible = d2 > 15 * 15;
    }
  }
}

function makePinTexture(): THREE.Texture {
  const size = 96;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  // rounded badge
  ctx.fillStyle = 'rgba(20, 14, 10, 0.82)';
  ctx.beginPath();
  ctx.roundRect(8, 8, 80, 62, 14);
  ctx.fill();
  ctx.strokeStyle = '#ffc98a';
  ctx.lineWidth = 4;
  ctx.stroke();
  // camera glyph
  ctx.fillStyle = '#ffc98a';
  ctx.beginPath();
  ctx.roundRect(26, 30, 44, 26, 5);
  ctx.fill();
  ctx.fillRect(38, 24, 20, 8);
  ctx.fillStyle = 'rgba(20, 14, 10, 1)';
  ctx.beginPath();
  ctx.arc(48, 43, 8, 0, Math.PI * 2);
  ctx.fill();
  // pointer tail
  ctx.fillStyle = 'rgba(20, 14, 10, 0.82)';
  ctx.beginPath();
  ctx.moveTo(40, 68);
  ctx.lineTo(56, 68);
  ctx.lineTo(48, 88);
  ctx.closePath();
  ctx.fill();
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
