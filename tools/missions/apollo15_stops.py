"""Apollo 15 stops, traverse and objectives: the tables for tools/apollo_stops.py.

Usage: python3 -I tools/apollo_stops.py apollo15 [--check]

Which stops
-----------
From the Apollo Lunar Surface Journal (apollojournals.org/alsj/a15/, index a15.html
and the station pages): EVA 1 drove south along the rille's rim to Station 1 at Elbow,
up onto Hadley Delta for Station 2 near St George, and back (Station 3 was dropped at
123:20:51, "We're going to eliminate Station 3"); on the way home Scott stopped for a
vesicular basalt he had seen (123:42:50, the "seatbelt basalt"); then the ALSEP was
laid out. EVA 2: Stations 6 and 6a high on Hadley Delta, 7 at Spur crater (the Genesis
Rock), 4 at Dune crater on the way back, then Station 8 beside the ALSEP (the deep
core and the trench). EVA 3: the core was pulled out at the drill site, then Stations
9 (a fresh crater near Scarp crater), 9a (Hadley Rille) and 10 (Rim crater, at the
rille's edge); the North Complex stations were cancelled. Last, Scott parked the
rover east of the LM for the TV to film the lift-off ("VIP site").

Where the numbers come from
---------------------------
Hardware (LM, ALSEP central station, the rover's last parking spot): LROC's
anthropogenic-objects table (Wagner et al. 2017; PDS LROLRC_2001 EXTRAS/SHAPEFILE),
unshifted: in the 0.5 m orthophoto the descent stage lies ~1.5 m east of the table
point and the parked rover's shadow on its point (CLAUDE.md "Apollo 15 terrain").

Stations, three ways (see `confirm` per stop):
  * Stations 9, 9a and 10 (measured): the ALSJ's labelled detail of LROC image
    M111571816R (a15-091030M111571816R-Sta9-9a-10lbl.jpg, the same 2009 orbit pair as
    our DTM) was matched to our 0.5 m orthophoto by normalised cross-correlation
    (patches of 100 m round each label, 0.50-0.86 against a second peak of 0.32-0.64,
    consistent within ~3 m over image scales 0.53-0.56 m/px and rotations 0-1 deg); the
    labelled "approx. LRV parking" (9, 9a) and "approx. Sta. 10 pan loc." were read
    off the match. Rover tracks still lead to the Station 9 spot in our orthophoto.
  * Stations 1, 2, 4, 6, 6a, 7 and the seatbelt-basalt stop (from published maps):
    Ken Rattee's EVA-2 traverse map in the ALSJ (a15eva2trv.jpg: estimated actual
    positions, routes, and the EVA-1/3 station circles of its base photo) was
    registered to a hillshade of our DTM lit like its base photo (sun from the east,
    12 deg up) by masked template matching of 70 patches: similarity, 43 inliers,
    5.4 m RMS (MAP_AFFINE below). The LPI traverse map (a15_lpi_trvrsmap.gif,
    same base, 360 inliers, 6.7 m RMS) gives the same stations within 15-35 m.
    Check on the EVA-3 stops: the maps' circles fall 5-50 m from the LROC-measured
    positions, so the map stations are good to about +-50 m. Then on our orthophoto
    and DTM: Station 1 is on the east rim of Elbow (the DTM's rim 216 m east of the
    crater's centre, 20 m from the map); Station 4 on Dune's south rim; Station 7 is
    moved onto the north rim of Spur (a 85 m crater, its centre 100 m south of the
    map's symbol, which stands where the rover approached). Station 2, 6, 6a and the
    seatbelt stop have nothing identifiable: map positions (6 lies in the 5 m DTM
    and 1.2 m image band). Station 6a is then moved 35 m downslope: the map point
    is on a ~20 deg slope that the autopilot's grid blocks (cells steeper than
    0.75 x SLOPE_FADE, 18.6 deg); 15-25 m north it plans but the rover stalls,
    and 35 m north is the nearest point it drives to from Stations 6 and 7
    (Node simulation of the autopilot and controller).
  * Station 8 (probable): the deep-core drill site was "near BS.6/73.0" on the
    journal's map grid (a15.trvsta9.html), ~25 m east of the central station; our
    orthophoto shows a dark trampled patch crossed by tracks there.
The LRV navigation readouts (bearing and range to the LM; for EVA 3 to the drill
site, where the nav was reset) are kept per stop and printed as residuals by
--check: against the placed stations they agree within 2 deg in bearing and 0.25
km in range (Station 4: 0.23 km short), which checks the placements to that level;
nothing is placed from a readout alone.

Traverse: EVA 2 follows Rattee's map (blue outbound, red inbound, digitised by hand
from the map at its 3.55 m/px) through MAP_AFFINE, rubber-sheeted onto the stops;
EVA 1 and 3 are the readouts called out between stops, rubber-sheeted like Apollo
17's. Single tracks are resolved in the orthophoto only near the LM and at Station 9.
"""

ALSJ = 'Apollo Lunar Surface Journal (apollojournals.org/alsj/a15/)'
WAGNER = 'LROC anthropogenic objects, Wagner et al. 2017 (doi:10.1016/j.icarus.2016.05.011)'
RATTEE = 'K. Rattee, Apollo 15 EVA-2 traverse map (ALSJ a15eva2trv.jpg)'
LPI = 'LPI Apollo 15 traverse map (ALSJ a15_lpi_trvrsmap.gif)'
LROCLBL = 'ALSJ labelled LROC detail a15-091030M111571816R-Sta9-9a-10lbl.jpg'

# Rattee's map px (u, v) -> world (x, z): x = a u + b v + c, z = d u + e v + f
MAP_AFFINE = (3.55469, -0.00519, 454.12, 0.00519, 3.55469, 792.21)


def define(ctx):
    def mp(u, v):
        a = MAP_AFFINE
        return (a[0] * u + a[1] * v + a[2], a[3] * u + a[4] * v + a[5])

    LM = ctx.ll2w(3.6333, 26.13239)        # A15_LM
    ALSEP = ctx.ll2w(3.62991, 26.13406)    # A15_ALSEP (central station)
    LRV = ctx.ll2w(3.63803, 26.13174)      # A15_LRV (last parking spot)
    DRILL = (3515.0, 1495.0)               # Station 8: deep-core drill site (trampled patch)

    STOPS = [
        dict(id='eva1_lm', eva=1, label='Lunar module Falcon', time='EVA 1',
             note='Falcon, where Scott and Irwin landed on 30 July 1971 on the mare plain about 2 km east of Hadley Rille; its descent stage still stands there.',
             pos=LM, confirm='table point (agrees with the descent stage and its shadow in the orthophoto within ~1.5 m)',
             readout=None, sources=[WAGNER]),
        dict(id='eva1_stn1', eva=1, label='Elbow', time='EVA 1 · Station 1',
             note='The first stop, on the east rim of Elbow, a crater where Hadley Rille bends west: mare basalts and the first rake samples.',
             pos=(2862.0, 4622.0),
             confirm='map + DTM: east rim of Elbow (rim in the DTM 216 m east of the crater centre), 20 m from the station on the LPI and Rattee maps; journal: "virtually on the eastern rim of Elbow"',
             readout=(11, 3.2, '122:11:11'), sources=[ALSJ + ' a15.elbowtrv.html, a15.elbow.html', LPI, RATTEE]),
        dict(id='eva1_stn2', eva=1, label='St George', time='EVA 1 · Station 2',
             note='On the lower slope of Hadley Delta below the rim of the big crater St George: a boulder and soils of the Apennine Front.',
             pos=(2366.0, 5214.0),
             confirm='map alone (+-50 m): the station circle on the LPI and Rattee maps (they agree within 5 m); nothing identifiable in the orthophoto',
             readout=(17, 3.9, '122:35:40'), sources=[ALSJ + ' a15.trvsta2.html, a15.sta2.html', LPI, RATTEE]),
        dict(id='eva1_seatbelt', eva=1, label='Seatbelt basalt', time='EVA 1',
             note='Driving home, Scott stopped, saying he had to fix his seat belt, to pick up a vesicular basalt he had spotted: sample 15016, the “seatbelt basalt”.',
             pos=(3136.0, 3406.0),
             confirm='map alone (+-50 m): the circle on the return route on the LPI and Rattee maps (they agree within 25 m)',
             readout=None, sources=[ALSJ + ' a15.trvlm1.html', LPI, RATTEE]),
        dict(id='eva1_alsep', eva=1, label='ALSEP', time='EVA 1',
             note='The surface experiments package, laid out north-west of the LM at the end of the first moonwalk; its laser reflector still answers ranging from Earth.',
             pos=ALSEP, confirm='table point (central station; the trampled ground of the ALSEP site in the orthophoto)',
             readout=None, sources=[WAGNER]),
        dict(id='eva2_stn6', eva=2, label='Hadley Delta', time='EVA 2 · Station 6',
             note='The highest stop, 5 km out on the flank of Hadley Delta: soils and fragments round a small fresh crater, the LM visible far below.',
             pos=mp(1237, 1528),
             confirm='map alone (+-50 m): Rattee\'s estimated actual position (in the 5 m DTM / 1.2 m image band; nothing identifiable)',
             readout=(343, 5.0, '143:54:03'), sources=[ALSJ + ' a15.trvsta6.html, a15.sta6abv.html', RATTEE]),
        dict(id='eva2_stn6a', eva=2, label='Green boulder', time='EVA 2 · Station 6a',
             note='A short drive along the slope to a breccia boulder that looked green to the crew; the colour came from green volcanic glass beads.',
             pos=(mp(1160, 1535)[0], mp(1160, 1535)[1] - 35.0),
             confirm='map alone (+-50 m): Rattee\'s estimated actual position, moved 35 m north (downslope) to the nearest point the rover can drive to from Stations 6 and 7: the map point lies on a ~20 deg slope, steeper than the autopilot\'s 18.6 deg grid limit, and 15-25 m north the rover still stalls on the slope',
             readout=(347, 5.0, '145:01:51'), sources=[ALSJ + ' a15.trvsta6a.html, a15.sta6a.html', RATTEE]),
        dict(id='eva2_stn7', eva=2, label='Spur crater', time='EVA 2 · Station 7',
             note='On the rim of Spur crater the crew found a white anorthosite, sample 15415, about 4 billion years old: the “Genesis Rock”.',
             pos=(4487.0, 6056.0),
             confirm='image + map: north rim of Spur (an 85 m crater in the orthophoto and DTM, centre ~(4485, 6098)); Rattee\'s symbol is 50 m farther north, the LPI map\'s 35 m',
             readout=(349, 4.7, '145:26:46'), sources=[ALSJ + ' a15.spur.html', RATTEE, LPI]),
        dict(id='eva2_stn4', eva=2, label='Dune crater', time='EVA 2 · Station 4',
             note='A stop on the way home on the south rim of Dune, a crater nearly half a kilometre across, for the mare basalt blocks it threw out.',
             pos=(4338.0, 4612.0),
             confirm='map + image: on Dune\'s south rim as on the Rattee and LPI maps (they agree within 20 m); the journal: 40 m south of where Dune\'s rim meets a younger 100 m crater',
             readout=(347, 3.4, '146:29:01'), sources=[ALSJ + ' a15.trvsta4.html', RATTEE, LPI]),
        dict(id='eva2_stn8', eva=2, label='Station 8 — deep core', time='EVA 2 · Station 8',
             note='The “dreaded Station 8” beside the ALSEP: Scott drilled the 2.4 m deep core, Irwin dug a trench for soil mechanics.',
             pos=DRILL,
             confirm='image (probable): a dark trampled patch crossed by tracks ~25 m east-south-east of the central station, 13 m from the journal\'s grid estimate of the drill site (BS.6/73.0)',
             readout=None, sources=[ALSJ + ' a15.sta8.html, a15.trvsta9.html']),
        dict(id='eva3_stn9', eva=3, label='Scarp crater', time='EVA 3 · Station 9',
             note='A small fresh crater on the plain near Scarp crater, where the crew sampled soil welded into rock by the impact: “instant rock”.',
             pos=(1895.5, 1580.0),
             confirm='image: ALSJ labelled LROC detail matched to the orthophoto (NCC 0.84); "approx. LRV parking", just west of the fresh crater, with rover tracks leading to it',
             readout=(88, 1.6, '165:01:59'), sources=[ALSJ + ' a15.trvsta9.html, a15.sta9.html', LROCLBL]),
        dict(id='eva3_stn9a', eva=3, label='Hadley Rille', time='EVA 3 · Station 9a',
             note='At the edge of Hadley Rille: layered bedrock in the far wall, the 9.6 kg basalt “Great Scott”, and long-lens photographs across the rille.',
             pos=(1704.5, 1585.0),
             confirm='image: ALSJ labelled LROC detail matched to the orthophoto (NCC 0.59); "approx. LRV parking" beside a boulder at the rille\'s edge',
             readout=(88, 1.8, '165:22:09'), sources=[ALSJ + ' a15.rille.html', LROCLBL]),
        dict(id='eva3_stn10', eva=3, label='Rim crater', time='EVA 3 · Station 10',
             note='The last stop, on the north rim of Rim crater at the rille\'s edge, for stereo photographs of the far wall.',
             pos=(1556.0, 1401.0),
             confirm='image: ALSJ labelled LROC detail matched to the orthophoto (NCC 0.52); "approx. Sta. 10 pan loc." on the north rim of Rim crater',
             readout=(93, 2.0, '166:16:50'), sources=[ALSJ + ' a15.sta10.html', LROCLBL]),
        dict(id='eva3_vip', eva=3, label='VIP site', time='EVA 3',
             note='Where Scott parked the rover for the last time, east of the LM, so its TV camera could film Falcon\'s lift-off.',
             pos=LRV, confirm='image: the parked rover and its shadow on the table point', readout=None, sources=[WAGNER]),
    ]

    OBJECTIVES = [
        ('eva1_stn1', 'Elbow, at the bend of the rille', 'Drive south along Hadley Rille\'s rim to Station 1 at Elbow crater.'),
        ('eva1_stn2', 'Up onto Hadley Delta', 'Station 2 near St George crater, the first samples of the Apennine Front.'),
        ('eva1_alsep', 'Deploy the ALSEP', 'Lay out the surface experiments north-west of the LM, heat-flow drilling included.'),
        ('eva2_stn6', 'High on the Apennine Front', 'Station 6, 5 km from the LM on the slope of Hadley Delta.'),
        ('eva2_stn7', 'The Genesis Rock', 'Spur crater, where the crew found sample 15415, a piece of the Moon\'s early crust.'),
        ('eva2_stn4', 'Dune crater', 'Station 4 on the rim of Dune on the way back.'),
        ('eva2_stn8', 'The deep core', 'Station 8 by the ALSEP: drill the 2.4 m core and dig the trench.'),
        ('eva3_stn9a', 'Hadley Rille', 'Station 9a at the rille\'s edge, looking across to the layered far wall.'),
        ('eva3_stn10', 'Rim crater', 'Stereo photographs of the rille from Station 10.'),
        ('eva3_vip', 'Park the rover at the VIP site', 'Leave the rover east of the LM, where its camera filmed Falcon\'s lift-off.'),
    ]

    # Readouts called out between stops (bearing, range km), from the ALSJ (GET in the comments)
    LEGS = [
        ('eva1', ['eva1_lm', 'eva1_stn1'], [(39, 1.1), (36, 1.7), (18, 2.3)]),  # 121:52:54, 121:57:14, 122:03:51
        ('eva1', ['eva1_stn1', 'eva1_stn2'], []),
        ('eva1', ['eva1_stn2', 'eva1_seatbelt'], [(11, 3.3)]),  # 123:33:04
        ('eva1', ['eva1_seatbelt', 'eva1_lm'], [(13, 1.6), (34, 0.2)]),  # 123:49:31, 123:58:14
        ('eva1', ['eva1_lm', 'eva1_alsep', 'eva1_lm'], []),
        ('eva2', ['eva1_lm', 'eva2_stn6'], 'OUT'),
        ('eva2', ['eva2_stn6', 'eva2_stn6a'], 'S6_6A'),
        ('eva2', ['eva2_stn6a', 'eva2_stn7'], 'S6A_7'),
        ('eva2', ['eva2_stn7', 'eva2_stn4'], 'S7_4'),
        ('eva2', ['eva2_stn4', 'eva1_lm'], 'S4_LM'),
        ('eva2', ['eva1_lm', 'eva2_stn8'], []),
        ('eva3', ['eva1_lm', 'eva2_stn8'], []),
        ('eva3', ['eva2_stn8', 'eva3_stn9'], [(110, 0.2), (113, 0.6), (89, 1.4), (87, 1.5)]),  # 164:49:36-165:00:10
        ('eva3', ['eva3_stn9', 'eva3_stn9a'], []),
        ('eva3', ['eva3_stn9a', 'eva3_stn10'], []),
        ('eva3', ['eva3_stn10', 'eva1_lm'], [(97, 1.4), (96, 0.5)]),  # 166:33:50, 166:39:36
        ('eva3', ['eva1_lm', 'eva3_vip'], []),
    ]

    # Rattee's EVA-2 routes, map px, digitised from a15eva2trv.jpg (1359 x 2080)
    src = 'Rattee EVA-2 map route (ALSJ) fitted to the stops'
    ROUTES = {
        'OUT': [(873, 205), (860, 260), (900, 380), (960, 470), (1035, 545), (1060, 590), (1075, 680), (1085, 780),
                (1082, 880), (1088, 965), (1060, 975), (1040, 1010), (1045, 1050), (1068, 1080), (1075, 1120),
                (1090, 1220), (1100, 1290), (1125, 1370), (1158, 1445), (1175, 1470), (1210, 1490), (1237, 1528)],
        'S6_6A': [(1237, 1528), (1200, 1532), (1160, 1535)],
        'S6A_7': [(1160, 1535), (1150, 1505), (1140, 1465)],
        'S7_4': [(1140, 1465), (1132, 1440), (1120, 1380), (1105, 1300), (1090, 1220), (1075, 1150), (1080, 1110),
                 (1093, 1075)],
        'S4_LM': [(1093, 1075), (1070, 1075), (1045, 1055), (1040, 1010), (1030, 930), (1028, 880), (1060, 800),
                  (1045, 740), (1035, 700), (1060, 600), (1035, 550), (960, 475), (905, 385), (860, 260), (873, 205)],
    }
    ROUTES = {k: dict(points=v, fit='affine', affine=MAP_AFFINE, source=src) for k, v in ROUTES.items()}

    NAMES = dict(
        waypoints='apollo15_stops',
        waypoints_note='Generated by tools/apollo_stops.py from tools/missions/apollo15_stops.py, where the sources and '
                       'the placement methods are documented; each stop\'s "position" says how it was placed. '
                       'sol = EVA number. Positions are on the LROC orthophoto (lon/lat in the IAU Moon sphere, '
                       'equirectangular, standard parallel 26 deg as in terrain/meta.json).',
        traverse='apollo15_traverse',
        traverse_note='Generated by tools/apollo_stops.py: the LRV route per EVA, EVA 2 from Ken Rattee\'s traverse map '
                      '(ALSJ) registered to the DTM, EVA 1 and 3 from the crew\'s navigation readouts fitted to the stops. '
                      'Good to some tens of metres, not to the tracks.',
    )
    REFS = {1: (LM, 'LM'), 2: (LM, 'LM'), 3: (DRILL, 'drill site (the nav was reset there for EVA 3)')}
    return dict(STOPS=STOPS, REFS=REFS, OBJECTIVES=OBJECTIVES, LEGS=LEGS, ROUTES=ROUTES, NAMES=NAMES)
