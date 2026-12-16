#!/usr/bin/env python3
"""Match the backdrop texture's brightness to the play area's terrain tiles.

Usage: python3 tools/backdrop_match.py <mission> [--dry-run]

The backdrop texture (meta.json `backdrop.texture`) and the play area's tiles
can come out at different brightness for the same ground: the browse-tile
backdrop Apollo 17 started with was stretched over its own, brighter region
(backdrop = -15.6 + 0.92 x tiles, a visible band ~30 % darker just past the
edge). tools/lroc_build.py now puts the backdrop on the tiles' own I/F
stretch, so the fit is close to identity (within ~1 grey level) and this is a
safety net. The backdrop also covers the play area, so the two can be
compared there:

1. a global linear fit backdrop = a + b * tiles over the whole overlap, inverted
   and applied to every backdrop pixel;
2. what is left, low-passed (sigma 300 m), is taken along the play area's
   boundary and carried outward (nearest boundary point), fading to nothing
   over 1.5 km, so the two meet at the same brightness at the edge.

The tint is linear in grey and nearly neutral, so the correction is applied to
each RGB channel alike. Rewrites the texture in place. Run it once per freshly
built backdrop texture (tools/lroc_build.py rewrites it on every run, and the
match is lost with it): it records `matched` in meta.json's
`backdrop` and refuses to run again (a second fit would shift it a little
more), unless --force.
"""
import argparse
import json
import os

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

ap = argparse.ArgumentParser()
ap.add_argument('mission')
ap.add_argument('--dry-run', action='store_true')
ap.add_argument('--force', action='store_true', help='match again a texture already matched')
a = ap.parse_args()

Image.MAX_IMAGE_PIXELS = None
root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public', 'missions', a.mission, 'terrain')
meta = json.load(open(os.path.join(root, 'meta.json')))
bd = meta['backdrop']
if bd.get('matched') and not (a.force or a.dry_run):
    raise SystemExit('backdrop texture already matched (meta.json backdrop.matched); --force to redo')
tp = os.path.join(root, bd['texture'])
tex = np.array(Image.open(tp).convert('RGB')).astype(np.float64)
lum = tex.mean(axis=2)
res = bd['tex_m_per_px']

# the play area's tiles, box-filtered to the backdrop texture's pixel size
W, H, ch = meta['width_m'], meta['height_m'], meta['chunk_m']
sub = 64  # px per chunk in the intermediate mosaic (4 m/px)
mosaic = Image.new('L', (meta['chunks_x'] * sub, meta['chunks_y'] * sub))
for cy in range(meta['chunks_y']):
    for cx in range(meta['chunks_x']):
        t = Image.open(os.path.join(root, 'tex', f'{cx}_{cy}.webp')).convert('L').resize((sub, sub), Image.BOX)
        mosaic.paste(t, (cx * sub, cy * sub))
pw, ph = int(round(W / res)), int(round(H / res))
P = np.asarray(mosaic.resize((pw, ph), Image.BOX)).astype(np.float64)

ox = (0 - bd['world_x0']) / res
oz = (0 - bd['world_z0']) / res
if abs(ox - round(ox)) > 1e-6 or abs(oz - round(oz)) > 1e-6:
    raise SystemExit('play area does not sit on whole backdrop texture pixels')
ox, oz = int(round(ox)), int(round(oz))
inside = np.zeros(lum.shape, bool)
inside[oz:oz + ph, ox:ox + pw] = True
B = lum[oz:oz + ph, ox:ox + pw]

b, a0 = np.polyfit(P.ravel(), B.ravel(), 1)
print(f'fit: backdrop = {a0:.2f} + {b:.4f} * tiles (corr {np.corrcoef(P.ravel(), B.ravel())[0, 1]:.3f})')
corr = (lum - a0) / b

# low-frequency residual inside, carried outward from the boundary and faded
sig = 300 / res
resid = ndi.gaussian_filter(P, sig, mode='nearest') - ndi.gaussian_filter(corr[oz:oz + ph, ox:ox + pw], sig, mode='nearest')
full = np.zeros_like(lum)
full[oz:oz + ph, ox:ox + pw] = resid
dist, idx = ndi.distance_transform_edt(~inside, return_indices=True)
carried = full[tuple(idx)]
t = np.clip(1 - dist * res / 1500, 0, 1)
fade = t * t * (3 - 2 * t)
delta = (corr - lum) + carried * fade

def band(img, k=10):
    """Mean just inside / just outside each edge, k texture px wide."""
    return {
        'north': (img[oz:oz + k, ox:ox + pw].mean(), img[oz - k:oz, ox:ox + pw].mean()),
        'south': (img[oz + ph - k:oz + ph, ox:ox + pw].mean(), img[oz + ph:oz + ph + k, ox:ox + pw].mean()),
        'west': (img[oz:oz + ph, ox:ox + k].mean(), img[oz:oz + ph, ox - k:ox].mean()),
        'east': (img[oz:oz + ph, ox + pw - k:ox + pw].mean(), img[oz:oz + ph, ox + pw:ox + pw + k].mean()),
    }

tiles_edge = {k: v[0] for k, v in band(np.pad(P, ((oz, lum.shape[0] - oz - ph), (ox, lum.shape[1] - ox - pw)))).items()}
before = band(lum)
after = band(lum + delta)
for k in before:
    print(f'{k:5s} tiles just inside {tiles_edge[k]:6.1f} | backdrop just outside: before {before[k][1]:6.1f}  after {after[k][1]:6.1f}')

if a.dry_run:
    raise SystemExit(0)
out = np.clip(np.round(tex + delta[..., None]), 0, 255).astype(np.uint8)
Image.fromarray(out).save(tp, quality=80, method=6)
bd['matched'] = {'fit': [round(a0, 3), round(b, 4)], 'residual_sigma_m': 300, 'fade_m': 1500}
meta_path = os.path.join(root, 'meta.json')
with open(meta_path, 'w') as f:
    json.dump(meta, f, indent=2)
    f.write('\n')
print('rewrote', os.path.relpath(tp), 'and recorded backdrop.matched in', os.path.relpath(meta_path))
