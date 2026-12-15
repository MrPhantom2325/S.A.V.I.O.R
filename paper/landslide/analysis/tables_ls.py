import json, csv, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(HERE))
from figures_ls import nice
W = str(HERE) + '/'; T = str(ROOT / 'results' / 'landslide' / 'tables') + '/'
r = json.load(open(W + 'ls_runs.json')); a = json.load(open(W + 'ls_ablation.json'))
lines = []
tot = dict(s=0, rl=0, b=0, c=0, z=0, ro=0, off=0)
for k in sorted(r, key=lambda k: nice(k[3:])):
    v = r[k]; s = v['stats']
    lines.append(f"{nice(k[3:])} & {s['n_slides']} & {s['n_slides_relaxed']} & {s['n_blocked_edges']} & {s['n_roads_cut']} & {v['n_zones']} & {v['n_routes']} & {s['n_cutoff']} & {v['time']:.2f} \\\\")
    tot['s'] += s['n_slides']; tot['rl'] += s['n_slides_relaxed']; tot['b'] += s['n_blocked_edges']; tot['c'] += s['n_roads_cut']
    tot['z'] += v['n_zones']; tot['ro'] += v['n_routes']; tot['off'] += s['n_cutoff']
lines.append("\\midrule")
lines.append(f"Total (28 scenes) & {tot['s']} & {tot['rl']} & {tot['b']} & {tot['c']} & {tot['z']} & {tot['ro']} & {tot['off']} & -- \\\\")
open(T + 'scenes_rows.tex', 'w').write("\n".join(lines) + "\n")
print(tot)
