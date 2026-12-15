import sys, json, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(ROOT / 'Clustering'))  # run from Clustering/ (scene and cache paths are relative)
import app, landslides, roads
orig = landslides.hazard_for
def blind(key, places=()):
    h = orig(key, places)
    if h is None: return None
    h = dict(h); h['blocked'] = np.zeros_like(h['blocked']); h['risky'] = np.zeros_like(h['risky'])
    h['node_in_debris'] = np.zeros_like(h['node_in_debris']); return h
out = {}
for k in sys.argv[1:]:
    rec = {}
    for mode in ('aware', 'blind'):
        app.hazard_for = landslides.hazard_for = (orig if mode == 'aware' else blind)
        r = app.run_flood(k, 0.0, 42, 400.0, 8, 0.65)
        rec[mode] = dict(routes=[dict(c=f['geometry']['coordinates'], tier=f['properties']['tier'], zone=f['properties']['zone']) for f in r['routes']['features']],
                         zones=r['zones']['features'], safe=r['city']['safe_points'], bbox=r['city']['bbox'])
    app.hazard_for = landslides.hazard_for = orig
    h = orig(k)
    rec['debris'] = h['debris_ll'].tolist()
    rec['polys_strict'] = [p['coords'] if 'coords' in p else None for p in landslides.polygons_in(landslides.scene_bbox(k), 'strict')][:0]
    rec['geojson'] = h['geojson']
    g = roads.get_graph(k)
    rec['graph'] = {kk: np.asarray(v).tolist() for kk, v in np.load(f'cache/graph_{k}.npz').items() if kk in ('coords', 'indptr', 'indices')}
    out[k] = rec
json.dump(out, open(HERE / 'ls_maps.json', 'w'))
print({k: {m: len(v[m]['routes']) for m in ('aware', 'blind')} for k, v in out.items()})
