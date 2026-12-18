"""Apollo 17 stop photographs: the tables for tools/apollo_photos.py.

Usage: python3 -I tools/apollo_photos.py apollo17 [catalog|fetch|build|all|plan|timeline]

Source: https://apollojournals.org/alsj/a17/images17.html ("Mission Images by Magazine
Number"). The Hasselblad magazines used on the surface are 133-147 (139 and 144 are the
500 mm lens); colour 134, 137, 140, 145-147. Every name below is read by the tool; see
its docstring for what each one does.
"""
import re

NUMBER = 17
LIBRARY = 'images17.html'           # in work/alsj/lib/, fetched once from BASE
BASE = 'https://apollojournals.org/alsj/a17/'
LAUNCH_UTC = (1972, 12, 7, 5, 33, 0)  # lift-off, GET 000:00:00
SOURCE = 'Apollo 17 Hasselblad photographs'
FRAME_NUMBERS = (20193, 22606)      # surface frames, for the pans' extra ranges

SURFACE_MAGS = range(133, 148)
TELEPHOTO_MAGS = {139, 144}
TELEPHOTO_FRAMES: list[tuple[int, int, int]] = []  # (magazine, first, last) shot with the 500 mm on another magazine
COLOUR_MAGS = {134, 137, 140, 145, 146, 147}
EXCLUDE_FRAMES: list[tuple[int, int, int]] = []    # (magazine, first, last) not taken on the surface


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
# Frames left out: blank, fogged, sun- or light-struck, badly blurred or exposed,
# accidental shots of the rover's floor and seats, and frames taken from lunar orbit
# (magazine 139 went back up with Gene and was finished in orbit).
REJECT = re.compile(r'^\W*(blank|fogged|out[- ]of[- ]focus)\b|\b(sunstruck|sun-struck|lightstruck|light-struck|badly blurred|'
                    r'overexposed|over-exposed|underexposed|LRV (floor|seats?)\b|from orbit|lunar orbit|CSM|Rev\.? ?\d)', re.I)
REJECT_FRAMES: set[str] = set()
FRAME_STOP: dict[str, str | None] = {  # frame id -> stop (or None), checked by hand; wins over everything above
    # Gene's locator of Seismic Charge 3, 35 m west of the SEP transmitter (its caption
    # names the charge and the transmitter, not "the SEP site"); the LM closeout window
    # it falls in had filed it at the LM. Its two companions (21935, 21937) are at the SEP.
    'AS17-143-21936': 'eva1_sep',
    # Gene's frames skirting the Station 5 boulder field from the moving rover on the drive out
    # to Station 2 ("Gene is now skirting…"; 141:43-141:44, before Station 2 at ~142:xx): the
    # caption names Station 5, which the DRIVING pattern does not look past.
    'AS17-135-20592': None, 'AS17-135-20593': None, 'AS17-135-20594': None,
    # Gene's cross-Sun of the Station 3 drive tube (its 145:49:03 is the Station 4 pan's
    # time copied; see FRAME_GET), not Station 4.
    'AS17-137-20981': 'eva2_stn3', 'AS17-137-20982': 'eva2_stn3',
    # Their caption's "of the Station 4 orange soil" is read as a cross-reference, and without
    # the pan's 145:49:03 (FRAME_GET) the window no longer files them: they are Station 4's.
    'AS17-137-20984': 'eva2_stn4', 'AS17-137-20985': 'eva2_stn4', 'AS17-137-20986': 'eva2_stn4',
    # Taken "as he was maneuvering to park at Station 1" (the ALSEP window caught its typo).
    'AS17-134-20393': 'eva1_stn1',
    # Jack's locator at the ALSEP site while Gene was away with the rover (EVA 2 at the
    # ALSEP site), not the LM closeout.
    'AS17-145-22185': 'eva1_alsep',
    # Gene's photo "as he and Jack were driving around the southern rim of SWP crater": from
    # the moving rover.
    'AS17-146-22364': None,
}
# Library GETs that are typos (frame id -> GET, or None to treat as untimed), found because a
# time that runs backwards on its magazine made the tool drop the true ones: applied before
# that check. Frames on a magazine are exposed in order.
FRAME_GET: dict[str, str | None] = {
    # 121:03:37 for 122:03:37 (Gene parking at Station 1; the drive's frame 20390 is 121:56:26),
    # and the 121:xx of 20395-20399, the same hour's typo (20394 and 20400 read 122:10:18 and 122:21:34).
    'AS17-134-20393': '122:03:37',
    'AS17-134-20395': '122:10:18', 'AS17-134-20396': '122:16:54',
    'AS17-134-20397': '122:17:56', 'AS17-134-20398': '122:17:56', 'AS17-134-20399': '122:17:56',
    # The Station 4 pan's 145:49:03 on the Station 3 drive-tube pair and on the Station 4
    # cross-Sun/stereo frames before the pan (20987 reads 145:31:58, 20990 145:32:20).
    'AS17-137-20981': None, 'AS17-137-20982': None,
    'AS17-137-20984': None, 'AS17-137-20985': None, 'AS17-137-20986': None,
    # Station 6 pan: 21502-21505 read 165:33:38, before the pan's first frame (165:34:03).
    'AS17-140-21502': None, 'AS17-140-21503': None, 'AS17-140-21504': None, 'AS17-140-21505': None,
}
# frame id -> 'Gene' / 'Jack', checked by hand, counted like a caption's attribution.
# 21939 and 21940 lie between the first (21938) and the "final shot in Gene's coverage"
# (21941) of the thrown hammer, whose captions name him; their own captions do not.
FRAME_PHOTOGRAPHER: dict[str, str] = {'AS17-143-21939': 'Gene', 'AS17-143-21940': 'Gene',
                                      'AS17-137-20981': 'Gene',  # "Gene's cross-Sun"
                                      'AS17-145-22185': 'Jack'}  # Jack's locator at the ALSEP, with Gene's camera
DRIVING = re.compile(r'\b(LRV traverse|traverse from|traverse to|traverse photo|while driving|during the drive|drive (to|back)|on the way (to|back))\b', re.I)
# Frames shot from the rover that are kept anyway: (caption pattern, GET from, GET to,
# stop). Rover views of Turning Point Rock while the crew were stopped beside it or
# pulling up to it.
DRIVING_KEEP = [(re.compile(r'Turning Point Rock', re.I), '164:35:00', '164:51:00', 'eva3_tpr')]

# Assembled pans: the photographer from the title, titles that are not station pans.
CREW = {'Gene': 'Eugene Cernan', 'Jack': 'Harrison Schmitt'}
PAN_WHO = re.compile(r"^(Gene|Jack)'s\b")
PAN_WHO_BY_FIRST: dict[str, str] = {}
# An entry whose title is not plain text after its time takes the text of the next link
# (the assembly's) as the title.
PAN_TITLE_FROM_LINK = False
PAN_SKIP = re.compile(r'\b(traverse|return from|rover pan|lrv pan|film strip|animation)\b', re.I)
PAN_SKIP_FIRST: set[str] = set()      # first frame ids of pans that are not station pans
PAN_STOP: dict[str, str] = {}          # first frame id -> stop, where the pan's GET falls outside every window
SHOT_BY = [
    re.compile(r"\b(Gene|Jack)'s (?:[\w-]+ ){0,4}?(pan|photo|photos|picture|pictures|frame|frames|stereo|locator|locators|series|shot|shots|flightline|portrait of|coverage|500)\b"),
    re.compile(r'\btaken by (Gene|Jack)\b'),
    re.compile(r'\b(Gene|Jack) (?:then |also |probably |may have )?(took|takes|has taken|raised his aim|lowered his aim|turned (?:slightly )?to his|stepped|moved back|took this|aimed)\b'),
]

SAMPLE_WORDS = re.compile(r'\b(samples?|sampled|sampling|close-?up|stereo|stereopair|companion|before|after|down-sun|cross-sun|up-sun|gnomon|rake|trench|core|drive tube|scoop|tongs|fragment|vesicles?|breccia|basalt|orange soil|chip|outcrop|contact|clod|fillet|detail)\b', re.I)
CREW_WORDS = re.compile(r'\b(Gene|Jack|Cernan|Schmitt|Rover|LRV|LM|flag|plaque|ALSEP|Central Station|RTG|experiment|antenna|gravimeter|SEP|LCRU|TV camera|fender|PLSS|seat|MESA|ladder|charge|geophone)\b')
# Selection score: a bonus for these words and for a sample number.
SCORE_WORDS = re.compile(r'\b(Gene|Jack|Rover|LRV|flag|Earth)\b')
SCORE_SAMPLE = re.compile(r'\b7\d{4}\b')
# Sample numbers in captions; Apollo 17's are 70000-79999 and the journal often drops
# the 7 ("sample 0255").
SAMPLE_RE = re.compile(r'\b[Ss]amples? (7\d{4}|\d{4})\b')


def sample_number(n: str) -> str:
    return '7' + n if len(n) == 4 else n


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
KINDS_EXTRA: list[tuple[str, str]] = []  # (pattern, kind) tried before the tool's KINDS
CASE_SENSITIVE = {'the rover', 'the LM', 'the RTG', 'LEAM', 'LACE', 'Earth', 'the gravimeter'}

# Hand-written captions for frames whose generated caption would miss the point.
CAPTIONS: dict[str, str] = {
    'AS17-137-20981': 'Cross-sun view of the Station 3 drive tube site, a lobe of the scarp at top left',
    'AS17-137-20982': 'Stereo companion: the Station 3 drive tube site, a lobe of the scarp at top left',
    'AS17-134-20393': 'From the rover as it parks at Station 1: the high-gain antenna, Wessex Cleft beyond',
    'AS17-143-21932': 'The rover at its final parking spot, the replacement fender and the left rear fender extension already taken off, the LM beyond',
    'AS17-145-22185': 'Schmitt’s locator at the ALSEP site, across a small fresh crater toward the LM',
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

# Photos per stop in the browser.
BUDGET = {
    'eva1_lm': 45, 'eva1_alsep': 40, 'eva1_stn1': 30, 'eva1_sep': 30,
    'eva2_stn2': 50, 'eva2_stn2a': 25, 'eva2_stn3': 35, 'eva2_stn4': 40, 'eva2_stn5': 40,
    'eva3_tpr': 30, 'eva3_stn6': 50, 'eva3_stn7': 35, 'eva3_stn8': 35, 'eva3_stn9': 50, 'eva3_vip': 30,
}
