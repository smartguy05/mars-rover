"""Apollo 16 stop photographs: the tables for tools/apollo_photos.py.

Usage: python3 -I tools/apollo_photos.py apollo16 [catalog|fetch|build|all|plan|timeline]

Source: https://apollojournals.org/alsj/a16/images16.html ("Mission Photos by Magazine
Number"), whose per-magazine notes say how each was used: 105 (B&W, 500 mm, Charlie,
EVA-3), 106 (B&W, Charlie, EVA-3 at Stations 11 and 13), 107 (colour: Charlie at the LM
early in EVA-2, then John at Stations 4 to 9), 108 (B&W, Charlie, EVA-2 from the end of
Station 5 to Station 9), 109 (B&W, Charlie, EVA-1 from the drive to Station 1 to the
end), 110 (B&W: John before the EVA-2 drive, then Charlie to Stations 4 and 5), 111
(B&W, Charlie, EVA-3 drive to Station 11 and the station), 112 (B&W, 500 mm, Charlie,
EVA-1 and 2), 113 (colour: 17 frames in lunar orbit, then the post-landing window pans,
Charlie at the LM in EVA-1, the ALSEP), 114 (colour: EVA-1 and 2), 115 (colour, Charlie,
EVA-2), 116 (colour, John's camera, EVA-3; smudges on every frame), 117 (colour,
Charlie, EVA-3). Every name below is read by the tool; see its docstring for what each
one does.
"""
import re

NUMBER = 16
LIBRARY = 'images16.html'           # in work/alsj/lib/, fetched once from BASE
BASE = 'https://apollojournals.org/alsj/a16/'
LAUNCH_UTC = (1972, 4, 16, 17, 54, 0)  # lift-off, GET 000:00:00
SOURCE = 'Apollo 16 Hasselblad photographs'
FRAME_NUMBERS = (17053, 18856)      # surface frames, for the pans' extra ranges

SURFACE_MAGS = tuple(range(105, 118))
TELEPHOTO_MAGS = {105, 112}
TELEPHOTO_FRAMES: list[tuple[int, int, int]] = []  # (magazine, first, last) shot with the 500 mm on another magazine
COLOUR_MAGS = {107, 113, 114, 115, 116, 117}
EXCLUDE_FRAMES: list[tuple[int, int, int]] = [(113, 18279, 18295)]  # (magazine, first, last) shot in lunar orbit


def get_s(s: str) -> int:
    h, m, sec = (int(x) for x in s.split(':'))
    return h * 3600 + m * 60 + sec


# Stop windows in GET (h:mm:ss, inclusive), optionally limited to some magazines.
# Read from the journal pages (apollojournals.org/alsj/a16/, cached in work/alsj16/;
# anchors are GET): a window runs from when the rover stops to when it moves again.
#   LM:      the post-landing window pans [postland 106:15, window]; EVA-1 from egress
#            [eva1prelim 119:00] to Charlie's walk out with the ALSEP barbell (120:34)
#            and John's drive after him, 120:46:29 [alsepoff]; back at the LM "we're
#            parked on a heading of north" 125:09:43 [trvlm1] and the closeout
#            [clsout1]; EVA-2 start [eva2prelim 142:44] to the drive at 143:31:21
#            [trvsta4]; the closeout after Station 10, 149:22:44 [clsout2]; EVA-3 start
#            [eva3prelim 165:33] to the drive at 166:09:08 [trvsta11]; the return from
#            Station 10 prime, 169:51:10 [clsout3], to John's drive to the VIP site
#            170:23:49 [vip], and after "Let me get the fender" 170:52 [vip].
#   ALSEP:   from Charlie's arrival with the barbell (~120:42, "the best place here for
#            the ALSEP" 120:42:08) through the heat flow, deep core, thumper and the
#            geology preparations at the rover parked there [alsepoff, heatflow,
#            deepcore, thumper, geoprep1] to the drive to Station 1, 122:56:45
#            [trvsta1].
#   1:       sta1, 123:24:08 (arrival on Plum's rim; the Halfway stop 123:11-123:17
#            before it is no game stop) to "Leaps. Single bound." 124:11:42 and the
#            drive at 124:14:10 [trvsta2].
#   2:       sta2 124:21:52 to the drive at 124:48:20 [trvlm1].
#   Grand Prix: "We need to stop out here for the Grand Prix" 124:52:30 to "call that a
#            complete Grand Prix" 124:58:54 and the drive on, ~124:59:30 [trvlm1].
#   4:       sta4 144:09:46 (the page's first anchor, 1141213, is a typo) to the drive
#            back down the tracks, 145:07:35 [sta5].
#   5:       "It's Stop 5" 145:09:13 to Charlie back in his seat 145:56:42 and the first
#            traverse frame on magazine 108 at 145:58:40 [sta5].
#   6:       "you park a 180 here" 146:05:54 to the drive at 146:29:22 [trv6to8].
#   8:       sta8 146:43:23 to the drive at 147:48:15 [trvsta9].
#   9:       sta9 147:55:39 to "we're going to have to move out" 148:27:28 and the drive
#            at 148:29:45 [trvlm2].
#   10:      "that's a good place to park" 148:53:33 [trvlm2] to the closeout at 149:22:44
#            [sta10, clsout2].
#   11:      sta11 166:47:14 to "Let's go back to the Rover ... head out for the big
#            rock" 167:35:46 [house_rock].
#   House Rock: house_rock 167:35:46 to the drive at 168:08:21 [trvsta13].
#   13:      sta13 168:17:39 to the drive at 168:46:30 [trvlm3].
#   10':     sta10prime 169:17:17 to 169:51:07.
#   VIP:     John's drive out 170:23:49 to his walk back, ~170:52 [vip].
STOP_WINDOWS: dict[str, list[tuple[str, str, frozenset | None]]] = {
    'eva1_lm': [('104:00:00', '113:00:00', None), ('118:50:00', '120:41:59', None),
                ('125:09:30', '127:00:00', None), ('142:30:00', '143:31:20', None),
                ('149:22:40', '151:00:00', None), ('165:20:00', '166:09:08', None),
                ('169:51:08', '170:23:48', None), ('170:52:01', '172:00:00', None)],
    'eva1_alsep': [('120:42:00', '122:56:45', None)],
    'eva1_stn1': [('123:24:00', '124:14:10', None)],
    'eva1_stn2': [('124:21:45', '124:48:20', None)],
    'eva1_grandprix': [('124:52:30', '124:59:30', None)],
    'eva2_stn4': [('144:09:40', '145:07:35', None)],
    'eva2_stn5': [('145:09:10', '145:58:30', None)],
    'eva2_stn6': [('146:05:50', '146:29:22', None)],
    'eva2_stn8': [('146:43:20', '147:48:15', None)],
    'eva2_stn9': [('147:55:30', '148:29:45', None)],
    'eva2_stn10': [('148:53:30', '149:22:39', None)],
    'eva3_stn11': [('166:47:10', '167:35:45', None)],
    'eva3_houserock': [('167:35:46', '168:08:21', None)],
    'eva3_stn13': [('168:17:35', '168:46:30', None)],
    'eva3_stn10p': [('169:17:15', '169:51:07', None)],
    'eva3_vip': [('170:23:49', '170:52:00', None)],
}

# Captions that name one stop override the windows (some frames are untimed and the
# windows are coarse at their edges). House Rock is not here: it is seen and named from
# all over Station 11.
CAPTION_STATION = [
    (re.compile(r"\bStation 10[- ]?(prime\b|')", re.I), 'eva3_stn10p'),
    (re.compile(r"\bStation 10(?=[.,;:)]| [a-oq-zA-OQ-Z])"), 'eva2_stn10'),
    (re.compile(r'\bStation 11\b'), 'eva3_stn11'),
    (re.compile(r'\bStation 13\b'), 'eva3_stn13'),
    # a following character is required: the tool reads only the caption's first 60
    # characters, which can end in the middle of "Station 11"
    (re.compile(r'\bStation 1(?=[^\d])'), 'eva1_stn1'),
    (re.compile(r'\bStation 2\b'), 'eva1_stn2'),
    (re.compile(r'\bStation 4\b'), 'eva2_stn4'),
    (re.compile(r'\bStation 5\b'), 'eva2_stn5'),
    (re.compile(r'\bStation 6\b'), 'eva2_stn6'),
    (re.compile(r'\bStation 8\b'), 'eva2_stn8'),
    (re.compile(r'\bStation 9\b'), 'eva2_stn9'),
    (re.compile(r'\b(at the|from the) VIP site\b'), 'eva3_vip'),
]
# Frames left out: blank, fogged, sun- or light-struck, badly blurred or exposed,
# accidental shots of the rover's floor and seats.
REJECT = re.compile(r'^\W*(blank|fogged|out[- ]of[- ]focus)\b|\b(sunstruck|sun-struck|lightstruck|light-struck|badly blurred|'
                    r'completely black|overexposed|over-exposed|underexposed|partial frame|test frame|advance the film|footpan|LRV (floor|seats?)\b|'
                    r'from orbit|lunar orbit|CSM)', re.I)
REJECT_FRAMES: set[str] = {
    'AS16-110-18030',   # "Sun struck across the center"
    'AS16-110-18031',   # blurred, shot while advancing the film
    'AS16-117-18853',   # blurred
    'AS16-117-18724', 'AS16-116-18722',  # washed out by sun glare
    'AS16-112-18193', 'AS16-112-18261',  # streaked; featureless
    'AS16-110-17964',   # glare across the frame (a Station 4 pan frame)
    'AS16-105-17153', 'AS16-105-17165', 'AS16-105-17177',  # blurred 500 mm frames of North Ray's interior
}
# Frame id -> stop (None: no stop), checked by hand against the library's notes; wins
# over the windows, the caption rule and the driving rule.
FRAME_STOP: dict[str, str | None] = {
    # untimed, at the end of a timed run at the stop (the neighbour rule needs both
    # timed neighbours at one stop): stereo companions, "after"s and locators
    'AS16-113-18343': 'eva1_lm',                                   # "Similar to 18341" (Charlie's salute)
    'AS16-109-17809': 'eva1_stn1', 'AS16-109-17810': 'eva1_stn1',  # companion to 17808; locator to the rover
    'AS16-114-18434': 'eva1_stn2',                                 # John's second LPM locator at Station 2
    'AS16-114-18438': 'eva1_lm',                                   # the far-UV camera, end of EVA 1
    'AS16-107-17442': 'eva1_lm',                                   # the cosmic ray detector on the LM's footpad
    'AS16-107-17443': 'eva2_stn4', 'AS16-107-17444': 'eva2_stn4',  # "John's first Station 4 sample"
    'AS16-107-17491': 'eva2_stn4',                                 # companion to 17490 (Station 4 rake site)
    'AS16-107-17524': 'eva2_stn6', 'AS16-107-17526': 'eva2_stn6',  # the third Station 6 sample site
    'AS16-107-17527': 'eva2_stn8', 'AS16-107-17528': 'eva2_stn8',  # "the Station 8 rake site"
    'AS16-115-18559': 'eva1_lm',                                   # John on the rover at the LM, end of EVA 2 (149:22:06)
    # the samples on the walk back from House Rock (the driving rule reads "on the way back")
    'AS16-116-18654': 'eva3_houserock', 'AS16-106-17355': 'eva3_houserock', 'AS16-106-17356': 'eva3_houserock',
    'AS16-116-18659': 'eva3_houserock', 'AS16-116-18660': 'eva3_houserock',
    'AS16-116-18671': 'eva3_stn13',                                # companion to 18670 (under Shadow Rock)
    'AS16-116-18706': 'eva3_stn10p', 'AS16-116-18707': 'eva3_stn10p',  # John's white rock at 10 prime
    'AS16-117-18831': 'eva3_stn10p', 'AS16-117-18832': 'eva3_stn10p',  # companion to 18830
    'AS16-116-18708': 'eva1_lm', 'AS16-116-18709': 'eva1_lm',      # the far-UV camera; Charlie at the rover near the LM
    'AS16-116-18723': 'eva1_lm', 'AS16-116-18724': 'eva1_lm',      # John walking back from the VIP site: Charlie at the LM
}
# Charlie's 500 mm series of Stone Mountain from the LM at the start of EVA 3 (the library
# times only its first frame; the next timed frame is at North Ray, so the neighbour rule
# leaves the rest unplaced; its assembled-pan entry is not a station pan, see PAN_SKIP).
FRAME_STOP.update({f'AS16-105-{n}': 'eva1_lm' for n in range(17054, 17117)})
DRIVING = re.compile(r'\b(LRV traverse|traverse from|traverse to|traverse photo|while driving|during the drive|drive (to|back)|'
                     r'on the way (to|back)|from the moving Rover|while (the Rover was|they were) moving|Rover pan|'
                     r'outbound drive|return drive)\b', re.I)
DRIVING_KEEP: list = []

# Assembled pans: the photographer from the title (or the library's note), titles that
# are not station pans.
CREW = {'John': 'John Young', 'Charlie': 'Charles Duke'}
PAN_WHO = re.compile(r"\b(John|Charlie)'s\b")
PAN_WHO_BY_FIRST: dict[str, str] = {
    # from the library's notes on each assembly; the Post-Landing Window pan is both men's
    # (John 18296-303, Charlie 18304-310) and stays unattributed
    'AS16-113-18313': 'Charles Duke',   # LM 4 o'clock ("Charlie Duke took this pan")
    'AS16-113-18349': 'Charles Duke',   # ALSEP ("Charlie took this pan while John was using the thumper")
    'AS16-109-17811': 'Charles Duke',   # first Station 2 ("Charlie took this pan near the rim of Spook")
    'AS16-109-17828': 'Charles Duke',   # Buster partial ("Taken by Charlie Duke")
    'AS16-114-18439': 'John Young',     # UV camera, end of EVA 1 ("John took three pictures")
    'AS16-107-17420': 'Charles Duke',   # LM pan, start of EVA 2 ("Charlie took this pan from NNE")
    'AS16-107-17470': 'John Young',     # Station 4 crater detail ("this portion of John's Station 4 pan")
    'AS16-110-17991': 'Charles Duke',   # Station 5 (magazine 110; "John is at the front of the Rover")
    'AS16-106-17386': 'Charles Duke',   # Station 13 ("Charlie's pan consists of frames 17386 to 17407")
    'AS16-106-17390': 'Charles Duke',   # its portion with John at the rover ("Charlie's Station 13 pan")
    'AS16-117-18801': 'Charles Duke',   # Station 10 prime ("Charlie's pan consists of frames 18801 to 18823")
}
# Frames whose note names the other man (his photo of the same spot, or him in view), so
# the caption rule credits the wrong one; checked against the note and the magazine.
FRAME_PHOTOGRAPHER = {
    'AS16-107-17503': 'John',      # Station 5: "Charlie is kneeling into the slope" in view
    'AS16-110-18023': 'Charlie',   # Station 5: "before" of the spot "shown in John's photo"
    'AS16-108-17631': 'Charlie',   # Station 6: John "waits for Charlie to take the locator"
}
# An entry whose title is not plain text after its time takes the text of the next link
# (the assembly's) as the title.
PAN_TITLE_FROM_LINK = True
# Also left out of the station-pan list: the 500 mm sequences, the polarimetry pans of
# North Ray's interior, anaglyph and flight-line stereo series and the Shadow Rock portrait
# (their frames are still browsed, as ordinary frames).
PAN_SKIP = re.compile(r'\b(traverse|outbound|return from|return to|rover pan|lrv pan|film strip|animation|drive|'
                      r'500[- ]?mm|polari[sz]ation|anaglyph|flightline|portrait)\b', re.I)
PAN_SKIP_FIRST: set[str] = {          # first frame ids of pans that are not station pans:
    'AS16-112-18243', 'AS16-112-18253', 'AS16-112-18260', 'AS16-112-18269',  # 500 mm series from Station 4
}
PAN_STOP: dict[str, str] = {}          # first frame id -> stop, where the pan's GET falls outside every window
SHOT_BY = [
    re.compile(r"\b(John|Charlie)'s (?:[\w-]+ ){0,4}?(pan|photo|photos|picture|pictures|frame|frames|stereo|stereopair|locator|locators|series|shot|shots|flightline|portrait of|coverage|500)\b"),
    re.compile(r'\btaken by (John|Charlie)\b'),
    re.compile(r'\b(John|Charlie) (?:then |also |probably |may have |has )?(took|takes|has taken|raised his aim|lowered his aim|turned (?:slightly )?to his|stepped|moved back|moved (?:forward|in|up)|took this|aimed|started a pan|starts a pan)\b'),
]

SAMPLE_WORDS = re.compile(r'\b(samples?|sampled|sampling|close-?up|stereo|stereopair|companion|before|after|down-sun|cross-sun|up-sun|gnomon|rake|trench|core|drive tube|scoop|tongs|fragment|vesicles?|breccia|anorthosite|chip|outcrop|contact|clod|fillet|detail|glass)\b', re.I)
CREW_WORDS = re.compile(r'\b(John|Charlie|Young|Duke|Rover|LRV|LM|Orion|flag|ALSEP|Central Station|RTG|experiment|antenna|PSE|magnetometer|LPM|mortar|thumper|geophone|far[- ]UV|UV camera|cosmic ray|SWC|LCRU|TV camera|fender|PLSS|seat|MESA|ladder|drill|footpad|hammer|penetrometer)\b')
# Selection score: a bonus for these words and for a sample number.
SCORE_WORDS = re.compile(r'\b(John|Charlie|Rover|LRV|flag|Earth|Big Muley|House Rock|Shadow Rock|Outhouse)\b')
SCORE_SAMPLE = re.compile(r'\b6\d{4}\b')
# Sample numbers in captions: Apollo 16's are 60000-69999.
SAMPLE_RE = re.compile(r'\b[Ss]amples? (6\d{4})\b')


def sample_number(n: str) -> str:
    return n


# What a frame shows, in our own words, in the order listed: things, then places.
THINGS = [
    (r'\bBig Muley\b|\b61016\b', 'Big Muley'), (r'\bOuthouse Rock\b', 'Outhouse Rock'),
    (r'\btrench\b', 'trench'),
    (r'\bboulders\b', 'boulders'), (r'\bboulder\b', 'boulder'), (r'\boutcrops?\b', 'outcrop'),
    (r'\blayer(s|ing)\b|\blineations?\b', 'layering'),
    (r'\bbreccia\b', 'breccia'), (r'\banorthosite\b', 'anorthosite'), (r'\bglass\b', 'glass'),
    (r'\bgnomon\b', 'gnomon'), (r'\brake\b', 'rake'),
    (r'\b(deep core|drill stem|core stems?|drill)\b', 'the drill and core stems'),
    (r'\b(drive tube|core tube|double core|core)\b(?! stem)', 'core tube'),
    (r'\bscoop\b', 'scoop'), (r'\btongs\b', 'tongs'), (r'\bpenetrometer\b', 'the penetrometer'),
    (r'\bLPM\b|\bportable magnetometer\b', 'the portable magnetometer'),
    (r'\bfootprints?\b', 'footprints'), (r'\b(Rover|LRV) tracks\b|\btracks\b', 'rover tracks'),
    (r'\b(Rover|LRV)\b(?! tracks)', 'the rover'), (r'\bTV camera\b', 'the TV camera'), (r'\bhigh-gain\b', 'the high-gain antenna'),
    (r'\bfender\b', 'the fender'),
    (r'\bLM\b(?! window)(?! cabin)|\blunar module\b|\bOrion\b', 'the LM'), (r'\bflag\b', 'the flag'),
    (r'\b(far[- ])?UV camera\b|\bultraviolet camera\b|\bfar[- ]UV\b', 'the far-UV camera'),
    (r'\bcosmic ray\b|\bCRD\b', 'the cosmic ray detector'), (r'\bSWC\b|\bsolar wind (collector|composition)\b', 'the solar-wind collector'),
    (r'\bCentral Station\b', 'the ALSEP central station'), (r'\bRTG\b', 'the RTG'),
    (r'\bheat ?flow\b|\bHFE\b', 'the heat-flow experiment'),
    (r'\bPSE\b|\bseismometer\b', 'the seismometer'), (r'\bLSM\b|(?<!portable )\bmagnetometer\b', 'the magnetometer'),
    (r'\bmortar\b', 'the mortar package'), (r'\bthumper\b', 'the thumper'), (r'\bgeophones?\b', 'geophones'),
    (r'\bhammer\b', 'the hammer'), (r'\bphotograph of (his|Charlie\'s) family\b|\bfamily (photo|portrait|picture)\b', 'Duke’s family photograph'),
    (r'(?<!to )(?<!on )(?<!from )\bEarth\b', 'Earth'), (r'\bplss\b', 'a backpack'),
]
PLACES = [
    (r'\bNorth Ray\b', 'North Ray crater'), (r'\bSouth Ray\b', 'South Ray crater'), (r'\bBaby Ray\b', 'Baby Ray'),
    (r'\bStone Mountain\b|\bStone Mtn\b', 'Stone Mountain'), (r'\bSmoky\b', 'Smoky Mountain'),
    (r'\bHouse Rock\b', 'House Rock'), (r'\bShadow Rock\b', 'Shadow Rock'),
    (r'\bPlum\b', 'Plum crater'), (r'\bFlag Crater\b|\bFlag crater\b', 'Flag crater'), (r'\bSpook\b', 'Spook crater'),
    (r'\bBuster\b', 'Buster crater'), (r'\bHalfway\b', 'Halfway crater'), (r'\bCincos?\b', 'the Cinco craters'),
    (r'\bPalmetto\b', 'Palmetto crater'), (r'\bWreck\b', 'Wreck crater'), (r'\bKiva\b', 'Kiva crater'),
    (r'\bGator\b', 'Gator crater'), (r'\bDescartes\b', 'the Descartes highlands'), (r'\bSurvey Ridge\b', 'Survey Ridge'),
    (r'\bCayley\b', 'the Cayley plain'),
]
KINDS_EXTRA: list[tuple[str, str]] = [  # (pattern, kind) tried before the tool's KINDS
    (r'\bout (?:his|the|John\'s|Charlie\'s) window\b|\bthrough the (?:LM )?windows?\b|\bwindow pan\b', 'From the LM window'),
    (r'\bpolari(?:metry|zing|zer)\b', 'Polarimetry view'),
]
CASE_SENSITIVE = {'the rover', 'the LM', 'the RTG', 'Earth', 'the seismometer', 'the hammer', 'Smoky Mountain',
                  'Wreck crater', 'Gator crater', 'Plum crater', 'Halfway crater', 'Kiva crater'}

# Hand-written captions for frames whose generated caption would miss the point.
CAPTIONS: dict[str, str] = {
    # the LM
    'AS16-113-18331': 'Buckled panels on the back of the LM’s ascent stage, and its blistered plume deflector',
    'AS16-113-18332': 'Buckled ascent-stage panels and the blistered plume deflector at the LM’s north-east corner',
    'AS16-113-18335': 'The cosmic ray detector on the LM beside the equipment bay; the RTG’s fuel cask beyond',
    'AS16-113-18336': 'Blistering on the LM’s plume deflector, from the south-east',
    'AS16-113-18339': 'Young jumps and salutes at the flag, the LM and the rover behind him, Stone Mountain beyond',
    'AS16-113-18340': 'Young’s second jumping salute at the flag',
    'AS16-113-18341': 'The crew trade places: Duke salutes at the flag',
    'AS16-113-18342': 'Duke’s salute at the flag, Stone Mountain beyond',
    'AS16-113-18343': 'Duke salutes at the flag',
    'AS16-114-18435': 'Cross-sun view of the far-UV camera on its tripod beside the LM',
    'AS16-114-18436': 'Cross-sun view of the far-UV camera on its tripod',
    'AS16-114-18437': 'Down-sun view of the far-UV camera from about 2.5 m',
    'AS16-114-18438': 'Down-sun view of the far-UV camera, slightly out of focus',
    'AS16-114-18440': 'The far-UV camera, Duke beyond',
    'AS16-110-17867': 'Stereo pair before sampling: a white-matrix breccia of 1.8 kg near the LM (sample 60025)',
    'AS16-110-17868': 'After sampling 60025: its imprint, and Young’s knee and boot prints where he bent to grab it',
    'AS16-115-18559': 'From the LM at the end of EVA 2: Young on the rover, about to drive back from the ALSEP site',
    'AS16-116-18709': 'Duke at the rover near the LM',
    'AS16-117-18836': 'Duke’s igneous rock (samples 60310 and 60315)',
    'AS16-117-18837': 'Stereo pair: Duke’s igneous rock (samples 60310 and 60315)',
    'AS16-117-18839': 'The photograph of his family that Duke left on the surface',
    'AS16-117-18841': 'Duke’s family photograph on the lunar surface, the best frame of his series',
    'AS16-117-18842': 'A piece of beta cloth on which Duke wrote “64-C”, his test-pilot school class',
    'AS16-117-18844': 'A medallion for the US Air Force’s 25th anniversary, left on the surface',
    'AS16-116-18723': 'Duke near the LM’s ladder, from Young’s walk back from the VIP site; the RTG fuel cask at the left',
    'AS16-116-18724': 'Duke at the LM',
    # the ALSEP
    'AS16-113-18344': 'Across the rover’s seats at the ALSEP site: the partly buried breccia beside the parking place',
    'AS16-113-18345': 'Duke starts his ALSEP photographs; Young out at the end of the geophone line with the thumper',
    'AS16-113-18348': 'The heat-flow cable, torn from the back of the central station',
    'AS16-114-18387': 'Young bags a sample from a small crater behind the rover at the ALSEP site',
    'AS16-114-18388': 'Young at the ALSEP site, using the top of Duke’s camera as a work surface',
    # Station 1
    'AS16-109-17800': 'Young at Station 1, Big Muley the large rock near the rover',
    'AS16-109-17803': 'White material Young kicked up in a small crater beside the buried boulder',
    'AS16-109-17804': 'Young about to sample the partly buried boulder on Plum’s west rim; the rover and Big Muley on the east rim',
    # Station 2 and the portable magnetometer
    'AS16-109-17840': 'Locator view for Duke’s first Station 2 sample: Young at the rover, the portable magnetometer, Spook beyond',
    'AS16-109-17841': 'Locator view: Young at the rover and the portable magnetometer, Spook crater beyond',
    'AS16-114-18433': 'Young’s locator view of the portable magnetometer at Station 2, the tools in the rover’s open gate',
    'AS16-114-18434': 'Locator view of the portable magnetometer, across the rover’s seats',
    'AS16-107-17510': 'Locator view for the portable magnetometer at Station 5, behind the rover',
    'AS16-107-17511': 'Locator view for the portable magnetometer at Station 5, across the rover’s seats',
    'AS16-116-18668': 'Locator view for the portable magnetometer at Station 13, past the rover’s gate',
    'AS16-116-18669': 'Locator view for the portable magnetometer at Station 13, across the rover’s right front wheel',
    # Stations 8, 9, 10
    'AS16-107-17538': 'Young joins Duke at the large Station 8 boulder',
    'AS16-107-17540': 'The top of the large Station 8 boulder',
    'AS16-107-17566': 'The Station 9 boulder from the north-east',
    'AS16-107-17568': 'The Station 9 boulder from the north',
    'AS16-107-17570': 'The Station 9 boulder from the east',
    'AS16-107-17571': 'Across the top of the Station 9 boulder',
    'AS16-107-17561': 'A skim sample in the shadow of a rock at Station 9, with the contact sampler’s two imprints',
    'AS16-107-17581': 'The front of the rover at Station 9: dust brush, battery covers, relay mirrors and the TV camera',
    'AS16-115-18472': 'Young loads a film magazine into his camera at Station 9',
    'AS16-114-18444': 'Stone Mountain, probably from Station 9',
    'AS16-115-18555': 'At the back of the rover before the double core near the ALSEP site',
    'AS16-114-18445': 'Cross-sun view before sampling: Young’s vesicular basalt',
    'AS16-114-18446': 'Cross-sun stereo pair before sampling: Young’s vesicular basalt',
    'AS16-114-18447': 'Young’s vesicular basalt in the tongs',
    'AS16-114-18448': 'Down-sun locator view from Young’s vesicular basalt to the rover',
    # Station 11, House Rock, Station 13
    'AS16-106-17323': 'A white boulder at Station 11',
    'AS16-106-17325': 'Closer to the white boulder at Station 11',
    'AS16-116-18620': 'The white boulder at Station 11',
    'AS16-106-17341': 'The base of House Rock, the first of four frames',
    'AS16-106-17343': 'The base of House Rock, the third of four frames',
    'AS16-106-17344': 'The base of House Rock, the fourth of four frames (blurred)',
    'AS16-106-17345': 'Close-up of a shatter cone in House Rock',
    'AS16-116-18647': 'Duke points to a sample on the face of Outhouse Rock, his sample bags on one finger',
    'AS16-116-18650': 'The rake leaning against Outhouse Rock',
    'AS16-116-18652': 'Stereo pair: Outhouse Rock and the rake',
    'AS16-108-17631': 'Locator view to the rover from the rounded-rock sample site',
    'AS16-106-17410': 'Into the permanent shadow under Shadow Rock',
    'AS16-106-17411': 'Stereo pair into the permanent shadow under Shadow Rock',
    'AS16-106-17412': 'A third view into the permanent shadow under Shadow Rock',
    # Station 10 prime and the VIP site
    'AS16-106-17349': 'Duke’s second series along the base of House Rock, frame 1 of 6',
    'AS16-106-17350': 'Duke’s second series along the base of House Rock, frame 2 of 6',
    'AS16-106-17351': 'Duke’s second series along the base of House Rock, frame 3 of 6',
    'AS16-106-17352': 'Duke’s second series along the base of House Rock, frame 4 of 6',
    'AS16-106-17353': 'Duke’s second series along the base of House Rock, frame 5 of 6',
    'AS16-106-17354': 'Duke’s second series along the base of House Rock, frame 6 of 6: Young at Outhouse Rock',
    'AS16-116-18654': 'Down-sun view before Young’s sample on the walk back from House Rock',
    'AS16-116-18655': 'Down-sun stereo pair before Young’s sample on the walk back from House Rock',
    'AS16-106-17355': 'Before Duke’s sample on the walk back from House Rock',
    'AS16-106-17356': 'Stereo pair before Duke’s sample on the walk back from House Rock',
    'AS16-116-18697': 'Duke starts the double core at Station 10 prime, from the front of the rover',
    'AS16-116-18707': 'Young’s white rock from farther back (slightly out of focus)',
    'AS16-116-18710': 'The rock Duke first picked to set on the portable magnetometer at the VIP site',
    'AS16-116-18711': 'Stereo pair: the rock Duke first picked to set on the portable magnetometer',
    'AS16-116-18712': 'The rock Duke picked up to set on the portable magnetometer at the VIP site',
    'AS16-116-18717': 'Duke brushes the dust off the rover’s left battery mirror at the VIP site',
    'AS16-116-18718': 'Duke at the front of the rover, the battery covers open',
    'AS16-116-18719': 'Duke at the front of the rover; the TV camera without its sunshield',
}

# Stops without a photograph, and why (shown in the photo browser instead of the default).
EMPTY_NOTES = {
    'eva1_grandprix': 'The crew took no Hasselblad photographs at the Grand Prix: Charlie Duke filmed '
                      'John Young’s test drive with the 16 mm camera.',
}

# Photos per stop in the browser.
BUDGET = {
    'eva1_lm': 50, 'eva1_alsep': 45, 'eva1_stn1': 45, 'eva1_stn2': 35, 'eva1_grandprix': 10,
    'eva2_stn4': 45, 'eva2_stn5': 40, 'eva2_stn6': 30, 'eva2_stn8': 45, 'eva2_stn9': 35, 'eva2_stn10': 25,
    'eva3_stn11': 50, 'eva3_houserock': 35, 'eva3_stn13': 35, 'eva3_stn10p': 30, 'eva3_vip': 20,
}


# ------------------------------------------------------------------ sample-site captions
# Most of Apollo 16's documentation frames read '<view> "before"/"after"/"locator" of
# <the sample site>' or 'stereo companion to <frame>'. For those the caption is built here
# from those facts: the sun direction, before/after/locator, a stereo pair, and the site
# (a short noun phrase, the crew's possessives turned into surnames). Anything else is left
# to the tool's generator (return None).

_VIEW = re.compile(r'\b(cross|down|up)-sun\b', re.I)
_KIND = re.compile(r'"(before|after|locator)"|\b(post-sampling)\b|\b(before|after) (?:photo|picture)s?\b', re.I)
_REF = re.compile(r'\b(?:stereo[- ]companion|companion) (?:to|of) (\d{5})\b', re.I)
_SITE = re.compile(
    r"\b(?:of|for|from|to) ((?:the |John's |Charlie's )?(?:(?:first|second|third|fourth|fifth|sixth|last|final) )?"
    r"(?:Station \d+(?: prime)? )?(?:(?!(?:of|north|south|east|west|northeast|northwest|southeast|southwest|the|a|an|that|this|his|her|get|take|took|collect|collected|he|they|we|will|to)\b)[\w'-]+ ){0,3}?"
    r"(?:rock|boulder|breccia|soil|spatter|secondary|clod|core|trench|rake|raking|grab|sampling|sample)"
    r"(?: sample)?(?: site| location)?)\b(?! (?:bag|bags|of))", re.I)
_SURNAME = (("John's", "Young's"), ("Charlie's", "Duke's"), ('the John', 'Young'), ('the Charlie', 'Duke'))


def _parts(cap: str) -> tuple[str | None, str | None, str | None]:
    v = _VIEW.search(cap)
    k = _KIND.search(cap)
    kind = next((g for g in k.groups() if g), None).lower() if k else None
    if kind == 'post-sampling':
        kind = 'after'
    site = None
    if kind or v:
        for m in _SITE.finditer(cap):
            s = m.group(1)
            if re.match(r'(the )?(Rover|LM)\b', s, re.I):
                continue
            site = s
            break
    if site:
        for a, b in _SURNAME:
            site = site.replace(a, b)
        site = re.sub(r'^the (Young|Duke)\'s', r'\1’s', site).replace("'s", '’s')
        site = site.replace(' Prime', ' prime')
        if re.match(r'(the )?[A-Z]\w+ Rock$', site):
            site = site.removeprefix('the ')        # House Rock, Outhouse Rock
        elif not re.match(r'(the|Young|Duke)\b', site):
            site = 'the ' + site
    return (v.group(1).lower() if v else None), kind, site


def caption(f: dict, pan: dict | None, by_num: dict) -> str | None:
    if pan:
        return None
    cap = f['caption']
    stereo = False
    ref = _REF.search(cap)
    if ref and int(ref.group(1)) in by_num and int(ref.group(1)) != f['frame']:
        stereo = True
        cap = by_num[int(ref.group(1))]['caption']
    elif re.search(r'\bstereo(pair)?\b', cap, re.I):
        stereo = True
    view, kind, site = _parts(cap)
    if not site:
        return None
    shot = (f'{view.capitalize()}-sun ' if view else '') + ('stereo pair' if stereo else 'view')
    shot = shot[0].upper() + shot[1:]
    if kind == 'locator':
        to = ' to the rover' if re.search(r'\bto the Rover\b', cap) else ''
        return f'Locator view from {site}{to}' if to or re.search(r'\bfrom\b', cap) else f'Locator view of {site}'
    generic = re.fullmatch(r'the (?:sample(?: site)?|sampling)', site)    # says nothing the stop does not
    if kind in ('before', 'after'):
        return f'{shot} {kind} sampling' + ('' if generic else f': {site}')
    return f'{shot} of the sample site' if generic else f'{shot} of {site}'
