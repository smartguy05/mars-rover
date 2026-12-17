#!/usr/bin/env python3
"""Apollo 17 stop photographs from the Apollo Lunar Surface Journal's image library.

Builds public/missions/apollo17/data/photos.json (read by src/waypoints/staticPhotos.ts)
and self-hosted downsized copies under public/missions/apollo17/photos/, plus a manifest
of every station panorama's frames (work/apollo17/pano_frames.json, essentials copied to
tools/apollo17_pano_frames.json) for the panorama stitcher. Run with `python3 -I`.

Source: https://apollojournals.org/alsj/a17/images17.html ("Mission Images by Magazine
Number"). Every frame entry there reads

    AS17-137-20990 (OF300) ( <a name="20990"> <a href="…jpg">…</a> or <a href="…HR.jpg">…</a> )
    <blockquote><a href="a17.sta4.html#1453220">145:32:20</a> caption…</blockquote>

so each frame has a magazine, a frame number, a low- and a high-resolution scan, a
caption and usually a link into the journal at the ground elapsed time (GET) it was
taken. The Hasselblad magazines used on the surface are 133–147 (139 and 144 are the
500 mm lens). A frame without a time takes the time of its nearest timed neighbours on
the same magazine (frames on one magazine were exposed in order).

Stops: each stop in waypoints.json gets a window of GET (STOP_WINDOWS below, read off
the journal pages' timestamps: arrival and departure as the transcript gives them). A
frame belongs to a stop when its time falls in the window, or, for an untimed frame,
when both timed neighbours do. Frames shot while driving (the journal's traverse
pages between windows) belong to no stop and are left out, as are frames the library
calls blank, sunstruck or fogged.

Pan sequences: the library's "Assembled panoramas" section lists every station pan with
its frame range ("AS17-142-21836 to 21858"); the frame captions mark pan frames too
("pan" in the caption). Both are recorded per stop in the manifest.

Stages, each cached:
  python3 -I tools/apollo_photos.py catalog   parse the library → work/apollo17/photos/catalog.json
  python3 -I tools/apollo_photos.py fetch     download HR scans (selected + all pan frames) → work/alsj/hr/
  python3 -I tools/apollo_photos.py build     WebPs + data/photos.json + pano manifest
  python3 -I tools/apollo_photos.py all       the three in order
Downloads: one at a time, a pause between requests, back off on 429/5xx; generic
User-Agent. Downloaded HTML and JPEGs are untrusted data and only parsed/decoded.
"""
from __future__ import annotations

import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MISSION = ROOT / 'public/missions/apollo17'
WORK = ROOT / 'work/apollo17/photos'
LIB = ROOT / 'work/alsj/lib/images17.html'
HR_DIR = ROOT / 'work/alsj/hr'
LO_DIR = ROOT / 'work/alsj/lo'
OUT_DIR = MISSION / 'photos'
BASE = 'https://apollojournals.org/alsj/a17/'
UA = 'Mozilla/5.0 (compatible; generic-client)'
PAUSE_S = 1.0

SURFACE_MAGS = range(133, 148)
TELEPHOTO_MAGS = {139, 144}
# Colour magazines per the library's index; the rest are black-and-white film.
COLOUR_MAGS = {134, 137, 140, 145, 146, 147}


def get_s(s: str) -> int:
    h, m, sec = (int(x) for x in s.split(':'))
    return h * 3600 + m * 60 + sec


# Stop windows in GET (h:mm:ss, inclusive), optionally limited to some magazines.
# Read from the journal pages, whose anchors are GET: a window runs from when the
# crew parks the rover to when it moves again (page ranges in brackets).
#   LM:      egress, rover deployment, flag, ALSEP offload [1ststep…alsepoff, to
#            119:07]; EVA-1 closeout [clsout1 123:16]; EVA-2 start [outcam, to the
#            drive at 141:45]; EVA-2 closeout [clsout2 146:56]; EVA-3 start [to the
#            drive at 164:20]; EVA-3 closeout [clsout3] except Gene's VIP parking.
#            The LM window pans taken from the cabin between EVAs count too.
#   ALSEP:   alsepdep + deepcore, 119:07–121:25 (the drive to Station 1 follows).
#   Steno:   sta1, 122:05–122:37.    SEP:   trvlm1 from Jack's drop-off, 122:49–123:16.
#   2:       142:38–143:47.          2a:    Cernan "I'm stopping here" 143:52:52 to
#            "We're getting on now" 144:03:41 [trvsta3].
#   3:       park at 144:24 [trvsta3] to 145:05 [trvsta4].
#   4:       sta4 145:23–145:58.     5:     sta5 146:24–146:57.
#   TPR:     the stop beside Turning Point Rock, 164:45–164:48 [trvsta6].
#   6:       sta6 164:51–166:02.     7:     sta7 166:05–166:31.
#   8:       sta8 166:36–167:35.     9:     sta9 167:52–168:49.
#   VIP:     Gene drove the rover out at 169:42 and left it to lay Seismic Charge 3
#            at 170:24 [clsout3]; the cameras were swapped then, so his frames are on
#            magazine 143 (Jack's, at the LM and ALSEP, on 134).
STOP_WINDOWS: dict[str, list[tuple[str, str, frozenset | None]]] = {
    'eva1_lm': [('112:00:00', '119:07:00', None), ('123:16:00', '141:45:00', None),
                ('146:57:00', '164:20:00', None), ('169:00:00', '175:00:00', None)],
    'eva1_alsep': [('119:07:01', '121:25:00', None)],
    'eva1_stn1': [('122:05:00', '122:37:00', None)],
    'eva1_sep': [('122:49:00', '123:15:59', None)],
    'eva2_stn2': [('142:38:00', '143:47:00', None)],
    'eva2_stn2a': [('143:52:50', '144:03:45', None)],
    'eva2_stn3': [('144:23:30', '145:05:00', None)],
    'eva2_stn4': [('145:23:00', '145:58:00', None)],
    'eva2_stn5': [('146:24:00', '146:56:59', None)],
    'eva3_tpr': [('164:45:00', '164:48:00', None)],
    'eva3_stn6': [('164:51:00', '166:02:30', None)],
    'eva3_stn7': [('166:05:00', '166:31:00', None)],
    'eva3_stn8': [('166:36:00', '167:35:00', None)],
    'eva3_stn9': [('167:52:00', '168:49:00', None)],
    'eva3_vip': [('169:42:00', '170:24:00', frozenset({143}))],
}

# Captions that name one station override the windows (some frames are untimed and
# the windows are coarse at their edges).
CAPTION_STATION = [
    (re.compile(r'\bStation 2a\b', re.I), 'eva2_stn2a'),
    (re.compile(r'\bStation 1\b'), 'eva1_stn1'),
    (re.compile(r'\bStation 2\b(?!a)'), 'eva2_stn2'),
    (re.compile(r'\bStation 3\b'), 'eva2_stn3'),
    (re.compile(r'\bStation 4\b'), 'eva2_stn4'),
    (re.compile(r'\bStation 5\b'), 'eva2_stn5'),
    (re.compile(r'\bStation 6\b'), 'eva3_stn6'),
    (re.compile(r'\bStation 7\b'), 'eva3_stn7'),
    (re.compile(r'\bStation 8\b'), 'eva3_stn8'),
    (re.compile(r'\bStation 9\b'), 'eva3_stn9'),
    (re.compile(r'\bat the VIP site\b'), 'eva3_vip'),
    (re.compile(r'\bat the SEP site\b|^SEP site\b'), 'eva1_sep'),
]
# A caption naming a station only as a direction or a cross-reference.
NOT_AT = re.compile(r'\b(to|toward|towards|from|of|beyond|over|above|near|approach(ing)?|between) (the )?Station', re.I)
# Frames left out: blank, fogged, sun- or light-struck, badly blurred or exposed,
# accidental shots of the rover's floor and seats, and frames taken from lunar orbit
# (magazine 139 went back up with Gene and was finished in orbit).
REJECT = re.compile(r'^\W*(blank|fogged|out[- ]of[- ]focus)\b|\b(sunstruck|sun-struck|lightstruck|light-struck|badly blurred|'
                    r'overexposed|over-exposed|underexposed|LRV (floor|seats?)\b|from orbit|lunar orbit|CSM|Rev\.? ?\d)', re.I)
DRIVING = re.compile(r'\b(LRV traverse|traverse from|traverse to|traverse photo|while driving|during the drive|drive (to|back)|on the way (to|back))\b', re.I)
TPR = re.compile(r'Turning Point Rock', re.I)


def strip(s: str) -> str:
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


# ------------------------------------------------------------------ catalog

FRAME = re.compile(
    r'AS17-(1[3-4]\d)-(\d{5})\s*(\(OF300\))?\s*\(\s*<a name="[^"]*">\s*</a>(.*?)\)\s*<blockquote>(.*?)</blockquote>',
    re.S)
PANS = re.compile(
    r'(?:<a [^>]*href="(a17\.[a-z0-9]+\.html)#(\d{7})"[^>]*>(\d{3}:\d\d:\d\d)</a>)?\s*([^<>()]{3,140}?)\s*\(\s*<a href="(a17pan[^"]+)"[^>]*>[^<]*</a>'
    r'.*?<blockquote>(.*?)</blockquote>', re.S)


def catalog() -> list[dict]:
    t = LIB.read_text(encoding='latin-1')
    frames: list[dict] = []
    # Italic notes between entries ("Gene borrows the camera…") give context.
    for m in FRAME.finditer(t):
        mag, num = int(m.group(1)), int(m.group(2))
        if mag not in SURFACE_MAGS:
            continue
        links = re.findall(r'href="([^"]+\.jpg)"', m.group(4), re.I)
        lo = next((l for l in links if not re.search(r'HR\.jpg$', l, re.I)), None)
        hr = next((l for l in links if re.search(r'HR\.jpg$', l, re.I)), None)
        body = m.group(5)
        tm = re.search(r'href="(a17\.[a-z0-9]+\.html)#(\d{7})"[^>]*>\s*(\d{3}:\d\d:\d\d)\s*</a>', body)
        tm2 = None if tm else re.match(r'\s*(\d{3}:\d\d:\d\d)\b', strip(body))
        get = tm.group(3) if tm else (tm2.group(1) if tm2 else None)
        page = tm.group(1) if tm else None
        cap = strip(body)
        if get and cap.startswith(get):
            cap = cap[len(get):].strip()
        frames.append({
            'id': f'AS17-{mag}-{num}', 'mag': mag, 'frame': num, 'of300': bool(m.group(3)),
            'lo': lo, 'hr': hr, 'get': get, 'page': page, 'caption': cap, 'pos': m.start(),
        })
    # De-duplicate (anaglyph and enhanced entries repeat an id): keep the first.
    seen, out = set(), []
    for f in frames:
        if f['id'] in seen:
            continue
        seen.add(f['id'])
        out.append(f)
    out.sort(key=lambda f: (f['mag'], f['frame']))
    # Times that run backwards on a magazine are typos in the library (frames on a
    # magazine were exposed in order): keep the longest non-decreasing run of
    # times and treat the others as untimed.
    for mag in SURFACE_MAGS:
        mf = [f for f in out if f['mag'] == mag and f['get']]
        ts = [get_s(f['get']) for f in mf]
        best = [1] * len(ts)
        prev = [-1] * len(ts)
        for i in range(len(ts)):
            for j in range(i):
                if ts[j] <= ts[i] and best[j] + 1 > best[i]:
                    best[i], prev[i] = best[j] + 1, j
        keep, i = set(), max(range(len(ts)), key=lambda k: best[k]) if ts else -1
        while i >= 0:
            keep.add(i)
            i = prev[i]
        for k, f in enumerate(mf):
            if k not in keep:
                f['get_dropped'] = f['get']
                f['get'] = None
    # Untimed frames: nearest timed neighbours on the same magazine.
    for mag in SURFACE_MAGS:
        mf = [f for f in out if f['mag'] == mag]
        timed = [i for i, f in enumerate(mf) if f['get']]
        for i, f in enumerate(mf):
            f['get_s'] = get_s(f['get']) if f['get'] else None
            if f['get']:
                f['get_src'] = 'caption'
                continue
            prev = max((j for j in timed if j < i), default=None)
            nxt = min((j for j in timed if j > i), default=None)
            f['near_prev'] = i - prev if prev is not None else 99
            f['get_prev'] = get_s(mf[prev]['get']) if prev is not None else None
            f['get_next'] = get_s(mf[nxt]['get']) if nxt is not None else None
            f['get_src'] = 'neighbours'
    pans = parse_pans(t)
    WORK.mkdir(parents=True, exist_ok=True)
    (WORK / 'catalog.json').write_text(json.dumps({'frames': out, 'pans': pans}, indent=1))
    print(f'catalog: {len(out)} surface-magazine frames, {sum(1 for f in out if f["hr"])} with HR scans, '
          f'{len(pans)} assembled pans')
    return out


def parse_pans(t: str) -> list[dict]:
    """The library's assembled-panorama entries: title, time, frame ranges."""
    start = t.find('NAME="Pans"')
    if start < 0:
        start = t.find('name="Pans"')
    end = t.find('NAME="Crew"', start)
    sec = t[start:end] if start >= 0 else ''
    pans = []
    # Split into entries at each "image" link to an assembled pan.
    entries = re.split(r'(?=<a [^>]*href="a17\.[a-z0-9]+\.html#\d{7}"[^>]*>\d{3}:\d\d:\d\d</a>)', sec)
    for e in entries:
        tm = re.match(r'<a [^>]*href="(a17\.[a-z0-9]+\.html)#(\d{7})"[^>]*>(\d{3}:\d\d:\d\d)</a>\s*([^(<]*)', e)
        if not tm:
            continue
        title = strip(tm.group(4))
        text = strip(e)
        ranges = []
        # "AS17-142-21836 to 21858" (with the numbers inside links), possibly several.
        for r in re.finditer(r'AS17-(1\d\d)-\s*(\d{5})\s*(?:to|-|through|and)\s*(?:AS17-1\d\d-)?\s*(\d{5})', text):
            ranges.append([int(r.group(1)), int(r.group(2)), int(r.group(3))])
        # Further ranges on the same magazine: "… are 21961 to 21982".
        if ranges:
            mag = ranges[0][0]
            for r in re.finditer(r'(?<![-\d])(\d{5})\s*to\s*(\d{5})', text):
                rr = [mag, int(r.group(1)), int(r.group(2))]
                if rr not in ranges and 20193 <= rr[1] <= 22606:
                    ranges.append(rr)
        pans.append({'page': tm.group(1), 'get': tm.group(3), 'title': title, 'ranges': ranges,
                     'note': text[:400]})
    return pans


# ------------------------------------------------------------------ assignment

def windows() -> list[tuple[int, int, str, frozenset | None]]:
    return [(get_s(a), get_s(b), stop, mags) for stop, ws in STOP_WINDOWS.items() for a, b, mags in ws]


def stop_at(t: int | None, mag: int, ws) -> str | None:
    if t is None:
        return None
    # A window limited to some magazines wins for those magazines (the VIP window lies
    # inside the LM's EVA-3 closeout window) and leaves the others to the open windows.
    for a, b, s, mags in ws:
        if a <= t <= b and mags is not None and mag in mags:
            return s
    for a, b, s, mags in ws:
        if a <= t <= b and mags is None:
            return s
    return None


def frame_time(f: dict) -> int | None:
    """The frame's GET, or for an untimed frame its earlier timed neighbour's."""
    return f['get_s'] if f['get_s'] is not None else f.get('get_prev') or f.get('get_next')


def assign(frames: list[dict]) -> None:
    ws = windows()
    for f in frames:
        mag = f['mag']
        if f['get_s'] is not None:
            s = stop_at(f['get_s'], mag, ws)
        else:
            a = stop_at(f.get('get_prev'), mag, ws)
            b = stop_at(f.get('get_next'), mag, ws)
            # both timed neighbours at the same stop; at a magazine's end, only within
            # three frames of the last timed one
            s = a if a == b else None
            if s is None and f.get('get_next') is None and f.get('near_prev', 99) <= 3:
                s = a
        cap = f['caption']
        # Only the caption's opening counts ("Station 6. …", "EVA-3 at the VIP site.");
        # later mentions are usually cross-references.
        head = cap[:60]
        named = {st for rx, st in CAPTION_STATION if rx.search(head)}
        if len(named) == 1 and not NOT_AT.search(head):
            s = named.pop()
        f['driving'] = bool(DRIVING.search(cap))
        if f['driving']:
            t = frame_time(f)
            # Rover views of Turning Point Rock while the crew were stopped beside it
            # or pulling up to it; every other frame shot from the moving rover is
            # left out: it was taken between stops.
            if TPR.search(cap) and t is not None and get_s('164:35:00') <= t <= get_s('164:51:00'):
                s = 'eva3_tpr'
            elif s != 'eva3_tpr':
                s = None
        f['stop'] = s
        f['reject'] = bool(REJECT.search(cap)) or not f['hr']


def stop_pans(cat: dict, frames: list[dict]) -> list[dict]:
    """Assembled pans with a stop: frame ids, stop, photographer, lens, film."""
    by_num = {f['frame']: f for f in frames}
    ws = windows()
    pans = []
    for p in cat['pans']:
        if not p['ranges']:
            continue
        nums: list[int] = []
        for _mag, a, b in p['ranges']:
            for n in range(min(a, b), max(a, b) + 1):
                if n in by_num and n not in nums:
                    nums.append(n)
        if not nums:
            continue
        nums.sort()
        mag = by_num[nums[0]]['mag']  # the library has a few magazine typos; frame numbers are unique
        stop = stop_at(get_s(p['get']), mag, ws)
        title = p['title'] or 'Panorama'
        if re.search(r'\b(traverse|return from|rover pan|lrv pan|film strip|animation)\b', title, re.I):
            stop = None
        if stop is None:
            continue
        who = re.match(r"(Gene|Jack)'s\b", title)
        pans.append({
            'stop': stop, 'title': title, 'get': p['get'], 'journal': p['page'],
            'magazine': mag, 'frames': [by_num[n]['id'] for n in nums],
            'photographer': CREW[who.group(1)] if who else None,
            'lens_mm': 500 if mag in TELEPHOTO_MAGS or '500' in title else 60,
            'film': 'colour' if mag in COLOUR_MAGS else 'bw',
            'cabin_window': bool(re.search(r'window', title, re.I)),
            # the library's own ranges (an entry can list two sequences, e.g. one per LM window)
            'ranges': [[mag, min(a, b), max(a, b)] for _m, a, b in p['ranges']],
        })
    # A range inside a larger one of the same stop is a detail assembly of it.
    for p in pans:
        for q in pans:
            if q is not p and q['stop'] == p['stop'] and set(p['frames']) < set(q['frames']):
                p['detail_of'] = q['title']
                break
    return pans


CREW = {'Gene': 'Eugene Cernan', 'Jack': 'Harrison Schmitt'}
SHOT_BY = [
    re.compile(r"\b(Gene|Jack)'s (?:[\w-]+ ){0,4}?(pan|photo|photos|picture|pictures|frame|frames|stereo|locator|locators|series|shot|shots|flightline|portrait of|coverage|500)\b"),
    re.compile(r'\btaken by (Gene|Jack)\b'),
    re.compile(r'\b(Gene|Jack) (?:then |also |probably |may have )?(took|takes|has taken|raised his aim|lowered his aim|turned (?:slightly )?to his|stepped|moved back|took this|aimed)\b'),
]


def photographers(frames: list[dict], pans: list[dict]) -> None:
    for f in frames:
        f['photographer'], f['photographer_basis'] = None, None
        hits = {m.group(1) for rx in SHOT_BY for m in rx.finditer(f['caption'])}
        if len(hits) == 1:
            f['photographer'], f['photographer_basis'] = CREW[hits.pop()], 'caption'
    by_id = {f['id']: f for f in frames}
    for p in pans:
        if p['photographer'] and not p.get('detail_of'):
            for i in p['frames']:
                if by_id[i]['photographer_basis'] != 'caption':
                    by_id[i]['photographer'], by_id[i]['photographer_basis'] = p['photographer'], 'pan'
    # A magazine stays on one camera through a stop unless the crew swapped: where
    # every explicit attribution on (magazine, stop) agrees, and there are at least
    # three, the rest of the group takes it.
    groups: dict[tuple, list[dict]] = {}
    for f in frames:
        if f['stop']:
            groups.setdefault((f['mag'], f['stop']), []).append(f)
    for g in groups.values():
        names = [f['photographer'] for f in g if f['photographer_basis'] in ('caption', 'pan')]
        if len(names) >= 3 and len(set(names)) == 1:
            for f in g:
                if not f['photographer']:
                    f['photographer'], f['photographer_basis'] = names[0], 'magazine'


# ------------------------------------------------------------------ classification and captions

TABS = [  # in the browser's order, after "All"
    ('crew', 'Crew and rover'),
    ('samples', 'Samples and close-ups'),
    ('views', 'Views'),
    ('pan', 'Panorama frames'),
    ('tele', '500 mm telephoto'),
]
SAMPLE_WORDS = re.compile(r'\b(samples?|sampled|sampling|close-?up|stereo|stereopair|companion|before|after|down-sun|cross-sun|up-sun|gnomon|rake|trench|core|drive tube|scoop|tongs|fragment|vesicles?|breccia|basalt|orange soil|chip|outcrop|contact|clod|fillet|detail)\b', re.I)
CREW_WORDS = re.compile(r'\b(Gene|Jack|Cernan|Schmitt|Rover|LRV|LM|flag|plaque|ALSEP|Central Station|RTG|experiment|antenna|gravimeter|SEP|LCRU|TV camera|fender|PLSS|seat|MESA|ladder|charge|geophone)\b')


def classify(f: dict, in_pan: bool) -> str:
    if f['mag'] in TELEPHOTO_MAGS:
        return 'tele'
    if in_pan or re.search(r'\bpan\b', f['caption'], re.I):
        return 'pan'
    if SAMPLE_WORDS.search(f['caption']):
        return 'samples'
    if CREW_WORDS.search(f['caption']):
        return 'crew'
    return 'views'


# What a frame shows, in our own words, in the order listed: things, then places.
THINGS = [
    (r'\borange soil\b', 'orange soil'), (r'\btrench\b', 'trench'),
    (r"\bTracy's Rock\b|\bStation 6 boulder\b|\bSplit Rock\b", 'the Station 6 boulder'),
    (r'\bfragments? \d', 'FRAGMENTS'),
    (r'\bboulders\b', 'boulders'), (r'\bboulder\b', 'boulder'), (r'\boutcrops?\b', 'outcrop'),
    (r'\bvesicles?|vesicular', 'vesicular rock'), (r'\bbreccia\b', 'breccia'),
    (r'\bgnomon\b', 'gnomon'), (r'\brake\b', 'rake'), (r'\b(drive tube|core tube|double core|deep core|core)\b', 'core tube'),
    (r'\bscoop\b', 'scoop'), (r'\btongs\b', 'tongs'),
    (r'\bfootprints?\b', 'footprints'), (r'\b(Rover|LRV) tracks\b|\btracks\b', 'rover tracks'),
    (r'\b(Rover|LRV)\b(?! tracks)', 'the rover'), (r'\bTV camera\b', 'the TV camera'), (r'\bhigh-gain\b', 'the high-gain antenna'),
    (r'\bfender\b', 'the fender'),
    (r'\bLM\b(?! window)(?! cabin)|\blunar module\b|\bChallenger\b', 'the LM'), (r'\bflag\b', 'the flag'), (r'\bplaque\b', 'the plaque'),
    (r'\bCentral Station\b', 'the ALSEP central station'), (r'\bRTG\b', 'the RTG'),
    (r'\bheat flow\b|\bHFE\b', 'the heat-flow experiment'), (r'\bLSPE\b|\bgeophones?\b(?! Rock)', 'seismic-profiling geophones'),
    (r'\bLSG\b', 'the gravimeter'), (r'\bgravimeter\b', 'the traverse gravimeter'), (r'\bLEAM\b', 'LEAM'), (r'\bLACE\b', 'LACE'),
    (r'\bSEP (transmitter|antenna|array)\b', 'the SEP transmitter'), (r'\bSEP\b(?! (transmitter|antenna|array|site))', 'the SEP receiver'),
    (r'\bseismic charge|\bCharge \d\b|\bexplosive package', 'a seismic charge'),
    (r'\bEarth\b', 'Earth'), (r'\bplss\b', 'a backpack'),
]
PLACES = [
    (r'\bGeophone Rock\b', 'Geophone Rock'),
    (r'\bSouth Massif\b', 'South Massif'), (r'\bNorth Massif\b', 'North Massif'), (r'\bEast Massif\b', 'East Massif'),
    (r'\bSculptured Hills\b', 'Sculptured Hills'), (r'\bFamily Mountain\b', 'Family Mountain'),
    (r'\bBear Mountain\b', 'Bear Mountain'), (r'\bWessex Cleft\b', 'Wessex Cleft'), (r'\bscarp\b', 'the scarp'),
    (r'\blight mantle\b', 'the light mantle'),
    (r'\bShorty\b', 'Shorty'), (r'\bCamelot\b', 'Camelot'), (r'\bVan Serg\b', 'Van Serg'), (r'\bNansen\b', 'Nansen'),
    (r'\bBallet\b', 'Ballet Crater'), (r'\bHenry\b', 'Henry'), (r'\bSherlock\b', 'Sherlock'), (r'\bSteno\b', 'Steno'),
    (r'\bLara\b', 'Lara'), (r'\bVictory\b', 'Victory'), (r'\bPoppie\b', 'Poppie'), (r'\bHole-in-the-Wall\b', 'Hole-in-the-Wall'),
    (r'\bTurning Point Rock\b', 'Turning Point Rock'),
]
CASE_SENSITIVE = {'the rover', 'the LM', 'the RTG', 'LEAM', 'LACE', 'Earth', 'the gravimeter'}
KINDS = [
    (r'\bstereo|stereopair|\bcompanion\b', 'Stereo pair'), (r'\bflightline\b', 'Flight-line stereo'),
    (r'\bdown-sun\b', 'Down-sun view'), (r'\bcross-sun\b', 'Cross-sun view'), (r'\bup-sun\b', 'Up-sun view'),
    (r'\blocator\b', 'Locator view'), (r'"before"|\bbefore photo|\bbefore\b of', 'Sample site before sampling'),
    (r'"after"|\bafter photo', 'Sample site after sampling'),
    (r'\bclose-?up\b', 'Close-up'), (r'\bLM (window|cabin)\b|\bwindow pan\b', 'From the LM window'),
]


def found(table, cap: str) -> list[str]:
    out = []
    for rx, phrase in table:
        if phrase not in out and re.search(rx, cap, 0 if phrase in CASE_SENSITIVE else re.I):
            out.append(phrase)
    return out


def join(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ', '.join(xs[:-1]) + ' and ' + xs[-1]


SUBJECT_VERBS = (r'is|was|are|stands|standing|holds|holding|with|at|in|on|near|beside|running|runs|working|works|kneeling|'
                 r'uses|using|carries|carrying|reaching|reaches|walks|walking|leaning|leans|digging|sampling|samples|'
                 r'collecting|getting|gets|driving|seated|sitting|pulling|pushing|deploying|deploys|setting|sets|'
                 r'taking a|unloading|loading|bending|jumping|hops|hopping|salutes|saluting|examines|examining|'
                 r'adjusting|adjusts|looking|looks|appears|can be seen|is visible')


def people_in(cap: str, photographer: str | None) -> list[str]:
    """Crew members the caption says are in the picture (not those it says took it)."""
    out = []
    for first, full in CREW.items():
        subject = re.search(rf"\b{first} (?:{SUBJECT_VERBS})\b|\b(?:of|shows|showing|and|photo of|picture of) {first}\b(?!'s)|"
                            rf"\b{first}'s (?:shadow|legs?|arm|boots?|PLSS|backpack|suit|helmet|visor|portrait)\b", cap)
        if subject and full != photographer and not re.search(rf'\b{first} (?:has|had) (?:\w+ )?camera', cap):
            out.append(full.split()[-1])
    return out


def make_caption(f: dict, stop_label: str, pan: dict | None) -> str:
    if f['id'] in CAPTIONS:
        return CAPTIONS[f['id']]
    cap = f['caption']
    # "stereo companion to 20394", "Rightward of 20544", "Similar to 20542": the
    # other frame's caption says what is in the picture.
    ref = re.search(r'\b(?:companion (?:to|of)|[Rr]ightward of|[Ll]eftward of|[Ss]imilar to)\s+(\d{5})\b', cap)
    if ref and int(ref.group(1)) in BY_NUM and not pan and int(ref.group(1)) != f['frame']:
        other = BY_NUM[int(ref.group(1))]
        prefix = 'Stereo pair' if re.search(r'companion', cap) else None
        base = make_caption({**other, 'id': '', 'caption': other['caption']}, stop_label, None)
        if prefix and base.startswith(('Cross-sun view', 'Down-sun view', 'Up-sun view')):
            kind, _, rest = base.partition(':')
            return f"{kind.replace(' view', '')} stereo pair{':' + rest if rest else ''}"
        if prefix and not base.startswith(('Stereo', 'Flight-line')):
            base = f'{prefix}: {base[0].lower() + base[1:]}' if not re.match(r'(View|Close-up|Cross|Down|Up|Locator|Sample)', base) else f'{prefix} — {base}'
        return base
    places = found(PLACES, cap)
    if pan:
        i = pan['frames'].index(f['id']) + 1
        text = f"{pan['title']}, frame {i} of {len(pan['frames'])}"
        return text + (f" — {join(places[:3])}" if places else '')
    kind = next((k for rx, k in KINDS if re.search(rx, cap, re.I)), None)
    if f['mag'] in TELEPHOTO_MAGS:
        kind = '500 mm telephoto view'
    things = found(THINGS, cap)
    if 'FRAGMENTS' in things:
        nums = sorted({n for pair in re.findall(r'\b[Ff]ragments? (\d)(?:,? (?:and )?(\d))?', cap) for n in pair if n})
        things[things.index('FRAGMENTS')] = ('fragments ' + join(nums)) if len(nums) > 1 else f'fragment {nums[0]}'
        things = [t for t in things if t not in ('boulder', 'boulders')] if 'the Station 6 boulder' in things else things
    if 'the Station 6 boulder' in things:
        things = [t for t in things if t not in ('boulder', 'boulders')]
    if kind == 'From the LM window':
        things = [t for t in things if t != 'the LM']
    # Apollo 17 sample numbers are 70000-79999; the journal often drops the 7 ("sample 0255").
    samples = sorted({('7' + n if len(n) == 4 else n) for n in re.findall(r'\b[Ss]amples? (7\d{4}|\d{4})\b', cap)})
    if samples:
        things.append(('samples ' if len(samples) > 1 else 'sample ') + join(samples[:3]))
    who = people_in(cap, f.get('photographer'))
    subj = who + things
    if len(subj) > 5:
        subj = subj[:5]
    text = join(subj) if subj else ''
    if places:
        text = (text + ' — ' if text else '') + join(places[:3])
    if kind and text:
        return f'{kind}: {text}'
    if kind:
        return f'{kind} at {stop_label}'
    if text:
        return text[0].upper() + text[1:]
    return f'View at {stop_label}'


# Hand-written captions for frames whose generated caption would miss the point.
CAPTIONS: dict[str, str] = {
    'AS17-141-21550': 'From the rover, nearing Turning Point Rock: the dark boulder, the rock and the Station 6 boulder beyond',
    'AS17-134-20506': 'The LM and the flag up-sun at the end of EVA 3, rover tracks in front',
    'AS17-143-21938': 'Cernan threw his geology hammer: the hammer in flight against the black sky',
    'AS17-143-21939': 'The thrown hammer, end-on and barely visible, still in flight',
    'AS17-143-21940': 'Dust kicked up where the hammer came down',
    'AS17-143-21941': 'Schmitt watches the dust settle where the hammer landed',
    'AS17-137-20961': 'The Earth over the valley, photographed by Cernan at Station 2',
    'AS17-145-22156': 'Schmitt skims soil off the top of a tabular rock',
    'AS17-142-21716': 'Cernan examines a sample',
    'AS17-146-22295': 'The hole left by the core tube; its walls stood up firmly',
    'AS17-141-21605': 'Cernan’s dust-caked legs, the rover behind',
    'AS17-134-20452': 'Schmitt climbs back onto the rover',
    'AS17-134-20454': 'Schmitt climbs back onto the rover',
    'AS17-139-21198': '500 mm telephoto view across the valley toward Station 2',
    'AS17-139-21201': '500 mm telephoto view across the valley toward Station 2',
    'AS17-138-21098': 'Stereo pair before sampling: the soil that seemed to glow orange (sample 73150)',
    'AS17-138-21099': 'Stereo pair before sampling: the soil that seemed to glow orange (sample 73150)',
    'AS17-138-21040': 'South-east face of Boulder 2, where several samples were chipped off',
    'AS17-138-21036': 'After sampling the overhang of the boulder',
    'AS17-135-20539': 'Cross-sun view of a raindrop-like pattern in the soil (sample 70275)',
    'AS17-135-20540': 'Cross-sun view of a raindrop-like pattern in the soil',
    'AS17-146-22333': 'Flight-line stereo: Schmitt at the boulder with his hammer',
    'AS17-146-22337': 'Flight-line stereo: Schmitt at the boulder with his hammer',
    'AS17-134-20384': 'Schmitt with the flag, the Earth above',
    'AS17-134-20387': 'Cernan holding the flag’s corner, the Earth above him',
    'AS17-140-21391': 'Cernan at the start of EVA 3, Schmitt and the South Massif reflected in his visor',
    'AS17-140-21496': 'Schmitt walks back round the split boulder with the gnomon, the East Massif beyond',
    'AS17-145-22165': 'Schmitt running back to the rover with the scoop, Bear Mountain beyond',
    'AS17-137-21011': 'Schmitt at the rover with the double core; the orange-soil trench beyond',
    'AS17-137-20979': 'The rover’s replacement fender, mended with maps and tape, before leaving Station 2',
    'AS17-147-22526': 'Cernan on the rover’s first test drive, the right front wheel throwing dust',
    'AS17-135-20533': 'Schmitt’s sample site at the SEP transmitter while he waited for the rover (sample 70255)',
}


# ------------------------------------------------------------------ selection

BUDGET = {
    'eva1_lm': 45, 'eva1_alsep': 40, 'eva1_stn1': 30, 'eva1_sep': 30,
    'eva2_stn2': 50, 'eva2_stn2a': 25, 'eva2_stn3': 35, 'eva2_stn4': 40, 'eva2_stn5': 40,
    'eva3_tpr': 30, 'eva3_stn6': 50, 'eva3_stn7': 35, 'eva3_stn8': 35, 'eva3_stn9': 50, 'eva3_vip': 30,
}
PAN_EVERY = 4  # a pan contributes about every fourth frame to the browser


def select(frames: list[dict], pans: list[dict]) -> dict[str, list[dict]]:
    pan_of: dict[str, dict] = {}
    for p in sorted(pans, key=lambda p: bool(p.get('detail_of'))):
        for i in p['frames']:
            pan_of.setdefault(i, p)
    for f in frames:
        p = pan_of.get(f['id'])
        if p and not f['reject']:
            f['stop'] = p['stop']  # an assembled pan's frames were all taken at its stop
    out: dict[str, list[dict]] = {}
    for stop, budget in BUDGET.items():
        cand = [f for f in frames if f['stop'] == stop and not f['reject']]
        for f in cand:
            f['tab'] = classify(f, f['id'] in pan_of)
        pan_f = [f for f in cand if f['tab'] == 'pan']
        tele = [f for f in cand if f['tab'] == 'tele']
        other = [f for f in cand if f['tab'] not in ('pan', 'tele')]
        # Pan frames: evenly spaced through each pan (the stitched pan shows the rest).
        pan_pick: list[dict] = []
        for p in pans:
            if p['stop'] != stop or p.get('detail_of'):
                continue
            ids = [i for i in p['frames'] if any(f['id'] == i and not f['reject'] for f in cand)]
            pan_pick += [f for f in cand if f['id'] in ids[::PAN_EVERY]]
        pan_pick += [f for f in pan_f if f['id'] not in pan_of][:4]  # pan frames outside an assembled pan
        tele_pick = tele[:: max(1, len(tele) // max(1, budget // 6))][: budget // 6]
        rest = budget - min(len(pan_pick), budget // 3) - len(tele_pick)

        def score(f: dict) -> float:
            c = f['caption']
            return (len(c) + 60 * bool(re.search(r'\b(Gene|Jack|Rover|LRV|flag|Earth)\b', c))
                    + 40 * bool(re.search(r'\b7\d{4}\b', c)) - 80 * bool(re.search(r'\b(similar to|blurred|glare|dark)\b', c, re.I)))
        other_pick = sorted(other, key=score, reverse=True)[:rest]
        picked = {f['id']: f for f in other_pick + tele_pick + pan_pick[: max(budget // 3, budget - len(other_pick) - len(tele_pick))]}
        # The famous frames with hand-written captions are always shown.
        picked |= {f['id']: f for f in cand if f['id'] in CAPTIONS}
        sel = sorted(picked.values(), key=lambda f: (frame_time(f) or 0, f['mag'], f['frame']))
        out[stop] = sel
    return out


# ------------------------------------------------------------------ download

def fetch(url: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 0:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    delay = 30.0
    for attempt in range(6):
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
            tmp = dest.with_suffix(dest.suffix + '.part')
            tmp.write_bytes(data)
            tmp.rename(dest)
            time.sleep(PAUSE_S)
            return True
        except urllib.error.HTTPError as e:
            if e.code == 404:
                print(f'  404 {url}')
                time.sleep(PAUSE_S)
                return False
            if e.code in (429, 500, 502, 503, 504):
                print(f'  {e.code} on {url}; backing off {delay:.0f} s')
                time.sleep(delay)
                delay *= 2
                continue
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            print(f'  {e} on {url}; retrying in {delay:.0f} s')
            time.sleep(delay)
            delay *= 2
    raise SystemExit(f'giving up on {url}')


BY_NUM: dict[int, dict] = {}


def load() -> tuple[list[dict], list[dict], dict[str, list[dict]]]:
    cat = json.loads((WORK / 'catalog.json').read_text()) if (WORK / 'catalog.json').exists() else None
    if cat is None:
        catalog()
        cat = json.loads((WORK / 'catalog.json').read_text())
    frames = cat['frames']
    BY_NUM.update({f['frame']: f for f in frames})
    assign(frames)
    pans = stop_pans(cat, frames)
    photographers(frames, pans)
    sel = select(frames, pans)
    return frames, pans, sel


def stage_fetch() -> None:
    frames, pans, sel = load()
    by_id = {f['id']: f for f in frames}
    want: list[str] = []
    for fs in sel.values():
        want += [f['id'] for f in fs]
    for p in pans:
        want += p['frames']
    want = list(dict.fromkeys(i for i in want if by_id[i]['hr']))
    todo = [i for i in want if not (HR_DIR / by_id[i]['hr']).exists()]
    print(f'fetch: {len(want)} HR scans wanted, {len(todo)} to download')
    for k, i in enumerate(todo):
        if fetch(BASE + by_id[i]['hr'], HR_DIR / by_id[i]['hr']) and k % 25 == 0:
            print(f'  {k + 1}/{len(todo)} {i}', flush=True)


# ------------------------------------------------------------------ build

LAUNCH_UTC = (1972, 12, 7, 5, 33, 0)  # Apollo 17 lift-off, GET 000:00:00


def utc_of(t: int | None) -> str:
    if t is None:
        return ''
    import datetime as dt
    d = dt.datetime(*LAUNCH_UTC, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=t)
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def fmt_get(t: int) -> str:
    return f'{t // 3600:03d}:{t // 60 % 60:02d}:{t % 60:02d}'


def stage_build() -> None:
    from PIL import Image
    frames, pans, sel = load()
    wps = json.loads((MISSION / 'data/waypoints.json').read_text())['features']
    stops = {w['properties']['RMC']: w['properties'] for w in wps}
    pan_of: dict[str, dict] = {}
    for p in sorted(pans, key=lambda p: bool(p.get('detail_of'))):
        for i in p['frames']:
            pan_of.setdefault(i, p)
    (OUT_DIR / 'thumb').mkdir(parents=True, exist_ok=True)
    out: dict[str, list[dict]] = {}
    keep: set[str] = set()
    total = 0
    for stop, fs in sel.items():
        label = stops[stop]['label']
        lst = []
        for f in fs:
            src = HR_DIR / f['hr']
            if not src.exists():
                print(f'  missing {src.name}; skipped')
                continue
            big, small = OUT_DIR / f"{f['id']}.webp", OUT_DIR / 'thumb' / f"{f['id']}.webp"
            colour = f['mag'] in COLOUR_MAGS
            if not big.exists() or not small.exists():
                im = Image.open(src)
                im = im.convert('RGB' if colour else 'L')
                for dest, side, q in ((big, 1600, 74), (small, 360, 68)):
                    k = side / max(im.size)
                    im2 = im.resize((round(im.size[0] * k), round(im.size[1] * k)), Image.LANCZOS) if k < 1 else im
                    im2.save(dest, 'WEBP', quality=q, method=6)
            keep |= {big.name, small.name}
            total += big.stat().st_size + small.stat().st_size
            p = pan_of.get(f['id']) if f['tab'] == 'pan' else None
            t = frame_time(f)
            lst.append({
                'imageid': f['id'],
                'sol': stops[stop]['sol'],
                'site': 0, 'drive': '',
                'instrument': f"Hasselblad {'500' if f['mag'] in TELEPHOTO_MAGS else '60'} mm",
                'tab': f['tab'],
                'dateTakenUtc': utc_of(t),
                'get': f['get'] or (fmt_get(t) if t is not None else ''),
                'getApprox': f['get'] is None and t is not None,
                'small': f"../photos/thumb/{f['id']}.webp",  # relative to data/photos.json
                'medium': f"../photos/{f['id']}.webp",
                'large': f"../photos/{f['id']}.webp",
                'fullRes': '',
                'link': f"{BASE}images17.html#{f['frame']}",
                'caption': make_caption(f, label, p),
                'photographer': f['photographer'] or '',
                'film': 'colour' if colour else 'bw',
                'magazine': f"{f['mag']}",
            })
        out[stop] = lst
    # Remove WebPs of frames no longer selected.
    for d in (OUT_DIR, OUT_DIR / 'thumb'):
        for x in d.glob('*.webp'):
            if x.name not in keep:
                x.unlink()
    doc = {
        'note': 'Generated by tools/apollo_photos.py from the Apollo Lunar Surface Journal image library '
                '(apollojournals.org/alsj/a17/images17.html). Photographs: NASA (public domain); scans '
                'processed by Kipp Teague and the ALSJ; captions written for this game from the journal\'s notes.',
        'source': 'Apollo 17 Hasselblad photographs',
        'tabs': [{'key': k, 'label': l} for k, l in TABS],
        'stops': out,
    }
    (MISSION / 'data/photos.json').write_text(json.dumps(doc, ensure_ascii=False, separators=(',', ':')))
    write_manifest(frames, pans)
    n = sum(len(v) for v in out.values())
    print(f'build: {n} photos, {total / 1e6:.1f} MB')
    for stop, v in out.items():
        print(f'  {stop:12} {len(v):3}  ' + ' '.join(f"{k}:{sum(1 for x in v if x['tab'] == k)}" for k, _ in TABS))


def write_manifest(frames: list[dict], pans: list[dict]) -> None:
    by_id = {f['id']: f for f in frames}
    full = []
    for p in pans:
        full.append({**p, 'frame_detail': [
            {'id': i, 'hr': str((HR_DIR / by_id[i]['hr']).relative_to(ROOT)) if by_id[i]['hr'] else None,
             'have_hr': bool(by_id[i]['hr']) and (HR_DIR / by_id[i]['hr']).exists(),
             'reject': by_id[i]['reject'], 'get': by_id[i]['get'], 'journal_caption': by_id[i]['caption']}
            for i in p['frames']]})
    (ROOT / 'work/apollo17/pano_frames.json').write_text(json.dumps({
        'note': 'Station panoramas of Apollo 17 (assembled-pan list of the ALSJ image library), '
                'with the local paths of their highest-resolution scans (ALSJ "HR", ~2340 px). Written by tools/apollo_photos.py.',
        'pans': full}, indent=1, ensure_ascii=False))
    ess = [{k: p[k] for k in ('stop', 'title', 'photographer', 'get', 'journal', 'magazine', 'lens_mm', 'film', 'cabin_window', 'ranges')}
           | ({'detail_of': p['detail_of']} if p.get('detail_of') else {})
           | {'first': p['frames'][0], 'last': p['frames'][-1], 'count': len(p['frames']),
              'rejected': [i for i in p['frames'] if by_id[i]['reject']]}
           for p in pans]
    (ROOT / 'tools/apollo17_pano_frames.json').write_text(json.dumps({
        'note': 'Essentials of work/apollo17/pano_frames.json (written by tools/apollo_photos.py): each Apollo 17 '
                'station panorama: its frames on one magazine (first..last; `ranges` are the library\'s own sequences, two for some entries). HR scans: '
                'https://apollojournals.org/alsj/a17/<frame id>HR.jpg.',
        'pans': ess}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'all'
    if cmd == 'catalog':
        catalog()
    elif cmd == 'timeline':
        frames, pans, sel = load()
        chosen = {f['id'] for v in sel.values() for f in v}
        for f in sorted(frames, key=lambda f: (frame_time(f) or 0, f['mag'], f['frame'])):
            print(f"{f['id']:16} {f['get'] or '~':10} {str(f['stop']):11} {'X' if f['reject'] else ' '}"
                  f"{'*' if f['id'] in chosen else ' '} {(f['photographer'] or '-')[:8]:8} {f['caption'][:110]}")
    elif cmd == 'plan':
        frames, pans, sel = load()
        for p in pans:
            print(f"{p['stop']:11} {p['get']} {len(p['frames']):3} {p['frames'][0]}..{p['frames'][-1]} "
                  f"{'(detail) ' if p.get('detail_of') else ''}{p['title'][:60]}")
        labels = {}
        wps = json.loads((MISSION / 'data/waypoints.json').read_text())['features']
        labels = {w['properties']['RMC']: w['properties']['label'] for w in wps}
        for stop, fs in sel.items():
            print(f'{stop:12} {len(fs):3}')
            for f in fs:
                print(f"     {f['id']} [{f['tab']}] {make_caption(f, labels[stop], None)}")
    elif cmd == 'fetch':
        stage_fetch()
    elif cmd == 'build':
        stage_build()
    elif cmd == 'all':
        catalog()
        stage_fetch()
        stage_build()
    else:
        sys.exit(f'unknown stage {cmd}')
