# Future enhancements

Things decided as "later" while building the missions in `docs/missions-plan.md`.
Nothing here is built yet, beyond the parts listed under "What already supports it". Facts marked *(check)* are from memory and were not
verified against a source.

## Walking missions: Apollo 11, 12 and 14

The three landings without a rover. The owner's decision during planning:
not built with the rover missions, but the design stays open for them.

### What each mission would be

| Mission | Site | Moonwalks | Reach from the LM | Notable stops |
|---|---|---|---|---|
| Apollo 11 | Tranquility Base | 1 | ~60 m *(check)* | LM Eagle, flag, EASEP (seismometer, laser reflector), Little West crater |
| Apollo 12 | Ocean of Storms | 2 | ~400 m *(check)* | LM Intrepid, ALSEP, Surveyor 3 inside Surveyor crater, Head, Bench, Sharp and Halo craters |
| Apollo 14 | Fra Mauro | 2 | ~1.3 km *(check)* | LM Antares, ALSEP, the climb toward Cone crater (they stopped just short of the rim), Saddle Rock, Weird Rock; the crew pulled a two-wheeled hand cart (MET) |

The play areas are far smaller than the rover missions' (Apollo 11's whole
moonwalk fits in one 256 m terrain chunk), so close-range detail matters more
than distance views.

### What already supports it

- A mission is a folder under `public/missions/<id>/` plus a card in
  `public/missions/index.json`; nothing else lists missions.
- Terrain, stops, photographs and panoramas each have a mission-generic tool
  driven by tables in `tools/missions/<id>*`: `preprocess.sh`,
  `apollo_stops.py`, `apollo_photos.py`, `apollo_pano_align.py` /
  `apollo_pano_stitch.py`. Apollo 15 and 16 were added this way without
  changing Apollo 17's outputs.
- `mission.vehicle` picks a `VehicleSpec` in `src/rover/vehicles.ts` (model
  loader, drive numbers, camera distances, dust, tracks, panorama eye). An
  on-foot astronaut is meant to be another entry there.
- Props (`src/world/props.ts`) already place the LM, flag and ALSEP with a
  per-mission experiment list, from Blender models (`public/props/lm.glb`,
  `alsep.glb`; `tools/models/run_lm.sh`, `run_alsep.sh`), each with `opt_`
  parts for per-mission differences, and a fact card per item
  (`public/props/facts.json`). Apollo 11-14's hardware (EASEP, the 100-cube
  retroreflectors, Apollo 14's active seismic set) is not in the library yet.
- The LRV crew are Blender models built by separate builders with poses as
  data (`POSES` in `tools/models/astronaut.py`, a rough `stand` pose
  included), so an on-foot astronaut can start from them. The Moon look, wording templates (`text` in
  `mission.json`), EVA clock and static photo provider carry over as they are.

### What has to be built

1. **An on-foot avatar.** A suited astronaut model with a walk or hop cycle,
   behind the `RoverModel` contract or a sibling of it. `controller.ts` fits a
   four-wheel footprint to the ground and cannot turn at standstill; walking
   needs a point pose, turning in place and a much lower top speed (a loping
   astronaut made roughly 1–1.5 m/s *(check)*). Decide whether the player may
   keep 5 m/s as on the rover missions, as was decided for the LRV.
2. **Footprints instead of wheel tracks.** `VehicleSpec.tracks` is required
   today and `tracks.ts` draws two continuous treads; it needs a footprint
   mode or to become optional. Wheel dust and the rooster tail likewise:
   small kicks of dust per step.
3. **Camera and panorama eye.** Follow-camera distances for a 2 m figure;
   `bakeEye` at the avatar's own chest camera rather than 3 m off a rover's
   side.
4. **Autopilot.** Its stall recovery (back up 2.5 s) and its stopping
   distances assume a vehicle that cannot pivot; check them with the new
   controller in `tools/sim_legs.mjs`.
5. **Second astronaut.** The rover missions seat both crew on the LRV. On foot
   the other crewman is either absent, a static figure at the LM, or a
   follower. Owner's choice.
6. **New props.** Apollo 11's EASEP and TV camera on its stand, Apollo 12's
   Surveyor 3 spacecraft and S-band dish, Apollo 14's hand cart (towed by the
   avatar or parked) and S-band dish.
7. **Close-range ground.** With stops metres apart, the 2 m heights and
   0.5 m imagery are coarse; the detail layer, rocks and pebbles carry the
   view. Consider smaller terrain chunks or a denser rock scatter for these
   missions.
8. **Scale of the UI.** The 10 m visit radius, 30 m prompt radius and the
   minimap's zoom were set for kilometre traverses; several Apollo 11 stops
   would fall inside one visit radius.

### To check first (as was done for each rover mission)

- Which LROC NAC DTM products exist for the three sites, their resolution,
  coverage and sun angles (one listing of
  `LROLRC_2001/DATA/SDP/NAC_DTM/` with the site's prefix on
  `pds.mcp.nasa.gov`; do not crawl the bucket, it rate-limits for an hour).
  Without a NAC DTM a site has only the 100 m WAC heights, which is too
  coarse to walk on.
- Hardware positions in LROC's anthropogenic-objects table (already cached
  for the other missions) and the georeference offset on each descent stage.
- The Apollo Lunar Surface Journal's traverse maps and image libraries for
  the three missions (`apollojournals.org/alsj/a11/`, `a12/`, `a14/`), and
  whether station pans exist. Apollo 11 has few; Apollo 12's and 14's
  cameras and magazines differ from the J missions'.
- Network access: the hosts used so far are already allowed in the cloud
  environment.

### Suggested order

Apollo 14 first (longest traverse, closest to the existing missions, needs
the avatar but little else), then Apollo 12 (Surveyor 3), then Apollo 11
(smallest area, most dependent on close-range detail and on the UI scale
changes).

## Known open items on the built missions

Carried from the build's verification reports; see `CLAUDE.md` for detail.

- Props have no collision; the rover drives through the LM on the way
  elsewhere.
- Panoramas: only some stops with a crew pan are published (Apollo 17 four,
  Apollo 15 three); the others were withdrawn for seams, glare or gaps. The
  published ones have small flaws listed in `CLAUDE.md`. Fill shadows follow
  the orbital imagery's sun, not the moonwalk's.
- Apollo 15: distant ground renders brighter than near ground at grazing view
  angles; cause not found.
- Frame rates on a real GPU have not been measured (the test browser has
  none).
- The rover exceeds its top speed by about a quarter downhill.
- The autopilot's HUD line overlaps the minimap in windows about 800 px wide.
