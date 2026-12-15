import sys, json, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(ROOT / 'Clustering'))  # run from Clustering/ (scene and cache paths are relative)
import app, routing
SC = ['sar_assam_model']

def water(key):
    if key in app.CITIES:
        return app.inundated_marks(key, app.CITIES[key]['stage_default'], seed=42)
    return app.scene_marks(key)

def depth_along(route_coords, w):
    c = np.array([[lat, lon] for lon, lat in route_coords])
    lat0 = c[:, 0].mean()
    mx = np.radians(1) * np.cos(np.radians(lat0)) * 6371000.0; my = np.radians(1) * 6371000.0
    dep = routing._node_depth(c, w.lon.to_numpy(float), w.lat.to_numpy(float), w.depth_cm.to_numpy(float), mx, my)
    seg = np.hypot(np.diff(c[:, 1]) * mx, np.diff(c[:, 0]) * my)
    dseg = np.maximum(dep[:-1], dep[1:])
    return dep, seg, dseg

def run(key, wade, block):
    routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = wade, block
    st = app.CITIES[key]['stage_default'] if key in app.CITIES else 0.0
    r = app.run_flood(key, st, 42, 400.0, 8, 0.65)
    w = water(key)
    out = {}
    for f in r['routes']['features']:
        dep, seg, dseg = depth_along(f['geometry']['coordinates'], w)
        out[f['properties']['zone']] = dict(km=float(seg.sum() / 1000), max_cm=float(dep.max()),
            wet30_km=float(seg[dseg > 30].sum() / 1000), wet100_km=float(seg[dseg > 100].sum() / 1000))
    return out, r['stats']['n_cutoff'], len(r['zones']['features'])

res = {}
for k in SC:
    a, ca, nz = run(k, 0.09, 250.0)
    b, cb, _ = run(k, 0.0, 1e12)
    res[k] = dict(depth_aware=a, shortest=b, cut_depth_aware=ca, cut_shortest=cb, zones=nz)
    common = sorted(set(a) & set(b))
    S = lambda d, f: sum(d[z][f] for z in common)
    print(f"{k}: zones={nz} routed(aware/shortest)={len(a)}/{len(b)} cutoff={ca}/{cb}")
    for f in ['km', 'wet30_km', 'wet100_km']:
        print(f"   {f}: aware {S(a,f):.2f}  shortest {S(b,f):.2f}")
    print(f"   max depth on route (mean over zones): aware {np.mean([a[z]['max_cm'] for z in common]):.1f} shortest {np.mean([b[z]['max_cm'] for z in common]):.1f}")
    print(f"   zones where >100cm crossed: aware {sum(a[z]['wet100_km']>0 for z in common)} shortest {sum(b[z]['wet100_km']>0 for z in common)}")
routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = 0.09, 250.0
json.dump(res, open(HERE / 'ablation_routing.json', 'w'), indent=1)
