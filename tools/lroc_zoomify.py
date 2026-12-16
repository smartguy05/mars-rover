#!/usr/bin/env python3
"""Fetch a pixel window of an LROC RDR product from the LROC data site's Zoomify tiles.

    lroc_zoomify.py <browse-path> <out.png> <x0> <y0> <w> <h> [--level-down N] [--jobs J]

<browse-path> is the product path under the site's estore, e.g.
  EXTRAS/BROWSE/NAC_DTM/APOLLO17_2M/NAC_DTM_APOLLO17_2M_SHADE.PYR.TIF
(x0, y0, w, h) is the window in full-resolution pixels of that product. With
--level-down N the window is read N pyramid levels below full resolution (each
level halves the size), and x0/y0/w/h are still given at full resolution.
The window is written as an 8-bit PNG (grey, or RGB for colour products).

Why tiles: the PDS archive host (pds.lroc.im-ldi.com) now redirects every file to
another host, while data.lroc.im-ldi.com serves the pyramidal browse TIFFs as
256 px JPEG tiles (`/ptif/zoomify/...`). The tiles are 8-bit and JPEG-compressed,
so elevation browses are quantised; tools/lroc_dtm.py rebuilds usable heights
from them. Tiles are cached under work/lroc/ so re-runs cost nothing.
"""
import argparse
import math
import os
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image

SITE = 'https://data.lroc.im-ldi.com/ptif/zoomify/ser/estore/lroc/web/LRO-L-LROC-5-RDR-V1.0/LROLRC_2001/'
UA = 'Mozilla/5.0 (X11; Linux x86_64) terrain-preprocess'
CACHE = 'work/lroc'


def get(url: str, tries: int = 5) -> bytes:
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001 - network flakiness: retry, then give up
            if i == tries - 1:
                raise RuntimeError(f'{url}: {e}') from e
            time.sleep(2 * (i + 1))
    raise AssertionError


class Pyramid:
    def __init__(self, path: str):
        self.path = path
        self.base = SITE + path
        self.cache = os.path.join(CACHE, path.replace('/', '_'))
        os.makedirs(self.cache, exist_ok=True)
        props = os.path.join(self.cache, 'ImageProperties.xml')
        if not os.path.exists(props):
            with open(props, 'wb') as f:
                f.write(get(self.base + '/ImageProperties.xml'))
        a = ET.parse(props).getroot().attrib
        self.w, self.h, self.ts = int(a['WIDTH']), int(a['HEIGHT']), int(a['TILESIZE'])
        # Zoomify levels: 0 = smallest (fits one tile) ... top = full resolution
        sizes = [(self.w, self.h)]
        while sizes[-1][0] > self.ts or sizes[-1][1] > self.ts:
            w, h = sizes[-1]
            sizes.append(((w + 1) // 2, (h + 1) // 2))
        self.sizes = sizes[::-1]
        self.top = len(self.sizes) - 1
        self.offsets = []
        n = 0
        for w, h in self.sizes:
            self.offsets.append(n)
            n += math.ceil(w / self.ts) * math.ceil(h / self.ts)

    def tile(self, level: int, tx: int, ty: int) -> np.ndarray:
        cols = math.ceil(self.sizes[level][0] / self.ts)
        idx = self.offsets[level] + ty * cols + tx
        fn = os.path.join(self.cache, f'{level}_{tx}_{ty}.jpg')
        if not os.path.exists(fn):
            data = get(f'{self.base}/TileGroup{idx // 256}/{level}-{tx}-{ty}.jpg')
            tmp = fn + '.part'
            with open(tmp, 'wb') as f:
                f.write(data)
            os.replace(tmp, fn)
        im = Image.open(fn)
        im.load()
        return np.asarray(im)

    def window(self, x0: int, y0: int, w: int, h: int, down: int = 0, jobs: int = 8) -> np.ndarray:
        level = self.top - down
        s = 2 ** down
        lw, lh = self.sizes[level]
        X0, Y0 = x0 // s, y0 // s
        W, H = max(1, w // s), max(1, h // s)
        tx0, ty0 = max(0, X0 // self.ts), max(0, Y0 // self.ts)
        tx1 = min(math.ceil(lw / self.ts), (X0 + W - 1) // self.ts + 1)
        ty1 = min(math.ceil(lh / self.ts), (Y0 + H - 1) // self.ts + 1)
        coords = [(tx, ty) for ty in range(ty0, ty1) for tx in range(tx0, tx1)]
        with ThreadPoolExecutor(jobs) as ex:
            tiles = list(ex.map(lambda c: self.tile(level, *c), coords))
        ch = 3 if any(t.ndim == 3 for t in tiles) else 1
        out = np.zeros((H, W, ch), np.uint8)
        for (tx, ty), t in zip(coords, tiles):
            if t.ndim == 2:
                t = t[:, :, None]
            if t.shape[2] != ch:
                t = np.repeat(t[:, :, :1], ch, axis=2)
            px, py = tx * self.ts - X0, ty * self.ts - Y0
            sx0, sy0 = max(0, -px), max(0, -py)
            dx0, dy0 = max(0, px), max(0, py)
            cw = min(t.shape[1] - sx0, W - dx0)
            chh = min(t.shape[0] - sy0, H - dy0)
            if cw > 0 and chh > 0:
                out[dy0:dy0 + chh, dx0:dx0 + cw] = t[sy0:sy0 + chh, sx0:sx0 + cw]
        return out[:, :, 0] if ch == 1 else out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('out')
    ap.add_argument('x0', type=int)
    ap.add_argument('y0', type=int)
    ap.add_argument('w', type=int)
    ap.add_argument('h', type=int)
    ap.add_argument('--level-down', type=int, default=0)
    ap.add_argument('--jobs', type=int, default=8)
    a = ap.parse_args()
    p = Pyramid(a.path)
    img = p.window(a.x0, a.y0, a.w, a.h, a.level_down, a.jobs)
    Image.fromarray(img).save(a.out)
    print(f'{a.path}: {p.w}x{p.h} -> {a.out} {img.shape}', file=sys.stderr)


if __name__ == '__main__':
    main()
