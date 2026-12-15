import sys, json, time, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(ROOT / 'Clustering'))  # run from Clustering/ (scene and cache paths are relative)
import app, routing, landslides, sar_scenes
keys = sorted(k for k in sar_scenes.scene_keys() if k.startswith('ls_'))
out = {}
def run(k):
    t = time.time()
    r = app.run_flood(k, 0.0, 42, 400.0, 8, 0.65)
    return r, time.time() - t
for k in keys:
    r, dt = run(k)
    s = r['stats']
    z = r['zones']['features']; rt = r['routes']['features']
    out[k] = dict(time=dt, stats={kk: v for kk, v in s.items()}, n_zones=len(z), n_routes=len(rt),
                  zones=[f['properties'] for f in z], routes=[dict(props=f['properties'], coords=f['geometry']['coordinates']) for f in rt],
                  safe=r['city'].get('safe_points'), bbox=r['city'].get('bbox'))
    print(f"{k:28s} {dt:5.2f}s slides {s.get('n_slides')}/{s.get('n_slides_relaxed')} km2 {s.get('slide_km2')} cut {s.get('n_roads_cut')} blocked {s.get('n_blocked_edges')} zones {len(z)} routes {len(rt)} cutoff {s.get('n_cutoff')}")
json.dump(out, open(HERE / 'ls_runs.json', 'w'))
