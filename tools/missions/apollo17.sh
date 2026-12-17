# Mission definition: Apollo 17, Taurus-Littrow valley. Sourced by tools/preprocess.sh.
#
# Sources (LROC NAC DTMs, Arizona State University / NASA, RDR volume LROLRC_2001): the
# 2 m DTM mosaic NAC_DTM_APOLLO17_2M (strips NAC_DTM_APOLLO17_1..6) with its 0.6 m
# orthophoto mosaic, and the 5 m site mosaic NAC_DTM_APOLLO17 with its 1.2 m and 5 m
# orthophoto mosaics, for gap fill and the backdrop. pds.lroc.im-ldi.com redirects every
# file to the PDS Imaging Node's web app on pds.mcp.nasa.gov; the files themselves are
# served (S3 behind CloudFront, ranged GETs, ?list-type=2&prefix=... listings) from
# PDS_BASE below. CloudFront answers 429 with a one-hour Retry-After after a burst of
# a few hundred requests, so tools/lroc_build.py downloads in few, large requests.

MISSION=apollo17
SOURCE_KIND=lroc-geotiff
TERRAIN=public/missions/apollo17/terrain
SOURCE_LABEL=lroc-nac-dtm-2m

# CRS (from the products' labels and GeoTIFF tags): equirectangular on the IAU Moon sphere,
# R 1737.4 km, standard parallel 20 deg, central meridian 180 deg. The game's x is
# radians(lon) * R * cos(20 deg), so it is the products' x + radians(180) * R * cos(20 deg).
RADIUS_M=1737400
LAT_TS_DEG=20
CENTER_LON_DEG=180
CRS_LABEL="Equirectangular Moon sphere (R=1737400m, std parallel 20)"

# Play-area anchor: the lunar module descent stage, from LROC's anthropogenic-objects table
# (Wagner et al. 2017, EXTRAS/SHAPEFILE/ANTHROPOGENIC_OBJECTS: 20.1911 N, 30.7723 E, radius
# 1734773.72 m = elevation -2626.3 m, +-3.5 m). The box is placed relative to it.
ANCHOR_LON=30.7723
ANCHOR_LAT=20.1911
ANCHOR_NOTE="LM descent stage, LROC anthropogenic-objects table (Wagner et al. 2017): elevation -2626.3 m, +-3.5 m"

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

PDS_BASE=https://pds.mcp.nasa.gov/data/store/img/lunar_reconnaissance_orbiter/pds4/lroc/lro-l-lroc-5-rdr/LROLRC_2001/DATA/SDP/NAC_DTM
DTM=APOLLO17_2M/NAC_DTM_APOLLO17_2M.TIF                   # 2 m float32 GeoTIFF (952 MB)
FILL_DTM=APOLLO17/NAC_DTM_APOLLO17.TIF                     # 5 m float32 GeoTIFF (463 MB)
ORTHO=APOLLO17_2M/NAC_DTM_APOLLO17_2M_MOSAIC_60CM.IMG      # 0.6 m float32 I/F (10.6 GB; play-area rows only)
FILL_ORTHO=APOLLO17/NAC_DTM_APOLLO17_MOSAIC_120CM.IMG      # 1.2 m int16 (4 GB; play-area rows only)
BACKDROP_ORTHO=APOLLO17/NAC_DTM_APOLLO17_MOSAIC_5M.IMG     # 5 m (232 MB)
# The mosaic is used rather than the strips' own left/right orthophotos: each pair was
# taken one orbit (~2 h) apart, so their sun differs by ~1 deg and either serves; the
# mosaic already picks one per strip (its README lists them with their I/F multipliers).

ORTHO_MPP=0.5                       # texture m/px: 512 px per 256 m chunk
TEX_TILE_PX=512
# Tiles hold their outer texel centres on the chunk edges, so neighbouring chunks share
# those samples and meet without a step (lroc_build.py edge_tile; meta.json tex_edge).
TEX_EDGE=shared
TINT_SHADOW="14 14 14"              # neutral grey, a hair warm at the top
TINT_HIGHLIGHT="226 224 219"

# Backdrop source: 40 m heights / 20 m texture over the play area + 15 km all round.
BACKDROP_RES=40
BACKDROP_TEX_RES=20
BACKDROP_PAD_M=15000
