# Mars — and the Moon

A third-person browser game where you drive across **real landing sites**,
rebuilt from orbital elevation models and imagery, visit the actual stops of
each mission and browse the real photographs taken there. It plays on a
computer, a tablet or a phone, and installs as a full-screen app.

| Mission | Site | Vehicle |
| --- | --- | --- |
| Perseverance | Jezero Crater, Mars: 4.6 × 3.1 km from HiRISE (1 m heights, 25 cm imagery) | Perseverance |
| Apollo 15 | Hadley-Apennine, 6.1 × 7.7 km from LROC (2 m and 5 m heights, 0.5 m imagery) | Lunar Roving Vehicle, Scott and Irwin |
| Apollo 16 | Descartes highlands, 5.1 × 11.8 km from LROC | Lunar Roving Vehicle, Young and Duke |
| Apollo 17 | Taurus-Littrow valley, 12.3 × 7.4 km from LROC | Lunar Roving Vehicle, Cernan and Schmitt |

The markers are the real stops: Perseverance's end-of-drive waypoints (its
photos streamed live from NASA's raw-images API), and on the Moon every
station of all three moonwalks with the crews' own Hasselblad photographs.
At some stops you can stand inside a 360° panorama stitched from the crew's
pans. On the Apollo missions the lunar module, the flag and each mission's own
surface experiments stand where the crews left them; tap or click any of them,
or the rover, for a short card on what it was and how it differed on that
mission, with sources. Reaching the missions' real milestones earns science
points and advances the sol or EVA counter; progress saves automatically.

## Run

```sh
npm install
npm run dev        # http://localhost:5173 (or the next free port)
npm run build      # production build in dist/
npx vite preview --host   # serve dist/ (also on your local network)
```

`dist/` must be served over HTTP: opening `dist/index.html` from disk does not
work. Installing as an app (full screen, no browser bar) needs HTTPS.

The root URL shows the mission list; `?mission=<id>` (`jezero`, `apollo15`,
`apollo16`, `apollo17`) opens one directly. `?reset` clears that mission's
save, `?test` skips the start screen, `?q=mobile|low|medium|high` picks the
graphics preset (also on the start screen and the G key; phones default to
Mobile).

## Controls

| keyboard and mouse | touch | action |
| --- | --- | --- |
| W / S, A / D | joystick (left side) | drive, steer |
| E | Photos button | the photographs taken at a nearby stop |
| F | Panorama button | stand inside the stop's panorama, where there is one |
| click a stop's marker or minimap dot | tap it | drive there on autopilot |
| click elsewhere on the minimap | tap the map, then elsewhere | teleport (asks first on touch) |
| click a piece of hardware | tap it | its fact card |
| drag / wheel | drag / pinch | orbit / zoom the camera |
| Esc | Back | close a viewer, cancel the autopilot |
| G | Menu → Graphics | change the graphics preset |

## Data

Everything the game shows comes from public sources and is preprocessed
offline; the outputs are committed under `public/missions/<id>/`. The terrain
builders (`tools/preprocess.sh`, `tools/lroc_build.py`), stop tables, photo
and panorama tools, and the Blender scripts for the LRV, crew, lunar module,
flag and experiments (`tools/models/`) are documented in
[CLAUDE.md](CLAUDE.md), with the sources for every placement and model.

## Verification

`window.__mars` exposes deterministic test hooks (driving, teleport, camera,
autopilot, panoramas, fact cards, stats). `node tools/regress.cjs` runs fixed
screenshot poses per mission and compares two builds;
`node tools/sim_legs.mjs` simulates the autopilot over a mission's legs.
Details in CLAUDE.md.

## Licence and credits

The code is under the [MIT licence](LICENSE). The NASA and USGS data, the
photographs, third-party models and libraries keep their own terms, listed in
[CREDITS.md](CREDITS.md). Not affiliated with or endorsed by NASA.
