"""Two checks on the next-pass forecast (next_pass_model.py), added 23 Dec after its first scores were seen.

1. ablation: does the gain survive without the gap in days (which nearly gives away morning/evening passes), without
   history, without rain?
2. gfm: do the forecasts also rank and match Copernicus GFM's map of the next pass better than today's map does? GFM is
   made without our model, so a gain there cannot be our own map's habits. Split by whether pass t and t+1 share an orbit
   direction, because pass t-1 usually shares it with t+1 when t does not.
Usage: next_pass_checks.py --feat DIR --out J.json
"""
import argparse
import glob
import json
from pathlib import Path

import next_pass_model as m
import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

ap = argparse.ArgumentParser(); ap.add_argument("--feat", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
rows = m.sample(sorted(Path(a.feat).glob("*.npz")))
hist = ["prev_p", "prev_500m", "d_500m", "box_change", "prev_gap"]
V = {"today": None, "recal": m.RECAL, "forecast": m.COLS, "no gap": [c for c in m.COLS if c not in ("gap", "prev_gap")],
     "no history": [c for c in m.COLS if c not in hist], "no rain": [c for c in m.COLS if "rain" not in c]}
hour = {(ev, d): Path(p).name.split("_")[4][9:11] for ev in m.EV for d, p, _ in m.passes(ev)}


def gfm(ev, pair):
    """GFM flood at t+1 on the very cells next_pass_model.one() sampled (same seed and order)."""
    da, db = pair.split("_"); ps = {d: (p, q) for d, p, q in m.passes(ev)}
    ok = np.ones(1, bool)
    with np.errstate(all="ignore"):
        c = [m.coarse(np.where(x == 255, np.nan, x / np.float32(250))) for x in (m.load(ps[d][0])[0] for d in (da, db))]
    perm = m.coarse((m.load(ps[da][1])[0] == 2).astype(np.float32)) >= .5
    ok = np.isfinite(c[0]) & np.isfinite(c[1]) & ~perm
    ii = np.flatnonzero(ok); ii = np.random.default_rng(int(da)).choice(ii, min(m.N, len(ii)), replace=False)
    g = m.load(glob.glob(str(Path(ps[db][0]).parent / "gfm_agreement_*.tif"))[0])[0]
    y = m.coarse(np.isin(g, (1, 3)).astype(np.float32)).ravel()[ii] >= .5
    bad = m.coarse((g == 255).astype(np.float32)).ravel()[ii] > .25
    return y, ~bad, c[1].ravel()[ii]


out = []
for held in sorted({m.EV[r[2]][2] for r in rows}):
    tr = [r for r in rows if m.EV[r[2]][2] != held]
    te = [r for r in rows if m.EV[r[2]][2] == held and r[2] != "cachar_jun2022_district"]
    ref = [gfm(r[2], r[3]) for r in te]
    for r, (_, _, q) in zip(te, ref, strict=True):
        assert np.allclose(q, r[1], atol=1e-3), "sampled cells do not line up"
    for n, cols in V.items():
        if cols:
            mod, ix = m.fit(tr, cols)
        for r, (y, ok, _) in zip(te, ref, strict=True):
            p = r[0][:, 0] if cols is None else np.clip(mod.predict(r[0][:, ix]), 0, 1)
            d0, d1 = r[3].split("_"); rec = dict(flood=held, pair=r[3], plan=n, same_orbit=hour[(r[2], d0)] == hour[(r[2], d1)],
                                                 brier_ours=float(((p - r[1]) ** 2).mean()), gfm_share=float(y[ok].mean()))
            if y[ok].sum() >= 50:
                rec.update(gfm_auc=float(roc_auc_score(y[ok], p[ok])), gfm_ap=float(average_precision_score(y[ok], p[ok])))
            out.append(rec)
    print(held, "done", flush=True)
Path(a.out).write_text(json.dumps(out, indent=0))
for lab, sel in (("all", out), ("same orbit", [x for x in out if x["same_orbit"]]), ("other orbit", [x for x in out if not x["same_orbit"]])):
    print("\n" + lab, len({(x["flood"], x["pair"]) for x in sel}), "pairs")
    for n in V:
        s = [x for x in sel if x["plan"] == n]; h = [x for x in s if "gfm_ap" in x]
        fl = " ".join(f"{f}:{np.mean([x['gfm_ap'] for x in h if x['flood'] == f]):.2f}" for f in sorted({x["flood"] for x in h}))
        print(f"  {n:11s} Brier(ours) {np.mean([x['brier_ours'] for x in s]):.4f}  GFM AUC {np.mean([x['gfm_auc'] for x in h]):.3f}"
              f"  GFM avg precision {np.mean([x['gfm_ap'] for x in h]):.3f}  | {fl}")
