import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import type { Heightfield } from '../terrain/heightfield';
import type { Waypoint } from '../waypoints/waypoints';

// Per-mission static scenery: hardware the crews left standing at the site.
// A mission lists its props in a JSON file named by mission.json `props`
// (Apollo 17: data/props.json); a mission without one loads nothing here and
// fetches nothing. Each entry is placed at a stop's position (or at a bearing
// and distance from it) on the heightfield:
//
//   { "type": "lm",    "stop": "eva1_lm", "headingDeg": 270, "stages": "full" | "descent" }
//   { "type": "flag",  "stop": "eva1_lm", "offset": { "bearingDeg": 330, "distanceM": 10 }, "flyDeg": 90 }
//   { "type": "alsep", "stop": "eva1_alsep", "earth": { "azimuthDeg": 240, "elevationDeg": 54 } }
//
// An ALSEP without `experiments` is Apollo 17's array (RTG and experiments at
// fixed offsets in buildAlsep). With them, the RTG goes at `rtg` and each listed
// experiment at its bearing and distance from the central station:
//   "rtg": { "bearingDeg": 95, "distanceM": 3.4 },
//   "experiments": [ { "kind": "pse", "bearingDeg": 297, "distanceM": 3.4 }, ... ]
// kinds: pse (passive seismometer), lsm (magnetometer), sws (solar wind
// spectrometer), side (ion detector on its ground screen), ccig (cold cathode
// gauge), hfe (heat-flow electronics), probe (heat-flow probe hole), lrrr (laser
// retroreflector, tilted toward the Earth; no cable), and Apollo 17's lsg, leam,
// lace, lspe; Apollo 16's mortar (the active seismic experiment's mortar
// package, its launch tubes tilted away from the station) and geophone (a
// geophone with its marker flag). Optional per experiment: "chain": true runs
// its cable from the previous cabled part instead of the station (a geophone
// line), "cable": "broken" leaves its cable lying loose ~1 m short of the
// station (Apollo 16's heat-flow electronics).
//
//   { "type": "fuv", "stop": "eva1_lm", "offset": {...}, "aim": { "azimuthDeg": 134, "elevationDeg": 39 } }
//   { "type": "crd", "stop": "eva1_lm", "offset": {...}, "headingDeg": 180 }
// fuv: Apollo 16's far-ultraviolet camera on its tripod, aimed at `aim`, with its
// battery box; crd: the cosmic ray detector panel, propped up facing `headingDeg`.
//
// headingDeg / bearingDeg / flyDeg are compass azimuths (clockwise from north).
// Everything is built from primitives at true size and merged into one mesh per
// material; materials are MeshStandardMaterial so main.ts's traversal hands them
// to lighting.setupMaterial (shadow cascades). Props cast and receive shadows,
// and are decoration only: nothing collides with them.

export interface PropSpec {
  type: 'lm' | 'flag' | 'alsep' | 'fuv' | 'crd';
  stop?: string;
  lon?: number;
  lat?: number;
  offset?: { bearingDeg: number; distanceM: number };
  headingDeg?: number;
  stages?: 'full' | 'descent';
  /** LM: optional parts of the Blender model shown on this mission (nodes `opt_<name>`, e.g. "bell_dented": Apollo 15's crumpled descent engine skirt). */
  fit?: string[];
  flyDeg?: number;
  earth?: { azimuthDeg: number; elevationDeg: number };
  rtg?: { bearingDeg: number; distanceM: number };
  experiments?: AlsepExperiment[];
  aim?: { azimuthDeg: number; elevationDeg: number };
}

export interface AlsepExperiment {
  kind: 'pse' | 'lsm' | 'sws' | 'side' | 'ccig' | 'hfe' | 'probe' | 'lrrr' | 'lsg' | 'leam' | 'lace' | 'lspe' | 'mortar' | 'geophone';
  bearingDeg: number;
  distanceM: number;
  chain?: boolean;
  cable?: 'broken';
  /** Its cable starts here (bearing and distance from the central station) instead of at the station: Apollo 17's geophones ran to the geophone module. */
  from?: { bearingDeg: number; distanceM: number };
  /** Optional parts of the Blender model shown for this experiment (`opt_<name>`, e.g. the LSM's "cover_white" on Apollo 15). */
  fit?: string[];
}

interface PropsFile {
  props?: PropSpec[];
}

const UP = new THREE.Vector3(0, 1, 0);
const v3 = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
const DEG = Math.PI / 180;

/** How far each prop type reaches from its point, metres (the LM's footpads; the ALSEP central station). Also read by tools/sim_legs.ts. */
export const KEEP_OUT_M: Record<PropSpec['type'], number> = { lm: 4.8, flag: 0, alsep: 0.5, fuv: 0, crd: 0 };

export interface LoadedProps {
  group: THREE.Group;
  /** Per stop with a prop standing on its point: how far that prop reaches (the autopilot stops short of it). */
  keepOutM: Map<string, number>;
  /** Hardware a tap or click can pick (world space spheres; the ALSEP is merged into few meshes, so no mesh raycasts). */
  pickables: Pickable[];
}

export interface Pickable {
  /** a key of public/props/facts.json items */
  kind: string;
  center: THREE.Vector3;
  radius: number;
}

/** [centre height above the ground, radius] of each ALSEP item's pick sphere, metres. */
const PICK_SIZE: Record<string, [number, number]> = {
  station: [0.5, 1.0], rtg: [0.4, 0.8], pse: [0.3, 0.6], lsm: [0.3, 0.8], sws: [0.4, 0.8], side: [0.3, 0.8],
  ccig: [0.2, 0.6], hfe: [0.3, 0.7], probe: [0.2, 0.5], lrrr: [0.3, 0.9], lsg: [0.3, 0.7], leam: [0.3, 0.7],
  lace: [0.3, 0.7], lspe: [0.3, 0.7], mortar: [0.3, 0.7], geophone: [0.2, 0.5],
};

/** Loads and places a mission's props; null when the file has none. */
export async function loadProps(
  url: string,
  field: Heightfield,
  waypoints: Waypoint[],
  toWorld: (lon: number, lat: number) => { x: number; z: number },
  light = false,
): Promise<LoadedProps | null> {
  const res = await fetch(url);
  if (!res.ok || !(res.headers.get('content-type') ?? '').includes('json')) return null;
  const file = (await res.json()) as PropsFile;
  if (!file.props?.length) return null;
  const byRmc = new Map(waypoints.map((w) => [w.rmc, w]));
  const group = new THREE.Group();
  group.name = 'props';
  const m = materials();
  const keepOutM = new Map<string, number>();
  const pickables: Pickable[] = [];
  const lib = file.props.some((s) => s.type !== 'lm') ? await loadSurfaceLib(light) : null;
  for (const spec of file.props) {
    let p: { x: number; z: number } | null = null;
    if (spec.stop) {
      const w = byRmc.get(spec.stop);
      if (w) p = { x: w.x, z: w.z };
    } else if (spec.lon !== undefined && spec.lat !== undefined) {
      p = toWorld(spec.lon, spec.lat);
    }
    if (!p) {
      console.warn('prop without a position', spec);
      continue;
    }
    if (spec.offset) {
      const b = spec.offset.bearingDeg * DEG;
      p = { x: p.x + Math.sin(b) * spec.offset.distanceM, z: p.z - Math.cos(b) * spec.offset.distanceM };
    }
    const lmGlb = spec.type === 'lm' ? await loadLmGlb(spec, light) : null;
    const obj =
      spec.type === 'lm'
        ? lmGlb
          ? placeLm(lmGlb, field, p, (spec.headingDeg ?? 0) * DEG)
          : buildLm(m, spec.stages !== 'descent', field, p, (spec.headingDeg ?? 0) * DEG)
        : spec.type === 'flag'
          ? buildFlag(m, (spec.flyDeg ?? 90) * DEG, lib, spec.fit)
          : spec.type === 'alsep'
            ? buildAlsep(m, field, p, spec.earth ?? { azimuthDeg: 240, elevationDeg: 54 }, spec, lib, pickables)
            : spec.type === 'fuv'
              ? buildFuv(m, spec.aim ?? { azimuthDeg: 180, elevationDeg: 45 }, lib)
              : spec.type === 'crd'
                ? buildCrd(m, (spec.headingDeg ?? 180) * DEG, lib)
                : null;
    if (!obj) continue;
    if (spec.type === 'flag' || spec.type === 'fuv' || spec.type === 'crd') obj.position.set(p.x, field.heightAt(p.x, p.z), p.z);
    group.add(obj);
    const gy = field.heightAt(p.x, p.z);
    if (spec.type === 'lm') pickables.push({ kind: 'lm', center: v3(p.x, gy + 2, p.z), radius: 4.5 });
    else if (spec.type === 'flag') {
      // the cloth hangs from a crossbar that points the way the flag flies
      const fly = (spec.flyDeg ?? 90) * DEG;
      pickables.push({ kind: 'flag', center: v3(p.x + Math.sin(fly) * 0.7, gy + 1.6, p.z - Math.cos(fly) * 0.7), radius: 1.1 });
    } else if (spec.type === 'fuv') pickables.push({ kind: 'fuv', center: v3(p.x, gy + 0.5, p.z), radius: 0.9 });
    else if (spec.type === 'crd') pickables.push({ kind: 'crd', center: v3(p.x, gy + 0.4, p.z), radius: 0.7 });
    if (spec.stop && !spec.offset && KEEP_OUT_M[spec.type] > 0) {
      keepOutM.set(spec.stop, Math.max(keepOutM.get(spec.stop) ?? 0, KEEP_OUT_M[spec.type]));
    }
  }
  group.traverse((o) => {
    o.castShadow = true;
    o.receiveShadow = true;
  });
  return { group, keepOutM, pickables };
}

// ---------------------------------------------------------------- materials and textures

/** Crinkled foil: a bump map of random facets. */
function foilBump(): THREE.Texture {
  const s = 256;
  const c = document.createElement('canvas');
  c.width = c.height = s;
  const g = c.getContext('2d')!;
  g.fillStyle = '#808080';
  g.fillRect(0, 0, s, s);
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
  for (let i = 0; i < 900; i++) {
    const x = rnd() * s;
    const y = rnd() * s;
    const r = 6 + rnd() * 26;
    const v = 70 + rnd() * 116;
    g.fillStyle = `rgb(${v},${v},${v})`;
    g.beginPath();
    const n = 3 + ((rnd() * 3) | 0);
    for (let k = 0; k < n; k++) {
      const a = (k / n) * Math.PI * 2 + rnd();
      g.lineTo(x + Math.cos(a) * r, y + Math.sin(a) * r * 0.6);
    }
    g.fill();
  }
  const t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  return t;
}

/** The 50-star flag, 3 by 5 units of its own aspect. */
function flagTexture(): THREE.Texture {
  const w = 380;
  const h = 200;
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const g = c.getContext('2d')!;
  for (let i = 0; i < 13; i++) {
    g.fillStyle = i % 2 ? '#f2f0ea' : '#b22234';
    g.fillRect(0, (i * h) / 13, w, h / 13 + 1);
  }
  const cw = w * 0.4;
  const ch = (h * 7) / 13;
  g.fillStyle = '#3c3b6e';
  g.fillRect(0, 0, cw, ch);
  g.fillStyle = '#f2f0ea';
  for (let r = 0; r < 9; r++) {
    const cols = r % 2 ? 5 : 6;
    for (let k = 0; k < cols; k++) {
      const x = (cw / 12) * (2 * k + 1 + (r % 2));
      const y = (ch / 10) * (r + 1);
      g.beginPath();
      g.arc(x, y, 3.2, 0, Math.PI * 2);
      g.fill();
    }
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 4;
  return t;
}

function materials() {
  const std = (color: number, roughness: number, metalness: number, extra: THREE.MeshStandardMaterialParameters = {}) =>
    new THREE.MeshStandardMaterial({ color, roughness, metalness, ...extra });
  const bump = foilBump();
  bump.repeat.set(0.7, 0.7);
  return {
    // aluminised Kapton on the descent stage: amber-gold, crinkled
    gold: std(0xc8962f, 0.42, 0.75, { bumpMap: bump, bumpScale: 2.2 }),
    goldSmooth: std(0xc29236, 0.5, 0.6),
    // black Inconel / black-painted panels and blankets
    black: std(0x161617, 0.62, 0.25, { bumpMap: bump, bumpScale: 1.2 }),
    // ascent stage skin: anodised aluminium panels, grey-beige
    skin: std(0xb4b1a8, 0.6, 0.1),
    skinDark: std(0x5c5d60, 0.65, 0.15),
    faceDark: std(0x2c2c2e, 0.7, 0.2), // the ascent stage's dark front around the windows
    silver: std(0xc9cacb, 0.35, 0.7, { bumpMap: bump, bumpScale: 1.0 }),
    // the ALSEP's sunshields, thermal curtains and shrouds (aluminised mylar and
    // painted plate): the LM's silver mirrored the sun into a blooming white glare,
    // flat on the ground or face-up under a high sun; rougher and less metallic
    shield: std(0xaeafb0, 0.62, 0.35, { bumpMap: bump, bumpScale: 1.0 }),
    strut: std(0xa8a9a8, 0.45, 0.6),
    nozzle: std(0x2b2a2a, 0.5, 0.6, { side: THREE.DoubleSide }),
    glass: std(0x0b0d10, 0.08, 0.9, { side: THREE.DoubleSide }),
    white: std(0xe6e3da, 0.78, 0.0),
    flag: std(0xffffff, 0.82, 0.0, { map: flagTexture(), side: THREE.DoubleSide }),
    dish: std(0xd6d4cf, 0.5, 0.2, { side: THREE.DoubleSide }),
    rtg: std(0x3a3a3c, 0.55, 0.5),
    cable: std(0x2a2a2a, 0.7, 0.1),
  };
}
type Mats = ReturnType<typeof materials>;

// ---------------------------------------------------------------- geometry helpers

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
    g = g.clone();
    let list = this.parts.get(mat);
    if (!list) this.parts.set(mat, (list = []));
    list.push(g);
  }

  build(parent: THREE.Object3D): void {
    for (const [mat, list] of this.parts) {
      const merged = mergeGeometries(list, false);
      if (!merged) continue;
      merged.computeBoundingSphere();
      parent.add(new THREE.Mesh(merged, mat));
    }
    for (const list of this.parts.values()) list.forEach((g) => g.dispose());
    this.parts.clear();
  }
}

function at(geo: THREE.BufferGeometry, pos: THREE.Vector3, rot?: THREE.Euler | THREE.Quaternion): THREE.BufferGeometry {
  const q = rot instanceof THREE.Euler ? new THREE.Quaternion().setFromEuler(rot) : (rot ?? new THREE.Quaternion());
  return geo.applyMatrix4(new THREE.Matrix4().compose(pos, q, new THREE.Vector3(1, 1, 1)));
}

/** A cylinder from a to b (radius r at a, r2 at b). */
function tube(a: THREE.Vector3, b: THREE.Vector3, r: number, seg = 8, r2 = r): THREE.BufferGeometry {
  const d = b.clone().sub(a);
  const g = new THREE.CylinderGeometry(r2, r, d.length(), seg, 1, false);
  return at(g, a.clone().add(b).multiplyScalar(0.5), new THREE.Quaternion().setFromUnitVectors(UP, d.normalize()));
}

function box(w: number, h: number, d: number, pos: THREE.Vector3, rot?: THREE.Euler): THREE.BufferGeometry {
  return at(new THREE.BoxGeometry(w, h, d), pos, rot);
}

/** A flat-sided prism: the outline (x, z pairs) extruded from y0 to y1. */
function prism(outline: [number, number][], y0: number, y1: number): THREE.BufferGeometry {
  const shape = new THREE.Shape(outline.map(([x, z]) => new THREE.Vector2(x, -z)));
  const g = new THREE.ExtrudeGeometry(shape, { depth: y1 - y0, bevelEnabled: false });
  g.rotateX(-Math.PI / 2);
  g.translate(0, y0, 0);
  return g;
}

/** Regular octagon-ish outline: a square of half-size s with corners cut by c. */
function chamfered(s: number, c: number): [number, number][] {
  return [
    [-s + c, -s], [s - c, -s], [s, -s + c], [s, s - c],
    [s - c, s], [-s + c, s], [-s, s - c], [-s, -s + c],
  ];
}

/** A parabolic dish of radius r facing +Y, depth d. */
function dish(r: number, d: number, seg = 18): THREE.BufferGeometry {
  const pts: THREE.Vector2[] = [];
  for (let i = 0; i <= 6; i++) {
    const t = i / 6;
    pts.push(new THREE.Vector2(r * t, d * t * t));
  }
  return new THREE.LatheGeometry(pts, seg);
}

/** Rotation taking +Y to `dir`. */
const toward = (dir: THREE.Vector3) => new THREE.Quaternion().setFromUnitVectors(UP, dir.clone().normalize());

// ---------------------------------------------------------------- the lunar module

// LM local frame: footpads' undersides at y = 0, front (+Z of the spacecraft,
// the ladder and hatch side) toward -Z, +X to the LM's right as seen from the
// porch (the commander stood on the left, -X). Sizes: descent stage body 4.2 m
// across its octagon, 1.65 m tall, top deck at ~3.2 m; footpads 0.94 m across,
// 9.4 m apart edge to edge; ascent stage 2.8 m tall, ~4.3 m wide over its RCS
// quads; overall height ~7 m.
const DS = { half: 2.1, chamfer: 0.62, y0: 1.5, y1: 3.12 };
const PAD = { r: 0.47, centre: 4.23, h: 0.14 };

/**
 * The Blender LM (public/props/lm.glb, built by tools/models/run_lm.sh from
 * NINATOR's CC BY 4.0 model, see CREDITS.md): the same footprint as buildLm
 * (pads at PAD.centre, ladder toward -Z, origin on the ground between the
 * pads), nodes `descent` and `ascent`, and `opt_<name>` parts shown only when
 * listed in the spec's `fit`. null if it fails to load; buildLm stands in.
 */
async function loadLmGlb(spec: PropSpec, light: boolean): Promise<THREE.Group | null> {
  try {
    const { loadGlb } = await import('../rover/gltfModel');
    const root = await loadGlb(`/props/lm${light ? '_light' : ''}.glb`);
    const fit = new Set(spec.fit ?? []);
    root.traverse((o) => {
      if (o.name.startsWith('opt_') && !o.parent?.name.startsWith('opt_')) o.visible = fit.has(o.name.slice(4));
    });
    const ascent = root.getObjectByName('ascent');
    if (!ascent) throw new Error('lm.glb has no ascent node');
    ascent.visible = spec.stages !== 'descent';
    root.name = spec.stages === 'descent' ? 'lm-descent-stage' : 'lm';
    return root;
  } catch (err) {
    console.warn('LM model failed to load, using the primitives LM', err);
    return null;
  }
}

/** Rest an LM's four pads on the ground (the mean of the terrain under them), facing `heading`. */
function placeLm(root: THREE.Object3D, field: Heightfield, p: { x: number; z: number }, heading: number): THREE.Object3D {
  let y = 0;
  for (let k = 0; k < 4; k++) {
    const a = (k * Math.PI) / 2 + heading;
    y += field.heightAt(p.x + Math.sin(a) * PAD.centre, p.z - Math.cos(a) * PAD.centre);
  }
  root.position.set(p.x, y / 4 - 0.04, p.z);
  root.rotation.y = -heading;
  return root;
}

function buildLm(m: Mats, ascent: boolean, field: Heightfield, p: { x: number; z: number }, heading: number): THREE.Group {
  const b = new Batch();
  const root = new THREE.Group();
  root.name = ascent ? 'lm' : 'lm-descent-stage';

  // --- descent stage body: gold foil sides, black bands and underside
  const oct = chamfered(DS.half, DS.chamfer);
  b.add(m.gold, prism(oct, DS.y0 + 0.12, DS.y1 - 0.18));
  b.add(m.black, prism(chamfered(DS.half + 0.01, DS.chamfer), DS.y1 - 0.18, DS.y1));
  b.add(m.black, prism(chamfered(DS.half - 0.05, DS.chamfer), DS.y0, DS.y0 + 0.12));
  // quadrant blankets on the corner faces hang a little proud of the body: black
  for (let q = 0; q < 4; q++) {
    const a = Math.PI / 4 + (q * Math.PI) / 2;
    const r = DS.half - DS.chamfer / 2 + 0.02;
    const g = new THREE.BoxGeometry(DS.chamfer * Math.SQRT2 * 0.95, 1.05, 0.05);
    b.add(m.black, at(g, v3(Math.sin(a) * r, DS.y0 + 0.75, -Math.cos(a) * r), new THREE.Euler(0, -a, 0)));
  }
  // top deck
  b.add(m.skinDark, prism(chamfered(DS.half - 0.25, DS.chamfer), DS.y1, DS.y1 + 0.06));

  // descent engine bell under the body (shortened clearance, as flown)
  const bell = new THREE.LatheGeometry(
    [v3(0.76, 0, 0), v3(0.62, 0.3, 0), v3(0.45, 0.6, 0), v3(0.34, 0.85, 0)].map((v) => new THREE.Vector2(v.x, v.y)),
    24,
  );
  b.add(m.nozzle, at(bell, v3(0, DS.y0 - 0.85, 0)));

  // --- legs: one on each main face (front = ladder leg)
  for (let k = 0; k < 4; k++) {
    const a = (k * Math.PI) / 2; // 0 = front (-Z)
    const d = v3(Math.sin(a), 0, -Math.cos(a));
    const l = v3(Math.cos(a), 0, Math.sin(a));
    const top = d.clone().multiplyScalar(DS.half + 0.05).setY(DS.y1 - 0.35);
    const foot = d.clone().multiplyScalar(PAD.centre).setY(PAD.h + 0.12);
    // primary strut: thick outer cylinder above, the shock-absorber piston below
    const mid = top.clone().lerp(foot, 0.58);
    b.add(m.gold, tube(top, mid, 0.085, 10));
    b.add(m.strut, tube(mid, foot, 0.055, 10));
    // secondary struts from the knee back to the body's lower corners
    const knee = top.clone().lerp(foot, 0.8);
    for (const s of [-1, 1]) {
      const base = d.clone().multiplyScalar(DS.half - 0.1).add(l.clone().multiplyScalar(s * 1.05)).setY(DS.y0 + 0.08);
      b.add(m.strut, tube(knee, base, 0.04, 8));
      // deployment truss: from the strut's middle to the body's side
      const side = d.clone().multiplyScalar(DS.half).add(l.clone().multiplyScalar(s * 0.75)).setY(DS.y0 + 0.65);
      b.add(m.strut, tube(top.clone().lerp(foot, 0.42), side, 0.025, 6));
    }
    // footpad: a shallow dish on a ball joint
    const pad = new THREE.LatheGeometry(
      [new THREE.Vector2(0, 0), new THREE.Vector2(PAD.r * 0.82, 0), new THREE.Vector2(PAD.r, PAD.h * 0.7), new THREE.Vector2(PAD.r * 0.97, PAD.h), new THREE.Vector2(0, PAD.h)],
      20,
    );
    b.add(m.goldSmooth, at(pad, d.clone().multiplyScalar(PAD.centre)));
    b.add(m.strut, at(new THREE.SphereGeometry(0.09, 10, 6), foot.clone()));
    // lunar-surface sensing probes (side and rear legs), bent back on landing
    if (k !== 0) {
      const p0 = d.clone().multiplyScalar(PAD.centre - 0.25).setY(0.1);
      b.add(m.strut, tube(p0, p0.clone().add(l.clone().multiplyScalar(0.7)).setY(0.03), 0.012, 5));
    }
  }

  // --- ladder on the front strut, porch at its top
  {
    const d = v3(0, 0, -1);
    const top = d.clone().multiplyScalar(DS.half + 0.05).setY(DS.y1 - 0.35);
    const foot = d.clone().multiplyScalar(PAD.centre).setY(PAD.h + 0.12);
    const out = v3(0, 0.12, -0.16); // in front of the strut
    const lo = top.clone().lerp(foot, 0.78).add(out);
    const hi = top.clone().add(out).add(v3(0, 0.25, 0.05));
    for (const s of [-0.27, 0.27]) b.add(m.strut, tube(lo.clone().setX(s), hi.clone().setX(s), 0.02, 6));
    for (let i = 0; i <= 9; i++) {
      const c = lo.clone().lerp(hi, i / 9);
      b.add(m.strut, tube(c.clone().setX(-0.27), c.clone().setX(0.27), 0.013, 5));
    }
    // porch: a platform at the hatch sill, with handrails
    const py = DS.y1 + 0.02;
    b.add(m.skinDark, box(1.05, 0.05, 0.85, v3(0, py, -DS.half - 0.42)));
    for (const s of [-0.5, 0.5]) {
      b.add(m.strut, tube(v3(s, py, -DS.half - 0.82), v3(s, py + 0.9, -DS.half - 0.55), 0.016, 6));
      b.add(m.strut, tube(v3(s, py + 0.9, -DS.half - 0.55), v3(s * 0.9, py + 0.95, -DS.half), 0.016, 6));
    }
  }

  // --- MESA (equipment bay to the left of the ladder), lowered open as on the surface
  {
    const a = Math.PI / 4; // front corner face left of the ladder, seen from in front
    const r = DS.half - DS.chamfer / 2 + 0.09;
    const c = v3(Math.sin(a) * r, DS.y0 + 0.65, -Math.cos(a) * r);
    const tray = new THREE.BoxGeometry(0.85, 0.06, 1.0);
    b.add(m.silver, at(tray, c.clone().add(v3(Math.sin(a) * 0.38, -0.25, -Math.cos(a) * 0.38)), new THREE.Euler(0.55, -a, 0, 'YXZ')));
  }

  // --- plume deflectors: angled plates on the descent stage's corners, under the RCS quads
  for (let q = 0; q < 4; q++) {
    const a = Math.PI / 4 + (q * Math.PI) / 2;
    const r = DS.half - 0.35;
    const g = new THREE.BoxGeometry(0.75, 0.02, 0.6);
    b.add(m.silver, at(g, v3(Math.sin(a) * r, DS.y1 + 0.3, -Math.cos(a) * r), new THREE.Euler(-0.75, -a, 0, 'YXZ')));
    b.add(m.strut, tube(v3(Math.sin(a) * (r - 0.25), DS.y1, -Math.cos(a) * (r - 0.25)), v3(Math.sin(a) * r, DS.y1 + 0.28, -Math.cos(a) * r), 0.02, 5));
  }

  if (ascent) buildAscent(b, m, DS.y1 + 0.06);

  b.build(root);
  // rest the four pads on the ground: the mean of the terrain under them
  let y = 0;
  for (let k = 0; k < 4; k++) {
    const a = (k * Math.PI) / 2 + heading;
    y += field.heightAt(p.x + Math.sin(a) * PAD.centre, p.z - Math.cos(a) * PAD.centre);
  }
  root.position.set(p.x, y / 4 - 0.04, p.z);
  root.rotation.y = -heading;
  return root;
}

/** The ascent stage on top of the descent stage's deck at height y0. */
function buildAscent(b: Batch, m: Mats, y0: number): void {
  // crew compartment: a faceted front (the cabin cylinder's flat front face)
  const front: [number, number][] = [
    [-0.95, 0], [0.95, 0], [1.2, 0.55], [1.2, 1.55], [0.8, 2.25], [-0.8, 2.25], [-1.2, 1.55], [-1.2, 0.55],
  ];
  const fshape = new THREE.Shape(front.map(([x, y]) => new THREE.Vector2(x, y)));
  const cabin = new THREE.ExtrudeGeometry(fshape, { depth: 1.15, bevelEnabled: false });
  cabin.translate(0, 0, -1.15); // extrude toward -Z: front face at z = -1.15 - 0.45
  b.add(m.skin, at(cabin, v3(0, y0 + 0.3, -0.45)));
  // black front face: around the windows and over the hatch
  const face = new THREE.ShapeGeometry(fshape);
  b.add(m.faceDark, at(face, v3(0, y0 + 0.3, -1.605), new THREE.Euler(0, Math.PI, 0)));
  // two triangular windows, canted toward each other
  for (const s of [-1, 1]) {
    // level top edge, upright inboard edge: the LM's slanted "eyes"
    const tri = new THREE.Shape([new THREE.Vector2(0, 0.5), new THREE.Vector2(0, 0), new THREE.Vector2(0.62, 0.5)]);
    const g = new THREE.ShapeGeometry(tri);
    if (s < 0) g.scale(-1, 1, 1);
    const frame = g.clone().scale(1.18, 1.18, 1).translate(s * -0.04, -0.04, 0.01);
    const rot = new THREE.Euler(0, s * -0.12, 0);
    b.add(m.skin, at(frame, v3(s * 0.12, y0 + 0.3 + 1.2, -1.62), rot));
    b.add(m.glass, at(g, v3(s * 0.12, y0 + 0.3 + 1.2, -1.635), rot));
  }
  // forward hatch above the porch
  b.add(m.skinDark, box(0.82, 0.82, 0.04, v3(0, y0 + 0.3 + 0.48, -1.62)));
  b.add(m.skin, box(0.66, 0.66, 0.03, v3(0, y0 + 0.3 + 0.48, -1.645)));
  // midsection and the aft equipment bay
  b.add(m.skin, box(2.6, 1.95, 1.45, v3(0, y0 + 1.25, 0.25)));
  b.add(m.black, box(2.62, 0.35, 1.47, v3(0, y0 + 2.05, 0.25)));
  b.add(m.skinDark, box(2.3, 1.3, 0.85, v3(0, y0 + 1.55, 1.38)));
  b.add(m.silver, box(2.0, 0.9, 0.04, v3(0, y0 + 1.55, 1.82))); // aft radiator panel
  // side tanks (oxidiser right, fuel left) bulging out of the midsection
  for (const s of [-1, 1]) {
    const tank = new THREE.SphereGeometry(0.62, 16, 10);
    tank.scale(0.55, 1, 1);
    b.add(m.silver, at(tank, v3(s * 1.32, y0 + 0.95, 0.35)));
  }
  // upper deck: docking tunnel with its drogue ring, overhead window
  b.add(m.black, box(1.9, 0.12, 2.1, v3(0, y0 + 2.6, -0.2)));
  b.add(m.skin, tube(v3(0, y0 + 2.6, 0.05), v3(0, y0 + 3.08, 0.05), 0.44, 20));
  b.add(m.skinDark, tube(v3(0, y0 + 3.08, 0.05), v3(0, y0 + 3.14, 0.05), 0.48, 20));
  b.add(m.glass, box(0.3, 0.02, 0.22, v3(-0.55, y0 + 2.68, -0.95)));
  // rendezvous radar dish on its mount, front top
  b.add(m.strut, tube(v3(0, y0 + 2.55, -1.2), v3(0, y0 + 2.95, -1.35), 0.06, 8));
  b.add(m.dish, at(dish(0.3, 0.1), v3(0, y0 + 3.0, -1.45), toward(v3(0, 0.45, -1))));
  // S-band steerable antenna on its boom, front right
  b.add(m.strut, tube(v3(1.0, y0 + 2.3, -1.0), v3(1.55, y0 + 2.75, -1.15), 0.035, 6));
  b.add(m.dish, at(dish(0.33, 0.1), v3(1.6, y0 + 2.8, -1.2), toward(v3(-0.3, 0.85, 0.2))));
  // VHF antennas, swept aft
  for (const s of [-1, 1]) b.add(m.strut, tube(v3(s * 0.9, y0 + 2.5, 1.0), v3(s * 1.4, y0 + 3.3, 1.5), 0.012, 4));
  // RCS quads at the four corners: a housing with four thruster nozzles
  for (const [qx, qz] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
    const c = v3(qx * 1.62, y0 + 1.45, qz * 1.05 - 0.2);
    b.add(m.strut, tube(c.clone().add(v3(-qx * 0.45, 0, 0)), c, 0.07, 8));
    b.add(m.skinDark, box(0.24, 0.26, 0.24, c));
    for (const dir of [v3(0, 1, 0), v3(0, -1, 0), v3(qx, 0, 0), v3(0, 0, qz)]) {
      const base = c.clone().add(dir.clone().multiplyScalar(0.12));
      b.add(m.nozzle, tube(base, base.clone().add(dir.clone().multiplyScalar(0.2)), 0.03, 8, 0.065));
    }
  }
}

// ---------------------------------------------------------------- the flag

/** The flag on its pole with the horizontal rod that held it out; it flies toward `fly`. */
function buildFlag(m: Mats, fly: number, lib: SurfaceLib | null, fit?: string[]): THREE.Object3D {
  const glb = item(lib, 'flag', fit);
  if (glb) {
    glb.rotation.y = Math.PI / 2 - fly;
    return glb;
  }
  const b = new Batch();
  const root = new THREE.Group();
  root.name = 'flag';
  const poleTop = 2.05;
  b.add(m.strut, tube(v3(0, -0.35, 0), v3(0, poleTop, 0), 0.014, 8));
  // crossbar along +X before rotation, the flag (1.52 × 0.91 m) hanging below it
  const w = 1.52;
  const h = 0.91;
  b.add(m.strut, tube(v3(0, poleTop - 0.03, 0), v3(w + 0.03, poleTop - 0.03, 0), 0.008, 6));
  const cloth = new THREE.PlaneGeometry(w, h, 24, 6);
  const pos = cloth.getAttribute('position') as THREE.BufferAttribute;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i) + w / 2;
    const y = pos.getY(i);
    // the crinkles the folded flag kept, deepest away from the crossbar
    const z = 0.035 * Math.sin(x * 9.5) * (0.4 + (h / 2 - y) / h) + 0.02 * Math.sin(x * 23 + y * 4);
    pos.setXYZ(i, x + 0.02, y + poleTop - 0.04 - h / 2, z);
  }
  cloth.computeVertexNormals();
  b.add(m.flag, cloth);
  b.build(root);
  // local +X → compass azimuth `fly`
  root.rotation.y = Math.PI / 2 - fly;
  return root;
}

// ---------------------------------------------------------------- the ALSEP

/**
 * The ALSEP central station (with its sunshield, thermal curtains and the
 * helical antenna aimed at the Earth), the RTG that powered it, and a few of
 * the experiments around it, each joined to the station by a flat cable. The
 * layout follows the plan's arrangement only roughly (positions approximate).
 */
function buildAlsep(
  m: Mats,
  field: Heightfield,
  p: { x: number; z: number },
  earth: { azimuthDeg: number; elevationDeg: number },
  layout: Pick<PropSpec, 'rtg' | 'experiments'> = {},
  lib: SurfaceLib | null = null,
  pickables: Pickable[] = [],
): THREE.Group {
  const root = new THREE.Group();
  root.name = 'alsep';
  const ground = (dx: number, dz: number) => field.heightAt(p.x + dx, p.z + dz);
  const place = (g: THREE.Object3D, dx: number, dz: number, kind?: string) => {
    g.position.set(p.x + dx, ground(dx, dz), p.z + dz);
    root.add(g);
    const size = kind ? PICK_SIZE[kind] : undefined;
    if (kind && size) pickables.push({ kind, center: v3(p.x + dx, g.position.y + size[0], p.z + dz), radius: size[1] });
  };

  const az = earth.azimuthDeg * DEG;
  const el = earth.elevationDeg * DEG;
  const earthDir = v3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
  const station = item(lib, 'station');
  if (station) {
    aim(station, 'aim_antenna', earthDir);
    place(station, 0, 0, 'station');
  } else {
    // central station: box on feet, sunshield on four posts, curtains, antenna mast
    const b = new Batch();
    b.add(m.goldSmooth, box(0.6, 0.32, 0.45, v3(0, 0.22, 0)));
    b.add(m.white, box(0.62, 0.02, 0.47, v3(0, 0.39, 0)));
    for (const [x, z] of [[-0.29, -0.21], [0.29, -0.21], [0.29, 0.21], [-0.29, 0.21]]) {
      b.add(m.strut, tube(v3(x, 0.39, z), v3(x, 0.78, z), 0.008, 4));
      b.add(m.strut, tube(v3(x, 0.0, z), v3(x, 0.06, z), 0.02, 4));
    }
    b.add(m.shield, box(0.72, 0.012, 0.58, v3(0, 0.79, 0)));
    for (const s of [-1, 1]) b.add(m.shield, box(0.6, 0.02, 0.3, v3(0, 0.12, s * 0.34), new THREE.Euler(s * 0.6, 0, 0)));
    // antenna aimed at the Earth: a helix on an aiming mechanism above the sunshield
    const az = earth.azimuthDeg * DEG;
    const el = earth.elevationDeg * DEG;
    const dir = v3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
    const mount = v3(0.15, 0.8, 0.1);
    b.add(m.strut, tube(v3(0.15, 0.39, 0.1), mount.clone().add(v3(0, 0.25, 0)), 0.018, 6));
    const base = mount.clone().add(v3(0, 0.25, 0));
    const pts: THREE.Vector3[] = [];
    for (let i = 0; i <= 120; i++) {
      const t = i / 120;
      const ang = t * Math.PI * 2 * 9;
      pts.push(v3(Math.cos(ang) * 0.045, t * 0.58, Math.sin(ang) * 0.045));
    }
    const helix = new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 240, 0.005, 4, false);
    b.add(m.strut, at(helix, base, toward(dir)));
    b.add(m.strut, at(new THREE.CylinderGeometry(0.012, 0.012, 0.6, 5), base.clone().add(dir.clone().multiplyScalar(0.3)), toward(dir)));
    b.add(m.white, at(new THREE.CylinderGeometry(0.09, 0.09, 0.02, 12), base, toward(dir)));
    const g = new THREE.Group();
    b.build(g);
    place(g, 0, 0, 'station');
  }

  // RTG: finned cylinder on its stand, 3 m east-south-east (toward the LM)
  // [name, dx, dz, cable from (dx, dz) or null = the station, broken]
  const parts: [string, number, number, [number, number] | null, boolean][] = [];
  const [rx, rz] = layout.rtg ? offsetXZ(layout.rtg.bearingDeg, layout.rtg.distanceM) : [2.8, 1.0];
  const rtg = item(lib, 'rtg');
  if (rtg) place(rtg, rx, rz, 'rtg');
  else {
    const b = new Batch();
    b.add(m.strut, tube(v3(0, 0, 0), v3(0, 0.12, 0), 0.06, 6));
    b.add(m.rtg, tube(v3(0, 0.12, 0), v3(0, 0.58, 0), 0.2, 16));
    for (let k = 0; k < 8; k++) {
      const a = (k / 8) * Math.PI * 2;
      b.add(m.rtg, box(0.2, 0.42, 0.012, v3(Math.cos(a) * 0.29, 0.35, Math.sin(a) * 0.29), new THREE.Euler(0, -a, 0)));
    }
    const g = new THREE.Group();
    b.build(g);
    place(g, rx, rz, 'rtg');
  }
  parts.push(['rtg', rx, rz, null, false]);

  // experiments: small boxes in their blankets with sunshades
  let cur: AlsepExperiment | null = null; // the listed experiment being built (cable options)
  const cabled = (name: string, dx: number, dz: number) => {
    const prev = parts[parts.length - 1];
    const from: [number, number] | null = cur?.from
      ? offsetXZ(cur.from.bearingDeg, cur.from.distanceM)
      : cur?.chain && prev
        ? [prev[1], prev[2]]
        : null;
    parts.push([name, dx, dz, from, cur?.cable === 'broken']);
  };
  const experiment = (w: number, h: number, d: number, shade: boolean, mat: THREE.Material, dx: number, dz: number, name: string) => {
    const glb = item(lib, name, cur?.fit);
    if (glb) {
      place(glb, dx, dz, name);
      cabled(name, dx, dz);
      return;
    }
    const b = new Batch();
    b.add(mat, box(w, h, d, v3(0, h / 2 + 0.03, 0)));
    if (shade) {
      b.add(m.shield, box(w * 1.2, 0.01, d * 1.2, v3(0, h + 0.18, 0)));
      for (const [x, z] of [[-w / 2, -d / 2], [w / 2, -d / 2], [w / 2, d / 2], [-w / 2, d / 2]]) {
        b.add(m.strut, tube(v3(x, h, z), v3(x, h + 0.18, z), 0.006, 4));
      }
    }
    const g = new THREE.Group();
    g.name = name;
    b.build(g);
    place(g, dx, dz, name);
    cabled(name, dx, dz);
  };
  const probe = (dx: number, dz: number) => {
    const glb = item(lib, 'probe');
    if (glb) {
      place(glb, dx, dz, 'probe');
      return;
    }
    const b = new Batch();
    b.add(m.white, tube(v3(0, -0.05, 0), v3(0, 0.08, 0), 0.03, 8));
    const g = new THREE.Group();
    b.build(g);
    place(g, dx, dz, 'probe');
  };
  if (!layout.experiments) {
    // Apollo 17's array
    experiment(0.35, 0.4, 0.35, true, m.white, -1.5, -7.5, 'lsg'); // lunar surface gravimeter
    experiment(0.35, 0.25, 0.3, true, m.goldSmooth, -8.5, 1.5, 'leam'); // ejecta and meteorites
    experiment(0.3, 0.3, 0.3, false, m.white, 1.5, -9.5, 'lace'); // atmospheric composition
    experiment(0.4, 0.18, 0.3, true, m.white, -4.0, 8.5, 'hfe'); // heat-flow electronics
    experiment(0.5, 0.3, 0.4, false, m.goldSmooth, 6.5, -5.5, 'lspe'); // seismic profiling electronics
    // heat-flow probe holes: two emplacement markers 10 m apart beside the HFE
    for (const [dx, dz] of [[-9.0, 9.5], [1.0, 9.5]]) probe(dx, dz);
  } else {
    for (const e of layout.experiments) {
      cur = e;
      const [dx, dz] = offsetXZ(e.bearingDeg, e.distanceM);
      switch (e.kind) {
        case 'lsg': experiment(0.35, 0.4, 0.35, true, m.white, dx, dz, e.kind); break;
        case 'leam': experiment(0.35, 0.25, 0.3, true, m.goldSmooth, dx, dz, e.kind); break;
        case 'lace': experiment(0.3, 0.3, 0.3, false, m.white, dx, dz, e.kind); break;
        case 'hfe': experiment(0.4, 0.18, 0.3, true, m.white, dx, dz, e.kind); break;
        case 'lspe': experiment(0.5, 0.3, 0.4, false, m.goldSmooth, dx, dz, e.kind); break;
        case 'probe': probe(dx, dz); break;
        default: {
          const away = Math.atan2(dx, -dz);
          const glb = item(lib, e.kind, e.fit);
          if (glb) {
            if (e.kind === 'lrrr') aim(glb, 'aim_array', earthDir);
            if (e.kind === 'mortar') aim(glb, 'aim_tubes', v3(Math.sin(away), 1, -Math.cos(away)));
            place(glb, dx, dz, e.kind);
            if (e.kind !== 'lrrr' && e.kind !== 'ccig') cabled(e.kind, dx, dz);
            break;
          }
          const g = new THREE.Group();
          g.name = e.kind;
          const b = new Batch();
          buildExperiment(b, m, e.kind, earth, away);
          b.build(g);
          place(g, dx, dz, e.kind);
          if (e.kind !== 'lrrr' && e.kind !== 'ccig') cabled(e.kind, dx, dz);
        }
      }
    }
  }

  // flat cables from the station to each part, lying on the ground
  {
    const b = new Batch();
    const y0 = ground(0, 0);
    for (const [, dx, dz, from, broken] of parts) {
      const pts: THREE.Vector3[] = [];
      const [fx, fz] = from ?? [0, 0];
      const len = Math.hypot(dx - fx, dz - fz);
      const n = Math.max(4, Math.ceil(len / 0.5));
      // a broken cable: torn off at the station, its free end ~1 m short of it, curled
      const i0 = broken ? Math.min(n - 2, Math.ceil(n * Math.min(0.5, 1.1 / len))) : 0;
      for (let i = i0; i <= n; i++) {
        const t = i / n;
        const curl = broken && i === i0 ? 0.25 : 0;
        const x = fx + (dx - fx) * t + Math.sin(t * 7 + dx) * 0.12 * Math.sin(Math.PI * t) + curl;
        const z = fz + (dz - fz) * t + Math.cos(t * 5 + dz) * 0.12 * Math.sin(Math.PI * t) - curl;
        pts.push(v3(x, ground(x, z) - y0 + 0.012, z));
      }
      b.add(m.cable, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), (n - i0) * 2, 0.006, 3, false));
    }
    const g = new THREE.Group();
    b.build(g);
    g.position.set(p.x, y0, p.z);
    root.add(g);
  }
  return lib ? mergeByMaterial(root, 'alsep') : root;
}

/** Ground offset (x east, z south) of a compass bearing and distance. */
function offsetXZ(bearingDeg: number, distanceM: number): [number, number] {
  const b = bearingDeg * DEG;
  return [Math.sin(b) * distanceM, -Math.cos(b) * distanceM];
}

/** The Apollo 15-style experiments, around their own origin on the ground, at true size (approximate shapes). */
function buildExperiment(
  b: Batch,
  m: Mats,
  kind: AlsepExperiment['kind'],
  earth: { azimuthDeg: number; elevationDeg: number },
  awayRad = 0,
): void {
  switch (kind) {
    case 'mortar': {
      // mortar package: a box on its pallet, the launch tubes tilted 45 deg away from the station
      b.add(m.strut, box(0.6, 0.04, 0.4, v3(0, 0.02, 0)));
      b.add(m.goldSmooth, box(0.4, 0.22, 0.3, v3(0, 0.15, 0)));
      const dir = v3(Math.sin(awayRad) * Math.SQRT1_2, Math.SQRT1_2, -Math.cos(awayRad) * Math.SQRT1_2);
      const side = v3(Math.cos(awayRad), 0, Math.sin(awayRad));
      for (const s of [-1.5, -0.5, 0.5, 1.5]) {
        const a = v3(0, 0.28, 0).add(side.clone().multiplyScalar(s * 0.07));
        b.add(m.white, tube(a, a.clone().add(dir.clone().multiplyScalar(0.35)), 0.03, 8));
      }
      break;
    }
    case 'geophone': {
      // a geophone pushed into the ground, with its marker flag on a staff
      b.add(m.goldSmooth, at(new THREE.CylinderGeometry(0.04, 0.04, 0.08, 8), v3(0, 0.03, 0)));
      b.add(m.strut, tube(v3(0.05, 0, 0), v3(0.05, 0.9, 0), 0.006, 4));
      b.add(m.white, box(0.002, 0.1, 0.16, v3(0.05, 0.84, 0.08)));
      break;
    }
    case 'pse': {
      // seismometer under its aluminised-mylar thermal shroud, spread flat on the ground
      b.add(m.shield, at(new THREE.CylinderGeometry(0.9, 0.95, 0.03, 24), v3(0, 0.015, 0)));
      b.add(m.shield, tube(v3(0, 0.03, 0), v3(0, 0.33, 0), 0.12, 12, 0.14));
      b.add(m.goldSmooth, at(new THREE.CylinderGeometry(0.06, 0.06, 0.06, 10), v3(0, 0.36, 0)));
      break;
    }
    case 'lsm': {
      // magnetometer: three sensor arms on a tripod, ~0.75 m up
      b.add(m.white, box(0.25, 0.22, 0.25, v3(0, 0.6, 0)));
      for (let k = 0; k < 3; k++) {
        const a = (k / 3) * Math.PI * 2 + 0.3;
        const end = v3(Math.cos(a) * 0.95, 0.78, Math.sin(a) * 0.95);
        b.add(m.strut, tube(v3(0, 0.7, 0), end, 0.015, 5));
        b.add(m.white, at(new THREE.CylinderGeometry(0.06, 0.06, 0.16, 10), end));
        const foot = v3(Math.cos(a + Math.PI / 3) * 0.45, 0, Math.sin(a + Math.PI / 3) * 0.45);
        b.add(m.strut, tube(v3(0, 0.5, 0), foot, 0.012, 4));
      }
      break;
    }
    case 'sws': {
      // solar wind spectrometer: a box on four legs, its sensor face tilted up
      for (const [x, z] of [[-0.16, -0.16], [0.16, -0.16], [0.16, 0.16], [-0.16, 0.16]]) {
        b.add(m.strut, tube(v3(x * 1.5, 0, z * 1.5), v3(x, 0.3, z), 0.012, 4));
      }
      b.add(m.shield, box(0.36, 0.3, 0.36, v3(0, 0.45, 0)));
      b.add(m.white, box(0.34, 0.02, 0.3, v3(0, 0.62, 0.02), new THREE.Euler(-0.35, 0, 0)));
      break;
    }
    case 'side': {
      // ion detector on its wire ground screen
      b.add(m.cable, at(new THREE.CylinderGeometry(0.65, 0.65, 0.01, 16), v3(0, 0.005, 0)));
      for (const [x, z] of [[-0.12, -0.1], [0.12, -0.1], [0.12, 0.1], [-0.12, 0.1]]) b.add(m.strut, tube(v3(x * 1.6, 0, z * 1.6), v3(x, 0.12, z), 0.01, 4));
      b.add(m.goldSmooth, box(0.28, 0.4, 0.22, v3(0, 0.32, 0), new THREE.Euler(0, 0, 0.15)));
      b.add(m.shield, box(0.26, 0.02, 0.2, v3(0.03, 0.53, 0), new THREE.Euler(0, 0, 0.15)));
      break;
    }
    case 'ccig': {
      b.add(m.goldSmooth, at(new THREE.CylinderGeometry(0.07, 0.07, 0.2, 10), v3(0, 0.12, 0), new THREE.Euler(Math.PI / 2, 0, 0)));
      b.add(m.strut, tube(v3(0, 0, 0), v3(0, 0.06, 0), 0.03, 6));
      break;
    }
    case 'lrrr': {
      // retroreflector: a base plate and the 300-reflector array tilted toward the Earth
      const az = earth.azimuthDeg * DEG;
      const el = earth.elevationDeg * DEG;
      const dir = v3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
      b.add(m.shield, box(1.1, 0.06, 0.7, v3(0, 0.05, 0)));
      b.add(m.rtg, at(new THREE.BoxGeometry(1.05, 0.06, 0.64), v3(0, 0.25, 0), toward(dir)));
      b.add(m.strut, tube(v3(-0.4, 0.06, 0.2), v3(-0.4, 0.25, 0.1), 0.015, 4));
      b.add(m.strut, tube(v3(0.4, 0.06, 0.2), v3(0.4, 0.25, 0.1), 0.015, 4));
      break;
    }
    default:
      break;
  }
}

/** Apollo 16's far-UV camera: a gold-wrapped barrel on a tripod aimed at `aim`, with its battery box and cable. */
function buildFuv(m: Mats, aimAt: { azimuthDeg: number; elevationDeg: number }, lib: SurfaceLib | null): THREE.Object3D {
  const az = aimAt.azimuthDeg * DEG;
  const el = aimAt.elevationDeg * DEG;
  const dir = v3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
  const glb = item(lib, 'fuv');
  if (glb) {
    aim(glb, 'aim_camera', dir);
    return glb;
  }
  const b = new Batch();
  const top = v3(0, 0.85, 0);
  for (let k = 0; k < 3; k++) {
    const a = (k / 3) * Math.PI * 2;
    b.add(m.strut, tube(v3(Math.cos(a) * 0.4, 0, Math.sin(a) * 0.4), top, 0.012, 4));
  }
  const c = top.clone().add(v3(0, 0.12, 0));
  b.add(m.goldSmooth, tube(c.clone().addScaledVector(dir, -0.25), c.clone().addScaledVector(dir, 0.3), 0.13, 14));
  b.add(m.nozzle, tube(c.clone().addScaledVector(dir, 0.3), c.clone().addScaledVector(dir, 0.36), 0.1, 14));
  b.add(m.white, box(0.3, 0.25, 0.25, v3(0.9, 0.125, 0.3)));
  const pts = [v3(0.8, 0.2, 0.3), v3(0.5, 0.25, 0.25), v3(0.2, 0.6, 0.1), v3(0, 0.85, 0)];
  b.add(m.cable, new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 12, 0.008, 3, false));
  const g = new THREE.Group();
  g.name = 'fuv';
  b.build(g);
  return g;
}

/** The cosmic ray detector: a panel in its frame propped on a strut, its face toward `heading`. */
function buildCrd(m: Mats, heading: number, lib: SurfaceLib | null): THREE.Object3D {
  const glb = item(lib, 'crd');
  if (glb) {
    glb.rotation.y = -heading;
    return glb;
  }
  const b = new Batch();
  b.add(m.shield, box(0.55, 0.32, 0.05, v3(0, 0.3, 0), new THREE.Euler(-0.35, 0, 0)));
  b.add(m.goldSmooth, box(0.45, 0.24, 0.01, v3(0, 0.31, -0.03), new THREE.Euler(-0.35, 0, 0)));
  b.add(m.strut, tube(v3(0, 0, 0.25), v3(0, 0.35, 0.05), 0.01, 4));
  const g = new THREE.Group();
  g.name = 'crd';
  b.build(g);
  g.rotation.y = -heading; // the panel's face (-Z) toward the heading
  return g;
}

// ---------------------------------------------------------------- the Blender surface-hardware library

/**
 * public/props/alsep.glb (Mobile: alsep_light.glb; built by tools/models/run_alsep.sh,
 * sources in work/models/alsep/SOURCES.md): one top-level node per item, named by kind
 * (station, rtg, pse, lsm, ..., flag, fuv, crd), origin on the ground, game axes. Aimed
 * parts are child pivots `aim_*` pointing +Y at rest; `opt_<name>` children are shown
 * only when listed in `fit`. The primitives above stand in when it fails to load.
 */
type SurfaceLib = Map<string, THREE.Object3D>;

async function loadSurfaceLib(light: boolean): Promise<SurfaceLib | null> {
  try {
    const { loadGlb } = await import('../rover/gltfModel');
    const root = await loadGlb(`/props/alsep${light ? '_light' : ''}.glb`);
    return new Map(root.children.map((c) => [c.name, c]));
  } catch (err) {
    console.warn('ALSEP model library failed to load, using primitives', err);
    return null;
  }
}

/** A copy of one library item (geometry and materials shared), its optional parts set by `fit`. */
function item(lib: SurfaceLib | null, kind: string, fit?: string[]): THREE.Object3D | null {
  const src = lib?.get(kind);
  if (!src) return null;
  const o = src.clone(true);
  const f = new Set(fit ?? []);
  o.traverse((c) => {
    // the option's node itself, not its meshes (`opt_<name>__<material>`)
    if (c.name.startsWith('opt_') && !c.name.includes('__')) c.visible = f.has(c.name.slice(4));
  });
  // Apollo 17's larger flag replaces the standard cloth
  if (kind === 'flag' && f.has('cloth_large')) {
    const cloth = o.getObjectByName('cloth');
    if (cloth) cloth.visible = false;
  }
  return o;
}

/** Turn an item's `aim_*` pivot (+Y at rest) toward `dir` (world axes; items are placed unrotated). */
function aim(o: THREE.Object3D, name: string, dir: THREE.Vector3): void {
  o.getObjectByName(name)?.quaternion.setFromUnitVectors(UP, dir.clone().normalize());
}

/** Bake a static group's visible meshes into one mesh per material (the ALSEP: ~40 library meshes and cables → ~10). */
function mergeByMaterial(root: THREE.Object3D, name: string): THREE.Group {
  root.updateMatrixWorld(true);
  const inv = root.matrixWorld.clone().invert();
  const byMat = new Map<THREE.Material, THREE.BufferGeometry[]>();
  const visible = (o: THREE.Object3D): boolean => {
    for (let c: THREE.Object3D | null = o; c && c !== root; c = c.parent) if (!c.visible) return false;
    return true;
  };
  root.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh || !visible(mesh) || Array.isArray(mesh.material)) return;
    let g = mesh.geometry.index ? mesh.geometry.toNonIndexed() : mesh.geometry.clone();
    for (const a of Object.keys(g.attributes)) if (a !== 'position' && a !== 'normal' && a !== 'uv') g.deleteAttribute(a);
    if (!g.getAttribute('normal')) g.computeVertexNormals();
    if (!g.getAttribute('uv')) g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(g.getAttribute('position').count * 2), 2));
    g.applyMatrix4(new THREE.Matrix4().multiplyMatrices(inv, mesh.matrixWorld));
    let list = byMat.get(mesh.material);
    if (!list) byMat.set(mesh.material, (list = []));
    list.push(g);
  });
  const out = new THREE.Group();
  out.name = name;
  out.position.copy(root.position);
  out.quaternion.copy(root.quaternion);
  for (const [mat, list] of byMat) {
    const merged = mergeGeometries(list, false);
    list.forEach((g) => g.dispose());
    if (!merged) continue;
    merged.computeBoundingSphere();
    out.add(new THREE.Mesh(merged, mat));
  }
  return out;
}
