import sys, json, numpy as np
from pathlib import Path
HERE = Path(__file__).resolve().parent           # paper/<paper>/analysis: inputs and outputs of these scripts
ROOT = Path(__file__).resolve().parents[3]       # repository root
sys.path.insert(0, str(ROOT / 'Clustering'))  # run from Clustering/ (scene and cache paths are relative)
import app
from flood_zones import FloodSeverityZones
from scipy.stats import kendalltau
SC = ['sar_assam_model']
def marks(key):
    if key in app.CITIES:
        return app.inundated_marks(key, app.CITIES[key]['stage_default'], seed=42), None
    w = app.scene_marks(key); return w[w.exposed].reset_index(drop=True), w
def zones(m, eps=400, ms=8, w=0.65):
    z = FloodSeverityZones(eps_m=eps, min_samples=ms, severity_col='depth_cm', depth_weight=w).fit(m).zones_
    return z
res = {'eps': {}, 'weight': {}}
for k in SC:
    m, allm = marks(k)
    res['eps'][k] = {e: int(len(zones(m, eps=e))) for e in [200, 300, 400, 500, 600]}
    base = zones(m)
    ref = base.set_index('zone')['severity_score']
    tw = {}
    for w in [0.0, 0.5, 0.65, 0.8, 1.0]:
        z = zones(m, w=w).set_index('zone')
        tau = kendalltau(ref.loc[z.index], z['severity_score']).statistic
        same = float((z['tier'] == base.set_index('zone').loc[z.index, 'tier']).mean())
        tw[w] = dict(tau=round(float(tau), 3), same_tier=round(same, 3))
    res['weight'][k] = tw
    print(k, 'n_marks', len(m), 'eps->zones', res['eps'][k])
    print('   weight->', tw)
    if allm is not None:
        za = zones(allm.reset_index(drop=True))
        print('   exposure filter OFF: marks', len(allm), 'zones', len(za), 'Critical zones', int((za.tier == 'Critical').sum()),
              'zone areas km2 total', round(za.area_km2.sum(), 2), 'largest', round(za.area_km2.max(), 2))
        print('   exposure filter ON : marks', len(m), 'zones', len(base), 'area total', round(base.area_km2.sum(), 2))
        res['exposure'] = dict(off_marks=len(allm), off_zones=len(za), off_area=float(za.area_km2.sum()), off_largest=float(za.area_km2.max()),
                               on_marks=len(m), on_zones=len(base), on_area=float(base.area_km2.sum()))
json.dump(res, open(HERE / 'sens_zoning.json', 'w'), indent=1)
