#!/bin/bash
# LRV pipeline: textures -> build (full, light) -> GLB post-fix -> node tree. Renders: see render_lrv.py / lrv_compare.py
set -e
cd "$(dirname "$0")/../.."
T=tools/models; O=work/models/lrv
python3 $T/lrv_tex.py
for l in full light; do
  blender -b --factory-startup --python $T/lrv_build.py -- $l 2>&1 | grep -E "LRV|wrote|ERR|Traceback|Error" || true
  f=$O/out/lrv.glb; if [ $l = light ]; then f=$O/out/lrv_light.glb; fi
  python3 $T/glbtool.py $f fix > $O/out/tree_$l.txt
done
ls -la $O/out/*.glb
