import * as THREE from 'three';

// Stylized Perseverance built from primitives (roughly to scale: body ~3 x 2.7 m,
// 0.52 m wheels). A NASA GLB can replace this later behind the same interface.

export interface RoverModel {
  root: THREE.Group;
  wheels: THREE.Object3D[]; // spun by the controller about their local X
  frontWheels: THREE.Object3D[]; // steer visually (rotation.y)
  wheelSpinSign: number; // +1/-1 so positive speed rolls wheels forward
  /** Four-wheel steering: steered opposite to the front wheels (rotation.y). Absent = rear wheels don't steer. */
  rearWheels?: THREE.Object3D[];
  /**
   * Independent suspension: one mount per footprint corner, in the order
   * front-left, front-right, rear-left, rear-right. The controller moves each
   * mount's position.y (from its rest height, read once) so its wheel meets
   * the ground; see DriveParams.suspensionTravelM. Absent = rigid.
   */
  suspension?: THREE.Object3D[];
}

export function createRoverModel(): RoverModel {
  const root = new THREE.Group();

  const bodyMat = new THREE.MeshStandardMaterial({ color: 0xcfc4ae, roughness: 0.6, metalness: 0.3 });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x3c3a36, roughness: 0.8, metalness: 0.2 });
  const goldMat = new THREE.MeshStandardMaterial({ color: 0xb08d57, roughness: 0.5, metalness: 0.6 });
  const wheelMat = new THREE.MeshStandardMaterial({ color: 0x2e2c29, roughness: 0.9, metalness: 0.1 });

  const body = new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.7, 2.9), bodyMat);
  body.position.y = 1.1;
  body.castShadow = true;
  root.add(body);

  // forward is -Z: RTG (power source) sticks out the top-back (+Z), angled down slightly
  const rtg = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.26, 0.85, 12), goldMat);
  rtg.rotation.x = -Math.PI / 2 - 0.22;
  rtg.position.set(0, 1.5, 1.75);
  rtg.castShadow = true;
  root.add(rtg);
  for (let f = 0; f < 4; f++) {
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.62, 0.7), darkMat);
    fin.rotation.z = (f / 4) * Math.PI;
    fin.rotation.x = -0.22;
    fin.position.copy(rtg.position);
    root.add(fin);
  }

  // camera mast with head, at the front
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.08, 1.1, 8), darkMat);
  mast.position.set(-0.7, 2.0, -0.9);
  mast.castShadow = true;
  root.add(mast);
  const head = new THREE.Mesh(new THREE.BoxGeometry(0.42, 0.22, 0.18), bodyMat);
  head.position.set(-0.7, 2.6, -0.9);
  head.castShadow = true;
  root.add(head);
  const eyeL = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.06, 10), darkMat);
  eyeL.rotation.x = Math.PI / 2;
  eyeL.position.set(-0.82, 2.6, -1.0);
  root.add(eyeL);
  const eyeR = eyeL.clone();
  eyeR.position.x = -0.58;
  root.add(eyeR);

  // wheels: 6, on simple legs
  const wheels: THREE.Object3D[] = [];
  const frontWheels: THREE.Object3D[] = [];
  const wheelGeo = new THREE.CylinderGeometry(0.26, 0.26, 0.25, 18);
  wheelGeo.rotateZ(Math.PI / 2); // bake axle along local X so spin is a clean rotation.x
  const zRows = [-1.15, 0, 1.15]; // r 0 = front
  for (const side of [-1, 1]) {
    for (let r = 0; r < 3; r++) {
      const pivot = new THREE.Group();
      pivot.position.set(side * 1.15, 0.26, zRows[r]);
      const wheel = new THREE.Mesh(wheelGeo, wheelMat);
      wheel.castShadow = true;
      pivot.add(wheel);
      // grousers (tread ridges) for visible spin
      for (let g = 0; g < 8; g++) {
        const ridge = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.03, 0.06), darkMat);
        const a = (g / 8) * Math.PI * 2;
        ridge.position.set(0, Math.cos(a) * 0.26, Math.sin(a) * 0.26);
        ridge.rotation.x = -a;
        wheel.add(ridge);
      }
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.85, 8), darkMat);
      leg.position.set(side * 1.05, 0.7, zRows[r] * 0.9);
      leg.rotation.z = side * 0.35;
      leg.castShadow = true;
      root.add(leg);
      root.add(pivot);
      wheels.push(wheel);
      if (r === 0) frontWheels.push(pivot);
    }
  }

  // rolling forward (-Z) means negative rotation about the +X axle
  return { root, wheels, frontWheels, wheelSpinSign: -1 };
}
