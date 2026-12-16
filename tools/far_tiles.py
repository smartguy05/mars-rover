#!/usr/bin/env python3
"""Merged far-terrain tiles: one downsampled texture per group of chunks.

Usage: python3 tools/far_tiles.py <mission> [--group 4] [--px 256]

Reads public/missions/<mission>/terrain/meta.json and tex/<cx>_<cy>.webp and
writes far/<gx>_<gy>.webp (each chunk's tile shrunk to --px pixels, a group of
--group x --group chunks per image; groups on the east and south edges hold
fewer chunks and are smaller), then records `far_tiles` in meta.json. The game
(src/terrain/chunkedTerrain.ts) draws a group as one mesh with one of these
textures once the whole group is past the body's farTileDistM, so a big map
costs one draw call per group out there instead of one per chunk, and the
chunks' full-resolution tiles can be dropped from the GPU.
"""
import argparse
import json
import os

from PIL import Image

ap = argparse.ArgumentParser()
ap.add_argument('mission')
ap.add_argument('--group', type=int, default=4)
ap.add_argument('--px', type=int, default=256, help='pixels per chunk in the merged tile')
a = ap.parse_args()

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'public', 'missions', a.mission, 'terrain')
meta_path = os.path.join(root, 'meta.json')
meta = json.load(open(meta_path))
nx, ny, g, px = meta['chunks_x'], meta['chunks_y'], a.group, a.px
os.makedirs(os.path.join(root, 'far'), exist_ok=True)
gx_n = (nx + g - 1) // g
gy_n = (ny + g - 1) // g
total = 0
for gy in range(gy_n):
    for gx in range(gx_n):
        cw = min(g, nx - gx * g)
        ch = min(g, ny - gy * g)
        out = Image.new('RGB', (cw * px, ch * px))
        for j in range(ch):
            for i in range(cw):
                tile = Image.open(os.path.join(root, 'tex', f'{gx * g + i}_{gy * g + j}.webp')).convert('RGB')
                out.paste(tile.resize((px, px), Image.LANCZOS), (i * px, j * px))
        path = os.path.join(root, 'far', f'{gx}_{gy}.webp')
        out.save(path, quality=82, method=6)
        total += os.path.getsize(path)
meta['far_tiles'] = {
    'dir': 'far',
    'group': g,
    'px_per_chunk': px,
    'groups': [gx_n, gy_n],
    'note': 'merged far-terrain textures (tools/far_tiles.py): far/<gx>_<gy>.webp covers chunks '
            'gx*group .. +group-1 by gy*group .. +group-1, clipped at the east/south edges',
}
with open(meta_path, 'w') as f:
    json.dump(meta, f, indent=2)
    f.write('\n')
print(f'{gx_n * gy_n} far tiles, {total / 1e6:.1f} MB')
