# Mars — Jezero Crater

A third-person browser game where you drive a rover across **real Mars**: a
4.6 × 3.1 km stretch of Jezero Crater reconstructed from NASA's 1 m/pixel
HiRISE elevation model and 25 cm/pixel orbital imagery of the Perseverance
landing site. The camera markers along the way are Perseverance's actual
end-of-drive waypoints — pull up next to one and press **E** to browse the
real photos the rover took at that exact spot, streamed live from NASA's
raw-images API.

Reach the mission's real milestones (Octavia E. Butler Landing, Wright
Brothers Field, Citadelle Ridge, Séítah, Three Forks…) to advance the sol
counter and earn science points. Progress saves automatically.

## Run

```sh
npm install
npm run dev        # http://localhost:5173 (or next free port)
```

The root URL shows the mission list; `?mission=jezero` opens Jezero directly.
`?reset` on the URL clears the save; `?test` skips the start screen (and opens
Jezero when no mission is given).

## Controls

| key | action |
| --- | --- |
| W / S | drive forward / reverse |
| A / D | steer |
| E | view Perseverance's photos at a nearby waypoint |
| mouse drag / wheel | orbit / zoom camera |
| Esc | close photo viewer |

## Data pipeline (already run; outputs are committed under `public/missions/jezero/`)

`tools/preprocess.sh` rebuilds all terrain assets from the primary sources:

1. Computes the playable bounding box from Perseverance's real waypoints
   (sols 13–708, `tools/compute_bbox.mjs`).
2. Crops the USGS Mars 2020 TRN **HiRISE 1 m DTM** and **25 cm ortho mosaic**
   remotely over HTTP with GDAL `/vsicurl` (no multi-GB downloads), producing a
   16-bit PNG heightmap and 0.5 m/px imagery.
3. Tints the grayscale imagery with a Mars duotone and slices it into 512 px
   WebP tiles per 256 m terrain chunk (`tools/tile_and_tint.py`).
4. Snapshots the waypoint/traverse GeoJSON from mars.nasa.gov.

Requires `gdal-bin`, `python3-pil`, `python3-numpy`, Node 18+.
`tools/preprocess.sh --ctx` runs the same pipeline against the small CTX
products (9 MB / 35 MB) for a quick validation pass.

Runtime APIs (fetched live in the browser, graceful offline fallback):

- Raw photos: `https://mars.nasa.gov/rss/api/?feed=raw_images&category=mars2020`
  (joined to waypoints via the `site`/`drive` rover motion counter).

## Verification

`window.__mars` exposes deterministic test hooks (`rover()`, `teleport(x,z)`,
`setInput({throttle,steer})`, `stats()`, `waypoints()`, `game()`) used for
Playwright-driven end-to-end checks: drive tests, terrain-tracking asserts,
photo-overlay verification, offline simulation, and save/restore.

## Data credits

- Elevation & imagery: **USGS Astrogeology** Mars 2020 Terrain-Relative
  Navigation HiRISE DTM & ortho mosaics (Fergason et al. 2020,
  DOI [10.5066/P9REJ9JN](https://doi.org/10.5066/P9REJ9JN)) — public domain.
- HiRISE source observations: NASA/JPL-Caltech/University of Arizona.
- Rover raw images, waypoints & traverse: NASA/JPL-Caltech, mars.nasa.gov.
- Not affiliated with or endorsed by NASA.
