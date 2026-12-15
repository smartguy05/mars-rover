# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Third-person browser game (Vite + TypeScript + Three.js, no UI framework): drive a rover across a real 4.6 × 3.1 km reconstruction of Jezero Crater built from NASA elevation/imagery data, visit Perseverance's actual traverse waypoints, and browse the real photos it took at each stop.

## Commands

- `npm run dev` — dev server. **Port 5173 is usually taken by another app on this machine; Vite falls back to 5174.** Always read the actual port from the Vite output before browser testing.
- `npx tsc --noEmit` — typecheck (run after changes; there are no unit tests).
- `npm run build` — production build (tsc + vite).
- Panorama bake (three stages, outputs committed under `public/assets/pano/` + `public/data/panos.json`; `work/pano/` is scratch):
  1. `python3 tools/pano_fetch.py` — photo metadata for every in-bounds waypoint → `work/pano/plan.json`.
  2. `node tools/pano_render.mjs <server-url>` — renders the game's 360° "fill" view at each waypoint via `__mars.bakeView` (needs a running server; use `npm run build && npx vite preview` so editing `src/` can't hot-reload the page mid-run; `--shard i/n` to parallelise, `--only rmc,rmc`).
  3. `python3 tools/pano_stitch.py [--only …] [--jobs N] [--preview DIR]` — downloads Navcam tiles, stitches, gap-fills, writes the WebPs.
- `tools/preprocess.sh` — regenerates all terrain assets from NASA sources (GDAL remote-crops the multi-GB GeoTIFFs over HTTP via `/vsicurl`, no full downloads). `--ctx` flag runs the same pipeline against small CTX products for a fast validation pass. Requires `gdal-bin`, `python3-pil`, `python3-numpy`. Outputs under `public/assets/terrain/` and `public/data/` are committed; `work/` is scratch.

## Verification (how changes are actually tested)

End-to-end via Playwright MCP against the dev server. The game exposes deterministic hooks on `window.__mars`: `ready`, `rover()`, `teleport(x,z)`, `setInput({throttle,steer})`, `heightAt(x,z)`, `stats()` (includes `quality`), `waypoints()`, `game()`, `wheelAngles()`, `openPano(rmc)`/`closePano()`/`setPanoLook(az,el)`/`pano()` (`baked` says which mode is showing), `bakeView(opts)`. URL params: `?test` skips the start screen (required for scripted runs), `?reset` clears the localStorage save. Playwright screenshots can only be written under `.playwright-mcp/` (allowed-roots restriction). Typical smoke: await `__mars.ready` → `setInput({throttle:1})` → assert position moved and `rover().y ≈ heightAt(x,z)` → screenshot.

## Architecture — the load-bearing pieces

**Coordinate contract** (`src/world/coords.ts`, mirrored by `tools/compute_bbox.mjs`): everything is equirectangular on the Mars 2000 sphere (R = 3,396,190 m). World space: origin at the region's NW corner (`meta.json` `origin_x/origin_y`), +X east, +Z south, worldY = elevation − z_min. `public/assets/terrain/meta.json` (written by preprocessing) is the single source of truth for origin, extent, chunk grid, and height scale — the terrain loader, waypoint conversion, and minimap all read it. If you change the region or resolution, only the pipeline and meta.json change.

**Heightfield is the physics** (`src/terrain/heightfield.ts`): the 16-bit PNG heightmap is decoded with `fast-png` (browser canvas would quantize to 8 bits — never decode it via canvas) into a Uint16Array. Terrain meshing, the rover controller, and the camera all use its O(1) bilinear `heightAt()`/`gradientAt()` — there are no raycasts and no physics engine anywhere. The rover (`src/rover/controller.ts`) is kinematic: pose is fitted by sampling the four wheel-footprint corners; slopes limit speed.

**Terrain rendering** (`src/terrain/chunkedTerrain.ts`): 18×12 grid of 256 m chunks, 3 LODs rebuilt by distance (max 2 rebuilds/frame), skirts hide LOD cracks, fog hides pops. Normals come from the heightfield gradient so shading is LOD-invariant. One tinted 1024² WebP texture per chunk (the full 25 cm/px source resolution).

**Close-range ground** (`src/terrain/detailLayer.ts`, `rockMaterial.ts`, `rocks.ts`, `pebbles.ts`): the 25 cm/px ortho is blurry underfoot, so the terrain shader layers world-space detail that fades out with distance — three noise octaves, sand ripples, and a tileable "gravel" texture of embedded stones (bump, per-stone tint, and a fake cast shadow offset toward the fixed sun, since texture stones can't cast real ones). Slope channels sampled in a rotated frame are un-rotated with `v * R`. Scattered rocks and pebbles share `rockMaterial.ts`: noise-displaced icospheres cut by random planes (creased normals), instance colour = bare rock, shader adds triplanar grain, dust on up-facing faces and a dust/shadow band at the ground line — which assumes meshes are sunk 0.12 radii. Rocks use two LODs chosen by distance from the rebuild anchor. All of it is decoration: no collision.

**Rendering pipeline** (`src/render/pipeline.ts`, `src/world/atmosphere.ts`, `src/world/sky.ts`, `src/settings.ts`): the scene always renders through an EffectComposer into a linear half-float target; tone mapping, colour grade, vignette and grain happen once in the final pass, so `renderer.toneMapping` stays `NoToneMapping` — never render straight to the canvas. One analytic sky function (`MARS_SKY_GLSL`) drives the dome, the PMREM ambient light, and the fog: `installAtmosphere()` replaces three's global fog shader chunks with height-aware fog that fades toward the sky colour at that bearing, and it mixes in linear HDR (which is why the float target is mandatory). The sun is fixed at azimuth 278° / elevation 42°, fitted to the lighting baked into the HiRISE mosaic — keep them aligned. Quality presets (`?q=low|medium|high`, `G` key, start screen; saved in localStorage, switching reloads): Low = single rover-following shadow map, no MSAA; Medium = 2 shadow cascades (three's CSM) + MSAA + bloom; High = 3 cascades + GTAO. With cascades on, every lit material must go through `lighting.setupMaterial()` (main.ts traverses the scene once after setup) or it is lit by every cascade light at once. Objects that must stay out of the AO G-buffer set `userData.noAO`. The headless test browser has no GPU, so frame rates measured there are meaningless — compare `stats().drawCalls/triangles` instead.

**CORS hard rule for NASA photos**: the raw-images JSON API (`mars.nasa.gov/rss/api/`) sends CORS `*`, but the image binaries do **not** — `<img>` hotlinking works, WebGL/canvas use taints. Photos fetched live at runtime are rendered DOM-only (`src/waypoints/photoOverlay.ts`, and the CSS3D fallback in `panorama.ts`). Never `texImage2D` a NASA raw image straight from their host. The baked panoramas are the sanctioned way around this: the pixels are processed offline and self-hosted.

**Baked panoramas** (`tools/pano_*.{py,mjs}`, `src/debug/panoBake.ts`, `src/waypoints/panorama.ts`): pressing F at a waypoint shows one equirectangular image (u = compass azimuth/360 with north at u=0, v = (90−el)/180; 6144×3072 split into `<rmc>_e.webp` / `_w.webp` halves) on a sphere, drawn straight to the canvas — it is already display-referred, so it bypasses the HDR pipeline. Waypoints absent from `panos.json` fall back to the live CSS3D frames. What the stitcher relies on, all learned the hard way:
- Navcam exposures arrive as four tiles; **each tile has its own CAHVORE model in that tile's delivered pixel grid** (`dimension`), so tiles are projected independently. Site frame is (north, east, down). Only colour products are used (3rd id char `F`); `SAPP` frames are sun-finder shots and are dropped. Mastcam-Z is not stitched yet (its colour ids are `ZL0`/`ZR0`; the product code `ECM`/`EBY` sits in the 4th id field).
- NASA's browse JPEGs are **contrast-stretched per tile** and the lens vignettes heavily, so the stitcher solves per-tile gains + a shared radial vignette from all overlaps (log-linear least squares), then levels the remaining seams with a diffused per-tile correction. Raw colour is un-white-balanced; it is balanced by mapping the photos' median ground colour onto the game render's.
- The fill is the game itself rendered from the mast position (`__mars.bakeView`, Low preset so the single rover-centred shadow map covers all directions). The rover's glass uses transmission, which turns any cube face containing it black — the baker zeroes transmission while rendering. Render-target cube maps are sampled without an X flip.
- Navcam frames aimed above the horizon (boresight > 10°: sky surveys, sun, flare rings) are dropped, and photo sky is only kept up to ~4° above the rendered horizon — higher up the fill takes over. Run one stitch at a time: each worker needs ~2.5 GB and concurrent runs get OOM-killed, which hangs the pool.
- Fill is colour-matched to the photos (global match + low-frequency residual diffused outward from photo edges); blown-out photo sky is replaced by fill.

**Photo↔position join** (`src/waypoints/photosApi.ts`): photos are fetched by sol (`condition_2/condition_3` params; `num` is hard-capped at 100/page), then joined client-side on `site` + `drive` (string/int coercion needed — API returns drive as string, waypoints as int). Empty join falls back to all photos from that sol. Waypoints come from the committed snapshot `public/data/waypoints.json` (MMGIS `RMC = "site_drive"` keys).

**Rover model** (`src/rover/gltfModel.ts` with `src/rover/model.ts` primitives fallback): NASA's official GLB is Draco-compressed (decoder copied to `public/assets/draco/`). Its six wheels ship as one merged mesh; `splitWheels()` re-buckets triangles into six axle-pivoted groups at load time so they can spin. Model space is arm-forward = +Z, flipped π at load to game forward = −Z; `wheelSpinSign` differs between GLB (+1) and primitives (−1) for this reason.

**Game state** (`src/game.ts`): science points, visited-waypoint set, and the sol counter (advances to the highest visited waypoint's sol) persist to localStorage every 5 s and on awards. Objectives (`public/data/objectives.json`) are real mission milestones hand-mapped to waypoint RMCs.

## Data sources (verified live 2026-07-05)

USGS Mars 2020 TRN HiRISE mosaics (1 m DTM + 25 cm ortho) via `asc-pds-services.s3.us-west-2.amazonaws.com` (CORS `*`, public domain, cite DOI 10.5066/P9REJ9JN). Waypoints/traverse: `mars.nasa.gov/mmgis-maps/M20/Layers/json/`. The old api.nasa.gov mars-photos API is dead (archived); NASA's stitched per-waypoint panoramas 403 — don't build on either.
