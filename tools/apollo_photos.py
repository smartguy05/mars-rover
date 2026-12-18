#!/usr/bin/env python3
"""An Apollo mission's stop photographs from the Apollo Lunar Surface Journal's image library.

Usage: python3 -I tools/apollo_photos.py [<mission>] [catalog|fetch|build|all|plan|timeline]
(no mission: apollo17). The mission's tables are tools/missions/<mission>_photos.py.

Builds public/missions/<mission>/data/photos.json (read by src/waypoints/staticPhotos.ts)
and self-hosted downsized copies under public/missions/<mission>/photos/, plus a manifest
of every station panorama's frames (work/<mission>/pano_frames.json, essentials copied to
tools/<mission>_pano_frames.json) for the panorama stitcher.

Source: the library page ("Mission Images by Magazine Number", e.g.
https://apollojournals.org/alsj/a17/images17.html), fetched once into work/alsj/lib/.
Every frame entry there reads

    AS17-137-20990 (OF300) ( <a name="20990"> <a href="…jpg">…</a> or <a href="…HR.jpg">…</a> )
    <blockquote><a href="a17.sta4.html#1453220">145:32:20</a> caption…</blockquote>

(Apollo 15's writes the anchor and the first link as one tag) so each frame has a
magazine, a frame number, a low- and a high-resolution scan, a caption and usually a
link into the journal at the ground elapsed time (GET) it was taken. Frames on one
magazine were exposed in order: times that run backwards are library typos (the longest
non-decreasing run is kept), and an untimed frame takes its timed neighbours' stop when
both are at the same one.

The mission module gives (see tools/missions/apollo17_photos.py for every name):
  NUMBER, LIBRARY, BASE, LAUNCH_UTC, SOURCE, FRAME_NUMBERS   the library and the clock
  SURFACE_MAGS, TELEPHOTO_MAGS, TELEPHOTO_FRAMES, COLOUR_MAGS, EXCLUDE_FRAMES
                      magazines used on the surface, the 500 mm lens (whole magazines or
                      frame ranges), colour film, frame ranges shot in orbit
  STOP_WINDOWS        per stop, GET windows read off the journal pages (with sources in
                      the comments), optionally limited to some magazines (those win)
  CAPTION_STATION     a caption whose opening names one station overrides the windows
  FRAME_STOP          frames placed by hand (wins over everything)
  REJECT, REJECT_FRAMES, DRIVING, DRIVING_KEEP
                      frames left out: blank, sun-struck, blurred …; shot from the
                      moving rover (except DRIVING_KEEP)
  CREW, PAN_WHO, PAN_WHO_BY_FIRST, PAN_SKIP, PAN_SKIP_FIRST, PAN_STOP, PAN_TITLE_FROM_LINK
                      the assembled-panorama list: photographer, which are station pans
  SHOT_BY             caption patterns naming the photographer
  FRAME_PHOTOGRAPHER  optional: frame id -> crew key, hand-checked, counted as a caption's
  SAMPLE_WORDS, CREW_WORDS, SCORE_WORDS, SCORE_SAMPLE, SAMPLE_RE, sample_number()
                      tabs, selection score, sample numbers
  THINGS, PLACES, CASE_SENSITIVE, KINDS_EXTRA, CAPTIONS
                      our own short captions: what is in view, where, the kind of shot;
                      hand-written ones for frames that need them
  BUDGET              photos per stop

Pan sequences: the library's "Assembled panoramas" section lists every station pan with
its frame range ("AS17-142-21836 to 21858"); the frame captions mark pan frames too
("pan" in the caption). Both are recorded per stop in the manifest.

Stages, each cached:
  catalog   parse the library → work/<mission>/photos/catalog.json
  fetch     download HR scans (selected + all pan frames) → work/alsj/hr/
  build     WebPs + data/photos.json + pano manifest
  all       the three in order
  plan, timeline   print the selection, and every frame's stop assignment
Downloads: one at a time, a pause between requests, back off on 429/5xx; generic
User-Agent. Downloaded HTML and JPEGs are untrusted data and only parsed/decoded.
"""
from __future__ import annotations

import html
import importlib.util
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HR_DIR = ROOT / 'work/alsj/hr'      # every mission's HR scans (frame ids are unique)
UA = 'Mozilla/5.0 (compatible; generic-client)'
PAUSE_S = 1.0
STAGES = ('catalog', 'fetch', 'build', 'all', 'plan', 'timeline')

# Set by configure(<mission>) from tools/missions/<mission>_photos.py.
M = None
MISSION_ID = ''
MISSION = WORK = LIB = OUT_DIR = Path()
BASE = ''
SURFACE_MAGS = TELEPHOTO_MAGS = COLOUR_MAGS = None
STOP_WINDOWS = CAPTION_STATION = REJECT = DRIVING = CREW = SHOT_BY = None
SAMPLE_WORDS = CREW_WORDS = THINGS = PLACES = CASE_SENSITIVE = CAPTIONS = BUDGET = None
LAUNCH_UTC = None


def configure(mission: str) -> None:
    global M, MISSION_ID, MISSION, WORK, LIB, OUT_DIR, BASE, SURFACE_MAGS, TELEPHOTO_MAGS, COLOUR_MAGS
    global STOP_WINDOWS, CAPTION_STATION, REJECT, DRIVING, CREW, SHOT_BY, SAMPLE_WORDS, CREW_WORDS
    global THINGS, PLACES, CASE_SENSITIVE, CAPTIONS, BUDGET, LAUNCH_UTC
    path = ROOT / 'tools' / 'missions' / f'{mission}_photos.py'
    if not path.exists():
        sys.exit(f'no photo tables for {mission}: {path}')
    spec = importlib.util.spec_from_file_location(f'{mission}_photos', path)
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    MISSION_ID = mission
    MISSION = ROOT / 'public/missions' / mission
    WORK = ROOT / 'work' / mission / 'photos'
    LIB = ROOT / 'work/alsj/lib' / M.LIBRARY
    OUT_DIR = MISSION / 'photos'
    BASE = M.BASE
    SURFACE_MAGS, TELEPHOTO_MAGS, COLOUR_MAGS = M.SURFACE_MAGS, M.TELEPHOTO_MAGS, M.COLOUR_MAGS
    STOP_WINDOWS, CAPTION_STATION, REJECT, DRIVING = M.STOP_WINDOWS, M.CAPTION_STATION, M.REJECT, M.DRIVING
    CREW, SHOT_BY, SAMPLE_WORDS, CREW_WORDS = M.CREW, M.SHOT_BY, M.SAMPLE_WORDS, M.CREW_WORDS
    THINGS, PLACES, CASE_SENSITIVE = M.THINGS, M.PLACES, M.CASE_SENSITIVE
    CAPTIONS, BUDGET, LAUNCH_UTC = M.CAPTIONS, M.BUDGET, M.LAUNCH_UTC


def get_s(s: str) -> int:
    h, m, sec = (int(x) for x in s.split(':'))
    return h * 3600 + m * 60 + sec


def is_tele(f: dict) -> bool:
    """Shot with the 500 mm lens: a telephoto magazine, or a range of another one."""
    return f['mag'] in TELEPHOTO_MAGS or any(m == f['mag'] and a <= f['frame'] <= b for m, a, b in M.TELEPHOTO_FRAMES)


# A caption naming a station only as a direction or a cross-reference.
NOT_AT = re.compile(r'\b(to|toward|towards|from|of|beyond|over|above|near|approach(ing)?|between) (the )?Station', re.I)


def strip(s: str) -> str:
    s = re.sub(r'<[^>]+>', ' ', s)
    s = html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip()


# ------------------------------------------------------------------ catalog

def frame_rx() -> re.Pattern:
    # AS17-137-20990 (OF300) ( <a name="20990"> <a href="…jpg">…</a> or <a href="…HR.jpg">…</a> ) <blockquote>…</blockquote>
    return re.compile(
        # Apollo 15's library also writes the anchor and the first link as one tag,
        # <a name = "11236" href="…jpg" …>183k</a>.
        rf'AS{M.NUMBER}-(\d{{2,3}})-(\d{{5}})\s*(\(OF300\))?\s*\(\s*(<a\s+name\s*=\s*"[^"]*"[^>]*>)\s*(?:</a>)?(.*?)\)\s*<blockquote>(.*?)</blockquote>',
        re.S)


def page_rx() -> str:
    """A link into the journal at a GET: <a href="a17.sta4.html#1453220">145:32:20</a>."""
    return rf'href="(a{M.NUMBER}\.[a-z0-9]+\.html)#(\d{{7}})"[^>]*>\s*(\d{{3}}:\d\d:\d\d)\s*</a>'


def catalog() -> list[dict]:
    t = LIB.read_text(encoding='latin-1')
    frames: list[dict] = []
    # Italic notes between entries ("Gene borrows the camera…") give context.
    for m in frame_rx().finditer(t):
        mag, num = int(m.group(1)), int(m.group(2))
        if mag not in SURFACE_MAGS or any(x == mag and a <= num <= b for x, a, b in M.EXCLUDE_FRAMES):
            continue
        links = re.findall(r'href="([^"]+\.jpg)"', m.group(4) + m.group(5), re.I)
        lo = next((l for l in links if not re.search(r'HR\.jpg$', l, re.I)), None)
        hr = next((l for l in links if re.search(r'HR\.jpg$', l, re.I)), None)
        body = m.group(6)
        tm = re.search(page_rx(), body)
        tm2 = None if tm else re.match(r'\s*(\d{3}:\d\d:\d\d)\b', strip(body))
        get = tm.group(3) if tm else (tm2.group(1) if tm2 else None)
        page = tm.group(1) if tm else None
        cap = strip(body)
        if get and cap.startswith(get):
            cap = cap[len(get):].strip()
        frames.append({
            'id': f'AS{M.NUMBER}-{mag}-{num}', 'mag': mag, 'frame': num, 'of300': bool(m.group(3)),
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
    # Optional per-frame GET overrides for library typos (FRAME_GET in the mission's
    # tables: frame id -> 'HHH:MM:SS', or None for a time that is only wrong).
    for f in out:
        if f['id'] in getattr(M, 'FRAME_GET', {}):
            f['get'] = M.FRAME_GET[f['id']]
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
            f['prev_id'] = mf[prev]['id'] if prev is not None else None
            f['next_id'] = mf[nxt]['id'] if nxt is not None else None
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
    if end < 0:
        end = t.find('name="Crew"', start)  # Apollo 16's library writes it in lower case
    sec = t[start:end] if start >= 0 else ''
    pans = []
    # Split into entries at each "image" link to an assembled pan.
    n = M.NUMBER
    entries = re.split(rf'(?=<a [^>]*href="a{n}\.[a-z0-9]+\.html#\d{{7}}"[^>]*>\d{{3}}:\d\d:\d\d</a>)', sec)
    # A journal link inside an entry's notes is not a new entry: join it back on.
    merged: list[str] = []
    for e in entries:
        if merged and merged[-1].count('<blockquote') > merged[-1].count('</blockquote'):
            merged[-1] += e
        else:
            merged.append(e)
    for e in merged:
        tm = re.match(rf'<a [^>]*href="(a{n}\.[a-z0-9]+\.html)#(\d{{7}})"[^>]*>(\d{{3}}:\d\d:\d\d)</a>\s*([^(<]*)', e)
        if not tm:
            continue
        title = strip(tm.group(4))
        if not title and M.PAN_TITLE_FROM_LINK:
            # Apollo 15 also writes the title as the link to the assembly, or after a <br>.
            head = e[tm.end(4):].split('<blockquote', 1)[0]
            title = strip(re.sub(r'\([^()]*\)', ' ', head))
        text = strip(e)
        ranges = []
        # "AS17-142-21836 to 21858" (with the numbers inside links), possibly several.
        for r in re.finditer(rf'AS{n}-(\d{{2,3}})-\s*(\d{{5}})\s*(?:to|-|through|and)\s*(?:AS{n}-\d{{2,3}}-)?\s*(\d{{5}})', text):
            ranges.append([int(r.group(1)), int(r.group(2)), int(r.group(3))])
        # Only frame numbers ("The photos taken out Jim's window are 11394 to 11397"):
        # magazine 0, stop_pans() takes it from the frames.
        if not ranges:
            for r in re.finditer(r'\bframes (?:are|in [\w ]+ are) (\d{5})\s*(?:to|and)\s*(\d{5})\b|\bare (\d{5}) to (\d{5})\b', text):
                a, b = (r.group(1), r.group(2)) if r.group(1) else (r.group(3), r.group(4))
                if M.FRAME_NUMBERS[0] <= int(a) <= M.FRAME_NUMBERS[1]:
                    ranges.append([0, int(a), int(b)])
        # Further ranges on the same magazine: "… are 21961 to 21982".
        if ranges:
            mag = ranges[0][0]
            for r in re.finditer(r'(?<![-\d])(\d{5})\s*to\s*(\d{5})', text):
                rr = [mag, int(r.group(1)), int(r.group(2))]
                if rr not in ranges and M.FRAME_NUMBERS[0] <= rr[1] <= M.FRAME_NUMBERS[1]:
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


def frame_time_loose(f: dict) -> int | None:
    """The frame's GET, or for an untimed frame its earlier timed neighbour's (any stop)."""
    return f['get_s'] if f['get_s'] is not None else f.get('get_prev') or f.get('get_next')


def frame_time(f: dict) -> int | None:
    """The frame's GET; for an untimed frame the GET of its earlier timed neighbour on the
    magazine, else the later one, but only a neighbour at the frame's own stop (the
    neighbour's time says nothing about this frame otherwise); else none."""
    if f['get_s'] is not None:
        return f['get_s']
    return f.get('time_s')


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
            t = frame_time_loose(f)
            # Frames shot from the moving rover are left out (taken between stops),
            # except the mission's DRIVING_KEEP cases.
            keep = next((st for rx, a, b, st in M.DRIVING_KEEP
                         if rx.search(cap) and t is not None and get_s(a) <= t <= get_s(b)), None)
            if keep:
                s = keep
            elif s not in {st for _rx, _a, _b, st in M.DRIVING_KEEP}:
                s = None
        # Frames checked one by one against the library's notes.
        s = M.FRAME_STOP.get(f['id'], s)
        f['stop'] = s
        f['reject'] = bool(REJECT.search(cap)) or not f['hr'] or f['id'] in M.REJECT_FRAMES


def set_times(frames: list[dict]) -> None:
    """An untimed frame takes a timed neighbour's GET only if that neighbour is at the same stop
    (stops final: after an assembled pan has placed its frames)."""
    by_id = {f['id']: f for f in frames}
    for f in frames:
        f['time_s'] = None
        if f['get_s'] is not None or f['stop'] is None:
            continue
        for k, g in (('prev_id', 'get_prev'), ('next_id', 'get_next')):
            n = by_id.get(f.get(k) or '')
            if n is not None and n['stop'] == f['stop'] and f.get(g) is not None:
                f['time_s'] = f[g]
                break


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
        stop = M.PAN_STOP.get(by_num[nums[0]]['id']) or stop_at(get_s(p['get']), mag, ws)
        title = p['title'] or 'Panorama'
        first = by_num[nums[0]]['id']
        if M.PAN_SKIP.search(title) or first in M.PAN_SKIP_FIRST:
            stop = None
        if stop is None:
            continue
        who = M.PAN_WHO.search(title)
        pans.append({
            'stop': stop, 'title': title, 'get': p['get'], 'journal': p['page'],
            'magazine': mag, 'frames': [by_num[n]['id'] for n in nums],
            'photographer': M.PAN_WHO_BY_FIRST.get(first) or (CREW[who.group(1)] if who else None),
            'lens_mm': 500 if is_tele(by_num[nums[0]]) or '500' in title else 60,
            'film': 'colour' if mag in COLOUR_MAGS else 'bw',
            'cabin_window': bool(re.search(r'window', title, re.I)),
            # the library's own ranges (an entry can list two sequences, e.g. one per LM window)
            'ranges': [[mag, min(a, b), max(a, b)] for _m, a, b in p['ranges']],
        })
    # The library lists some assemblies twice: keep the first.
    seen: set = set()
    pans = [p for p in pans if not ((p['title'], tuple(p['frames'])) in seen or seen.add((p['title'], tuple(p['frames']))))]
    # A range inside a larger one of the same stop is a detail assembly of it.
    for p in pans:
        for q in pans:
            if q is not p and q['stop'] == p['stop'] and set(p['frames']) < set(q['frames']):
                p['detail_of'] = q['title']
                break
    return pans


def photographers(frames: list[dict], pans: list[dict]) -> None:
    for f in frames:
        f['photographer'], f['photographer_basis'] = None, None
        hits = {m.group(1) for rx in SHOT_BY for m in rx.finditer(f['caption'])}
        if len(hits) == 1:
            f['photographer'], f['photographer_basis'] = CREW[hits.pop()], 'caption'
        # hand-checked attributions (optional FRAME_PHOTOGRAPHER table), as good as a caption's
        who = getattr(M, 'FRAME_PHOTOGRAPHER', {}).get(f['id'])
        if who:
            f['photographer'], f['photographer_basis'] = CREW[who], 'caption'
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


def classify(f: dict, in_pan: bool) -> str:
    if is_tele(f):
        return 'tele'
    if in_pan or re.search(r'\bpan\b', f['caption'], re.I):
        return 'pan'
    if SAMPLE_WORDS.search(f['caption']):
        return 'samples'
    if CREW_WORDS.search(f['caption']):
        return 'crew'
    return 'views'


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
    # Optional: the mission's own caption rule (Apollo 16's sample-site captions); None
    # leaves the frame to the generator below.
    hook = getattr(M, 'caption', None)
    text = hook(f, pan, BY_NUM) if hook else None
    if text:
        return text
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
            # lower-case the first word unless it is a crew member's name
            low = base if base.split()[0].strip(',') in {n.split()[-1] for n in CREW.values()} else base[0].lower() + base[1:]
            base = f'{prefix}: {low}' if not re.match(r'(View|Close-up|Cross|Down|Up|Locator|Sample)', base) else f'{prefix} — {base}'
        return base
    places = found(PLACES, cap)
    if pan:
        i = pan['frames'].index(f['id']) + 1
        text = f"{pan['title']}, frame {i} of {len(pan['frames'])}"
        return text + (f" — {join(places[:3])}" if places else '')
    kind = next((k for rx, k in M.KINDS_EXTRA + KINDS if re.search(rx, cap, re.I)), None)
    if is_tele(f):
        kind = '500 mm telephoto view'
    things = found(THINGS, cap)
    if 'FRAGMENTS' in things:
        nums = sorted({n for pair in re.findall(r'\b[Ff]ragments? (\d)(?:,? (?:and )?(\d))?', cap) for n in pair if n})
        things[things.index('FRAGMENTS')] = ('fragments ' + join(nums)) if len(nums) > 1 else f'fragment {nums[0]}'
        things = [t for t in things if t not in ('boulder', 'boulders')] if 'the Station 6 boulder' in things else things
    if 'the Station 6 boulder' in things:
        things = [t for t in things if t not in ('boulder', 'boulders')]
    if kind in ('From the LM window', 'From the LM’s top hatch'):
        things = [t for t in things if t != 'the LM']
    samples = sorted({M.sample_number(n) for n in M.SAMPLE_RE.findall(cap)})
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


# ------------------------------------------------------------------ selection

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
    set_times(frames)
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
            return (len(c) + 60 * bool(M.SCORE_WORDS.search(c))
                    + 40 * bool(M.SCORE_SAMPLE.search(c)) - 80 * bool(re.search(r'\b(similar to|blurred|glare|dark)\b', c, re.I)))
        other_pick = sorted(other, key=score, reverse=True)[:rest]
        picked = {f['id']: f for f in other_pick + tele_pick + pan_pick[: max(budget // 3, budget - len(other_pick) - len(tele_pick))]}
        # The famous frames with hand-written captions are always shown.
        picked |= {f['id']: f for f in cand if f['id'] in CAPTIONS}
        sel = sorted(picked.values(), key=lambda f: (frame_time(f) or frame_time_loose(f) or 0, f['mag'], f['frame']))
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
        # A selected frame whose WebP pair is already published needs no scan.
        want += [f['id'] for f in fs
                 if not ((OUT_DIR / f"{f['id']}.webp").exists() and (OUT_DIR / 'thumb' / f"{f['id']}.webp").exists())]
    if '--pans' in sys.argv:
        # Every station-pan frame's scan: only panorama stitching needs them.
        for p in pans:
            want += p['frames']
    want = list(dict.fromkeys(i for i in want if by_id[i]['hr']))
    todo = [i for i in want if not (HR_DIR / by_id[i]['hr']).exists()]
    print(f'fetch: {len(want)} HR scans wanted, {len(todo)} to download')
    for k, i in enumerate(todo):
        if fetch(BASE + by_id[i]['hr'], HR_DIR / by_id[i]['hr']) and k % 25 == 0:
            print(f'  {k + 1}/{len(todo)} {i}', flush=True)


# ------------------------------------------------------------------ build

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
            big, small = OUT_DIR / f"{f['id']}.webp", OUT_DIR / 'thumb' / f"{f['id']}.webp"
            # The published WebP pair stands in for a missing scan.
            if not src.exists() and not (big.exists() and small.exists()):
                print(f'  missing {src.name}; skipped')
                continue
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
                'instrument': f"Hasselblad {'500' if is_tele(f) else '60'} mm",
                'tab': f['tab'],
                'dateTakenUtc': utc_of(t),
                'get': f['get'] or (fmt_get(t) if t is not None else ''),
                'getApprox': f['get'] is None and t is not None,
                'small': f"../photos/thumb/{f['id']}.webp",  # relative to data/photos.json
                'medium': f"../photos/{f['id']}.webp",
                'large': f"../photos/{f['id']}.webp",
                'fullRes': '',
                'link': f"{BASE}{M.LIBRARY}#{f['frame']}",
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
                f'(apollojournals.org/alsj/a{M.NUMBER}/{M.LIBRARY}). Photographs: NASA (public domain); scans '
                'processed by Kipp Teague and the ALSJ; captions written for this game from the journal\'s notes.',
        'source': M.SOURCE,
        'tabs': [{'key': k, 'label': l} for k, l in TABS],
        'stops': out,
    }
    # Optional (EMPTY_NOTES in the mission's tables): why a stop has no photos.
    notes = {s: n for s, n in getattr(M, 'EMPTY_NOTES', {}).items() if not out.get(s)}
    if notes:
        doc['emptyNotes'] = notes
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
    (ROOT / 'work' / MISSION_ID / 'pano_frames.json').write_text(json.dumps({
        'note': f'Station panoramas of Apollo {M.NUMBER} (assembled-pan list of the ALSJ image library), '
                'with the local paths of their highest-resolution scans (ALSJ "HR", ~2340 px). Written by tools/apollo_photos.py.',
        'pans': full}, indent=1, ensure_ascii=False))
    ess = [{k: p[k] for k in ('stop', 'title', 'photographer', 'get', 'journal', 'magazine', 'lens_mm', 'film', 'cabin_window', 'ranges')}
           | ({'detail_of': p['detail_of']} if p.get('detail_of') else {})
           | {'first': p['frames'][0], 'last': p['frames'][-1], 'count': len(p['frames']),
              'rejected': [i for i in p['frames'] if by_id[i]['reject']]}
           for p in pans]
    (ROOT / 'tools' / f'{MISSION_ID}_pano_frames.json').write_text(json.dumps({
        'note': f'Essentials of work/{MISSION_ID}/pano_frames.json (written by tools/apollo_photos.py): each Apollo {M.NUMBER} '
                'station panorama: its frames on one magazine (first..last; `ranges` are the library\'s own sequences, two for some entries). HR scans: '
                f'{BASE}<frame id>HR.jpg.',
        'pans': ess}, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    args = sys.argv[1:]
    # `apollo_photos.py <stage>` (no mission) is Apollo 17, as before missions had tables.
    mission = args.pop(0) if args and args[0] not in STAGES else 'apollo17'
    configure(mission)
    cmd = args[0] if args else 'all'
    if cmd == 'catalog':
        catalog()
    elif cmd == 'timeline':
        frames, pans, sel = load()
        chosen = {f['id'] for v in sel.values() for f in v}
        for f in sorted(frames, key=lambda f: (frame_time(f) or frame_time_loose(f) or 0, f['mag'], f['frame'])):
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
