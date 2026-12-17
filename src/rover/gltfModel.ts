import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/examples/jsm/loaders/DRACOLoader.js';
import type { RoverModel } from './model';

// Loads an official Perseverance GLB and adapts it to the RoverModel
// interface: normalized to game scale (~2.7 m wide chassis), oriented so
// forward is -Z with +Y up, wheel nodes found by name for spin animation.
// Returns null on any failure so the primitives rover stays the fallback.

const TARGET_LENGTH_M = 3.4; // bbox length incl. arm — leaves the body ~3 m

/** A GLB's scene (Draco geometry, WebP textures); rejects on failure. */
export async function loadGlb(url: string): Promise<THREE.Group> {
  const loader = new GLTFLoader();
  const draco = new DRACOLoader();
  draco.setDecoderPath('/assets/draco/');
  loader.setDRACOLoader(draco);
  try {
    return (await loader.loadAsync(url)).scene;
  } finally {
    draco.dispose();
  }
}

export async function loadRoverGlb(url: string): Promise<RoverModel | null> {
  try {
    const loader = new GLTFLoader();
    const draco = new DRACOLoader();
    draco.setDecoderPath('/assets/draco/');
    loader.setDRACOLoader(draco);
    const gltf = await loader.loadAsync(url);
    const scene = gltf.scene;

    // normalize scale from the model's bounding box
    const box = new THREE.Box3().setFromObject(scene);
    const size = box.getSize(new THREE.Vector3());
    const long = Math.max(size.x, size.z);
    if (!isFinite(long) || long <= 0) return null;
    const scale = TARGET_LENGTH_M / long;

    const root = new THREE.Group();
    const inner = new THREE.Group();
    inner.add(scene);
    inner.scale.setScalar(scale);
    root.add(inner);

    // rest the model on y=0 (wheel contact) and center it
    const scaled = new THREE.Box3().setFromObject(inner);
    const center = scaled.getCenter(new THREE.Vector3());
    inner.position.x -= center.x;
    inner.position.z -= center.z;
    inner.position.y -= scaled.min.y;

    // if the long axis is X, yaw so the rover runs along Z (our drive axis);
    // then flip so the arm/mast end faces -Z (our forward)
    inner.rotation.y = (size.x > size.z ? Math.PI / 2 : 0) + Math.PI;

    scene.traverse((node) => {
      node.castShadow = true;
    });

    // NASA's GLB merges all six wheels into one mesh ("Wheels_objs"); split it
    // into six spinnable meshes, each pivoted at its own axle center.
    // Model space: forward = +Z (we flip the whole model π above), axle = X.
    let wheels: THREE.Object3D[] = [];
    const wheelsNode = scene.getObjectByName('Wheels_objs');
    if (wheelsNode) wheels = splitWheels(wheelsNode);

    // rolling forward = positive rotation about model +X (the π flip inverts
    // the world-frame sign)
    return { root, wheels, frontWheels: [], wheelSpinSign: 1 };
  } catch (err) {
    console.warn('rover GLB failed to load, using primitives fallback', err);
    return null;
  }
}

// Partition the merged six-wheel mesh into 6 pivot groups. The wheels are
// spatially disjoint, so triangles bucket cleanly by side (X sign) × row
// (front/mid/rear terciles along Z). Pivots come from each bucket's bounding
// box so every wheel spins about its own axle center.
function splitWheels(wheelsNode: THREE.Object3D): THREE.Object3D[] {
  const meshes: THREE.Mesh[] = [];
  wheelsNode.traverse((n) => {
    if ((n as THREE.Mesh).isMesh) meshes.push(n as THREE.Mesh);
  });
  if (meshes.length === 0) return [];

  // overall bounds define the row terciles and the left/right split
  const total = new THREE.Box3();
  for (const m of meshes) {
    m.geometry.computeBoundingBox();
    total.union(m.geometry.boundingBox!);
  }
  const zMin = total.min.z;
  const zRange = Math.max(1e-6, total.max.z - total.min.z);
  const xMid = (total.min.x + total.max.x) / 2;
  const bucketOf = (x: number, z: number) => {
    const row = Math.min(2, Math.floor(((z - zMin) / zRange) * 3));
    return row * 2 + (x > xMid ? 1 : 0);
  };

  interface Bucket {
    tris: number[][]; // per source mesh: triangle start indices
    box: THREE.Box3;
  }
  const buckets: Bucket[] = Array.from({ length: 6 }, () => ({
    tris: meshes.map(() => []),
    box: new THREE.Box3(),
  }));

  const geos = meshes.map((m) =>
    m.geometry.index ? m.geometry.toNonIndexed() : m.geometry,
  );
  const v = new THREE.Vector3();
  geos.forEach((geo, mi) => {
    const pos = geo.getAttribute('position');
    for (let t = 0; t < pos.count; t += 3) {
      const cx = (pos.getX(t) + pos.getX(t + 1) + pos.getX(t + 2)) / 3;
      const cy = (pos.getY(t) + pos.getY(t + 1) + pos.getY(t + 2)) / 3;
      const cz = (pos.getZ(t) + pos.getZ(t + 1) + pos.getZ(t + 2)) / 3;
      const b = buckets[bucketOf(cx, cz)];
      b.tris[mi].push(t);
      for (let k = 0; k < 3; k++) b.box.expandByPoint(v.set(pos.getX(t + k), pos.getY(t + k), pos.getZ(t + k)));
    }
  });

  const pivots: THREE.Object3D[] = [];
  // gut the first source mesh and reuse it as the transform-preserving holder
  const holder = meshes[0];
  for (const bucket of buckets) {
    if (bucket.tris.every((t) => t.length === 0)) continue;
    const center = bucket.box.getCenter(new THREE.Vector3());
    const pivot = new THREE.Group();
    pivot.position.copy(center);

    geos.forEach((geo, mi) => {
      const tris = bucket.tris[mi];
      if (tris.length === 0) return;
      const out = new THREE.BufferGeometry();
      for (const name of ['position', 'normal', 'uv'] as const) {
        const src = geo.getAttribute(name);
        if (!src) continue;
        const item = src.itemSize;
        const arr = new Float32Array(tris.length * 3 * item);
        let w = 0;
        for (const t of tris) {
          for (let k = 0; k < 3; k++) {
            for (let c = 0; c < item; c++) {
              let val = src.getComponent(t + k, c);
              if (name === 'position') val -= c === 0 ? center.x : c === 1 ? center.y : center.z;
              arr[w++] = val;
            }
          }
        }
        out.setAttribute(name, new THREE.BufferAttribute(arr, item));
      }
      const mesh = new THREE.Mesh(out, meshes[mi].material);
      mesh.castShadow = true;
      pivot.add(mesh);
    });
    holder.add(pivot);
    pivots.push(pivot);
  }

  holder.geometry = new THREE.BufferGeometry();
  for (const m of meshes) if (m !== holder) m.removeFromParent();
  return pivots;
}
