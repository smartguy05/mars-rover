#!/bin/bash
# ALSEP/flag library pipeline: textures -> build (full, light) -> GLB export -> node tree.  Renders: alsep_render.py ; compare: alsep_compare.py
set -e
cd "$(dirname "$0")/../.."
T=tools/models; O=work/models/alsep
[ -z "$SKIPTEX" ] && python3 -I $T/alsep_tex.py 1024 $O/tex && python3 -I $T/alsep_tex.py 512 $O/tex_light
for l in ${LODS:-full light}; do
  blender -b --factory-startup --python $T/alsep_build.py -- $l 2>&1 | grep -E "ALSEP|Error|Traceback" || true
  blender -b --factory-startup --python $T/alsep_export.py -- $l 2>&1 | grep -E "wrote|Error|Traceback" || true
done
python3 -I $T/glbtool.py public/props/alsep.glb > $O/node_tree.txt
ls -la public/props/alsep*.glb
