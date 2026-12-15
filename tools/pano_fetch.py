#!/usr/bin/env python3
"""Stage 1 of the panorama bake: fetch photo metadata for every in-bounds waypoint.

Queries NASA's raw-images API once per sol (mast cameras only), caches the raw
JSON under work/pano/api/, joins photos to waypoints on site+drive, and writes
work/pano/plan.json: for each waypoint with usable frames, the frames to stitch.

Usage: tools/pano_fetch.py [--limit N]
"""
import json
import math
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, 'work', 'pano')
MISSION = os.path.join(ROOT, 'public', 'missions', 'jezero')
API = ('https://mars.nasa.gov/rss/api/?feed=raw_images&category=mars2020&feedtype=json'
       '&num=100&order=sol+asc&search=%7CNAVCAM_LEFT%7CNAVCAM_RIGHT%7CMCZ_LEFT%7CMCZ_RIGHT')
R_MARS = 3396190.0
UA = 'jezero-pano-bake/1.0'


def get_json(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001 - retry any transport/parse error
            if i == tries - 1:
                raise
            time.sleep(2 * (i + 1))


def fetch_sol(sol):
    path = os.path.join(WORK, 'api', f'sol_{sol:05d}.json')
    if os.path.exists(path):
        return json.load(open(path))
    images = []
    page = 0
    while True:
        d = get_json(f'{API}&page={page}&condition_2={sol}:sol:gte&condition_3={sol}:sol:lte')
        got = d.get('images') or []
        images += got
        if len(got) < 100:
            break
        page += 1
    json.dump(images, open(path, 'w'))
    return images


def tup(s):
    try:
        return [float(x) for x in s.strip().strip('()').split(',')]
    except Exception:  # noqa: BLE001
        return None


def usable(img):
    """Colour, full-frame-type mast image with a complete camera model -> frame dict or None."""
    cam = img.get('camera') or {}
    ext = img.get('extended') or {}
    inst = cam.get('instrument', '')
    iid = img.get('imageid', '')
    if img.get('sample_type') != 'Full' or len(iid) < 3 or iid[2] != 'F':
        return None  # F = demosaicked colour; E/R/G/B/M are raw or single-band
    if inst.startswith('MCZ_') and iid[:3] not in ('ZL0', 'ZR0'):
        return None  # other Mastcam-Z filter positions are narrow-band science filters
    parts = [tup(p) for p in (cam.get('camera_model_component_list') or '').split(';')]
    mtype = cam.get('camera_model_type')
    if mtype not in ('CAHV', 'CAHVOR', 'CAHVORE') or len(parts) < 4 or any(p is None or len(p) != 3 for p in parts[:4]):
        return None
    rect = tup(ext.get('subframeRect', ''))
    dim = tup(ext.get('dimension', ''))
    if not rect or len(rect) != 4 or not dim or len(dim) != 2:
        return None
    try:
        scale = float(ext.get('scaleFactor'))
    except (TypeError, ValueError):
        scale = 1.0
    files = img.get('image_files') or {}
    url = files.get('large') or files.get('medium')
    if not url:
        return None
    model = {'type': mtype, 'C': parts[0], 'A': parts[1], 'H': parts[2], 'V': parts[3]}
    if mtype != 'CAHV' and len(parts) >= 6:
        model['O'], model['R'] = parts[4], parts[5]
    if mtype == 'CAHVORE' and len(parts) >= 9:
        model['E'] = parts[6]
        model['mtype'] = parts[7][0] if parts[7] else 2.0
        model['mparm'] = parts[8][0] if parts[8] else 0.0
    return {
        'id': iid, 'instrument': inst, 'url': url, 'utc': img.get('date_taken_utc', ''),
        'lmst': img.get('date_taken_mars', ''), 'rect': rect, 'dim': dim, 'scale': scale,
        'model': model, 'attitude': tup(img.get('attitude', '')), 'xyz': tup(ext.get('xyz', '')) or [0, 0, 0],
        'credit': img.get('credit', ''),
    }


def main():
    limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
    os.makedirs(os.path.join(WORK, 'api'), exist_ok=True)
    meta = json.load(open(os.path.join(MISSION, 'terrain', 'meta.json')))
    feats = json.load(open(os.path.join(MISSION, 'data', 'waypoints.json')))['features']
    wps = []
    for f in feats:
        p = f['properties']
        # same equirectangular contract as src/world/coords.ts
        x = math.radians(p['lon']) * R_MARS - meta['origin_x']
        z = meta['origin_y'] - math.radians(p['lat']) * R_MARS
        if 0 <= x <= meta['width_m'] and 0 <= z <= meta['height_m']:
            wps.append({'rmc': p['RMC'], 'site': p['site'], 'drive': p['drive'], 'sol': p['sol'],
                        'x': x, 'z': z, 'yaw': p.get('yaw')})
    if limit:
        wps = wps[:limit]
    sols = sorted({w['sol'] for w in wps})
    print(f'{len(wps)} waypoints in bounds over {len(sols)} sols', flush=True)
    with ThreadPoolExecutor(4) as ex:
        by_sol = dict(zip(sols, ex.map(fetch_sol, sols)))

    plan = []
    for w in wps:
        frames = []
        for img in by_sol[w['sol']]:
            if img.get('site') != w['site'] or str(img.get('drive')) != str(w['drive']):
                continue
            fr = usable(img)
            if fr:
                frames.append(fr)
        # stereo pairs: keep the left eye when it exists for that camera family
        fams = {f['instrument'].rsplit('_', 1)[0] for f in frames if f['instrument'].endswith('_LEFT')}
        frames = [f for f in frames if not (f['instrument'].endswith('_RIGHT') and f['instrument'].rsplit('_', 1)[0] in fams)]
        if frames:
            plan.append({**w, 'frames': frames})
    json.dump(plan, open(os.path.join(WORK, 'plan.json'), 'w'))
    n_nav = sum(1 for p in plan for f in p['frames'] if f['instrument'].startswith('NAVCAM'))
    n_mcz = sum(1 for p in plan for f in p['frames'] if f['instrument'].startswith('MCZ'))
    print(f'{len(plan)} waypoints with usable frames; {n_nav} Navcam + {n_mcz} Mastcam-Z frames')


if __name__ == '__main__':
    main()
