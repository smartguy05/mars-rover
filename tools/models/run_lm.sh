#!/bin/bash
# LM pipeline: textures -> build (full, light) -> GLB export -> node tree.  Renders: lm_render.py ; compare: lm_compare.py
set -e
cd "$(dirname "$0")/../.."
T=tools/models; O=work/models/lm
[ -z "$SKIPTEX" ] && python3 -I $T/lm_tex.py 2048 $O/tex
[ -z "$SKIPTEX" ] && python3 -I $T/lm_tex.py 1024 $O/tex_light
for l in ${LODS:-full light}; do
  blender -b --factory-startup --python $T/lm_build.py -- $l 2>&1 | grep -E "LM tris|Error|Traceback" || true
  blender -b --factory-startup --python $T/lm_export.py -- $l 2>&1 | grep -E "wrote|Error|Traceback" || true
done
python3 -I $T/glbtool.py $O/lm.glb > $O/node_tree.txt
ls -la $O/*.glb
