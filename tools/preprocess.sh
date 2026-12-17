#!/usr/bin/env bash
# Data pipeline: real orbital elevation + imagery -> one mission's terrain assets.
#
#   tools/preprocess.sh [<mission>] [--ctx] [--dry-run] [--backdrop-only] [--tiles-only]
#
#   <mission>   a definition in tools/missions/<mission>.sh (default: jezero). It sets the
#               sources, sphere (RADIUS_M, LAT_TS_DEG), play-area box, resolutions, tint
#               and output folder; see jezero.sh and apollo17.sh.
#   --ctx       Jezero only: small CTX products (fast, coarse) to validate the pipeline
#   --dry-run   compute the play-area box and print the meta.json the run would write
#               (elevation range excepted, which needs the DTM) and how it differs from the
#               committed one, changing nothing in public/
#   --backdrop-only  lroc-geotiff only: rewrite just the backdrop texture + heightmap and
#               meta.json's backdrop (needs the cached work/<mission>/ stages); then rerun
#               tools/backdrop_match.py <mission> --force
#   --tiles-only  lroc-geotiff only: rewrite just tex/ from the cached orthophoto; then rerun
#               tools/far_tiles.py, --backdrop-only and tools/backdrop_match.py --force
#
# Source kinds:
#   usgs-geotiff   GDAL remote-crops the GeoTIFFs over HTTP (/vsicurl, no full download);
#                  needs gdal-bin, python3-pil, python3-numpy
#   lroc-geotiff   LROC NAC DTM GeoTIFFs + orthophoto .IMG mosaics from the PDS -> tools/lroc_build.py
#                  (gdal-bin, python3 numpy, pil, scipy); downloads cached in work/pds/
#
# Outputs land in the mission's $TERRAIN (committed); scratch goes to work/<mission>/.
set -euo pipefail
cd "$(dirname "$0")/.."

MISSION_ID=jezero
CTX=0
DRY=0
BACKDROP_ONLY=0
TILES_ONLY=0
for a in "$@"; do
  case "$a" in
    --ctx) CTX=1 ;;
    --dry-run) DRY=1 ;;
    --backdrop-only) BACKDROP_ONLY=1 ;;
    --tiles-only) TILES_ONLY=1 ;;
    -*) echo "unknown flag $a"; exit 1 ;;
    *) MISSION_ID=$a ;;
  esac
done
DEF=tools/missions/$MISSION_ID.sh
[[ -f "$DEF" ]] || { echo "no mission definition $DEF"; exit 1; }
# shellcheck source=/dev/null
source "$DEF"
WORK=work/$MISSION
export MISSION SOURCE_KIND TERRAIN WORK RADIUS_M LAT_TS_DEG CRS_LABEL TINT_SHADOW TINT_HIGHLIGHT
export BBOX_MODE CHUNK_M WAYPOINTS="${WAYPOINTS:-}" SOL_MIN="${SOL_MIN:-}" SOL_MAX="${SOL_MAX:-}" PAD_M="${PAD_M:-}"
export BOX_ANCHOR_LON="${BOX_ANCHOR_LON:-}" BOX_ANCHOR_LAT="${BOX_ANCHOR_LAT:-}" BOX_WEST_M="${BOX_WEST_M:-}"
export BOX_NORTH_M="${BOX_NORTH_M:-}" CHUNKS_X="${CHUNKS_X:-}" CHUNKS_Y="${CHUNKS_Y:-}"
mkdir -p "$WORK"

echo "== $MISSION: play-area box ($BBOX_MODE) =="
node tools/compute_bbox.mjs
bbox() { python3 -c "import json;print(json.load(open('$WORK/bbox.json'))['$1'])"; }

if [[ $DRY == 1 ]]; then
  mkdir -p "$WORK/dry"
  if [[ $SOURCE_KIND == usgs-geotiff ]]; then
    python3 tools/tile_and_tint.py - "$WORK/bbox.json" 0 0 "$SOURCE" "$HRES" "$ORTHO_MPP" "$WORK/dry" --meta-only
    echo "== meta.json this run would write (z_min/z_max: from the DTM, not fetched in a dry run) =="
    cat "$WORK/dry/meta.json"
    echo
    echo "== differences from the committed $TERRAIN/meta.json (z_min/z_max ignored) =="
    python3 - "$WORK/dry/meta.json" "$TERRAIN/meta.json" <<'PY'
import json, sys
new, old = (json.load(open(p)) for p in sys.argv[1:3])
diff = {k: (old.get(k), new.get(k)) for k in set(new) | set(old)
        if k not in ('z_min', 'z_max') and old.get(k) != new.get(k)}
print(json.dumps(diff, indent=1) if diff else 'none: same box, grid, resolution and CRS')
PY
  else
    # lroc-geotiff: lroc_build.py snaps the box to the DTM's pixel centres (reads only the
    # DTM's header; downloads it first if it is not cached) and diffs against meta.json
    export SOURCE_LABEL TIME_RANGE ANCHOR_LON ANCHOR_LAT ANCHOR_NOTE CENTER_LON_DEG PDS_BASE
    export DTM FILL_DTM ORTHO FILL_ORTHO BACKDROP_ORTHO ORTHO_MPP TEX_TILE_PX
    DRY_RUN=1 python3 -I tools/lroc_build.py
  fi
  exit 0
fi

case "$SOURCE_KIND" in
usgs-geotiff)
  command -v gdal_translate >/dev/null || { echo "gdal-bin required (sudo apt install gdal-bin)"; exit 1; }
  python3 -c 'import PIL, numpy' || { echo "python3-pil + python3-numpy required"; exit 1; }
  export GDAL_DISABLE_READDIR_ON_OPEN=EMPTY_DIR
  ULX=$(bbox ulx); ULY=$(bbox uly); LRX=$(bbox lrx); LRY=$(bbox lry)

  echo "== DTM crop ($SOURCE) =="
  gdal_translate -q "$DTM_URL" "$WORK/dtm_crop.tif" -projwin "$ULX" "$ULY" "$LRX" "$LRY" "${DTM_TR[@]}"

  ZMIN=$(gdalinfo -stats "$WORK/dtm_crop.tif" | grep STATISTICS_MINIMUM | cut -d= -f2)
  ZMAX=$(gdalinfo -stats "$WORK/dtm_crop.tif" | grep STATISTICS_MAXIMUM | cut -d= -f2)
  echo "elevation range: $ZMIN .. $ZMAX"
  python3 -c "assert -10000 < $ZMIN < $ZMAX < 10000, 'nodata leaked into crop stats'"

  echo "== heightmaps =="
  gdal_translate -q "$WORK/dtm_crop.tif" "$TERRAIN/height_full.png" \
    -of PNG -ot UInt16 -scale "$ZMIN" "$ZMAX" 0 65535
  MINI_W=$(( $(bbox width_m) / 8 ))
  gdal_translate -q "$WORK/dtm_crop.tif" "$TERRAIN/height_mini.png" \
    -of PNG -ot Byte -scale "$ZMIN" "$ZMAX" 0 255 -outsize "$MINI_W" 0 -r average

  echo "== ortho crop -> $ORTHO_MPP m/px grayscale =="
  gdal_translate -q "$ORTHO_URL" "$WORK/ortho_crop.png" \
    -of PNG -ot Byte -scale -projwin "$ULX" "$ULY" "$LRX" "$LRY" -tr "$ORTHO_MPP" "$ORTHO_MPP" -r "$ORTHO_R"

  echo "== tint + tile =="
  rm -f "$TERRAIN"/tex/*.webp
  mkdir -p "$TERRAIN/tex"
  python3 tools/tile_and_tint.py "$WORK/ortho_crop.png" "$WORK/bbox.json" "$ZMIN" "$ZMAX" "$SOURCE" "$HRES" "$ORTHO_MPP" "$TERRAIN"
  ;;
lroc-geotiff)
  command -v gdalwarp >/dev/null || { echo "gdal-bin required (apt-get install -y gdal-bin)"; exit 1; }
  python3 -c 'import PIL, numpy, scipy' || { echo "python3 numpy, pillow and scipy required"; exit 1; }
  export SOURCE_LABEL TIME_RANGE ANCHOR_LON ANCHOR_LAT ANCHOR_NOTE CENTER_LON_DEG PDS_BASE
  export DTM FILL_DTM ORTHO FILL_ORTHO BACKDROP_ORTHO ORTHO_MPP TEX_TILE_PX
  export BACKDROP_RES BACKDROP_TEX_RES BACKDROP_PAD_M
  # optional: a backdrop-only DTM + orthophoto beyond FILL_DTM, relit from its own sun to SUN
  export BACKDROP_EXTRA_DTM="${BACKDROP_EXTRA_DTM:-}" BACKDROP_EXTRA_ORTHO="${BACKDROP_EXTRA_ORTHO:-}"
  export BACKDROP_EXTRA_SUN="${BACKDROP_EXTRA_SUN:-}" SUN="${SUN:-}"
  # optional: guide lines along seams inside ORTHO to level (lroc_build.py level_seams)
  export ORTHO_SEAMS="${ORTHO_SEAMS:-}" BACKDROP_GLOBAL_DTM="${BACKDROP_GLOBAL_DTM:-}" BACKDROP_GLOBAL_ORTHO="${BACKDROP_GLOBAL_ORTHO:-}"
  # optional: highlight roll-off of the backdrop texture; --backdrop-only rewrites just the backdrop
  export BACKDROP_KNEE="${BACKDROP_KNEE:-}" BACKDROP_EXTRA_LEVEL="${BACKDROP_EXTRA_LEVEL:-}" BACKDROP_ONLY
  export TEX_EDGE="${TEX_EDGE:-}" TILES_ONLY
  # downloaded products are untrusted data: -I keeps the working directory off sys.path
  python3 -I tools/lroc_build.py
  ;;
*)
  echo "unknown SOURCE_KIND $SOURCE_KIND"; exit 1 ;;
esac

echo "== summary =="
du -sh "$TERRAIN"
cat "$TERRAIN/meta.json"
