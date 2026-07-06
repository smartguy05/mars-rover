import type { Waypoint } from './waypoints/waypoints';

// Mission-progress state: science points, visited waypoints, sol counter.
// Persisted to localStorage. The sol counter starts at landing (13) and
// advances to the highest sol whose waypoint you've reached — driving the
// route "replays" the mission timeline.

const SAVE_KEY = 'mars-save-v1';
const POINTS_WAYPOINT = 10;
const POINTS_OBJECTIVE = 50;

export interface Objective {
  rmc: string;
  sol: number;
  targetSol: number;
  name: string;
  blurb: string;
}

interface SaveData {
  visited: string[];
  points: number;
  sol: number;
  x: number;
  z: number;
  heading: number;
  odometerM: number;
}

export class GameState {
  readonly visited = new Set<string>();
  points = 0;
  sol = 13;
  objectives: Objective[] = [];
  private objectiveByRmc = new Map<string, Objective>();

  async loadObjectives(inRegion: Set<string>): Promise<void> {
    const res = await fetch('/data/objectives.json');
    if (!res.ok) return; // objectives are optional
    const data = await res.json();
    this.objectives = (data.objectives as Objective[]).filter((o) => inRegion.has(o.rmc));
    for (const o of this.objectives) this.objectiveByRmc.set(o.rmc, o);
  }

  /** Current target: first objective not yet visited, in mission order. */
  get currentObjective(): Objective | null {
    return this.objectives.find((o) => !this.visited.has(o.rmc)) ?? null;
  }

  /** Award a first visit. Returns what happened for HUD feedback. */
  visit(wp: Waypoint): { first: boolean; gained: number; objective: Objective | null } {
    if (this.visited.has(wp.rmc)) return { first: false, gained: 0, objective: null };
    this.visited.add(wp.rmc);
    const objective = this.objectiveByRmc.get(wp.rmc) ?? null;
    const gained = objective ? POINTS_OBJECTIVE : POINTS_WAYPOINT;
    this.points += gained;
    if (wp.sol > this.sol) this.sol = wp.sol;
    return { first: true, gained, objective };
  }

  save(x: number, z: number, heading: number, odometerM: number): void {
    const data: SaveData = {
      visited: [...this.visited],
      points: this.points,
      sol: this.sol,
      x,
      z,
      heading,
      odometerM,
    };
    try {
      localStorage.setItem(SAVE_KEY, JSON.stringify(data));
    } catch {
      /* storage may be unavailable; the game plays fine without saves */
    }
  }

  /** Restores progress; returns saved pose if any. */
  load(): { x: number; z: number; heading: number; odometerM: number } | null {
    try {
      const raw = localStorage.getItem(SAVE_KEY);
      if (!raw) return null;
      const data = JSON.parse(raw) as SaveData;
      for (const rmc of data.visited) this.visited.add(rmc);
      this.points = data.points;
      this.sol = data.sol;
      return { x: data.x, z: data.z, heading: data.heading, odometerM: data.odometerM };
    } catch {
      return null;
    }
  }

  static reset(): void {
    localStorage.removeItem(SAVE_KEY);
  }
}
