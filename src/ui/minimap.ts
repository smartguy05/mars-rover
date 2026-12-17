import type { TerrainMeta } from '../world/coords';
import { lonLatToWorld } from '../world/coords';
import type { GameState } from '../game';
import type { Waypoint } from '../waypoints/waypoints';

// Canvas minimap (top-right): shaded elevation underlay, Perseverance's real
// traverse polyline, waypoint dots, objective ring, rover arrow, autopilot route.
// Clicking a waypoint dot starts the autopilot; clicking anywhere else teleports.
// The static layers render once to an offscreen canvas.

const SIZE = 230;
const DOT_HIT_PX = 5; // a click this close to a waypoint dot picks it

export class Minimap {
  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly base = document.createElement('canvas');
  private readonly meta: TerrainMeta;
  private readonly sx: number;
  private readonly sy: number;
  private readonly waypoints: Waypoint[];
  /** which stops have a panorama (set by main.ts once it knows); null = don't mark */
  panoStops: ((rmc: string) => boolean) | null = null;
  private clickFx: { x: number; z: number; t: number } | null = null;

  private readonly urls: { heightMini: string; traverse: string };
  /** the body's tint for the elevation underlay (SurfaceProfile.view.minimapFilter) */
  private readonly underlayFilter: string;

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
    this.sx = SIZE / meta.width_m;
    this.sy = (SIZE * (meta.height_m / meta.width_m)) / meta.height_m;

    const h = Math.round(SIZE * (meta.height_m / meta.width_m));
    this.canvas = document.createElement('canvas');
    this.canvas.width = SIZE;
    this.canvas.height = h;
    this.canvas.style.cssText =
      `position:fixed;top:14px;right:14px;z-index:15;width:${SIZE}px;height:${h}px;` +
      'border-radius:10px;border:1px solid #ffc98a33;background:#241609;opacity:.92;cursor:pointer;';
    document.body.appendChild(this.canvas);
    this.ctx = this.canvas.getContext('2d')!;
    this.base.width = SIZE;
    this.base.height = h;

    this.canvas.addEventListener('click', (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const px = ((e.clientX - rect.left) * this.canvas.width) / rect.width;
      const py = ((e.clientY - rect.top) * this.canvas.height) / rect.height;
      let pick: Waypoint | null = null;
      let pickD = DOT_HIT_PX * DOT_HIT_PX;
      for (const w of this.waypoints) {
        const d = (w.x * this.sx - px) ** 2 + (w.z * this.sy - py) ** 2;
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
      const x = Math.min(Math.max(px / this.sx, 0), this.meta.width_m);
      const z = Math.min(Math.max(py / this.sy, 0), this.meta.height_m);
      this.clickFx = { x, z, t: performance.now() };
      onTeleport(x, z);
    });

    void this.renderBase();
  }

  private async renderBase(): Promise<void> {
    const ctx = this.base.getContext('2d')!;
    // elevation underlay
    const img = new Image();
    img.src = this.urls.heightMini;
    await img.decode().catch(() => undefined);
    ctx.filter = this.underlayFilter;
    ctx.drawImage(img, 0, 0, this.base.width, this.base.height);
    ctx.filter = 'none';

    // the real traverse line
    try {
      const res = await fetch(this.urls.traverse);
      const traverse = await res.json();
      ctx.strokeStyle = 'rgba(255,201,138,.85)';
      ctx.lineWidth = 1.4;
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
          if (pen) ctx.lineTo(x * this.sx, z * this.sy);
          else ctx.moveTo(x * this.sx, z * this.sy);
          pen = true;
        }
      }
      ctx.stroke();
    } catch {
      /* minimap works without the traverse line */
    }
    this.draw(0, 0, 0, null as unknown as GameState);
  }

  draw(
    roverX: number,
    roverZ: number,
    heading: number,
    game: GameState | null,
    route: { x: number; z: number }[] | null = null,
  ): void {
    const { ctx } = this;
    ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    ctx.drawImage(this.base, 0, 0);
    if (!game) return;

    // waypoint dots
    for (const w of this.waypoints) {
      ctx.fillStyle = game.visited.has(w.rmc) ? 'rgba(126,200,160,.9)' : 'rgba(255,201,138,.55)';
      ctx.beginPath();
      ctx.arc(w.x * this.sx, w.z * this.sy, 1.3, 0, Math.PI * 2);
      ctx.fill();
    }

    // stops with a panorama: a small blue diamond round the dot (missions
    // where only a few stops have one; where nearly all do it would say nothing)
    if (this.panoStops) {
      ctx.strokeStyle = 'rgba(140,200,255,.95)';
      ctx.lineWidth = 1.2;
      for (const w of this.waypoints) {
        if (!this.panoStops(w.rmc)) continue;
        const cx = w.x * this.sx;
        const cy = w.z * this.sy;
        ctx.beginPath();
        ctx.moveTo(cx, cy - 4.5);
        ctx.lineTo(cx + 4.5, cy);
        ctx.lineTo(cx, cy + 4.5);
        ctx.lineTo(cx - 4.5, cy);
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
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.arc(w.x * this.sx, w.z * this.sy, 5, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // autopilot route
    if (route && route.length > 1) {
      ctx.save();
      ctx.strokeStyle = 'rgba(140,215,255,.95)';
      ctx.lineWidth = 1.8;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      ctx.moveTo(route[0].x * this.sx, route[0].z * this.sy);
      for (const p of route) ctx.lineTo(p.x * this.sx, p.z * this.sy);
      ctx.stroke();
      ctx.setLineDash([]);
      const end = route[route.length - 1];
      ctx.beginPath();
      ctx.arc(end.x * this.sx, end.z * this.sy, 3.5, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }

    // rover arrow
    const px = roverX * this.sx;
    const py = roverZ * this.sy;
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(-heading);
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

    // click feedback — an expanding, fading ring
    if (this.clickFx) {
      const age = performance.now() - this.clickFx.t;
      if (age > 1000) {
        this.clickFx = null;
      } else {
        const f = age / 1000;
        ctx.strokeStyle = `rgba(255,255,255,${0.9 * (1 - f)})`;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.arc(this.clickFx.x * this.sx, this.clickFx.z * this.sy, 3 + 7 * f, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
  }
}
