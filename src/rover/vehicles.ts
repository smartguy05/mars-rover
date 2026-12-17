import type { RoverModel } from './model';

// Per-vehicle parameters: which model to build and the numbers the controller,
// follow camera, wheel dust, wheel tracks and the panorama baker need about
// it. A mission names its vehicle in mission.json (`vehicle`); everything that
// used to be a Perseverance constant is read from here. Perseverance's values
// are the previous constants, unchanged.
//
// This module only imports types: the model builders are dynamic imports, so
// each mission downloads only its own vehicle's code, and the controller can
// be bundled for Node (autopilot simulation) without pulling in a loader.

/** How the steered wheels are posed from the steering input. */
export type SteerMode =
  /** Front wheels turn to `input · maxAngle` (Perseverance). */
  | { kind: 'fixed'; maxAngle: number; damp: number }
  /**
   * Front and rear wheels turn in opposite directions (four-wheel steering) by
   * the angle that makes the turn the controller is actually driving: for a
   * wheelbase L, a yaw rate ω at speed v needs tan δ = ω·(L/2)/v at each end.
   * At a crawl (where that is undefined) the wheels follow the input instead.
   */
  | { kind: 'four-wheel'; maxAngle: number; damp: number };

export interface DriveParams {
  /** Top speed, m/s (the owner's arcade speed: 5 on every mission). */
  maxSpeed: number;
  wheelRadius: number;
  /** Half-extents of the wheel footprint (lateral, fore-aft), metres: where the pose samples the ground. */
  footX: number;
  footZ: number;
  /** How far the controller's position sits above the mean wheel-contact height, metres. */
  rideLift: number;
  steer: SteerMode;
  /**
   * Independent suspension: each wheel mount (RoverModel.suspension) moves up
   * or down by at most this much, metres, so all four wheels touch ground the
   * body's fitted plane cannot (a twisted surface, or the pose lagging behind
   * at speed). 0 = rigid (Perseverance).
   */
  suspensionTravelM: number;
}

export interface CameraParams {
  minDist: number;
  maxDist: number;
  /** Starting distance from the target point, metres. */
  dist: number;
  /** Target point above the rover's position, metres. */
  targetLift: number;
}

export interface DustParams {
  /** Wheel contact points relative to the rover: [lateral (right +), behind (rear +)], metres. */
  wheels: [number, number][];
  /**
   * Indices into `wheels` that throw a rooster tail at speed: a steep fan of
   * grains off the back of the tread, growing with speed (the LRV's rear
   * wheels). Empty = none.
   */
  roosterTail: number[];
}

export interface TrackParams {
  /** Rover centreline to wheel centre, metres. */
  halfGauge: number;
  treadHalfWidth: number;
  /** Imprint drawn in the track: Perseverance's curved grousers or the LRV's chevrons. */
  tread: 'grouser' | 'chevron';
}

/**
 * Where `bakeView({rover: true})` puts its eye. 'mast': the rover's own mast
 * camera (the top of the model). 'astronaut': a suited crew member's chest
 * camera, standing beside the vehicle (`side` metres to its left, `height`
 * above the ground), as the Apollo crews took their station panoramas.
 */
export type BakeEye = { kind: 'mast' } | { kind: 'astronaut'; side: number; height: number };

export interface VehicleSpec {
  id: string;
  drive: DriveParams;
  camera: CameraParams;
  dust: DustParams;
  tracks: TrackParams;
  bakeEye: BakeEye;
  /** Builds (or loads) the model; never rejects. `options` come from mission.json `vehicleOptions`. */
  load: (options?: VehicleOptions) => Promise<RoverModel>;
}

/**
 * Per-mission variations of a vehicle, mission.json `vehicleOptions`. For the LRV,
 * `omit` leaves equipment off that a mission's rover did not carry: "sep" (the
 * SEP receiver and its antenna) and "gravimeter" (the traverse gravimeter), both
 * Apollo 17 only. Perseverance takes none.
 */
export interface VehicleOptions {
  omit?: string[];
  /**
   * Optional fittings shown on this mission's LRV (Blender model nodes
   * `opt_<name>`, hidden unless listed): "fender_mended_RR" is Apollo 17's
   * right-rear fender extension made from maps, tape and clamps, which replaces
   * the original extension.
   */
  fit?: string[];
  /**
   * The LRV's crew: name tags and the mission patch on the suits, as named in
   * public/vehicles/crew/decals/ (nametag_<name>.webp, patch_<id>.webp).
   * Absent: the models keep the tags they were exported with.
   */
  crew?: { commander: string; lmp: string; patch: string };
  /** Load the lighter models (the Mobile preset); set by main.ts, not by mission.json. */
  light?: boolean;
}

export const PERSEVERANCE_DRIVE: DriveParams = {
  maxSpeed: 5, // arcade speed (real Perseverance tops out at 0.042 m/s)
  wheelRadius: 0.26,
  footX: 1.15,
  footZ: 1.15,
  rideLift: 0.26 * 0.4,
  steer: { kind: 'fixed', maxAngle: 0.45, damp: 8 },
  suspensionTravelM: 0,
};

export const PERSEVERANCE_CAMERA: CameraParams = { minDist: 4, maxDist: 25, dist: 9, targetLift: 2 };

export const PERSEVERANCE_DUST: DustParams = {
  wheels: [
    [-1.1, -1.2],
    [1.1, -1.2],
    [-1.1, 0],
    [1.1, 0],
    [-1.1, 1.2],
    [1.1, 1.2],
  ],
  roosterTail: [],
};

export const PERSEVERANCE_TRACKS: TrackParams = { halfGauge: 1.12, treadHalfWidth: 0.21, tread: 'grouser' };

/** Lunar Roving Vehicle: 3.1 m long, 2.29 m wheelbase, 1.83 m track, 0.82 m wire-mesh wheels 0.23 m wide. */
export const LRV_WHEELBASE_M = 2.29;
export const LRV_TRACK_M = 1.83;
export const LRV_WHEEL_RADIUS_M = 0.41;

export const LRV_DRIVE: DriveParams = {
  maxSpeed: 5, // the owner's decision; the real LRV did about 3.6 m/s (13 km/h) at best
  wheelRadius: LRV_WHEEL_RADIUS_M,
  footX: LRV_TRACK_M / 2,
  footZ: LRV_WHEELBASE_M / 2,
  rideLift: 0.1,
  steer: { kind: 'four-wheel', maxAngle: 0.8, damp: 10 },
  suspensionTravelM: 0.14,
};

const VEHICLES: Record<string, VehicleSpec> = {
  perseverance: {
    id: 'perseverance',
    drive: PERSEVERANCE_DRIVE,
    camera: PERSEVERANCE_CAMERA,
    dust: PERSEVERANCE_DUST,
    tracks: PERSEVERANCE_TRACKS,
    bakeEye: { kind: 'mast' },
    load: async () => {
      // NASA's GLB; the primitives rover stands in if it fails to load
      const glb = await import('./gltfModel')
        .then((m) => m.loadRoverGlb('/vehicles/perseverance.glb'))
        .catch(() => null);
      return glb ?? (await import('./model')).createRoverModel();
    },
  },
  lrv: {
    id: 'lrv',
    drive: LRV_DRIVE,
    camera: { minDist: 3, maxDist: 22, dist: 7, targetLift: 1.3 },
    dust: {
      wheels: [
        [-LRV_TRACK_M / 2, -LRV_WHEELBASE_M / 2],
        [LRV_TRACK_M / 2, -LRV_WHEELBASE_M / 2],
        [-LRV_TRACK_M / 2, LRV_WHEELBASE_M / 2],
        [LRV_TRACK_M / 2, LRV_WHEELBASE_M / 2],
      ],
      roosterTail: [2, 3],
    },
    tracks: { halfGauge: LRV_TRACK_M / 2, treadHalfWidth: 0.11, tread: 'chevron' },
    // Hasselblad on the chest bracket, ~1.45 m up, a few metres off the rover's left side
    bakeEye: { kind: 'astronaut', side: 3, height: 1.45 },
    load: async (options) => (await import('./lrvModel')).createLrvModel(options),
  },
};

/** The spec for a mission's `vehicle` id; unknown ids fall back to Perseverance (with a warning). */
export function vehicleSpec(id: string): VehicleSpec {
  const v = VEHICLES[id];
  if (v) return v;
  console.warn(`unknown vehicle "${id}", using perseverance`);
  return VEHICLES.perseverance;
}
