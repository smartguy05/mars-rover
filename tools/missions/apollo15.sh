# Mission definition: Apollo 15, Hadley-Apennine. Sourced by tools/preprocess.sh.
#
# Sources (LROC NAC DTMs, Arizona State University / NASA, RDR volume LROLRC_2001, the
# same NAC_DTM directory as Apollo 17's; see apollo17.sh for the host):
#   NAC_DTM_APOLLO15     2 m DTM (2009 stereo pair M111571816 / M111578606, LOLA RMS 1.74 m),
#                        lon 3.503-3.690 E, lat 25.59-26.54 N: a 5 km wide north-south
#                        strip over the LM, the rille's near wall and the Apennine Front,
#                        with one 0.5 m and one 2 m orthophoto per image (no mosaic)
#   NAC_DTM_APOLLO15_2   5 m DTM (2013 pair M1121209902 / M1121224102, LOLA RMS 1.79 m),
#                        lon 3.293-3.840 E, lat 25.11-26.87 N, with 1.2 m and 5 m orthophotos
#   NAC_DTM_MONSHADLEY1  3 m DTM of Mons Hadley (2024 pair M1471423196 / M1471437226),
#                        lon 3.773-4.263 E, lat 25.78-27.17 N, with 0.9 m and 3 m orthophotos:
#                        backdrop only (the massif north-east of the site, outside the 5 m DTM)
# Sun at the LM for each image (tools/lroc_sun.py on the CDR index; all morning suns):
#   M111571816 131.5 / 51.4   M111578606 132.6 / 52.0   (az / el, deg)
#   M1121209902 115.7 / 42.3  M1121224102 117.4 / 43.9
#   M1471423196 252.6 / 33.3  M1471437226 253.8 / 31.6   (at Mons Hadley, 26.6 N 4.0 E: an
#   afternoon sun, so the backdrop relights that orthophoto to SUN; see BACKDROP_EXTRA_SUN)

MISSION=apollo15
SOURCE_KIND=lroc-geotiff
TERRAIN=public/missions/apollo15/terrain
SOURCE_LABEL=lroc-nac-dtm-2m

# CRS (labels and GeoTIFF tags of all three products): equirectangular on the IAU Moon
# sphere, R 1737.4 km, standard parallel 26 deg, central meridian 180 deg.
RADIUS_M=1737400
LAT_TS_DEG=26
CENTER_LON_DEG=180
CRS_LABEL="Equirectangular Moon sphere (R=1737400m, std parallel 26)"

# Play-area anchor: the LM Falcon's descent stage, LROC anthropogenic-objects table
# (Wagner et al. 2017: 26.13239 N, 3.63330 E, radius 1735468.715 m = elevation -1931.3 m, +-1 m).
ANCHOR_LON=3.6333
ANCHOR_LAT=26.13239
ANCHOR_NOTE="LM Falcon descent stage, LROC anthropogenic-objects table (Wagner et al. 2017): elevation -1931.3 m, +-1 m"

# Play area: 24 x 30 chunks (6.1 x 7.7 km) from 3.58 km west / 1.54 km north of the LM.
# Stations from the LRV navigation readouts in the ALSJ (bearing and range to the LM,
# rounded; the next stage places them properly): St 1 Elbow ~0.7-1 km W 2.2-3 km S,
# St 2 St George 1.1 km W 3.7 km S, St 4 Dune 0.8 km E 3.3 km S, St 6 1.5 km E 4.8 km S,
# St 7 Spur 0.9 km E 4.6 km S, St 9/9a 1.6-1.8 km W, St 10 2.0 km W; the rille's near
# wall 1.8-2 km W of the LM, its far wall ~3 km W.
BBOX_MODE=box
BOX_ANCHOR_LON=$ANCHOR_LON
BOX_ANCHOR_LAT=$ANCHOR_LAT
BOX_WEST_M=-3584
BOX_NORTH_M=1536
CHUNKS_X=24
CHUNKS_Y=30
CHUNK_M=256
TIME_RANGE="1 3"                    # meta.sol_range: EVA 1..3

PDS_BASE=https://pds.mcp.nasa.gov/data/store/img/lunar_reconnaissance_orbiter/pds4/lroc/lro-l-lroc-5-rdr/LROLRC_2001/DATA/SDP/NAC_DTM
DTM=APOLLO15/NAC_DTM_APOLLO15.TIF                               # 2 m float32 GeoTIFF (146 MB)
FILL_DTM=APOLLO15_2/NAC_DTM_APOLLO15_2.TIF                      # 5 m float32 GeoTIFF (127 MB)
ORTHO=APOLLO15/NAC_DTM_APOLLO15_M111578606_50CM.IMG             # 0.5 m float32 (2.3 GB; play-area rows only)
FILL_ORTHO=APOLLO15_2/NAC_DTM_APOLLO15_2_M1121224102_120CM.IMG  # 1.2 m uint16 (1.1 GB; play-area rows only)
BACKDROP_ORTHO=APOLLO15_2/NAC_DTM_APOLLO15_2_M1121224102_5M.IMG # 5 m (63 MB)
# Backdrop beyond the 5 m DTM: Mons Hadley's 3 m DTM and its 3 m orthophoto, area-averaged.
BACKDROP_EXTRA_DTM=MONSHADLEY1/NAC_DTM_MONSHADLEY1.TIF          # 3 m float32 GeoTIFF (249 MB)
BACKDROP_EXTRA_ORTHO=MONSHADLEY1/NAC_DTM_MONSHADLEY1_M1471437226_3M.IMG  # 3 m (124 MB)
# Sun of ORTHO (az el at the LM) and of BACKDROP_EXTRA_ORTHO (at the massif): the extra
# orthophoto's baked shading is divided out and SUN's put in (cos i / (cos i + 1) on the
# backdrop heights), so Mons Hadley is not lit from the west beside a valley lit from the east.
SUN="132.6 52.0"
BACKDROP_EXTRA_SUN="253.8 31.6"

# ORTHO is a mosaic of the left and right NAC images of one orbit: their seam runs from
# x 3.93 km at the play area's north edge to 3.14 km at its south edge (world m; about
# 0.35 km E to 0.45 km W of the LM), a brightness step of up to ~8 % on the Front's slopes.
# lroc_build.py traces it near this guide line and levels it (level_seams).
ORTHO_SEAMS="3930,0,3135,7680"

ORTHO_MPP=0.5                       # texture m/px: 512 px per 256 m chunk
TEX_TILE_PX=512
# Tiles hold their outer texel centres on the chunk edges, so neighbouring chunks share
# those samples and meet without a step (lroc_build.py edge_tile; meta.json tex_edge).
TEX_EDGE=shared
TINT_SHADOW="14 14 14"              # neutral grey, as Apollo 17
TINT_HIGHLIGHT="226 224 219"

# Backdrop source: 40 m heights / 20 m texture over the play area + 15 km all round.
BACKDROP_RES=40
BACKDROP_TEX_RES=20
BACKDROP_PAD_M=15000
# Beyond every NAC DTM (east of the 5 m DTM and south-east along the Front): the WAC GLD100
# global DTM at 100 m (lat 0-60 N, lon 0-90 E tile; only the rows needed are fetched).
BACKDROP_GLOBAL_DTM=../WAC_GLD100/WAC_GLD100_E300N0450_100M.IMG
# ... and for the texture there, the WAC global mosaic at 100 m (its detail; the broad
# brightness gets SUN's shading on the backdrop heights).
BACKDROP_GLOBAL_ORTHO=../../BDR/WAC_GLOBAL/WAC_GLOBAL_E300N0450_100M.IMG
# Mons Hadley's orthophoto meets the 5 m mosaic along a seam only 64 texels long, too
# little to tie their levels: it came out ~25 % brighter than the plain next to it, where
# the WAC mosaic (one product over both) says ~5 %. Level it through the WAC mosaic.
BACKDROP_EXTRA_LEVEL=global
# Under the 52 deg sun the massifs' sunlit slopes are far brighter than anything in the
# play area, whose I/F stretch the backdrop shares: 8 % of the backdrop texture (Mons
# Hadley, Hadley Delta) went past 255 (99.9th percentile ~2.3 x) and was clipped flat.
# Roll highlights off above grey 170 instead (lroc_build.py backdrop_knee).
BACKDROP_KNEE=170
