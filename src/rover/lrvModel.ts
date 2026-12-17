import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';
import type { RoverModel } from './model';
import { loadGlb } from './gltfModel';
import { LRV_TRACK_M, LRV_WHEELBASE_M, LRV_WHEEL_RADIUS_M, type VehicleOptions } from './vehicles';

// The Apollo Lunar Roving Vehicle as flown on Apollo 17, built from primitives
// at its real dimensions: 3.1 m long, 2.29 m wheelbase, 1.83 m track, 0.82 m
// wire-mesh wheels 0.23 m wide, chassis 0.36 m off the ground. Forward is -Z,
// +X is the right side, the origin is on the ground between the wheels.
//
// What is modelled, front to back: the lunar communications relay unit (LCRU)
// with the umbrella high-gain antenna and the helical low-gain antenna, the TV
// camera (GCTA) on its mount in its gold thermal blanket, the forward chassis
// with the battery dust covers, the control and display console, the T-handle
// hand controller between the seats, two tubular seats with webbing, the aft
// chassis with Apollo 17's geology tool carrier, sample bags, the SEP receiver
// and the traverse gravimeter. Four wire-mesh wheels with titanium chevrons,
// each with its fender (and the fender's rear extension), its traction drive
// and its suspension arms. Two seated suited crew: the commander (left seat,
// red stripes, right hand on the hand controller) and the lunar module pilot
// (right seat, hands on his knees).
//
// Each rigid part is merged into one mesh per material, so the whole vehicle
// is a few dozen draw calls. All materials are MeshStandardMaterial (main.ts
// hands them to lighting.setupMaterial for the shadow cascades); nothing uses
// transmission. Wheel hierarchy, per corner: mount (suspension, moves in y) →
// steer (rotation.y) → wheel (spins about x); the fender and traction drive
// ride on the steer group, the arms on the mount.
//
// The vehicle itself is the Blender model public/vehicles/lrv.glb
// (tools/models/lrv_build.py) with the same dimensions and the same corner
// hierarchy (nodes mount_XX → steer_XX → wheel_XX); the primitives below build
// it only if that fails to load.
//
// The crew are the Blender models in public/vehicles/crew/ (tools/models/;
// origin at the seat point, game axes), with the mission's name tags and patch
// swapped in. If they fail to load, the primitives crew below stand in.

const R = LRV_WHEEL_RADIUS_M;
const HALF_TRACK = LRV_TRACK_M / 2;
const HALF_BASE = LRV_WHEELBASE_M / 2;
const HUB_Y = R;
const RAIL_X = 0.55; // chassis side rails
/**
 * The footrest at the front of the centre chassis: a plate tilted so it faces
 * up and back toward the seats (its front edge high, its rear edge at the
 * floor). The crew's overshoes rest on it.
 */
const FOOTREST = { y: 0.5, z: -0.54, tilt: 0.75, thick: 0.012 };
const SOLE = { w: 0.14, h: 0.035, len: 0.24 };

// ---------------------------------------------------------------- textures

/** Diamond lattice of zinc-coated piano wire: opaque wires, empty gaps (alpha-tested, so shadows are lacy too). */
function wireMeshTexture(): THREE.Texture {
  const cell = 16;
  const around = 96; // cells around the circumference (~2.7 cm diamonds)
  const across = 20; // cells across the profile, sidewall to sidewall
  const canvas = document.createElement('canvas');
  canvas.width = around * cell;
  canvas.height = across * cell;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = '#ffffff';
  ctx.lineWidth = 3.6;
  ctx.lineCap = 'round';
  const h = canvas.height;
  for (let k = -across; k <= around; k++) {
    ctx.beginPath();
    ctx.moveTo(k * cell, 0);
    ctx.lineTo((k + across) * cell, h);
    ctx.moveTo((k + across) * cell, 0);
    ctx.lineTo(k * cell, h);
    ctx.stroke();
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 8;
  return tex;
}

/** Woven nylon seat webbing: straps both ways, gaps between (alpha-tested). */
function webbingTexture(): THREE.Texture {
  const s = 128;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = s;
  const ctx = canvas.getContext('2d')!;
  ctx.clearRect(0, 0, s, s);
  const strap = 18;
  const pitch = 32;
  for (let i = 0; i < s; i += pitch) {
    ctx.fillStyle = '#e4e0d4';
    ctx.fillRect(i + 4, 0, strap, s);
    ctx.fillStyle = '#d6d1c2';
    ctx.fillRect(0, i + 4, s, strap);
  }
  // over/under shading where straps cross
  ctx.fillStyle = 'rgba(0,0,0,0.12)';
  for (let x = 0; x < s; x += pitch) {
    for (let y = 0; y < s; y += pitch) {
      if (((x + y) / pitch) % 2 === 0) ctx.fillRect(x + 4, y + 4, strap, strap);
    }
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Control panel face: dark plate with the gauges and switch rows. */
function consoleTexture(): THREE.Texture {
  const w = 256;
  const h = 160;
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = '#2a2d31';
  ctx.fillRect(0, 0, w, h);
  ctx.fillStyle = '#cfd2d4';
  ctx.font = 'bold 13px sans-serif';
  // attitude / heading indicator, two meter rows, switch rows
  ctx.strokeStyle = '#d8d8d0';
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(64, 58, 34, 0, Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = '#e8e4d8';
  ctx.fillRect(60, 30, 8, 28);
  for (let i = 0; i < 4; i++) {
    ctx.fillStyle = '#e8e4d8';
    ctx.fillRect(122 + i * 32, 22, 22, 56);
    ctx.fillStyle = '#202020';
    ctx.fillRect(126 + i * 32, 30 + i * 6, 14, 3);
  }
  ctx.fillStyle = '#bfc2c4';
  for (let i = 0; i < 10; i++) {
    ctx.fillRect(20 + i * 22, 112, 8, 16);
    ctx.fillRect(20 + i * 22, 136, 8, 12);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

// ---------------------------------------------------------------- materials

function materials() {
  const std = (color: number, roughness: number, metalness: number, extra: THREE.MeshStandardMaterialParameters = {}) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness, ...extra });
  return {
    alu: std(0xb9bcbf, 0.42, 0.55),
    floor: std(0x9fa3a6, 0.55, 0.5),
    dark: std(0x3b3d41, 0.6, 0.4),
    black: std(0x141516, 0.55, 0.2),
    blanket: std(0xe2dfd6, 0.82, 0.0), // beta-cloth thermal/dust covers
    mirror: std(0xd5d9dc, 0.22, 0.35), // radiator mirrors on the dust covers and LCRU
    gold: std(0xc99a3e, 0.38, 0.55), // aluminised Kapton blanket on the TV camera
    hga: std(0xe0b65a, 0.5, 0.3, { side: THREE.DoubleSide }), // gold mesh of the umbrella dish
    fender: std(0xc8864c, 0.62, 0.0, { side: THREE.DoubleSide }),
    webbing: std(0xffffff, 0.85, 0.0, { map: webbingTexture(), alphaTest: 0.5, side: THREE.DoubleSide }),
    panel: std(0xffffff, 0.6, 0.1, { map: consoleTexture() }),
    wire: std(0xb4b6b6, 0.4, 0.6, { map: wireMeshTexture(), alphaTest: 0.45, side: THREE.DoubleSide }),
    titanium: std(0xa9acae, 0.4, 0.5),
    bag: std(0xd9d1bd, 0.85, 0.0),
    suit: std(0xece9e1, 0.88, 0.0),
    red: std(0xb4232b, 0.75, 0.0),
    visor: std(0xd8a73a, 0.12, 0.85),
    glove: std(0xc7c9ca, 0.8, 0.0),
    sole: std(0x445272, 0.8, 0.0),
  };
}
type Mats = ReturnType<typeof materials>;

// ---------------------------------------------------------------- geometry helpers

const UP = new THREE.Vector3(0, 1, 0);
const v3 = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);

/** Collects geometries per material and merges them into one mesh per material. */
class Batch {
  private readonly parts = new Map<THREE.Material, THREE.BufferGeometry[]>();

  add(mat: THREE.Material, geo: THREE.BufferGeometry): void {
    let g = geo.index ? geo.toNonIndexed() : geo;
    for (const name of Object.keys(g.attributes)) {
      if (name !== 'position' && name !== 'normal' && name !== 'uv') g.deleteAttribute(name);
    }
    if (!g.getAttribute('uv')) {
      g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(g.getAttribute('position').count * 2), 2));
    }
    if (!g.getAttribute('normal')) g.computeVertexNormals();
    g.morphAttributes = {};
    g = g.clone();
    let list = this.parts.get(mat);
    if (!list) this.parts.set(mat, (list = []));
    list.push(g);
  }

  /** Merged meshes, added to `parent`. */
  build(parent: THREE.Object3D): void {
    for (const [mat, list] of this.parts) {
      const merged = mergeGeometries(list, false);
      if (!merged) continue;
      merged.computeBoundingSphere();
      const mesh = new THREE.Mesh(merged, mat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      parent.add(mesh);
    }
    for (const list of this.parts.values()) list.forEach((g) => g.dispose());
    this.parts.clear();
  }
}

function at(geo: THREE.BufferGeometry, pos: THREE.Vector3, rot?: THREE.Euler | THREE.Quaternion): THREE.BufferGeometry {
  const q = rot instanceof THREE.Euler ? new THREE.Quaternion().setFromEuler(rot) : rot ?? new THREE.Quaternion();
  return geo.applyMatrix4(new THREE.Matrix4().compose(pos, q, new THREE.Vector3(1, 1, 1)));
}

/** A cylinder from a to b. */
function tube(a: THREE.Vector3, b: THREE.Vector3, r: number, seg = 8, r2 = r): THREE.BufferGeometry {
  const d = b.clone().sub(a);
  const len = d.length();
  const g = new THREE.CylinderGeometry(r2, r, len, seg, 1, false);
  const q = new THREE.Quaternion().setFromUnitVectors(UP, d.normalize());
  return at(g, a.clone().add(b).multiplyScalar(0.5), q);
}

/** A capsule (rounded limb) from a to b. */
function limb(a: THREE.Vector3, b: THREE.Vector3, r: number, seg = 12): THREE.BufferGeometry {
  const d = b.clone().sub(a);
  const len = Math.max(0.001, d.length());
  const g = new THREE.CapsuleGeometry(r, len, 4, seg);
  const q = new THREE.Quaternion().setFromUnitVectors(UP, d.normalize());
  return at(g, a.clone().add(b).multiplyScalar(0.5), q);
}

/** A thin ring around the segment a→b at fraction t: the commander's stripes. */
function band(a: THREE.Vector3, b: THREE.Vector3, t: number, r: number, width: number): THREE.BufferGeometry {
  const d = b.clone().sub(a);
  const g = new THREE.CylinderGeometry(r, r, width, 14, 1, true);
  const q = new THREE.Quaternion().setFromUnitVectors(UP, d.clone().normalize());
  return at(g, a.clone().lerp(b, t), q);
}

function box(w: number, h: number, d: number, pos: THREE.Vector3, rot?: THREE.Euler): THREE.BufferGeometry {
  return at(new THREE.BoxGeometry(w, h, d), pos, rot);
}

function rbox(w: number, h: number, d: number, radius: number, pos: THREE.Vector3, rot?: THREE.Euler): THREE.BufferGeometry {
  return at(new RoundedBoxGeometry(w, h, d, 2, radius), pos, rot);
}

function sphere(r: number, pos: THREE.Vector3, seg = 14): THREE.BufferGeometry {
  return at(new THREE.SphereGeometry(r, seg, Math.max(6, seg * 0.6 | 0)), pos);
}

/**
 * A curved strip of radius r around the X axis, from angle a0 to a1 (0 = top,
 * positive toward the rear, +Z), spanning x0..x1: fenders.
 */
function arcStrip(r: number, a0: number, a1: number, x0: number, x1: number, seg = 14): THREE.BufferGeometry {
  const pos: number[] = [];
  const uv: number[] = [];
  const idx: number[] = [];
  for (let i = 0; i <= seg; i++) {
    const a = a0 + ((a1 - a0) * i) / seg;
    for (const [j, x] of [x0, x1].entries()) {
      pos.push(x, Math.cos(a) * r, Math.sin(a) * r);
      uv.push(j, i / seg);
    }
  }
  for (let i = 0; i < seg; i++) {
    const k = i * 2;
    idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

/** A flat side flange of the fender: an annular sector at x between radii r0..r1. */
function arcFlange(r0: number, r1: number, a0: number, a1: number, x: number, seg = 14): THREE.BufferGeometry {
  const pos: number[] = [];
  const idx: number[] = [];
  for (let i = 0; i <= seg; i++) {
    const a = a0 + ((a1 - a0) * i) / seg;
    pos.push(x, Math.cos(a) * r0, Math.sin(a) * r0, x, Math.cos(a) * r1, Math.sin(a) * r1);
  }
  for (let i = 0; i < seg; i++) {
    const k = i * 2;
    idx.push(k, k + 2, k + 1, k + 1, k + 2, k + 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

// ---------------------------------------------------------------- wheels

/** One wheel, axle along X, centred on its hub; `outer` = +1 if the outboard side is +X. */
function buildWheel(m: Mats, outer: number): THREE.Group {
  const wheel = new THREE.Group();
  const b = new Batch();

  // wire-mesh tyre: a lathe profile from the hub rim on one side, bulging out
  // to the full radius at the tread, back to the other hub rim
  const prof: [number, number][] = [
    [0.2, -0.1], [0.27, -0.108], [0.33, -0.113], [0.37, -0.11], [0.393, -0.098],
    [0.405, -0.075], [0.41, -0.04], [0.411, 0], [0.41, 0.04], [0.405, 0.075],
    [0.393, 0.098], [0.37, 0.11], [0.33, 0.113], [0.27, 0.108], [0.2, 0.1],
  ];
  const tyre = new THREE.LatheGeometry(prof.map(([r, h]) => new THREE.Vector2(r, h)), 64);
  tyre.rotateZ(-Math.PI / 2); // lathe axis Y -> axle X
  b.add(m.wire, tyre);

  // titanium chevrons over the tread, 50 % of the contact area
  const n = 30;
  for (let i = 0; i < n; i++) {
    const phi = (i / n) * Math.PI * 2;
    for (const s of [-1, 1]) {
      const g = new THREE.BoxGeometry(0.118, 0.008, 0.032);
      g.rotateY(s * 0.62);
      g.rotateZ(-s * 0.17);
      g.translate(s * 0.05, 0.409, 0.016);
      g.rotateX(phi);
      b.add(m.titanium, g);
    }
  }
  // inner frame (the bump stop) seen through the mesh, and the hub rims
  const ring = (rad: number, tubeR: number, x: number) => {
    const g = new THREE.TorusGeometry(rad, tubeR, 6, 40);
    g.rotateY(Math.PI / 2);
    g.translate(x, 0, 0);
    return g;
  };
  b.add(m.titanium, ring(0.315, 0.011, 0));
  for (const x of [-0.1, 0.1]) b.add(m.alu, ring(0.2, 0.012, x));
  for (let k = 0; k < 6; k++) {
    const a = (k / 6) * Math.PI * 2;
    b.add(m.titanium, tube(v3(0, Math.cos(a) * 0.2, Math.sin(a) * 0.2), v3(0, Math.cos(a) * 0.31, Math.sin(a) * 0.31), 0.008, 5));
  }
  // spun-aluminium hub discs, and the outboard hub cap
  const disc = new THREE.CylinderGeometry(0.2, 0.2, 0.014, 28);
  disc.rotateZ(Math.PI / 2);
  b.add(m.alu, disc.clone().translate(0.1, 0, 0));
  b.add(m.alu, disc.translate(-0.1, 0, 0));
  const cap = new THREE.CylinderGeometry(0.075, 0.09, 0.035, 16);
  cap.rotateZ(-outer * Math.PI / 2);
  b.add(m.dark, cap.translate(outer * 0.12, 0, 0));
  for (let k = 0; k < 8; k++) {
    const a = (k / 8) * Math.PI * 2;
    b.add(m.dark, sphere(0.011, v3(outer * 0.108, Math.cos(a) * 0.15, Math.sin(a) * 0.15), 6));
  }
  b.build(wheel);
  return wheel;
}

/** Fender, its rear extension and the traction drive: these turn with the wheel but don't spin. */
function buildSteered(m: Mats, outer: number): THREE.BufferGeometry[][] {
  const fender: THREE.BufferGeometry[] = [];
  const drive: THREE.BufferGeometry[] = [];
  const x0 = -0.18;
  const x1 = 0.18;
  // main fender over the top of the wheel, and the extension bolted on behind
  fender.push(arcStrip(0.47, -0.95, 0.85, x0, x1, 18));
  fender.push(arcStrip(0.478, 0.8, 1.6, x0 + 0.012, x1 - 0.012, 8));
  // a short lip on the outboard edge
  fender.push(arcFlange(0.47, 0.425, -0.95, 0.85, outer * x1, 18));
  // traction drive (motor + harmonic drive) on the inboard side of the hub, steering arm
  const inner = -outer;
  const motor = new THREE.CylinderGeometry(0.1, 0.1, 0.13, 16);
  motor.rotateZ(Math.PI / 2);
  drive.push(motor.translate(inner * 0.17, 0, 0));
  drive.push(tube(v3(inner * 0.17, 0.0, 0), v3(inner * 0.17, 0.0, -0.2), 0.02, 6));
  // fender bracket to the drive housing
  drive.push(tube(v3(inner * 0.16, 0.08, 0), v3(inner * 0.16, 0.465, -0.05), 0.014, 6));
  drive.push(tube(v3(inner * 0.16, 0.08, 0.02), v3(inner * 0.16, 0.42, 0.25), 0.012, 6));
  return [fender, drive];
}

// ---------------------------------------------------------------- crew

interface Pose {
  shoulder: [THREE.Vector3, THREE.Vector3];
  elbow: [THREE.Vector3, THREE.Vector3];
  hand: [THREE.Vector3, THREE.Vector3];
}

/**
 * A seated, suited crew member (A7LB suit, PLSS backpack with the OPS on top,
 * helmet under the LEVA with its gold visor down). `o` is the seat point
 * (hip centre), forward -Z. Built from capsules and spheres.
 */
function astronaut(b: Batch, m: Mats, o: THREE.Vector3, commander: boolean, pose: Pose): void {
  const P = (x: number, y: number, z: number) => v3(o.x + x, o.y + y, o.z + z);
  // torso: a wide, deep capsule leaning back a little
  const torso = new THREE.CapsuleGeometry(0.19, 0.3, 4, 16);
  torso.scale(1.22, 1, 0.92);
  torso.rotateX(0.12);
  b.add(m.suit, at(torso, P(0, 0.3, 0.07)));
  // hips / seat of the suit
  const hips = new THREE.SphereGeometry(0.2, 16, 10);
  hips.scale(1.15, 0.7, 1);
  b.add(m.suit, at(hips, P(0, 0.04, 0.0)));
  // neck ring and helmet (LEVA shell, visor down)
  const ringG = new THREE.TorusGeometry(0.12, 0.024, 8, 20);
  ringG.rotateX(Math.PI / 2 + 0.12);
  b.add(m.alu, at(ringG, P(0, 0.6, 0.085)));
  const head = P(0, 0.76, 0.06);
  b.add(m.suit, sphere(0.176, head, 20));
  const visor = new THREE.SphereGeometry(0.181, 20, 12, Math.PI * 1.5 - 1.05, 2.1, 0.78, 1.12);
  b.add(m.visor, at(visor, head));
  if (commander) {
    // the commander's red stripe over the top of the helmet
    const stripe = new THREE.TorusGeometry(0.178, 0.012, 6, 24, Math.PI * 0.9);
    stripe.rotateY(Math.PI / 2);
    stripe.rotateX(-Math.PI * 0.05);
    b.add(m.red, at(stripe, head));
  }
  // PLSS with the OPS on top, on his back
  b.add(m.suit, rbox(0.47, 0.6, 0.24, 0.05, P(0, 0.42, 0.34), new THREE.Euler(0.12, 0, 0)));
  b.add(m.suit, rbox(0.42, 0.2, 0.22, 0.05, P(0, 0.82, 0.39), new THREE.Euler(0.12, 0, 0)));
  // remote control unit on the chest, the Hasselblad on its bracket
  b.add(m.dark, rbox(0.21, 0.13, 0.09, 0.02, P(0, 0.38, -0.15), new THREE.Euler(0.12, 0, 0)));
  b.add(m.black, rbox(0.1, 0.09, 0.09, 0.012, P(0, 0.28, -0.2)));
  b.add(m.alu, tube(P(0, 0.28, -0.245), P(0, 0.28, -0.275), 0.03, 10));
  // arms
  for (let s = 0; s < 2; s++) {
    const S = pose.shoulder[s].clone().add(o);
    const E = pose.elbow[s].clone().add(o);
    const H = pose.hand[s].clone().add(o);
    b.add(m.suit, sphere(0.095, S, 12));
    b.add(m.suit, limb(S, E, 0.078));
    b.add(m.suit, limb(E, H.clone().lerp(E, 0.12), 0.07));
    b.add(m.glove, sphere(0.058, H, 10));
    if (commander) {
      b.add(m.red, band(S, E, 0.42, 0.081, 0.05));
      b.add(m.red, band(S, E, 0.62, 0.08, 0.03));
    }
  }
  // legs: thigh forward along the seat, shin down to the footrest, overshoe
  // flat on the footrest (vehicle coordinates: the footrest is the chassis's)
  const t = FOOTREST.tilt;
  const downRest = v3(0, -Math.sin(t), Math.cos(t)); // along the footrest, toward the seat
  const upRest = v3(0, Math.cos(t), Math.sin(t)); // the footrest's normal
  for (const sx of [-0.12, 0.12]) {
    const hip = P(sx, 0.03, 0.0);
    const knee = P(sx * 1.2, 0.1, -0.44);
    const sole = v3(o.x + sx * 1.25, FOOTREST.y, FOOTREST.z).addScaledVector(upRest, FOOTREST.thick / 2 + SOLE.h / 2);
    const ankle = sole.clone().addScaledVector(downRest, 0.05).addScaledVector(upRest, 0.11);
    const toe = sole.clone().addScaledVector(downRest, -0.08).addScaledVector(upRest, 0.05);
    b.add(m.suit, limb(hip, knee, 0.1));
    b.add(m.suit, sphere(0.094, knee, 12));
    b.add(m.suit, limb(knee, ankle, 0.086));
    if (commander) b.add(m.red, band(hip, knee, 0.55, 0.103, 0.05));
    b.add(m.suit, limb(ankle, toe, 0.075));
    b.add(m.sole, at(new RoundedBoxGeometry(SOLE.w, SOLE.h, SOLE.len, 2, 0.012), sole, new THREE.Euler(t, 0, 0)));
  }
}

// ---------------------------------------------------------------- vehicle

const CREW_DIR = '/vehicles/crew/';

/** Both crew models, with the mission's decals; null if either fails to load. */
async function loadCrew(options: VehicleOptions): Promise<{ cdr: THREE.Object3D; lmp: THREE.Object3D } | null> {
  const suffix = options.light ? '_light' : '';
  try {
    const [cdr, lmp] = await Promise.all(['commander', 'lmp'].map((n) => loadGlb(`${CREW_DIR}${n}${suffix}.glb`)));
    const crew = options.crew;
    if (crew) {
      const loader = new THREE.TextureLoader();
      const decal = async (root: THREE.Object3D, node: string, file: string) => {
        const mesh = root.getObjectByName(node) as THREE.Mesh | undefined;
        const mat = mesh?.material as THREE.MeshStandardMaterial | undefined;
        if (!mat) return;
        const tex = await loader.loadAsync(`${CREW_DIR}decals/${file}.webp`);
        tex.colorSpace = THREE.SRGBColorSpace;
        tex.flipY = false; // glTF texture convention, as the exported map was
        mat.map?.dispose();
        mat.map = tex;
        mat.needsUpdate = true;
      };
      await Promise.all([
        decal(cdr, 'nametag', `nametag_${crew.commander}`),
        decal(lmp, 'nametag', `nametag_${crew.lmp}`),
        decal(cdr, 'missionpatch', `patch_${crew.patch}`),
        decal(lmp, 'missionpatch', `patch_${crew.patch}`),
      ]).catch((err) => console.warn('crew decals failed to load; keeping the exported ones', err));
    }
    for (const r of [cdr, lmp]) {
      r.traverse((o) => {
        o.castShadow = true;
        o.receiveShadow = true;
      });
    }
    return { cdr, lmp };
  } catch (err) {
    console.warn('crew models failed to load, using the primitives crew', err);
    return null;
  }
}

/** Seat points (hip centres) of the commander and the LMP; the crew models' origins. */
const SEAT_CDR = new THREE.Vector3(-0.33, 0.77, 0.1);
const SEAT_LMP = new THREE.Vector3(0.33, 0.77, 0.1);

const WEAVE_ALPHA_TEST = 0.3;
const WEAVE_SHADE = 0.62;

const CORNERS = ['FL', 'FR', 'RL', 'RR'] as const; // the controller's order

/** Fittings that only some missions' rovers carried: shown when listed in `fit`. */
const FIT_ONLY = new Set(['fender_mended_RR']);

/** The Blender LRV, adapted to the RoverModel contract; null if it fails to load or lacks a node. */
async function loadLrvGlb(options: VehicleOptions): Promise<{ model: RoverModel; body: THREE.Object3D } | null> {
  try {
    const scene = await loadGlb(`/vehicles/lrv${options.light ? '_light' : ''}.glb`);
    const node = (n: string) => {
      const o = scene.getObjectByName(n);
      if (!o) throw new Error(`lrv.glb has no node ${n}`);
      return o;
    };
    const omit = new Set(options.omit ?? []);
    const fit = new Set(options.fit ?? []);
    scene.traverse((o) => {
      // the option groups themselves; their meshes inside follow the group
      if (!o.name.startsWith('opt_') || o.parent?.name.startsWith('opt_')) return;
      const name = o.name.slice(4);
      o.visible = FIT_ONLY.has(name) ? fit.has(name) : !omit.has(name);
    });
    // a mended extension replaces the original one on its wheel
    for (const name of fit) {
      const m = /^fender_mended_(FL|FR|RL|RR)$/.exec(name);
      if (m) node(`fenderext_${m[1]}`).visible = false;
    }
    scene.traverse((o) => {
      o.castShadow = true;
      o.receiveShadow = true;
      // The tyres' and the high-gain dish's wire weave is alpha-tested. Up close
      // its texels are 0 or 1; in the small mip levels they average to the
      // weave's coverage (0.42), under the exported cutoff of 0.45, so at
      // driving distance the mesh vanished and only the chevrons and ribs
      // were left. Cutting below the coverage keeps it solid far away.
      const mat = (o as THREE.Mesh).material as THREE.MeshStandardMaterial | undefined;
      // Seen from afar the weave is then solid, so it is darkened toward what
      // wire over the shadowed inside of the tyre averages to.
      if (mat && mat.alphaTest > 0 && !mat.userData.weave) {
        mat.userData.weave = true;
        mat.alphaTest = WEAVE_ALPHA_TEST;
        mat.color.multiplyScalar(WEAVE_SHADE);
      }
    });
    const model: RoverModel = {
      root: scene,
      wheels: CORNERS.map((c) => node(`wheel_${c}`)),
      frontWheels: [node('steer_FL'), node('steer_FR')],
      rearWheels: [node('steer_RL'), node('steer_RR')],
      suspension: CORNERS.map((c) => node(`mount_${c}`)),
      // same axes as the primitives: rolling forward (-Z) is a negative turn about +X
      wheelSpinSign: -1,
    };
    return { model, body: node('body') };
  } catch (err) {
    console.warn('LRV model failed to load, using the primitives LRV', err);
    return null;
  }
}

export async function createLrvModel(options: VehicleOptions = {}): Promise<RoverModel> {
  const [glb, crewModels] = await Promise.all([loadLrvGlb(options), loadCrew(options)]);
  if (glb) {
    if (crewModels) {
      crewModels.cdr.position.copy(SEAT_CDR);
      crewModels.lmp.position.copy(SEAT_LMP);
      glb.body.add(crewModels.cdr, crewModels.lmp);
    }
    return glb.model;
  }
  const omit = new Set(options.omit ?? []);
  const m = materials();
  const root = new THREE.Group();
  root.name = 'lrv';
  const body = new THREE.Group();
  root.add(body);
  const b = new Batch();

  // --- chassis: three aluminium tube sections, floor and deck panels
  for (const sx of [-RAIL_X, RAIL_X]) {
    b.add(m.alu, tube(v3(sx, 0.4, -1.45), v3(sx, 0.4, 1.45), 0.022));
    b.add(m.alu, tube(v3(sx, 0.56, -0.6), v3(sx, 0.56, 0.62), 0.018));
    for (const z of [-0.6, 0.0, 0.62]) b.add(m.alu, tube(v3(sx, 0.4, z), v3(sx, 0.56, z), 0.016));
  }
  for (const z of [-1.45, -0.6, 0.62, 1.45]) b.add(m.alu, tube(v3(-RAIL_X, 0.4, z), v3(RAIL_X, 0.4, z), 0.02));
  b.add(m.floor, box(1.1, 0.016, 1.2, v3(0, 0.425, 0.01)));
  // footrest at the front of the centre chassis
  b.add(m.floor, box(1.0, FOOTREST.thick, 0.22, v3(0, FOOTREST.y, FOOTREST.z), new THREE.Euler(FOOTREST.tilt, 0, 0)));
  // outboard handholds beside each seat
  for (const sx of [-0.6, 0.6]) {
    b.add(m.alu, tube(v3(sx, 0.42, -0.32), v3(sx, 0.78, -0.18), 0.014));
    b.add(m.alu, tube(v3(sx, 0.78, -0.18), v3(sx, 0.78, 0.2), 0.014));
    b.add(m.alu, tube(v3(sx, 0.78, 0.2), v3(sx, 0.42, 0.3), 0.014));
  }

  // --- forward chassis: batteries and electronics under the dust covers
  b.add(m.blanket, rbox(1.04, 0.24, 0.8, 0.02, v3(0, 0.56, -1.03)));
  for (const sx of [-0.26, 0.26]) {
    b.add(m.mirror, box(0.48, 0.012, 0.72, v3(sx, 0.687, -1.03), new THREE.Euler(0.04, 0, 0)));
    b.add(m.alu, tube(v3(sx - 0.24, 0.69, -0.67), v3(sx + 0.24, 0.69, -0.67), 0.008, 5)); // hinge
  }
  b.add(m.dark, box(1.06, 0.04, 0.05, v3(0, 0.45, -1.44)));

  // --- LCRU on the front, its antennas, the TV camera
  const lcru = v3(0, 0.9, -1.55);
  b.add(m.blanket, rbox(0.5, 0.26, 0.2, 0.02, lcru));
  b.add(m.mirror, box(0.46, 0.01, 0.17, lcru.clone().add(v3(0, 0.135, 0))));
  b.add(m.alu, tube(v3(-0.18, 0.6, -1.45), v3(-0.18, 0.78, -1.53), 0.015));
  b.add(m.alu, tube(v3(0.18, 0.6, -1.45), v3(0.18, 0.78, -1.53), 0.015));
  // high-gain antenna: mast, umbrella dish of gold mesh on ribs, feed
  const hgaBase = v3(-0.2, 1.04, -1.56);
  const hgaTop = v3(-0.2, 1.6, -1.56);
  b.add(m.alu, tube(hgaBase, hgaTop, 0.018));
  b.add(m.dark, sphere(0.04, hgaTop, 10));
  {
    const axis = v3(-0.35, 0.72, -0.6).normalize();
    const q = new THREE.Quaternion().setFromUnitVectors(UP, axis);
    const f = 0.3;
    const pts: THREE.Vector2[] = [];
    for (let i = 0; i <= 8; i++) {
      const r = (i / 8) * 0.46;
      pts.push(new THREE.Vector2(Math.max(r, 0.002), (r * r) / (4 * f)));
    }
    const vertex = hgaTop.clone().addScaledVector(axis, 0.05);
    b.add(m.hga, at(new THREE.LatheGeometry(pts, 24), vertex, q));
    for (let k = 0; k < 12; k++) {
      const a = (k / 12) * Math.PI * 2;
      for (let i = 0; i < 4; i++) {
        const r0 = (i / 4) * 0.46;
        const r1 = ((i + 1) / 4) * 0.46;
        const p0 = v3(Math.cos(a) * r0, (r0 * r0) / (4 * f) + 0.004, Math.sin(a) * r0).applyQuaternion(q).add(vertex);
        const p1 = v3(Math.cos(a) * r1, (r1 * r1) / (4 * f) + 0.004, Math.sin(a) * r1).applyQuaternion(q).add(vertex);
        b.add(m.alu, tube(p0, p1, 0.0045, 4));
      }
    }
    b.add(m.alu, tube(vertex, vertex.clone().addScaledVector(axis, f), 0.008, 5));
    b.add(m.dark, sphere(0.022, vertex.clone().addScaledVector(axis, f), 8));
  }
  // low-gain antenna: a helix on a thin mast
  b.add(m.alu, tube(v3(0.2, 1.04, -1.56), v3(0.2, 1.55, -1.56), 0.012));
  b.add(m.blanket, tube(v3(0.2, 1.55, -1.56), v3(0.2, 2.02, -1.56), 0.024, 10, 0.018));
  // TV camera (GCTA) on its pan/tilt mount, wrapped in its gold thermal blanket
  b.add(m.alu, tube(v3(0.0, 0.69, -1.3), v3(0.0, 1.13, -1.33), 0.022));
  b.add(m.dark, rbox(0.12, 0.08, 0.12, 0.015, v3(0, 1.16, -1.33)));
  b.add(m.gold, rbox(0.19, 0.16, 0.34, 0.03, v3(0, 1.28, -1.36)));
  b.add(m.black, tube(v3(0, 1.28, -1.53), v3(0, 1.28, -1.62), 0.05, 14, 0.055));
  b.add(m.dark, box(0.22, 0.008, 0.2, v3(0, 1.37, -1.48)));

  // --- console and the hand controller
  {
    const q = new THREE.Quaternion().setFromEuler(new THREE.Euler(-0.55, 0, 0));
    const c = v3(0, 1.0, -0.66);
    b.add(m.alu, tube(v3(0, 0.43, -0.62), v3(0, 0.9, -0.64), 0.03));
    b.add(m.blanket, at(new RoundedBoxGeometry(0.44, 0.3, 0.08, 2, 0.015), c, q));
    const face = new THREE.PlaneGeometry(0.4, 0.26);
    face.translate(0, 0, 0.042);
    b.add(m.panel, at(face, c, q));
    // the sun shadow device on top
    b.add(m.dark, box(0.05, 0.05, 0.03, c.clone().add(v3(0, 0.17, -0.06))));
  }
  const handle = v3(0, 0.95, -0.22);
  b.add(m.dark, tube(v3(0, 0.43, -0.22), v3(0, 0.86, -0.22), 0.024));
  b.add(m.dark, rbox(0.08, 0.06, 0.09, 0.01, v3(0, 0.88, -0.22)));
  b.add(m.black, tube(v3(0, 0.9, -0.22), v3(0, 0.98, -0.22), 0.016));
  b.add(m.black, tube(v3(-0.055, 0.985, -0.22), v3(0.055, 0.985, -0.22), 0.014));
  // armrest between the seats
  b.add(m.alu, tube(v3(0, 0.43, 0.3), v3(0, 0.84, 0.22), 0.016));
  b.add(m.blanket, rbox(0.08, 0.05, 0.42, 0.02, v3(0, 0.85, 0.05)));

  // --- seats: tube frames, webbing pan and back, lap belt
  const seats = [-0.33, 0.33];
  for (const sx of seats) {
    const y = 0.71;
    const z0 = -0.12;
    const z1 = 0.34;
    const w = 0.24;
    const c = [v3(sx - w, y, z0), v3(sx + w, y, z0), v3(sx + w, y, z1), v3(sx - w, y, z1)];
    for (let i = 0; i < 4; i++) b.add(m.alu, tube(c[i], c[(i + 1) % 4], 0.014));
    for (const p of c) b.add(m.alu, tube(p, v3(p.x, 0.43, p.z), 0.012));
    const pan = new THREE.PlaneGeometry(2 * w - 0.02, z1 - z0 - 0.02, 1, 1);
    pan.rotateX(-Math.PI / 2);
    b.add(m.webbing, at(pan, v3(sx, y, (z0 + z1) / 2)));
    // low seat back: the PLSS sits above it
    const bt = [v3(sx - w, y, z1), v3(sx - w, 0.88, z1 + 0.05), v3(sx + w, 0.88, z1 + 0.05), v3(sx + w, y, z1)];
    for (let i = 0; i < 3; i++) b.add(m.alu, tube(bt[i], bt[i + 1], 0.014));
    const back = new THREE.PlaneGeometry(2 * w - 0.02, 0.17);
    back.rotateX(-0.28);
    b.add(m.webbing, at(back, v3(sx, 0.795, z1 + 0.025)));
    // lap belt across the thighs (on top of them, not inside)
    b.add(m.bag, box(0.46, 0.012, 0.05, v3(sx, 0.935, -0.12), new THREE.Euler(0.1, 0, 0)));
  }
  // stowage bags under the seats
  b.add(m.bag, rbox(0.9, 0.18, 0.36, 0.05, v3(0, 0.52, 0.12)));

  // --- aft chassis: deck, Apollo 17's geology tool carrier, bags, SEP receiver, gravimeter
  b.add(m.floor, box(1.04, 0.016, 0.82, v3(0, 0.46, 1.04)));
  {
    const zc = 1.5;
    const fr = [v3(-0.42, 0.47, zc), v3(-0.42, 1.12, zc), v3(0.42, 1.12, zc), v3(0.42, 0.47, zc)];
    for (let i = 0; i < 3; i++) b.add(m.alu, tube(fr[i], fr[i + 1], 0.016));
    b.add(m.alu, tube(v3(-0.42, 0.8, zc), v3(0.42, 0.8, zc), 0.012));
    b.add(m.dark, box(0.84, 0.05, 0.1, v3(0, 0.62, zc)));
    // tool handles standing in the carrier, with their heads
    const tools: [number, number, number][] = [[-0.33, 1.42, 0.014], [-0.22, 1.36, 0.012], [-0.08, 1.48, 0.015], [0.06, 1.3, 0.012], [0.18, 1.44, 0.014], [0.3, 1.25, 0.018]];
    for (const [x, top, r] of tools) b.add(m.alu, tube(v3(x, 0.55, zc + 0.04), v3(x, top, zc + 0.05), r, 6));
    b.add(m.dark, box(0.26, 0.035, 0.03, v3(-0.08, 1.49, zc + 0.05))); // rake head
    for (let k = 0; k < 9; k++) b.add(m.dark, tube(v3(-0.2 + k * 0.03, 1.47, zc + 0.05), v3(-0.2 + k * 0.03, 1.4, zc + 0.08), 0.004, 4));
    b.add(m.alu, box(0.08, 0.1, 0.05, v3(0.18, 1.48, zc + 0.05))); // scoop
    b.add(m.dark, box(0.11, 0.04, 0.04, v3(0.06, 1.32, zc + 0.05))); // hammer
    // core tubes in their rack
    for (let k = 0; k < 4; k++) b.add(m.alu, tube(v3(-0.32 + k * 0.05, 0.66, zc - 0.06), v3(-0.32 + k * 0.05, 1.02, zc - 0.06), 0.017, 8));
    // sample collection bags hanging on the carrier's back
    b.add(m.bag, rbox(0.22, 0.28, 0.12, 0.03, v3(-0.2, 0.95, zc + 0.1)));
    b.add(m.bag, rbox(0.22, 0.28, 0.12, 0.03, v3(0.2, 0.95, zc + 0.1)));
    b.add(m.bag, rbox(0.3, 0.16, 0.12, 0.03, v3(0, 0.7, zc + 0.1)));
  }
  // SEP receiver (aft right) with its loop antenna; traverse gravimeter (aft left): Apollo 17's,
  // left off with mission.json vehicleOptions.omit
  if (!omit.has('sep')) {
    b.add(m.blanket, rbox(0.34, 0.2, 0.28, 0.02, v3(0.28, 0.57, 1.08)));
    b.add(m.alu, tube(v3(0.28, 0.67, 1.08), v3(0.28, 0.95, 1.08), 0.01, 5));
    const loop = () => new THREE.TorusGeometry(0.2, 0.008, 5, 28);
    b.add(m.dark, at(loop(), v3(0.28, 1.15, 1.08), new THREE.Euler(0, 0.6, 0)));
    b.add(m.dark, at(loop(), v3(0.28, 1.15, 1.08), new THREE.Euler(0, -0.45, 0)));
  }
  if (!omit.has('gravimeter')) {
    b.add(m.blanket, rbox(0.3, 0.3, 0.3, 0.03, v3(-0.28, 0.62, 1.06)));
    b.add(m.mirror, box(0.26, 0.01, 0.26, v3(-0.28, 0.775, 1.06)));
  }

  // --- crew: commander in the left seat driving, LMP in the right seat
  // hip points 3 cm above the webbing pan (y 0.71) plus the suit's seat: the
  // hips settle into the webbing a little, not through it
  const cdr = SEAT_CDR.clone();
  const lmp = SEAT_LMP.clone();
  const kneesPose = (): Pose => ({
    shoulder: [v3(-0.25, 0.5, 0.08), v3(0.25, 0.5, 0.08)],
    elbow: [v3(-0.31, 0.27, -0.1), v3(0.31, 0.27, -0.1)],
    hand: [v3(-0.17, 0.16, -0.38), v3(0.17, 0.16, -0.38)],
  });
  const cdrPose = kneesPose();
  // right hand on the T-handle between the seats
  cdrPose.elbow[1] = v3(0.33, 0.32, -0.08);
  cdrPose.hand[1] = handle.clone().sub(cdr).add(v3(0, 0.01, 0));
  if (!crewModels) astronaut(b, m, cdr, true, cdrPose);
  // the LMP's inboard (left) arm tucked in: flared like his right one it ran
  // through the commander's right arm, which reaches to the T-handle
  const lmpPose = kneesPose();
  lmpPose.shoulder[0] = v3(-0.23, 0.5, 0.08);
  lmpPose.elbow[0] = v3(-0.17, 0.27, -0.12);
  if (!crewModels) astronaut(b, m, lmp, false, lmpPose);
  if (crewModels) {
    crewModels.cdr.position.copy(cdr);
    crewModels.lmp.position.copy(lmp);
    body.add(crewModels.cdr, crewModels.lmp);
  }

  b.build(body);

  // --- wheels: mount (suspension) → steer → wheel (spin)
  const wheels: THREE.Object3D[] = [];
  const front: THREE.Object3D[] = [];
  const rear: THREE.Object3D[] = [];
  const mounts: THREE.Object3D[] = [];
  // order: front-left, front-right, rear-left, rear-right (the controller's corners)
  const corners: [number, number][] = [[-1, -1], [1, -1], [-1, 1], [1, 1]];
  for (const [sx, sz] of corners) {
    const mount = new THREE.Group();
    mount.position.set(sx * HALF_TRACK, HUB_Y, sz * HALF_BASE);
    const steer = new THREE.Group();
    mount.add(steer);
    const wheel = buildWheel(m, sx);
    steer.add(wheel);
    const [fenderGeos, driveGeos] = buildSteered(m, sx);
    const sb = new Batch();
    for (const g of fenderGeos) sb.add(m.fender, g);
    for (const g of driveGeos) sb.add(m.dark, g);
    sb.build(steer);
    // upper and lower wishbones from the chassis rail to the traction drive, and the damper
    const ab = new Batch();
    const inX = -sx * (HALF_TRACK - RAIL_X);
    const dX = -sx * 0.22;
    for (const [yIn, yOut] of [[0.13, 0.07], [-0.03, -0.06]]) {
      ab.add(m.dark, tube(v3(inX, yIn, -0.16), v3(dX, yOut, 0), 0.016, 6));
      ab.add(m.dark, tube(v3(inX, yIn, 0.16), v3(dX, yOut, 0), 0.016, 6));
    }
    ab.add(m.alu, tube(v3(inX, 0.24, -sz * 0.08), v3(dX, 0.02, 0), 0.022, 8));
    ab.build(mount);
    root.add(mount);
    wheels.push(wheel);
    mounts.push(mount);
    (sz < 0 ? front : rear).push(steer);
  }

  root.traverse((o) => {
    o.castShadow = true;
  });
  // rolling forward (-Z) is a negative rotation about the +X axle
  return { root, wheels, frontWheels: front, rearWheels: rear, wheelSpinSign: -1, suspension: mounts };
}
