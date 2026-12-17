#!/bin/bash
# Final LRV renders from the re-imported GLBs (crew seated) + compare.png. usage: run_lrv_renders.sh [spp]
set -e
cd "$(dirname "$0")/../.."
O=work/models/lrv; R=tools/models/render_lrv.py; SPP=${1:-96}; export SPP
bl() { blender -b --factory-startup --python $R -- "$@" 2>&1 | grep -E "Error|Traceback" || true; }
bl $O/out/lrv.glb $O/final a_front34,b_rear34,c_side,o_front_18718,e_wheel,f_seats,n_aft_18433,p_top_11891,i_front --w 1200
bl $O/out/lrv.glb $O/final k_22526 --nolmp --w 1200
MENDED=1 bl $O/out/lrv.glb $O/final l_wheel_20979 --w 1200
bl $O/out/lrv.glb $O/final m_seats_18344 --nocrew --w 1200
bl $O/out/lrv_light.glb $O/final_light g_light7m --w 1200
python3 tools/models/lrv_compare.py $O/final $O/compare.png 600
