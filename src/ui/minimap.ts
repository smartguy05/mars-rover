import type { TerrainMeta } from '../world/coords';
import { lonLatToWorld } from '../world/coords';
import type { GameState } from '../game';
import type { Waypoint } from '../waypoints/waypoints';
import { isTouchMode } from './touchControls';
import { openLayer } from './backStack';

// Canvas minimap (top-right): shaded elevation underlay, Perseverance's real
// traverse polyline, waypoint dots, objective ring, rover arrow, autopilot route.
// Clicking a waypoint dot starts the autopilot; clicking anywhere else teleports.
// The static layers render once to an offscreen canvas.
// Touch mode: the map is small (about 130 px) and a tap opens a large one, as big
// as the screen allows, redrawn at its own resolution. There a tap within
// TOUCH_HIT_PX of a stop drives there (several stops that close: a list to choose
// from); a tap elsewhere asks "Teleport here?".

const SIZE = 230;
const DOT_HIT_PX = 5; // a click this close to a waypoint dot picks it
const TOUCH_SMALL_PX = 130; // the small map's width (and the longest side of a tall one, 1.15x)
const TOUCH_HIT_PX = 22; // CSS px: a tap this close to a stop picks it in the large map
const MAX_CHOICES = 8; // stops listed when several are under one tap, nearest first
const MAX_BASE_PX = 4096;

interface View {
  canvas: HTMLCanvasElement;
  base: HTMLCanvasElement;
  /** world metres to canvas px */
  sx: number;
  sy: number;
  /** marker size: 1 is the desktop map's */
  u: number;
  /** newest base render; an older one finishing late is dropped */
  token: number;
}

const CSS = `
html.touch #minimap { top: max(8px, env(safe-area-inset-top)) !important; right: max(8px, env(safe-area-inset-right)) !important; }
#mm-large { position: fixed; inset: 0; z-index: 35; display: flex; align-items: center; justify-content: center;
  box-sizing: border-box; padding: max(10px, env(safe-area-inset-top)) max(10px, env(safe-area-inset-right))
  max(10px, env(safe-area-inset-bottom)) max(10px, env(safe-area-inset-left)); background: rgba(8,5,3,.9);
  touch-action: manipulation; }
#mm-large .box { position: relative; }
#mm-large canvas { display: block; border-radius: 10px; border: 1px solid #ffc98a55; background: #241609; }
#mm-large button { position: absolute; min-width: 44px; min-height: 44px; box-sizing: border-box; padding: 8px 14px;
  border-radius: 12px; background: rgba(20,14,10,.9); color: #ffc98a; border: 1px solid #ffc98a99;
  font: 600 14px system-ui, sans-serif; touch-action: manipulation; cursor: pointer; }
#mm-large .close { top: 8px; right: 8px; font-size: 20px; line-height: 1; padding: 0; width: 44px; }
#mm-large .tp { display: none; white-space: nowrap; background: #ffc98a; color: #20140c; }
#mm-large .choices { position: absolute; left: 50%; top: 50%; transform: translate(-50%, -50%); display: none; flex-direction: column;
  gap: 6px; padding: 10px; width: max-content; max-width: 80vw; max-height: calc(100dvh - 40px); overflow-y: auto; box-sizing: border-box;
  background: rgba(20,14,10,.97); border: 1px solid #ffc98a99; border-radius: 14px; }
#mm-large .choices button { position: static; flex: none; text-align: left; }
#mm-large .hint { position: absolute; left: 0; right: 0; bottom: 6px; text-align: center; pointer-events: none;
  font: 12px system-ui, sans-serif; color: #e8d5c0; text-shadow: 0 0 4px #000, 0 0 4px #000; }
`;

interface Assets {
  img: HTMLImageElement;
  traverse: { features: { geometry: { type: string; coordinates: any } }[] } | null;
}

export class Minimap {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly small: View;
  private readonly meta: TerrainMeta;
  private readonly waypoints: Waypoint[];
  /** which stops have a panorama (set by main.ts once it knows); null = don't mark */
  panoStops: ((rmc: string) => boolean) | null = null;
  /** a stop's display name, for the list of stops under one tap (set by main.ts) */
  stopName: (w: Waypoint) => string = (w) => w.rmc;
  private clickFx: { x: number; z: number; t: number } | null = null;

  private readonly urls: { heightMini: string; traverse: string };
  /** the body's tint for the elevation underlay (SurfaceProfile.view.minimapFilter) */
  private readonly underlayFilter: string;
  private assets: Promise<Assets> | null = null;
  private smallTouch = false;
  private readonly onPick: (rmc: string) => void;
  private readonly onTeleport: (x: number, z: number) => void;

  // the large view (touch mode)
  private large: {
    view: View;
    wrap: HTMLElement;
    box: HTMLElement;
    cssW: number;
    tp: HTMLButtonElement;
    choices: HTMLElement;
    pending: { x: number; z: number } | null;
    release: () => void;
  } | null = null;

  constructor(
    meta: TerrainMeta,
    waypoints: Waypoint[],
    urls: { heightMini: string; traverse: string },
    onTeleport: (x: number, z: number) => void,
    onPickWaypoint: (rmc: string) => void,
    underlayFilter: string,
  ) {
    this.meta = meta;
    this.underlayFilter = underlayFilter;
    this.urls = urls;
    this.waypoints = waypoints;
    this.onPick = onPickWaypoint;
    this.onTeleport = onTeleport;
    const style = document.createElement('style');
    style.textContent = CSS;
    document.head.appendChild(style);

    const h = Math.round(SIZE * (meta.height_m / meta.width_m));
    this.canvas = document.createElement('canvas');
    this.canvas.id = 'minimap';
    this.canvas.width = SIZE;
    this.canvas.height = h;
    this.canvas.style.cssText =
      `position:fixed;top:14px;right:14px;z-index:15;width:${SIZE}px;height:${h}px;` +
      'border-radius:10px;border:1px solid #ffc98a33;background:#241609;opacity:.92;cursor:pointer;';
    document.body.appendChild(this.canvas);
    this.ctx = this.canvas.getContext('2d')!;
    const base = document.createElement('canvas');
    base.width = SIZE;
    base.height = h;
    this.small = { canvas: this.canvas, base, sx: SIZE / meta.width_m, sy: SIZE / meta.width_m, u: 1, token: 0 };

    this.canvas.addEventListener('click', (e) => {
      if (isTouchMode()) {
        this.openLarge();
        return;
      }
      const rect = this.canvas.getBoundingClientRect();
      const px = ((e.clientX - rect.left) * this.canvas.width) / rect.width;
      const py = ((e.clientY - rect.top) * this.canvas.height) / rect.height;
      let pick: Waypoint | null = null;
      let pickD = DOT_HIT_PX * DOT_HIT_PX;
      for (const w of this.waypoints) {
        const d = (w.x * this.small.sx - px) ** 2 + (w.z * this.small.sy - py) ** 2;
        if (d <= pickD) {
          pickD = d;
          pick = w;
        }
      }
      if (pick) {
        this.clickFx = { x: pick.x, z: pick.z, t: performance.now() };
        onPickWaypoint(pick.rmc);
        return;
      }
      const x = Math.min(Math.max(px / this.small.sx, 0), this.meta.width_m);
      const z = Math.min(Math.max(py / this.small.sy, 0), this.meta.height_m);
      this.clickFx = { x, z, t: performance.now() };
      onTeleport(x, z);
    });

    addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && this.large) this.closeLarge();
    });
    addEventListener('resize', () => {
      if (this.large) this.layoutLarge();
    });

    void this.renderBase(this.small);
  }

  /** elevation underlay and traverse, fetched once and drawn at any size */
  private loadAssets(): Promise<Assets> {
    this.assets ??= (async () => {
      const img = new Image();
      img.src = this.urls.heightMini;
      await img.decode().catch(() => undefined);
      let traverse: Assets['traverse'] = null;
      try {
        traverse = await (await fetch(this.urls.traverse)).json();
      } catch {
        /* minimap works without the traverse line */
      }
      return { img, traverse };
    })();
    return this.assets;
  }

  private async renderBase(view: View): Promise<void> {
    const token = ++view.token;
    const { img, traverse } = await this.loadAssets();
    if (token !== view.token) return; // a newer render of this view replaced this one
    const ctx = view.base.getContext('2d')!;
    ctx.clearRect(0, 0, view.base.width, view.base.height);
    // elevation underlay (Mobile Safari has no ctx.filter: the tint is just skipped there)
    const hasFilter = 'filter' in ctx;
    if (hasFilter) ctx.filter = this.underlayFilter;
    ctx.drawImage(img, 0, 0, view.base.width, view.base.height);
    if (hasFilter) ctx.filter = 'none';

    // the real traverse line
    if (traverse) {
      ctx.strokeStyle = 'rgba(255,201,138,.85)';
      ctx.lineWidth = 1.4 * view.u;
      ctx.beginPath();
      for (const f of traverse.features) {
        const coords: [number, number, number][] =
          f.geometry.type === 'LineString' ? f.geometry.coordinates : f.geometry.coordinates.flat();
        let pen = false;
        for (const [lon, lat] of coords) {
          const { x, z } = lonLatToWorld(this.meta, lon, lat);
          if (x < 0 || z < 0 || x > this.meta.width_m || z > this.meta.height_m) {
            pen = false;
            continue;
          }
          if (pen) ctx.lineTo(x * view.sx, z * view.sy);
          else ctx.moveTo(x * view.sx, z * view.sy);
          pen = true;
        }
      }
      ctx.stroke();
    }
    this.drawView(view, 0, 0, 0, null, null);
  }

  /** touch mode: a small map (130 px wide; a tall one 150 px high), sharp on high-DPI screens; desktop: 230 px as always */
  private sizeSmall(touch: boolean): void {
    const m = this.meta;
    const aspect = m.height_m / m.width_m;
    const v = this.small;
    let cssW = SIZE;
    let cssH = Math.round(SIZE * aspect);
    let k = 1;
    if (touch) {
      cssW = TOUCH_SMALL_PX;
      cssH = Math.round(cssW * aspect);
      if (cssH > TOUCH_SMALL_PX * 1.15) {
        cssH = Math.round(TOUCH_SMALL_PX * 1.15);
        cssW = Math.round(cssH / aspect);
      }
      k = Math.min(devicePixelRatio || 1, 2);
    }
    v.canvas.width = v.base.width = Math.round(cssW * k);
    v.canvas.height = v.base.height = Math.round(cssH * k);
    v.canvas.style.width = `${cssW}px`;
    v.canvas.style.height = `${cssH}px`;
    v.sx = v.canvas.width / m.width_m;
    v.sy = v.sx;
    v.u = touch ? 0.8 * k : 1;
    document.documentElement.style.setProperty('--mm-w', `${cssW}px`);
    this.smallTouch = touch;
    void this.renderBase(v);
  }

  // ---- the large view ----

  private openLarge(): void {
    if (this.large) return;
    const wrap = document.createElement('div');
    wrap.id = 'mm-large';
    const box = document.createElement('div');
    box.className = 'box';
    const canvas = document.createElement('canvas');
    const close = document.createElement('button');
    close.className = 'close';
    close.textContent = '\u00d7';
    close.setAttribute('aria-label', 'Close map');
    const tp = document.createElement('button');
    tp.className = 'tp';
    tp.textContent = 'Teleport here?';
    tp.setAttribute('aria-label', 'Teleport here');
    const hint = document.createElement('div');
    hint.className = 'hint';
    hint.textContent = 'tap a stop to drive · elsewhere to teleport';
    const choices = document.createElement('div');
    choices.className = 'choices';
    box.append(canvas, close, tp, hint, choices);
    wrap.appendChild(box);
    document.body.appendChild(wrap);
    const view: View = { canvas, base: document.createElement('canvas'), sx: 1, sy: 1, u: 1, token: 0 };
    const release = openLayer(() => this.closeLarge(true));
    this.large = { view, wrap, box, cssW: 0, tp, choices, pending: null, release };

    close.addEventListener('click', () => this.closeLarge());
    wrap.addEventListener('click', (e) => {
      if (e.target === wrap) this.closeLarge();
    });
    tp.addEventListener('click', () => {
      const p = this.large?.pending;
      if (!p) return;
      this.clickFx = { x: p.x, z: p.z, t: performance.now() };
      this.onTeleport(p.x, p.z);
      this.closeLarge();
    });
    canvas.addEventListener('click', (e) => this.tapLarge(e));
    this.layoutLarge();
  }

  /** as big as fits (keeping the map's shape), at the screen's resolution */
  private layoutLarge(): void {
    const L = this.large;
    if (!L) return;
    const cs = getComputedStyle(L.wrap);
    const availW = L.wrap.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const availH = L.wrap.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    const m = this.meta;
    const scale = Math.min(availW / m.width_m, availH / m.height_m);
    const cssW = Math.max(1, Math.floor(m.width_m * scale));
    const cssH = Math.max(1, Math.floor(m.height_m * scale));
    let k = devicePixelRatio || 1;
    k = Math.min(k, MAX_BASE_PX / Math.max(cssW, cssH));
    const v = L.view;
    v.canvas.style.width = `${cssW}px`;
    v.canvas.style.height = `${cssH}px`;
    v.canvas.width = v.base.width = Math.round(cssW * k);
    v.canvas.height = v.base.height = Math.round(cssH * k);
    v.sx = v.canvas.width / m.width_m;
    v.sy = v.sx;
    v.u = 1.5 * k;
    L.cssW = cssW;
    L.pending = null;
    L.tp.style.display = 'none';
    L.choices.style.display = 'none';
    void this.renderBase(v);
  }

  private tapLarge(e: MouseEvent): void {
    const L = this.large;
    if (!L) return;
    const rect = L.view.canvas.getBoundingClientRect();
    const cx = e.clientX - rect.left; // CSS px on the map
    const cy = e.clientY - rect.top;
    const sc = rect.width / this.meta.width_m; // CSS px per metre
    if (L.choices.style.display === 'flex') {
      L.choices.style.display = 'none'; // a tap beside the list only puts it away
      return;
    }
    const near = this.waypoints
      .map((w) => ({ w, d: Math.hypot(w.x * sc - cx, w.z * sc - cy) }))
      .filter((c) => c.d <= TOUCH_HIT_PX)
      .sort((a, b) => a.d - b.d)
      .slice(0, MAX_CHOICES)
      .map((c) => c.w);
    if (near.length > 0) {
      L.pending = null;
      L.tp.style.display = 'none';
      if (near.length === 1) this.driveFromLarge(near[0]);
      else this.showChoices(L.choices, near);
      return;
    }
    // elsewhere: ask first, a stray tap must not move the rover
    L.pending = {
      x: Math.min(Math.max(cx / sc, 0), this.meta.width_m),
      z: Math.min(Math.max(cy / sc, 0), this.meta.height_m),
    };
    const tp = L.tp;
    tp.style.display = 'block';
    const w = tp.offsetWidth;
    tp.style.left = `${Math.min(Math.max(cx - w / 2, 4), rect.width - w - 4)}px`;
    // above the finger, or below it near the top edge
    tp.style.top = `${cy > 70 ? cy - 62 : cy + 24}px`;
  }

  private driveFromLarge(w: Waypoint): void {
    this.clickFx = { x: w.x, z: w.z, t: performance.now() };
    this.closeLarge();
    this.onPick(w.rmc);
  }

  /** stops too close together for a finger (the LM and the ALSEP are ~4 px apart on Apollo 16's map) */
  private showChoices(el: HTMLElement, stops: Waypoint[]): void {
    el.replaceChildren(
      ...stops.map((w) => {
        const b = document.createElement('button');
        b.textContent = this.stopName(w);
        b.addEventListener('click', () => this.driveFromLarge(w));
        return b;
      }),
    );
    el.style.display = 'flex';
    el.scrollTop = 0;
  }

  closeLarge(fromBack = false): void {
    const L = this.large;
    if (!L) return;
    this.large = null;
    L.wrap.remove();
    if (!fromBack) L.release();
  }

  get largeOpen(): boolean {
    return this.large !== null;
  }

  draw(
    roverX: number,
    roverZ: number,
    heading: number,
    game: GameState | null,
    route: { x: number; z: number }[] | null = null,
  ): void {
    const touch = isTouchMode();
    if (touch !== this.smallTouch) this.sizeSmall(touch);
    this.drawView(this.small, roverX, roverZ, heading, game, route);
    if (this.large) this.drawView(this.large.view, roverX, roverZ, heading, game, route, this.large.pending);
  }

  private drawView(
    view: View,
    roverX: number,
    roverZ: number,
    heading: number,
    game: GameState | null,
    route: { x: number; z: number }[] | null,
    pending: { x: number; z: number } | null = null,
  ): void {
    const ctx = view === this.small ? this.ctx : view.canvas.getContext('2d')!;
    const { sx, sy, u } = view;
    ctx.clearRect(0, 0, view.canvas.width, view.canvas.height);
    ctx.drawImage(view.base, 0, 0);
    if (!game) return;

    // waypoint dots
    for (const w of this.waypoints) {
      ctx.fillStyle = game.visited.has(w.rmc) ? 'rgba(126,200,160,.9)' : 'rgba(255,201,138,.55)';
      ctx.beginPath();
      ctx.arc(w.x * sx, w.z * sy, 1.3 * u, 0, Math.PI * 2);
      ctx.fill();
      if (view !== this.small) {
        // the big map is for tapping: a clear dot with a dark rim
        ctx.fillStyle = game.visited.has(w.rmc) ? '#7ec8a0' : '#ffd9a8';
        ctx.strokeStyle = 'rgba(0,0,0,.7)';
        ctx.lineWidth = u * 0.5;
        ctx.beginPath();
        ctx.arc(w.x * sx, w.z * sy, 1.6 * u, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }

    // stops with a panorama: a small blue diamond round the dot (missions
    // where only a few stops have one; where nearly all do it would say nothing)
    if (this.panoStops) {
      ctx.strokeStyle = 'rgba(140,200,255,.95)';
      ctx.lineWidth = 1.2 * u;
      for (const w of this.waypoints) {
        if (!this.panoStops(w.rmc)) continue;
        const cx = w.x * sx;
        const cy = w.z * sy;
        const r = 4.5 * u;
        ctx.beginPath();
        ctx.moveTo(cx, cy - r);
        ctx.lineTo(cx + r, cy);
        ctx.lineTo(cx, cy + r);
        ctx.lineTo(cx - r, cy);
        ctx.closePath();
        ctx.stroke();
      }
    }

    // current objective ring
    const obj = game.currentObjective;
    if (obj) {
      const w = this.waypoints.find((p) => p.rmc === obj.rmc);
      if (w) {
        ctx.strokeStyle = '#ffc98a';
        ctx.lineWidth = 1.6 * u;
        ctx.beginPath();
        ctx.arc(w.x * sx, w.z * sy, 5 * u, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // autopilot route
    if (route && route.length > 1) {
      ctx.save();
      ctx.strokeStyle = 'rgba(140,215,255,.95)';
      ctx.lineWidth = 1.8 * u;
      ctx.setLineDash([4 * u, 3 * u]);
      ctx.beginPath();
      ctx.moveTo(route[0].x * sx, route[0].z * sy);
      for (const p of route) ctx.lineTo(p.x * sx, p.z * sy);
      ctx.stroke();
      ctx.setLineDash([]);
      const end = route[route.length - 1];
      ctx.beginPath();
      ctx.arc(end.x * sx, end.z * sy, 3.5 * u, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // rover arrow
    const px = roverX * sx;
    const py = roverZ * sy;
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(-heading);
    ctx.scale(u, u);
    // a notched dart with a dark outline: the plain 8 × 11 px triangle read as
    // pointing any of three ways at this size
    ctx.beginPath();
    ctx.moveTo(0, -8);
    ctx.lineTo(5.5, 6.5);
    ctx.lineTo(0, 2.5);
    ctx.lineTo(-5.5, 6.5);
    ctx.closePath();
    ctx.lineJoin = 'round';
    ctx.strokeStyle = 'rgba(0,0,0,.75)';
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = '#ffffff';
    ctx.fill();
    ctx.restore();

    // where a teleport would land, until it is confirmed
    if (pending) {
      ctx.strokeStyle = '#ffffff';
      ctx.lineWidth = 2 * u;
      const cx = pending.x * sx;
      const cy = pending.z * sy;
      ctx.beginPath();
      ctx.arc(cx, cy, 6 * u, 0, Math.PI * 2);
      ctx.moveTo(cx - 10 * u, cy);
      ctx.lineTo(cx + 10 * u, cy);
      ctx.moveTo(cx, cy - 10 * u);
      ctx.lineTo(cx, cy + 10 * u);
      ctx.stroke();
    }

    // click feedback — an expanding, fading ring
    if (this.clickFx) {
      const age = performance.now() - this.clickFx.t;
      if (age > 1000) {
        if (view === this.small) this.clickFx = null;
      } else {
        const f = age / 1000;
        ctx.strokeStyle = `rgba(255,255,255,${0.9 * (1 - f)})`;
        ctx.lineWidth = 1.4 * u;
        ctx.beginPath();
        ctx.arc(this.clickFx.x * sx, this.clickFx.z * sy, (3 + 7 * f) * u, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
  }
}
