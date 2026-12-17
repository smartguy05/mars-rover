# Mission definition: Apollo 16, Descartes highlands. Sourced by tools/preprocess.sh.
#
# Sources (LROC NAC DTMs, Arizona State University / NASA, RDR volume LROLRC_2001, the
# same NAC_DTM directory as Apollo 17's; see apollo17.sh for the host). One S3 listing
# (prefix NAC_DTM/APOLLO16) shows seven products, all 2 m:
#   NAC_DTM_APOLLO16     the site mosaic of strips 1-6 (2013; LOLA RMS 1.02 m over 35 tracks),
#                        lon 15.140-15.941 E, lat 9.646-8.614 S (24 x 31 km), with 0.5 m and
#                        2 m orthophoto mosaics (int16, no scale/offset) and no coarser DTM
#   NAC_DTM_APOLLO16_1..6  the strips themselves, each with per-image 0.5 m / 2 m orthophotos:
#     1  15.260-15.424 E  M119747321 / M119754107   3  15.140-15.312 E  M135087320 / M135094104
#     2  15.407-15.555 E  M152770233 / M152777016   4  15.536-15.695 E  M137441791 / M137448575
#     5  15.802-15.941 E  M159840546 / M159847331   6  15.684-15.832 E  M165741245 / M165748030
#   The mosaic's README lists I/F multipliers for M119747321 (1.428), M135087320, M137448575,
#   M159840546 and M165741245 (strip 2's image is the reference, unlisted).
# Sun at the LM for each image (tools/lroc_sun.py on the CDR indexes LROLRC_1002/1004/1006/
# 1007/1008; az / el, deg; the mosaic's choice first):
#   strip 1 M119747321 277.1 / 34.7 (M119754107 276.8 / 33.8)
#   strip 2 M152770233 285.4 / 54.8, M152777016 284.9 / 53.9 (the LM's strip)
#   strip 3 M135087320 274.2 / 28.9   strip 4 M137448575 280.5 / 54.6 (M137441791 281.0 / 55.5)
#   strip 5 M159840546  81.1 / 40.6 (a morning sun; 9 km east of the LM, backdrop only)
#   strip 6 M165741245 273.0 / 24.2
# The whole play area is strips 1, 2 and 4: afternoon suns from the west-north-west.

MISSION=apollo16
SOURCE_KIND=lroc-geotiff
TERRAIN=public/missions/apollo16/terrain
SOURCE_LABEL=lroc-nac-dtm-2m

# CRS (labels and GeoTIFF tags): equirectangular on the IAU Moon sphere, R 1737.4 km,
# standard parallel -9 deg (cos is all that matters), central meridian 180 deg.
RADIUS_M=1737400
LAT_TS_DEG=-9
CENTER_LON_DEG=180
CRS_LABEL="Equirectangular Moon sphere (R=1737400m, std parallel -9)"

# Play-area anchor: the LM Orion's descent stage, LROC anthropogenic-objects table
# (Wagner et al. 2017: 8.9734 S, 15.5011 E, radius 1737408.35 m = elevation +8.35 m, +-3 m).
ANCHOR_LON=15.5011
ANCHOR_LAT=-8.9734
ANCHOR_NOTE="LM Orion descent stage, LROC anthropogenic-objects table (Wagner et al. 2017): elevation +8.4 m, +-3 m"

# Play area: 20 x 46 chunks (5.1 x 11.8 km) from 3.07 km west / 6.40 km north of the LM.
# Features measured on the DTM: North Ray crater (~1 km across) centred ~0.5 km W, 4.9 km N
# of the LM (its north rim ~5.4 km N); South Ray (~0.7 km) ~3.6 km W, 5.3 km S (left to the
# backdrop). From the mission plan / journal (rounded; the next stage places the stations):
# Flag/Plum (St 1) and Spook/Buster (St 2) 1.2-1.5 km W, Stations 4/5 on Stone Mountain
# ~3.5-4 km S, 6 ~3 km S, 8 ~2 km SSW, 9 ~1 km S, 11/13 on and SE of North Ray's rim.
BBOX_MODE=box
BOX_ANCHOR_LON=$ANCHOR_LON
BOX_ANCHOR_LAT=$ANCHOR_LAT
BOX_WEST_M=-3072
BOX_NORTH_M=6400
CHUNKS_X=20
CHUNKS_Y=46
CHUNK_M=256
TIME_RANGE="1 3"                    # meta.sol_range: EVA 1..3

PDS_BASE=https://pds.mcp.nasa.gov/data/store/img/lunar_reconnaissance_orbiter/pds4/lroc/lro-l-lroc-5-rdr/LROLRC_2001/DATA/SDP/NAC_DTM
DTM=APOLLO16/NAC_DTM_APOLLO16.TIF                          # 2 m float32 GeoTIFF (751 MB)
# No coarser NAC DTM exists for the site, and the 2 m mosaic has no holes inside the play
# area or its 512 m margin, so the mosaic is its own "fill" (nothing is filled).
FILL_DTM=APOLLO16/NAC_DTM_APOLLO16.TIF
ORTHO=APOLLO16/NAC_DTM_APOLLO16_MOSAIC_50CM.IMG            # 0.5 m int16 (6.0 GB; play-area rows only)
FILL_ORTHO=APOLLO16/NAC_DTM_APOLLO16_MOSAIC_2M.IMG         # 2 m int16, same images (375 MB; rows only)
BACKDROP_ORTHO=APOLLO16/NAC_DTM_APOLLO16_MOSAIC_2M.IMG     # 2 m (whole), area-averaged to 20 m
# Beyond the mosaic (west, east and north of it within 15 km): the WAC GLD100 and WAC global
# mosaic 100 m tiles for lat 0-60 S, lon 0-90 E (only the rows needed are fetched).
BACKDROP_GLOBAL_DTM=../WAC_GLD100/WAC_GLD100_E300S0450_100M.IMG
BACKDROP_GLOBAL_ORTHO=../../BDR/WAC_GLOBAL/WAC_GLOBAL_E300S0450_100M.IMG
SUN="285.4 54.8"                    # strip 2 (the LM's) at the LM

# The mosaic's strips 1 and 2 meet ~2.43 km west of the LM (world x ~640 m): south of
# z ~7 km a brightness step of up to ~10-25 grey along it (strip 1's 35 deg sun against
# strip 2's 55 deg; the README multipliers equalise their means, not their contrast).
# lroc_build.py traces it near this guide line and levels it (level_seams); further north
# no step stands out of the ground's own texture.
ORTHO_SEAMS="645,7000,640,11776"

ORTHO_MPP=0.5                       # texture m/px: 512 px per 256 m chunk
TEX_TILE_PX=512
TEX_EDGE=shared
TINT_SHADOW="14 14 14"              # neutral grey, as Apollo 17 and 15
TINT_HIGHLIGHT="226 224 219"

# Backdrop source: 40 m heights / 20 m texture over the play area + 15 km all round.
BACKDROP_RES=40
BACKDROP_TEX_RES=20
BACKDROP_PAD_M=15000
