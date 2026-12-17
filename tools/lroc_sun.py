#!/usr/bin/env python3
"""Sun azimuth/elevation at a site for LROC NAC images, from the CDR index.

    python3 -I tools/lroc_sun.py <INDEX.LBL> <INDEX.TAB> <lon> <lat> <image id> [...]

The CDR volumes' INDEX/INDEX.TAB (lro-l-lroc-3-cdr/LROLRC_<vol>/INDEX/, one per
volume, ~60-100 MB; download it once into work/, it is untrusted data) lists every
image with its sub-solar point. The sun's elevation at the site is 90 deg minus the
great-circle distance from the site to the sub-solar point, its azimuth the initial
bearing from the site toward that point (compass, from north through east). Prints
one JSON object per image half (LC/RC): time, incidence at the image centre, and
the sun at the site.
"""
import json
import math
import re
import sys


def columns(lbl: str) -> dict:
    cols, cur = {}, {}
    for line in open(lbl, errors='replace'):
        m = re.match(r'\s*(NAME|START_BYTE|BYTES)\s*=\s*"?([^"\s]+)', line)
        if not m:
            continue
        k, v = m.groups()
        if k == 'NAME':
            cur = {'name': v}
        elif k == 'START_BYTE':
            cur['start'] = int(v)
        elif k == 'BYTES' and 'start' in cur:
            cols[cur['name']] = (cur['start'] - 1, cur['start'] - 1 + int(v))
    return cols


def sun_at(lon: float, lat: float, slon: float, slat: float) -> tuple[float, float]:
    p1, p2, dl = math.radians(lat), math.radians(slat), math.radians(slon - lon)
    c = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    el = 90 - math.degrees(math.acos(max(-1.0, min(1.0, c))))
    az = math.degrees(math.atan2(math.sin(dl) * math.cos(p2),
                                 math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return az % 360, el


def main():
    lbl, tab, lon, lat, *ids = sys.argv[1:]
    lon, lat = float(lon), float(lat)
    cols = columns(lbl)
    get = lambda row, k: row[cols[k][0]:cols[k][1]].strip().strip('"').strip()  # noqa: E731
    for row in open(tab, errors='replace'):
        pid = get(row, 'PRODUCT_ID')
        if not any(pid.startswith(i) for i in ids):
            continue
        slat, slon = float(get(row, 'SUB_SOLAR_LATITUDE')), float(get(row, 'SUB_SOLAR_LONGITUDE'))
        az, el = sun_at(lon, lat, slon, slat)
        print(json.dumps({'product': pid, 'start': get(row, 'START_TIME'),
                          'incidence_deg': float(get(row, 'INCIDENCE_ANGLE')),
                          'center': [float(get(row, 'CENTER_LONGITUDE')), float(get(row, 'CENTER_LATITUDE'))],
                          'sun_az_deg': round(az, 1), 'sun_el_deg': round(el, 1)}))


if __name__ == '__main__':
    main()
