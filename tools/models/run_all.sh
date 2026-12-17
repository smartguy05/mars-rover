#!/bin/bash
# full pipeline for both figures. usage: run_all.sh [quick]
set -e
cd "$(dirname "$0")/../.."
T=tools/models
python3 $T/decals.py
for f in cdr lmp; do
  blender -b --factory-startup --python $T/stage1_bake.py -- $f 2>&1 | grep -E "baked|Traceback|Error" || true
  python3 $T/stage2_tex.py $f
  for l in full light; do
    blender -b --factory-startup --python $T/stage3_export.py -- $f $l 2>&1 | grep -E "wrote|ERR|Traceback|QUADS"
  done
done
