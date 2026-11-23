# Read-only. Run from Clustering/:  .venv/bin/python ../story/audit/assam_routing_repro.py
# Read-only reproduction of flood-journal ablate_routing.py (no files written to repo)
import sys, json, time, numpy as np
sys.path.insert(0, '.')
import app, routing
def water(key): return app.scene_marks(key)
def depth_along(rc, w):
    c = np.array([[lat, lon] for lon, lat in rc]); lat0 = c[:, 0].mean()
    mx = np.radians(1)*np.cos(np.radians(lat0))*6371000.0; my = np.radians(1)*6371000.0
    dep = routing._node_depth(c, w.lon.to_numpy(float), w.lat.to_numpy(float), w.depth_cm.to_numpy(float), mx, my)
    seg = np.hypot(np.diff(c[:, 1])*mx, np.diff(c[:, 0])*my); dseg = np.maximum(dep[:-1], dep[1:])
    return dep, seg, dseg
def run(key, wade, block):
    routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = wade, block
    t=time.perf_counter(); r = app.run_flood(key, None, 42, 400.0, 8, 0.65); dt=time.perf_counter()-t
    w = water(key); out = {}
    for f in r['routes']['features']:
        dep, seg, dseg = depth_along(f['geometry']['coordinates'], w)
        out[f['properties']['zone']] = dict(km=round(float(seg.sum()/1000),2), max_cm=round(float(dep.max())), wet100_km=round(float(seg[dseg>100].sum()/1000),2))
    return out, r, dt
k='sar_assam_model'
run(k,0.09,250.0)  # warm graph cache
a, ra, dta = run(k, 0.09, 250.0)
b, rb, dtb = run(k, 0.0, 1e12)
routing.WADE_PENALTY, routing.BLOCK_DEPTH_CM = 0.09, 250.0
print('zones', ra['stats']['n_zones'], 'cut aware', ra['stats']['n_cutoff'], 'cut shortest', rb['stats']['n_cutoff'], 'noise', ra['stats']['n_noise'], 'exposed marks', ra['stats']['n_wet'], 'all marks', ra['stats']['n_candidates'])
print('tiers', sorted([(z['zone'], z['tier'], z['severity_score'], z['name']) for z in ra['summary']], key=lambda x:-x[2]))
print('aware', a); print('short', b)
print('zones >200cm  shortest:', sum(v['max_cm']>200 for v in b.values()), ' aware:', sum(v['max_cm']>200 for v in a.values()))
print('warm run_flood time aware %.3fs shortest %.3fs'%(dta,dtb))
