#!/usr/bin/env bash
# One-shot data pipeline: real NASA Jezero elevation + imagery -> game assets.
#
#   tools/preprocess.sh --ctx     # small CTX products (fast, coarse) to validate the pipeline
#   tools/preprocess.sh           # HiRISE 1 m DTM + 25 cm ortho via remote /vsicurl crop
#
# Outputs: public/assets/terrain/{height_full.png,height_mini.png,meta.json,tex/*.webp}
set -euo pipefail
cd "$(dirname "$0")/.."

command -v gdal_translate >/dev/null || { echo "gdal-bin required (sudo apt install gdal-bin)"; exit 1; }
python3 -c 'import PIL, numpy' || { echo "python3-pil + python3-numpy required"; exit 1; }

export GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR
S3=https://asc-pds-services.s3.us-west-2.amazonaws.com/mosaic/mars2020_trn

if [[ "${1:-}" == "--ctx" ]]; then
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

echo "== bbox from waypoints =="
node tools/compute_bbox.mjs
ULX=$(python3 -c "import json;print(json.load(open('work/bbox.json'))['ulx'])")
ULY=$(python3 -c "import json;print(json.load(open('work/bbox.json'))['uly'])")
LRX=$(python3 -c "import json;print(json.load(open('work/bbox.json'))['lrx'])")
LRY=$(python3 -c "import json;print(json.load(open('work/bbox.json'))['lry'])")

echo "== DTM crop ($SOURCE) =="
gdal_translate -q "$DTM_URL" work/dtm_crop.tif -projwin "$ULX" "$ULY" "$LRX" "$LRY" "${DTM_TR[@]}"

ZMIN=$(gdalinfo -stats work/dtm_crop.tif | grep STATISTICS_MINIMUM | cut -d= -f2)
ZMAX=$(gdalinfo -stats work/dtm_crop.tif | grep STATISTICS_MAXIMUM | cut -d= -f2)
echo "elevation range: $ZMIN .. $ZMAX"
python3 -c "assert -10000 < $ZMIN < $ZMAX < 10000, 'nodata leaked into crop stats'"

echo "== heightmaps =="
gdal_translate -q work/dtm_crop.tif public/assets/terrain/height_full.png \
  -of PNG -ot UInt16 -scale "$ZMIN" "$ZMAX" 0 65535
MINI_W=$(python3 -c "import json;print(json.load(open('work/bbox.json'))['width_m']//8)")
gdal_translate -q work/dtm_crop.tif public/assets/terrain/height_mini.png \
  -of PNG -ot Byte -scale "$ZMIN" "$ZMAX" 0 255 -outsize "$MINI_W" 0 -r average

echo "== ortho crop -> $ORTHO_MPP m/px grayscale =="
gdal_translate -q "$ORTHO_URL" work/ortho_crop.png \
  -of PNG -ot Byte -scale -projwin "$ULX" "$ULY" "$LRX" "$LRY" -tr "$ORTHO_MPP" "$ORTHO_MPP" -r "$ORTHO_R"

echo "== tint + tile =="
rm -f public/assets/terrain/tex/*.webp
mkdir -p public/assets/terrain/tex
python3 tools/tile_and_tint.py work/ortho_crop.png work/bbox.json "$ZMIN" "$ZMAX" "$SOURCE" "$HRES" "$ORTHO_MPP" public/assets/terrain

echo "== summary =="
du -sh public/assets/terrain
cat public/assets/terrain/meta.json
