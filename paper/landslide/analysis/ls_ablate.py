import sys, json, math, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(ROOT / 'Clustering'))  # run from Clustering/ (scene and cache paths are relative)
import app, routing, landslides, sar_scenes
from scipy.spatial import cKDTree
keys = sorted(k for k in sar_scenes.scene_keys() if k.startswith('ls_'))
orig = landslides.hazard_for
def blind(key, places=()):
    h = orig(key, places)
    if h is None: return None
    h = dict(h); h['blocked'] = np.zeros_like(h['blocked']); h['risky'] = np.zeros_like(h['risky'])
    h['node_in_debris'] = np.zeros_like(h['node_in_debris']); return h
def exposure(routes, debris):
    if len(debris) == 0: return 0, 0.0, 0.0
    lat0 = debris[:, 1].mean(); mx = 111320 * math.cos(math.radians(lat0)); my = 111320
    tree = cKDTree(np.column_stack([debris[:, 0] * mx, debris[:, 1] * my]))
    n_cross = 0; L25 = 0.0; L150 = 0.0
    for r in routes:
        c = np.array(r['coords']); xy = np.column_stack([c[:, 0] * mx, c[:, 1] * my])
        crossed = False
        for a, b in zip(xy[:-1], xy[1:]):
            L = float(np.hypot(*(b - a))); n = max(2, int(L / 10) + 1)
            pts = a + (b - a) * np.linspace(0, 1, n)[:, None]
            d = tree.query(pts)[0]
            seg = L / (n - 1)
            L25 += seg * float((d[:-1] < 25).sum()); L150 += seg * float((d[:-1] < 150).sum())
            if (d < 25).any(): crossed = True
        n_cross += crossed
    return n_cross, L25, L150
res = {}
for k in keys:
    row = {}
    for mode in ('aware', 'blind'):
        app.hazard_for = landslides.hazard_for = (orig if mode == 'aware' else blind)
        r = app.run_flood(k, 0.0, 42, 400.0, 8, 0.65)
        h = orig(k)
        deb = h['debris_ll'] if h is not None else np.zeros((0, 2))
        routes = [dict(coords=f['geometry']['coordinates'], km=f['properties']['distance_km'], zone=f['properties']['zone']) for f in r['routes']['features']]
        nc, l25, l150 = exposure(routes, deb)
        row[mode] = dict(routes=len(routes), cut=r['stats']['n_cutoff'], km=sum(x['km'] for x in routes), cross=nc, km25=l25 / 1000, km150=l150 / 1000)
    app.hazard_for = landslides.hazard_for = orig
    res[k] = row
    a, b = row['aware'], row['blind']
    if a['routes'] or b['routes']:
        print(f"{k:26s} aware r{a['routes']} cut{a['cut']} km{a['km']:.1f} cross{a['cross']} d25 {a['km25']:.2f} d150 {a['km150']:.2f} | blind r{b['routes']} cut{b['cut']} km{b['km']:.1f} cross{b['cross']} d25 {b['km25']:.2f} d150 {b['km150']:.2f}")
json.dump(res, open(HERE / 'ls_ablation.json', 'w'), indent=1)
T = lambda m, f: sum(v[m][f] for v in res.values())
for m in ('aware', 'blind'):
    print(m, {f: round(T(m, f), 2) for f in ('routes', 'cut', 'km', 'cross', 'km25', 'km150')})
