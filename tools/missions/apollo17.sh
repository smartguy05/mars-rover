# Mission definition: Apollo 17, Taurus-Littrow valley. Sourced by tools/preprocess.sh.
#
# Sources (LROC NAC DTMs, Arizona State University / NASA): the 2 m mosaic of strips
# NAC_DTM_APOLLO17_1..6 (NAC_DTM_APOLLO17_2M) with its 0.6 m orthophoto mosaic, and the
# 5 m site mosaic NAC_DTM_APOLLO17 with its 1.2 m orthophoto mosaic as gap fill and for
# the backdrop. Only their browse pyramids are reachable (see tools/lroc_zoomify.py), so
# heights are rebuilt from grey browse + hillshade + contour classes (tools/lroc_heights.py).

MISSION=apollo17
SOURCE_KIND=lroc-zoomify
TERRAIN=public/missions/apollo17/terrain
SOURCE_LABEL=lroc-nac-dtm-2m

# CRS: equirectangular on the IAU Moon sphere. The DTMs' labels are not reachable; their
# grid sizes over the published lon/lat bounds give a standard parallel of 19-21 deg
# (2 m mosaic 12049 px over 30.29-31.14 E, 5 m mosaic 9985 px over 29.91-31.66 E), so 20.
RADIUS_M=1737400
LAT_TS_DEG=20
CRS_LABEL="Equirectangular Moon sphere (R=1737400m, std parallel 20)"

# Georeference: the lunar module descent stage, LROC 2016 coordinates (20.1911 N,
# 30.7723 E), found in the 0.6 m mosaic at main-DTM pixel (6860.18, 8843.55).
ANCHOR_LON=30.7723
ANCHOR_LAT=20.1911
ANCHOR_PX_X=6860.18
ANCHOR_PX_Y=8843.55
ANCHOR_NOTE="LM descent stage, LROC 2016 coordinates; located by eye in NAC_DTM_APOLLO17_2M_MOSAIC_60CM"

# Play area: 48 x 29 chunks (12.3 x 7.4 km) from 8.4 km west / 4.1 km north of the LM.
# Station positions from the LRV navigation readouts in the ALSJ (bearing/range to the LM):
# St 2 Nansen 7.2 km W 2.5 km S, St 3 6.0 km W, St 4 Shorty ~4.6 km W, St 5 Camelot 1.4 km W,
# St 1 1.1 km S, St 6/7 3.1 km N 0.7-1.1 km E, St 8 2.9 km E 2.8 km N, St 9 Van Serg 1.7 km E 1.2 km N.
BBOX_MODE=box
BOX_ANCHOR_LON=$ANCHOR_LON
BOX_ANCHOR_LAT=$ANCHOR_LAT
BOX_WEST_M=-8400
BOX_NORTH_M=4100
CHUNKS_X=48
CHUNKS_Y=29
CHUNK_M=256
TIME_RANGE="1 3"                    # meta.sol_range: EVA 1..3

B=EXTRAS/BROWSE/NAC_DTM
DTM_RES=2
DTM_GREY=$B/APOLLO17_2M/NAC_DTM_APOLLO17_2M.PYR.TIF
DTM_SHADE=$B/APOLLO17_2M/NAC_DTM_APOLLO17_2M_SHADE.PYR.TIF
DTM_DISC=$B/APOLLO17_2M/NAC_DTM_APOLLO17_2M_CLRDISC.PYR.TIF
DTM_LEGEND=$B/APOLLO17_2M/NAC_DTM_APOLLO17_2M_CLRDISC_LEGEND.PYR.TIF
DTM_LEGEND_RANGE="-196 -2936"       # the legend bar's end labels (m)
FILL_RES=5
FILL_GREY=$B/APOLLO17/NAC_DTM_APOLLO17_E203N0308.PYR.TIF
FILL_SHADE=$B/APOLLO17/NAC_DTM_APOLLO17_SHADE.PYR.TIF
FILL_DISC=$B/APOLLO17/NAC_DTM_APOLLO17_CLRDISC.PYR.TIF
FILL_LEGEND=$B/APOLLO17/NAC_DTM_APOLLO17_CLRDISC_LEGEND.PYR.TIF
FILL_LEGEND_RANGE="-196 -2994"
FILL_GUESS="[2193, 3207]"           # fill px of main px (0, 0), from the products' bounds; refined by correlation
ORTHO_RES=0.6
ORTHO=$B/APOLLO17_2M/NAC_DTM_APOLLO17_2M_MOSAIC_60CM.PYR.TIF
FILL_ORTHO_RES=1.2
FILL_ORTHO=$B/APOLLO17/NAC_DTM_APOLLO17_MOSAIC_120CM.PYR.TIF
# The mosaic is used rather than the strips' own left/right orthophotos: each
# pair was taken one orbit (~2 h) apart, so their sun differs by ~1 deg and
# either serves; the mosaic already picks one per area and shares the DTM grid.

HRES=$DTM_RES
ORTHO_MPP=0.5                       # texture m/px: 512 px per 256 m chunk
TEX_TILE_PX=512
TINT_SHADOW="14 14 14"              # neutral grey, a hair warm at the top
TINT_HIGHLIGHT="226 224 219"

# Backdrop source: 40 m heights / 20 m texture over the play area + 15 km all round.
BACKDROP_RES=40
BACKDROP_TEX_RES=20
BACKDROP_PAD_M=15000
