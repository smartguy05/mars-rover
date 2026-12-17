"""Apollo 16 stops, traverse and objectives: the tables for tools/apollo_stops.py.

Usage: python3 -I tools/apollo_stops.py apollo16 [--check]

Which stops
-----------
From the Apollo Lunar Surface Journal (apollojournals.org/alsj/a16/, index a16.html and
the station pages). EVA 1: the ALSEP west of the LM (the heat-flow experiment was lost
when John Young caught its cable, 121:44; the deep core and the thumper/geophone line
followed), then west to Station 1 at Plum crater on the rim of Flag (Big Muley, sample
61016) and Station 2 at Buster crater (pan from the rim of Spook); on the way home the
Grand Prix (124:52:30, "We need to stop out here for the Grand Prix": Charlie Duke filmed
John driving the rover), then back past the ALSEP to the LM. EVA 2: south up Stone
Mountain to Station 4 at the Cinco craters, down to Stations 5 and 6 on its slope,
west to Station 8 on a ray of South Ray crater and Station 9, then Station 10 halfway
between the LM and the ALSEP ("the Great Sneak" is the drive in between). EVA 3: north
to Station 11 on the rim of North Ray crater and the walk to House Rock, Station 13 at
Shadow Rock on the way back, Station 10 prime near the ALSEP ("about 50 meters to the
northwest of the old 10", 168:46:43), and the VIP site east of the LM. There was no
Station 3 or 7 (both cancelled) and no Station 12.

Where the numbers come from
---------------------------
Hardware: LROC's anthropogenic-objects table (Wagner et al. 2017; PDS LROLRC_2001
EXTRAS/SHAPEFILE). Its LM and ALSEP points are shifted 3.4 m west and 0.75 m north onto
the descent stage seen in the 0.5 m orthophoto (CLAUDE.md "Apollo 16 terrain"); the
table's LRV point (the last parking spot, the VIP site) is used unshifted: it already sits
on the parked rover's dark spot at the end of its tracks, 82 m east of the LM (the
journal: about 80 m).

Stations: Brian McInall's planimetric and traverse photomaps in the ALSJ (2016-2018,
drawn on LROC NAC M175179080LR / M177535538L: the parked LRV to scale, the station
pans, the tracks seen in LROC imagery and the 16 mm footage) were registered to our
data by masked patch normalised cross-correlation against a hillshade of our 2 m DTM
lit like each map's base image (sun from the east, 12-20 deg up), with a RANSAC
similarity (residuals 0.9-2.9 m RMS over 23-3347 inliers, map scales 0.24-0.96 m/px).
See `confirm` per stop:
  * Stations 1 and 2 (measured): the LRV symbol on the Station 1 and 2 planimetric
    maps (23 and 23 inliers, 0.9 and 1.3 m RMS). Checked on the DTM: Plum's centre
    comes out within 4 m of the map's, Buster's and Spook's rims fit.
  * Stations 4, 5, 6, 8 and 9 (measured): the parked LRV on the traverse maps (and
    the planimetric map at Station 4); two or three maps per station agree within 4-6
    m. At Station 4 a dark trampled patch shows in the orthophoto under the symbol.
    Station 8 is the midpoint of its two parking spots (10 m apart). Station 9 is
    McInall's (BP.05/78.0 on the journal's map grid), not the journal's BP.8/77.7.
  * Station 10 (measured): the Station 9 to 10 traverse map, 30 m east of the 2 m
    boulder by the ALSEP as the journal has it.
  * Station 10 prime (probable, +-10 m): the Preliminary Science Report and the
    journal put it 30 m north of the central station and 10 m north of the boulder;
    a loop of McInall's track lies there. The CapCom's "50 m north-west of the old 10"
    was the plan; this point is 28 m west-north-west of Station 10.
  * Station 11 (probable, +-20 m): a frame of John's Station 11 pan labelled in the
    ALSJ (AS16-4618EVA3lbl.jpg: House Rock, the LRV, Shadow Rock) registered to the
    hillshade, corrected by its residual on House Rock; the Professional Paper 1048
    fig. 13 has the LRV 220 m south-west of House Rock (15 m from it).
  * House Rock (image): the 20 m boulder in the orthophoto (its shadow falls east);
    the stop is on its west side, where the crew sampled.
  * Station 13 (image): Shadow Rock, the boulder seen in the orthophoto where the
    labelled pan frame puts it (6 m), on the lower slope of North Ray; the readout
    344 deg / 0.83 km from House Rock gives a point 50 m south-west.
  * Grand Prix (guess, +-50 m): nothing places it but the journal: the crew saw the
    geophone flags on the way in, the runs were filmed toward the LM, and afterwards
    Duke walked to the LM with the deep-core tubes he had left at the drill site; it
    is put on flat ground between the ALSEP and the LM.
The LRV navigation readouts (bearing and range to the LM) are kept per stop and printed
as residuals by --check: bearings within 3 deg of the placed stations, ranges up to 8 %
long on EVA 2 (Stations 4-6) and within 3 % elsewhere (the Preliminary Science Report's
distances also run ~4 % longer than ours). Station 9's readout is missing (the nav system was
not reporting). Nothing is placed from a readout alone.

Traverse: EVA 2 follows McInall's drawn tracks, extracted from the registered traverse
maps by colour (yellow: seen in the 16 mm footage; white-outlined: visible in LROC) and
joined by a shortest path through the track pixels (small gaps under labels bridged),
LM to Station 4 to 10. They are good to a few metres where the tracks are visible in LROC
and to ~10-20 m elsewhere. EVA 1 and 3 are the readouts called out between stops,
rubber-sheeted onto the stops: good to some tens of metres, not to the tracks.
"""

ALSJ = 'Apollo Lunar Surface Journal (apollojournals.org/alsj/a16/)'
WAGNER = 'LROC anthropogenic objects, Wagner et al. 2017 (doi:10.1016/j.icarus.2016.05.011)'
MCINALL = 'B. McInall, Apollo 16 photomaps (ALSJ)'
PSR = 'Apollo 16 Preliminary Science Report (NASA SP-315), via the ALSJ'
PANLBL = 'ALSJ labelled Station 11 pan frame AS16-4618EVA3lbl.jpg'

# The table's LM/ALSEP points onto the descent stage in the orthophoto (world metres)
SHIFT = (-3.4, -0.75)

# EVA-2 routes, world (x, z) metres: McInall's tracks (see the module doc), simplified to
# 1.5-2 m (Douglas-Peucker)
LM_4 = [
    (3068.8, 6400.3), (3062.8, 6399.3), (3059.8, 6403.3), (3057.8, 6479.3), (3065.8, 6487.3), (3066.8, 6517.3),
    (3083.8, 6561.3), (3096.8, 6628.3), (3108.8, 6640.3), (3119.8, 6662.3), (3120.8, 6675.3), (3137.8, 6693.3),
    (3146.8, 6729.3), (3157.8, 6746.3), (3160.8, 6776.3), (3176.8, 6795.3), (3191.8, 6847.3), (3210.8, 6866.3),
    (3213.8, 6902.3), (3223.8, 6928.3), (3235.8, 6943.3), (3238.8, 6966.3), (3238.8, 7053.3), (3234.8, 7159.3),
    (3240.8, 7165.3), (3240.8, 7169.3), (3275.8, 7206.3), (3276.8, 7220.3), (3285.8, 7231.3), (3285.8, 7270.3),
    (3279.8, 7287.3), (3279.8, 7314.3), (3293.8, 7347.3), (3295.8, 7396.3), (3334.8, 7432.3), (3347.8, 7457.3),
    (3368.8, 7479.3), (3369.8, 7491.3), (3407.8, 7529.3), (3410.8, 7537.3), (3432.8, 7559.3), (3432.8, 7581.3),
    (3424.8, 7597.3), (3424.8, 7613.3), (3427.8, 7619.3), (3424.8, 7682.3), (3409.8, 7716.3), (3403.8, 7748.3),
    (3403.8, 7780.3), (3410.8, 7790.3), (3410.8, 7815.3), (3404.8, 7839.3), (3403.8, 7865.3), (3397.8, 7871.3),
    (3389.8, 7896.3), (3392.8, 7957.3), (3345.8, 7993.3), (3303.8, 8009.3), (3225.8, 8078.3), (3203.8, 8104.3),
    (3203.8, 8140.3), (3207.8, 8159.3), (3225.8, 8182.3), (3228.8, 8190.3), (3230.8, 8240.3), (3237.8, 8257.3),
    (3238.8, 8304.3), (3245.8, 8311.3), (3248.8, 8323.3), (3248.8, 8392.3), (3260.8, 8407.3), (3264.8, 8428.3),
    (3273.8, 8439.3), (3281.8, 8478.3), (3290.8, 8487.3), (3292.8, 8499.3), (3292.8, 8529.3), (3281.8, 8545.3),
    (3281.8, 8562.3), (3287.8, 8587.3), (3287.8, 8617.3), (3295.8, 8636.3), (3294.8, 8690.3), (3305.8, 8720.3),
    (3306.8, 8768.3), (3284.8, 8811.3), (3283.8, 8920.3), (3271.8, 8978.3), (3271.8, 9094.3), (3274.8, 9099.3),
    (3276.8, 9127.3), (3289.8, 9157.3), (3305.8, 9180.3), (3305.8, 9281.3), (3300.8, 9297.3), (3301.8, 9355.3),
    (3297.8, 9367.3), (3297.8, 9388.3), (3309.8, 9406.3), (3309.8, 9459.3), (3320.8, 9498.3), (3323.8, 9538.3),
    (3348.8, 9564.3), (3350.8, 9582.3), (3379.8, 9614.3), (3379.8, 9659.3), (3387.8, 9673.3), (3397.8, 9708.3),
    (3398.8, 9729.3), (3407.8, 9764.3), (3407.8, 9819.3), (3360.8, 9910.3), (3360.8, 9942.3), (3365.8, 9960.3),
    (3362.8, 10025.3), (3373.8, 10047.3), (3381.8, 10087.3), (3399.8, 10122.3), (3402.8, 10159.3),
    (3415.8, 10179.3), (3417.8, 10194.3), (3423.8, 10200.3), (3426.8, 10228.3), (3454.8, 10254.3),
    (3462.8, 10254.3), (3467.8, 10245.3),
]
S4_5 = [
    (3464.5, 10245.7), (3457.5, 10237.7), (3457.5, 10176.7), (3448.5, 10163.7), (3444.5, 10139.7),
    (3436.5, 10129.7), (3436.5, 10096.7), (3423.5, 10081.7), (3418.5, 10070.7), (3417.5, 10015.7),
    (3401.5, 9984.7), (3371.5, 9946.7), (3364.5, 9922.7), (3364.5, 9895.7), (3406.5, 9819.7), (3411.5, 9805.7),
    (3413.5, 9790.7), (3413.5, 9733.7), (3409.5, 9724.7), (3409.5, 9710.7), (3403.5, 9685.7), (3395.5, 9677.7),
]
S5_6 = [
    (3395.9, 9677.5), (3393.9, 9662.5), (3386.9, 9647.5), (3386.9, 9608.5), (3360.9, 9580.5), (3360.9, 9572.5),
    (3354.9, 9566.5), (3354.9, 9559.5), (3335.9, 9540.5), (3330.9, 9497.5), (3302.9, 9469.5), (3285.9, 9440.5),
    (3282.9, 9429.5), (3280.9, 9389.5), (3270.9, 9368.5), (3263.9, 9344.5), (3249.9, 9329.5), (3249.9, 9307.5),
    (3244.9, 9290.5), (3224.9, 9260.5), (3224.9, 9247.5), (3219.9, 9243.5), (3177.9, 9243.5), (3147.9, 9259.5),
    (3134.9, 9263.5), (3121.9, 9273.5),
]
S6_8 = [
    (3122.0, 9273.3), (3106.0, 9284.3), (3090.0, 9284.3), (3054.0, 9247.3), (3051.0, 9237.3), (3031.0, 9218.3),
    (2990.0, 9212.3), (2955.0, 9199.3), (2933.0, 9194.3), (2914.0, 9176.3), (2911.0, 9163.3), (2901.0, 9153.3),
    (2893.0, 9149.3), (2884.0, 9147.3), (2835.0, 9146.3), (2826.0, 9155.3), (2801.0, 9164.3), (2781.0, 9183.3),
    (2762.0, 9196.3), (2650.0, 9310.3), (2640.0, 9330.3), (2621.0, 9349.3), (2613.0, 9352.3), (2601.0, 9352.3),
    (2584.0, 9335.3), (2573.0, 9329.3), (2558.0, 9314.3), (2553.0, 9314.3), (2541.0, 9302.3), (2531.0, 9287.3),
    (2519.0, 9275.3), (2511.0, 9260.3), (2480.0, 9230.3), (2451.0, 9212.3), (2433.0, 9208.3), (2413.0, 9188.3),
    (2391.0, 9173.3), (2381.0, 9173.3),
]
S8_9 = [
    (2377.4, 9172.3), (2376.4, 9174.3), (2380.4, 9178.3), (2387.4, 9177.3), (2395.4, 9168.3), (2395.4, 9162.3),
    (2413.4, 9134.3), (2431.4, 9112.3), (2436.4, 9067.3), (2436.4, 9020.3), (2448.4, 9003.3), (2454.4, 8974.3),
    (2463.4, 8957.3), (2468.4, 8941.3), (2478.4, 8925.3), (2478.4, 8912.3), (2520.4, 8871.3), (2520.4, 8856.3),
    (2529.4, 8847.3), (2537.4, 8845.3), (2554.4, 8828.3), (2564.4, 8826.3),
]
S9_10 = [
    (2563.9, 8826.9), (2568.9, 8825.9), (2569.9, 8752.9), (2586.9, 8730.9), (2594.9, 8714.9), (2595.9, 8680.9),
    (2584.9, 8667.9), (2579.9, 8626.9), (2562.9, 8595.9), (2562.9, 8581.9), (2566.9, 8574.9), (2566.9, 8556.9),
    (2556.9, 8502.9), (2554.9, 8414.9), (2559.9, 8403.9), (2560.9, 8392.9), (2575.9, 8369.9), (2576.9, 8353.9),
    (2579.9, 8344.9), (2593.9, 8318.9), (2595.9, 8310.9), (2620.9, 8284.9), (2624.9, 8266.9), (2635.9, 8246.9),
    (2639.9, 8222.9), (2639.9, 8170.9), (2650.9, 8152.9), (2655.9, 8124.9), (2664.9, 8108.9), (2667.9, 8085.9),
    (2674.9, 8062.9), (2675.9, 8035.9), (2681.9, 8019.9), (2681.9, 8004.9), (2671.9, 7987.9), (2671.9, 7970.9),
    (2682.9, 7959.9), (2690.9, 7943.9), (2690.9, 7905.9), (2681.9, 7896.9), (2678.9, 7889.9), (2664.9, 7839.9),
    (2662.9, 7704.9), (2669.9, 7698.9), (2678.9, 7698.9), (2689.9, 7686.9), (2689.9, 7652.9), (2694.9, 7630.9),
    (2704.9, 7603.9), (2729.9, 7577.9), (2733.9, 7564.9), (2750.9, 7547.9), (2784.9, 7501.9), (2786.9, 7486.9),
    (2798.9, 7460.9), (2806.9, 7432.9), (2821.9, 7409.9), (2823.9, 7400.9), (2823.9, 7366.9), (2828.9, 7360.9),
    (2828.9, 7350.9), (2839.9, 7314.9), (2867.9, 7271.9), (2869.9, 7243.9), (2883.9, 7228.9), (2890.9, 7197.9),
    (2912.9, 7175.9), (2912.9, 7160.9), (2928.9, 7144.9), (2945.9, 7104.9), (2948.9, 7086.9), (2962.9, 7072.9),
    (2984.9, 7039.9), (2985.9, 7017.9), (2980.9, 7009.9), (2979.9, 6965.9), (2976.9, 6943.9), (2976.9, 6875.9),
    (2992.9, 6834.9), (2999.9, 6792.9), (3001.9, 6732.9), (2996.9, 6725.9), (2995.9, 6716.9), (2997.9, 6630.9),
    (3008.9, 6603.9), (3014.9, 6451.9), (3023.9, 6444.9),
]


def define(ctx):
    def table(lon, lat, shift=True):
        x, z = ctx.ll2w(lon, lat)
        return (round(x + SHIFT[0], 2), round(z + SHIFT[1], 2)) if shift else (x, z)

    LM = table(15.5011, -8.9734)              # A16_LM, onto the descent stage
    ALSEP = table(15.4986, -8.9759)           # A16_ALSEP (central station; A16_PSE is the same point)
    LRV = table(15.5037, -8.9729, shift=False)  # A16_LRV (last parking spot = VIP site)

    STOPS = [
        dict(id='eva1_lm', eva=1, label='Lunar module Orion', time='EVA 1',
             note='Orion, where John Young and Charlie Duke landed on 21 April 1972 on the Cayley plains in the Descartes highlands; its descent stage still stands there.',
             pos=LM, confirm='table point shifted 3.4 m W, 0.75 m N onto the descent stage seen in the orthophoto; the LM symbol of McInall\'s ALSEP map, registered, lands 1 m from it',
             readout=None, sources=[WAGNER, MCINALL + ', ALSEP deployment map']),
        dict(id='eva1_alsep', eva=1, label='ALSEP', time='EVA 1',
             note='The surface experiments, laid out 100 m west-south-west of the LM. John tripped on the heat-flow experiment\'s cable and pulled it out; Charlie drilled the deep core and John fired the thumper along the geophone line.',
             pos=ALSEP, confirm='table point shifted like the LM; McInall\'s ALSEP map (registered, 111 inliers, 1.7 m RMS) has the central station 1.7 m from it',
             readout=None, sources=[WAGNER, MCINALL + ', ALSEP deployment map', ALSJ + ' a16.heatflow.html, a16.deepcore.html']),
        dict(id='eva1_stn1', eva=1, label='Plum crater', time='EVA 1 · Station 1',
             note='On the rim of Plum, a 40 m crater on the rim of Flag. Charlie picked up Big Muley, sample 61016, an 11.7 kg breccia, still the largest rock brought back from the Moon.',
             pos=(1617.0, 6485.0),
             confirm='map: the parked LRV on McInall\'s Station 1 planimetric map (registered, 23 inliers, 0.9 m RMS); Plum\'s centre in the DTM within 4 m of the map\'s',
             readout=(88, 1.4, '123:24:08'), sources=[ALSJ + ' a16.sta1.html', MCINALL + ', Station 1 planimetric map']),
        dict(id='eva1_stn2', eva=1, label='Buster crater', time='EVA 1 · Station 2',
             note='Between Spook and Buster craters: a pan from Spook\'s rim, angular blocks thrown out of Buster, and the portable magnetometer\'s first reading.',
             pos=(2274.0, 6452.0),
             confirm='map: the parked LRV on McInall\'s Station 2 planimetric map (registered, 23 inliers, 1.3 m RMS); Spook\'s and Buster\'s rims in the DTM fit the map',
             readout=(87, 0.8, '124:21:10'), sources=[ALSJ + ' a16.sta2.html', MCINALL + ', Station 2 planimetric map']),
        dict(id='eva1_grandprix', eva=1, label='Grand Prix', time='EVA 1',
             note='On the way home Charlie stepped off with the 16 mm camera and filmed John driving the rover flat out, turning hard and braking: the “Grand Prix”.',
             pos=(3030.0, 6480.0),
             confirm='guess (+-50 m): the journal only says it was near the ALSEP and the deep-core site, with runs toward the LM; flat ground between the ALSEP and the LM',
             readout=None, sources=[ALSJ + ' a16.trvlm1.html']),
        dict(id='eva2_stn4', eva=2, label='Stone Mountain', time='EVA 2 · Station 4',
             note='High on Stone Mountain, 170 m above the LM, at the Cinco craters: the farthest stop south, looking for the Descartes highland material beneath South Ray\'s debris.',
             pos=(3464.0, 10245.0),
             confirm='map: the parked LRV on McInall\'s Station 4 planimetric map and two traverse maps (registered; they agree within 4 m); a dark trampled patch in the orthophoto',
             readout=(354, 4.1, '144:07:29'), sources=[ALSJ + ' a16.sta4.html', MCINALL + ', Station 4 planimetric map, LM-4 and 4-5 traverse maps']),
        dict(id='eva2_stn5', eva=2, label='Station 5', time='EVA 2 · Station 5',
             note='Lower on Stone Mountain, in a 20 m crater chosen for having no South Ray blocks round it: soils and rocks of the mountain itself.',
             pos=(3395.0, 9677.0),
             confirm='map: the parked LRV on McInall\'s 4-5 and 5-6 traverse maps (registered; they agree within 6 m)',
             readout=(353, 3.5, '145:11:04'), sources=[ALSJ + ' a16.sta5.html', MCINALL + ', 4-5 and 5-6 traverse maps']),
        dict(id='eva2_stn6', eva=2, label='Station 6', time='EVA 2 · Station 6',
             note='At the foot of Stone Mountain, a short stop at a small fresh crater with blocks round it.',
             pos=(3121.0, 9273.0),
             confirm='map: the parked LRV on McInall\'s 5-6 and 6-8 traverse maps (registered; they agree within 5 m)',
             readout=(357, 3.1, '146:07:21'), sources=[ALSJ + ' a16.sta6.html', MCINALL + ', 5-6 and 6-8 traverse maps']),
        dict(id='eva2_stn8', eva=2, label='Station 8', time='EVA 2 · Station 8',
             note='On a bright ray of South Ray crater: a double core and, from a big boulder, sample 68815, too large for a sample bag. South Ray\'s blocks turned out to be about 2 million years old.',
             pos=(2380.0, 9173.0),
             confirm='map: midpoint of the two LRV parking spots (10 m apart) on McInall\'s 6-8 and 8-9 traverse maps (registered)',
             readout=(11, 2.9, '146:40:19'), sources=[ALSJ + ' a16.sta8.html', MCINALL + ', 6-8 and 8-9 traverse maps']),
        dict(id='eva2_stn9', eva=2, label='Station 9', time='EVA 2 · Station 9',
             note='A smooth patch away from South Ray\'s ray, picked to sample undisturbed soil: the crew lifted a rock to scoop the soil beneath it and chipped its top, sample 69935.',
             pos=(2563.0, 8826.0),
             confirm='map: the parked LRV on McInall\'s 8-9 and 9-10 traverse maps (registered; they agree within 5 m); the journal\'s grid estimate BP.8/77.7 is ~150 m off and not used',
             readout=None, sources=[ALSJ + ' a16.sta9.html', MCINALL + ', 8-9 and 9-10 traverse maps']),
        dict(id='eva2_stn10', eva=2, label='Station 10', time='EVA 2 · Station 10',
             note='Halfway between the LM and the ALSEP at the end of the second moonwalk: a double core and the penetrometer.',
             pos=(3023.0, 6445.0),
             confirm='map: the parked LRV on McInall\'s 9-10 traverse map (registered, 1521 inliers, 2.4 m RMS), 30 m east of the 2 m boulder near the ALSEP as in the journal',
             readout=None, sources=[ALSJ + ' a16.sta10.html', MCINALL + ', 9-10 traverse map']),
        dict(id='eva3_stn11', eva=3, label='North Ray crater', time='EVA 3 · Station 11',
             note='On the rim of North Ray, a crater 1 km across and 230 m deep, 4.4 km north of the LM: white breccias thrown out of the highland crust.',
             pos=(2876.0, 2052.0),
             confirm='probable (+-20 m): a labelled frame of the Station 11 pan (LRV, House Rock, Shadow Rock) registered to the hillshade and corrected on House Rock; the Professional Paper puts the LRV 220 m SW of House Rock (15 m away)',
             readout=(179, 4.5, '166:45:15'), sources=[ALSJ + ' a16.sta11.html', PANLBL]),
        dict(id='eva3_houserock', eva=3, label='House Rock', time='EVA 3 · Station 11',
             note='A walk from the rover to House Rock, a breccia block the size of a house on North Ray\'s rim; the crew chipped samples off its side.',
             pos=(3014.0, 1902.0),
             confirm='image: the 20 m boulder and its shadow in the orthophoto, where the labelled pan frame has House Rock; the stop is on its west side',
             readout=None, sources=[ALSJ + ' a16.house_rock.html', PANLBL]),
        dict(id='eva3_stn13', eva=3, label='Shadow Rock', time='EVA 3 · Station 13',
             note='On the way back, a boulder on North Ray\'s outer slope; Charlie scooped soil from the shadow under its overhang, soil that had never seen the Sun.',
             pos=(3296.0, 2662.0),
             confirm='image: the boulder in the orthophoto 6 m from where the labelled pan frame puts Shadow Rock; the stop is on its west side',
             readout=(184, 3.8, '168:18:45'), sources=[ALSJ + ' a16.sta13.html', PANLBL]),
        dict(id='eva3_stn10p', eva=3, label='Station 10 prime', time='EVA 3 · Station 10 prime',
             note='Back near the ALSEP, the last geology stop: a rake sample and a double core.',
             pos=(2998.0, 6432.0),
             confirm='probable (+-10 m): 30 m north of the central station and 10 m north of the boulder (Preliminary Science Report, journal), on a loop of McInall\'s track',
             readout=None, sources=[ALSJ + ' a16.sta10prime.html, a16.trvlm3.html', PSR]),
        dict(id='eva3_vip', eva=3, label='VIP site', time='EVA 3',
             note='Where John parked the rover for the last time, east of the LM, so its TV camera could film Orion\'s lift-off.',
             pos=LRV, confirm='image: the table point is on the parked rover\'s dark spot at the end of its tracks (unshifted)',
             readout=None, sources=[WAGNER, ALSJ + ' a16.vip.html']),
    ]

    OBJECTIVES = [
        ('eva1_alsep', 'Deploy the ALSEP', 'Set out the surface experiments, drill the deep core and fire the thumper along the geophone line.'),
        ('eva1_stn1', 'Big Muley', 'Station 1 at Plum crater, where Charlie found the largest rock of the Apollo programme.'),
        ('eva1_stn2', 'Buster crater', 'Station 2 between Spook and Buster craters.'),
        ('eva1_grandprix', 'The Grand Prix', 'Put the rover through its paces in front of the 16 mm camera.'),
        ('eva2_stn4', 'Up Stone Mountain', 'Station 4 at the Cinco craters, the highest and farthest stop.'),
        ('eva2_stn8', 'South Ray\'s ray', 'Station 8 on the bright ray, among blocks thrown out 2 million years ago.'),
        ('eva2_stn10', 'Back by the ALSEP', 'Station 10 between the LM and the ALSEP to end the second moonwalk.'),
        ('eva3_stn11', 'North Ray crater', 'Station 11 on the rim of North Ray, 4.4 km north of the LM.'),
        ('eva3_houserock', 'House Rock', 'Walk to the house-sized block on North Ray\'s rim.'),
        ('eva3_stn13', 'Shadow Rock', 'Sample the permanently shaded soil under Shadow Rock.'),
        ('eva3_vip', 'Park the rover at the VIP site', 'Leave the rover east of the LM, where its camera filmed Orion\'s lift-off.'),
    ]

    # Readouts called out between stops (bearing, range km to the LM), from the ALSJ (GET in the comments)
    LEGS = [
        ('eva1', ['eva1_lm', 'eva1_alsep'], []),
        ('eva1', ['eva1_alsep', 'eva1_stn1'], [(72, 0.3), (89, 0.4), (91, 0.5), (89, 1.0), (88, 1.0), (87, 1.1)]),  # 123:01:43-123:12:24
        ('eva1', ['eva1_stn1', 'eva1_stn2'], []),
        ('eva1', ['eva1_stn2', 'eva1_grandprix'], []),
        ('eva1', ['eva1_grandprix', 'eva1_alsep', 'eva1_lm'], []),
        ('eva2', ['eva1_lm', 'eva2_stn4'], 'LM_4'),
        ('eva2', ['eva2_stn4', 'eva2_stn5'], 'S4_5'),
        ('eva2', ['eva2_stn5', 'eva2_stn6'], 'S5_6'),
        ('eva2', ['eva2_stn6', 'eva2_stn8'], 'S6_8'),
        ('eva2', ['eva2_stn8', 'eva2_stn9'], 'S8_9'),
        ('eva2', ['eva2_stn9', 'eva2_stn10'], 'S9_10'),
        ('eva2', ['eva2_stn10', 'eva1_lm'], []),
        ('eva3', ['eva1_lm', 'eva3_stn11'],
         [(180, 0.3), (188, 0.4), (195, 0.9), (189, 1.2), (195, 1.4), (193, 1.7), (195, 1.9), (195, 2.2), (192, 2.6),
          (192, 2.7), (190, 3.4), (183, 3.9), (181, 4.0), (180, 4.1)]),  # 166:11:51-166:40
        ('eva3', ['eva3_stn11', 'eva3_houserock', 'eva3_stn11'], []),
        ('eva3', ['eva3_stn11', 'eva3_stn13'], []),
        ('eva3', ['eva3_stn13', 'eva3_stn10p'], [(191, 3.1), (192, 1.9), (194, 1.4), (198, 0.9)]),  # 168:51:45-169:08:08
        ('eva3', ['eva3_stn10p', 'eva1_lm'], []),
        ('eva3', ['eva1_lm', 'eva3_vip'], []),
    ]

    src = 'McInall traverse photomap tracks (ALSJ), registered to the DTM'
    ident = (1.0, 0.0, 0.0, 0.0, 1.0, 0.0)
    ROUTES = {k: dict(points=v, fit='affine', affine=ident, source=src)
              for k, v in dict(LM_4=LM_4, S4_5=S4_5, S5_6=S5_6, S6_8=S6_8, S8_9=S8_9, S9_10=S9_10).items()}

    NAMES = dict(
        waypoints='apollo16_stops',
        waypoints_note='Generated by tools/apollo_stops.py from tools/missions/apollo16_stops.py, where the sources and '
                       'the placement methods are documented; each stop\'s "position" says how it was placed. '
                       'sol = EVA number. Positions are on the LROC orthophoto (lon/lat in the IAU Moon sphere, '
                       'equirectangular, standard parallel -9 deg as in terrain/meta.json).',
        traverse='apollo16_traverse',
        traverse_note='Generated by tools/apollo_stops.py: the LRV route per EVA, EVA 2 from Brian McInall\'s traverse '
                      'photomaps (ALSJ) registered to the DTM, EVA 1 and 3 from the crew\'s navigation readouts fitted to '
                      'the stops. EVA 2 good to a few to ~20 m, EVA 1 and 3 to some tens of metres, not to the tracks.',
    )
    REFS = {1: (LM, 'LM'), 2: (LM, 'LM'), 3: (LM, 'LM')}
    return dict(STOPS=STOPS, REFS=REFS, OBJECTIVES=OBJECTIVES, LEGS=LEGS, ROUTES=ROUTES, NAMES=NAMES)
