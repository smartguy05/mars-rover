# Mission definition: Jezero Crater (Mars 2020). Sourced by tools/preprocess.sh.
# Every value here was a constant in preprocess.sh / compute_bbox.mjs before missions
# existed; with them the pipeline reproduces the committed terrain exactly.

MISSION=jezero
SOURCE_KIND=usgs-geotiff            # GDAL /vsicurl remote crops of USGS GeoTIFF mosaics
TERRAIN=public/missions/jezero/terrain

# CRS: equirectangular on the Mars 2000 sphere, standard parallel 0 (the USGS DTM's own CRS).
RADIUS_M=3396190
LAT_TS_DEG=0
CRS_LABEL="Equirectangular Mars 2000 Sphere IAU (R=3396190m, std parallel 0)"

# Play area: Perseverance's waypoints from landing to the delta front, padded.
BBOX_MODE=waypoints
WAYPOINTS=public/missions/jezero/data/waypoints.json
SOL_MIN=13
SOL_MAX=708
PAD_M=300
CHUNK_M=256

S3=https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/mars2020_trn
if [[ "${CTX:-0}" == 1 ]]; then
  SOURCE=ctx
  DTM_URL="/vsicurl/$S3/CTX/JEZ_ctx_B_soc_008_DTM_MOLAtopography_DeltaGeoid_20m_Eqc_latTs0_lon0.tif"
  ORTHO_URL="/vsicurl/$S3/CTX/JEZ_ctx_B_soc_008_orthoMosaic_6m_Eqc_latTs0_lon0.tif"
  HRES=16              # CTX DTM is 20 m native; resample to 16 so 256 m chunks divide evenly
  DTM_TR=(-tr 16 16 -r cubic)
  ORTHO_R=cubic        # upsampling 6 m -> 0.5 m
  ORTHO_MPP=0.5
else
  SOURCE=hirise
  DTM_URL="/vsicurl/$S3/HiRISE/JEZ_hirise_soc_006_DTM_MOLAtopography_DeltaGeoid_1m_Eqc_latTs0_lon0_blend40.tif"
  ORTHO_URL="/vsicurl/$S3/HiRISE/JEZ_hirise_soc_006_orthoMosaic_25cm_Eqc_latTs0_lon0_first.tif"
  HRES=1
  DTM_TR=()
  ORTHO_R=average      # native 25 cm -> 25 cm (resample is a no-op at native res)
  ORTHO_MPP=0.25
fi

# Ortho tint: the two-stop "butterscotch" gradient (tile_and_tint.py's defaults).
TINT_SHADOW="46 26 16"
TINT_HIGHLIGHT="238 178 126"
