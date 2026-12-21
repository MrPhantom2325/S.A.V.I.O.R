"""Where does the fixed VH cut-off (-16.5 dB) act, by land cover, on the optical-label samples?

Post hoc (21 Dec 2026), after circle_check.py showed the cut-off removes ~85% of the people our map puts on
flooded ground. Compares three rules on the same samples: everywhere, only off tree and built land, only on
WorldCover cropland. Also the share of optical water among the removed pixels per land cover. Sentinel-2 sees
neither water under trees nor between houses, so it cannot judge the removals there.

Usage: python vh_cutoff_landcover.py --samples datasets_used/03_flood_maps/optical_filter --out O.json
"""
import argparse
import glob
import json
import os

import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--samples", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()
res = {}
for fn in sorted(glob.glob(os.path.join(a.samples, "*.npz"))):
    z = np.load(fn)
    if "vh" not in z.files:
        continue
    w, d = (z["mndwi"] > 0) & (z["ndwi"] > 0), (z["mndwi"] <= 0) & (z["ndwi"] <= 0)
    q = (w | d) & np.isfinite(z["vh"])
    w, m, bright = w[q], (z["cls"] == 1)[q], (z["vh"] >= -16.5)[q]
    tree, built, crop = (z[k][q] > 0 for k in ("tree", "built", "crop"))
    r = {}
    for name, keep in (("before", m), ("everywhere", m & ~bright), ("not_tree_built", m & ~(bright & ~tree & ~built)),
                       ("crop_only", m & ~(bright & crop))):
        tp = (keep & w).sum()
        r[name] = [round(float(x), 3) for x in (tp / (keep | w).sum(), tp / keep.sum(), tp / w.sum())]
    rem = m & bright
    r["removed"] = {k: {"share_of_removed": round(float((rem & c).sum() / rem.sum()), 3),
                        "optical_water": round(float(w[rem & c].mean()), 3) if (rem & c).any() else None}
                    for k, c in (("tree", tree), ("built", built), ("crop", crop), ("other", ~tree & ~built & ~crop))}
    key = os.path.basename(fn)[:-4]
    res[key] = r
    print(key, {k: r[k] for k in ("before", "everywhere", "not_tree_built", "crop_only")})
    print("   removed:", r["removed"])
json.dump(res, open(a.out, "w"), indent=1)
