#!/usr/bin/env python3
"""Apollo 17 stops, traverse and objectives -> public/missions/apollo17/data/.

Usage: python3 -I tools/apollo17_stops.py [--check]

Writes waypoints.json, traverse.json and objectives.json from the tables in this
file, converting world metres to lon/lat with the mission's terrain/meta.json
(the game converts them back with src/world/coords.ts). --check only prints the
table of positions and readout residuals.

Where the numbers come from
---------------------------
Hardware (LM, ALSEP central station, SEP transmitter, the rover's last parking
spot): LROC's anthropogenic-objects table, Wagner et al. 2017, Icarus 283, 92-103
(PDS LROLRC_2001 EXTRAS/SHAPEFILE/ANTHROPOGENIC_OBJECTS, +-3.2..3.7 m), shifted by
IMAGE_SHIFT: in the 0.5 m orthophoto the descent stage sits 4.7 m west / 2.7 m
north of the table point and the parked rover 0.6 m west / 4.3 m north, so the
table and the products' own georeference differ by about that much; the mean is
applied to all four so they land on the imagery the player sees.

Stations: the Apollo Lunar Surface Journal (apollojournals.org/alsj/a17/) gives
the rover navigation readouts, bearing and range from the stop to the SEP
transmitter (the commentary says so; checked here: Station 1, 6 and Van Serg
come out within 1 deg of it). Each stop was then looked for in the orthophoto
(see `confirm` per stop):
  * Station 1, 2 and 3: the ALSJ's labelled LROC details (a17LROEVA-1.jpg,
    A17_20674_M137346262RC_20675.jpg, M104311715L-LaraDetail.jpg) were matched
    to the orthophoto by normalised cross-correlation (0.75-0.79) and the
    labelled spot read off the match.
  * Station 4, 5, 6, Turning Point Rock, Van Serg: the feature itself is in the
    orthophoto (Shorty's rim, Camelot's south-west boulder field, the split
    Station 6 boulder at the end of its roll track, the boulder, the crater).
  * Station 8 (probable): a dark trampled patch crossed by thin tracks, like
    the ground round the LM, 95 m from its readout.
  * Station 2a and 7: nothing identifiable; their readouts are placed with
    the correction interpolated from the confirmed stops either side.
The EVA-2 readouts run 3 deg high in bearing (Station 2: 071 read, 068 actual;
Shorty 102/99; Camelot 086/083), which is why the readout alone puts Nansen
~350 m off. EVA 1 and 3 agree within a degree.

Traverse: per EVA, the stops and every rover readout the crew called out between
them, in time order, each readout moved by the correction interpolated (by path
length) between the stops either side ("rubber-sheeting" the navigation track
onto the confirmed stops). Station 3 -> Shorty follows the route drawn in the
USGS Apollo 17 Professional Paper (Wolfe et al. 1981, fig. 7a, as reproduced in
the ALSJ), placed by its Station 3 and Station 4 symbols. Single LRV tracks are
not resolved in the 0.6 m mosaic away from the LM, so nothing is traced from them.
"""
import argparse
import json
import math
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
DATA = os.path.join(ROOT, 'public', 'missions', 'apollo17', 'data')
META = json.load(open(os.path.join(ROOT, 'public', 'missions', 'apollo17', 'terrain', 'meta.json')))
R = META['radius_m']
K = math.cos(math.radians(META['lat_ts_deg']))

ALSJ = 'Apollo Lunar Surface Journal (apollojournals.org/alsj/a17/)'
WAGNER = 'LROC anthropogenic objects, Wagner et al. 2017 (doi:10.1016/j.icarus.2016.05.011)'


def ll2w(lon, lat):
    return (math.radians(lon) * R * K - META['origin_x'], META['origin_y'] - math.radians(lat) * R)


def w2ll(x, z):
    return (math.degrees((x + META['origin_x']) / (R * K)), math.degrees((META['origin_y'] - z) / R))


# table point -> orthophoto: mean of the descent stage's and the parked rover's offsets
IMAGE_SHIFT = (-2.65, -3.5)


def hw(lon, lat):
    x, z = ll2w(lon, lat)
    return (x + IMAGE_SHIFT[0], z + IMAGE_SHIFT[1])


LM = hw(30.7723, 20.1911)       # A17_LM
ALSEP = hw(30.7655, 20.1923)    # A17_ALSEP (central station)
SEP = hw(30.7768, 20.1920)      # A17_SEP (transmitter)
LRV = hw(30.7769, 20.1896)      # A17_LRV (last parking spot, the "VIP site")


def from_readout(b, r_km):
    """Position of a stop whose rover display read bearing b / range r to the SEP transmitter."""
    a = math.radians(b + 180)
    return (SEP[0] + r_km * 1000 * math.sin(a), SEP[1] - r_km * 1000 * math.cos(a))


def to_readout(p):
    dx, dz = SEP[0] - p[0], SEP[1] - p[1]
    return ((math.degrees(math.atan2(dx, -dz)) + 360) % 360, math.hypot(dx, dz) / 1000)


# id, eva, label, timeLabel, note, position, confirm, readout (bearing, range km, GET) or None, sources
STOPS = [
    dict(id='eva1_lm', eva=1, label='Challenger', time='EVA 1 · Lunar module',
         note='The lunar module’s descent stage, still standing where Cernan and Schmitt landed on 11 December 1972.',
         pos=LM, confirm='image: the descent stage and its shadow (table point shifted by IMAGE_SHIFT)',
         readout=None, sources=[WAGNER]),
    dict(id='eva1_alsep', eva=1, label='ALSEP', time='EVA 1 · ALSEP',
         note='The nuclear-powered experiments package the crew set up first; it radioed data home until 1977.',
         pos=ALSEP, confirm='table alone (the central station is not resolved in the 0.6 m mosaic)',
         readout=None, sources=[WAGNER]),
    dict(id='eva1_stn1', eva=1, label='Steno', time='EVA 1 · Station 1',
         note='A shortened first stop near the rim of Steno: rake samples and blocks of the subfloor basalt.',
         pos=(8806.0, 5127.0), confirm='image: ALSJ labelled LROC detail a17LROEVA-1.jpg matched to the orthophoto; the labelled small crater',
         readout=(346, 1.1, '122:04:27'), sources=[ALSJ + ' a17.trvsta1.html']),
    dict(id='eva1_sep', eva=1, label='SEP transmitter', time='EVA 1 · SEP site',
         note='The Surface Electrical Properties transmitter, laid out on the way back; the rover’s navigation read bearing and range to it.',
         pos=SEP, confirm='table alone (shifted by IMAGE_SHIFT)', readout=None, sources=[WAGNER]),
    dict(id='eva2_stn2', eva=2, label='Nansen', time='EVA 2 · Station 2',
         note='The farthest stop, 7.6 km out: boulders that rolled off the South Massif, at the edge of the Nansen trough.',
         pos=(1490.0, 6910.0), confirm='image: ALSJ composite A17_20674_M137346262RC_20675.jpg (boulders a, b, c) matched to the orthophoto; beside boulders a/b',
         readout=(71, 7.4, '142:41:08'), sources=[ALSJ + ' a17.trvsta2.html']),
    dict(id='eva2_stn2a', eva=2, label='Light mantle', time='EVA 2 · Station 2a',
         note='A short stop on the bright landslide deposit on the way back from Nansen, plotted as Station 2a by the USGS.',
         pos=None, confirm='table alone: readout with the correction interpolated between Stations 2 and 3',
         readout=(71, 7.0, '143:54:30'), sources=[ALSJ + ' a17.trvsta3.html']),
    dict(id='eva2_stn3', eva=2, label='Lee-Lincoln scarp', time='EVA 2 · Station 3',
         note='Ballet Crater at the foot of the Lee-Lincoln scarp, where Schmitt’s hops between samples became the “ballet”.',
         pos=(2525.0, 4609.0), confirm='image: Ballet Crater from the ALSJ M104311715L-LaraDetail.jpg match; rover east-south-east of it as on the Preliminary Science Report station map',
         readout=(87, 6.0, '144:23:15'), sources=[ALSJ + ' a17.trvsta3.html, a17BalletCrater.html']),
    dict(id='eva2_stn4', eva=2, label='Shorty', time='EVA 2 · Station 4',
         note='Schmitt found orange soil on Shorty’s rim: volcanic glass beads, fired out in a fire-fountain 3.6 billion years ago.',
         pos=(4190.0, 3352.0), confirm='image: Shorty crater; on its south rim beside a rim boulder, where the USGS Professional Paper fig. 7a puts the station',
         readout=(102, 4.4, '145:22:57'), sources=[ALSJ + ' a17.trvsta4.html, a17.sta4.html', 'USGS Professional Paper 1080 fig. 7a (via ALSJ a17profpaperf7a.jpg)']),
    dict(id='eva2_stn5', eva=2, label='Camelot', time='EVA 2 · Station 5',
         note='Waist-high boulders of the subfloor basalt in the field on Camelot’s south-west rim.',
         pos=(7092.0, 4250.0), confirm='image: south edge of the boulder field on Camelot’s south-west rim',
         readout=(86, 1.4, '146:25:15'), sources=[ALSJ + ' a17.trvsta5.html, a17.sta5.html']),
    dict(id='eva3_tpr', eva=3, label='Turning Point Rock', time='EVA 3 · Turning Point Rock',
         note='A big boulder at the foot of the North Massif; Cernan stopped 3 m east of it on the way up to Station 6.',
         pos=(8862.0, 1306.0), confirm='image: the boulder and its shadow; stop on its east side',
         readout=(186, 2.8, '164:45:08'), sources=[ALSJ + ' a17.trvsta6.html']),
    dict(id='eva3_stn6', eva=3, label='Tracy’s Rock', time='EVA 3 · Station 6',
         note='The split boulder that rolled down the North Massif, its track still visible upslope; Cernan named it for his daughter Tracy.',
         pos=(9205.0, 1094.0), confirm='image: the broken boulder at the end of its roll track; stop west-south-west of it',
         readout=(192, 3.1, '164:51:46'), sources=[ALSJ + ' a17.trvsta6.html, a17.sta6.html']),
    dict(id='eva3_stn7', eva=3, label='North Massif boulder', time='EVA 3 · Station 7',
         note='A second, smaller boulder farther east along the massif’s foot, veined with dikes of lighter rock.',
         pos=None, confirm='table alone: readout with the correction interpolated between Stations 6 and 8; no boulder identified at the spot',
         readout=(200, 3.3, '166:08:54'), sources=[ALSJ + ' a17.sta7.html']),
    dict(id='eva3_stn8', eva=3, label='Sculptured Hills', time='EVA 3 · Station 8',
         note='The foot of the Sculptured Hills; Schmitt rolled a boulder over to sample the soil it had shaded.',
         pos=(11441.0, 1492.0), confirm='image (probable): a dark trampled patch crossed by thin tracks, 95 m from the readout position',
         readout=(226, 4.0, '166:47:00'), sources=[ALSJ + ' a17.sta8.html']),
    dict(id='eva3_stn9', eva=3, label='Van Serg', time='EVA 3 · Station 9',
         note='A young, blocky crater thought to be a volcanic vent; its blocks turned out to be impact breccia.',
         pos=(10109.0, 2845.0), confirm='image: Van Serg crater (pattern matches the ALSJ labelled pan-camera detail a17.site-n2lbl.jpg); rover on its south-east rim as in the transcript',
         readout=(230, 2.2, '167:53:07'), sources=[ALSJ + ' a17.trvsta9.html, a17.sta9.html']),
    dict(id='eva3_vip', eva=3, label='VIP site', time='EVA 3 · VIP site',
         note='Where Cernan parked the rover for the last time, east of the LM, so its TV camera could film the lift-off.',
         pos=LRV, confirm='image: the parked rover (table point shifted by IMAGE_SHIFT)', readout=None, sources=[WAGNER]),
]

OBJECTIVES = [
    ('eva1_alsep', 'Deploy the ALSEP', 'The first job of the first moonwalk: set up the surface experiments package west of the LM.'),
    ('eva1_stn1', 'Sample Steno', 'Drive south to Station 1 near Steno crater for the valley’s subfloor basalt.'),
    ('eva2_stn2', 'Nansen, at the foot of the South Massif', 'The long drive west across the valley to the boulders below the South Massif.'),
    ('eva2_stn3', 'The Lee-Lincoln scarp', 'Station 3 at Ballet Crater, where a fault scarp crosses the valley floor.'),
    ('eva2_stn4', 'Orange soil at Shorty', 'The surprise of the mission: orange volcanic glass on the rim of Shorty crater.'),
    ('eva2_stn5', 'Camelot’s boulders', 'Station 5 in the boulder field on Camelot’s south-west rim.'),
    ('eva3_stn6', 'Tracy’s Rock', 'Up the North Massif to the great split boulder of Station 6.'),
    ('eva3_stn7', 'Station 7', 'Another boulder at the North Massif’s foot, a few hundred metres east.'),
    ('eva3_stn8', 'Sculptured Hills', 'Station 8 at the base of the Sculptured Hills.'),
    ('eva3_stn9', 'Van Serg', 'The blocky crater of Station 9, the last science stop.'),
    ('eva3_vip', 'Park the rover at the VIP site', 'Leave the rover east of the LM, where its camera filmed Challenger’s lift-off.'),
]

# Rover readouts called out between stops (bearing, range km), in time order, from the ALSJ
# transcript (GET in the comments). Each list runs from the stop before to the stop after.
LEGS = [
    ('eva1', ['eva1_lm', 'eva1_alsep', 'eva1_lm'], []),
    ('eva1', ['eva1_lm', 'eva1_stn1'], [(330, 0.3), (342, 0.4), (342, 0.9)]),  # 121:54-122:00
    ('eva1', ['eva1_stn1', 'eva1_sep'], [(341, 0.8), (341, 0.7), (339, 0.6), (336, 0.4)]),  # 122:39-122:45
    ('eva1', ['eva1_sep', 'eva1_lm'], []),
    ('eva2', ['eva1_lm', 'eva2_stn2'], [(78, 2.0), (82, 2.6), (80, 2.9), (83, 3.8), (82, 4.3), (82, 4.9),
                                         (81, 5.6), (81, 5.7), (78, 6.2), (78, 6.5), (77, 6.6), (74, 6.9)]),  # 141:49-142:36
    ('eva2', ['eva2_stn2', 'eva2_stn2a'], []),
    ('eva2', ['eva2_stn2a', 'eva2_stn3'], [(73, 6.3), (81, 5.7), (83, 5.7), (85, 5.8)]),  # 144:09-144:21
    ('eva2', ['eva2_stn3', 'eva2_stn4'], 'FIG7A'),
    ('eva2', ['eva2_stn4', 'eva2_stn5'], [(102, 3.8), (103, 3.4), (106, 3.2), (103, 2.5), (99, 2.0), (94, 1.7)]),  # 146:00-146:22
    ('eva2', ['eva2_stn5', 'eva1_lm'], [(83, 1.1), (81, 0.4)]),  # 146:58-147:02
    ('eva3', ['eva1_lm', 'eva3_tpr'], [(207, 0.4), (188, 0.9), (187, 1.1), (188, 1.8), (184, 2.3)]),  # 164:26-164:41
    ('eva3', ['eva3_tpr', 'eva3_stn6'], []),
    ('eva3', ['eva3_stn6', 'eva3_stn7'], [(193, 3.1)]),  # 166:03
    ('eva3', ['eva3_stn7', 'eva3_stn8'], [(210, 3.4), (214, 3.4), (226, 3.6), (227, 3.9)]),  # 166:35-166:46
    ('eva3', ['eva3_stn8', 'eva3_stn9'], [(228, 3.4), (227, 3.3), (228, 3.0), (230, 2.9), (232, 2.7), (230, 2.5)]),  # 167:40-167:49
    ('eva3', ['eva3_stn9', 'eva1_lm'], [(236, 2.1), (244, 1.7), (250, 1.4), (253, 1.1), (252, 0.9), (250, 0.9),
                                         (252, 0.6), (244, 0.4), (252, 0.2)]),  # 168:51-169:09
    ('eva3', ['eva1_lm', 'eva3_vip'], []),
]

# USGS PP 1080 fig. 7a (ALSJ a17profpaperf7a.jpg, 924 x 554 px): the route Station 3 -> Shorty, in
# figure pixels, from the Station 3 symbol to the Station 4 symbol (through LRV-5 and LRV-6).
FIG7A_ROUTE = [(376, 402), (430, 382), (485, 365), (530, 340), (582, 304), (600, 270), (615, 240),
               (640, 210), (680, 175), (700, 139), (725, 105), (750, 75), (775, 66), (810, 68),
               (825, 58), (840, 51), (862, 44)]


def resolve_positions():
    """Fill pos for table-only stops: readout + correction interpolated from confirmed stops of the EVA."""
    by_id = {s['id']: s for s in STOPS}
    for eva in (1, 2, 3):
        conf = [s for s in STOPS if s['eva'] == eva and s['readout'] and s['pos']]
        for s in STOPS:
            if s['eva'] != eva or s['pos'] is not None:
                continue
            t = gmt(s['readout'][2])
            before = [c for c in conf if gmt(c['readout'][2]) <= t]
            after = [c for c in conf if gmt(c['readout'][2]) > t]
            a, b = before[-1], after[0]
            w = (t - gmt(a['readout'][2])) / (gmt(b['readout'][2]) - gmt(a['readout'][2]))
            ra, rb = residual(a), residual(b)
            p = from_readout(*s['readout'][:2])
            s['pos'] = (p[0] + ra[0] + w * (rb[0] - ra[0]), p[1] + ra[1] + w * (rb[1] - ra[1]))
    return by_id


def gmt(s):
    h, m, sec = (int(v) for v in s.split(':'))
    return h * 3600 + m * 60 + sec


def residual(s):
    if not s['readout']:
        return (0.0, 0.0)
    p = from_readout(*s['readout'][:2])
    return (s['pos'][0] - p[0], s['pos'][1] - p[1])


def leg_points(by_id, stops, readouts):
    a, b = by_id[stops[0]], by_id[stops[-1]]
    if readouts == 'FIG7A':
        return fig7a(a['pos'], b['pos'])
    if len(stops) > 2:
        return [by_id[i]['pos'] for i in stops]
    raw = [from_readout(br, r) for br, r in readouts]
    pts = [a['pos']] + raw + [b['pos']]
    # rubber-sheet: residual at each end, interpolated by path length along the raw track
    ra, rb = residual(a), residual(b)
    track = [from_readout(*a['readout'][:2]) if a['readout'] else a['pos']] + raw + \
            [from_readout(*b['readout'][:2]) if b['readout'] else b['pos']]
    cum = [0.0]
    for p, q in zip(track, track[1:]):
        cum.append(cum[-1] + math.hypot(q[0] - p[0], q[1] - p[1]))
    out = [a['pos']]
    for i, p in enumerate(raw, start=1):
        w = cum[i] / cum[-1] if cum[-1] else 0
        out.append((p[0] + ra[0] + w * (rb[0] - ra[0]), p[1] + ra[1] + w * (rb[1] - ra[1])))
    out.append(b['pos'])
    return out


def fig7a(pa, pb):
    """Similarity transform taking the figure's Station 3 and 4 symbols onto pa and pb."""
    f0, f1 = complex(*FIG7A_ROUTE[0]), complex(*FIG7A_ROUTE[-1])
    w0, w1 = complex(*pa), complex(*pb)
    m = (w1 - w0) / (f1 - f0)  # image y and world z both point south: no flip
    return [((w0 + m * (complex(*p) - f0)).real, (w0 + m * (complex(*p) - f0)).imag) for p in FIG7A_ROUTE]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()
    by_id = resolve_positions()
    lm = by_id['eva1_lm']['pos']
    print(f'{"stop":12s} {"x":>8s} {"z":>8s}  {"from LM":>14s}  readout   actual    confirm')
    for s in STOPS:
        x, z = s['pos']
        b, r = to_readout(s['pos'])
        rd = f'{s["readout"][0]:03d}/{s["readout"][1]:.1f}' if s['readout'] else '   -   '
        d = math.hypot(x - lm[0], z - lm[1])
        az = (math.degrees(math.atan2(x - lm[0], -(z - lm[1]))) + 360) % 360
        print(f'{s["id"]:12s} {x:8.1f} {z:8.1f}  {d:7.0f} m @{az:4.0f}  {rd}  {b:05.1f}/{r:.2f}  {s["confirm"][:60]}')
    if a.check:
        return

    feats = []
    for s in STOPS:
        lon, lat = w2ll(*s['pos'])
        props = {
            'RMC': s['id'], 'sol': s['eva'], 'eva': s['eva'], 'label': s['label'], 'timeLabel': s['time'],
            'Note': s['note'], 'lon': round(lon, 7), 'lat': round(lat, 7), 'dist_total_m': 0,
            'position': s['confirm'], 'sources': s['sources'],
        }
        if s['readout']:
            props['readout'] = {'bearing_deg': s['readout'][0], 'range_km': s['readout'][1], 'get': s['readout'][2],
                                'reference': 'SEP transmitter'}
        feats.append({'type': 'Feature', 'properties': props,
                      'geometry': {'type': 'Point', 'coordinates': [round(lon, 7), round(lat, 7)]}})
    wp = {'type': 'FeatureCollection', 'name': 'apollo17_stops',
          'note': 'Generated by tools/apollo17_stops.py; sources and the placement method are documented there. '
                  'sol = EVA number. Positions are on the LROC orthophoto (lon/lat in the IAU Moon sphere, '
                  'equirectangular, standard parallel 20 deg as in terrain/meta.json).',
          'features': feats}

    trav = []
    for eva, stops, readouts in LEGS:
        pts = leg_points(by_id, stops, readouts)
        coords = [[round(c, 7) for c in w2ll(*p)] for p in pts]
        src = ('USGS PP 1080 fig. 7a route' if readouts == 'FIG7A'
               else 'rover readouts (ALSJ) fitted to the stops' if readouts else 'straight leg between stops')
        trav.append({'type': 'Feature', 'properties': {'eva': int(eva[-1]), 'fromRMC': stops[0], 'toRMC': stops[-1],
                                                       'source': src},
                     'geometry': {'type': 'LineString', 'coordinates': coords}})
    tr = {'type': 'FeatureCollection', 'name': 'apollo17_traverse',
          'note': 'Generated by tools/apollo17_stops.py: the LRV route per EVA, from the crew\'s navigation readouts '
                  'fitted to the confirmed stops, and the USGS Professional Paper route for Station 3 to Shorty.',
          'features': trav}

    objs = []
    for rmc, name, blurb in OBJECTIVES:
        s = by_id[rmc]
        objs.append({'rmc': rmc, 'sol': s['eva'], 'targetSol': s['eva'], 'name': name, 'blurb': blurb})

    for name, obj in (('waypoints.json', wp), ('traverse.json', tr), ('objectives.json', {'objectives': objs})):
        with open(os.path.join(DATA, name), 'w') as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)
            f.write('\n')
        print('wrote', name)


if __name__ == '__main__':
    main()
