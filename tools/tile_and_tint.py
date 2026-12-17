#!/usr/bin/env python3
"""Slice the grayscale ortho crop into color-tinted WebP chunk tiles + write meta.json.

Usage: tile_and_tint.py <ortho_png> <bbox_json> <zmin> <zmax> <source> <height_res_m> <tex_m_per_px> <out_dir> [--meta-only]

The ortho PNG is an 8-bit grayscale render of the region at tex_m_per_px m/px. Each
256 m terrain chunk gets one square WebP (chunk_m / tex_m_per_px px/side), tinted
through a two-stop gradient. The defaults are Jezero's "butterscotch" stops, so the
grayscale HiRISE/CTX imagery reads as Mars color; a mission definition can set
TINT_SHADOW / TINT_HIGHLIGHT ("r g b") and CRS_LABEL in the environment.
--meta-only writes meta.json only (to <out_dir>/meta.json), for dry runs.
"""
import json
import os
import sys

import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None  # region renders exceed PIL's decompression-bomb default

def _rgb(env: str, default: str) -> np.ndarray:
    return np.array([float(v) for v in os.environ.get(env, default).split()], dtype=np.float32)


SHADOW = _rgb('TINT_SHADOW', '46 26 16')  # 0x2E1A10
HIGHLIGHT = _rgb('TINT_HIGHLIGHT', '238 178 126')  # 0xEEB27E
CRS_LABEL = os.environ.get('CRS_LABEL', 'Equirectangular Mars 2000 Sphere IAU (R=3396190m, std parallel 0)')


def tint(gray: np.ndarray, rng: np.random.Generator, lo: float, hi: float) -> np.ndarray:
    # stretch the region's p1..p99 luminance to full range, then an S-curve —
    # crater-floor HiRISE imagery is low-contrast and washes out otherwise
    t = (gray.astype(np.float32) - lo) / max(hi - lo, 1.0)
    t = np.clip(t, 0.0, 1.0)
    t = t * t * (3.0 - 2.0 * t)  # smoothstep S-curve
    rgb = SHADOW[None, None, :] + t[:, :, None] * (HIGHLIGHT - SHADOW)[None, None, :]
    # per-pixel noise breaks 8-bit banding on smooth areas
    rgb += rng.normal(0.0, 1.5, size=rgb.shape).astype(np.float32)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def main() -> None:
    ortho_png, bbox_json, zmin, zmax, source, height_res_m, tex_m_per_px, out_dir = sys.argv[1:9]
    tex_m_per_px = float(tex_m_per_px)
    bbox = json.load(open(bbox_json))
    if '--meta-only' in sys.argv:
        write_meta(bbox, zmin, zmax, source, height_res_m, tex_m_per_px, out_dir)
        return

    img = np.asarray(Image.open(ortho_png).convert('L'))
    want_w = int(bbox['width_m'] / tex_m_per_px)
    want_h = int(bbox['height_m'] / tex_m_per_px)
    if img.shape != (want_h, want_w):
        # gdal -projwin snaps to source pixels; pad/crop the few edge pixels
        canvas = np.zeros((want_h, want_w), dtype=np.uint8)
        h = min(want_h, img.shape[0])
        w = min(want_w, img.shape[1])
        canvas[:h, :w] = img[:h, :w]
        img = canvas

    tile_m = bbox['chunk_m']
    px_per_tile = int(round(tile_m / tex_m_per_px))  # 1024 for HiRISE, 512 for CTX
    assert abs(tile_m / tex_m_per_px - px_per_tile) < 1e-9, 'chunk_m must divide evenly by tex_m_per_px'

    # percentiles on a strided subsample — HiRISE ortho is ~226 MP, full
    # np.percentile over the masked array would spike ~1 GB
    sub = img[::4, ::4]
    lo, hi = np.percentile(sub[sub > 0], [1, 99])  # ignore nodata black
    rng = np.random.default_rng(20260705)
    for cy in range(bbox['chunks_y']):
        for cx in range(bbox['chunks_x']):
            tile = img[cy * px_per_tile:(cy + 1) * px_per_tile,
                       cx * px_per_tile:(cx + 1) * px_per_tile]
            out = Image.fromarray(tint(tile, rng, lo, hi))
            out.save(f'{out_dir}/tex/{cx}_{cy}.webp', quality=85, method=6)

    write_meta(bbox, zmin, zmax, source, height_res_m, tex_m_per_px, out_dir)
    print(f'wrote {bbox["chunks_x"] * bbox["chunks_y"]} tiles + meta.json to {out_dir}')


def write_meta(bbox, zmin, zmax, source, height_res_m, tex_m_per_px, out_dir) -> None:
    px_per_tile = int(round(bbox['chunk_m'] / tex_m_per_px))
    meta = {
        'crs': CRS_LABEL,
        'origin_x': bbox['ulx'],
        'origin_y': bbox['uly'],
        'width_m': bbox['width_m'],
        'height_m': bbox['height_m'],
        'chunk_m': bbox['chunk_m'],
        'chunks_x': bbox['chunks_x'],
        'chunks_y': bbox['chunks_y'],
        'z_min': float(zmin),
        'z_max': float(zmax),
        'height_res_m': float(height_res_m),
        'tex_tile_px': px_per_tile,
        'tex_m_per_px': tex_m_per_px,
        'source': source,
        'sol_range': [bbox['sol_min'], bbox['sol_max']],
    }
    with open(f'{out_dir}/meta.json', 'w') as f:
        json.dump(meta, f, indent=2)


if __name__ == '__main__':
    main()
