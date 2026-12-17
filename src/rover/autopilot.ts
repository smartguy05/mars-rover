import type { TerrainMeta } from '../world/coords';
import { inBounds } from '../world/coords';
import type { Heightfield } from '../terrain/heightfield';
import { SLOPE_FADE, STEER_RATE, type RoverInput } from './controller';

// Autopilot: click a waypoint, watch the drive.
//
// Route: A* over a coarse grid (CELL_M cells) whose cost rises with the
// terrain slope sampled from the heightfield; cells too steep to climb
// (a fraction of the controller's SLOPE_FADE traction limit) are blocked, so
// the route goes around crater walls instead of stalling on them. The path is
// string-pulled, then followed by pure-pursuit steering that produces the same
// RoverInput the keyboard does — the controller is untouched.
//
// Frame budget: the cost grid is built once, lazily, on the first request, and
// both the build and every search run as a generator that yields whenever its
// per-frame time slice is used up, so planning never hitches a frame no matter
// how large the map is. Each search is also bounded: it only explores a window
// around start and goal (no route = every cell of that window reachable from
// the start was tried).

const CELL_M = 8;
const BLOCK_SLOPE = SLOPE_FADE * 0.75; // ≈ 0.34 measured over 4 m; rover still makes ~1 m/s there
const SLOPE_COST = 5; // step cost multiplier = 1 + SLOPE_COST·(slope/BLOCK_SLOPE)²
const EDGE_MARGIN_M = 12; // controller has a soft wall 8 m inside the map edge
const FREE_RADIUS_M = 16; // around a blocked start or goal cell, blocked cells count as passable…
const FREE_COST = 1 + SLOPE_COST * 8; // …but expensive, so the route leaves them quickly
const WINDOW_MIN_M = 600; // search window = start/goal bbox grown by max(this, 0.75·distance)
// Safety cap only: a search may expand every cell of its window (time-sliced, so that
// costs latency, not frame time). A fixed 400k cap made long drives on a 12 × 7 km
// map report "no route" when a detour existed.
const MAX_EXPANSIONS = 2_000_000;
const HEURISTIC_WEIGHT = 1.15; // slightly greedy: far fewer expansions, near-optimal paths
const SMOOTH_MAX_CELLS = 40; // longest straight segment the string-puller tries (320 m)

const ARRIVE_M = 3; // stop this close to the waypoint (visit radius is 10 m)
const STUCK_S = 10; // no progress for this long → replan, then give up
// stalled (throttle on, wheels not moving: facing a slope past the traction
// limit, or the map-edge wall) for this long → back up, or, already inside the
// visit radius, call it arrived. The controller cannot turn at standstill.
const STALL_S = 1.5;
const STALL_SPEED = 0.15;
const BACKUP_S = 2.5;
const MAX_REPLANS = 2;
const STALL_AHEAD_M = 4; // a stall marks the cell this far ahead of the rover as blocked for the replans
const OFF_ROUTE_M = 30; // pushed this far off the route → replan
// controller.ts tapers steering authority as STEER_RATE / (1 + |speed|·0.45)
const STEER_TAPER = 0.45;

export type AutopilotState = 'idle' | 'planning' | 'driving' | 'stopping';
export type AutopilotEnd = 'arrived' | 'cancelled' | 'no-route' | 'stuck';

export interface AutopilotTarget {
  rmc: string;
  label: string;
  x: number;
  z: number;
  /** Stop this far from the point instead of ARRIVE_M (hardware standing on it: Apollo's LM). */
  arriveM?: number;
}

interface Pt {
  x: number;
  z: number;
}

export class Autopilot {
  state: AutopilotState = 'idle';
  target: AutopilotTarget | null = null;
  lastResult: AutopilotEnd | null = null;
  /** smoothed route polyline (world x/z), null when there is none */
  route: Pt[] | null = null;
  /** called when a drive ends for any reason */
  onEnd: ((result: AutopilotEnd, target: AutopilotTarget) => void) | null = null;

  private readonly field: Heightfield;
  private readonly meta: TerrainMeta;
  private readonly gw: number;
  private readonly gh: number;

  // cost grid (built lazily, once)
  private slope: Float32Array | null = null;
  private gridRowsDone = 0;
  // A* scratch, reused across searches (stamped, never cleared)
  private g: Float32Array | null = null;
  private parent: Int32Array | null = null;
  private seen: Uint32Array | null = null;
  private closed: Uint32Array | null = null;
  private searchId = 0;
  private heapIdx = new Int32Array(1024);
  private heapF = new Float64Array(1024);
  private heapN = 0;

  private job: Generator<void, Pt[] | null, void> | null = null;
  private deadline = 0;

  // route following
  private cum: number[] = [];
  private seg = 0;
  private s = 0;
  private bestRemaining = Infinity;
  private stuckT = 0;
  private stallT = 0;
  private backupT = 0;
  private replans = 0;
  /**
   * Cells the rover stalled in front of during this drive. The slope grid
   * averages over 8 m, so a short pitch steeper than the traction limit (the
   * flank of a boulder, a crater lip) can sit inside a cell that looks
   * passable; without this, every replan sent the rover back up the same
   * pitch (Tracy's Rock → Station 7 on Apollo 17). Cleared with each new drive.
   */
  private stallCells = new Set<number>();
  /** a stall this close to the target counts as arrival (inside the game's visit radius) */
  private readonly closeEnoughM: number;

  /** diagnostics for the test hooks */
  lastSearch = { expansions: 0, ms: 0, gridMs: 0 };

  constructor(field: Heightfield, meta: TerrainMeta, visitRadiusM = 10) {
    this.field = field;
    this.meta = meta;
    this.closeEnoughM = visitRadiusM * 0.8;
    this.gw = Math.ceil(meta.width_m / CELL_M);
    this.gh = Math.ceil(meta.height_m / CELL_M);
  }

  get active(): boolean {
    return this.state !== 'idle';
  }

  get routeM(): number {
    return this.cum.length ? this.cum[this.cum.length - 1] : 0;
  }

  /** route length still to drive (straight-line while planning) */
  remainingM(x: number, z: number): number {
    if (!this.target) return 0;
    if (this.state === 'planning' || !this.route) return Math.hypot(this.target.x - x, this.target.z - z);
    return Math.max(0, this.routeM - this.s);
  }

  /** start (or restart) a drive to `target` from the rover's current position */
  start(target: AutopilotTarget, fromX: number, fromZ: number): void {
    if (this.target?.rmc !== target.rmc || this.state === 'idle') {
      this.replans = 0;
      this.stallCells.clear();
    }
    this.target = target;
    this.state = 'planning';
    this.route = null;
    this.cum = [];
    this.seg = 0;
    this.s = 0;
    this.bestRemaining = Infinity;
    this.stuckT = 0;
    this.stallT = 0;
    this.backupT = 0;
    this.lastResult = null;
    this.job = this.plan(fromX, fromZ, target.x, target.z);
  }

  cancel(result: AutopilotEnd = 'cancelled'): void {
    if (this.state === 'idle') return;
    const target = this.target!;
    this.state = 'idle';
    this.job = null;
    this.route = null;
    this.cum = [];
    this.lastResult = result;
    this.onEnd?.(result, target);
  }

  /** advance planning by at most `budgetMs` of work (call once per frame) */
  tick(budgetMs: number): void {
    if (this.state !== 'planning' || !this.job) return;
    this.deadline = performance.now() + budgetMs;
    const r = this.job.next();
    if (!r.done) return;
    this.job = null;
    if (!r.value) {
      this.cancel('no-route');
      return;
    }
    this.route = r.value;
    this.cum = [0];
    for (let i = 1; i < r.value.length; i++) {
      const a = r.value[i - 1];
      const b = r.value[i];
      this.cum.push(this.cum[i - 1] + Math.hypot(b.x - a.x, b.z - a.z));
    }
    this.state = 'driving';
  }

  /** pure-pursuit controller: the input for one fixed simulation step */
  drive(x: number, z: number, heading: number, speed: number, dt: number, out: RoverInput): void {
    out.throttle = 0;
    out.steer = 0;
    if (this.state === 'stopping') {
      if (Math.abs(speed) < 0.1) this.cancel('arrived');
      return;
    }
    if (this.state !== 'driving' || !this.route || !this.target) return;
    const route = this.route;

    const toTarget = Math.hypot(this.target.x - x, this.target.z - z);
    const arriveM = this.target.arriveM ?? ARRIVE_M;
    if (toTarget < arriveM) {
      this.s = this.routeM;
      this.state = 'stopping';
      return;
    }

    // progress along the route: closest point on the next few segments
    let bestD = Infinity;
    let bestSeg = this.seg;
    let bestS = this.s;
    for (let i = this.seg; i < Math.min(this.seg + 8, route.length - 1); i++) {
      const a = route[i];
      const b = route[i + 1];
      const len = this.cum[i + 1] - this.cum[i];
      const t = len > 0 ? Math.min(1, Math.max(0, ((x - a.x) * (b.x - a.x) + (z - a.z) * (b.z - a.z)) / (len * len))) : 0;
      const d = Math.hypot(a.x + (b.x - a.x) * t - x, a.z + (b.z - a.z) * t - z);
      if (d < bestD) {
        bestD = d;
        bestSeg = i;
        bestS = this.cum[i] + len * t;
      }
    }
    this.seg = bestSeg;
    this.s = Math.max(this.s, bestS);

    const remaining = this.routeM - this.s;
    if (remaining < this.bestRemaining - 1) {
      this.bestRemaining = remaining;
      this.stuckT = 0;
    } else {
      this.stuckT += dt;
    }
    if (bestD > OFF_ROUTE_M || this.stuckT > STUCK_S) {
      if (this.replans >= MAX_REPLANS) {
        this.cancel('stuck');
      } else {
        this.replans++;
        this.start(this.target, x, z);
      }
      return;
    }

    const v = Math.abs(speed);
    if (this.backupT > 0) {
      // reversing out of a stall, swinging the nose toward the route
      // (reversing flips the steering sense, hence the minus)
      this.backupT -= dt;
      const p = this.pointAt(this.s + 8);
      const a = wrap(Math.atan2(-(p.x - x), -(p.z - z)) - heading);
      out.throttle = -0.6;
      out.steer = -Math.sign(a);
      return;
    }
    const look = Math.min(14, Math.max(6, 5 + v * 1.6));
    const p = this.pointAt(this.s + look);
    const far = this.pointAt(this.s + look * 2.5);
    const alpha = wrap(Math.atan2(-(p.x - x), -(p.z - z)) - heading);
    const alphaFar = wrap(Math.atan2(-(far.x - x), -(far.z - z)) - heading);

    // pure pursuit: curvature 2·sin(α)/L, turned into the controller's steer
    // input through its speed-dependent steering authority
    const vEff = Math.max(v, 1.5);
    const omega = (2 * vEff * Math.sin(alpha)) / look;
    const authority = STEER_RATE / (1 + v * STEER_TAPER);
    out.steer = Math.abs(alpha) > Math.PI / 2 ? Math.sign(alpha) : clamp(omega / authority, -1, 1);

    // slow for turns (now and coming up) and on the approach
    const turn = Math.max(Math.abs(alpha), 0.7 * Math.abs(alphaFar));
    const turnF = clamp(1.15 - turn / 0.9, 0.3, 1);
    const arriveF = clamp((remaining - (arriveM - ARRIVE_M)) / 30, 0.22, 1);
    out.throttle = Math.min(turnF, arriveF);

    if (v < STALL_SPEED) this.stallT += dt;
    else this.stallT = 0;
    if (this.stallT > STALL_S) {
      this.stallT = 0;
      if (toTarget < this.closeEnoughM) {
        // stalled on the slope up to the waypoint, but already inside its visit radius
        this.s = this.routeM;
        this.state = 'stopping';
        out.throttle = 0;
        out.steer = 0;
      } else {
        this.backupT = BACKUP_S;
        const ax = x - Math.sin(heading) * STALL_AHEAD_M;
        const az = z - Math.cos(heading) * STALL_AHEAD_M;
        this.stallCells.add(this.cellOf(ax, az));
      }
    }
  }

  private cellOf(x: number, z: number): number {
    return clampInt(Math.floor(z / CELL_M), 0, this.gh - 1) * this.gw + clampInt(Math.floor(x / CELL_M), 0, this.gw - 1);
  }

  private pointAt(s: number): Pt {
    const route = this.route!;
    if (s >= this.routeM) return route[route.length - 1];
    let i = this.seg;
    while (i < route.length - 2 && this.cum[i + 1] < s) i++;
    const len = this.cum[i + 1] - this.cum[i];
    const t = len > 0 ? (s - this.cum[i]) / len : 0;
    const a = route[i];
    const b = route[i + 1];
    return { x: a.x + (b.x - a.x) * t, z: a.z + (b.z - a.z) * t };
  }

  // ---------------------------------------------------------------- planning

  private *plan(sx: number, sz: number, tx: number, tz: number): Generator<void, Pt[] | null, void> {
    if (!this.slope || this.gridRowsDone < this.gh) yield* this.buildGrid();
    const t0 = performance.now();
    let active = 0; // ms actually spent (excluding time between frames)
    let sliceStart = t0;

    const { gw, gh } = this;
    const slope = this.slope!;
    const g = this.g!;
    const parent = this.parent!;
    const seen = this.seen!;
    const closed = this.closed!;
    const id = ++this.searchId;
    this.heapN = 0;

    const cellOf = (x: number, z: number) => this.cellOf(x, z);
    const start = cellOf(sx, sz);
    const goal = cellOf(tx, tz);
    const gx = goal % gw;
    const gz = (goal / gw) | 0;

    // bounded search window
    const dist = Math.hypot(tx - sx, tz - sz);
    const grow = Math.max(WINDOW_MIN_M, dist * 0.75) / CELL_M;
    const wx0 = clampInt(Math.floor(Math.min(sx, tx) / CELL_M - grow), 0, gw - 1);
    const wx1 = clampInt(Math.ceil(Math.max(sx, tx) / CELL_M + grow), 0, gw - 1);
    const wz0 = clampInt(Math.floor(Math.min(sz, tz) / CELL_M - grow), 0, gh - 1);
    const wz1 = clampInt(Math.ceil(Math.max(sz, tz) / CELL_M + grow), 0, gh - 1);

    const freeR2 = (FREE_RADIUS_M / CELL_M) ** 2;
    const sxC = start % gw;
    const szC = (start / gw) | 0;
    // Only when the rover stands on (or the waypoint sits on) a blocked cell are
    // the blocked cells around it opened up, and then at a high price, so the
    // route leaves / reaches the steep spot by the shortest way. Opening them
    // unconditionally sent routes up scarps right next to flat waypoints,
    // where the rover stalls (e.g. 26_2018 approached from the south).
    const freeStart = slope[start] >= BLOCK_SLOPE;
    const freeGoal = slope[goal] >= BLOCK_SLOPE;
    const stalls = this.stallCells;
    const passMul = (i: number, cx: number, cz: number): number => {
      if (stalls.size && i !== goal && i !== start && stalls.has(i)) return -1;
      const sl = slope[i];
      if (sl < BLOCK_SLOPE) return 1 + SLOPE_COST * (sl / BLOCK_SLOPE) ** 2;
      if (
        (freeStart && (cx - sxC) ** 2 + (cz - szC) ** 2 <= freeR2) ||
        (freeGoal && (cx - gx) ** 2 + (cz - gz) ** 2 <= freeR2)
      ) {
        return FREE_COST;
      }
      return -1;
    };
    const h = (cx: number, cz: number) => Math.hypot(cx - gx, cz - gz) * HEURISTIC_WEIGHT;
    const cellH = (cx: number, cz: number) => this.field.heightAt((cx + 0.5) * CELL_M, (cz + 0.5) * CELL_M);

    seen[start] = id;
    g[start] = 0;
    parent[start] = -1;
    this.push(start, h(sxC, szC));
    let expansions = 0;
    let found = false;
    const maxExpansions = Math.min(MAX_EXPANSIONS, (wx1 - wx0 + 1) * (wz1 - wz0 + 1));

    while (this.heapN > 0) {
      const cur = this.pop();
      if (closed[cur] === id) continue;
      closed[cur] = id;
      if (cur === goal) {
        found = true;
        break;
      }
      if (++expansions > maxExpansions) break;
      if ((expansions & 1023) === 0 && performance.now() > this.deadline) {
        active += performance.now() - sliceStart;
        yield;
        sliceStart = performance.now();
      }
      const cx = cur % gw;
      const cz = (cur / gw) | 0;
      const mulCur = passMul(cur, cx, cz);
      const gCur = g[cur];
      for (let dz = -1; dz <= 1; dz++) {
        const nz = cz + dz;
        if (nz < wz0 || nz > wz1) continue;
        for (let dx = -1; dx <= 1; dx++) {
          if (dx === 0 && dz === 0) continue;
          const nx = cx + dx;
          if (nx < wx0 || nx > wx1) continue;
          const ni = nz * gw + nx;
          if (closed[ni] === id) continue;
          let mul = passMul(ni, nx, nz);
          if (mul < 0) continue;
          // in the opened-up steep zone, climbing is what the rover cannot do: make it dearer
          if (mul === FREE_COST && cellH(nx, nz) - cellH(cx, cz) > BLOCK_SLOPE * CELL_M * (dx !== 0 && dz !== 0 ? Math.SQRT2 : 1)) {
            mul *= 4;
          }
          // no corner cutting past a blocked cell
          if (dx !== 0 && dz !== 0 && (passMul(cz * gw + nx, nx, cz) < 0 || passMul(nz * gw + cx, cx, nz) < 0)) continue;
          const step = (dx !== 0 && dz !== 0 ? Math.SQRT2 : 1) * 0.5 * (mul + Math.max(1, mulCur));
          const ng = gCur + step;
          if (seen[ni] === id && ng >= g[ni]) continue;
          seen[ni] = id;
          g[ni] = ng;
          parent[ni] = cur;
          this.push(ni, ng + h(nx, nz));
        }
      }
    }
    active += performance.now() - sliceStart;
    this.lastSearch = { expansions, ms: Math.round(active * 10) / 10, gridMs: this.lastSearch.gridMs };
    if (!found) return null;

    // cells → world points, start and goal exact
    const cells: number[] = [];
    for (let c = goal; c !== -1; c = parent[c]) cells.push(c);
    cells.reverse();
    const pts: Pt[] = cells.map((c) => ({ x: ((c % gw) + 0.5) * CELL_M, z: (((c / gw) | 0) + 0.5) * CELL_M }));
    pts[0] = { x: sx, z: sz };
    if (pts.length === 1) pts.push({ x: tx, z: tz });
    else pts[pts.length - 1] = { x: tx, z: tz };
    return this.smooth(pts, cells, passMul);
  }

  /** greedy string-pulling: skip intermediate points while the straight line stays on ground no steeper than the path it replaces */
  private smooth(pts: Pt[], cells: number[], passMul: (i: number, cx: number, cz: number) => number): Pt[] {
    const slope = this.slope!;
    const { gw, gh } = this;
    const out: Pt[] = [pts[0]];
    let i = 0;
    while (i < pts.length - 1) {
      let best = i + 1;
      let pathMax = Math.max(slope[cells[i]], slope[cells[i + 1]]);
      for (let j = i + 2; j < Math.min(pts.length, i + SMOOTH_MAX_CELLS); j++) {
        pathMax = Math.max(pathMax, slope[cells[j]]);
        const a = pts[i];
        const b = pts[j];
        const n = Math.ceil(Math.hypot(b.x - a.x, b.z - a.z) / 2);
        let ok = true;
        for (let k = 1; k < n && ok; k++) {
          const x = a.x + ((b.x - a.x) * k) / n;
          const z = a.z + ((b.z - a.z) * k) / n;
          const cx = clampInt(Math.floor(x / CELL_M), 0, gw - 1);
          const cz = clampInt(Math.floor(z / CELL_M), 0, gh - 1);
          const c = cz * gw + cx;
          if (passMul(c, cx, cz) < 0 || slope[c] > pathMax + 0.02) ok = false;
        }
        if (!ok) break;
        best = j;
      }
      out.push(pts[best]);
      i = best;
    }
    return out;
  }

  /** slope per cell: steepest of the four 4 m quads inside it (3×3 height samples, rows shared) */
  private *buildGrid(): Generator<void, void, void> {
    const { gw, gh, field, meta } = this;
    const n = gw * gh;
    if (!this.slope) {
      this.slope = new Float32Array(n);
      this.g = new Float32Array(n);
      this.parent = new Int32Array(n);
      this.seen = new Uint32Array(n);
      this.closed = new Uint32Array(n);
    }
    const slope = this.slope;
    const half = CELL_M / 2;
    const cols = gw * 2 + 1;
    const sampleRow = (r: number): Float32Array => {
      const row = new Float32Array(cols);
      for (let c = 0; c < cols; c++) row[c] = field.heightAt(c * half, r * half);
      return row;
    };
    let ms = 0;
    let t = performance.now();
    let top = sampleRow(this.gridRowsDone * 2);
    while (this.gridRowsDone < gh) {
      const cz = this.gridRowsDone;
      const mid = sampleRow(cz * 2 + 1);
      const bot = sampleRow(cz * 2 + 2);
      for (let cx = 0; cx < gw; cx++) {
        let m = 0;
        for (let qz = 0; qz < 2; qz++) {
          const r0 = qz === 0 ? top : mid;
          const r1 = qz === 0 ? mid : bot;
          for (let qx = 0; qx < 2; qx++) {
            const c = cx * 2 + qx;
            const dx = (r0[c + 1] - r0[c] + r1[c + 1] - r1[c]) / (2 * half);
            const dz = (r1[c] - r0[c] + r1[c + 1] - r0[c + 1]) / (2 * half);
            m = Math.max(m, Math.hypot(dx, dz));
          }
        }
        const x = (cx + 0.5) * CELL_M;
        const z = (cz + 0.5) * CELL_M;
        slope[cz * gw + cx] = inBounds(meta, x, z, EDGE_MARGIN_M) ? m : Infinity;
      }
      top = bot;
      this.gridRowsDone++;
      if (performance.now() > this.deadline && this.gridRowsDone < gh) {
        ms += performance.now() - t;
        yield;
        t = performance.now();
      }
    }
    ms += performance.now() - t;
    this.lastSearch.gridMs = Math.round(ms);
  }

  private push(i: number, f: number): void {
    if (this.heapN === this.heapIdx.length) {
      const idx = new Int32Array(this.heapN * 2);
      idx.set(this.heapIdx);
      const ff = new Float64Array(this.heapN * 2);
      ff.set(this.heapF);
      this.heapIdx = idx;
      this.heapF = ff;
    }
    const hi = this.heapIdx;
    const hf = this.heapF;
    let k = this.heapN++;
    while (k > 0) {
      const p = (k - 1) >> 1;
      if (hf[p] <= f) break;
      hi[k] = hi[p];
      hf[k] = hf[p];
      k = p;
    }
    hi[k] = i;
    hf[k] = f;
  }

  private pop(): number {
    const hi = this.heapIdx;
    const hf = this.heapF;
    const top = hi[0];
    const n = --this.heapN;
    if (n > 0) {
      const li = hi[n];
      const lf = hf[n];
      let k = 0;
      for (;;) {
        let c = 2 * k + 1;
        if (c >= n) break;
        if (c + 1 < n && hf[c + 1] < hf[c]) c++;
        if (hf[c] >= lf) break;
        hi[k] = hi[c];
        hf[k] = hf[c];
        k = c;
      }
      hi[k] = li;
      hf[k] = lf;
    }
    return top;
  }
}

function wrap(a: number): number {
  return Math.atan2(Math.sin(a), Math.cos(a));
}

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function clampInt(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}
