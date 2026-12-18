# Plan: mission select + Apollo Moon missions

## Context

The game today is a single mission (Perseverance in Jezero Crater). The owner wants Apollo rover missions added, a landing page to choose a mission, and only the chosen mission downloaded. The Mars game must not regress; it becomes mission 1.

Starting point: pull request `smartguy05/mars-rover#1` is **merged**; branch `claude/dreamy-mayer-andgq7` sits on that merge commit. All work goes on this branch.

### Owner decisions (asked this session)

| Question | Decision |
|---|---|
| Missions | Apollo 17 first, then 15, then 16 |
| Area | Full traverse area (about 12 × 7 km for Apollo 17) |
| Panoramas | Stitch our own from raw Hasselblad frames |
| Speed | Same as Mars: 5 m/s |
| Astronauts | Two seated figures on the rover |
| Walking missions (11, 12, 14) | Not built now; keep the design open and list as a later phase |
| Size budget | None |
| Hosting | Domain root; absolute paths stay |

### Verified this session (LROC product pages on `data.lroc.im-ldi.com`)

- Apollo 17 terrain exists as GeoTIFF. The site **mosaic is only 5 m/px** elevation with a 1.2 m orthophoto (lon 29.91–31.66, lat 19.39–21.30, about 53 × 58 km).
- Component strips `NAC_DTM_APOLLO17_1`, `_2`, `_5`, `_6` are **2 m elevation with 0.6 m orthophotos** and together span lon 30.40–30.99 without gaps, which covers every station. Strips `_10`/`_11` are 3 m / 1.0 m.
- Each strip has two orthophotos (left/right image of the stereo pair), so there is a choice of sun angle per strip.
- The files themselves are on `pds.lroc.im-ldi.com`, which redirects to `pds.mcp.nasa.gov` (reachable since phase 3's rebuild; see CLAUDE.md "Apollo 17 terrain" for the direct file URLs). The Apollo Lunar Surface Journal has moved to `apollojournals.org` (reachable since phase 4).

### Not verified (check at the start of the phase that needs it)

GDAL range-request (`/vsicurl`) support on the LROC host; the strips' projection and centre latitude; station coordinates; a host for full-resolution Hasselblad scans; whether NASA publishes a usable lunar rover model.

Hosts to request with `update_environment` when needed: `pds.lroc.im-ldi.com` (phase 3), `apollojournals.org` (phases 4 and 6), one scan archive host chosen in phase 6.

## Design

### Layout

```
public/missions/index.json            id, title, blurb, thumbnail, size, body
public/missions/jezero/mission.json
public/missions/jezero/terrain/…      (git mv from public/assets/terrain)
public/missions/jezero/data/…         (git mv from public/data)
public/missions/jezero/pano/…         (git mv from public/assets/pano)
public/missions/apollo17/…            same shape
public/vehicles/perseverance.glb, lrv…  shared between missions
public/assets/draco/                  unchanged
```

### Mission config — new `src/mission/config.ts`

`Mission` type loaded from `mission.json`: `id`, `title`, `body` (`mars` | `moon`), `spawn` lon/lat, `sun` azimuth/elevation, `vehicle`, `time` (unit label such as `SOL` or `EVA`, start value), `photos` provider (`mars-raw-api` | `static`), `saveKey`, `credits`, start-screen text. Exposes `asset(path)` → `/missions/<id>/<path>`. Passed down from `boot()`; no module reads a fixed path.

- Jezero keeps `saveKey: "mars-save-v1"` so existing saves survive. Quality key stays global.
- `src/world/coords.ts`: radius and standard parallel come from `meta.json` (`radius_m`, `lat_ts_deg`), defaulting to today's Mars values so Jezero's `meta.json` is untouched. `tools/compute_bbox.mjs` mirrors this.

### Entry and lazy loading

- `index.html` → new `src/entry.ts` (no Three.js import). Reads `?mission`.
  - None and no `?test`: `import('./landing/landing')` — plain DOM cards from `missions/index.json`; a click navigates to `?mission=<id>`.
  - Otherwise (`?test` alone defaults to `jezero`): `import('./main')` then `boot(mission)`. Vite splits this chunk automatically.
- `src/main.ts`: `boot()` takes the mission; spawn, loading text and the vehicle come from it. Body code is a second dynamic import: `src/bodies/mars.ts` (wraps today's `atmosphere.ts` + `sky.ts` unchanged) or `src/bodies/moon.ts`.
- Switching missions is a page navigation, as quality switching already is. A "missions" link is added to the start screen.

### Body profile — the interface both bodies implement

`createEnvironment(scene, renderer, camera, quality, mission)` returns today's `Lighting` object (`src/world/sky.ts`) plus a `SurfaceProfile` consumed by terrain and rover code:

- terrain detail: brightness lift, stone tints, ripples on/off (`src/terrain/detailLayer.ts`)
- rock palette and dust colour (`src/terrain/rockMaterial.ts`), rock density (`rocks.ts`, `pebbles.ts`)
- colour grade (`src/render/pipeline.ts`)
- dust behaviour (`src/rover/dust.ts`): Mars = current puffs; Moon = grey, ballistic arcs at 1.62 m/s², no lingering
- view distances and LOD radii (`src/terrain/chunkedTerrain.ts`)

Mars values are today's constants moved verbatim.

`src/bodies/moon.ts`: black background, **no** `installAtmosphere()` and no `scene.fog`, star points and an Earth disc at the correct sky position for the site, one white sun at higher intensity, weak grey ambient from a ground-bounce environment map, same shadow-cascade code path.

Consequences of no fog, handled in phase 2: LOD pops and rock/pebble fade rings become visible, and the massifs must be seen from across the valley. Longer LOD radii for the Moon, a distance fade on rocks by alpha/scale rather than fog, and a coarse **backdrop mesh** from the 5 m mosaic for the mountains outside the playable area. The grid grows from 216 to about 1,300 chunks; check `stats().drawCalls` and add a coarser far LOD or merged far tiles if it climbs.

### Waypoints, time, photos

- `Waypoint` keeps `rmc` as a generic stop id and `sol` as a generic ordering number; adds optional `label` and `timeLabel`. HUD, prompt and toasts (`src/ui/hud.ts`, `src/main.ts`) take wording from the mission's `time` block.
- New `PhotoProvider` interface. Mars = existing `src/waypoints/photosApi.ts`. Apollo = `StaticPhotoProvider` reading `data/photos.json` (per station: frame id, caption, self-hosted image). Self-hosted public-domain scans have no CORS problem. `photoOverlay.ts` takes a provider.
- `panorama.ts` needs only the path prefix; the baked format (6144×3072, east/west halves, north at u=0) is reused.

### Vehicle

`src/rover/model.ts` already defines the `RoverModel` contract (`root`, `wheels`, `frontWheels`, `wheelSpinSign`). Add `src/rover/vehicles.ts` mapping `mission.vehicle` to a loader plus controller parameters (footprint, wheel radius, speed) that are constants in `controller.ts` today.

Lunar rover: procedural model in `src/rover/lrvModel.ts` in the style of `model.ts` (frame, four mesh wheels with fenders, seats, umbrella antenna, camera, two seated suited figures), four-wheel steering. If a suitably licensed NASA model turns up it can replace this behind the same contract. `splitWheels()` stays Perseverance-only.

Walking missions later: an on-foot avatar is another entry in `vehicles.ts`; nothing else assumes wheels except `tracks.ts`, which becomes optional per vehicle.

### Autopilot: click a waypoint, watch the drive (owner request, all missions)

- **Trigger.** Clicking a waypoint dot on the minimap (`src/ui/minimap.ts`, hit-test within a few pixels) or a waypoint marker in the 3D view (`src/waypoints/markers.ts`, one raycast on click, ignored after a camera drag) starts an automatic drive to it. A minimap click away from any dot keeps today's teleport.
- **Route.** New `src/rover/autopilot.ts`: A* over a coarse grid (about 8 m cells) sampled from `Heightfield.gradientAt()`, with cost rising with slope and cells steeper than the controller's traction limit (`SLOPE_FADE` in `src/rover/controller.ts`) blocked, so the rover goes around crater walls instead of stalling. Path is smoothed, then followed by pure-pursuit steering that writes the same `RoverInput` the keyboard does — the controller is untouched, so speed, pose and wheel animation behave exactly as in manual driving.
- **Behaviour.** Slows for turns and on arrival; stops inside the visit radius so the normal award and the E/F prompt appear. Any W/A/S/D press, Esc, or opening photos cancels. The camera stays free to orbit and zoom. HUD shows "Autopilot → <stop> · distance · Esc to cancel"; the minimap draws the planned route. If no route exists, a toast says so.
- **Test hooks.** `__mars.driveTo(rmc)`, `__mars.autopilot()` (`active`, `target`, `remainingM`), `__mars.cancelAutopilot()`.

## Phases

Each phase ends with `npx tsc --noEmit`, `npm run build`, and the checks listed.

**1. Jezero as a mission (no visible change).** Move assets with `git mv`; add config, `entry.ts`, landing page, body split, path plumbing through the eight fixed-path sites (`coords.ts`, `heightfield.ts`, `chunkedTerrain.ts`, `minimap.ts`, `waypoints.ts`, `panorama.ts`, `game.ts`, `main.ts`). Update `tools/pano_render.mjs`, `pano_fetch.py`, `pano_stitch.py`, `preprocess.sh` for the new paths. Remove the committed `tools/__pycache__`. Update `CLAUDE.md`.
- Check: screenshots at fixed poses before and after the refactor match; `stats()` draw calls and triangles unchanged; an old save still loads; network log for the landing page shows no Three.js chunk and no mission assets; network log for `?mission=jezero` shows only `/missions/jezero/`.

**1b. Autopilot (on Mars first).** As designed above; it then works on every later mission unchanged.
- Check: `driveTo` a waypoint a few hundred metres away → `autopilot().active` turns false with the rover inside the visit radius and `game().visited` increased; a target behind a steep slope is reached by a detour (odometer greater than straight-line distance); `setInput({throttle:1})` cancels; minimap click off a dot still teleports.

**2. Airless Moon look, on a small test crop.** `src/bodies/moon.ts`, `SurfaceProfile`, ballistic dust, no-fog LOD work, backdrop mesh.
- Check: `bakeView` ground-level shots; rock rings and LOD pops not visible while driving; Mars shots still match phase 1.

**3. Apollo 17 terrain.** Generalise `tools/preprocess.sh` to take a mission definition (`tools/missions/<id>.sh`: source URLs, radius, bounding box, resolutions, tint). Mosaic strips `_1`, `_2`, `_5`, `_6` (2 m elevation; 0.6 m orthophoto resampled to 0.5 m, 512 px per chunk); 5 m mosaic underneath as gap fill and for the backdrop. Choose, per strip, the orthophoto with the higher sun, balance brightness between strips, neutral-grey tint in `tile_and_tint.py`. Fit the sun direction with the same brightness-vs-slope regression used for Jezero and store it in `mission.json`.
- Check: seams between strips not visible from the ground; engine shadows agree with baked shadows; rover follows `heightAt`.
- Status: done. First built from the browse products (heights rebuilt from 8-bit images, georeferenced by eye); **rebuilt from the real products** once `pds.mcp.nasa.gov` was reachable (source kind `lroc-geotiff`: 32-bit 2 m + 5 m GeoTIFF DTMs, 0.6/1.2/5 m orthophoto mosaics, georeference from their tags, sun from the source images' index entries). Known limit: strip 6 (Shorty, station 4) was imaged under a morning sun (az 107°), so its baked shadows fall opposite to the engine's; no afternoon NAC pair of that strip is in the DTM product. Independent check: six crater floors that the 0.6 m mosaic leaves as no-data shadow (Van Serg's at Station 9 among them) had been filled from the 1.2 m mosaic's other-sun image as lit, blocky patches; they are now filled as shadow (`shadow_holes()` in `lroc_build.py`).

**4. Stations, route, objectives.** Station and hardware coordinates from the published LROC/journal tables (verify first), converted to `waypoints.json`; traverse polyline digitised over the orthophoto for the minimap; `objectives.json` for the three moonwalks (lunar module, ALSEP, Steno, Nansen, Shorty's orange soil, Camelot, Tracy's Rock, Van Serg). HUD shows moonwalk number.
- Check: `__mars.waypoints()` positions land on the visible features; visiting awards points; save uses its own key.
- Status: done. 15 stops (LM, ALSEP, Station 1, SEP site; Stations 2, 2a, 3, 4, 5; Turning Point Rock, Stations 6–9, VIP site) from `tools/apollo17_stops.py`: hardware from Wagner et al. 2017, stations from the ALSJ rover readouts (relative to the SEP transmitter) refined on the orthophoto — 1, 2 and 3 by matching the ALSJ's labelled LROC details, 4, 5, 6, Turning Point Rock and Van Serg on the feature itself, 8 probable, 2a and 7 from the readouts alone. Traverse from the readouts fitted to the stops plus the USGS route for Station 3 → Shorty; 11 objectives; the clock shows the EVA. All in-game wording comes from the mission (`src/mission/wording.ts`; Jezero's strings unchanged). Stops have no photos or panoramas yet (phase 6): the prompt says "none here yet", E opens an empty browser, F says there is no panorama. Independent check: the autopilot reaches all 15 stops from the LM and in EVA, reverse and shuffled order (Node simulation); Tracy's Rock → Station 7 used to stall on the boulder's flank until stalls started blocking the cell ahead for the replans. The baked-panorama caption's source note is mission wording too (`panoBakedNote`).

**5. Lunar rover and astronauts.** As above.
- Check: `wheelAngles()` advance; pose fits slopes; shadows correct on all quality presets.
- Status: done. `src/rover/vehicles.ts` (`perseverance`, `lrv`) carries the model loader and the parameters that were constants in `controller.ts`, `dust.ts`, `tracks.ts`, `followCamera.ts` and the pano baker (Perseverance's values unchanged: a Node replay of a scripted 120 s drive is bit-identical; Jezero `stats()` unchanged at fixed poses). `src/rover/lrvModel.ts`: procedural Apollo 17 LRV at true dimensions, 48 meshes / ~47k triangles (Perseverance's GLB: 268 / ~200k; at the Apollo 17 spawn on Low the same view draws 263 calls / 1.48 M triangles with the LRV, 1,115 / 3.24 M with Perseverance), all MeshStandardMaterial, no transmission; alpha-tested wire-mesh tyres and seat webbing; four-wheel steering (front and rear opposite, at the angle that gives the driven yaw rate); independent suspension per wheel (rim-to-ground gaps ≤ ~1–2 cm across crater rims, against up to 11 cm rigid); two narrow chevron tracks; ballistic dust from the four wheels plus rooster tails off the rear ones. Pano bakes with `rover: true` put the eye at a standing astronaut's chest camera beside the LRV. No suitably licensed NASA LRV model was looked for or used. (Later replaced: the LRV, its crew, the LM, the flag and the experiments are now Blender models with the primitives as fallback; see CLAUDE.md "Lunar Roving Vehicle", "LRV crew", "Lunar module model" and "Props".) Independent check fixed the crew's overshoes (they ran into the forward chassis; the footrest faced forward), the LMP's inboard arm (through the commander's) and the hips and lap belts (through the webbing and the thighs).

**6. Station photos and panoramas.** Build `photos.json` and self-host downsized scans. New `tools/apollo_pano_*.py`, reusing the equirectangular projection, gain solving and fill colour-matching from `tools/pano_stitch.py`:
  1. Frame lists per station panorama from the journal's index.
  2. Intrinsics from the film's réseau crosses (known grid gives principal point and scale for the 60 mm lens).
  3. Relative rotations from feature matches between neighbouring frames, solved jointly as a rotation-only adjustment.
  4. Absolute heading and tilt by matching the photographed skyline to the skyline rendered by `__mars.bakeView` at the station; a per-panorama override file for cases where this fails.
  5. Fill gaps from the game render; sky is black. Black-and-white magazines stay monochrome with the fill desaturated to match.
- Check: `openPano(id)`, `pano().baked === true`, skyline lines up with the terrain when toggling in and out. One stitch at a time (memory).
- Status: **done.** `tools/apollo_photos.py` reads the ALSJ image library (frames by magazine with GET and notes), assigns frames to the 15 stops by GET windows read off the journal pages, selects 4–52 per stop (496 in all, 116 MB; the VIP site has only Gene's four frames of the parked rover, Turning Point Rock 11 including the approach), writes 1600 px WebPs + thumbnails and `data/photos.json` with our own short captions, photographer where known, film, magazine, GET and tabs (Crew and rover / Samples and close-ups / Views / Panorama frames / 500 mm telephoto). Every station pan's frame range is in `tools/apollo17_pano_frames.json` (from the library's assembled-pan list), and the HR scans of all their frames (~2340 px, the best on the ALSJ; no higher-resolution scan host was reachable or tried) are in `work/alsj/hr/`, listed with paths in `work/apollo17/pano_frames.json`. Also done (owner request): the LM (both stages, as during the EVAs), the flag and the ALSEP as per-mission props (`src/world/props.ts`, `data/props.json`). Panoramas done (`tools/apollo_pano_align.py` + `apollo_pano_stitch.py`, per-stop settings and skip reasons in `tools/apollo_pano_config.json`, now `tools/missions/apollo17_pano.json`; method in CLAUDE.md "Apollo 17 panoramas"): four published, Stations 1, 4, 6 and 7 (23–32 frames each, 6.0 MB of WebP); F opens them; at the other stops the prompt offers only E and F says there is no stitched panorama. Stations 2 and 9 stitched too but were withdrawn by the independent review: the game render filling their western gaps (60° and ~85°) is much darker and grittier than the frames beside it, with hard-edged pale rectangles (Station 2) and a rectangular-topped dark South Massif (Station 9). Station 6 is stitched with its into-the-sun frame kept (`veil_drop` 0.6): dropping it left a smeared vertical streak at az ~95. Skipped, with reasons: LM (heading ambiguous, the bundle jumps 38°, the LM lands in an impossible place), ALSEP (8 of 20 frames off by 1.6–26°, the match graph splits, sun 57° off), Station 3 (the skyline fit does not converge), Station 5 (the fill comes out dark under the orthophoto's shadow, a smeared frame, 28 % cover), Station 8 (the photographer's position runs to any search bound). Known limits: loop closure is not measurable on any pan (each has an unmatched step or does not close the circle; the terrain-skyline refinement holds them instead); the game's sun is the orthophoto's afternoon sun, opposite to the EVAs' morning sun, so fill shadows fall the other way; up-sun sectors are hazy (Station 1 east, with a pale glare block above the ridge at az ~65–77).

**7. Apollo 15, then Apollo 16.** Repeat phases 3–6 with new mission definitions. Check LROC strip resolutions for each site first, as was done here.
- Status, Apollo 15 phase 3 (terrain and a drivable mission): done. Products (one S3 listing of the NAC_DTM directory, labels and READMEs): a 2 m DTM from one stereo pair (no strip mosaic; per-image 0.5 m orthophotos), a 5 m DTM with 1.2/5 m orthophotos, and Mons Hadley's own 3 m DTM; CRS standard parallel 26°, not 20°. Play area 24 × 30 chunks (6.1 × 7.7 km) from Hadley Rille to the foot of Hadley Delta; the 2 m DTM covers its middle 4 km (2.75 km W – 1.26 km E of the LM), the west and east bands (33 %) are the 5 m DTM; the 0.5 m orthophoto covers 58 %, the 1.2 m the rest; the seam between the 0.5 m orthophoto's left and right images is levelled. Backdrop from the 5 m DTM, Mons Hadley's DTM and, beyond every NAC product, the WAC GLD100 / WAC global mosaic. Sun 133°/52° (the 0.5 m image; every source image of the play area is a morning sun from the south-east). LM table point agrees with the descent stage within ~1.5 m (no shift). `lroc_build.py` gained optional inputs only (Apollo 17 rebuilds byte-identical), `tools/lroc_sun.py` computes source suns from the CDR index, `fit_sun.py` takes a search range. Mission files: `mission.json` (LRV, EVA clock, static photos, save key `apollo15-save-v1`), provisional stops LM and ALSEP from the table, the LM as a prop, empty traverse/objectives/photos/panoramas, a landing card. Details and checks in CLAUDE.md "Apollo 15 terrain".
- Status, Apollo 15 phase 4 (stations, route, objectives, props): done. `tools/apollo17_stops.py` became `tools/apollo_stops.py <mission>` with per-mission tables in `tools/missions/<mission>_stops.py` (Apollo 17's outputs byte-identical). 14 stops on three EVAs (no Station 3, no North Complex), placed from the ALSJ's labelled LROC detail (Stations 9, 9a, 10: measured), Ken Rattee's EVA-2 map registered to the DTM (the other stations, ±50 m, three refined on crater rims), the LROC table (LM, ALSEP, VIP); Station 8 probable; Station 6a moved 35 m downslope so the autopilot reaches it. Rover readouts agree within 2° and 0.25 km. 10 objectives, mission wording, the flag (position a guess) and Apollo 15's ALSEP (PSE and LRRR at their table points, the rest as planned) as props through new optional `alsep` fields (Apollo 17 unchanged), and the LRV without the SEP receiver and gravimeter through `mission.vehicleOptions`. Details in CLAUDE.md "Apollo 15 stops".
- Status, Apollo 15 photographs (phase 6's photo browser): done. `tools/apollo_photos.py` takes a mission, with per-mission tables in `tools/missions/<mission>_photos.py` (Apollo 17's catalog, selection, `photos.json` and pan manifests identical). 424 Hasselblad frames over the 14 stops (110 MB) from the ALSJ's `images15.html`, GET windows from the journal, own captions, pan manifests for the stitcher. Details in CLAUDE.md "Apollo 15 photographs".
- Status, Apollo 15 panoramas (phase 6 for Apollo 15): done for three stops. `tools/apollo_pano_align.py` and `tools/apollo_pano_stitch.py` take the mission as their first argument with a config per mission, `tools/missions/<mission>_pano.json` (Apollo 17's moved there from `tools/apollo_pano_config.json`, with its sun model; its path is unchanged: a restitch of Station 1 with the new code is byte-identical to the old code's, and its and Jezero's published files hash unchanged). New, all opt-in per mission or pan: a solar ephemeris from launch time + GET, `min_inliers`, heading priors read off the photographer's shadow or the LM, per-part re-heading and a part-relative "moved" test in the refinement, `sky_max_gap_cols`. Twelve stops have a station pan; all twelve were aligned, oriented, rendered and stitched, and looked at full size. Published: **Station 9** (Scarp crater), **Station 9a** (Hadley Rille) and **Station 10** (Rim crater), all EVA 3 on magazine 82, black-and-white; skyline median 0.17–0.34°, Mount Hadley and Hadley Delta at the terrain's bearings; 4.0 MB. Known flaws in them: Hadley Delta's summit, cut off at the top of the frames, is a small render rectangle; an edge where the bright down-sun photos meet the render below; positions uncertain by tens of metres (Station 9's by ~50 m). Withdrawn after review (reasons in the config): Station 1 (the parts of the pan split by 50° in the refinement, six frames rejected, hard seams), Station 2 (flare streak and sun ghost on the ground, smeared shadow, dark render patches; shadow check 10° off), ALSEP (a white glare rectangle where the LM stands, a smeared central station), Station 6 (a hard bright down-sun frame, a ghosted rover, a render gap), Station 6a (a hard-edged bright rectangle across the slope), Station 7 (the up-sun frames are too glared to use and the render in their place meets the photos in hard seams), Station 4 (a 217° pan: a ~94° render gap with hard joins), Station 8 (a poor skyline fit, nine frames rejected, hard seams round the LM and ALSEP), the VIP site (hard seams, a glare frame, the rover twice). Not stitched: the LM (three partial pans from around it and the SEVA pans from the top hatch, ~7 m up) and the seatbelt-basalt stop (five frames). Details in CLAUDE.md "Apollo 15 panoramas". Next: Apollo 16.
- Status, Apollo 15 independent review: passed, with two wording fixes. Station 8's label was "Station 8 — deep core", which printed "EVA 2 · Station 8 — Station 8 — deep core"; it is now "Deep core". Station 6's note called it "the highest stop"; Station 6a is higher (24 m in the DTM; the journal: "maybe upslope a tad"). Checked again from scratch:
  - Every leg of all three EVAs, plus a shuffled chain, arrives in the Node simulation. Two browser autopilot drives arrive (Station 9 → 9a → 10).
  - The rover readouts in the journal (Station 1: 011/3.2, Station 4: 347/3.4, Station 10: 093/2.0 from the drill site) agree with the placed stations within 2° and 0.03–0.23 km.
  - All 14 stops' photos load. The three panoramas look right in eight directions (Mount Hadley NE, Hadley Delta S).
  - Jezero and Apollo 17 are unchanged against a41ca3b: stats, text, requests and the old Mars save.
  - Apollo 17's terrain, stops and photos regenerate byte-identical.
  - Still open: a straight, slightly brighter band where the flat east plain meets the backdrop, seen only at grazing view angles (the textures agree there; it is in the renderer).
- Status, Moon review fixes before Apollo 16: done (details in CLAUDE.md).
  - Rocks and pebbles no longer render pure black on their shaded faces: the only ambient on the Moon left them below the grade's black point; a Moon-only ground-bounce fill (`RockProfile.shadeFill`) lifts faces turned from the sun to dark grey. Mars's rock shader is unchanged.
  - The line along a 256 m chunk edge seen when looking exactly along it: each tile's texel centres sat half a texel inside the chunk, and ClampToEdge held each side's own edge row, so the two sides showed rows 0.5 m apart (running mean of the difference along the edge up to ±10 grey). Apollo 17's and 15's tiles are now cut with their outer texels on the chunk edges (`TEX_EDGE=shared`, meta.json `tex_edge`) and the chunk UVs map to them (±1.4 grey left, WebP's own noise; the line is gone in the screenshots). Jezero's tiles and UVs are unchanged.
  - Apollo 15's east band: Mons Hadley's orthophoto, levelled on a 64-texel overlap, came out ~25 % bright, so the backdrop east of x ≈ 8.6 km was ~102 grey against the plain's ~60–75; it is now levelled through the WAC mosaic (×0.92) and sits at ~73–77. Apollo 17's edges were checked the same way: tiles just inside against backdrop just outside agree within 0.2–5 grey on all four edges (north 118.9/124.0, south 73.7/73.5, west 88.6/88.9, east 87.1/90.5) and the edge screenshots are unchanged; it needed nothing beyond the shared-edge tiles. What remains on Apollo 15 at grazing angles is a brighter far ground against the near ground, which shows inside the play area too (from 4.6 km E looking east, ground beyond ~400 m is ~1.3× the ground at 130–200 m, with the backdrop more than 1.5 km away), so it is not the edge; its cause is not found (flat terrain normals, no detail layer and no shadow receiving each leave it unchanged in a headless test).
  - Apollo 15's wash-out: the backdrop texture had 6 % of its texels clipped at 255 (a highlight knee at 170 now rolls them off), and the 52° sun lights flat ground ~1.8× brighter than Apollo 17's 26° sun while the two orthophoto stretches are alike, so a per-mission `exposure` (0.7) brings Apollo 15's ground back into the grade's straight part. Apollo 17 keeps exposure 1 and no knee.
  - ALSEP sunshields and shrouds get their own rougher material (they bloomed white on Medium/High); AS17-143-21936 (Seismic Charge 3, by the SEP transmitter) moves from the LM to the SEP site.
  - New test tools: `tools/regress.cjs`, `tools/sim_legs.mjs`, `tools/apollo_stops.py --check` contact sheet (CLAUDE.md "Verification").
- Status, Apollo 16 phase 3 (terrain and a drivable mission): done. Products (one S3 listing of `NAC_DTM/APOLLO16*`, labels and READMEs): a 2 m strip mosaic of six strips over 24 × 31 km with 0.5 m and 2 m orthophoto mosaics, and the six strips themselves; no coarser NAC DTM. CRS standard parallel −9°. Play area 20 × 46 chunks (5.1 × 11.8 km) from North Ray crater (whole) to the lower slopes of Stone Mountain, Flag/Spook inside; South Ray and Smoky Mountain are backdrop. The 2 m mosaic has no holes in it (nothing filled); the 0.5 m mosaic covers it all; the strip 1/2 seam (2.4 km W of the LM) levelled. Sun 285°/55° (strip 2, the LM's; every play-area strip is an afternoon sun from the WNW), exposure 0.7. The LM table point is ~3.4 m E of the descent stage in the mosaic: the LM and ALSEP stops are shifted onto it; the DTM agrees with the table's radii within 0.6 m. Backdrop from the mosaic and, beyond it, the WAC GLD100 / WAC global `E300S0450` tiles. `lroc_build.py` unchanged (Apollo 17's and 15's `--dry-run` report the same box). Mission files: `mission.json` (LRV, EVA clock, static photos, save key `apollo16-save-v1`), provisional stops LM and ALSEP, the LM as a prop, empty traverse/objectives/photos/panoramas, a landing card. Details and checks in CLAUDE.md "Apollo 16 terrain".
- Status, Apollo 16 phase 4 (stops, routes, objectives, wording) and the props part of phase 6: done. 16 stops from the journal (names and order) placed from Brian McInall's photomaps in the ALSJ registered to the DTM (Stations 1, 2, 4–6, 8–10 measured), the boulders in the orthophoto (House Rock, Shadow Rock), a labelled pan frame (Station 11, probable) and descriptions (10 prime probable; the Grand Prix a guess); EVA-2 routes from McInall's tracks, EVA 1 and 3 from the readouts; 11 objectives; `text` and start blurb updated. Props: LM (front west, as on McInall's map), flag, far-UV camera, cosmic ray detector, ALSEP with the broken heat-flow cable, mortar package and geophone line (new opt-in prop types and ALSEP options; Apollo 15's and 17's props unchanged). Every consecutive leg of all three EVAs drives in the Node simulation. Details in CLAUDE.md "Apollo 16 stops" and "Props". Next: photographs (phase 5).
- Status, Apollo 16 photographs (the photo part of phase 6 for Apollo 16): done. `tools/missions/apollo16_photos.py` for `tools/apollo_photos.py apollo16` from the ALSJ library `a16/images16.html` (magazines 105–117, GET windows from the journal pages, 91 hand placements, 11 rejects, 89 hand captions plus a mission caption hook for the sample-documentation frames): 507 frames over 15 stops, 135.5 MB; the Grand Prix has none (16 mm film only), which its prompt and the browser say. Shared-tool changes are opt-in (lower-case crew anchor fallback, the `caption` hook, per-stop `emptyNotes`): Apollo 17's and 15's `build` rewrite their committed outputs unchanged. Pan manifest `tools/apollo16_pano_frames.json` (23 pans) and every pan frame's HR scan in `work/alsj/hr/`, used by the panoramas (next line).
- Status, Apollo 16 panoramas (the panorama part of phase 6 for Apollo 16): done for three stops. `tools/missions/apollo16_pano.json` with the existing tools; published: the ALSEP, Station 5 and Station 13 (headings checked against the sun disc, the photographer's shadow, the LM's bearing and the opposition surge's anti-sun azimuth; refined skyline medians 0.07–0.16°). Not published, with the reason in the config: the LM (214° pan), Stations 1 (heading not settled), 2 (a misplaced part), 4 (hard rectangles, heading doubtful), 6 (helmet cut by the sky, blotchy render), 8 (position unpinned), 9 (heading 15° off by the surge), 10 (109° pan), 11 (199° pan, hard rectangles), 10 prime (render strip with blotches; heading only by hand); the Grand Prix, House Rock and the VIP site have no station pan. One opt-in tool option, per-pan `resid_max`/`resid_fade_deg` (defaults unchanged; Apollo 17's and 15's published files untouched).

- Status, Apollo 16 independent review: passed, with wording fixes. **Phase 7 is done** (Apollo 15 and Apollo 16 both complete: terrain, stops, routes, objectives, props, photographs, panoramas). Fixed: the landing card still said only the LM and ALSEP were marked; the start blurb did not mention the three panoramas; the F-without-panorama line told the player to press E for photographs at the Grand Prix, where there are none (Apollo 16's line now ends "…; press E for the crew’s photographs, where they took any"); the ALSEP note said west-south-west (the table point is at 225°, south-west); `tools/regress.cjs` gained the Apollo 16 south-edge pose CLAUDE.md already listed; CLAUDE.md's restitch claim updated (below). Checked again from scratch:
  - `tsc`, build; landing page shows four cards and loads only `index.json`, the thumbnails and the landing chunk (no game code, no `__mars`); the start screen's ALL MISSIONS link goes to `/`.
  - Each mission requests only its own `/missions/<id>/` plus shared assets, from localhost only (Apollo 15, 16, 17 checked by host; Jezero by path).
  - Apollo 16 from the ground (spawn/LM, North Ray from its south rim, Stone Mountain, a plain, all four play-area edges, the strip 1/2 seam, a far chunk edge, the ALSEP): no slits, steps or blocky shadow patches; the faint far chunk-edge line (shared renderer, also on Apollo 15) remains.
  - Stops on the imagery (contact sheet and 0.25–1 m/px crops): Plum, Buster/Spook, House Rock and Shadow Rock dots on their features. Independent cross-checks: Stations 1 and 2 against the LROC-based EVA-1 map in the ALSJ (`a16LRO_EVA-1.jpg`: Plum within ~35 m of the stop, i.e. on its rim; Buster within ~10 m); Stations 10, 10 prime and the VIP site against the Preliminary Science Report's fig. 6-13 (bearings from the LM within 1–5°; that figure's scale bar is ~1.4× off); the ten stations against PSR fig. 6-4 (a 10 m/px reproduction: similarity fit RMS 84 m, largest at Stations 4 and 6 — the crew's readouts support our Station 5–6 geometry, 461 m against our 488 m, not the figure's 413 m).
  - Node simulation of all 20 legs of the three EVAs: 20/20 arrived, no replans or stalls, max |y − heightAt| 0.26 m. Browser autopilot: LM → ALSEP (3.1 m), ALSEP → LM (7.4 m, the prop reach), LM → VIP site (3.0 m), all `arrived`. Smoke: 21.9 m, max |dy| 0.11 m.
  - Props on Low/Medium/High at the LM and ALSEP: placed and to scale, shadows on all three (Low 268–352 draw calls, Medium 384–468, High 906–1120).
  - Photos: every stop opens; counts match `photos.json` (507 frames; the Grand Prix shows its note); all 1,014 WebPs decode, none unreferenced; 12 random frames checked against the library (stop, GET, photographer, caption content) all agree; captions are our own (no seven-word run copied apart from stock phrases like "of the fourth Station 1 sample site") and name no other mission's crew or places.
  - Panoramas (ALSEP, Station 5, Station 13), in eight directions in the game and at full size offline: kept. ALSEP's LM sits at 46° (true bearing 45°) and the photographer's shadow at the anti-sun; Station 13's skyline follows the terrain. Their flaws as listed in CLAUDE.md, plus at the ALSEP a dark strip (the central station's real shadow, cut off by the frames' lower edge) at az 330–15° and the vertical light streak at ~90°, which is noticeable.
  - Saves: `apollo16-save-v1` only; reload restores 16 visited / 600 pts / position; `?reset` clears; G switches Low → Medium (stored in `mars.quality`, `q` dropped from the URL).
  - Jezero, Apollo 17, Apollo 15 against 4072649 (Low): draw calls and visible text identical at every pose; triangles identical except Apollo 17 lm/alsep and Apollo 15 east_plain/lm/alsep, which differ by the same amount between repeats of one build (repeat: Apollo 17 lm 1,688,505 on both); Apollo 15 east_edge's 17.9 % changed pixels was a late tile (repeat: 0 %, triangles equal). Smokes, waypoint counts, storage keys and the old Mars save unchanged; no Jezero/Apollo 15/17 file under `public/` changed. Apollo 17's, 15's and 16's stops and photos regenerate unchanged, all three `--dry-run`s report the same box.
  - Apollo 17 restitch (Station 1, `PYTHONHASHSEED=0`): not byte-identical to the committed WebPs (mean 1.3–1.4 levels, 1.5–1.8 % of pixels > 8), with either code version: environmental, cause not found; CLAUDE.md now says so.
  - The "minimap brightness step" reported by the terrain stage is the scene behind the translucent minimap (the horizon), not the underlay (`height_mini.png` has no step); not a bug.
- Still open across all missions after phase 7:
  - Jezero: Mastcam-Z frames are not stitched; panoramas only where Navcam colour covers; the live raw-image API is a runtime dependency.
  - Apollo 17: 4 of 11 pan stops published (the others withdrawn or skipped, reasons in its config); strip 6 (Shorty) has a morning sun opposite to the engine's; fill shadows fall opposite to the EVAs' in every panorama.
  - Apollo 15: 3 of 12 pan stops published; the grazing-angle brighter far ground (cause not found); Station 6a moved 35 m for the autopilot; map-placed stations ±50 m.
  - Apollo 16: 3 of 13 pan stops published (North Ray and Stone Mountain not among them); Grand Prix a guess (±50 m), Stations 11 and 10 prime probable; EVA 1/3 routes from readouts (tens of metres); the game's sun (285°/55°) is not the EVAs' morning sun, so shadows and the far-UV camera's shade fall the wrong way; the Earth is a ~2 % crescent and invisible; some generated captions are thin; 71 frames lack a photographer; North Ray's bright ejecta renders at ~190–210 grey; the strip 1/2 seam leaves a faint trace near z ≈ 8.6 km; the backdrop shows the source strips as tone bands.
  - All Moon missions: the faint line along a far chunk edge; some poses' triangle counts vary run to run (tile/LOD timing), so regressions need repeats; pano restitches are no longer byte-reproducible on this machine; the HUD and minimap stay over an open panorama and long panorama captions overflow the bar on 1280 px screens.

**Later, not planned in detail:** walking missions 11, 12, 14.

## Risks

- **Raw-frame stitching is the largest unknown.** Low-texture regolith, lens flare and up-sun frames may defeat automatic matching; the override file and the "photo browser only" state are the fallback, so phases 1–5 ship without it.
- 2 m elevation is half Jezero's resolution; close-range ground relies more on the detail layer.
- LROC host may not support range requests; then the strips (a few hundred MB each) are downloaded whole into `work/`.
- Orbital imagery has baked shadows at one sun angle; surface photos were taken at another. The game follows the orbital imagery.

## Verification (end to end)

`npm run build && npx vite preview`, then with Playwright:
- `/` shows the landing page; no game chunk requested.
- `/?mission=jezero&test` and `/?test` behave exactly as today (smoke test in `CLAUDE.md`).
- `/?mission=apollo17&test`: await `__mars.ready`, drive, assert `rover().y ≈ heightAt(x,z)`, visit a station, open a panorama, screenshot on Low; requests touch only `/missions/apollo17/` and shared files.
