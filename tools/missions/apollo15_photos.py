"""Apollo 15 stop photographs: the tables for tools/apollo_photos.py.

Usage: python3 -I tools/apollo_photos.py apollo15 [catalog|fetch|build|all|plan|timeline]

Source: https://apollojournals.org/alsj/a15/images15.html ("Mission Photos by Magazine
Number"), whose per-magazine notes say how each was used: 82 (B&W; EVA-3, then the
500 mm out of the LM windows from 11204), 84 (B&W, 500 mm: SEVA, EVA-1, EVA-2, orbit
from 11350), 85 (B&W: SEVA, the cabin windows, EVA-1, EVA-2), 86 (colour: EVA-1 and 2),
87 (colour: four orbit frames, then 11699-11729 more orbit before the landing, the SEVA,
EVA-2), 88 (colour: EVA-3, the cabin windows, orbit from 11955), 89 (B&W, 500 mm:
EVA-3), 90 (B&W: EVA-2, the 500 mm out of the windows 12249-12266, orbit from 12267),
92 (B&W: EVA-2, orbit from 12452). Every name below is read by the tool; see its
docstring for what each one does.
"""
import re

NUMBER = 15
LIBRARY = 'images15.html'           # in work/alsj/lib/, fetched once from BASE
BASE = 'https://apollojournals.org/alsj/a15/'
LAUNCH_UTC = (1971, 7, 26, 13, 34, 0)  # lift-off, GET 000:00:00
SOURCE = 'Apollo 15 Hasselblad photographs'
FRAME_NUMBERS = (11047, 12576)      # surface frames, for the pans' extra ranges

SURFACE_MAGS = (82, 84, 85, 86, 87, 88, 89, 90, 92)
TELEPHOTO_MAGS = {84, 89}
TELEPHOTO_FRAMES: list[tuple[int, int, int]] = [(82, 11204, 11217), (90, 12249, 12266)]  # (magazine, first, last) shot with the 500 mm on another magazine
COLOUR_MAGS = {86, 87, 88}
EXCLUDE_FRAMES: list[tuple[int, int, int]] = [
    (84, 11350, 11352), (87, 11695, 11729), (88, 11955, 12014), (90, 12267, 12328), (92, 12452, 12576)]    # (magazine, first, last) not taken on the surface


def get_s(s: str) -> int:
    h, m, sec = (int(x) for x in s.split(':'))
    return h * 3600 + m * 60 + sec


# Stop windows in GET (h:mm:ss, inclusive), optionally limited to some magazines.
# Read from the journal pages (apollojournals.org/alsj/a15/, anchors are GET): a window
# runs from when the rover stops to when it moves again; the page and the transcript
# line are given for each edge.
#   LM:      the stand-up EVA through the top hatch and the cabin-window pans after it
#            [seva, postseva 106:41-107:32]; EVA-1 start to "we're moving forward"
#            121:44:55 [lrvdep, elbowtrv]; back at 124:04:40 "I parked the Rover wrong"
#            to "on the Rover and heading to the ALSEP site" 124:23:43 [alsepoff];
#            closeout from "let's head back" 125:36:56 [alsepdep, clsout1]; EVA-2 start
#            to "we're off" 143:11:13 [eva2prelim, trvsta6]; "home sweet home" 147:07:46
#            to Dave's drive to the ALSEP 147:19:33 [trvlm2] - Jim stayed and shot three
#            LM pans on magazine 87 (Dave's camera) until he walked over to the ALSEP
#            (his ALSEP pan 147:38:40); closeout from "back at the LM" 148:32:16
#            [clsout2]; EVA-3 start to "we're rolling" 164:04:13 [eva3prelim,
#            coreextract]; "off the Rover (at the LM)" 166:45:45 to Dave's drive to the
#            VIP site 167:29:36, and from "back to LM" 167:50:20 [trvlm3, clsout3]; the
#            cabin-window pans after EVA-3 (169:37).
#   1:       elbowtrv "take a look up here (for a parking spot)" 122:09:08 to "we're
#            moving out again" 122:29:05 [elbow, trvsta2].
#   2:       "let's stop here" 122:34:42 to "rolling again" 123:26:02 [trvsta2, sta2,
#            trvlm1].
#   Seatbelt basalt: "we're stopping" 123:42:50 to "we're moving" 123:46:27 [trvlm1].
#   ALSEP:   "I'm parked" 124:28:22 to "let's head back" 125:36:56 [alsepoff, alsepdep];
#            EVA-2 from Dave's parking 147:20:50 [trvlm2] to the move to the Station 8
#            trench (sta8 page, 147:56:18).
#   6:       arrival 143:54:03 (the readouts on parking; trvsta6) to "we're moving out"
#            144:58:18 [sta6abv, sta6crtr, trvsta6a].
#   6a:      "Rover's stopped" 145:01:11 to "moving now" 145:22:40 [sta6a].
#   7:       "I'll park it east" 145:25:46 to "we're rolling" 146:16:09 [spur, trvsta4].
#   4:       "we've stopped" 146:28:58 to "I'm on" 146:45:13 [trvsta4].
#   8:       the trench and the deep core, sta8 147:56:18 to Dave's drive to the LM
#            148:31:35; EVA-3: the deep core pulled out at the drill site, from "we're
#            rolling" 164:04:13 to "we're moving" 164:48:26 [coreextract, trvsta9]
#            (the journal's "EVA-3 ALSEP pans" were shot there), and the stop for the
#            treadle 166:43:40-166:45:45 [trvlm3].
#   9:       sta9 165:01:59 (readouts on parking) to "we're moving west" 165:16:50.
#   9a:      "think I'm going to park right up here" 165:19:17 to "we're moving"
#            166:14:25 [rille, sta10].
#   10:      "we stopped" 166:16:38 to "we're moving" 166:28:49 [sta10, trvlm3].
#   VIP:     Dave's drive to the VIP site 167:29:36 to "back to LM" 167:50:20 [clsout3]
#            (Jim had taken his magazine off; Dave's VIP pan is on magazine 88).
STOP_WINDOWS: dict[str, list[tuple[str, str, frozenset | None]]] = {
    'eva1_lm': [('106:30:00', '108:30:00', None), ('119:00:00', '121:44:55', None),
                ('124:03:30', '124:23:43', None), ('125:36:57', '127:00:00', None),
                ('142:00:00', '143:11:13', None), ('147:07:30', '147:20:00', None),
                ('147:20:01', '147:37:00', frozenset({87})),
                ('148:31:48', '150:00:00', None), ('163:00:00', '164:04:12', None),
                ('166:45:46', '167:29:36', None), ('167:50:21', '171:00:00', None)],
    'eva1_stn1': [('122:09:00', '122:29:05', None)],
    'eva1_stn2': [('122:34:40', '123:26:02', None)],
    'eva1_seatbelt': [('123:42:50', '123:46:27', None)],
    'eva1_alsep': [('124:28:00', '125:36:56', None), ('147:20:01', '147:56:17', None)],
    'eva2_stn6': [('143:53:30', '144:58:18', None)],
    'eva2_stn6a': [('145:01:00', '145:22:40', None)],
    'eva2_stn7': [('145:25:30', '146:16:09', None)],
    'eva2_stn4': [('146:28:50', '146:45:13', None)],
    'eva2_stn8': [('147:56:18', '148:31:47', None), ('164:04:13', '164:48:26', None),
                  ('166:43:40', '166:45:45', None)],
    'eva3_stn9': [('165:01:50', '165:16:50', None)],
    'eva3_stn9a': [('165:19:10', '166:14:25', None)],
    'eva3_stn10': [('166:16:30', '166:28:49', None)],
    'eva3_vip': [('167:29:37', '167:50:20', None)],
}

# Captions that name one stop override the windows (some frames are untimed and the
# windows are coarse at their edges).
CAPTION_STATION = [
    (re.compile(r'\bStation 6a\b', re.I), 'eva2_stn6a'),
    (re.compile(r'\bStation 9a\b', re.I), 'eva3_stn9a'),
    (re.compile(r'\bStation 10\b'), 'eva3_stn10'),
    (re.compile(r'\bStation 1\b'), 'eva1_stn1'),
    (re.compile(r'\bStation 2\b'), 'eva1_stn2'),
    (re.compile(r'\bStation 4\b'), 'eva2_stn4'),
    (re.compile(r'\bStation 6\b(?!a)'), 'eva2_stn6'),
    (re.compile(r'\bStation 7\b'), 'eva2_stn7'),
    (re.compile(r'\bStation 8\b'), 'eva2_stn8'),
    (re.compile(r'\bStation 9\b(?!a)'), 'eva3_stn9'),
    (re.compile(r'\b(at the|from the) VIP site\b'), 'eva3_vip'),
    (re.compile(r'\b[Ss]eatbelt [Bb]asalt\b'), 'eva1_seatbelt'),
]
# Frames left out: blank, fogged, sun- or light-struck, badly blurred or exposed,
# accidental shots of the rover's floor and seats, and frames taken in orbit (those
# magazine ranges are also EXCLUDE_FRAMES above, so they are not even catalogued).
REJECT = re.compile(r'^\W*(blank|fogged|out[- ]of[- ]focus)\b|\b(sunstruck|sun-struck|lightstruck|light-struck|badly blurred|'
                    r'overexposed|over-exposed|underexposed|LRV (floor|seats?)\b|from orbit|lunar orbit|CSM|Rev\.? ?\d)', re.I)
REJECT_FRAMES: set[str] = set()
# Frame id -> stop (None: no stop), checked by hand against the library's notes; wins
# over the windows, the caption rule and the driving rule.
FRAME_STOP: dict[str, str | None] = {
    # untimed, between a timed Station 1 frame and a timed Station 2 one: "Similar to
    # 11540" (Station 1, 122:24:37) and its stereo companion
    'AS15-86-11541': 'eva1_stn1', 'AS15-86-11542': 'eva1_stn1', 'AS15-86-11543': 'eva1_stn1',
    # untimed "befores" of the seatbelt basalt
    'AS15-86-11580': 'eva1_seatbelt', 'AS15-86-11581': 'eva1_seatbelt',
    # "'After' of the Station 6a boulder" (the caption rule skips "of the Station")
    'AS15-86-11661': 'eva2_stn6a',
    # untimed Station 10 boulder views and "Jim is on the Rover at Station 10"
    'AS15-82-11188': 'eva3_stn10', 'AS15-82-11189': 'eva3_stn10', 'AS15-82-11190': 'eva3_stn10',
    'AS15-82-11191': 'eva3_stn10',
    # the memorial at the rover's last parking place, untimed
    'AS15-88-11894': 'eva3_vip', 'AS15-88-11926': 'eva3_vip', 'AS15-88-11927': 'eva3_vip',
    # "Similar to 11193", shot from the rover nearing the LM (its caption names Station 10's pan)
    'AS15-82-11194': None,
}
DRIVING = re.compile(r'\b(LRV traverse|traverse from|traverse to|traverse photo|while driving|during the drive|drive (to|back)|'
                     r'on the way (to|back)|from the moving Rover|while (the Rover was|they were) moving)\b', re.I)
DRIVING_KEEP: list = []

# Assembled pans: the photographer from the title (or the library's note), titles that
# are not station pans.
CREW = {'Dave': 'David Scott', 'Jim': 'James Irwin'}
PAN_WHO = re.compile(r"\b(Dave|Jim)'s\b")
PAN_WHO_BY_FIRST: dict[str, str] = {
    # from the library's notes on each assembly ("Jim took this pan …")
    'AS15-85-11353': 'David Scott',     # SEVA pans: Dave, standing in the top hatch
    'AS15-87-11730': 'David Scott',
    'AS15-85-11398': 'James Irwin',     # Station 1 ("a clockwise pan taken by Jim Irwin")
    'AS15-85-11422': 'James Irwin',     # Station 2, first ("Jim had trouble keeping his position")
    'AS15-85-11446': 'James Irwin',     # Station 2, second ("Jim took his second Station 2 pan")
    'AS15-84-11254': 'David Scott',     # Station 2 500 mm ("Dave's left-to-right pan")
    'AS15-86-11583': 'David Scott',     # seatbelt basalt (magazine 86: Dave's)
    'AS15-90-12179': 'James Irwin',     # Station 6a ("Jim Irwin took this pan")
    'AS15-90-12201': 'James Irwin',     # Station 7 (magazine 90: Jim's)
    'AS15-90-12237': 'James Irwin',     # Station 4 ("Jim started a pan at Dune Crater")
    'AS15-87-11785': 'James Irwin',     # the three LM pans at the end of EVA-2 ("Jim took")
    'AS15-87-11805': 'James Irwin',
    'AS15-87-11822': 'James Irwin',
    'AS15-88-11878': 'James Irwin',     # EVA-3 ALSEP pans ("Jim took this")
    'AS15-82-11047': 'James Irwin',
    'AS15-82-11066': 'David Scott',     # Station 9 ("Dave took this pan")
    'AS15-82-11110': 'James Irwin',     # Station 9a ("Jim took this pan")
    'AS15-88-11895': 'David Scott',     # VIP site (Dave alone there)
}
# An entry whose title is not plain text after its time takes the text of the next link
# (the assembly's) as the title.
PAN_TITLE_FROM_LINK = True
PAN_SKIP = re.compile(r'\b(traverse|return from|return to|rover pan|lrv pan|film strip|animation)\b', re.I)
PAN_SKIP_FIRST: set[str] = set()      # first frame ids of pans that are not station pans
PAN_STOP: dict[str, str] = {}          # first frame id -> stop, where the pan's GET falls outside every window
SHOT_BY = [
    re.compile(r"\b(Dave|Jim)'s (?!SEVA )(?:[\w-]+ ){0,4}?(pan|photo|photos|picture|pictures|frame|frames|stereo|locator|locators|series|shot|shots|flightline|portrait of|coverage|500)\b"),
    re.compile(r'\btaken by (Dave|Jim)\b'),
    re.compile(r'\b(Dave|Jim) (?:then |also |probably |may have )?(took|takes|has taken|raised his aim|lowered his aim|turned (?:slightly )?to his|stepped|moved back|moved (?:forward|in|up)|took this|aimed)\b'),
]

SAMPLE_WORDS = re.compile(r'\b(samples?|sampled|sampling|close-?up|stereo|stereopair|companion|before|after|down-sun|cross-sun|up-sun|gnomon|rake|trench|core|drive tube|scoop|tongs|fragment|vesicles?|breccia|basalt|anorthosite|chip|outcrop|contact|clod|fillet|detail)\b', re.I)
CREW_WORDS = re.compile(r'\b(Dave|Jim|Scott|Irwin|Rover|LRV|LM|Falcon|flag|plaque|ALSEP|Central Station|RTG|experiment|antenna|LRRR|retroreflector|PSE|magnetometer|SWS|SIDE|LCRU|TV camera|fender|PLSS|seat|MESA|ladder|drill|footpad|hammer|feather)\b')
# Selection score: a bonus for these words and for a sample number.
SCORE_WORDS = re.compile(r'\b(Dave|Jim|Rover|LRV|flag|Earth|Genesis)\b')
SCORE_SAMPLE = re.compile(r'\b15\d{3}\b')
# Sample numbers in captions: Apollo 15's are 15000-15999.
SAMPLE_RE = re.compile(r'\b[Ss]amples? (15\d{3})\b')


def sample_number(n: str) -> str:
    return n


# What a frame shows, in our own words, in the order listed: things, then places.
THINGS = [
    (r'\bGenesis Rock\b|\b15415\b', 'the Genesis Rock'), (r'\b[Gg]reen [Bb]oulder\b', 'the green boulder'),
    (r'\b[Ss]eatbelt [Bb]asalt\b', 'the seatbelt basalt'), (r'\bwhite[- ][Vv]ein\b', 'the white-vein rock'),
    (r'\btrench\b', 'trench'),
    (r'\bboulders\b', 'boulders'), (r'\bboulder\b', 'boulder'), (r'\boutcrops?\b', 'outcrop'),
    (r'\blayer(s|ing)\b|\blineations?\b', 'layering'),
    (r'\bvesicles?|vesicular', 'vesicular rock'), (r'\bbreccia\b', 'breccia'), (r'\bglass\b', 'glass'),
    (r'\bgnomon\b', 'gnomon'), (r'\brake\b', 'rake'),
    (r'\b(deep core|drill stem|core stems?|drill)\b', 'the drill and core stems'),
    (r'\b(drive tube|core tube|double core|core)\b(?! stem)', 'core tube'),
    (r'\bscoop\b', 'scoop'), (r'\btongs\b', 'tongs'),
    (r'\bfootprints?\b', 'footprints'), (r'\b(Rover|LRV) tracks\b|\btracks\b', 'rover tracks'),
    (r'\b(Rover|LRV)\b(?! tracks)', 'the rover'), (r'\bTV camera\b', 'the TV camera'), (r'\bhigh-gain\b', 'the high-gain antenna'),
    (r'\bfender\b', 'the fender'),
    (r'\bLM\b(?! window)(?! cabin)|\blunar module\b|\bFalcon\b', 'the LM'), (r'\bflag\b', 'the flag'), (r'\bplaque\b', 'the plaque'),
    (r'\bCentral Station\b', 'the ALSEP central station'), (r'\bRTG\b', 'the RTG'),
    (r'\bheat ?flow\b|\bHFE\b', 'the heat-flow experiment'), (r'\bLRRR\b|\bLR[-\s]?3\b|\bLR cubed\b|\b(laser )?retro-?reflector\b', 'the laser reflector'),
    (r'\bPSE\b|\bseismometer\b', 'the seismometer'), (r'\bmagnetometer\b|\bLSM\b', 'the magnetometer'),
    (r'\bSWS\b|\bsolar wind spectrometer\b', 'the solar-wind spectrometer'), (r'\bSIDE\b', 'the ion detector'),
    (r'\bhammer\b', 'the hammer'), (r'\bfeather\b', 'the feather'),
    (r'\bEarth\b', 'Earth'), (r'\bplss\b', 'a backpack'),
]
PLACES = [
    (r'\bHadley Rille\b|\b[Rr]ille\b', 'Hadley Rille'), (r'\bTrophy Point\b', 'Trophy Point'),
    (r'\b(Mt\.?|Mount) Hadley Delta\b|\bHadley Delta\b', 'Hadley Delta'),
    (r'\b(Mt\.?|Mount) Hadley\b(?! Delta)|\bMons Hadley\b', 'Mount Hadley'),
    (r'\bSilver Spur\b', 'Silver Spur'), (r'\bSwann\b', 'the Swann Range'), (r'\bBennett Hill\b', 'Bennett Hill'),
    (r'\bHadley C\b', 'Hadley C'), (r'\bApennine Front\b|\bthe Front\b', 'the Apennine Front'),
    (r'\bSt\.? George\b', 'St George'), (r'\bElbow\b', 'Elbow'), (r'(?<!Silver )\bSpur\b', 'Spur'),
    (r'\bDune\b', 'Dune'), (r'\bScarp\b', 'Scarp crater'), (r'\bRim Crater\b|\bRim crater\b', 'Rim crater'),
    (r'\bNorth Complex\b', 'the North Complex'), (r'\bPluton\b', 'Pluton'), (r'\bHill 305\b', 'Hill 305'),
    (r'\bEarthlight\b', 'Earthlight'), (r'\bIndex\b', 'Index'), (r'\bRhysling\b', 'Rhysling'), (r'\bBig Rock Mountain\b', 'Big Rock Mountain'),
]
KINDS_EXTRA: list[tuple[str, str]] = [  # (pattern, kind) tried before the tool's KINDS
    (r'\bSEVA\b|\bstand-?up EVA\b|\btop hatch\b', 'From the LM’s top hatch'),
    (r'\bout (?:his|the|Jim\'s|Dave\'s) window\b|\bthrough the (?:LM )?windows?\b|\bwindow pan\b', 'From the LM window'),
]
CASE_SENSITIVE = {'the rover', 'the LM', 'the RTG', 'Earth', 'the ion detector', 'the seismometer', 'the Apennine Front',
                  'Dune', 'Index', 'Spur', 'Scarp crater', 'the hammer'}

# Hand-written captions for frames whose generated caption would miss the point.
CAPTIONS: dict[str, str] = {
    'AS15-84-11292': '500 mm telephoto view of Mount Hadley from Station 6: the first of the series, along the summit',
    # the LM: the stand-up EVA, the cabin windows, the starts and ends of the EVAs
    'AS15-84-11244': '500 mm telephoto view of Chain Crater from the LM’s top hatch',
    'AS15-84-11250': '500 mm telephoto view of the layered face of Silver Spur, from the LM’s top hatch',
    'AS15-86-11603': 'Irwin at the rover at the end of EVA 1, Mount Hadley beyond',
    'AS15-86-11604': 'Cross-sun view of a small glass sphere on the ground below the rover’s stowage bay',
    'AS15-86-11606': 'The small glass sphere below the rover’s stowage bay on the LM, before Scott picked it up',
    'AS15-86-11608': 'After sampling: the glass sphere (sample 15017) and two glass-coated breccias were collected',
    'AS15-85-11470': 'Scott tries the rover’s steering at the start of EVA 2',
    'AS15-85-11471': 'Scott manoeuvres the rover at the start of EVA 2; the solar-wind collector beyond',
    'AS15-87-11841': 'Under the LM’s scientific-equipment bay, with the tapes that pulled out the ALSEP',
    'AS15-87-11842': 'Under the LM’s descent stage, from beside its east strut',
    'AS15-88-11861': 'Irwin judges the distance to the plaque on the rover’s console with the scoop',
    'AS15-88-11862': 'The plaque Irwin left on the rover’s console, signed by the crew',
    'AS15-88-11866': 'Irwin with the flag, the rover and the LM, Hadley Delta beyond',
    'AS15-88-11867': 'Items Irwin left on the Moon, laid out on the ground near the LM',
    'AS15-88-11868': 'The items Irwin left on the Moon, from closer',
    'AS15-88-11869': 'The items Irwin left on the Moon, refocused',
    'AS15-88-11870': 'Stereo pair: items Irwin left on the Moon, a sliver of Oregon lava among them',
    'AS15-88-11871': 'Stereo pair: items Irwin left on the Moon, a sliver of Oregon lava among them',
    'AS15-82-11196': 'The dusty rover at the end of EVA 3, Irwin on the far side',
    'AS15-82-11198': 'The deep core’s stems on Irwin’s seat, the rover’s switches beside them',
    'AS15-82-11201': 'Irwin’s footrest and the deep core’s stems on his seat',
    'AS15-82-11202': 'Dust inside the hub of the rover’s right front wheel',
    'AS15-82-11203': 'The front of the rover: battery covers, the communications relay’s mirrors and a tyre',
    'AS15-88-11882': 'The rover’s deployment hardware on the LM, and the dented descent-engine bell',
    'AS15-88-11884': 'Cross-sun view before the soil sample for the special sealed container',
    'AS15-89-12168': '500 mm telephoto view of Big Rock Mountain in the Swann Range, from the LM',
    'AS15-88-11890': 'The hammer and the feather Scott dropped together, lying beside the LM',
    'AS15-88-11930': 'Scott’s last EVA-3 picture: through the LM’s struts toward the rover at the VIP site',
    'AS15-92-12444': 'Irwin at the flag at the end of EVA 2',
    # Station 1
    'AS15-86-11531': 'Closer view of the first Station 1 sample',
    'AS15-86-11533': 'Stereo pair of the second Station 1 sample',
    'AS15-86-11534': 'Stereo pair of the second Station 1 sample',
    'AS15-86-11535': 'Cross-sun view after the second Station 1 sample',
    'AS15-85-11420': 'Down-sun view before the third Station 1 sample',
    'AS15-86-11536': 'Cross-sun view before the third Station 1 sample',
    'AS15-86-11537': 'Cross-sun stereo pair before the third Station 1 sample',
    'AS15-86-11538': 'After the third Station 1 sample: both rock fragments by the gnomon are gone',
    'AS15-86-11539': 'Cross-sun view after the third sample; Irwin takes soil from the same spot',
    'AS15-86-11540': 'A group of rocks at Station 1',
    'AS15-86-11541': 'A group of rocks at Station 1',
    'AS15-86-11542': 'The group of rocks, the soil disturbed',
    'AS15-86-11543': 'Stereo pair of the group of rocks, the soil disturbed',
    # Station 2
    'AS15-85-11422': 'First Station 2 Pan, frame 1 of 17: Scott takes the tongs off the back of the rover',
    'AS15-85-11416': 'Irwin’s down-sun view before sample 15065, Scott’s shadow at the right',
    'AS15-86-11567': 'Cross-sun view before the comprehensive sample at Station 2; Irwin’s shadow, carrying the rake',
    'AS15-86-11568': 'Cross-sun stereo pair before the comprehensive sample; Irwin has moved down-sun of the gnomon',
    'AS15-85-11441': 'Down-sun view before the comprehensive sample at Station 2: Irwin’s shadow with the rake, Scott at the left',
    'AS15-85-11442': 'Down-sun stereo pair before the comprehensive sample, Scott turning toward the Station 2 boulder',
    'AS15-85-11438': 'First Station 2 Pan, frame 17 of 17: the back of the rover again, from a little downhill',
    'AS15-86-11548': 'Irwin about to sample the soil banked against the Station 2 boulder',
    'AS15-86-11549': 'The tongs stand upright in the soil',
    'AS15-86-11552': 'Close-up of the Station 2 boulder: a contact between two materials, glass-coated',
    'AS15-86-11554': 'Close-up of the glass-coated Station 2 boulder',
    'AS15-86-11561': 'The Station 2 boulder, overturned',
    'AS15-86-11563': 'After sampling: the overturned boulder from uphill, Irwin beside it',
    'AS15-86-11565': 'Cross-sun view after sampling the soil from under the boulder',
    'AS15-86-11569': 'Locator view back to the Station 2 boulder',
    'AS15-86-11570': 'Close-up of the bottom of the Station 2 boulder',
    'AS15-86-11578': 'The double core driven in, on the rim of a 10 m crater',
    'AS15-84-11258': '500 mm telephoto view of a layered outcrop in the far wall of the rille',
    'AS15-84-11262': '500 mm telephoto strip along the far wall of Hadley Rille',
    'AS15-84-11264': '500 mm telephoto strip along the far wall of Hadley Rille',
    'AS15-84-11266': '500 mm telephoto strip along the far wall of Hadley Rille',
    'AS15-84-11259': '500 mm telephoto view of a layered outcrop in the rille’s far wall, the mare beyond',
    'AS15-84-11279': '500 mm telephoto view down the far wall of Hadley Rille',
    # seatbelt basalt
    'AS15-86-11579': 'The seatbelt basalt, a vesicular rock, with Irwin’s tongs standing in as a gnomon',
    'AS15-86-11580': 'Stereo pair of the seatbelt basalt beside the tongs',
    'AS15-86-11587': 'Seatbelt Basalt Pan, frame 5 of 5: over the rover’s left rear fender',
    # ALSEP
    'AS15-85-11466': 'Stereo pair of a small rock beside the crater it made, near the laser reflector',
    'AS15-85-11467': 'Stereo pair of a small rock beside the crater it made, near the laser reflector',
    'AS15-85-11468': 'Cross-sun view of the laser reflector with its sun compass and level',
    'AS15-85-11469': 'Cross-sun view of the laser reflector from the north',
    'AS15-86-11588': 'Cross-sun view of the magnetometer',
    'AS15-86-11590': 'Top of the seismometer, from the north',
    'AS15-86-11592': 'Top of the ALSEP central station; Irwin walks back to the rover',
    'AS15-86-11593': 'Cross-sun view of the solar-wind spectrometer, from the south',
    'AS15-86-11594': 'Cross-sun view of the solar-wind spectrometer, from the north',
    'AS15-86-11595': 'Down-sun view of the ion detector and the cold-cathode gauge',
    'AS15-87-11860': 'Down-sun view of the eastern heat-flow hole',
    'AS15-92-12406': 'Cross-sun view of the eastern heat-flow hole, the RTG beyond',
    'AS15-92-12407': 'Scott probes the western heat-flow hole; the drill-stem rack in front',
    'AS15-92-12410': 'Disturbed and undisturbed soil, footprints, and a football-sized rock (sample 15059)',
    'AS15-92-12411': 'Stereo pair: footprints and a football-sized rock (sample 15059)',
    'AS15-92-12413': 'Down-sun view of a second football-sized rock, a pink basalt (sample 15058)',
    'AS15-92-12415': 'Cross-sun view of the football-sized rock (sample 15058)',
    'AS15-92-12416': 'Across the heat-flow electronics toward the central station, the RTG and the seismometer',
    # Station 6
    'AS15-85-11493': 'Station 6 Jim\'s First Pan, frame 13 of 17: Scott aims the rover’s high-gain antenna',
    'AS15-85-11498': 'Down-sun view before the first Station 6 sample, uphill of the rover',
    'AS15-85-11499': 'Scott and Irwin set up to sample by a small crater uphill of the rover',
    'AS15-86-11609': 'Cross-sun view before the first Station 6 sample, Irwin at the gnomon',
    'AS15-86-11612': 'After sampling both the floor and the rim of the small crater (samples 15241, 15251)',
    'AS15-85-11501': 'Down-sun view before the second Station 6 sample (samples 15290-15295)',
    'AS15-85-11502': 'Down-sun stereo pair before the second Station 6 sample',
    'AS15-86-11618': 'Locator view from the second Station 6 sample to the rover, the North Complex beyond',
    'AS15-85-11503': 'Down-sun view before the third Station 6 sample',
    'AS15-86-11623': 'Cross-sun view after the third Station 6 sample, Irwin holding the bag',
    'AS15-86-11626': 'Close-up of the little crater a rolling rock dug before it stopped (fourth Station 6 sample)',
    'AS15-85-11515': 'Station 6 Jim\'s Second Pan, frame 9 of 16: up-sun, the rover parked on the steep slope',
    'AS15-86-11633': 'Into the 10 m crater below the rover at Station 6',
    'AS15-86-11634': 'Stereo pair into the 10 m crater; Scott will break the block in the middle',
    'AS15-86-11635': 'Cross-sun view before the crater samples, from the crater’s level north rim',
    'AS15-86-11638': 'Cross-sun view of the rock Scott broke with the hammer in the Station 6 crater',
    'AS15-86-11641': 'Cross-sun view before the trench on the upslope rim of the Station 6 crater',
    'AS15-85-11525': 'Down-sun view before the trench and core on the crater rim, Mount Hadley beyond',
    'AS15-86-11647': 'Cross-sun view before the core on the north rim of the Station 6 crater',
    'AS15-86-11649': 'Irwin pushes the single core in by hand',
    'AS15-86-11652': 'Deep bootprints in the soft rim of the Station 6 crater',
    'AS15-84-11313': '500 mm telephoto view: a vertical strip down Mount Hadley',
    'AS15-84-11314': '500 mm telephoto view: a vertical strip down Mount Hadley',
    'AS15-84-11317': '500 mm telephoto view of the summit of the ‘leading edge’ hill in the Swann Range',
    'AS15-84-11335': '500 mm telephoto view toward Hadley Rille, the last of the series to the north-west',
    # Station 6a
    'AS15-86-11658': 'Across the top of the green boulder, the tongs on it; Irwin kneels by the rover',
    'AS15-86-11659': 'Stereo pair across the top of the green boulder, Irwin by the rover',
    'AS15-86-11660': 'The green boulder after sampling',
    'AS15-86-11661': 'The green boulder after sampling, the tongs in the debris on top',
    'AS15-90-12199': 'Stereo pair of the green boulder; Hadley Rille and Hill 305 beyond',
    'AS15-90-12200': 'Stereo pair of the green boulder; Hadley Rille and Hill 305 beyond',
    # Station 7
    'AS15-90-12201': 'Station 7 Pan, frame 1 of 22: the big boulder they sampled before leaving',
    'AS15-90-12213': 'Station 7 Pan, frame 13 of 22: the rover tracks down from Station 6a',
    'AS15-90-12217': 'Station 7 Pan, frame 17 of 22: the tools on the back of the rover, the seats and hand controller beyond',
    'AS15-90-12221': 'Station 7 Pan, frame 21 of 22: the Station 7 boulder',
    'AS15-86-11662': 'Cross-sun view before the first Station 7 sample',
    'AS15-86-11663': 'Cross-sun stereo pair before the first Station 7 sample',
    'AS15-90-12223': 'Down-sun view of the first Station 7 sample, Scott taking his cross-sun views',
    'AS15-90-12224': 'Down-sun stereo pair of the first Station 7 sample, Scott with the tongs',
    'AS15-86-11664': 'After the first Station 7 sample: a rock or glass left in the hole',
    'AS15-86-11665': 'The hole after Irwin took the rock out',
    'AS15-86-11666': 'Cross-sun view before the second Station 7 sample',
    'AS15-90-12225': 'Down-sun view before the second Station 7 sample',
    'AS15-90-12226': 'Down-sun stereo pair before the second Station 7 sample',
    'AS15-86-11668': 'After the second Station 7 sample',
    'AS15-86-11670': 'Cross-sun view of the Genesis Rock before it was picked up',
    'AS15-90-12227': 'Down-sun view of the Genesis Rock, the white rock on its pedestal, Scott by the gnomon',
    'AS15-90-12228': 'Second down-sun view of the Genesis Rock site, the Station 7 boulder beyond',
    'AS15-86-11672': 'Cross-sun view after the Genesis Rock was collected',
    'AS15-86-11673': 'Irwin after taking the Genesis Rock’s pedestal apart',
    'AS15-86-11675': 'Cross-sun view before the fourth Station 7 sample',
    'AS15-86-11676': 'Cross-sun stereo pair before the fourth Station 7 sample',
    'AS15-90-12229': 'Down-sun view before the fourth Station 7 sample',
    'AS15-86-11679': 'Cross-sun stereo pair: a pair of elongated rocks',
    'AS15-86-11680': 'The same rocks after Scott dug out a buried one',
    'AS15-86-11681': 'Cross-sun view after sampling a glass-coated breccia',
    'AS15-86-11682': 'The gnomon on the north side of the Station 7 boulder',
    'AS15-86-11683': 'Stereo pair: the gnomon by the Station 7 boulder',
    'AS15-86-11684': 'Down-sun view of the Station 7 boulder’s large light-coloured clasts',
    'AS15-86-11685': 'The Station 7 boulder, walking round it',
    'AS15-86-11688': 'Along the west side of the Station 7 boulder',
    'AS15-86-11689': 'Cross-sun stereo pair of the Station 7 boulder',
    'AS15-86-11690': 'Close-up before Scott’s sample beside the Station 7 boulder',
    'AS15-86-11693': 'Across the top of the Station 7 boulder toward the gnomon',
    'AS15-90-12233': 'After the rake sample: Scott checks the tongs Irwin stepped on; Spur behind',
    'AS15-90-12235': 'Scott points with his foot at the next sample, a large breccia (sample 15459)',
    'AS15-90-12236': 'Scott points with his foot at the next sample, a large breccia (sample 15459)',
    # Station 4
    'AS15-87-11759': 'Cross-sun view before the first Station 4 sample',
    'AS15-87-11760': 'Cross-sun stereo pair before the first Station 4 sample',
    'AS15-87-11761': 'Down-sun view before the first Station 4 sample',
    'AS15-87-11762': 'After the first Station 4 sample; the large rock by the gnomon is next',
    'AS15-87-11763': 'Locator view to the horizon from the first Station 4 sample',
    'AS15-87-11764': 'After collecting the large rock by the gnomon',
    'AS15-87-11765': 'Cross-sun view of the large vesicular boulder at Station 4',
    'AS15-87-11766': 'The upper part of the Station 4 boulder',
    'AS15-87-11775': 'The base of the Station 4 boulder',
    'AS15-87-11776': 'The base of the Station 4 boulder',
    'AS15-87-11777': 'The soil banked at the base of the Station 4 boulder',
    'AS15-87-11778': 'The south-south-west face of the Station 4 boulder',
    'AS15-87-11779': 'Stereo pair of the south-south-west face of the Station 4 boulder',
    'AS15-87-11780': 'From Scott’s seat as they leave Station 4, a dust smudge on the lens',
    # Station 8 and the deep core
    'AS15-92-12420': 'Dave\'s Station 8 Pan, frame 1 of 19: toward the central station, the drill in front',
    'AS15-92-12424': 'Dave\'s Station 8 Pan, frame 5 of 19: Irwin digging the trench, Mount Hadley beyond',
    'AS15-92-12436': 'Dave\'s Station 8 Pan, frame 17 of 19: the rover’s TV camera watching Irwin',
    'AS15-92-12443': 'Down-sun view of the trench after Irwin pushed the penetrometer in beside it',
    'AS15-88-11878': 'EVA-3 ALSEP Pan No. 1, frame 1 of 4: toward the magnetometer',
    'AS15-82-11047': 'EVA-3 ALSEP Pan #2, frame 1 of 18: the drill-stem rack, blurred',
    # Station 9
    'AS15-82-11066': 'Station 9 Pan, frame 1 of 27: from the north rim of a fresh 15 m crater',
    'AS15-82-11082': 'Station 9 Pan, frame 17 of 27: the mound of soil breccia blocks in the crater',
    'AS15-82-11090': 'Station 9 Pan, frame 25 of 27: Irwin at the rover, Bennett Hill beyond',
    'AS15-82-11093': 'Cross-sun view before the first Station 9 sample',
    'AS15-82-11094': 'Cross-sun stereo pair before the first Station 9 sample',
    'AS15-82-11095': 'The bench inside the Station 9 crater',
    'AS15-82-11096': 'The bench inside the Station 9 crater',
    'AS15-82-11097': 'The bench inside the Station 9 crater',
    'AS15-82-11098': 'Cross-sun view before a Station 9 sample',
    'AS15-82-11099': 'Cross-sun stereo pair before a Station 9 sample',
    'AS15-82-11101': 'Cross-sun view before the rock with slickensides',
    'AS15-82-11102': 'Cross-sun view before the rock with slickensides',
    'AS15-82-11103': 'After turning the rock with slickensides',
    'AS15-82-11104': 'The overturned rock with slickensides',
    'AS15-82-11105': 'Cross-sun view before the "big one", Irwin’s shadow across the top',
    'AS15-82-11106': 'Cross-sun stereo pair before the "big one"',
    'AS15-82-11107': 'Down-sun view of the "big one"; Irwin readies a bag',
    # Station 9a
    'AS15-82-11114': 'Station 9a Pan, frame 5 of 18 — Hadley Rille',
    'AS15-82-11118': 'Station 9a Pan, frame 9 of 18 — Hadley Rille',
    'AS15-82-11126': 'Station 9a Pan, frame 17 of 18: a flat boulder with horizontal layers',
    'AS15-82-11128': 'Down-sun view before samples 15528 and 15529, a vesicular basalt',
    'AS15-82-11129': 'Locator view to the rover; Scott studies the rille’s far wall through the 500 mm',
    'AS15-82-11130': 'Close-up of the flat layered rock’s frothy, vesicular top',
    'AS15-82-11131': 'Cross-sun view of the flat layered rock at the rille’s edge',
    'AS15-82-11135': 'Cross-sun view from the north-west, the rover beyond',
    'AS15-82-11138': 'Down-sun view before sampling the basalt outcrops below the rover',
    'AS15-82-11139': 'Cross-sun view before sampling, a shallow trough in front of Scott',
    'AS15-82-11140': 'Scott breaks a chip off a basalt boulder with the hammer at the rille’s edge',
    'AS15-82-11147': 'Locator view to the south, St George on the right',
    'AS15-82-11154': 'After the rake sample at Station 9a',
    'AS15-82-11155': 'Stereo pair after the rake sample at Station 9a',
    'AS15-82-11159': 'Locator view: Hadley Rille beyond the gnomon, Bennett Hill on the horizon',
    'AS15-82-11162': 'The Station 9a double core, driven in',
    'AS15-82-11163': 'The core hole after the tubes were pulled out',
    'AS15-82-11164': 'Before collecting Great Scott, a 9.6 kg basalt and the largest Apollo 15 sample (15555)',
    'AS15-89-12046': '500 mm telephoto view: a vertical strip down the far wall of Hadley Rille',
    'AS15-89-12049': '500 mm telephoto view: a vertical strip down the far wall of Hadley Rille',
    'AS15-89-12053': '500 mm telephoto view: a vertical strip down the far wall of Hadley Rille',
    'AS15-89-12086': '500 mm telephoto view of a debris-filled crater on the rille’s far wall',
    # Station 10
    'AS15-82-11169': 'Station 10 Jim\'s Pan, frame 5 of 20: the rover',
    'AS15-89-12101': '500 mm telephoto strip along the top of the rille’s far wall',
    'AS15-89-12105': '500 mm telephoto strip along the top of the rille’s far wall',
    'AS15-89-12108': '500 mm telephoto strip along the top of the rille’s far wall',
    'AS15-89-12109': '500 mm telephoto strip along the top of the rille’s far wall',
    'AS15-89-12113': '500 mm telephoto strip along the top of the rille’s far wall',
    'AS15-89-12117': '500 mm telephoto view of the rille’s far wall, farther south',
    'AS15-89-12119': '500 mm telephoto view of the rille’s far wall, farther south',
    'AS15-89-12121': '500 mm telephoto view of the rille’s far wall, farther south',
    'AS15-89-12135': '500 mm telephoto view of the crater in the rille’s far wall',
    'AS15-89-12139': '500 mm telephoto view: a vertical strip through the crater in the far wall',
    'AS15-89-12142': '500 mm telephoto view: a vertical strip through the crater in the far wall',
    'AS15-89-12143': '500 mm telephoto view of the top of the talus slope in Hadley Rille',
    'AS15-89-12147': '500 mm telephoto view of Trophy Point across Hadley Rille',
    'AS15-89-12153': '500 mm telephoto view: a vertical strip down the far wall',
    'AS15-89-12155': '500 mm telephoto view: a vertical strip down the far wall',
    'AS15-89-12159': '500 mm telephoto view: a vertical strip down the far wall',
    'AS15-89-12160': '500 mm telephoto view south, down the slope into Hadley Rille',
    'AS15-82-11185': 'Stereo pair of the Station 10 boulder, its big vesicles',
    'AS15-82-11186': 'Stereo pair of the Station 10 boulder, its big vesicles',
    'AS15-82-11187': 'Down-sun view of another large rock north of the Station 10 boulder',
    'AS15-82-11191': 'Irwin on the rover at Station 10',
    # VIP site
    'AS15-88-11891': 'The rover at the VIP site, parked for the TV camera to watch the lift-off',
    'AS15-88-11892': 'Stereo pair of the rover at the VIP site',
    'AS15-88-11893': 'The Fallen Astronaut figurine and the card of names Scott left by the rover',
    'AS15-88-11894': 'The memorial to the astronauts and cosmonauts who had died, at the rover’s last parking place',
    'AS15-88-11895': 'VIP Site Pan, frame 1 of 31: the LM, the ALSEP beyond',
    'AS15-88-11899': 'VIP Site Pan, frame 5 of 31: the front of the rover',
    'AS15-88-11903': 'VIP Site Pan, frame 9 of 31: the memorial, Mount Hadley beyond',
    'AS15-88-11926': 'The memorial at the VIP site',
    'AS15-88-11927': 'The memorial at the VIP site',
}

# Photos per stop in the browser.
BUDGET = {
    'eva1_lm': 50, 'eva1_stn1': 30, 'eva1_stn2': 45, 'eva1_seatbelt': 15, 'eva1_alsep': 40,
    'eva2_stn6': 50, 'eva2_stn6a': 35, 'eva2_stn7': 40, 'eva2_stn4': 25, 'eva2_stn8': 40,
    'eva3_stn9': 35, 'eva3_stn9a': 50, 'eva3_stn10': 40, 'eva3_vip': 25,
}
