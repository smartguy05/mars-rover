import * as THREE from 'three';
import { CSS3DRenderer, CSS3DObject } from 'three/examples/jsm/renderers/CSS3DRenderer.js';
import type { Heightfield } from '../terrain/heightfield';
import type { Waypoint } from './waypoints';
import type { PhotoProvider, PhotoResult, RawPhoto } from './photoProvider';
import { openLayer } from '../ui/backStack';
import { isTouchMode } from '../ui/touchControls';
import { isTouchPrimary } from '../platform';

// First-person panorama at a waypoint. Two modes:
//
// 1. Baked (preferred): tools/pano_*.py|mjs stitched the waypoint's real Navcam
//    tiles offline into one equirectangular image, filling everything the
//    photos don't cover (sky, the ground under the rover, gaps) with a
//    colour-matched render of the game world from the same spot. The result
//    is self-hosted under /missions/<id>/pano/, so it is an ordinary WebGL texture on
//    a sphere — the CORS restriction on NASA's image host doesn't apply.
//    Layout: u = compass azimuth / 360 (north at u = 0), v = (90 - el) / 180,
//    split into an east half (_e, azimuth 0-180) and a west half (_w).
//
// 2. Live fallback for waypoints without a bake:
// real NASA frames hung on a
// virtual sphere at their true pointing directions, as DOM <img> elements in
// CSS3DObjects. The WebGL terrain renders behind through the gaps between
// frames. NASA image binaries have no CORS headers (see photoOverlay.ts) —
// they must stay plain <img>, never canvas/WebGL textures, so this whole
// panorama is CSS3D-only.

const R_NAVCAM = 30;
const R_MCZ = 24; // smaller radius so MCZ frames occlude Navcam via preserve-3d depth
const EYE_HEIGHT = 2.1;
const NAVCAM_HFOV = 96;
const NAVCAM_VFOV = 73; // deg, full 5120x3840 sensor
const NAVCAM_SENSOR_W = 5120;
const NAVCAM_SENSOR_H = 3840;
const MAX_FRAMES = 80;
const FRAME_ELEM_W = 512; // CSS px
const DEFAULT_FOV = 70;
const FOV_MIN = 35;
const FOV_MAX = 90;
const LOOK_K = 0.18; // deg per px of drag, at fov=70
const UPGRADE_INTERVAL_MS = 300;
const MCZ_FOV_SANITY_DEG = 60;

const BAKED_RADIUS = 50;

export interface BakedPanoInfo {
  sol: number;
  frames: number;
  coverage: number; // fraction of the sphere covered by real photos
  lookAz: number;
  yaw: number | null; // rover heading at the stop, degrees clockwise from north
  lmst: string;
  /** Optional line naming the panorama (Apollo: whose pan, how many frames); shown after the stop. */
  title?: string;
}

/** Half of the view sphere (180 deg of azimuth starting at az0Deg), mapped to one square texture. */
function halfSphere(az0Deg: number): THREE.BufferGeometry {
  const COLS = 48;
  const ROWS = 48;
  const pos: number[] = [];
  const uv: number[] = [];
  const idx: number[] = [];
  for (let r = 0; r <= ROWS; r++) {
    const el = 90 - (r / ROWS) * 180;
    for (let c = 0; c <= COLS; c++) {
      const d = lookDir(az0Deg + (c / COLS) * 180, el);
      pos.push(d.x * BAKED_RADIUS, d.y * BAKED_RADIUS, d.z * BAKED_RADIUS);
      uv.push(c / COLS, 1 - r / ROWS);
    }
  }
  for (let r = 0; r < ROWS; r++) {
    for (let c = 0; c < COLS; c++) {
      const i = r * (COLS + 1) + c;
      idx.push(i, i + 1, i + COLS + 1, i + 1, i + COLS + 2, i + COLS + 1);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
  geo.setIndex(idx);
  return geo;
}

const CSS = `
#pano-layer {
  position: fixed; inset: 0; overflow: hidden; z-index: 5; pointer-events: none;
  opacity: 0; transition: opacity 0.3s;
}
#pano-input {
  position: fixed; inset: 0; z-index: 14; cursor: grab; touch-action: none;
}
#pano-close {
  display: none; position: fixed; z-index: 21; top: max(8px, env(safe-area-inset-top)); right: max(8px, env(safe-area-inset-right));
  min-width: 44px; min-height: 44px; border-radius: 12px; border: 1px solid #ffc98a66; background: rgba(20,14,9,.78);
  color: #ffc98a; font: 26px/1 system-ui, sans-serif; cursor: pointer; touch-action: manipulation;
}
html.touch #pano-close { display: block; }
html.pano-open.touch #minimap { display: none; }
html.touch #pano-caption {
  white-space: normal; text-align: center; max-width: calc(100vw - 32px); box-sizing: border-box;
  bottom: max(10px, env(safe-area-inset-bottom)); font-size: 12px; padding: 6px 14px;
}
#pano-caption {
  position: fixed; bottom: 24px; left: 50%; transform: translateX(-50%);
  z-index: 20; background: rgba(20, 14, 9, 0.72); color: #e8d5c0;
  font: 13px system-ui, sans-serif; padding: 7px 16px; border-radius: 14px;
  pointer-events: none; white-space: nowrap;
}
`;

export interface PanoFrameInfo {
  imageid: string;
  instrument: string;
  azDeg: number;
  elDeg: number;
  hFovDeg: number;
  vFovDeg: number;
  radius: number;
  src: string;
}

interface LiveFrame {
  obj: CSS3DObject;
  img: HTMLImageElement;
  info: PanoFrameInfo;
  photo: RawPhoto;
  dirWorld: THREE.Vector3; // unit vector, eye -> frame center
  upgraded: boolean;
}

/** World-space unit look direction for a compass azimuth / elevation pair. */
function lookDir(azDeg: number, elDeg: number): THREE.Vector3 {
  const az = THREE.MathUtils.degToRad(azDeg);
  const el = THREE.MathUtils.degToRad(elDeg);
  return new THREE.Vector3(Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el));
}

/** Shortest angular distance between two compass angles, in [0, 180]. */
function angularDiffDeg(a: number, b: number): number {
  return Math.abs((((a - b) % 360) + 540) % 360 - 180);
}

function subframeArea(p: RawPhoto): number {
  const s = p.pointing?.subframe;
  if (s) return s.w * s.h;
  const d = p.pointing?.dimension;
  const sf = p.pointing?.scaleFactor ?? 1;
  return d ? d.w * sf * d.h * sf : 0;
}

export class Panorama {
  private readonly field: Heightfield;
  private readonly provider: PhotoProvider;
  private readonly panoImageUrl: (rmc: string, half: 'e' | 'w') => string;
  private readonly captionPrefix: (wp: Waypoint) => string;
  private readonly bakedNote: string;
  readonly camera: THREE.PerspectiveCamera;

  // Lazily created on first open(), then cached across opens/closes.
  private css3d: CSS3DRenderer | null = null;
  private cssScene: THREE.Scene | null = null;
  private group: THREE.Group | null = null;

  // Recreated each open(), torn down each close().
  private shield: HTMLElement | null = null;
  private shieldCleanup: (() => void) | null = null;
  private releaseLayer: (() => void) | null = null;
  private caption: HTMLElement | null = null;

  private liveFrames: LiveFrame[] = [];
  private readonly eye = new THREE.Vector3();
  private az = 0;
  private el = 0;
  private dragging = false;
  private lastUpgradeCheck = 0;
  private openSeq = 0;
  private onCloseCb: (() => void) | null = null;
  private _isOpen = false;

  // Baked mode
  private bakedIndex: Record<string, BakedPanoInfo> = {};
  private bakedScene: THREE.Scene | null = null;
  private bakedMeshes: THREE.Mesh<THREE.BufferGeometry, THREE.MeshBasicMaterial>[] = [];
  private _baked = false;

  /** True while a baked (stitched + gap-filled) panorama is showing. */
  get baked(): boolean {
    return this._isOpen && this._baked;
  }

  hasBaked(rmc: string): boolean {
    return rmc in this.bakedIndex;
  }

  get isOpen(): boolean {
    return this._isOpen;
  }

  /**
   * `panoIndexUrl` is the mission's panos.json; `panoImageUrl` gives the URL of
   * one baked half ('e' or 'w') of a stop's panorama; `captionPrefix` names the
   * stop in the caption (default "Sol <sol>") and `bakedNote` says what a
   * baked panorama is made of.
   */
  constructor(
    field: Heightfield,
    provider: PhotoProvider,
    panoIndexUrl: string,
    panoImageUrl: (rmc: string, half: 'e' | 'w') => string,
    captionPrefix: (wp: Waypoint) => string = (wp) => `Sol ${wp.sol}`,
    bakedNote = 'real Navcam photos · sky and gaps reconstructed',
  ) {
    this.bakedNote = bakedNote;
    this.field = field;
    this.provider = provider;
    this.panoImageUrl = panoImageUrl;
    this.captionPrefix = captionPrefix;
    this.camera = new THREE.PerspectiveCamera(DEFAULT_FOV, window.innerWidth / window.innerHeight, 0.1, 12000);

    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    fetch(panoIndexUrl)
      .then((r) => (r.ok ? r.json() : {}))
      .then((j) => (this.bakedIndex = j))
      .catch(() => {});

    addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if (this._isOpen) this.close();
    });
  }

  async open(wp: Waypoint, onClose: () => void): Promise<boolean> {
    if (this._isOpen) return true;
    const seq = ++this.openSeq;
    const info = this.bakedIndex[wp.rmc];
    if (info && (await this.openBaked(wp, info, seq, onClose))) return true;
    if (seq !== this.openSeq) return false;
    this.ensureCss3d();

    let result: PhotoResult;
    try {
      result = await this.provider.photosFor(wp);
    } catch {
      return false;
    }
    if (seq !== this.openSeq) return false; // closed (or reopened) while awaiting the fetch

    const candidates = this.usableFrames(result);
    if (candidates.length === 0) return false;

    const frames: LiveFrame[] = [];
    for (const p of candidates) {
      const built = this.buildFrame(p);
      if (!built) continue;
      frames.push({
        obj: built.obj,
        img: built.obj.element as HTMLImageElement,
        info: built.info,
        photo: p,
        dirWorld: lookDir(built.info.azDeg, built.info.elDeg),
        upgraded: false,
      });
    }
    if (frames.length === 0) return false;

    for (const f of frames) this.group!.add(f.obj);
    this.liveFrames = frames;

    this.eye.set(wp.x, this.field.heightAt(wp.x, wp.z) + EYE_HEIGHT, wp.z);
    this.group!.position.copy(this.eye);
    this.camera.position.copy(this.eye);
    this.camera.fov = DEFAULT_FOV;
    this.camera.aspect = window.innerWidth / window.innerHeight;
    this.camera.updateProjectionMatrix();

    const initial = this.initialLook(frames);
    this.az = initial.azDeg;
    this.el = initial.elDeg;

    this.createShield();
    this.createCaption(wp);

    const layer = this.css3d!.domElement;
    layer.style.display = '';
    requestAnimationFrame(() => {
      layer.style.opacity = '1';
    });

    this.lastUpgradeCheck = 0;
    this.onCloseCb = onClose;
    this._isOpen = true;
    return true;
  }

  private async openBaked(wp: Waypoint, info: BakedPanoInfo, seq: number, onClose: () => void): Promise<boolean> {
    const loader = new THREE.TextureLoader();
    let textures: THREE.Texture[];
    try {
      textures = await Promise.all(
        (['e', 'w'] as const).map((half) => loader.loadAsync(this.panoImageUrl(wp.rmc, half))),
      );
    } catch {
      return false;
    }
    if (seq !== this.openSeq) {
      textures.forEach((t) => t.dispose());
      return false;
    }
    if (!this.bakedScene) {
      this.bakedScene = new THREE.Scene();
      for (const az0 of [0, 180]) {
        const mesh = new THREE.Mesh(
          halfSphere(az0),
          new THREE.MeshBasicMaterial({ side: THREE.DoubleSide, depthTest: false, depthWrite: false, fog: false, toneMapped: false }),
        );
        mesh.frustumCulled = false;
        this.bakedScene.add(mesh);
        this.bakedMeshes.push(mesh);
      }
    }
    textures.forEach((t, i) => {
      t.colorSpace = THREE.SRGBColorSpace;
      t.anisotropy = 8;
      if (isTouchPrimary()) {
        // the image is magnified on a phone, so mipmaps would only cost memory (~25 MB)
        t.generateMipmaps = false;
        t.minFilter = THREE.LinearFilter;
      }
      t.wrapS = t.wrapT = THREE.ClampToEdgeWrapping;
      this.bakedMeshes[i].material.map = t;
      this.bakedMeshes[i].material.needsUpdate = true;
    });

    this.eye.set(wp.x, this.field.heightAt(wp.x, wp.z) + EYE_HEIGHT, wp.z);
    for (const m of this.bakedMeshes) m.position.copy(this.eye);
    this.camera.position.copy(this.eye);
    this.camera.fov = DEFAULT_FOV;
    this.camera.aspect = window.innerWidth / window.innerHeight;
    this.camera.updateProjectionMatrix();
    // open looking the way the rover was facing, slightly down at the terrain
    this.az = info.yaw ?? info.lookAz;
    this.el = -8;

    this.createShield();
    this.createCaption(wp, info);
    this.onCloseCb = onClose;
    this._baked = true;
    this._isOpen = true;
    return true;
  }

  /** Draw the baked panorama straight to the canvas (it is already display-referred). */
  renderBaked(renderer: THREE.WebGLRenderer): void {
    if (!this.baked || !this.bakedScene) return;
    renderer.info.reset();
    renderer.setRenderTarget(null);
    renderer.render(this.bakedScene, this.camera);
  }

  close(fromBack = false): void {
    this.openSeq++; // invalidate any open() still awaiting its fetch
    if (!this._isOpen) return;
    this._isOpen = false;
    const release = this.releaseLayer;
    this.releaseLayer = null;
    if (!fromBack) release?.();
    if (this._baked) {
      this._baked = false;
      for (const m of this.bakedMeshes) {
        m.material.map?.dispose();
        m.material.map = null;
      }
    }

    if (this.css3d) {
      const layer = this.css3d.domElement;
      layer.style.opacity = '0';
      setTimeout(() => {
        if (!this._isOpen) layer.style.display = 'none';
      }, 300);
    }
    if (this.group) {
      while (this.group.children.length > 0) this.group.remove(this.group.children[0]);
    }
    this.liveFrames = [];

    this.shieldCleanup?.();
    this.shieldCleanup = null;
    this.shield?.remove();
    this.shield = null;
    this.caption?.remove();
    this.caption = null;

    const cb = this.onCloseCb;
    this.onCloseCb = null;
    cb?.();
  }

  /** Aim the camera; call before the scene is rendered with `camera`. */
  update(): void {
    if (!this._isOpen) return;
    const forward = lookDir(this.az, this.el);
    this.camera.lookAt(this.eye.x + forward.x, this.eye.y + forward.y, this.eye.z + forward.z);
  }

  /** Draw the photo frames over the already-rendered scene. */
  renderOverlay(): void {
    if (!this._isOpen || !this.css3d || !this.cssScene) return;
    const forward = lookDir(this.az, this.el);
    this.css3d.render(this.cssScene, this.camera);

    const now = performance.now();
    if (now - this.lastUpgradeCheck >= UPGRADE_INTERVAL_MS) {
      this.lastUpgradeCheck = now;
      this.maybeUpgradeFrames(forward);
    }
  }

  resize(): void {
    this.camera.aspect = window.innerWidth / window.innerHeight;
    this.camera.updateProjectionMatrix();
    this.css3d?.setSize(window.innerWidth, window.innerHeight);
  }

  frames(): PanoFrameInfo[] {
    return this.liveFrames.filter((f) => f.obj.visible).map((f) => f.info);
  }

  look(): { azDeg: number; elDeg: number } {
    return { azDeg: this.az, elDeg: this.el };
  }

  setLook(azDeg: number, elDeg: number): void {
    this.az = azDeg;
    this.el = THREE.MathUtils.clamp(elDeg, -85, 85);
  }

  // ---- lazy DOM/CSS3D setup (cached across opens) ----

  private ensureCss3d(): void {
    if (this.css3d) return;
    const renderer = new CSS3DRenderer();
    renderer.domElement.id = 'pano-layer';
    renderer.setSize(window.innerWidth, window.innerHeight);
    document.body.appendChild(renderer.domElement);
    this.css3d = renderer;

    this.cssScene = new THREE.Scene();
    this.group = new THREE.Group();
    this.cssScene.add(this.group);
  }

  private createShield(): void {
    const shield = document.createElement('div');
    shield.id = 'pano-input';
    document.body.appendChild(shield);
    this.shield = shield;

    // pointer events: one finger or the mouse looks, two fingers pinch the field of view
    const pts = new Map<number, { x: number; y: number }>();
    let span = 0;
    const spanOf = () => {
      const [a, b] = [...pts.values()];
      return Math.hypot(a.x - b.x, a.y - b.y);
    };
    const onDown = (e: PointerEvent) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
      shield.setPointerCapture(e.pointerId);
      this.dragging = true;
      shield.style.cursor = 'grabbing';
      if (pts.size === 2) span = spanOf();
    };
    const onMove = (e: PointerEvent) => {
      const p = pts.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x;
      const dy = e.clientY - p.y;
      p.x = e.clientX;
      p.y = e.clientY;
      if (pts.size === 1) {
        this.az += dx * LOOK_K * (this.camera.fov / 70);
        this.el = THREE.MathUtils.clamp(this.el - dy * LOOK_K, -85, 85);
      } else if (pts.size === 2) {
        const now = spanOf();
        if (span > 0 && now > 0) {
          this.camera.fov = THREE.MathUtils.clamp(this.camera.fov * (span / now), FOV_MIN, FOV_MAX);
          this.camera.updateProjectionMatrix();
        }
        span = now;
      }
    };
    const onUp = (e: PointerEvent) => {
      if (!pts.delete(e.pointerId)) return;
      if (pts.size === 2) span = spanOf();
      if (pts.size === 0) {
        this.dragging = false;
        shield.style.cursor = 'grab';
      }
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      this.camera.fov = THREE.MathUtils.clamp(this.camera.fov + e.deltaY * 0.02, FOV_MIN, FOV_MAX);
      this.camera.updateProjectionMatrix();
    };

    shield.addEventListener('pointerdown', onDown);
    shield.addEventListener('pointermove', onMove);
    shield.addEventListener('pointerup', onUp);
    shield.addEventListener('pointercancel', onUp);
    shield.addEventListener('lostpointercapture', onUp);
    shield.addEventListener('wheel', onWheel, { passive: false });

    // the way out on a touch screen (Esc on a keyboard; the Back button too)
    const close = document.createElement('button');
    close.id = 'pano-close';
    close.type = 'button';
    close.setAttribute('aria-label', 'Close panorama');
    close.textContent = '\u00d7';
    close.addEventListener('click', () => this.close());
    document.body.appendChild(close);
    document.documentElement.classList.add('pano-open');
    this.releaseLayer = openLayer(() => this.close(true));

    this.shieldCleanup = () => {
      close.remove();
      document.documentElement.classList.remove('pano-open');
      shield.removeEventListener('pointerdown', onDown);
      shield.removeEventListener('pointermove', onMove);
      shield.removeEventListener('pointerup', onUp);
      shield.removeEventListener('pointercancel', onUp);
      shield.removeEventListener('lostpointercapture', onUp);
      shield.removeEventListener('wheel', onWheel);
    };
  }

  private createCaption(wp: Waypoint, baked?: BakedPanoInfo): void {
    const caption = document.createElement('div');
    caption.id = 'pano-caption';
    const how = isTouchMode() ? 'drag to look · pinch to zoom · × to exit' : 'drag to look · scroll to zoom · Esc to exit';
    caption.textContent = baked
      ? `${this.captionPrefix(wp)}${baked.lmst ? ` · ${baked.lmst} local time` : ''}${baked.title ? ` · ${baked.title}` : ''} — ${this.bakedNote} · ${how}`
      : `${this.captionPrefix(wp)} — ${how}`;
    document.body.appendChild(caption);
    this.caption = caption;
  }

  private initialLook(frames: LiveFrame[]): { azDeg: number; elDeg: number } {
    let sinSum = 0;
    let cosSum = 0;
    for (const f of frames) {
      const r = THREE.MathUtils.degToRad(f.info.azDeg);
      sinSum += Math.sin(r);
      cosSum += Math.cos(r);
    }
    const meanAz = (THREE.MathUtils.radToDeg(Math.atan2(sinSum, cosSum)) + 360) % 360;

    let nearest = frames[0];
    let bestDiff = angularDiffDeg(nearest.info.azDeg, meanAz);
    for (const f of frames) {
      const d = angularDiffDeg(f.info.azDeg, meanAz);
      if (d < bestDiff) {
        bestDiff = d;
        nearest = f;
      }
    }
    return { azDeg: nearest.info.azDeg, elDeg: nearest.info.elDeg };
  }

  private maybeUpgradeFrames(forward: THREE.Vector3): void {
    const thresholdDeg = 0.7 * (this.camera.fov / 2);
    for (const f of this.liveFrames) {
      if (f.upgraded || !f.obj.visible || !f.photo.large) continue;
      const cos = THREE.MathUtils.clamp(f.dirWorld.dot(forward), -1, 1);
      const angDeg = THREE.MathUtils.radToDeg(Math.acos(cos));
      if (angDeg < thresholdDeg) {
        f.img.src = f.photo.large;
        f.upgraded = true;
      }
    }
  }

  // ---- frame selection ----

  private usableFrames(result: PhotoResult): RawPhoto[] {
    // Sol-fallback photos (no site/drive join) were shot elsewhere in the
    // drive — their pointing would hang frames in the wrong place.
    if (!result.joined) return [];

    let pool = result.photos.filter(
      (p) => p.instrument.startsWith('NAVCAM_') || p.instrument.startsWith('MCZ_'),
    );

    pool = pool.filter((p) => {
      if (!p.instrument.endsWith('_RIGHT')) return true;
      const family = p.instrument.slice(0, -'_RIGHT'.length);
      return !pool.some((q) => q.instrument === `${family}_LEFT`);
    });

    pool = pool.filter((p) => {
      if (!p.pointing) return false;
      const hasCahv = !!(p.pointing.A && p.pointing.H && p.pointing.V);
      if (p.instrument.startsWith('MCZ_')) return hasCahv;
      return hasCahv || !!p.pointing.cameraVector;
    });

    pool = pool.filter((p) => p.medium || p.small);

    const kept: RawPhoto[] = [];
    for (const p of pool) {
      const dupIdx = kept.findIndex(
        (k) =>
          k.instrument === p.instrument &&
          angularDiffDeg(k.pointing!.mastAz, p.pointing!.mastAz) < 0.5 &&
          Math.abs(k.pointing!.mastEl - p.pointing!.mastEl) < 0.5,
      );
      if (dupIdx === -1) kept.push(p);
      else if (subframeArea(p) > subframeArea(kept[dupIdx])) kept[dupIdx] = p;
    }

    const mcz = kept
      .filter((p) => p.instrument.startsWith('MCZ_'))
      .sort((a, b) => a.dateTakenUtc.localeCompare(b.dateTakenUtc));
    const navcam = kept
      .filter((p) => p.instrument.startsWith('NAVCAM_'))
      .sort((a, b) => a.dateTakenUtc.localeCompare(b.dateTakenUtc));
    return [...mcz, ...navcam].slice(0, MAX_FRAMES);
  }

  private buildFrame(p: RawPhoto): { obj: CSS3DObject; info: PanoFrameInfo } | null {
    const ptr = p.pointing;
    if (!ptr) return null;
    const isMcz = p.instrument.startsWith('MCZ_');

    let w: number;
    let h: number;
    if (ptr.subframe) {
      w = ptr.subframe.w;
      h = ptr.subframe.h;
    } else if (ptr.dimension) {
      w = ptr.dimension.w * ptr.scaleFactor;
      h = ptr.dimension.h * ptr.scaleFactor;
    } else {
      return null;
    }
    if (!w || !h) return null;

    let hFovDeg: number;
    let vFovDeg: number;
    if (isMcz) {
      if (!ptr.A || !ptr.H || !ptr.V) return null;
      const A = new THREE.Vector3(...ptr.A).normalize();
      const H = new THREE.Vector3(...ptr.H);
      const V = new THREE.Vector3(...ptr.V);
      const hs = H.clone().sub(A.clone().multiplyScalar(H.dot(A))).length();
      const vs = V.clone().sub(A.clone().multiplyScalar(V.dot(A))).length();
      if (hs === 0 || vs === 0) return null;
      hFovDeg = THREE.MathUtils.radToDeg(2 * Math.atan(w / 2 / hs));
      vFovDeg = THREE.MathUtils.radToDeg(2 * Math.atan(h / 2 / vs));
      if (hFovDeg > MCZ_FOV_SANITY_DEG) return null;
    } else {
      // Navcam is CAHVORE/fisheye — the CAHV FOV math above gives a wrong
      // ~148 deg for it, so its FOV is derived from the sensor crop instead.
      hFovDeg = NAVCAM_HFOV * (w / NAVCAM_SENSOR_W);
      vFovDeg = NAVCAM_VFOV * (h / NAVCAM_SENSOR_H);
    }

    // Orientation basis in the site frame (X north, Y east, Z down).
    let dirS: THREE.Vector3;
    let rightS: THREE.Vector3;
    let downS: THREE.Vector3;
    if (ptr.A && ptr.H && ptr.V) {
      const A = new THREE.Vector3(...ptr.A).normalize();
      const H = new THREE.Vector3(...ptr.H);
      const V = new THREE.Vector3(...ptr.V);
      dirS = A;
      rightS = H.clone().sub(A.clone().multiplyScalar(H.dot(A)));
      if (rightS.lengthSq() < 1e-12) return null;
      rightS.normalize();
      downS = V.clone().sub(A.clone().multiplyScalar(V.dot(A)));
      if (downS.lengthSq() < 1e-12) return null;
      downS.normalize();
    } else if (ptr.cameraVector) {
      dirS = new THREE.Vector3(...ptr.cameraVector).normalize();
      rightS = new THREE.Vector3(0, 0, 1).cross(dirS); // site Z = down
      if (rightS.lengthSq() < 1e-8) return null; // looking straight up/down: no roll info
      rightS.normalize();
      downS = dirS.clone().cross(rightS).normalize();
    } else {
      return null;
    }

    // Site (X north, Y east, Z down) -> world (X east, Y up, Z south).
    const toWorld = (v: THREE.Vector3) => new THREE.Vector3(v.y, -v.z, -v.x);
    const dirW = toWorld(dirS);
    const rightW = toWorld(rightS);
    const upW = toWorld(downS).negate();
    const backW = new THREE.Vector3().crossVectors(rightW, upW);

    const src = p.medium || p.small;
    if (!src) return null;

    const R = isMcz ? R_MCZ : R_NAVCAM;
    const elemH = Math.round((FRAME_ELEM_W * h) / w);

    const img = document.createElement('img');
    img.decoding = 'async';
    img.draggable = false;
    img.style.display = 'block';
    img.style.width = `${FRAME_ELEM_W}px`;
    img.style.height = `${elemH}px`;
    img.src = src;
    const obj = new CSS3DObject(img);
    img.onerror = () => {
      obj.visible = false;
    };

    obj.position.copy(dirW).multiplyScalar(R);
    obj.setRotationFromMatrix(new THREE.Matrix4().makeBasis(rightW, upW, backW));
    obj.scale.set(
      (2 * R * Math.tan(THREE.MathUtils.degToRad(hFovDeg) / 2)) / FRAME_ELEM_W,
      (2 * R * Math.tan(THREE.MathUtils.degToRad(vFovDeg) / 2)) / elemH,
      1,
    );

    const azDeg = ((THREE.MathUtils.radToDeg(Math.atan2(dirW.x, -dirW.z)) % 360) + 360) % 360;
    const elDeg = THREE.MathUtils.radToDeg(Math.asin(THREE.MathUtils.clamp(dirW.y, -1, 1)));

    return {
      obj,
      info: { imageid: p.imageid, instrument: p.instrument, azDeg, elDeg, hFovDeg, vFovDeg, radius: R, src },
    };
  }
}
