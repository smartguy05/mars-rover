#!/usr/bin/env python3
"""Fill the no-data holes of a mission's backdrop (backdrop_height.png + backdrop_tex.webp).

Usage: python3 tools/backdrop_repair.py <mission> [--min-area 5000]

The LROC 1.2 m mosaic the backdrop texture comes from does not cover the whole
backdrop rectangle: its no-data areas come out as large flat-black patches
(the tint of grey 0), and the 5 m DTM browse under them holds stripes rather
than heights. Left alone they show from the valley as black slabs with
corrugated tops. This finds them (connected areas at the darkest texture level,
bigger than --min-area texture pixels, so real crater shadows stay), then fills
both rasters inward from the surrounding valid data by normalised convolution
at growing scales, and adds a little of the texture's own grain back so a
filled patch does not read as a smooth smear. Rewrites both files in place,
keeping the height scale (meta.json backdrop z_min/z_max) unchanged.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ap = argparse.ArgumentParser()
ap.add_argument('mission')
ap.add_argument('--min-area', type=int, default=5000)
a = ap.parse_args()

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public', 'missions', a.mission, 'terrain')
meta = json.load(open(os.path.join(root, 'meta.json')))
bd = meta['backdrop']
hp = os.path.join(root, bd['height'])
tp = os.path.join(root, bd['texture'])
h = np.array(Image.open(hp)).astype(np.float64)
tex = np.array(Image.open(tp).convert('RGB')).astype(np.float64)
lum = tex.mean(axis=2)

floor = np.percentile(lum, 0.5)  # the no-data tint
dark = lum <= floor + 1
lab, n = ndi.label(dark)
sizes = ndi.sum(dark, lab, range(1, n + 1))
hole_t = np.isin(lab, 1 + np.nonzero(sizes >= a.min_area)[0])
hole_t = ndi.binary_dilation(hole_t, iterations=3)
print(f'texture holes: {hole_t.mean() * 100:.2f}% of pixels')

# the same holes on the (coarser) height grid, widened: heights along the edge
# of a no-data area are stripes too
ty, tx = tex.shape[0] / h.shape[0], tex.shape[1] / h.shape[1]
jj, ii = np.mgrid[0:h.shape[0], 0:h.shape[1]]
hole_h = ndi.map_coordinates(hole_t.astype(float), [(jj + 0.5) * ty - 0.5, (ii + 0.5) * tx - 0.5], order=1) > 0.01
hole_h = ndi.binary_dilation(hole_h, iterations=4)
print(f'height holes: {hole_h.mean() * 100:.2f}% of samples')


def fill(img, hole):
    """Normalised convolution at growing scales; nearest valid value for what is left."""
    w = (~hole).astype(float)
    out = np.where(hole, 0, img)
    for sig in (2, 6, 18, 54, 160):
        num = ndi.gaussian_filter(out * w, sig)
        den = ndi.gaussian_filter(w, sig)
        out = np.where(w > 0, out, num / np.maximum(den, 1e-9))
        w = np.maximum(w, (den > 1e-3).astype(float))
    if (w == 0).any():
        idx = ndi.distance_transform_edt(w == 0, return_distances=False, return_indices=True)
        out = out[tuple(idx)]
    # feather the seam
    k = ndi.gaussian_filter(hole.astype(float), 1.5)
    return img * (1 - k) + ndi.gaussian_filter(out, 1.0) * k


hf = fill(h, hole_h)
Image.fromarray(np.clip(np.round(hf), 0, 65535).astype(np.uint16)).save(hp, optimize=True)

grain_src = lum - ndi.gaussian_filter(lum, 6)
rng = np.random.default_rng(17)
# grain: high-pass texture of valid ground, tiled from a random offset
oy, ox = rng.integers(0, tex.shape[0] // 2), rng.integers(0, tex.shape[1] // 2)
grain = np.roll(grain_src, (oy, ox), axis=(0, 1))
grain = np.where(np.roll(hole_t, (oy, ox), axis=(0, 1)), 0, grain)
out = np.empty_like(tex)
for c in range(3):
    out[..., c] = fill(tex[..., c], hole_t)
k = ndi.gaussian_filter(hole_t.astype(float), 1.5)
out += (grain * k)[..., None]
Image.fromarray(np.clip(np.round(out), 0, 255).astype(np.uint8)).save(tp, quality=80, method=6)
print('rewrote', os.path.relpath(hp), os.path.relpath(tp))
