# Credits and licences

The code, and the artwork and text made for this project, are under the
[MIT licence](LICENSE). The data, photographs, models and libraries listed here
come from others: they are **not** covered by that licence and keep their own
terms. This is a non-commercial, educational project, not affiliated with or
endorsed by NASA.

## Mars: Jezero Crater

- **Elevation and imagery:** USGS Astrogeology, Mars 2020 Terrain-Relative
  Navigation HiRISE DTM and orthophoto mosaics (Fergason et al. 2020,
  DOI [10.5066/P9REJ9JN](https://doi.org/10.5066/P9REJ9JN)); public domain.
- **HiRISE source images:** NASA/JPL-Caltech/University of Arizona.
- **Rover photographs, panorama frames, waypoints and traverse:**
  NASA/JPL-Caltech, [mars.nasa.gov](https://mars.nasa.gov).

## Moon: Apollo 15, 16 and 17

- **Elevation and imagery:** Lunar Reconnaissance Orbiter Camera NAC elevation
  models and orthophotos, WAC GLD100 and WAC global mosaic:
  NASA/GSFC/Arizona State University.
- **Hardware positions:** Wagner et al. 2017, LROC anthropogenic objects table.
- **Photographs:** the crews' Hasselblad frames, NASA; public domain. Scans by
  Kipp Teague and NASA Johnson Space Center, from the Apollo Lunar Surface
  Journal. The captions and stitched panoramas were made for this project.
- **Stations, routes, timings and frame notes:** the
  [Apollo Lunar Surface Journal](https://apollojournals.org/alsj/), edited by
  Eric M. Jones, and its contributors, including Ken Rattee's Apollo 15 traverse
  map and Brian McInall's Apollo 16 photomaps. Positions and routes were
  measured from these; the journal's maps and text are not included here.
- **Also used:** the Lunar and Planetary Institute's Apollo 15 traverse map and
  USGS Professional Paper 1080 (Apollo 17).

## 3D models

| File | Source | Terms |
| --- | --- | --- |
| `public/vehicles/perseverance.glb` | [NASA 3D Resources](https://github.com/nasa/NASA-3D-Resources), NASA/JPL-Caltech | NASA media guidelines |
| `public/props/lm.glb`, `lm_light.glb` | Based on "[Apollo 11 Lunar Module - 1969](https://sketchfab.com/3d-models/apollo-11-lunar-module-1969-88cac6203b1c4860a269b674f6657105)" by [NINATOR](https://sketchfab.com/NINATOR); changed for this project into the extended Apollo 15–17 lunar module, rescaled to the game's footprint, with new materials, foil, bays and markings (`tools/models/run_lm.sh`) | [CC BY 4.0](http://creativecommons.org/licenses/by/4.0/) |

The Lunar Roving Vehicle and its crew (`public/vehicles/`, built in Blender by `tools/models/` from the Apollo photographs), the flags and the surface experiments (`public/props/alsep.glb`, built by `tools/models/run_alsep.sh`) are made for this project (MIT). The crew's mission patches and name tags are simplified drawings of the originals. A model
adapted from someone else's work gets its own row here, with its author and
licence. Files under a non-commercial licence must say so: they cannot be
reused commercially even though the code can.

## Software

- [three.js](https://threejs.org): MIT
- [fast-png](https://github.com/image-js/fast-png): MIT
- [Draco](https://github.com/google/draco) decoder in `public/assets/draco/`,
  Google: [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)

## NASA material

NASA content is generally not subject to copyright in the United States. NASA's
name, insignia and the people shown may not be used to suggest an endorsement;
see [NASA's media usage guidelines](https://www.nasa.gov/nasa-brand-center/images-and-media/).
