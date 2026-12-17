#!/bin/bash
# colour-only pass: atlas + export + final renders + compare (no geometry, no bakes)
cd "$(dirname "$0")/../.."
T=tools/models
for f in cdr lmp; do
  python3 $T/stage2_tex.py $f
  for l in full light; do blender -b --factory-startup --python $T/stage3_export.py -- $f $l 2>&1 | grep -E "wrote|ERR|Traceback"; done
done
SPP=96 blender -b --factory-startup --python $T/render_glb.py -- work/models/astronaut/final full a_front34,b_rear34,d_helmet,e2_boots,f_game 2>&1 | grep -E "Error|Traceback"
SPP=96 blender -b --factory-startup --python $T/render_glb.py -- work/models/astronaut/final light f_game 2>&1 | grep -E "Error|Traceback"
python3 $T/make_compare.py
echo ALLDONE
