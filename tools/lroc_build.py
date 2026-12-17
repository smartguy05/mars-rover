#!/usr/bin/env python3
"""Build a mission's terrain from LROC NAC DTM products (source kind lroc-geotiff).

Called by tools/preprocess.sh, which exports the mission definition
(tools/missions/<id>.sh) and writes work/<id>/bbox.json (tools/compute_bbox.mjs).

Sources, all from the LROC RDR archive on PDS_BASE (pds.mcp.nasa.gov, an S3
bucket behind CloudFront that answers ranged GETs; see fetch_*):

  DTM          the main 32-bit GeoTIFF DTM (Apollo 17: the 2 m strip mosaic)
  FILL_DTM     the coarser site DTM (5 m) that fills the main one's holes and
               gives the backdrop's heights
  ORTHO        the main orthophoto mosaic (0.6 m, float32 I/F, PDS3 .IMG)
  FILL_ORTHO   the coarser orthophoto mosaic (1.2 m, int16) for its gaps
  BACKDROP_ORTHO  a coarse orthophoto mosaic (5 m) for the backdrop texture

Optional (Apollo 15; unset for Apollo 17, whose build they leave unchanged):

  ORTHO_SEAMS  guide lines "x0,z0,x1,z1;..." (world m) along seams inside ORTHO
               where two images meet with a brightness step (level_seams)
  BACKDROP_EXTRA_DTM / _ORTHO  a further NAC DTM + orthophoto (same CRS) for the
               backdrop only, beyond FILL_DTM; BACKDROP_EXTRA_SUN ('az el') and
               SUN: the extra orthophoto's baked shading is swapped for SUN's
  BACKDROP_GLOBAL_DTM / _ORTHO  global WAC tiles (GLD100 100 m heights, WAC
               100 m mosaic; their own CRS, reprojected) for the backdrop beyond
               every NAC product; paths may climb out of PDS_BASE with '..'
  BACKDROP_EXTRA_LEVEL=global  the extra orthophoto's brightness level is taken
               from the global WAC mosaic (level_extra_by_global) instead of the
               two NAC orthophotos' overlap, where that overlap is too thin
  BACKDROP_KNEE  grey level above which the backdrop texture's highlights roll
               off smoothly toward 255 instead of clipping there (backdrop_knee):
               massif slopes facing a high sun are brighter than anything in the
               play area whose I/F stretch the backdrop shares

  TEX_EDGE=shared  tiles resampled so neighbouring chunks share their edge
               texels (edge_tile; meta.json tex_edge: the game maps uv to match)

TILES_ONLY=1 (preprocess.sh --tiles-only) rewrites only tex/ (and meta.json's
tex_edge) from the cached ortho_tex.png; then rerun far_tiles.py, the backdrop
(--backdrop-only) and backdrop_match.py --force, which read the tiles.
BACKDROP_ONLY=1 (preprocess.sh --backdrop-only) rewrites only the backdrop
texture and heightmap and meta.json's `backdrop` (heights and tiles untouched,
their z range kept from the committed meta.json); rerun backdrop_match.py
--force afterwards.

The GeoTIFFs are downloaded whole; of the .IMG mosaics only the rows and
columns over the play area are kept (row ranges fetched in parts, cached), so
the 10 GB 0.6 m mosaic costs ~1 GB. All products share one CRS: equirectangular
on the IAU Moon sphere with standard parallel LAT_TS_DEG and central meridian
CENTER_LON_DEG, which is the game's CRS (src/world/coords.ts) shifted in x by
radians(CENTER_LON_DEG) * R * cos(LAT_TS). The play-area grid is snapped to the
main DTM's pixel centres, so the heights are its samples, unresampled.

Steps, each cached under work/<id>/ (delete a file to redo that step):

  heights.npy    main DTM on the play-area grid, holes filled from FILL_DTM
                 (offset to meet the rim, blended over BLEND_PX)
  ortho_tex.png  ORTHO resampled (area average) to ORTHO_MPP on the game grid,
                 gaps from FILL_ORTHO matched in brightness and feathered over
                 FEATHER_M (small holes, crater floors in deep shadow, are
                 filled dark instead: shadow_holes), one linear 8-bit stretch
                 of the I/F (kept from ortho_stretch.json when that exists, so
                 a rebuild only changes the tiles it has to). No seam
                 levelling between strips: the mosaic's strips are already
                 equalised in I/F (README multipliers) and no column-long step
                 is left; what differs between strips is the sun they were
                 taken under. Seams inside one orthophoto (ORTHO_SEAMS) are
                 levelled.
  write          height_full.png, height_mini.png, tex/, backdrop_*, meta.json
"""
import json
import math
import os
import posixpath
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

Image.MAX_IMAGE_PIXELS = None
E = os.environ
WORK = E['WORK']
TERRAIN = E['TERRAIN']
CACHE = E.get('PDS_CACHE', 'work/pds')  # downloads (untrusted data) live in their own directory
os.makedirs(WORK, exist_ok=True)
os.makedirs(CACHE, exist_ok=True)
os.makedirs(f'{TERRAIN}/tex', exist_ok=True)

R = float(E['RADIUS_M'])
LAT_TS = float(E['LAT_TS_DEG'])
KX = math.cos(math.radians(LAT_TS))
X_SHIFT = math.radians(float(E['CENTER_LON_DEG'])) * R * KX  # game CRS x = product CRS x + X_SHIFT
TEX = float(E['ORTHO_MPP'])
UA = {'User-Agent': 'Mozilla/5.0 (generic)'}
NODATA_F = -1e30
bbox = json.load(open(f'{WORK}/bbox.json'))


def log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


# ------------------------------------------------------------------- fetching

def http(url: str, rng: tuple[int, int] | None = None) -> bytes:
    h = dict(UA)
    if rng:
        h['Range'] = f'bytes={rng[0]}-{rng[1] - 1}'
    for k in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=120) as r:
                data = r.read()
            if rng and len(data) != rng[1] - rng[0]:
                raise IOError(f'short read {len(data)} of {rng[1] - rng[0]}')
            return data
        except (urllib.error.URLError, IOError, TimeoutError) as e:
            wait = 30 * (k + 1)
            if isinstance(e, urllib.error.HTTPError) and e.code == 429:
                wait = int(e.headers.get('Retry-After', 600))
                if wait > 900:
                    raise SystemExit(f'{url}: rate limited, retry after {wait} s')
            log(f'  {url}: {e}; retrying in {wait} s')
            time.sleep(wait)
    raise SystemExit(f'{url}: giving up')


def pds_url(rel: str) -> str:
    """URL of a product path relative to PDS_BASE ('..' allowed: other directories of the volume)."""
    base, path = E['PDS_BASE'].split('/data/store/', 1)
    return f'{base}/data/store/{posixpath.normpath(f"{path}/{rel}")}'


def fetch_file(rel: str) -> str:
    """Whole product file, cached in CACHE."""
    fn = f'{CACHE}/{os.path.basename(rel)}'
    if not os.path.exists(fn):
        url = pds_url(rel)
        log(f'  download {url}')
        tmp = fn + '.part'
        subprocess.run(['curl', '-sS', '-f', '-L', '-C', '-', '-A', UA['User-Agent'], '-o', tmp, url], check=True)
        os.replace(tmp, fn)
    return fn


def gdal_geo(fn: str) -> dict:
    """Size, geotransform and nodata of a local raster (gdalinfo -json)."""
    j = json.loads(subprocess.run(['gdalinfo', '-json', fn], check=True, capture_output=True, text=True).stdout)
    gt = j['geoTransform']
    return {'w': j['size'][0], 'h': j['size'][1], 'x0': gt[0], 'dx': gt[1], 'y0': gt[3], 'dy': gt[5],
            'nodata': j['bands'][0].get('noDataValue')}


def img_layout(rel: str) -> dict:
    """Array layout of a PDS3 .IMG from its PDS4 label, geotransform from GDAL's PDS3 reading."""
    xml = fetch_file(rel[:-4] + '.xml')
    ns = {'p': 'http://pds.nasa.gov/pds4/pds/v1'}
    arr = ET.parse(xml).getroot().find('.//p:Array_2D_Image', ns)
    off = int(arr.find('p:offset', ns).text)
    dtype = {'IEEE754LSBSingle': '<f4', 'SignedLSB2': '<i2', 'UnsignedLSB2': '<u2', 'UnsignedByte': 'u1'}[
        arr.find('p:Element_Array/p:data_type', ns).text]
    n = {a.find('p:axis_name', ns).text: int(a.find('p:elements', ns).text) for a in arr.findall('p:Axis_Array', ns)}
    # GDAL reads the attached PDS3 header for the geotransform (the PDS4 labels of
    # these mosaics give |x| of the corner without the half-pixel and the sign)
    head = f'{CACHE}/{os.path.basename(rel)[:-4]}.head.IMG'
    if not os.path.exists(head):
        # header + one image row is enough for the PDS driver to read the label
        open(head, 'wb').write(http(pds_url(rel), (0, off + n['Sample'] * np.dtype(dtype).itemsize)))
    g = subprocess.run(['gdalinfo', '-json', head], capture_output=True, text=True)
    j = json.loads(g.stdout)
    gt = j['geoTransform']
    return {'offset': off, 'dtype': dtype, 'w': n['Sample'], 'h': n['Line'],
            'x0': gt[0], 'dx': gt[1], 'y0': gt[3], 'dy': gt[5]}


def fetch_img_window(rel: str, x0: float, y0: float, x1: float, y1: float, part_rows: int = 1024) -> str:
    """Rows/columns of a PDS3 .IMG over product-CRS box (x0, y1)-(x1, y0) -> local raw file + VRT."""
    L = img_layout(rel)
    c0 = max(0, int(math.floor((x0 - L['x0']) / L['dx'])))
    c1 = min(L['w'], int(math.ceil((x1 - L['x0']) / L['dx'])))
    r0 = max(0, int(math.floor((L['y0'] - y0) / -L['dy'])))
    r1 = min(L['h'], int(math.ceil((L['y0'] - y1) / -L['dy'])))
    base = f'{CACHE}/{os.path.basename(rel)[:-4]}_r{r0}-{r1}_c{c0}-{c1}'
    vrt = base + '.vrt'
    if os.path.exists(vrt):
        return vrt
    isz = np.dtype(L['dtype']).itemsize
    row = L['w'] * isz
    with open(base + '.raw.part', 'wb') as out:
        for a in range(r0, r1, part_rows):
            b = min(r1, a + part_rows)
            pf = f'{base}.{a}.part'
            if not os.path.exists(pf):
                data = http(pds_url(rel), (L['offset'] + a * row, L['offset'] + b * row))
                blk = np.frombuffer(data, L['dtype']).reshape(b - a, L['w'])[:, c0:c1]
                blk.tofile(pf)
            out.write(open(pf, 'rb').read())
            os.remove(pf)
            log(f'  {os.path.basename(rel)}: rows {b - r0}/{r1 - r0}')
    os.replace(base + '.raw.part', base + '.raw')
    gdt = {'<f4': 'Float32', '<i2': 'Int16', '<u2': 'UInt16', 'u1': 'Byte'}[L['dtype']]
    nod = {'<f4': '-3.4028226550889045e+38', '<i2': '-32768', '<u2': '0', 'u1': '0'}[L['dtype']]
    open(vrt, 'w').write(f'''<VRTDataset rasterXSize="{c1 - c0}" rasterYSize="{r1 - r0}">
  <GeoTransform>{L["x0"] + c0 * L["dx"]!r}, {L["dx"]!r}, 0, {L["y0"] + r0 * L["dy"]!r}, 0, {L["dy"]!r}</GeoTransform>
  <VRTRasterBand dataType="{gdt}" band="1" subClass="VRTRawRasterBand">
    <NoDataValue>{nod}</NoDataValue>
    <SourceFilename relativeToVRT="1">{os.path.basename(base)}.raw</SourceFilename>
    <ImageOffset>0</ImageOffset><PixelOffset>{isz}</PixelOffset><LineOffset>{(c1 - c0) * isz}</LineOffset>
    <ByteOrder>LSB</ByteOrder>
  </VRTRasterBand>
</VRTDataset>
''')
    return vrt


def fetch_global_window(rel: str, x0: float, y0: float, x1: float, y1: float) -> str:
    """Window of a global LROC tile (another CRS: WAC GLD100) over product-CRS box (x0, y0)-(x1, y1).

    The tile's own CRS and its scale/offset come from GDAL's reading of the attached
    PDS3 header; the VRT carries them, so warp(..., t_srs=...) reprojects it.
    """
    head = f'{CACHE}/{os.path.basename(rel)[:-4]}.head.IMG'
    L = img_layout(rel)
    j = json.loads(subprocess.run(['gdalinfo', '-json', head], check=True, capture_output=True, text=True).stdout)
    r_tile = float(re.search(r'ELLIPSOID\["[^"]*",([0-9.]+)', j['coordinateSystem']['wkt']).group(1))
    lat_ts_t = float(re.search(r'standard parallel",([-0-9.]+)', j['coordinateSystem']['wkt']).group(1))
    lon0_t = float(re.search(r'(?:natural origin|Central_Meridian)",([-0-9.]+)', j['coordinateSystem']['wkt']).group(1))
    # product-CRS box -> lon/lat -> the tile's CRS (both equirectangular)
    lon = lambda x: math.degrees((x + X_SHIFT) / (R * KX))  # noqa: E731
    lat = lambda y: math.degrees(y / R)  # noqa: E731
    tx = lambda lo: math.radians(lo - lon0_t) * r_tile * math.cos(math.radians(lat_ts_t))  # noqa: E731
    ty = lambda la: math.radians(la) * r_tile  # noqa: E731
    vrt = fetch_img_window(rel, tx(lon(x0)), ty(lat(y0)), tx(lon(x1)), ty(lat(y1)))
    b = j['bands'][0]
    txt = open(vrt).read()
    if '<SRS>' not in txt:
        from xml.sax.saxutils import escape
        txt = txt.replace('<GeoTransform>', f'<SRS>{escape(j["coordinateSystem"]["wkt"])}</SRS>\n  <GeoTransform>', 1)
        txt = txt.replace('<ByteOrder>LSB</ByteOrder>', '<ByteOrder>LSB</ByteOrder>'
                          f'<Offset>{b.get("offset", 0.0)!r}</Offset><Scale>{b.get("scale", 1.0)!r}</Scale>', 1)
        open(vrt, 'w').write(txt)
    return vrt


def warp(src: str, x0: float, y0: float, x1: float, y1: float, res: float, rs: str,
         t_srs: str | None = None) -> np.ndarray:
    """src resampled onto the product-CRS grid with corners (x0, y0) top-left, (x1, y1) bottom-right.

    Neither side carries an SRS here (all products share one), so gdalwarp only
    resamples — unless t_srs (a raster in the product CRS) is given, for a source in
    another CRS. Returns float32 with NaN for nodata.
    """
    out = f'{WORK}/_warp.bin'
    for f in (out, out[:-4] + '.hdr', out + '.aux.xml'):
        if os.path.exists(f):
            os.remove(f)
    nx, ny = int(round((x1 - x0) / res)), int(round((y0 - y1) / res))
    srs = ['-t_srs', subprocess.run(['gdalsrsinfo', '-o', 'wkt', t_srs], check=True, capture_output=True,
                                    text=True).stdout.strip()] if t_srs else []
    subprocess.run(['gdalwarp', '-q', '-overwrite', '-of', 'ENVI', '-ot', 'Float32', '-r', rs, *srs,
                    '-te', repr(x0), repr(y1), repr(x1), repr(y0), '-ts', str(nx), str(ny),
                    '-dstnodata', 'nan', '-wm', '2048', '-multi', '-wo', 'NUM_THREADS=ALL_CPUS',
                    src, out], check=True)
    a = np.fromfile(out, '<f4').reshape(ny, nx)
    a = np.where(a < NODATA_F, np.nan, a).astype(np.float32)
    os.remove(out)
    return a


# ---------------------------------------------------------------- geometry

dtm_fn = fetch_file(E['DTM'])
D = gdal_geo(dtm_fn)
DTM_RES = D['dx']
ulx_p, uly_p = bbox['ulx'] - X_SHIFT, bbox['uly']  # play box in product CRS
ix0 = int(round((ulx_p - D['x0']) / DTM_RES - 0.5))
iy0 = int(round((D['y0'] - uly_p) / DTM_RES - 0.5))
W = int(round(bbox['width_m'] / DTM_RES))
H = int(round(bbox['height_m'] / DTM_RES))
# CRS of sample (0, 0)'s centre = world (0, 0)
OX_P = D['x0'] + (ix0 + 0.5) * DTM_RES
OY_P = D['y0'] - (iy0 + 0.5) * DTM_RES
origin_x, origin_y = OX_P + X_SHIFT, OY_P
log(f'play area: {W}x{H} samples at {DTM_RES} m from DTM px ({ix0}, {iy0}); origin {origin_x:.2f}, {origin_y:.2f}')
BLEND_PX = 24
MARGIN_M = 512.0  # fetched around the play area (hole offsets, seam levelling)


# ----------------------------------------------------------------- heights

def fill_holes(h: np.ndarray, f: np.ndarray, blend_px: int) -> tuple[np.ndarray, dict]:
    """Fill NaNs of h from f, offset so that the two meet at each hole's rim, blended over blend_px."""
    hole = ~np.isfinite(h)
    stats = {'hole_px': int(hole.sum())}
    if not hole.any():
        return h, stats
    if not np.isfinite(f[hole]).all():
        raise SystemExit('the fill DTM does not cover every hole')
    # a DTM's edge pixels next to its own nodata are often off: drop 2 px
    hole = ndi.binary_dilation(hole, iterations=2)
    d = np.where(~hole & np.isfinite(f), h - f, 0.0)
    w = (~hole & np.isfinite(f)).astype(np.float64)
    # offset field: (h - f) near the rims, diffused into the holes
    ring = ndi.binary_dilation(hole, iterations=3 * blend_px) & ~hole
    w *= ring
    off = np.zeros_like(d)
    have = np.zeros(h.shape, bool)
    for sig in (blend_px / 2, blend_px * 2, blend_px * 8, blend_px * 32):
        # wide scales on a coarser grid (same result to well under a centimetre, far faster)
        q = max(1, int(sig // 6))
        if q > 1:
            Hq, Wq = -(-h.shape[0] // q), -(-h.shape[1] // q)
            pad = ((0, Hq * q - h.shape[0]), (0, Wq * q - h.shape[1]))
            dq = np.pad(d * w, pad).reshape(Hq, q, Wq, q).sum((1, 3))
            wq = np.pad(w, pad).reshape(Hq, q, Wq, q).sum((1, 3))
            up = lambda a: ndi.zoom(a, q, order=1)[:h.shape[0], :h.shape[1]]  # noqa: E731
            num, den = up(ndi.gaussian_filter(dq, sig / q)), up(ndi.gaussian_filter(wq, sig / q)) / 1.0
            num, den = num / (q * q), den / (q * q)
        else:
            num = ndi.gaussian_filter(d * w, sig)
            den = ndi.gaussian_filter(w, sig)
        new = (den > 1e-3) & ~have
        off[new] = num[new] / den[new]
        have |= new
    if not have[hole].all():
        off[hole & ~have] = np.median(d[w > 0])
    filled = np.where(hole, f + off, h)
    dist = ndi.distance_transform_edt(~hole)
    wm = np.clip(dist / blend_px, 0, 1)
    out = wm * np.where(hole, 0, h) + (1 - wm) * (f + off)
    out[hole] = filled[hole]
    rim = ring & (dist <= blend_px)
    stats.update({'offset_median_m': float(np.median(off[hole])), 'offset_p5_p95_m':
                  [float(np.percentile(off[hole], 5)), float(np.percentile(off[hole], 95))],
                  'rim_rms_m': float(np.sqrt(np.mean(d[rim & (w > 0)] ** 2))) if (rim & (w > 0)).any() else 0.0})
    return out.astype(np.float32), stats


def heights() -> np.ndarray:
    out = f'{WORK}/heights.npy'
    if os.path.exists(out):
        return np.load(out)
    m = int(MARGIN_M / DTM_RES)
    x0, y0 = OX_P - (m + 0.5) * DTM_RES, OY_P + (m + 0.5) * DTM_RES
    x1, y1 = x0 + (W + 2 * m) * DTM_RES, y0 - (H + 2 * m) * DTM_RES
    log('heights: main DTM')
    h = warp(dtm_fn, x0, y0, x1, y1, DTM_RES, 'near')  # pixel-aligned: plain samples
    log('heights: fill DTM')
    f = warp(fetch_file(E['FILL_DTM']), x0, y0, x1, y1, DTM_RES, 'cubic')
    both = np.isfinite(h) & np.isfinite(f)
    diff = (h - f)[both]
    log(f'  main - fill over the overlap: median {np.median(diff):+.2f} m, MAD {np.median(np.abs(diff - np.median(diff))):.2f} m')
    h, st = fill_holes(h, f, BLEND_PX)
    log(f'  holes: {st}')
    h = h[m:m + H, m:m + W]
    if not np.isfinite(h).all():
        raise SystemExit('holes left in the heightmap')
    np.save(out, h)
    json.dump({'main_minus_fill_median_m': float(np.median(diff)), **st}, open(f'{WORK}/fill_stats.json', 'w'), indent=1)
    return h


# ------------------------------------------------------------------- ortho

FEATHER_M = 40.0


def ortho_window():
    """Product-CRS corners of the texture grid (texel edges) plus MARGIN_M, and its size in texels."""
    mt = int(MARGIN_M / TEX)
    nx = int(round(bbox['width_m'] / TEX)) + 2 * mt
    ny = int(round(bbox['height_m'] / TEX)) + 2 * mt
    # world x of texel col c's centre is (c + 0.5) * TEX, world 0 = OX_P
    x0 = OX_P - mt * TEX
    y0 = OY_P + mt * TEX
    return x0, y0, x0 + nx * TEX, y0 - ny * TEX, mt


SHADOW_HOLE_M2 = 250_000.0  # main-mosaic holes smaller than this are crater shadows
SHADOW_RING_PX = 20  # main-mosaic texels around a shadow hole that set its darkness
SHADOW_GRAIN = 0.25  # how much of the fill's own contrast a shadow hole keeps


def shadow_holes(nod: np.ndarray, nq: np.ndarray, q: int, v: np.ndarray, fo: np.ndarray) -> None:
    """Fills the main mosaic's small holes, in place in `fo`, as the shadows they are.

    The 0.6 m mosaic has no data where a crater floor lies in deep shadow; the
    1.2 m mosaic covers those spots from an image taken under another sun, so
    pasted in they show as lit, blocky patches inside dark craters (Van Serg's
    floor at Station 9, five more on Apollo 17). Small holes get the darkness of
    the main mosaic's ground right around them instead, keeping a trace of the
    fill's texture as grain. Large holes (the gaps between strips) keep the fill.
    """
    lab, n = ndi.label(nq)
    if n == 0:
        return
    area = ndi.sum(nq, lab, range(1, n + 1)) * (q * TEX) ** 2
    pad = SHADOW_RING_PX + 2 * q
    for k, sl in enumerate(ndi.find_objects(lab)):
        if area[k] >= SHADOW_HOLE_M2:
            continue
        r = slice(max(0, sl[0].start * q - pad), min(nod.shape[0], sl[0].stop * q + pad))
        c = slice(max(0, sl[1].start * q - pad), min(nod.shape[1], sl[1].stop * q + pad))
        m = nod[r, c]
        ring = ndi.binary_dilation(m, iterations=SHADOW_RING_PX) & ~m
        if not m.any() or not ring.any():
            continue
        dark = float(np.percentile(v[r, c][ring], 10))
        g = fo[r, c][m]
        fo[r, c][m] = dark + SHADOW_GRAIN * (g - np.median(g))
        # around the hole the feather below still mixes in the fill (on its
        # coarse grid, right up to the rim): there it must be the main mosaic
        vv = v[r, c]
        keep = ~m & np.isfinite(vv)
        fo[r, c][keep] = vv[keep]
        log(f'  shadow hole {area[k]:.0f} m2 at texel ({(r.start + r.stop) // 2}, {(c.start + c.stop) // 2}):'
            f' fill median {np.median(g):.1f} -> I/F {dark:.1f}')


SEAM_SEARCH_M = 50.0  # the seam is looked for this far either side of its guide line
SEAM_BAND_M = 4.0  # brightness compared over this width on each side of it
SEAM_FADE_M = 150.0  # the correction fades out over this distance from the seam
SEAM_ALONG_M = 64.0  # the step is smoothed over this length along the seam


def level_seams(img: np.ndarray, seams: str) -> None:
    """Levels the brightness step at the seams of a two-image orthophoto, in place.

    Each image of the Apollo 15 2 m DTM is a mosaic of the left and right NAC
    images; where they meet, the two (taken at different emission angles) differ in
    brightness by up to ~8 % on the Apennine Front's slopes. `seams` holds guide
    lines "x0,z0,x1,z1;..." (world m, the play area's grid) roughly along each seam.
    The seam is traced as the path of the largest left/right step within
    SEAM_SEARCH_M of its guide (dynamic programming, at most one texel sideways per
    texel down), the step along it is measured (median over SEAM_ALONG_M, then
    smoothed), and half of it is taken off each side, fading out over SEAM_FADE_M.
    """
    H, Wd = img.shape
    k = max(2, int(round(SEAM_BAND_M / TEX)))
    srch = int(SEAM_SEARCH_M / TEX)
    fade = SEAM_FADE_M / TEX
    for spec in seams.split(';'):
        x0, z0, x1, z1 = (float(v) / TEX for v in spec.split(','))
        r0, r1 = max(0, int(z0)), min(H, int(z1))
        rows = np.arange(r0, r1)
        guide = x0 + (x1 - x0) * (rows - z0) / (z1 - z0)
        cols = np.round(guide[:, None] + np.arange(-srch, srch + 1)[None, :]).astype(int)
        cols = np.clip(cols, k, Wd - k - 1)
        cs = np.cumsum(np.pad(img[r0:r1], ((0, 0), (1, 0))), axis=1)
        rr = np.arange(r1 - r0)[:, None]
        step = (cs[rr, cols + k + 1] - cs[rr, cols + 1]) / k - (cs[rr, cols] - cs[rr, cols - k]) / k
        # path of the largest |step|, smoothed along the seam so terrain edges do not win
        sc = ndi.uniform_filter1d(np.abs(step), 32, axis=0)
        acc = sc.copy()
        back = np.zeros(acc.shape, np.int8)
        for i in range(1, len(rows)):
            prev = np.stack([np.r_[-np.inf, acc[i - 1, :-1]], acc[i - 1], np.r_[acc[i - 1, 1:], -np.inf]])
            j = np.argmax(prev, axis=0)
            back[i] = j - 1
            acc[i] += prev[j, np.arange(prev.shape[1])]
        path = np.zeros(len(rows), int)
        path[-1] = int(np.argmax(acc[-1]))
        for i in range(len(rows) - 1, 0, -1):
            path[i - 1] = path[i] + back[i, path[i]]
        sv = step[np.arange(len(rows)), path]
        n = int(SEAM_ALONG_M / TEX)
        med = np.array([np.median(sv[max(0, i - n // 2):i + n // 2 + 1]) for i in range(0, len(sv), 8)])
        med = np.interp(np.arange(len(sv)), np.arange(0, len(sv), 8), med)
        s = ndi.gaussian_filter1d(med, n / 2, mode='nearest')
        # the correction tapers in over SEAM_FADE_M at the guide's ends inside the image
        taper = np.ones(len(rows))
        for end, inside in ((0, r0 > 0), (len(rows) - 1, r1 < H)):
            if inside:
                taper = np.minimum(taper, np.clip(np.abs(np.arange(len(rows)) - end) / fade, 0, 1))
        s *= taper
        seam_c = cols[np.arange(len(rows)), path].astype(np.float64)
        cc = np.arange(Wd)[None, :]
        for a in range(0, len(rows), 1024):
            b = min(len(rows), a + 1024)
            d = cc - seam_c[a:b, None] - 0.5  # > 0: right of the seam
            f = np.clip(1 - np.abs(d) / fade, 0, 1)
            img[r0 + a:r0 + b] -= (np.sign(d) * f * (s[a:b, None] / 2)).astype(img.dtype)
        log(f'  seam {spec}: step along it median {np.median(s):+.3f}, p5..p95'
            f' {np.percentile(s, 5):+.3f}..{np.percentile(s, 95):+.3f}; path x {seam_c.min() * TEX:.0f}..'
            f'{seam_c.max() * TEX:.0f} m')


def ortho() -> tuple[np.ndarray, tuple[float, float]]:
    """8-bit texture on the play-area grid, and the linear map (I/F lo, hi) -> 0..255 it used."""
    out = f'{WORK}/ortho_tex.png'
    if os.path.exists(out) and os.path.exists(f'{WORK}/ortho_stretch.json'):
        return np.asarray(Image.open(out)), tuple(json.load(open(f'{WORK}/ortho_stretch.json'))['if_lo_hi'])
    x0, y0, x1, y1, mt = ortho_window()
    pad = 8.0
    log('ortho: main mosaic')
    src = fetch_img_window(E['ORTHO'], x0 - pad, y0 + pad, x1 + pad, y1 - pad)
    v = warp(src, x0, y0, x1, y1, TEX, 'average')
    log('ortho: fill mosaic')
    fsrc = fetch_img_window(E['FILL_ORTHO'], x0 - pad, y0 + pad, x1 + pad, y1 - pad)
    fo = warp(fsrc, x0, y0, x1, y1, TEX, 'cubic')
    # main nodata, and shadows read as 0 I/F: treat only nodata as missing
    nod = ~np.isfinite(v)
    log(f'  main mosaic nodata: {nod.mean() * 100:.2f} % of the window')
    # brightness of the fill matched to the main mosaic: their ratio over the
    # overlap, on 4.5 m cells (on Apollo 17 the two come from the same images: 1.000)
    both = np.isfinite(v) & np.isfinite(fo)
    blk = lambda a: ndi.uniform_filter(np.nan_to_num(a), 9)[4::9, 4::9]  # noqa: E731
    bth = ndi.minimum_filter(both, 9)[4::9, 4::9]
    a_, b_ = blk(v)[bth], blk(fo)[bth]
    ok = b_ > 0
    p1 = float(np.median(a_[ok] / b_[ok]))
    log(f'  fill brightness: main = {p1:.4f} * fill ({int(ok.sum())} cells)')
    fo = (p1 * fo).astype(np.float32)
    if not np.isfinite(fo[nod]).all():
        log(f'  warning: {int((~np.isfinite(fo[nod])).sum())} texels in neither mosaic')
    fo = np.nan_to_num(fo, nan=float(np.nanmedian(v)))
    q = 4
    nq = ndi.maximum_filter(nod, q)[q // 2::q, q // 2::q]
    shadow_holes(nod, nq, q, v, fo)
    # the fill fades into the main mosaic over FEATHER_M outside its gaps
    # (distance on a 4x coarser grid: memory)
    wq = np.clip(ndi.distance_transform_edt(~nq) * q * TEX / FEATHER_M, 0, 1).astype(np.float32)
    img = np.nan_to_num(v)
    del v
    jj = (np.arange(img.shape[0]) + 0.5) / q - 0.5
    ii = (np.arange(img.shape[1]) + 0.5) / q - 0.5
    for r0 in range(0, img.shape[0], 1024):
        sl = slice(r0, r0 + 1024)
        J, I = np.meshgrid(jj[sl], ii, indexing='ij')
        wm = ndi.map_coordinates(wq, [J, I], order=1, mode='nearest').astype(np.float32)
        wm[nod[sl]] = 0
        img[sl] = wm * img[sl] + (1 - wm) * fo[sl]
    del fo
    img = img[mt:-mt, mt:-mt]
    if E.get('ORTHO_SEAMS'):
        level_seams(img, E['ORTHO_SEAMS'])
    old = f'{WORK}/ortho_stretch.json'
    if os.path.exists(old):
        # a rebuild keeps the stretch, so tiles away from a change come out byte-identical
        p_lo, p_hi = json.load(open(old))['if_lo_hi']
        log(f'  stretch kept from {old} (delete it to re-derive)')
    else:
        p_lo, p_hi = (float(p) for p in np.percentile(img[::4, ::4], [0.5, 99.7]))
    log(f'  stretch: I/F {p_lo:.4f} .. {p_hi:.4f} -> 0 .. 255')
    t = np.round(np.clip((img - p_lo) / (p_hi - p_lo), 0, 1) * 255).astype(np.uint8)
    Image.fromarray(t).save(out)
    json.dump({'if_lo_hi': [p_lo, p_hi], 'fill_ratio': p1, 'nodata_frac': float(nod.mean())},
              open(f'{WORK}/ortho_stretch.json', 'w'), indent=1)
    return t, (p_lo, p_hi)


# ------------------------------------------------------------------- write

SHADOW = np.array([float(v) for v in E['TINT_SHADOW'].split()], np.float32)
HIGHLIGHT = np.array([float(v) for v in E['TINT_HIGHLIGHT'].split()], np.float32)


def tint(gray: np.ndarray, rng) -> np.ndarray:
    t = gray.astype(np.float32) / 255
    rgb = SHADOW + t[..., None] * (HIGHLIGHT - SHADOW)
    rgb += rng.normal(0.0, 1.2, size=rgb.shape).astype(np.float32)  # breaks 8-bit banding
    return np.clip(rgb, 0, 255).astype(np.uint8)


def edge_tile(img: np.ndarray, cx: int, cy: int, px: int) -> np.ndarray:
    """Chunk (cx, cy)'s tile with its outer texel centres on the chunk's edges (TEX_EDGE=shared).

    img holds px texels per chunk, centred at (k + 0.5) texels from the chunk's edge, so
    a tile cut from it ends half a texel short of the edge: there the GPU clamps to the
    tile's own last texel, and two neighbouring chunks meet with a hard step from one
    row of texels to the next (a line wherever the camera looks along a chunk edge).
    Resampled (cubic) so that texel k sits at k / (px - 1) of the chunk, neighbours hold
    the same samples along their shared edge; the game maps u, v to match
    (src/terrain/chunkedTerrain.ts, meta.json tex_edge).
    """
    k = np.arange(px) * (px / (px - 1)) - 0.5  # texel k's centre, in img texels from the chunk's edge
    ys = np.clip(cy * px + k, 0, img.shape[0] - 1)
    xs = np.clip(cx * px + k, 0, img.shape[1] - 1)
    y0, y1 = int(math.floor(ys[0])) - 2, int(math.ceil(ys[-1])) + 3
    x0, x1 = int(math.floor(xs[0])) - 2, int(math.ceil(xs[-1])) + 3
    win = img[max(y0, 0):y1, max(x0, 0):x1].astype(np.float32)
    yy, xx = np.meshgrid(ys - max(y0, 0), xs - max(x0, 0), indexing='ij')
    out = ndi.map_coordinates(win, [yy, xx], order=3, mode='nearest')
    return np.clip(np.round(out), 0, 255).astype(np.uint8)


def write_tiles(img: np.ndarray):
    px = int(E['TEX_TILE_PX'])
    shared = E.get('TEX_EDGE') == 'shared'
    rng = np.random.default_rng(20261216)
    for f in os.listdir(f'{TERRAIN}/tex'):
        if f.endswith('.webp'):
            os.remove(f'{TERRAIN}/tex/{f}')
    for cy in range(bbox['chunks_y']):
        for cx in range(bbox['chunks_x']):
            if shared:
                tile = edge_tile(img, cx, cy, px)
            else:
                tile = img[cy * px:(cy + 1) * px, cx * px:(cx + 1) * px]
            Image.fromarray(tint(tile, rng)).save(f'{TERRAIN}/tex/{cx}_{cy}.webp', quality=82, method=6)
    log(f'  wrote {bbox["chunks_x"] * bbox["chunks_y"]} tiles')


def write_heights(h: np.ndarray):
    zmin, zmax = float(h.min()), float(h.max())
    q = np.round((h - zmin) / (zmax - zmin) * 65535).astype(np.uint16)
    Image.fromarray(q).save(f'{TERRAIN}/height_full.png', optimize=True)
    mini = Image.fromarray(np.round((h - zmin) / (zmax - zmin) * 255).astype(np.uint8))
    mini = mini.resize((bbox['width_m'] // 8, bbox['height_m'] // 8), Image.BOX)
    mini.save(f'{TERRAIN}/height_mini.png', optimize=True)
    return zmin, zmax


def fill_nan(a: np.ndarray) -> np.ndarray:
    """NaNs filled inward by normalised convolution at growing scales, then nearest value."""
    w = np.isfinite(a).astype(np.float64)
    z = np.nan_to_num(a).astype(np.float64)
    for sig in (2, 6, 18, 54, 160):
        num = ndi.gaussian_filter(z * w, sig)
        den = ndi.gaussian_filter(w, sig)
        z = np.where(w > 0, z, num / np.maximum(den, 1e-9))
        w = np.maximum(w, (den > 1e-4).astype(float))
    idx = ndi.distance_transform_edt(w == 0, return_distances=False, return_indices=True)
    return z[tuple(idx)]


def merge_extra(a: np.ndarray, b: np.ndarray, what: str, ratio: bool = False, blend: int = 12,
                scale: bool = True):
    """a's gaps from b (offset, or scaled when ratio, to agree over the overlap), blended over `blend` samples.

    scale=False: b is already on a's level (level_extra_by_global); only the blend."""
    both = np.isfinite(a) & np.isfinite(b)
    if not scale:
        log(f'  backdrop {what}: extra taken at its given level ({int(both.sum())} samples overlap)')
        k = 1.0
    elif both.sum() < 50:
        # (Mons Hadley's DTM and the 5 m DTM barely touch) both are tied to LOLA: no offset
        log(f'  backdrop {what}: only {int(both.sum())} samples overlap; taken as is')
        out = np.where(np.isfinite(a), a, b)
        return out.astype(np.float32), 1.0 if ratio else 0.0
    elif ratio:
        k = float(np.median(a[both] / b[both]))
        b = b * k
        log(f'  backdrop {what}: fill = {k:.4f} * extra ({int(both.sum())} samples)')
    else:
        d = a[both] - b[both]
        k = float(np.median(d))
        b = b + k
        log(f'  backdrop {what}: fill - extra median {k:+.2f} m, MAD {float(np.median(np.abs(d - k))):.2f} m'
            f' ({int(both.sum())} samples)')
    w = np.clip(ndi.distance_transform_edt(np.isfinite(a)) / blend, 0, 1)
    out = np.where(np.isfinite(a), a, b)
    out = np.where(both, w * a + (1 - w) * b, out)
    return out.astype(np.float32), k


def level_extra_by_global(tb, te, hb, res, tres, ex0, ey0, ex1, ey1, fd_fn):
    """The extra orthophoto scaled to the backdrop mosaic's level through the global WAC mosaic.

    Where the two NAC orthophotos barely overlap (Apollo 15: 64 texels along the seam
    between the 5 m mosaic and Mons Hadley's), merge_extra's ratio is no measure of
    their level, and the extra one came out ~25 % brighter than the plain next to it,
    which the WAC mosaic (one photometrically normalised product over both) puts within
    ~5 %. Both are compared with the WAC mosaic over flat ground (slope < 5 deg, where
    the three suns' shading matters least) and the extra one is scaled to agree.
    """
    gw = fetch_global_window(E['BACKDROP_GLOBAL_ORTHO'], ex0 - 2000, ey0 + 2000, ex1 + 2000, ey1 - 2000)
    w = warp(gw, ex0, ey0, ex1, ey1, tres, 'cubic', t_srs=fd_fn)
    hz = ndi.zoom(fill_nan(hb), res / tres, order=1)[:w.shape[0], :w.shape[1]]
    hz = np.pad(hz, ((0, w.shape[0] - hz.shape[0]), (0, w.shape[1] - hz.shape[1])), mode='edge')
    gy, gx = np.gradient(hz, tres)
    flat = np.hypot(gx, gy) < math.tan(math.radians(5))
    flat &= np.isfinite(w) & (w > 0)
    m5 = flat & np.isfinite(tb) & (tb > 0) & ~np.isfinite(te)
    mx = flat & np.isfinite(te) & (te > 0)
    k5 = float(np.median(tb[m5] / w[m5]))
    kx = float(np.median(te[mx] / w[mx]))
    log(f'  extra orthophoto levelled through the WAC mosaic: backdrop mosaic = {k5:.1f} x WAC '
        f'({int(m5.sum())} flat texels), extra = {kx:.1f} x WAC ({int(mx.sum())}): extra x {k5 / kx:.4f}')
    return (te * (k5 / kx)).astype(np.float32)


def relight(img: np.ndarray, hz: np.ndarray, res: float, sun_src: str, sun_dst: str, what: str) -> np.ndarray:
    """img with the shading of sun_src on heights hz swapped for sun_dst's (NaN where sun_src left it dark).

    Both shadings are taken relative to flat ground, so the overall level stays and
    the clip bounds the per-texel change."""
    def rel(sun):
        el = math.radians(float(sun.split()[1]))
        return lunar_shade(hz, res, sun) / (math.sin(el) / (math.sin(el) + 1))
    r_src, r_dst = rel(sun_src), rel(sun_dst)
    dark = r_src < 0.3
    log(f'  {what} relit from sun {sun_src} to {sun_dst} ({float(np.mean(dark & np.isfinite(img))):.3f} of it'
        ' too dark under its own sun: filled from around)')
    return np.where(dark, np.nan, img * np.clip(r_dst / np.maximum(r_src, 1e-3), 0.4, 2.5)).astype(np.float32)


def lunar_shade(h: np.ndarray, res: float, sun: str) -> np.ndarray:
    """Lunar-Lambert-like brightness cos i / (cos i + 1) of heightfield h (rows north to south) for sun 'az el'."""
    az, el = (math.radians(float(v)) for v in sun.split())
    gy, gx = np.gradient(h, res)  # gy: change per row = toward the south
    n = np.stack([-gx, gy, np.ones_like(h)])  # east, north, up
    n /= np.linalg.norm(n, axis=0)
    s = np.array([math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)])
    ci = np.clip(np.tensordot(s, n, 1), 0, 1)
    return ci / (ci + 1)


def backdrop_knee(t: np.ndarray) -> np.ndarray:
    """Above BACKDROP_KNEE (grey), compress toward 255 instead of clipping there.

    t' = k + (255 - k) * u / (1 + u), u = (t - k) / (255 - k), for t > k: the slope is 1
    at the knee (no visible kink) and falls off slowly (t = 255 lands halfway between
    the knee and 255), so ground several times brighter than the knee keeps its
    texture; below the knee nothing changes.
    """
    k = float(E['BACKDROP_KNEE'])
    s = 255.0 - k
    ok = np.isfinite(t)
    over = ok & (t > k)
    log(f'  backdrop knee at {k:.0f}: {float(over.mean()):.4f} of the texels above it, '
        f'{float((t[ok] > 255).mean()):.4f} above 255 (were clipped); '
        f'99th/99.9th percentile {np.percentile(t[ok], 99):.0f}/{np.percentile(t[ok], 99.9):.0f}')
    u = (np.where(over, t, k) - k) / s
    return np.where(over, k + s * u / (1 + u), t)


def backdrop(stretch):
    """Coarse heightmap + texture of the surroundings, for the backdrop mesh of the distant mountains."""
    res = float(E['BACKDROP_RES'])
    tres = float(E['BACKDROP_TEX_RES'])
    pad = float(E['BACKDROP_PAD_M'])
    fd_fn = fetch_file(E['FILL_DTM'])
    F = gdal_geo(fd_fn)
    # optional extra DTM + orthophoto for the backdrop only, beyond the fill DTM
    # (Apollo 15: Mons Hadley's own DTM; same CRS as the others)
    xd_fn = fetch_file(E['BACKDROP_EXTRA_DTM']) if E.get('BACKDROP_EXTRA_DTM') else None
    if xd_fn:
        X = gdal_geo(xd_fn)
        x0u, y0u = min(F['x0'], X['x0']), max(F['y0'], X['y0'])
        x1u = max(F['x0'] + F['w'] * F['dx'], X['x0'] + X['w'] * X['dx'])
        y1u = min(F['y0'] + F['h'] * F['dy'], X['y0'] + X['h'] * X['dy'])
        F = {**F, 'x0': x0u, 'y0': y0u, 'w': (x1u - x0u) / F['dx'], 'h': (y1u - y0u) / F['dy']}
    # backdrop rectangle (edges) in product CRS: the play area's texel edges + pad,
    # clipped to the fill DTM (and the extra one) and snapped to whole backdrop samples
    ex0, ey0 = OX_P - pad, OY_P + pad
    ex1, ey1 = OX_P + bbox['width_m'] + pad, OY_P - bbox['height_m'] - pad
    fx1, fy1 = F['x0'] + F['w'] * F['dx'], F['y0'] + F['h'] * F['dy']
    nl = max(0, math.ceil((F['x0'] - ex0) / res))
    nt = max(0, math.ceil((ey0 - F['y0']) / res))
    nr = max(0, math.ceil((ex1 - fx1) / res))
    nb = max(0, math.ceil((fy1 - ey1) / res))
    gl_rel = E.get('BACKDROP_GLOBAL_DTM')
    if gl_rel:  # a global DTM covers the whole rectangle: no clipping
        nl = nt = nr = nb = 0
    ex0 += nl * res
    ey0 -= nt * res
    ex1 -= nr * res
    ey1 += nb * res
    nx, ny = int(round((ex1 - ex0) / res)), int(round((ey0 - ey1) / res))
    log(f'backdrop: {nx}x{ny} samples at {res} m')
    hb = warp(fd_fn, ex0, ey0, ex1, ey1, res, 'average')
    cover = float(np.isfinite(hb).mean())
    # outside the DTM (the notches between its strips): filled smoothly from around;
    # the sample next to the edge averages few pixels, so it goes too
    hb[ndi.binary_dilation(~np.isfinite(hb))] = np.nan
    if xd_fn:
        he = warp(xd_fn, ex0, ey0, ex1, ey1, res, 'average')
        he[ndi.binary_dilation(~np.isfinite(he))] = np.nan
        hb[ndi.binary_dilation(~np.isfinite(hb), iterations=2)] = np.nan  # SOCET edge samples
        he[ndi.binary_dilation(~np.isfinite(he), iterations=2)] = np.nan
        hb, st = merge_extra(hb, he, 'heights')
        cover = float(np.isfinite(hb).mean())
    nac = np.isfinite(hb)  # where NAC heights (and so NAC imagery) exist
    if gl_rel:
        # beyond the NAC DTMs: the 100 m WAC GLD100 (reprojected), offset to meet them
        pad_g = 2000.0
        gv = fetch_global_window(gl_rel, ex0 - pad_g, ey0 + pad_g, ex1 + pad_g, ey1 - pad_g)
        hg = warp(gv, ex0, ey0, ex1, ey1, res, 'cubic', t_srs=fd_fn)
        hb, _ = merge_extra(hb, hg, 'heights (global DTM)', blend=25)
    hb = fill_nan(hb)
    bzmin, bzmax = float(hb.min()), float(hb.max())
    q = np.round((hb - bzmin) / (bzmax - bzmin) * 65535).astype(np.uint16)
    Image.fromarray(q).save(f'{TERRAIN}/backdrop_height.png', optimize=True)
    # texture: the coarse orthophoto mosaic, brightness tied to the play-area tiles'
    # own I/F stretch through their overlap
    bo_fn = fetch_file(E['BACKDROP_ORTHO'])
    tb = warp(bo_fn, ex0, ey0, ex1, ey1, tres, 'average')
    if xd_fn:
        te = warp(fetch_file(E['BACKDROP_EXTRA_ORTHO']), ex0, ey0, ex1, ey1, tres, 'average')
        te[(te <= 0) | ndi.binary_dilation(~np.isfinite(te))] = np.nan
        tb[ndi.binary_dilation(~np.isfinite(tb))] = np.nan
        if E.get('BACKDROP_EXTRA_SUN'):
            # the extra orthophoto was taken under another sun: its baked shading is
            # swapped for the play-area orthophoto's (SUN), on the backdrop's heights
            hz = ndi.zoom(hb, res / tres, order=1)[:te.shape[0], :te.shape[1]]
            hz = np.pad(hz, ((0, te.shape[0] - hz.shape[0]), (0, te.shape[1] - hz.shape[1])), mode='edge')
            te = relight(te, hz, tres, E['BACKDROP_EXTRA_SUN'], E['SUN'], 'extra orthophoto')
        if E.get('BACKDROP_EXTRA_LEVEL') == 'global':
            te = level_extra_by_global(tb, te, hb, res, tres, ex0, ey0, ex1, ey1, fd_fn)
            tb, _ = merge_extra(tb, te, 'texture', ratio=True, scale=False)
        else:
            tb, _ = merge_extra(tb, te, 'texture', ratio=True)
    x0, y0, x1, y1, mt = ortho_window()
    main = warp(fetch_img_window(E['ORTHO'], x0 - 8, y0 + 8, x1 + 8, y1 - 8), ex0, ey0, ex1, ey1, tres, 'average')
    both = np.isfinite(tb) & np.isfinite(main)
    both &= tb > 0
    p1 = float(np.median(main[both] / tb[both]))
    log(f'  backdrop brightness: main = {p1:.4f} * backdrop mosaic ({int(both.sum())} texels)')
    hole = ndi.binary_dilation(~np.isfinite(tb))
    tb[hole] = np.nan
    lo, hi = stretch
    if E.get('BACKDROP_GLOBAL_ORTHO'):
        # outside the NAC imagery: the 100 m WAC global mosaic, matched to the NAC
        # imagery over their overlap, with SUN's shading (as the photographed ground has)
        gw = fetch_global_window(E['BACKDROP_GLOBAL_ORTHO'], ex0 - 2000, ey0 + 2000, ex1 + 2000, ey1 - 2000)
        w = warp(gw, ex0, ey0, ex1, ey1, tres, 'cubic', t_srs=fd_fn)
        w = fill_nan(w)
        ok = np.isfinite(tb) & (w > 0)
        kw = float(np.median(tb[ok] / w[ok]))
        log(f'  backdrop texture (global mosaic): NAC = {kw:.4f} * WAC ({int(ok.sum())} texels)')
        w *= kw
        hz = ndi.zoom(hb, res / tres, order=1)[:w.shape[0], :w.shape[1]]
        hz = np.pad(hz, ((0, w.shape[0] - hz.shape[0]), (0, w.shape[1] - hz.shape[1])), mode='edge')
        # the mosaic's own sun, fitted to the backdrop heights (grid search for the best
        # correlation of brightness with shading)
        sub = (slice(None, None, 4), slice(None, None, 4))
        best = (-2.0, None)
        for az in range(0, 360, 5):
            for el in range(10, 80, 5):
                sh = lunar_shade(hz[sub], tres * 4, f'{az} {el}')
                c = float(np.corrcoef(sh.ravel(), w[sub].ravel())[0, 1])
                if c > best[0]:
                    best = (c, f'{az} {el}')
        # its sun is low (a relit texel would be mostly guesswork), so: its shadows are
        # filled from around, its detail under 1 km kept as is, and its broad brightness
        # (albedo) given SUN's shading on the backdrop heights
        el_s = math.radians(float(best[1].split()[1]))
        dark = lunar_shade(hz, tres, best[1]) / (math.sin(el_s) / (math.sin(el_s) + 1)) < 0.3
        log(f'  global mosaic sun fitted: {best[1]} (correlation {best[0]:.2f}); {dark.mean():.3f} of it in'
            ' its own shadow, filled from around')
        w = fill_nan(np.where(ndi.binary_dilation(dark, iterations=2), np.nan, w))
        el = math.radians(float(E['SUN'].split()[1]))
        rel = lunar_shade(hz, tres, E['SUN']) / (math.sin(el) / (math.sin(el) + 1))
        lp = ndi.gaussian_filter(w, 1000 / tres)
        g = lp * rel + (w - lp)
        # NAC imagery where it exists, the WAC-based texture elsewhere, feathered over 400 m
        tn = np.where(hole, np.nan, tb)
        both = np.isfinite(tn)
        # the broad difference to the NAC imagery, carried outward from its edge and faded out
        den = ndi.gaussian_filter(both * 1.0, 25)
        num = ndi.gaussian_filter(np.where(both, tn - g, 0), 25)
        g = g + num / np.maximum(den, 1e-3) * np.clip(den * 5, 0, 1)
        wf = np.clip(ndi.distance_transform_edt(both) / (400 / tres), 0, 1)
        t = (np.where(both, wf * np.nan_to_num(tn) + (1 - wf) * g, g) * p1 - lo) / (hi - lo) * 255
        if E.get('BACKDROP_KNEE'):
            t = backdrop_knee(t)
        t = np.clip(t, 0, 255)
    else:
        t = (fill_nan(p1 * tb) - lo) / (hi - lo) * 255
        if E.get('BACKDROP_KNEE'):
            t = backdrop_knee(t)
        # a filled patch gets the grain of real ground (high-pass, from a random offset),
        # so it does not read as a smooth smear
        tv = np.where(hole, np.nan, t)
        grain = np.nan_to_num(tv - ndi.gaussian_filter(np.nan_to_num(tv, nan=float(np.nanmedian(tv))), 6))
        rng = np.random.default_rng(17)
        oy, ox = rng.integers(0, t.shape[0] // 2), rng.integers(0, t.shape[1] // 2)
        grain = np.where(np.roll(hole, (oy, ox), axis=(0, 1)), 0, np.roll(grain, (oy, ox), axis=(0, 1)))
        t = np.clip(t + grain * ndi.gaussian_filter(hole.astype(float), 1.5), 0, 255)
    Image.fromarray(tint(t, np.random.default_rng(7))).save(f'{TERRAIN}/backdrop_tex.webp', quality=80, method=6)
    extra = {'extra_dtm': os.path.basename(E['BACKDROP_EXTRA_DTM']),
             'extra_ortho': os.path.basename(E['BACKDROP_EXTRA_ORTHO'])} if xd_fn else {}
    return {
        **extra,
        'height': 'backdrop_height.png',
        'texture': 'backdrop_tex.webp',
        'note': 'coarse surroundings for a backdrop mesh, from the 5 m DTM (area-averaged) and the 5 m '
                'orthophoto mosaic. Sample (i, j) sits at world x = world_x0 + (i + 0.5) * res_m, '
                'z = world_z0 + (j + 0.5) * res_m, y = z_min + v * (z_max - z_min) - meta.z_min; '
                'the texture spans the same rectangle.',
        'world_x0': ex0 - OX_P,
        'world_z0': OY_P - ey0,
        'width_m': nx * res,
        'height_m': ny * res,
        'res_m': res,
        'samples': [nx, ny],
        'z_min': bzmin,
        'z_max': bzmax,
        'tex_m_per_px': tres,
        'tex_px': [int(round(nx * res / tres)), int(round(ny * res / tres))],
        'coverage': cover,
    }


def dry_run():
    """Print the box, grid and CRS this build would write and diff them against the committed meta.json."""
    meta = {'crs': E['CRS_LABEL'], 'origin_x': origin_x, 'origin_y': origin_y, 'width_m': bbox['width_m'],
            'height_m': bbox['height_m'], 'chunk_m': bbox['chunk_m'], 'chunks_x': bbox['chunks_x'],
            'chunks_y': bbox['chunks_y'], 'height_res_m': DTM_RES, 'tex_tile_px': int(E['TEX_TILE_PX']),
            'tex_m_per_px': TEX, 'source': E['SOURCE_LABEL'],
            'sol_range': [int(v) for v in E['TIME_RANGE'].split()], 'radius_m': R, 'lat_ts_deg': LAT_TS,
            'anchor': {'lon': float(E['ANCHOR_LON']), 'lat': float(E['ANCHOR_LAT']), 'note': E['ANCHOR_NOTE']},
            'sources': {k: os.path.basename(E[k]) for k in ('DTM', 'FILL_DTM', 'ORTHO', 'FILL_ORTHO', 'BACKDROP_ORTHO')}}
    print(json.dumps(meta, indent=1))
    fn = f'{TERRAIN}/meta.json'
    if not os.path.exists(fn):
        print(f'no committed {fn} to compare with')
        return
    old = json.load(open(fn))
    diff = {k: (old.get(k), v) for k, v in meta.items() if old.get(k) != v}
    print('differences from the committed meta.json (elevation range, backdrop and far tiles not compared):')
    print(json.dumps(diff, indent=1) if diff else 'none: same box, grid, resolution and CRS')


def main():
    if E.get('DRY_RUN') == '1':
        return dry_run()
    json.dump({'ix0': ix0, 'iy0': iy0, 'W': W, 'H': H, 'dtm_res': DTM_RES, 'tex_m_per_px': TEX,
               'origin_x': origin_x, 'origin_y': origin_y, 'x_shift': X_SHIFT},
              open(f'{WORK}/geometry.json', 'w'), indent=1)
    old = json.load(open(f'{TERRAIN}/meta.json')) if os.path.exists(f'{TERRAIN}/meta.json') else {}
    if E.get('TILES_ONLY') == '1':
        if not old:
            raise SystemExit('TILES_ONLY needs a committed meta.json')
        img, _ = ortho()  # cached
        log('write: tiles')
        write_tiles(img)
        meta = {k: v for k, v in old.items() if k != 'tex_edge'}
        if E.get('TEX_EDGE') == 'shared':
            meta['tex_edge'] = 'shared'
        with open(f'{TERRAIN}/meta.json', 'w') as f:
            json.dump(meta, f, indent=2)
        return
    if E.get('BACKDROP_ONLY') == '1':
        if not old:
            raise SystemExit('BACKDROP_ONLY needs a committed meta.json (its z range is kept)')
        _, stretch = ortho()  # cached: only the stretch is needed
        zmin, zmax = old['z_min'], old['z_max']
    else:
        h = heights()
        img, stretch = ortho()
        log('write: heights')
        zmin, zmax = write_heights(h)
        log('write: tiles')
        write_tiles(img)
    log('write: backdrop')
    bd = backdrop(stretch)
    meta = {
        'crs': E['CRS_LABEL'],
        'origin_x': origin_x,
        'origin_y': origin_y,
        'width_m': bbox['width_m'],
        'height_m': bbox['height_m'],
        'chunk_m': bbox['chunk_m'],
        'chunks_x': bbox['chunks_x'],
        'chunks_y': bbox['chunks_y'],
        'z_min': zmin,
        'z_max': zmax,
        'height_res_m': DTM_RES,
        'tex_tile_px': int(E['TEX_TILE_PX']),
        'tex_m_per_px': TEX,
        'source': E['SOURCE_LABEL'],
        'sol_range': [int(v) for v in E['TIME_RANGE'].split()],
        'radius_m': R,
        'lat_ts_deg': LAT_TS,
        'anchor': {'lon': float(E['ANCHOR_LON']), 'lat': float(E['ANCHOR_LAT']), 'note': E['ANCHOR_NOTE']},
        'sources': {k: os.path.basename(E[k]) for k in ('DTM', 'FILL_DTM', 'ORTHO', 'FILL_ORTHO', 'BACKDROP_ORTHO')},
        'backdrop': bd,
    }
    if E.get('TEX_EDGE') == 'shared':
        meta['tex_edge'] = 'shared'
    if 'far_tiles' in old:  # tools/far_tiles.py rewrites it; keep it until then
        meta['far_tiles'] = old['far_tiles']
    with open(f'{TERRAIN}/meta.json', 'w') as f:
        json.dump(meta, f, indent=2)
    log(json.dumps({k: v for k, v in meta.items() if k != 'backdrop'}, indent=1))


if __name__ == '__main__':
    main()
