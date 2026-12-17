"""Run the cloth simulations of all limb sleeves (8 parallel Blender processes). usage: run_cloth.py [cdr lmp]
Specs/results in work/models/astronaut/cloth/. Result grids are picked up by astronaut.py (_sim_or)."""
import sys, os, json, subprocess
sys.path.insert(0, os.path.dirname(__file__))
import numpy as np
import astronaut
from suitlib import nrm
base = os.path.join(astronaut.SIM_DIR, '..')
os.makedirs(astronaut.SIM_DIR, exist_ok=True)
procs = []
LEG = dict(r_body=[[0, .105], [.3, .108], [.5, .104], [.75, .082], [1, .07]], gap=.008, e_base=0.06, e_in=0.30, nu=48, nv=120, frames=90, bend_start=10, bend_end=70,
           col_friction=25, self_friction=15, rest_stretch=1.28,
           params=dict(quality=12, shrink_min=0.0, bending_stiffness=180, tension_stiffness=60, compression_stiffness=15, shear_stiffness=40, bending_damping=4.0))
ARM = dict(r_body=[[0, .088], [.3, .078], [.5, .07], [.75, .062], [1, .056]], gap=.01, nu=40, nv=100, frames=90, bend_start=10, bend_end=70,
           col_friction=25, self_friction=15, rest_stretch=1.28,
           params=dict(quality=12, shrink_min=0.0, bending_stiffness=180, tension_stiffness=60, compression_stiffness=15, shear_stiffness=40, bending_damping=4.0))
over = json.load(open(os.path.join(base, 'cloth_params.json'))) if os.path.exists(os.path.join(base, 'cloth_params.json')) else {}
ONLY = [a[7:] for a in sys.argv[1:] if a.startswith('--only=')]
for pose in ([a for a in sys.argv[1:] if not a.startswith('--')] or ['cdr', 'lmp']):
    P, F, meta = astronaut.build(pose == 'cdr', 0.88, pose=pose)
    pd = astronaut.POSES[pose]
    for sx in (-1, 1):
        hip, knee, _, _ = pd['legs'][sx]
        ankle = meta['foot'][sx][2]
        a = meta['arm'][sx]
        S = meta['S'][sx] + np.array([-sx * 0.03, 0.01, 0.0])
        specs = {f'leg_{sx}': dict(LEG, H=list(hip), K=list(knee), A=list(ankle)),
                 f'arm_{sx}': dict(ARM, H=list(S), K=list(a['E']), A=list(a['W'] - a['A'] * 0.02))}
        for name, sp in specs.items():
            if ONLY and name.split('_')[0] not in ONLY: continue
            for k, v in over.get(name.split('_')[0], {}).items(): sp[k] = v
            fn = os.path.join(astronaut.SIM_DIR, f'{pose}_{name}')
            json.dump(sp, open(fn + '.json', 'w'))
            procs.append(subprocess.Popen(['blender', '-b', '--factory-startup', '--python', os.path.join(os.path.dirname(__file__), 'cloth_limb.py'), '--', fn + '.json', fn + '.npz'],
                                          stdout=open(fn + '.log', 'w'), stderr=subprocess.STDOUT))
for p in procs: p.wait()
print('cloth done')
