import * as THREE from 'three';
import { loadMeta, lonLatToWorld } from './world/coords';
import type { Mission } from './mission/config';
import { Wording, touchPrompt } from './mission/wording';
import { loadBody } from './bodies';
import { createPhotoProvider } from './waypoints/photoProvider';
import { RenderPipeline } from './render/pipeline';
import { installContextRecovery } from './render/contextRecovery';
import { loadQuality, nextQuality, switchQuality } from './settings';
import { WheelTracks } from './rover/tracks';
import { createPanoBaker } from './debug/panoBake';
import { Heightfield } from './terrain/heightfield';
import { ChunkedTerrain } from './terrain/chunkedTerrain';
import { Backdrop } from './terrain/backdrop';
import { RockField } from './terrain/rocks';
import { PebbleField } from './terrain/pebbles';
import { vehicleSpec } from './rover/vehicles';
import { RoverController, type RoverInput } from './rover/controller';
import { Autopilot } from './rover/autopilot';
import { FollowCamera } from './camera/followCamera';
import { Input } from './input';
import { installTestHooks } from './debug/testHooks';
import { loadWaypoints, nearestWaypoint, type Waypoint } from './waypoints/waypoints';
import { WaypointMarkers } from './waypoints/markers';
import { PhotoOverlay } from './waypoints/photoOverlay';
import { Panorama } from './waypoints/panorama';
import { GameState } from './game';
import { Hud } from './ui/hud';
import { Minimap } from './ui/minimap';
import { showStartScreen } from './ui/startScreen';
import { TouchControls, isTouchMode } from './ui/touchControls';
import { DustEmitter } from './rover/dust';
import type { FactCard } from './ui/factCard';
import type { Pickable } from './world/props';

const PHOTO_RADIUS_M = 30;
const VISIT_RADIUS_M = 10;
const SAVE_INTERVAL_S = 5;

const FIXED_DT = 1 / 60;
const AUTOPILOT_BUDGET_MS = 4; // route-planning work allowed per frame
const CLICK_DRAG_PX = 5; // a mouse press that moved further than this was a camera drag
const TAP_DRAG_PX = 12; // a finger wobbles more
const TAP_SPREAD_PX = [9, 18]; // a finger is imprecise: offset rays this far round the touch point

/** Starts the game for one mission (entry.ts loads this module and the mission config). */
export async function boot(mission: Mission): Promise<void> {
  const words = new Wording(mission.text, mission.time.unit);
  const status = (msg: string) => {
    const el = document.getElementById('loading-status');
    if (el) el.textContent = msg;
  };

  const [meta, body, photos] = await Promise.all([
    loadMeta(mission.asset('terrain/meta.json')),
    loadBody(mission.body),
    createPhotoProvider(mission.photos, mission.asset('data/photos.json')),
  ]);
  const field = await Heightfield.load(meta, mission.asset('terrain/height_full.png'), status);
  status(`building ${mission.title}…`);
  const surface = body.surface(mission);

  const quality = loadQuality();
  // antialiasing happens on the multisampled HDR target inside the pipeline
  const renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance' });
  renderer.setPixelRatio(Math.min(devicePixelRatio, quality.pixelRatioCap));
  renderer.setSize(innerWidth, innerHeight);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  document.getElementById('app')!.appendChild(renderer.domElement);

  const scene = new THREE.Scene();

  const terrain = new ChunkedTerrain(
    meta,
    field,
    surface,
    (cx, cy) => mission.asset(`terrain/tex/${cx}_${cy}.webp`),
    meta.far_tiles ? (gx, gy) => mission.asset(`terrain/${meta.far_tiles!.dir}/${gx}_${gy}.webp`) : null,
    quality.terrain ?? null,
  );
  scene.add(terrain.group);
  // distant surroundings, where the mission has them (scenery only, no physics)
  const backdrop = await Backdrop.load(meta, field, (f) => mission.asset(`terrain/${f}`), surface.terrain.liftGamma);
  if (backdrop) scene.add(backdrop.mesh);

  const rocks = new RockField(field, meta, surface.rocks);
  scene.add(rocks.group);

  const pebbles = new PebbleField(field, meta, surface.rocks);
  scene.add(pebbles.group);

  // vehicles are shared between missions (src/rover/vehicles.ts)
  const vehicle = vehicleSpec(mission.vehicle);
  const roverModel = await vehicle.load({ ...mission.vehicleOptions, light: quality.name === 'mobile' });
  scene.add(roverModel.root);

  const spawn = lonLatToWorld(meta, mission.spawn.lon, mission.spawn.lat);
  const rover = new RoverController(roverModel, field, meta, spawn.x, spawn.z, vehicle.drive);
  // compass azimuth (clockwise from north) -> game heading (counter-clockwise, 0 = north)
  if (mission.spawn.headingDeg !== undefined) rover.heading = -THREE.MathUtils.degToRad(mission.spawn.headingDeg);
  // speed mode (Konami code, keyboard only): 5x faster and airborne off rises; saved for every mission
  rover.gravity = surface.dust.gravity ?? 3.71;
  const SPEED_KEY = 'mars.speedMode';
  try { rover.speedMode = localStorage.getItem(SPEED_KEY) === '1'; } catch { /* storage blocked */ }
  const followCam = new FollowCamera(rover, field, renderer.domElement, vehicle.camera);
  if (followCam.camera.far !== surface.view.farM) {
    followCam.camera.far = surface.view.farM;
    followCam.camera.updateProjectionMatrix();
  }
  const { lighting } = body.createEnvironment(scene, renderer, followCam.camera, quality, mission);
  const pipeline = new RenderPipeline(renderer, scene, followCam.camera, quality, surface.gradeGlsl, surface.exposure);
  const tracks = quality.tracks ? new WheelTracks(field, vehicle.tracks) : null;
  if (tracks) scene.add(tracks.mesh);
  const input = new Input();
  const scripted: RoverInput = { throttle: 0, steer: 0 };

  terrain.loadTextures(spawn.x, spawn.z);

  // real mission waypoints + photo browser
  const waypoints = await loadWaypoints(meta, mission.asset('data/waypoints.json'));
  const markers = new WaypointMarkers(waypoints, field);
  scene.add(markers.group);
  // hardware left at the site (Apollo: the LM, the flag, the ALSEP), before the
  // material traversal below so its materials get the shadow cascades
  let props: THREE.Object3D | null = null;
  let propKeepOutM = new Map<string, number>();
  let propPickables: Pickable[] = [];
  if (mission.props) {
    const { loadProps } = await import('./world/props');
    const loaded = await loadProps(mission.asset(mission.props), field, waypoints, (lon, lat) => lonLatToWorld(meta, lon, lat), quality.name === 'mobile');
    if (loaded) {
      props = loaded.group;
      propKeepOutM = loaded.keepOutM;
      propPickables = loaded.pickables;
      scene.add(props);
    }
  }
  // hardware fact cards (Apollo): tap or click the LM, flag, ALSEP parts or the rover
  let factCard: FactCard | null = null;
  if (mission.facts) {
    try {
      const res = await fetch(mission.facts);
      if (res.ok && (res.headers.get('content-type') ?? '').includes('json')) {
        const { FactCard } = await import('./ui/factCard');
        factCard = new FactCard(await res.json(), mission.id);
      }
    } catch (err) {
      console.warn('fact cards unavailable', err);
    }
  }
  const factOpen = (): boolean => factCard?.isOpen === true;
  // spheres of the hardware that has a card, in world space; the rover's moves with it
  const hardware: Pickable[] = factCard ? propPickables.filter((p) => factCard!.has(p.kind)) : [];
  const roverPick: Pickable | null = factCard?.has('lrv') ? { kind: 'lrv', center: new THREE.Vector3(), radius: 2 } : null;
  if (roverPick) hardware.push(roverPick);
  const overlay = new PhotoOverlay(photos, words);
  const pano = new Panorama(
    field,
    photos,
    mission.asset('data/panos.json'),
    (rmc, half) => mission.asset(`pano/${rmc}_${half}.webp`),
    (w) => words.stop(words.t.panoCaption, w),
    words.t.panoBakedNote,
  );
  let nearby: Waypoint | null = null;
  let factHinted = false;
  let toastBusyUntil = 0;

  // mission progress, HUD, minimap, dust
  const game = new GameState(mission.saveKey, mission.time.start);
  if (new URLSearchParams(location.search).has('reset')) GameState.reset(mission.saveKey);
  await game.loadObjectives(mission.asset('data/objectives.json'), new Set(waypoints.map((w) => w.rmc)));
  const saved = game.load();
  if (saved) {
    rover.teleport(saved.x, saved.z);
    rover.heading = saved.heading;
    rover.odometerM = saved.odometerM;
    for (const rmc of game.visited) markers.markVisited(rmc);
  }
  // sync LODs to the actual start position synchronously, while the loading
  // screen is still up, so the player doesn't watch streamed-in pop-in
  terrain.primeLods(rover.position.x, rover.position.z);
  rocks.update(rover.position.x, rover.position.z);
  pebbles.update(rover.position.x, rover.position.z);
  // every lit material has to know about the shadow cascades
  scene.traverse((o) => {
    const mat = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
    if (!mat) return;
    for (const m of Array.isArray(mat) ? mat : [mat]) {
      if ((m as THREE.MeshStandardMaterial).isMeshStandardMaterial) lighting.setupMaterial(m);
    }
  });
  const wpByRmc = new Map(waypoints.map((w) => [w.rmc, w]));
  const hud = new Hud((rmc) => {
    const w = wpByRmc.get(rmc);
    return w ? { x: w.x, z: w.z } : null;
  }, mission.time.unit, words);
  // autopilot: click a waypoint (minimap dot or 3D marker) to drive there
  const autopilot = new Autopilot(field, meta, VISIT_RADIUS_M);
  const autoInput: RoverInput = { throttle: 0, steer: 0 };
  const stopLabel = (w: Waypoint) => words.stop(words.t.autopilotStop, w);
  autopilot.onEnd = (result, target) => {
    if (result === 'no-route') hud.showToast(`No route to ${target.label}`, 'every way there is too steep for the rover');
    else if (result === 'stuck') hud.showToast('Autopilot gave up', `the rover could not make progress toward ${target.label}`);
  };
  const driveTo = (rmc: string): boolean => {
    const w = wpByRmc.get(rmc);
    // input.enabled is false while the start screen, the photo browser or a
    // panorama is up — including while a panorama is still loading, when
    // pano.isOpen is not yet true (a drive started then kept running under it)
    if (!w || !input.enabled || overlay.isOpen || pano.isOpen || factOpen()) return false;
    // a prop standing on the stop (the LM): stop with the vehicle's nose a metre and a half short of it
    const keepOut = propKeepOutM.get(rmc);
    const arriveM = keepOut ? keepOut + vehicle.drive.footZ + 1.5 : undefined;
    autopilot.start({ rmc, label: stopLabel(w), x: w.x, z: w.z, arriveM }, rover.position.x, rover.position.z);
    return true;
  };
  input.onKey('escape', () => autopilot.cancel());
  input.onKonami(() => {
    rover.speedMode = !rover.speedMode;
    try { localStorage.setItem(SPEED_KEY, rover.speedMode ? '1' : '0'); } catch { /* storage blocked */ }
    hud.showToast(rover.speedMode ? '🚀 Speed mode on' : 'Speed mode off',
      rover.speedMode ? '5× top speed — hit a rise fast to get air (Konami code again to turn it off)' : 'back to the real top speed');
  });
  for (const k of ['w', 'a', 's', 'd', 'arrowup', 'arrowdown', 'arrowleft', 'arrowright']) {
    input.onKey(k, () => {
      if (input.enabled) autopilot.cancel();
    });
  }
  const openFact = (kind: string): boolean => {
    if (!factCard || !factCard.has(kind) || !input.enabled || overlay.isOpen || pano.isOpen) return false;
    autopilot.cancel();
    if (!factCard.open(kind, () => (input.enabled = true))) return false;
    input.enabled = false;
    return true;
  };
  {
    // 3D marker pick: one raycast on a press and release that did not move
    // (a camera drag does not pick, and neither does a pinch or a second finger)
    const canvas = renderer.domElement;
    const raycaster = new THREE.Raycaster();
    const presses = new Map<number, { x: number; y: number; type: string }>();
    let multi = false;
    const aim = (x: number, y: number): void => {
      const rect = canvas.getBoundingClientRect();
      const ndc = new THREE.Vector2(((x - rect.left) / rect.width) * 2 - 1, -((y - rect.top) / rect.height) * 2 + 1);
      raycaster.setFromCamera(ndc, followCam.camera);
    };
    const markerAt = (x: number, y: number): string | null => {
      aim(x, y);
      return markers.pick(raycaster);
    };
    const sphere = new THREE.Sphere();
    const hitPoint = new THREE.Vector3();
    /**
     * The hardware under the ray: nearest entry point along it within 80 m. Where one
     * item's sphere holds another's centre (a footpad's panel inside the LM's sphere)
     * the inner one wins, so the LM's big sphere never hides what stands in it.
     */
    const factAt = (x: number, y: number): string | null => {
      if (!hardware.length) return null;
      aim(x, y);
      if (roverPick) roverPick.center.set(rover.position.x, rover.position.y + 1, rover.position.z);
      const hits: { p: Pickable; t: number }[] = [];
      for (const p of hardware) {
        sphere.set(p.center, p.radius);
        if (!raycaster.ray.intersectSphere(sphere, hitPoint)) continue;
        const t = hitPoint.distanceTo(raycaster.ray.origin);
        if (t <= 80) hits.push({ p, t });
      }
      const outer = (h: { p: Pickable }) => hits.some((o) => o.p !== h.p && o.p.radius < h.p.radius && o.p.center.distanceTo(h.p.center) < h.p.radius);
      const open = hits.filter((h) => !outer(h));
      open.sort((a, b) => a.t - b.t);
      return open[0]?.p.kind ?? null;
    };
    /** the centre ray, then (touch) rings of rays round it */
    const probe = <T,>(x: number, y: number, touch: boolean, at: (x: number, y: number) => T | null): T | null => {
      let hit = at(x, y);
      if (!hit && touch) {
        for (const r of TAP_SPREAD_PX) {
          for (let i = 0; i < 6 && !hit; i++) {
            const a = (i / 6) * Math.PI * 2;
            hit = at(x + Math.cos(a) * r, y + Math.sin(a) * r);
          }
          if (hit) break;
        }
      }
      return hit;
    };
    canvas.addEventListener('pointerdown', (e) => {
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (presses.size > 0) multi = true;
      presses.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
    });
    canvas.addEventListener('pointercancel', (e) => {
      presses.delete(e.pointerId);
      if (presses.size === 0) multi = false;
    });
    canvas.addEventListener('pointerup', (e) => {
      const d = presses.get(e.pointerId);
      presses.delete(e.pointerId);
      const tainted = multi;
      if (presses.size === 0) multi = false;
      if (!d || tainted) return;
      const touch = d.type !== 'mouse';
      if (Math.hypot(e.clientX - d.x, e.clientY - d.y) > (touch ? TAP_DRAG_PX : CLICK_DRAG_PX)) return;
      if (!input.enabled || overlay.isOpen || pano.isOpen || factOpen()) return;
      // a waypoint marker keeps priority over hardware behind it
      const rmc = probe(e.clientX, e.clientY, touch, markerAt);
      if (rmc) {
        driveTo(rmc);
        return;
      }
      const kind = probe(e.clientX, e.clientY, touch, factAt);
      if (kind) openFact(kind);
    });
    // desktop: a pointer cursor over hardware that has a card
    if (hardware.length) {
      let lastMove = 0;
      canvas.addEventListener('pointermove', (e) => {
        if (e.pointerType !== 'mouse' || e.buttons) return;
        const now = performance.now();
        if (now - lastMove < 80) return;
        lastMove = now;
        canvas.style.cursor = input.enabled && !factOpen() && factAt(e.clientX, e.clientY) ? 'pointer' : '';
      });
    }
  }

  const teleportTo = (x: number, z: number): void => {
    autopilot.cancel();
    rover.teleport(x, z);
    tracks?.lift();
    followCam.snap();
    terrain.primeLods(x, z); // one synchronous hitch beats seconds of budgeted LOD pop-in
    terrain.loadTextures(x, z); // re-prioritize any still-queued texture loads
    rocks.update(x, z);
    pebbles.update(x, z);
    game.save(x, z, rover.heading, rover.odometerM);
  };
  const minimap = new Minimap(
    meta,
    waypoints,
    { heightMini: mission.asset('terrain/height_mini.png'), traverse: mission.asset('data/traverse.json') },
    teleportTo,
    (rmc) => {
      if (input.enabled) driveTo(rmc);
    },
    surface.view.minimapFilter,
  );
  minimap.stopName = stopLabel;
  // mark the stops with a panorama where they are the exception (the Apollo
  // missions); on Jezero nearly every waypoint has one
  if (photos.positioned === false) minimap.panoStops = (rmc) => pano.hasBaked(rmc);
  const dust = new DustEmitter(surface.dust, (x, z) => field.heightAt(x, z), vehicle.dust);
  // ballistic grains fly in real time; Mars's puffs keep their per-frame step
  const dustRealTime = surface.dust.mode === 'ballistic';
  scene.add(dust.points);
  let saveTimer = 0;

  const prompt = document.createElement('div');
  prompt.id = 'prompt';
  prompt.style.cssText =
    'position:fixed;bottom:9%;left:50%;transform:translateX(-50%);z-index:20;' +
    'background:rgba(20,14,10,.82);color:#ffc98a;border:1px solid #ffc98a55;border-radius:8px;' +
    'padding:9px 18px;font:14px system-ui,sans-serif;display:none;pointer-events:none;';
  prompt.className = 'game-prompt';
  document.body.appendChild(prompt);

  // a stop the provider knows has no photos and that has no baked panorama (never true on Mars,
  // whose provider can't tell without asking the API): the prompt says so up front
  const nothingToShow = (wp: Waypoint): boolean => photos.hasPhotos?.(wp) === false && !pano.hasBaked(wp.rmc);
  // a stop where F cannot open anything: no baked panorama, and photos without pointing (Apollo)
  const noPanorama = (wp: Waypoint): boolean => photos.positioned === false && !pano.hasBaked(wp.rmc);

  const openPanorama = async (wp: Waypoint): Promise<boolean> => {
    if (pano.isOpen) return true;
    autopilot.cancel();
    input.enabled = false;
    const ok = await pano.open(wp, () => (input.enabled = true));
    if (!ok) {
      input.enabled = true;
      hud.showToast(words.t.noPanorama, words.t.noPanoramaSub);
    }
    return ok;
  };

  const openPhotos = (wp: Waypoint): void => {
    autopilot.cancel();
    input.enabled = false;
    // no "View panorama" button where the mission knows there is nothing to show
    overlay.open(wp, () => (input.enabled = true), nothingToShow(wp) || noPanorama(wp) ? undefined : () => void openPanorama(wp));
  };
  input.onKey('e', () => {
    if (overlay.isOpen || pano.isOpen || factOpen() || !nearby) return;
    openPhotos(nearby);
  });

  // the HUD's objective list: the same actions for any stop, at any distance
  {
    const idle = (): boolean => input.enabled && !overlay.isOpen && !pano.isOpen && !factOpen();
    hud.actions = {
      jump: (rmc) => {
        const w = wpByRmc.get(rmc);
        if (!w || !idle()) return;
        let x = w.x;
        let z = w.z;
        // a prop on the stop (the LM): land at the autopilot's stopping distance, on the rover's side of it
        const keepOut = propKeepOutM.get(rmc);
        if (keepOut) {
          const r = keepOut + vehicle.drive.footZ + 1.5;
          let dx = rover.position.x - w.x;
          let dz = rover.position.z - w.z;
          const len = Math.hypot(dx, dz);
          if (len < 1e-3) { dx = 0; dz = 1; } else { dx /= len; dz /= len; }
          x += dx * r;
          z += dz * r;
        }
        teleportTo(x, z);
      },
      drive: (rmc) => void driveTo(rmc),
      photos: (rmc) => {
        const w = wpByRmc.get(rmc);
        if (w && idle()) openPhotos(w);
      },
      panorama: (rmc) => {
        const w = wpByRmc.get(rmc);
        if (w && idle()) void openPanorama(w);
      },
      available: (rmc) => {
        const w = wpByRmc.get(rmc);
        if (!w) return { photos: false, pano: false };
        return {
          photos: !(photos.hasPhotos?.(w) === false && !pano.hasBaked(rmc)),
          pano: !nothingToShow(w) && !noPanorama(w),
        };
      },
    };
  }

  input.onKey('g', () => {
    if (overlay.isOpen || pano.isOpen || factOpen()) return;
    game.save(rover.position.x, rover.position.z, rover.heading, rover.odometerM);
    switchQuality(nextQuality(quality.name));
  });

  input.onKey('f', () => {
    if (!overlay.isOpen && !pano.isOpen && !factOpen() && nearby) void openPanorama(nearby);
  });

  const touch = new TouchControls(input, {
    active: () => input.enabled && !overlay.isOpen && !pano.isOpen && !factOpen(),
    canPhotos: () => nearby !== null,
    canPanorama: () => nearby !== null && !nothingToShow(nearby) && !noPanorama(nearby),
    autopilotActive: () => autopilot.active,
    qualityName: quality.name,
  });

  // fps tracking for the test hooks
  let fps = 60;
  let lastFrame = performance.now();

  installTestHooks(rover, (x, z) => {
    autopilot.cancel();
    rover.teleport(x, z);
  }, field, renderer, scripted, () => fps, quality.name, () => terrain.texturesIdle, () =>
    waypoints.map((w) => ({ rmc: w.rmc, sol: w.sol, x: w.x, z: w.z, note: w.note })),
  () => ({
    points: game.points,
    sol: game.sol,
    visited: game.visited.size,
    objective: game.currentObjective?.name ?? null,
  }), {
    pano: () => ({ open: pano.isOpen, baked: pano.baked, frames: pano.frames(), lookAz: pano.look().azDeg, lookEl: pano.look().elDeg, fov: 0 }),
    openPano: (rmc) => {
      const wp = rmc ? wpByRmc.get(rmc) : nearby ?? undefined;
      return wp ? openPanorama(wp) : Promise.resolve(false);
    },
    closePano: () => pano.close(),
    setPanoLook: (azDeg, elDeg) => pano.setLook(azDeg, elDeg),
    bakeView: createPanoBaker({
      renderer,
      scene,
      place: (x, z, heading) => {
        rover.heading = heading;
        teleportTo(x, z);
      },
      ready: () => terrain.texturesIdle,
      groundAt: (x, z) => field.heightAt(x, z),
      light: () => lighting.update(followCam.camera, rover.position),
      hide: [markers.group, dust.points, ...(tracks ? [tracks.mesh] : [])],
      props,
      roverRoot: roverModel.root,
      bakeEye: vehicle.bakeEye,
      skyAlpha: lighting.skyAlpha,
      gradeGlsl: surface.gradeGlsl,
      exposure: surface.exposure,
      farM: surface.view.farM,
    }),
    dust: () => ({ live: dust.live, maxHeightM: dust.maxHeight() }),
  }, {
    driveTo: (rmc) => {
      // the scripted input would otherwise be added to (and cancel) the drive
      scripted.throttle = 0;
      scripted.steer = 0;
      return driveTo(rmc);
    },
    autopilot: () => ({
      active: autopilot.active,
      state: autopilot.state,
      target: autopilot.target?.rmc ?? null,
      remainingM: autopilot.active ? autopilot.remainingM(rover.position.x, rover.position.z) : 0,
      routeM: autopilot.routeM,
      route: autopilot.route ? autopilot.route.map((p) => ({ x: p.x, z: p.z })) : null,
      lastResult: autopilot.lastResult,
      search: { ...autopilot.lastSearch },
    }),
    cancelAutopilot: () => autopilot.cancel(),
  }, {
    pickables: () => {
      if (roverPick) roverPick.center.set(rover.position.x, rover.position.y + 1, rover.position.z);
      return hardware.map((p) => ({ kind: p.kind, x: p.center.x, y: p.center.y, z: p.center.z, radius: p.radius }));
    },
    openFact,
    closeFact: () => factCard?.close(),
    fact: () => factCard?.kind ?? null,
  }, (o) =>
    followCam.setOrbit(o && {
      yawOffset: THREE.MathUtils.degToRad(o.yawDeg),
      pitch: THREE.MathUtils.degToRad(o.pitchDeg),
      dist: o.dist,
    }),
  );

  addEventListener('resize', () => {
    followCam.resize();
    pipeline.setSize(innerWidth, innerHeight);
    pano.resize();
  });

  installContextRecovery(renderer.domElement, {
    save: () => game.save(rover.position.x, rover.position.z, rover.heading, rover.odometerM),
    quality: quality.name,
  });

  let accumulator = 0;
  let last = performance.now();

  renderer.setAnimationLoop(() => {
    const now = performance.now();
    fps += (1000 / Math.max(1, now - lastFrame) - fps) * 0.05;
    lastFrame = now;
    const frameDt = Math.min(0.25, (now - last) / 1000);
    accumulator += frameDt;
    last = now;

    autopilot.tick(AUTOPILOT_BUDGET_MS);
    while (accumulator >= FIXED_DT) {
      // a held drive key (or scripted input) takes the wheel back
      if (autopilot.active && (input.throttle || input.steer || scripted.throttle || scripted.steer)) autopilot.cancel();
      if (autopilot.active) {
        autopilot.drive(rover.position.x, rover.position.z, rover.heading, rover.speed, FIXED_DT, autoInput);
        rover.input.throttle = autoInput.throttle;
        rover.input.steer = autoInput.steer;
      } else {
        rover.input.throttle = THREE.MathUtils.clamp(input.throttle + scripted.throttle, -1, 1);
        rover.input.steer = THREE.MathUtils.clamp(input.steer + scripted.steer, -1, 1);
      }
      rover.autopilotActive = autopilot.active;
      rover.update(FIXED_DT);
      followCam.update(FIXED_DT);
      accumulator -= FIXED_DT;
    }

    terrain.update(rover.position.x, rover.position.z);
    rocks.update(rover.position.x, rover.position.z);
    pebbles.update(rover.position.x, rover.position.z);
    markers.update(now / 1000, rover.position.x, rover.position.z);
    // no wheel dust or tracks in the air
    dust.update(dustRealTime ? frameDt : FIXED_DT, rover.position, rover.heading, rover.airborne ? 0 : rover.speed);
    if (rover.airborne) tracks?.lift();
    else tracks?.update(rover.position.x, rover.position.z, rover.heading);
    rover.landedImpact = 0;

    nearby = nearestWaypoint(waypoints, rover.position.x, rover.position.z, PHOTO_RADIUS_M);
    if (nearby && !overlay.isOpen && !pano.isOpen) {
      const tpl = nothingToShow(nearby) ? words.t.promptEmpty : noPanorama(nearby) ? words.t.promptPhotosOnly : words.t.prompt;
      // on a touch screen the buttons carry the key hints
      const html = isTouchMode() ? touchPrompt(words.stop(tpl, nearby)) : words.stop(tpl, nearby);
      prompt.innerHTML = html;
      prompt.style.display = 'block';
    } else {
      prompt.style.display = 'none';
    }

    // first-visit awards — every unvisited waypoint inside the radius
    for (const w of waypoints) {
      const d2 = (w.x - rover.position.x) ** 2 + (w.z - rover.position.z) ** 2;
      if (d2 > VISIT_RADIUS_M * VISIT_RADIUS_M || game.visited.has(w.rmc)) continue;
      const res = game.visit(w);
      if (!res.first) continue;
      markers.markVisited(w.rmc);
      if (res.objective) {
        hud.showToast(`⭐ ${res.objective.name} — +${res.gained} science pts`, res.objective.blurb);
      } else {
        hud.showToast(words.stop(words.t.visitToast, w, { pts: res.gained }), words.stop(words.t.visitToastSub, w));
      }
      toastBusyUntil = now + 4600;
      game.save(rover.position.x, rover.position.z, rover.heading, rover.odometerM);
    }

    // once per session: say that the hardware can be tapped, when the rover first comes near some
    if (!factHinted && hardware.length && now > toastBusyUntil && input.enabled) {
      for (const p of hardware) {
        if (p === roverPick) continue;
        const dx = p.center.x - rover.position.x;
        const dz = p.center.z - rover.position.z;
        if (Math.hypot(dx, dz) - p.radius < 15) {
          factHinted = true;
          hud.showToast(words.t.factHint, words.t.factHintSub);
          break;
        }
      }
    }

    hud.update(game, rover.position.x, rover.position.z, rover.heading, rover.odometerM,
      nearby?.distTotalM ?? null);
    hud.setAutopilot(
      autopilot.active ? autopilot.target!.label : null,
      autopilot.remainingM(rover.position.x, rover.position.z),
      autopilot.state === 'planning',
    );
    touch.update();
    minimap.draw(rover.position.x, rover.position.z, rover.heading, game, autopilot.route);

    saveTimer += FIXED_DT;
    if (saveTimer > SAVE_INTERVAL_S) {
      saveTimer = 0;
      game.save(rover.position.x, rover.position.z, rover.heading, rover.odometerM);
    }

    const cam = pano.isOpen ? pano.camera : followCam.camera;
    lighting.update(cam, rover.position);
    pano.update();
    if (pano.baked) {
      pano.renderBaked(renderer);
    } else {
      pipeline.render(cam);
      pano.renderOverlay();
    }
  });

  document.getElementById('loading')?.classList.add('hidden');
  if (!new URLSearchParams(location.search).has('test')) {
    input.enabled = false;
    showStartScreen(quality.name, mission.start, () => (input.enabled = true), photos.controlsHint, {
      panorama: words.t.startPanorama,
      click: words.t.startClick,
    });
  }
}
