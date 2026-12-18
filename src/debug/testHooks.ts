import type * as THREE from 'three';
import type { RoverController, RoverInput } from '../rover/controller';
import type { Heightfield } from '../terrain/heightfield';
import type { PanoFrameInfo } from '../waypoints/panorama';
import type { BakeViewOpts } from './panoBake';

// window.__mars — deterministic hooks for Playwright-driven verification.
// Always installed; harmless in production.

export interface MarsTestHooks {
  ready: boolean;
  rover: () => { x: number; y: number; z: number; heading: number; speed: number; odometerM: number; airborne: boolean; speedMode: boolean };
  heightAt: (x: number, z: number) => number;
  teleport: (x: number, z: number) => void;
  setInput: (input: Partial<RoverInput>) => void;
  /** texturesIdle: every queued terrain texture tile has loaded (scripted screenshots wait for it) */
  stats: () => { fps: number; drawCalls: number; triangles: number; quality: string; texturesIdle: boolean };
  waypoints: () => { rmc: string; sol: number; x: number; z: number; note: string }[];
  game: () => { points: number; sol: number; visited: number; objective: string | null };
  wheelAngles: () => number[];
  /** Steering angles (radians, + = toward a left turn) and each wheel's rim-to-ground gap (metres, − = sunk). */
  wheels: () => { steerFront: number[]; steerRear: number[]; gapsM: number[] };
  pano: () => { open: boolean; baked: boolean; frames: PanoFrameInfo[]; lookAz: number; lookEl: number; fov: number };
  openPano: (rmc?: string) => Promise<boolean>;
  closePano: () => void;
  setPanoLook: (azDeg: number, elDeg: number) => void;
  bakeView: (o: BakeViewOpts) => Promise<{ color: string; mask: string }>;
  /** wheel dust in the air: particle count and the highest one above the ground under it */
  dust: () => { live: number; maxHeightM: number };
  /** start the autopilot toward a waypoint (also zeroes the setInput input); false if unknown rmc or the photo browser / a panorama is open or loading */
  driveTo: (rmc: string) => boolean;
  autopilot: () => AutopilotInfo;
  cancelAutopilot: () => void;
  /** Hold the follow camera at an orbit around the rover (yaw from directly behind, + = toward its right side); null releases it. */
  /** hardware that has a fact card (world space spheres; the rover's moves with it); empty on missions without facts */
  pickables: () => { kind: string; x: number; y: number; z: number; radius: number }[];
  /** open a hardware card by kind; false if the mission has none for it or input is blocked */
  openFact: (kind: string) => boolean;
  closeFact: () => void;
  /** the open card's kind, or null */
  fact: () => string | null;
  setCamera: (o: { yawDeg: number; pitchDeg: number; dist: number } | null) => void;
}

export interface AutopilotInfo {
  active: boolean;
  state: 'idle' | 'planning' | 'driving' | 'stopping';
  target: string | null;
  remainingM: number;
  routeM: number;
  route: { x: number; z: number }[] | null;
  lastResult: 'arrived' | 'cancelled' | 'no-route' | 'stuck' | null;
  /** last A* search: cells expanded and active ms; gridMs = one-off cost-grid build */
  search: { expansions: number; ms: number; gridMs: number };
}

declare global {
  interface Window {
    __mars?: MarsTestHooks;
  }
}

export function installTestHooks(
  rover: RoverController,
  teleport: (x: number, z: number) => void,
  field: Heightfield,
  renderer: THREE.WebGLRenderer,
  scriptedInput: RoverInput,
  getFps: () => number,
  quality: string,
  texturesIdle: () => boolean,
  getWaypoints: () => { rmc: string; sol: number; x: number; z: number; note: string }[],
  getGame: () => { points: number; sol: number; visited: number; objective: string | null },
  panoApi: {
    pano: () => { open: boolean; baked: boolean; frames: PanoFrameInfo[]; lookAz: number; lookEl: number; fov: number };
    openPano: (rmc?: string) => Promise<boolean>;
    closePano: () => void;
    setPanoLook: (azDeg: number, elDeg: number) => void;
    bakeView: (o: BakeViewOpts) => Promise<{ color: string; mask: string }>;
    dust: () => { live: number; maxHeightM: number };
  },
  autopilotApi: {
    driveTo: (rmc: string) => boolean;
    autopilot: () => AutopilotInfo;
    cancelAutopilot: () => void;
  },
  factApi: Pick<MarsTestHooks, 'pickables' | 'openFact' | 'closeFact' | 'fact'>,
  setCamera: MarsTestHooks['setCamera'],
): void {
  window.__mars = {
    ready: true,
    rover: () => ({
      x: rover.position.x,
      y: rover.position.y,
      z: rover.position.z,
      heading: rover.heading,
      speed: rover.speed,
      airborne: rover.airborne,
      speedMode: rover.speedMode,
      odometerM: rover.odometerM,
    }),
    heightAt: (x, z) => field.heightAt(x, z),
    teleport,
    // any non-zero manual input cancels the autopilot (like a W/A/S/D press)
    setInput: (input) => {
      Object.assign(scriptedInput, input);
      if (input.throttle || input.steer) autopilotApi.cancelAutopilot();
    },
    stats: () => ({
      fps: getFps(),
      drawCalls: renderer.info.render.calls,
      triangles: renderer.info.render.triangles,
      quality,
      texturesIdle: texturesIdle(),
    }),
    waypoints: getWaypoints,
    game: getGame,
    wheelAngles: () => rover.wheelAngles,
    wheels: () => {
      const s = rover.steerAngles;
      return { steerFront: s.front, steerRear: s.rear, gapsM: rover.wheelGaps() };
    },
    ...panoApi,
    ...autopilotApi,
    ...factApi,
    setCamera,
  };
}
