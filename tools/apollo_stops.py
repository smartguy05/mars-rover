#!/usr/bin/env python3
"""An Apollo mission's stops, traverse and objectives -> public/missions/<mission>/data/.

Usage: python3 -I tools/apollo_stops.py <mission> [--check [--sheet-dir DIR] [--crop-m M] [--no-sheet]]

Writes waypoints.json, traverse.json and objectives.json from the mission's tables
in tools/missions/<mission>_stops.py (where its sources and placement methods are
documented), converting world metres to lon/lat with the mission's terrain/meta.json
(the game converts them back with src/world/coords.ts). --check only prints the
table of positions, distances from the LM and readout residuals, and draws a contact
sheet of the stops on the committed terrain tiles (needs PIL; nothing is written under
public/): DIR (default work/<mission>/stops_check/) gets overview.png (the play area at
4 m/px from terrain/far/, every leg of the traverse as the tables would write it, a dot
per stop) and sheet.png (per stop a crop of +/-M m, default 100, at 1 m/px from
terrain/tex/, with the stop's dot, its 10 m visit radius, the traverse and how the
position was found). Look at it after changing a position.

The table module defines `define(ctx)`, which gets a context with the mission's
coordinate conversions (`ll2w(lon, lat)`, `w2ll(x, z)`, `meta`) and returns a dict:
  STOPS       list of dict(id, eva, label, time, note, pos (world x, z) or None,
              confirm (how the position was found), readout (bearing deg, range km,
              GET) or None, sources)
  REFS        {eva: ((x, z), name)}: the point the rover's navigation readouts give
              bearing and range to, per EVA (Apollo 17: the SEP transmitter; Apollo 15:
              the LM, and the drill site where the nav was reset for EVA 3)
  OBJECTIVES  list of (rmc, name, blurb)
  LEGS        list of ('evaN', [stop ids], readouts): readouts is a list of (bearing,
              range) called out between the stops in time order (rubber-sheeted onto
              them), [] for a straight leg, or the key of a ROUTES entry; a leg with more
              than two stops is drawn straight through them
  ROUTES      {key: dict(points=[...], fit='endpoints'|'affine', affine=(a, b, c, d, e, f),
              source='...')}: a route digitised from a published map, either placed by a
              similarity taking its first and last points onto the leg's stops
              ('endpoints') or by the map's fitted affine x = a u + b v + c, z = d u + e v + f
              and then rubber-sheeted onto the stops ('affine')
  NAMES       dict(waypoints, waypoints_note, traverse, traverse_note): the collections'
              names and notes
Stops without a position (pos None) are placed from their readout with the correction
interpolated (by GET) between the confirmed stops of the same EVA either side.
"""
import argparse
import importlib.util
import json
import math
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')


class Ctx:
    def __init__(self, mission):
        self.mission = mission
        self.meta = json.load(open(os.path.join(ROOT, 'public', 'missions', mission, 'terrain', 'meta.json')))
        self.R = self.meta['radius_m']
        self.K = math.cos(math.radians(self.meta['lat_ts_deg']))

    def ll2w(self, lon, lat):
        m = self.meta
        return (math.radians(lon) * self.R * self.K - m['origin_x'], m['origin_y'] - math.radians(lat) * self.R)

    def w2ll(self, x, z):
        m = self.meta
        return (math.degrees((x + m['origin_x']) / (self.R * self.K)), math.degrees((m['origin_y'] - z) / self.R))


def load_tables(mission):
    path = os.path.join(ROOT, 'tools', 'missions', mission + '_stops.py')
    spec = importlib.util.spec_from_file_location(mission + '_stops', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ctx = Ctx(mission)
    t = mod.define(ctx)
    t.setdefault('ROUTES', {})
    return ctx, t


class Engine:
    def __init__(self, t):
        self.t = t
        self.stops = t['STOPS']
        self.refs = t['REFS']
        self.by_id = {s['id']: s for s in self.stops}

    def ref(self, eva):
        return self.refs[eva][0]

    def from_readout(self, eva, b, r_km):
        """Position of a rover whose display read bearing b / range r to the EVA's reference point."""
        ref = self.ref(eva)
        a = math.radians(b + 180)
        return (ref[0] + r_km * 1000 * math.sin(a), ref[1] - r_km * 1000 * math.cos(a))

    def to_readout(self, eva, p):
        ref = self.ref(eva)
        dx, dz = ref[0] - p[0], ref[1] - p[1]
        return ((math.degrees(math.atan2(dx, -dz)) + 360) % 360, math.hypot(dx, dz) / 1000)

    def residual(self, s):
        if not s['readout']:
            return (0.0, 0.0)
        p = self.from_readout(s['eva'], *s['readout'][:2])
        return (s['pos'][0] - p[0], s['pos'][1] - p[1])

    def resolve_positions(self):
        """Fill pos for readout-only stops: readout + correction interpolated from confirmed stops of the EVA."""
        for eva in sorted({s['eva'] for s in self.stops}):
            conf = [s for s in self.stops if s['eva'] == eva and s['readout'] and s['pos']]
            for s in self.stops:
                if s['eva'] != eva or s['pos'] is not None:
                    continue
                t = gmt(s['readout'][2])
                before = [c for c in conf if gmt(c['readout'][2]) <= t]
                after = [c for c in conf if gmt(c['readout'][2]) > t]
                a, b = before[-1], after[0]
                w = (t - gmt(a['readout'][2])) / (gmt(b['readout'][2]) - gmt(a['readout'][2]))
                ra, rb = self.residual(a), self.residual(b)
                p = self.from_readout(eva, *s['readout'][:2])
                s['pos'] = (p[0] + ra[0] + w * (rb[0] - ra[0]), p[1] + ra[1] + w * (rb[1] - ra[1]))
        return self.by_id

    def rubber_sheet(self, a, b, raw, track_a, track_b):
        """raw points between stops a and b; track_a/track_b: where the raw track has the stops.
        The residual at each end is interpolated by path length along the raw track."""
        ra = (a['pos'][0] - track_a[0], a['pos'][1] - track_a[1])
        rb = (b['pos'][0] - track_b[0], b['pos'][1] - track_b[1])
        track = [track_a] + raw + [track_b]
        cum = [0.0]
        for p, q in zip(track, track[1:]):
            cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
        out = [a['pos']]
        for i, p in enumerate(raw, start=1):
            w = cum[i] / cum[-1] if cum[-1] else 0
            out.append((p[0] + ra[0] + w * (rb[0] - ra[0]), p[1] + ra[1] + w * (rb[1] - ra[1])))
        out.append(b['pos'])
        return out

    def leg_points(self, eva, stops, readouts):
        a, b = self.by_id[stops[0]], self.by_id[stops[-1]]
        if isinstance(readouts, str):
            route = self.t['ROUTES'][readouts]
            if route['fit'] == 'endpoints':
                return similarity_onto(route['points'], a['pos'], b['pos'])
            A = route['affine']
            pts = [(A[0] * u + A[1] * v + A[2], A[3] * u + A[4] * v + A[5]) for u, v in route['points']]
            return self.rubber_sheet(a, b, pts[1:-1], pts[0], pts[-1])
        if len(stops) > 2:
            return [self.by_id[i]['pos'] for i in stops]
        raw = [self.from_readout(eva, br, r) for br, r in readouts]
        ta = self.from_readout(eva, *a['readout'][:2]) if a['readout'] else a['pos']
        tb = self.from_readout(eva, *b['readout'][:2]) if b['readout'] else b['pos']
        return self.rubber_sheet(a, b, raw, ta, tb)


def gmt(s):
    h, m, sec = (int(v) for v in s.split(':'))
    return h * 3600 + m * 60 + sec


def similarity_onto(route, pa, pb):
    """Similarity transform taking the route's first and last points onto pa and pb."""
    f0, f1 = complex(*route[0]), complex(*route[-1])
    w0, w1 = complex(*pa), complex(*pb)
    m = (w1 - w0) / (f1 - f0)  # image y and world z both point south: no flip
    return [((w0 + m * (complex(*p) - f0)).real, (w0 + m * (complex(*p) - f0)).imag) for p in route]


def contact_sheet(ctx, e, t, mission, out, half_m):
    """overview.png + sheet.png of the stops on the committed terrain tiles (see the module doc)."""
    from PIL import Image, ImageDraw
    Image.MAX_IMAGE_PIXELS = None
    meta = ctx.meta
    terr = os.path.join(ROOT, 'public', 'missions', mission, 'terrain')
    cm = meta['chunk_m']
    legs = [e.leg_points(int(eva[-1]), stops, readouts) for eva, stops, readouts in t['LEGS']]
    os.makedirs(out, exist_ok=True)

    # overview at 4 m/px from the merged far tiles (1 m/px), else the chunk tiles
    ft = meta.get('far_tiles')
    ov_mpp = 4.0
    W, H = int(meta['width_m'] / ov_mpp), int(meta['height_m'] / ov_mpp)
    ov = Image.new('RGB', (W, H), (40, 0, 40))
    if ft:
        g = ft['group']
        for gy in range(ft['groups'][1]):
            for gx in range(ft['groups'][0]):
                f = os.path.join(terr, ft['dir'], f'{gx}_{gy}.webp')
                if not os.path.exists(f):
                    continue
                im = Image.open(f).convert('RGB')
                s = ft['px_per_chunk'] / cm  # px per m
                im = im.resize((max(1, round(im.width / s / ov_mpp)), max(1, round(im.height / s / ov_mpp))), Image.BOX)
                ov.paste(im, (round(gx * g * cm / ov_mpp), round(gy * g * cm / ov_mpp)))
    d = ImageDraw.Draw(ov)
    for pts in legs:
        d.line([(x / ov_mpp, z / ov_mpp) for x, z in pts], fill=(0, 200, 255), width=2)
    for s in e.stops:
        x, z = s['pos'][0] / ov_mpp, s['pos'][1] / ov_mpp
        d.ellipse([x - 5, z - 5, x + 5, z + 5], outline=(255, 40, 40), width=2)
        d.text((x + 7, z - 6), s['id'], fill=(255, 255, 0))
    ov.save(os.path.join(out, 'overview.png'))

    # per-stop crops at 1 m/px from the chunk tiles
    px = meta['tex_tile_px']
    tile_mpp = cm / px
    crop_px = int(2 * half_m)
    cache = {}

    def tile(cx, cy):
        if (cx, cy) not in cache:
            f = os.path.join(terr, 'tex', f'{cx}_{cy}.webp')
            cache[(cx, cy)] = (Image.open(f).convert('RGB').resize((int(cm), int(cm)), Image.BOX)
                               if os.path.exists(f) else None)
        return cache[(cx, cy)]

    cells = []
    for s in e.stops:
        x0, z0 = s['pos'][0] - half_m, s['pos'][1] - half_m
        cr = Image.new('RGB', (crop_px, crop_px), (40, 0, 40))
        for cy in range(max(0, int(z0 // cm)), min(meta['chunks_y'], int((z0 + 2 * half_m) // cm) + 1)):
            for cx in range(max(0, int(x0 // cm)), min(meta['chunks_x'], int((x0 + 2 * half_m) // cm) + 1)):
                im = tile(cx, cy)
                if im is not None:
                    cr.paste(im, (round(cx * cm - x0), round(cy * cm - z0)))
        d = ImageDraw.Draw(cr)
        for pts in legs:
            d.line([(x - x0, z - z0) for x, z in pts], fill=(0, 200, 255), width=1)
        for o in e.stops:
            if o is not s:
                ox, oz = o['pos'][0] - x0, o['pos'][1] - z0
                if -10 < ox < crop_px + 10 and -10 < oz < crop_px + 10:
                    d.ellipse([ox - 3, oz - 3, ox + 3, oz + 3], outline=(255, 160, 0), width=1)
        c = half_m
        d.ellipse([c - 10, c - 10, c + 10, c + 10], outline=(255, 40, 40), width=1)  # 10 m visit radius
        d.ellipse([c - 1.5, c - 1.5, c + 1.5, c + 1.5], fill=(255, 40, 40))
        d.rectangle([0, 0, crop_px, 24], fill=(0, 0, 0))
        d.text((3, 1), s['id'], fill=(255, 255, 0))
        d.text((3, 12), s['confirm'][:int(crop_px / 6)], fill=(200, 200, 200))
        cells.append(cr)
    cols = min(5, len(cells))
    rows = (len(cells) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * (crop_px + 4), rows * (crop_px + 4)), (0, 0, 0))
    for i, cr in enumerate(cells):
        sheet.paste(cr, ((i % cols) * (crop_px + 4), (i // cols) * (crop_px + 4)))
    sheet.save(os.path.join(out, 'sheet.png'))
    print(f'contact sheet: {out}/overview.png, sheet.png ({len(cells)} stops, +/-{half_m:g} m at 1 m/px; '
          f'tiles {tile_mpp:g} m/px)')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mission')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--sheet-dir', help='contact sheet output (default work/<mission>/stops_check/)')
    ap.add_argument('--crop-m', type=float, default=100, help='contact sheet crop half-width, m')
    ap.add_argument('--no-sheet', action='store_true', help='--check without the contact sheet')
    a = ap.parse_args()
    ctx, t = load_tables(a.mission)
    e = Engine(t)
    by_id = e.resolve_positions()
    lm = e.stops[0]['pos']
    print(f'{"stop":12s} {"x":>8s} {"z":>8s}  {"from LM":>14s}  readout   actual    confirm')
    for s in e.stops:
        x, z = s['pos']
        b, r = e.to_readout(s['eva'], s['pos'])
        rd = f'{s["readout"][0]:03d}/{s["readout"][1]:.1f}' if s['readout'] else '   -   '
        d = math.hypot(x - lm[0], z - lm[1])
        az = (math.degrees(math.atan2(x - lm[0], -(z - lm[1]))) + 360) % 360
        print(f'{s["id"]:12s} {x:8.1f} {z:8.1f}  {d:7.0f} m @{az:4.0f}  {rd}  {b:05.1f}/{r:.2f}  {s["confirm"][:60]}')
    if a.check:
        if not a.no_sheet:
            out = a.sheet_dir or os.path.join(ROOT, 'work', a.mission, 'stops_check')
            contact_sheet(ctx, e, t, a.mission, out, a.crop_m)
        return

    names = t['NAMES']
    feats = []
    for s in e.stops:
        lon, lat = ctx.w2ll(*s['pos'])
        props = {
            'RMC': s['id'], 'sol': s['eva'], 'eva': s['eva'], 'label': s['label'], 'timeLabel': s['time'],
            'Note': s['note'], 'lon': round(lon, 7), 'lat': round(lat, 7), 'dist_total_m': 0,
            'position': s['confirm'], 'sources': s['sources'],
        }
        if s['readout']:
            props['readout'] = {'bearing_deg': s['readout'][0], 'range_km': s['readout'][1], 'get': s['readout'][2],
                                'reference': e.refs[s['eva']][1]}
        feats.append({'type': 'Feature', 'properties': props,
                      'geometry': {'type': 'Point', 'coordinates': [round(lon, 7), round(lat, 7)]}})
    wp = {'type': 'FeatureCollection', 'name': names['waypoints'], 'note': names['waypoints_note'], 'features': feats}

    trav = []
    for eva, stops, readouts in t['LEGS']:
        n = int(eva[-1])
        pts = e.leg_points(n, stops, readouts)
        coords = [[round(c, 7) for c in ctx.w2ll(*p)] for p in pts]
        src = (t['ROUTES'][readouts]['source'] if isinstance(readouts, str)
               else 'rover readouts (ALSJ) fitted to the stops' if readouts else 'straight leg between stops')
        trav.append({'type': 'Feature', 'properties': {'eva': n, 'fromRMC': stops[0], 'toRMC': stops[-1],
                                                       'source': src},
                     'geometry': {'type': 'LineString', 'coordinates': coords}})
    tr = {'type': 'FeatureCollection', 'name': names['traverse'], 'note': names['traverse_note'], 'features': trav}

    objs = []
    for rmc, name, blurb in t['OBJECTIVES']:
        s = by_id[rmc]
        objs.append({'rmc': rmc, 'sol': s['eva'], 'targetSol': s['eva'], 'name': name, 'blurb': blurb})

    data = os.path.join(ROOT, 'public', 'missions', a.mission, 'data')
    for name, obj in (('waypoints.json', wp), ('traverse.json', tr), ('objectives.json', {'objectives': objs})):
        with open(os.path.join(data, name), 'w') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('wrote', name)


if __name__ == '__main__':
    main()
